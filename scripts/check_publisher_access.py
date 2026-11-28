"""Read-only HTTP access check for configured collection URLs.

By default, select ten distinct DOI records from the collection manifest and
resolve their direct publisher URLs from Crossref. No article is downloaded or
added to the corpus.
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict, deque
from pathlib import Path

from protego import Protego

from collection.config_loader import load_collection


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, new_url):
        return None


def candidates(manifest: Path, topic: str | None, limit: int | None) -> list[dict]:
    if not manifest.exists():
        raise ValueError(f"Manifest not found: {manifest}")
    latest: dict[str, dict] = {}
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        if ((topic is None or record.get("topic_id") == topic) and record.get("source_id") == "crossref"
                and record.get("journal_allowlisted") is True and record.get("doi")):
            latest[record["doi"].lower()] = record
    groups: dict[str, deque] = defaultdict(deque)
    for record in latest.values():
        groups[record.get("container_title") or "unknown"].append(record)
    selected = []
    while groups and (limit is None or len(selected) < limit):
        for journal in list(groups):
            selected.append(groups[journal].popleft())
            if not groups[journal]:
                del groups[journal]
            if len(selected) == limit:
                break
    return selected


def configured_urls(config: dict, topic: str | None) -> list[dict]:
    """Ansys pages and enabled book URLs known to the configured collection."""
    selected = []
    seen = set()
    for source in config["sources"]:
        if not source.get("enabled") or source.get("kind") not in {"seed_pages", "curated_books"}:
            continue
        if topic is not None and topic not in source.get("allowed_topics", []):
            continue
        if source["kind"] == "seed_pages":
            urls = list(source.get("seed_urls", []))
            manifest = config["manifest_file"]
            if manifest.exists():
                for line in manifest.read_text(encoding="utf-8").splitlines():
                    if not line.strip():
                        continue
                    record = json.loads(line)
                    if record.get("source_id") == source["id"] and (topic is None or record.get("topic_id") == topic):
                        urls.append(record.get("url", ""))
        else:
            urls = [book["download_url"] for book in source.get("books", []) if book.get("enabled") and book.get("download_url")]
        for url in urls:
            if url and url not in seen:
                seen.add(url)
                selected.append({"source_id": source["id"], "url": url})
    return selected


class AccessProbe:
    def __init__(self, domains: list[str], user_agent: str, timeout: int, interval: float):
        self.domains = set(domains)
        self.user_agent = user_agent
        self.timeout = timeout
        self.interval = interval
        self.robots: dict[str, Protego | str] = {}
        self.last_request: dict[str, float] = {}
        self.opener = urllib.request.build_opener(NoRedirect())

    def _request(self, url: str):
        host = urllib.parse.urlparse(url).hostname or ""
        delay = self.interval - (time.monotonic() - self.last_request.get(host, 0))
        if delay > 0:
            time.sleep(delay)
        self.last_request[host] = time.monotonic()
        request = urllib.request.Request(url, headers={"User-Agent": self.user_agent, "Accept": "text/html,application/pdf,application/json"})
        try:
            return self.opener.open(request, timeout=self.timeout)
        except urllib.error.HTTPError as exc:
            return exc

    def _robots_allowed(self, url: str) -> bool | str:
        parsed = urllib.parse.urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin not in self.robots:
            try:
                robots_url = origin + "/robots.txt"
                for _ in range(4):
                    with self._request(robots_url) as response:
                        if response.status in (301, 302, 303, 307, 308):
                            target = urllib.parse.urljoin(robots_url, response.headers.get("Location", ""))
                            target_host = urllib.parse.urlparse(target).hostname
                            if target_host == "validate.perfdrive.com":
                                result = "robots_access_challenge"
                                self.robots[origin] = result
                                return result
                            if not target.startswith(origin + "/") or target == robots_url:
                                result = "robots_redirect_outside_origin"
                                self.robots[origin] = result
                                return result
                            robots_url = target
                            continue
                        if response.status == 404:
                            lines = ["User-agent: *", "Allow: /"]
                        elif response.status != 200:
                            result = f"robots_http_{response.status}"
                            self.robots[origin] = result
                            return result
                        else:
                            lines = response.read(1_000_000).decode("utf-8", "replace").splitlines()
                        break
                else:
                    self.robots[origin] = "robots_too_many_redirects"
                    return "robots_too_many_redirects"
                parser = Protego.parse("\n".join(lines))
                self.robots[origin] = parser
            except (OSError, TimeoutError):
                self.robots[origin] = "robots_unavailable"
                return "robots_unavailable"
        parser = self.robots[origin]
        return parser.can_fetch(url, self.user_agent) if isinstance(parser, Protego) else parser

    def direct_url(self, doi: str) -> str:
        url = "https://api.crossref.org/works/" + urllib.parse.quote(doi, safe="/")
        with self._request(url) as response:
            if response.status != 200:
                raise ValueError(f"Crossref HTTP {response.status}")
            item = json.load(response)["message"]
        url = (item.get("resource") or {}).get("primary", {}).get("URL", "")
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme == "http" and parsed.hostname in self.domains:
            url = urllib.parse.urlunparse(parsed._replace(scheme="https"))
        return url

    def probe(self, url: str) -> tuple[str, int | None, str]:
        for _ in range(5):
            parsed = urllib.parse.urlparse(url)
            host = parsed.hostname or ""
            if host == "validate.perfdrive.com":
                return "access_challenge", None, host
            if parsed.scheme != "https" or host not in self.domains:
                return "outside_publisher_allowlist", None, host
            allowed = self._robots_allowed(url)
            if allowed is not True:
                return ("robots_disallowed" if allowed is False else str(allowed)), None, host
            try:
                with self._request(url) as response:
                    status = response.status
                    if status in (301, 302, 303, 307, 308):
                        target = urllib.parse.urljoin(url, response.headers.get("Location", ""))
                        if target == url:
                            return "redirect_loop", status, host
                        url = target
                        continue
                    if status == 403:
                        return "http_403", status, host
                    if status == 429:
                        return "http_429", status, host
                    if status >= 400:
                        return "http_error", status, host
                    body = response.read(8192) if response.headers.get_content_type() == "text/html" else b""
                    if b"validate.perfdrive.com" in body or b"captcha" in body.lower():
                        return "access_challenge", status, host
                    return "accessible", status, host
            except (OSError, TimeoutError) as exc:
                return "network_error", None, f"{host}: {type(exc).__name__}"
        return "too_many_redirects", None, urllib.parse.urlparse(url).hostname or ""


def main() -> None:
    parser = argparse.ArgumentParser(description="Check collection URLs for 403 and access challenges")
    parser.add_argument("--topic", default="mmi_coupler", help="Topic to sample from documents.jsonl")
    parser.add_argument("--all-topics", action="store_true", help="Use records from every topic")
    parser.add_argument("--all-urls", action="store_true", help="Check all known journal, Ansys and enabled book URLs")
    parser.add_argument("--url", action="append", help="Explicit HTTPS publisher URL; repeat up to --limit times")
    parser.add_argument("--limit", type=int, default=10, help="Number of URLs (default: 10)")
    parser.add_argument("--timeout", type=int, default=10, help="Seconds per HTTP request")
    parser.add_argument("--interval", type=float, default=1.0, help="Minimum seconds between requests to one host")
    args = parser.parse_args()
    if not 1 <= args.limit <= 50 or args.timeout <= 0 or args.interval < 0:
        parser.error("Require 1 <= --limit <= 50, --timeout > 0, --interval >= 0")
    if args.url and (args.all_topics or args.all_urls):
        parser.error("--url cannot be combined with --all-topics or --all-urls")
    config = load_collection()
    source = next(s for s in config["sources"] if s["id"] == "crossref")
    user_agent = config["settings"]["run"]["user_agent"]
    domains = set(source["publisher_domains"])
    for configured_source in config["sources"]:
        if configured_source.get("enabled") and configured_source.get("kind") in {"seed_pages", "curated_books"}:
            domains.update(configured_source.get("allowed_domains", []))
    probe = AccessProbe(sorted(domains), user_agent, args.timeout, args.interval)
    if args.url:
        if len(args.url) != args.limit:
            parser.error(f"Provide exactly {args.limit} --url values")
        items = [{"doi": None, "url": url} for url in args.url]
    else:
        topic = None if args.all_topics else args.topic
        limit = None if args.all_urls else args.limit
        items = candidates(config["manifest_file"], topic, limit)
        for item in items:
            item["source_id"] = "crossref"
        if args.all_urls:
            items.extend(configured_urls(config, topic))
        if limit is not None and len(items) < limit:
            parser.error(f"Only {len(items)} distinct Crossref DOI records for topic {args.topic!r}; need {args.limit}")
        if not items:
            parser.error("No allowlisted journal DOI records found in the manifest")
    counts = Counter()
    for index, item in enumerate(items, 1):
        doi = item.get("doi")
        url = None
        try:
            url = item.get("url") if args.url or item.get("source_id") != "crossref" else probe.direct_url(doi)
            status, http_status, host = probe.probe(url)
        except (OSError, TimeoutError, ValueError, KeyError, json.JSONDecodeError) as exc:
            status, http_status, host = "lookup_failed" if doi else "probe_failed", None, type(exc).__name__
        counts[status] += 1
        print(json.dumps({"number": index, "source_id": item.get("source_id", "manual"), "doi": doi,
                          "url": url if not doi else None, "host": host, "result": status,
                          "http_status": http_status}, ensure_ascii=False), flush=True)
    print(json.dumps({"tested": len(items), "summary": dict(counts)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
