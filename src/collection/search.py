import json
import logging
import urllib.error
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import date
from bs4 import BeautifulSoup

from .crawler import parse_page
from .downloader import SourceAccessDenied
from .publisher import collection_policy

log = logging.getLogger(__name__)

class SearchMixin:
    def _discover_crossref(self, source: dict, query: str, limit: int) -> list[dict]:
        records = []
        journals = source.get("journals", [])
        # Query each journal separately, then verify the returned ISSNs as well.
        if not journals:
            return records
        rows = min(max(1, limit // len(journals)), source["max_results_per_request"])
        split = source.get("discovery_year_split", {})
        windows = [(rows, "")]
        if split.get("enabled") and rows >= 2:
            recent_years = int(split.get("recent_years", 4))
            older_share = float(split.get("older_share", 0.7))
            if recent_years < 1 or not 0 < older_share < 1:
                raise ValueError("Invalid Crossref discovery_year_split configuration")
            cutoff = date.today().year - recent_years
            older_rows = max(1, min(rows - 1, round(rows * older_share)))
            windows = [(older_rows, f",until-pub-date:{cutoff}-12-31"),
                       (rows - older_rows, f",from-pub-date:{cutoff + 1}-01-01")]
        for journal in journals:
            for window_rows, date_filter in windows:
                params = {source["search_parameter"]: query,
                          "rows": window_rows,
                          "filter": "type:journal-article,issn:" + journal["issns"][0] + date_filter}
                url = source["endpoint"] + "?" + urllib.parse.urlencode(params)
                data, _, _ = self._fetch(url, source)
                for item in json.loads(data)["message"]["items"]:
                    if item.get("type") != "journal-article" or not item.get("DOI"):
                        continue
                    if not set(item.get("ISSN", [])) & set(journal["issns"]):
                        continue
                    parts = item.get("published", {}).get("date-parts", [[]])[0]
                    retracted = any(u.get("type") == "retraction" for u in item.get("update-to", []))
                    records.append({
                        "title": (item.get("title") or [""])[0],
                        "abstract": BeautifulSoup(item.get("abstract", ""), "html.parser").get_text(" ", strip=True),
                        "url": item.get("URL") or "https://doi.org/" + item["DOI"],
                        "doi": item["DOI"], "issn": item.get("ISSN", []),
                        "journal_allowlisted": True, "collection_policy": collection_policy(source),
                        "year": parts[0] if parts else None,
                        "citation_count": item.get("is-referenced-by-count"),
                        "publisher": item.get("publisher", ""),
                        "container_title": (item.get("container-title") or [journal["name"]])[0],
                        "document_type": "journal_article", "is_retracted": retracted,
                        "publisher_links": item.get("link", []),
                        "publisher_landing_url": (item.get("resource") or {}).get("primary", {}).get("URL", ""),
                        "licenses": item.get("license", []), "metadata_only": False,
                    })
        return list({r["doi"].lower(): r for r in records}.values())

    def _discover_arxiv(self, source: dict, query: str, limit: int) -> list[dict]:
        expression = query if query.startswith("all:") else " AND ".join("all:" + word for word in query.split())
        url = source["endpoint"] + "?" + urllib.parse.urlencode({source["search_parameter"]: expression, "start": 0, "max_results": min(limit, source["max_results_per_request"])})
        data, _, _ = self._fetch(url, source)
        ns = {"a": "http://www.w3.org/2005/Atom"}
        records = []
        for entry in ET.fromstring(data).findall("a:entry", ns):
            link = next((x.attrib["href"] for x in entry.findall("a:link", ns) if x.attrib.get("title") == "pdf"), None)
            if link:
                pdf_url = urllib.parse.urlparse(link)
                if pdf_url.scheme == "http" and pdf_url.hostname == "arxiv.org":
                    link = urllib.parse.urlunparse(pdf_url._replace(scheme="https"))
            published = entry.findtext("a:published", default="", namespaces=ns)
            paper_url = entry.findtext("a:id", default="", namespaces=ns)
            records.append({"title": entry.findtext("a:title", default="", namespaces=ns).strip(), "abstract": entry.findtext("a:summary", default="", namespaces=ns).strip(), "url": paper_url, "download_url": link, "arxiv_id": paper_url.rstrip("/").split("/")[-1], "year": int(published[:4]) if published[:4].isdigit() else None, "document_type": "preprint"})
        return records

    def _discover_openalex(self, source: dict, query: str, limit: int) -> list[dict]:
        url = source["endpoint"] + "?" + urllib.parse.urlencode({source["search_parameter"]: query, "per-page": min(limit, source["max_results_per_request"])})
        data, _, _ = self._fetch(url, source)
        records = []
        for item in json.loads(data).get("results", []):
            kind = {"article": "journal_article", "proceedings-article": "conference_paper", "preprint": "preprint"}.get(item.get("type"))
            if not kind:
                continue
            inverted = item.get("abstract_inverted_index") or {}
            words = [(position, word) for word, positions in inverted.items() for position in positions]
            abstract = " ".join(word for _, word in sorted(words))
            primary_source = (item.get("primary_location") or {}).get("source") or {}
            records.append({"title": item.get("display_name", ""), "abstract": abstract, "url": item.get("id", ""), "doi": (item.get("doi") or "").removeprefix("https://doi.org/"), "year": item.get("publication_year"), "citation_count": item.get("cited_by_count"), "publisher": primary_source.get("host_organization_name", ""), "container_title": primary_source.get("display_name", ""), "document_type": kind, "is_retracted": item.get("is_retracted", False), "metadata_only": True})
        return records

    def _discover_pages(self, source: dict) -> list[dict]:
        seeds = source["seed_urls"]
        queue = [(url, 0) for url in seeds]
        prefixes = source.get("allowed_path_prefixes")
        policy = {**source, "allowed_fetch_domains": source["allowed_domains"]}
        seen: set[str] = set()
        records = []
        while queue:
            url, depth = queue.pop(0)
            if url in seen or len(records) >= self.settings["run"]["max_records_per_topic_per_source"]:
                continue
            seen.add(url)
            parsed_url = urllib.parse.urlparse(url)
            if parsed_url.hostname not in source["allowed_domains"]:
                continue
            if prefixes is None and "/articles/" not in parsed_url.path:
                continue
            if prefixes is not None and url not in seeds and not (
                parsed_url.path.startswith(tuple(prefixes)) and parsed_url.path.endswith(".html")
            ):
                continue
            try:
                data, mime, final_url = self._fetch(url, policy)
            except SourceAccessDenied as exc:
                log.warning("Stopping page crawl for %s: %s", parsed_url.hostname, exc)
                break
            except (ValueError, OSError, urllib.error.URLError) as exc:
                log.warning("Skipping page %s: %s", url, exc)
                continue
            if mime != "text/html":
                continue
            page = parse_page(data)
            records.append({"title": page.title, "body": page.text, "url": final_url, "document_type": "technical_documentation", "content": data, "extension": ".html"})
            if source["follow_links"] and depth < source["max_depth"]:
                for href in page.links:
                    target = urllib.parse.urljoin(final_url, href).split("#", 1)[0]
                    if target not in seen:
                        queue.append((target, depth + 1))
        return records
