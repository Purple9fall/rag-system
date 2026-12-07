"""Public ResearchGate PDFs: require a VoR label scoped to the download."""
from __future__ import annotations

import json
import re
from urllib.parse import urlencode, urljoin, urlparse

from bs4 import BeautifulSoup

from .downloader import SourceAccessDenied
from .fulltext_fallback import inspect_pdf


def normalized_doi(value: str) -> str:
    return value.strip().lower().removeprefix("https://doi.org/").removeprefix("doi:")


def page_matches_doi(soup: BeautifulSoup, doi: str) -> bool:
    """References mentioning a DOI do not identify the current publication."""
    for node in soup.select('meta[name="citation_doi"], meta[name="dc.identifier"], meta[name="DC.Identifier"]'):
        if normalized_doi(node.get("content", "")) == normalized_doi(doi):
            return True
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            data = json.loads(script.get_text())
        except (ValueError, TypeError):
            continue
        entries = data if isinstance(data, list) else [data]
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            types = entry.get("@type", [])
            types = [types] if isinstance(types, str) else types
            if "ScholarlyArticle" not in types:
                continue
            identifiers = entry.get("identifier", [])
            identifiers = identifiers if isinstance(identifiers, list) else [identifiers]
            for identifier in identifiers:
                value = identifier.get("value", "") if isinstance(identifier, dict) else identifier
                if isinstance(value, str) and normalized_doi(value) == normalized_doi(doi):
                    return True
    return False


def _vor_label(value: str) -> bool:
    return re.sub(r"[^a-z]", "", value.lower()) in {"vor", "versionofrecord", "versionofrecordvor"}


def _download_link(node) -> bool:
    href = node.get("href", "")
    return bool(href) and (".pdf" in urlparse(href).path.lower()
                           or "download" in urlparse(href).path.lower())


def vor_downloads(soup: BeautifulSoup, page_url: str) -> list[dict]:
    """Do not infer file version from a general paragraph or another file's badge."""
    result = []
    version_attrs = ("data-version", "data-document-version", "data-publication-version")
    for anchor in soup.select("a[href]"):
        if not _download_link(anchor):
            continue
        scope = anchor
        evidence = None
        for _ in range(5):
            if scope is None or scope.name in {"body", "html", "[document]"}:
                break
            labels = [str(scope.get(attr, "")) for attr in version_attrs]
            file_scope = (scope is anchor or scope.name == "li"
                          or any(scope.has_attr(attr) for attr in (
                              *version_attrs, "data-document-id", "data-file-id", "data-fulltext-id"))
                          or re.search(r"full.?text|download|file|version",
                                       " ".join(scope.get("class", [])), re.I))
            # A single download per container prevents one file's badge authorizing another.
            links = {a.get("href") for a in scope.select("a[href]") if _download_link(a)}
            if scope is anchor:
                links.add(anchor.get("href"))
            if file_scope and len(links) == 1:
                labels.extend(
                    node.get_text(" ", strip=True)
                    for node in scope.find_all(["span", "strong", "b", "label"])
                    if not node.find(["a", "p", "section", "article"])
                )
                label = next((text for text in labels if _vor_label(text)), None)
                if label:
                    text = scope.get_text(" ", strip=True).lower()
                    if not any(term in text for term in ("preview", "first page", "request full-text", "request full text")):
                        evidence = label
                    break
            scope = scope.parent
        if evidence:
            target = urljoin(page_url, anchor["href"])
            result.append({"download_url": target, "label": evidence,
                           "basis": "file_scoped_vor_label", "page_url": page_url})
    return result


