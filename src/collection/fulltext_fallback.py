"""Secondary DOI-based PDFs, with explicit provenance and unverified version."""
from __future__ import annotations

import hashlib
import io
import logging
import re
from pathlib import Path
from urllib.parse import quote, urljoin, urlparse

from bs4 import BeautifulSoup
from pypdf import PdfReader

from .downloader import SourceAccessDenied

log = logging.getLogger(__name__)


def inspect_pdf(data: bytes, doi: str, check_pages: int = 3) -> dict:
    """Require a readable, unencrypted PDF containing the requested DOI."""
    if not data.startswith(b"%PDF-"):
        raise ValueError("Secondary response is not a PDF")
    try:
        pdf = PdfReader(io.BytesIO(data))
        if pdf.is_encrypted or not len(pdf.pages):
            raise ValueError("Secondary PDF is encrypted or empty")
        text = "\n\n".join(page.extract_text() or "" for page in pdf.pages[:check_pages])
        normalize = lambda value: re.sub(r"\s+", "", value).casefold()
        if normalize(doi) not in normalize(text):
            raise ValueError("Requested DOI not found in secondary PDF")
        return {"body": text, "pdf_page_count": len(pdf.pages),
                "content_sha256": hashlib.sha256(data).hexdigest()}
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"Cannot read secondary PDF: {exc}") from exc


def try_fulltext_fallback(collector, record: dict, source: dict) -> bool:
    """Run after publisher retrieval, before saving an abstract-only fallback."""
    settings = source.get("full_text_fallback", {})
    if (not settings.get("enabled") or settings.get("provider") != "scihub"
            or not record.get("journal_allowlisted") or not record.get("doi")
            or record.get("document_type") != "journal_article"
            or record.get("is_retracted")):
        return False
    doi = record["doi"].strip().lower().removeprefix("https://doi.org/").removeprefix("doi:")
    if not doi.startswith("10.") or "/" not in doi:
        return False
    base = settings["base_url"]
    page_url = base.rstrip("/") + "/" + quote(doi, safe="/")
    domains = list(dict.fromkeys([urlparse(base).hostname, *settings.get("allowed_pdf_domains", [])]))
    if urlparse(base).scheme != "https" or not domains[0]:
        raise ValueError("Secondary full-text base URL must use HTTPS")
    policy = {**source, "allowed_fetch_domains": domains, "api_access_policy": None,
              "min_interval_seconds": settings.get("min_interval_seconds", 3)}
    errors = []
    cache = getattr(collector, "_secondary_fulltext_cache", None)
    if cache is None:
        collector._secondary_fulltext_cache = cache = {}

    if doi in cache:
        payload, prior_errors = cache[doi]
        record.setdefault("retrieval_errors", []).extend(prior_errors)
        if payload:
            record.update(payload)
        return payload is not None

    def accept(data: bytes, url: str, local: bool = False) -> bool:
        details = inspect_pdf(data, doi, int(settings.get("doi_check_pages", 3)))
        payload = dict(details, content=data, extension=".pdf", metadata_only=False,
                       content_scope="full_text", document_version="unknown",
                       source_url=url, full_text_provider="scihub",
                       full_text_lookup_url=page_url, full_text_doi_verified=True,
                       reuse_rights_verified=False, full_text_cache_hit=local,
                       access_status="full_text_retrieved")
        record.update(payload)
        cache[doi] = (payload, list(errors))
        return True

    if settings.get("reuse_trial_downloads"):
        root = Path(collector.config["root"]).resolve()
        folder = (root / settings.get("trial_cache_dir", "data/temp/fulltext_trial")).resolve()
        path = folder / (hashlib.sha256(doi.encode()).hexdigest() + ".pdf")
        if not path.resolve().is_relative_to(root):
            errors.append("scihub: trial cache is outside project root")
        elif path.is_file():
            try:
                if path.stat().st_size > collector.constraints["download"]["max_file_size_mb"] * 1024 * 1024:
                    raise ValueError("Cached PDF exceeds configured file size")
                return accept(path.read_bytes(), page_url, local=True)
            except (OSError, ValueError) as exc:
                errors.append(f"scihub cache: {exc}")

    try:
        data, _, final_url = collector._fetch(page_url, policy)
        if data.startswith(b"%PDF-"):
            return accept(data, final_url)
        soup = BeautifulSoup(data.decode("utf-8", "replace"), "html.parser")
        candidates = []
        for node in soup.select("iframe[src], embed[src], object[data], a[href]"):
            value = node.get("src") or node.get("data") or node.get("href") or ""
            if node.name == "a" and ".pdf" not in value.lower():
                continue
            target = urljoin(final_url, value)
            parsed = urlparse(target)
            if parsed.scheme == "https" and parsed.hostname in domains and target not in candidates:
                candidates.append(target)
        if not candidates:
            text = soup.get_text(" ", strip=True).lower()
            if any(term in text for term in ("captcha", "verify you are human", "checking your browser")):
                collector._blocked_hosts.add(urlparse(final_url).hostname)
                raise SourceAccessDenied("Secondary source requires an access challenge")
            errors.append("scihub: no allowed PDF link found")
        for target in candidates[:3]:
            try:
                data, _, pdf_url = collector._fetch(target, policy)
                return accept(data, pdf_url)
            except (OSError, ValueError, SourceAccessDenied) as exc:
                errors.append(f"scihub PDF: {exc}")
    except (OSError, ValueError, SourceAccessDenied) as exc:
        errors.append(f"scihub: {exc}")
    record.setdefault("retrieval_errors", []).extend(errors)
    cache[doi] = (None, errors)
    log.info("Secondary full text unavailable for %s: %s", doi, "; ".join(errors))
    return False
