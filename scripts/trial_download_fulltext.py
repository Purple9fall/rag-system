"""Trial DOI-based full-text acquisition, isolated from collection and ingestion."""
from __future__ import annotations

import argparse
import hashlib
import io
import ipaddress
import json
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from bs4 import BeautifulSoup
from protego import Protego
from pypdf import PdfReader

USER_AGENT = "rag-system-fulltext-trial/0.1"
MAX_BYTES = 50 * 1024 * 1024


class Denied(Exception):
    pass


class TrialDownloader:
    def __init__(self, delay: float, timeout: float):
        self.delay, self.timeout = delay, timeout
        self.robots: dict[str, Protego] = {}
        self.blocked: set[str] = set()
        self.previous: dict[str, float] = {}
        owner = self

        class Redirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                owner.allowed(newurl)
                owner.pause(newurl)
                return super().redirect_request(req, fp, code, msg, headers, newurl)

        self.opener = urllib.request.build_opener(Redirect())

    @staticmethod
    def public_url(url: str) -> str:
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("Only public HTTPS URLs are permitted")
        for address in socket.getaddrinfo(parsed.hostname, parsed.port or 443):
            if not ipaddress.ip_address(address[4][0]).is_global:
                raise ValueError("Non-public address rejected")
        return parsed.hostname

    def pause(self, url: str) -> None:
        host = urllib.parse.urlsplit(url).netloc
        wait = self.delay - (time.monotonic() - self.previous.get(host, 0))
        if wait > 0:
            time.sleep(wait)
        self.previous[host] = time.monotonic()

    def allowed(self, url: str) -> None:
        host = self.public_url(url)
        if host in self.blocked:
            raise Denied(f"Host blocked after HTTP 403/access challenge: {host}")
        parsed = urllib.parse.urlsplit(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin not in self.robots:
            self.pause(url)
            request = urllib.request.Request(origin + "/robots.txt", headers={"User-Agent": USER_AGENT})
            try:
                # Do not follow robots redirects automatically.
                class NoRedirect(urllib.request.HTTPRedirectHandler):
                    def redirect_request(self, *args, **kwargs):
                        return None
                with urllib.request.build_opener(NoRedirect()).open(request, timeout=self.timeout) as response:
                    text = response.read(1_000_001)
                    if len(text) > 1_000_000:
                        raise Denied("robots.txt exceeds size limit")
                    policy = Protego.parse(text.decode("utf-8", "replace"))
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    policy = Protego.parse("User-agent: *\nAllow: /")
                else:
                    if exc.code == 403:
                        self.blocked.add(host)
                    raise Denied(f"robots.txt HTTP {exc.code}: {host}") from exc
            self.robots[origin] = policy
        if not self.robots[origin].can_fetch(url, USER_AGENT):
            raise Denied(f"robots.txt disallows: {url}")

    def fetch(self, url: str) -> tuple[bytes, str]:
        self.allowed(url)
        self.pause(url)
        request = urllib.request.Request(url, headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/pdf,text/html;q=0.9",
        })
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                data = response.read(MAX_BYTES + 1)
                if len(data) > MAX_BYTES:
                    raise ValueError("Response exceeds 50 MB")
                return data, response.geturl()
        except urllib.error.HTTPError as exc:
            if exc.code == 403:
                self.blocked.add(urllib.parse.urlsplit(exc.url).hostname or "")
                raise Denied(f"HTTP 403: {urllib.parse.urlsplit(exc.url).hostname}") from exc
            raise


