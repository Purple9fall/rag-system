"""Test public ResearchGate VoR acquisition without changing the collection manifest."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from collection.config_loader import DEFAULT_CONFIG, load_collection
from collection.pipeline import Collector
from collection.researchgate import try_researchgate_fulltext


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--topic")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    config = load_collection(args.config)
    if args.topic and args.topic not in config["topics"]:
        parser.error("Unknown topic")
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    source = next(s for s in config["sources"] if s["id"] == "crossref")
    if not source.get("researchgate_fallback", {}).get("enabled"):
        parser.error("ResearchGate fallback is disabled in sources.yaml")
    latest = {}
    for line in config["manifest_file"].read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            latest[(row.get("identity"), row.get("topic_id"))] = row
    unique = {}
    for row in latest.values():
        if (row.get("doi") and row.get("document_type") == "journal_article"
                and row.get("journal_allowlisted") and (not args.topic or row.get("topic_id") == args.topic)):
            unique.setdefault(row["doi"].lower(), row)
    records = [unique[doi] for doi in sorted(unique)]
    if args.limit:
        records = records[:args.limit]
    output = args.output or config["temp_dir"] / "researchgate_trial"
    output.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    log_path = output / f"results-{stamp}.jsonl"
    summary_path = output / f"summary-{stamp}.json"
    collector = Collector(config)
    counts = Counter()
    fetch_calls = []
    original_fetch = collector._fetch
    def fetch(url, policy):
        fetch_calls.append(url)
        return original_fetch(url, policy)
    collector._fetch = fetch

    for number, original in enumerate(records, 1):
        record = copy.deepcopy(original)
        success = try_researchgate_fulltext(collector, record, source)
        status = record.get("researchgate_status", "ineligible")
        counts[status] += 1
        result = {"number": number, "doi": original["doi"], "result": status,
                  "researchgate_lookup_url": record.get("researchgate_lookup_url")}
        if success:
            data = record["content"]
            path = output / (hashlib.sha256(data).hexdigest() + ".pdf")
            if not path.exists():
                path.write_bytes(data)
            result.update(file_path=str(path), source_url=record["source_url"],
                          full_text_version_label=record["full_text_version_label"],
                          full_text_version_evidence=record["full_text_version_evidence"],
                          pdf_page_count=record["pdf_page_count"])
        if not success:
            result["errors"] = [error for error in record.get("retrieval_errors", [])
                                if error.startswith("researchgate:") or error.startswith("researchgate PDF:")]
        with log_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(result, ensure_ascii=False) + "\n")
        if status != "not_attempted_source_blocked" or number == len(records):
            print(json.dumps({"number": number, "doi": result["doi"], "result": status}), flush=True)

    summary = {"total_dois": len(records), "outcomes": dict(counts),
               "fetch_attempts_excluding_robots": len(fetch_calls),
               "vor_pdfs_saved": counts.get("vor_pdf_retrieved", 0),
               "manifest_modified": False, "log": str(log_path),
               "coverage_measurable": not any(counts.get(status) for status in (
                   "not_attempted_source_blocked", "access_denied", "lookup_failed"))}
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({**summary, "summary": str(summary_path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