def try_researchgate_fulltext(collector, record: dict, source: dict) -> bool:
    settings = source.get("researchgate_fallback", {})
    if (not settings.get("enabled") or not record.get("journal_allowlisted")
            or record.get("document_type") != "journal_article"
            or not record.get("doi") or record.get("is_retracted")):
        return False
    if not settings.get("require_vor_label", True):
        raise ValueError("ResearchGate requires require_vor_label=true")
    doi = normalized_doi(record["doi"])
    domains = settings["allowed_domains"]
    policy = {**source, "allowed_fetch_domains": domains, "api_access_policy": None,
              "min_interval_seconds": settings.get("min_interval_seconds", 3)}
    endpoint = settings["search_endpoint"]
    search_url = endpoint + "?" + urlencode({"q": doi})
    host = urlparse(endpoint).hostname
    cache = getattr(collector, "_researchgate_cache", None)
    if cache is None:
        collector._researchgate_cache = cache = {}
    if doi in cache:
        payload, status, errors = cache[doi]
        record.update(researchgate_status=status, researchgate_lookup_url=search_url)
        record.setdefault("retrieval_errors", []).extend(errors)
        if payload:
            record.update(payload)
        return payload is not None
    if host in collector._blocked_hosts:
        record.update(researchgate_status="not_attempted_source_blocked",
                      researchgate_lookup_url=search_url)
        return False

    errors = []
    status = "no_publication_found"
    payload = None
    try:
        data, mime, search_final = collector._fetch(search_url, policy)
        if mime != "text/html":
            raise ValueError("ResearchGate search did not return HTML")
        search_soup = BeautifulSoup(data.decode("utf-8", "replace"), "html.parser")
        pages = []
        # Some searches may redirect directly to a publication.
        if urlparse(search_final).path.startswith("/publication/"):
            pages.append((search_final, search_soup))
        for node in search_soup.select('a[href]'):
            target = urljoin(search_final, node["href"]).split("#")[0]
            parsed = urlparse(target)
            if (parsed.scheme == "https" and parsed.hostname in domains
                    and parsed.path.startswith("/publication/")
                    and not _download_link(node) and target not in [url for url, _ in pages]):
                pages.append((target, None))
        for page_url, soup in pages[:int(settings.get("max_publication_pages", 3))]:
            if soup is None:
                page_data, page_mime, page_url = collector._fetch(page_url, policy)
                if page_mime != "text/html":
                    continue
                soup = BeautifulSoup(page_data.decode("utf-8", "replace"), "html.parser")
            if not page_matches_doi(soup, doi):
                status = "doi_not_verified"
                continue
            candidates = vor_downloads(soup, page_url)
            if not candidates:
                status = "no_file_scoped_vor_label"
                continue
            status = "no_public_vor_pdf"
            for evidence in candidates:
                parsed = urlparse(evidence["download_url"])
                if parsed.scheme != "https" or parsed.hostname not in domains:
                    continue
                try:
                    pdf, _, final_url = collector._fetch(evidence["download_url"], policy)
                    details = inspect_pdf(pdf, doi, int(settings.get("doi_check_pages", 3)))
                    evidence = {**evidence, "resolved_pdf_url": final_url}
                    payload = dict(details, content=pdf, extension=".pdf",
                                   content_scope="full_text", metadata_only=False,
                                   document_version="published", full_text_provider="researchgate",
                                   full_text_version_label="VoR",
                                   full_text_version_evidence=evidence,
                                   full_text_doi_verified=True, reuse_rights_verified=False,
                                   source_url=final_url, access_status="full_text_retrieved")
                    status = "vor_pdf_retrieved"
                    break
                except SourceAccessDenied:
                    raise
                except (OSError, ValueError) as exc:
                    errors.append(f"researchgate PDF: {exc}")
            if payload:
                break
    except SourceAccessDenied as exc:
        status = "access_denied"
        errors.append(f"researchgate: {exc}")
    except (OSError, ValueError) as exc:
        status = "lookup_failed"
        errors.append(f"researchgate: {exc}")
    if payload is None and not errors:
        errors.append(f"researchgate: {status}")
    record.update(researchgate_status=status, researchgate_lookup_url=search_url)
    record.setdefault("retrieval_errors", []).extend(errors)
    cache[doi] = (payload, status, errors)
    if payload:
        record.update(payload)
    return payload is not None