def pdf_details(data: bytes) -> dict:
    if not data.startswith(b"%PDF-"):
        raise ValueError("Response is not a PDF")
    pdf = PdfReader(io.BytesIO(data))
    if pdf.is_encrypted:
        raise ValueError("Encrypted PDF")
    if not len(pdf.pages):
        raise ValueError("PDF has no pages")
    return {"pages": len(pdf.pages), "sha256": hashlib.sha256(data).hexdigest()}


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=root / "data/metadata/documents.jsonl")
    parser.add_argument("--base-url", default="https://sci-hub.vn/")
    parser.add_argument("--output", type=Path, default=root / "data/temp/fulltext_trial")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--delay", type=float, default=3.0)
    parser.add_argument("--timeout", type=float, default=20.0)
    args = parser.parse_args()
    if args.delay < 0 or args.timeout <= 0 or (args.limit is not None and args.limit < 1):
        parser.error("Invalid timing or limit")
    latest = {}
    for line in args.manifest.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            latest[(row.get("identity"), row.get("topic_id"))] = row
    records = {}
    for row in latest.values():
        doi = str(row.get("doi") or "").strip().lower().removeprefix("https://doi.org/").removeprefix("doi:")
        if doi.startswith("10.") and "/" in doi:
            records.setdefault(doi, row)
    dois = sorted(records)
    if args.limit:
        dois = dois[:args.limit]
    args.output.mkdir(parents=True, exist_ok=True)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    log_path = args.output / f"results-{run_id}.jsonl"
    summary_path = args.output / f"summary-{run_id}.json"
    downloader = TrialDownloader(args.delay, args.timeout)
    source_host = urllib.parse.urlsplit(args.base_url).hostname
    stats = {"total": len(dois), "attempted": 0, "pdf_saved": 0,
             "existing": 0, "not_found": 0, "failed": 0, "not_attempted": 0}

    for number, doi in enumerate(dois, 1):
        row = records[doi]
        page_url = args.base_url.rstrip("/") + "/" + urllib.parse.quote(doi, safe="/")
        record = {"number": number, "doi": doi, "title": row.get("title"),
                  "request_url": page_url, "version_verified": False}
        destination = args.output / (hashlib.sha256(doi.encode()).hexdigest() + ".pdf")
        if source_host in downloader.blocked:
            record.update(result="not_attempted_source_blocked")
            stats["not_attempted"] += 1
        else:
            stats["attempted"] += 1
            try:
                if destination.exists():
                    record.update(pdf_details(destination.read_bytes()), result="existing", file_path=str(destination))
                    stats["existing"] += 1
                else:
                    data, final_url = downloader.fetch(page_url)
                    if not data.startswith(b"%PDF-"):
                        soup = BeautifulSoup(data, "html.parser")
                        candidates = []
                        for node in soup.select("iframe[src], embed[src], object[data], a[href]"):
                            value = node.get("src") or node.get("data") or node.get("href") or ""
                            if node.name != "a" or ".pdf" in value.lower():
                                link = urllib.parse.urljoin(final_url, value)
                                if link.startswith("https://") and link not in candidates:
                                    candidates.append(link)
                        if not candidates:
                            text = soup.get_text(" ", strip=True).lower()
                            if any(term in text for term in ("checking your browser", "verify you are human", "captcha")):
                                downloader.blocked.add(source_host)
                                raise Denied("Access challenge; source stopped")
                            record.update(result="no_pdf_link", page_title=soup.title.get_text(" ", strip=True) if soup.title else "")
                            stats["not_found"] += 1
                        else:
                            errors = []
                            for link in candidates[:3]:
                                try:
                                    payload, pdf_url = downloader.fetch(link)
                                    details = pdf_details(payload)
                                    data, final_url = payload, pdf_url
                                    break
                                except (OSError, ValueError, Denied) as exc:
                                    errors.append(str(exc))
                            else:
                                raise ValueError("PDF candidates failed: " + "; ".join(errors))
                    if data.startswith(b"%PDF-"):
                        record.update(pdf_details(data), result="pdf_saved_unverified",
                                      source_url=final_url, file_path=str(destination))
                        destination.write_bytes(data)
                        stats["pdf_saved"] += 1
            except Exception as exc:
                record.update(result="failed", error=str(exc))
                stats["failed"] += 1
        record["timestamp"] = datetime.now(timezone.utc).isoformat()
        with log_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
        print(json.dumps({key: record[key] for key in ("number", "doi", "result")}), flush=True)
        summary_path.write_text(json.dumps({
            "source": args.base_url, "stats": stats, "log": str(log_path),
            "collection_manifest_modified": False,
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"stats": stats, "summary": str(summary_path)}), flush=True)


if __name__ == "__main__":
    main()
