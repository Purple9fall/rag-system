import json
import logging
from pathlib import Path
from collection.licensing import verified_reuse_license

def ingest_collection(config: dict, topic_ids: list[str] | None = None, force: bool = False) -> dict[str, int]:
    from rag.config import load_settings
    from rag.factory import build_ingestor

    manifest = config["manifest_file"]
    if not manifest.exists():
        raise FileNotFoundError(f"Collection manifest not found: {manifest}")
    selected = set(topic_ids or config["topics"])
    unknown = selected - set(config["topics"])
    if unknown:
        raise ValueError(f"Unknown topics: {sorted(unknown)}")
    ingestor = build_ingestor(load_settings())
    result = {"ingested": 0, "skipped": 0, "failed": 0, "not_accepted": 0}
    files: dict[Path, dict] = {}
    latest = {}
    for line in manifest.read_text(encoding="utf-8").splitlines():
        entry = json.loads(line)
        latest[(entry.get("identity"), entry["topic_id"])] = entry
    for entry in latest.values():
        if entry["topic_id"] not in selected:
            continue
        if (entry.get("review_status") != "accepted" or entry.get("document_type") == "preprint"
                or entry.get("content_scope") in {"sample_excerpt", "metadata_only"}
                or (entry.get("document_type") in {"journal_article", "conference_paper"}
                    and entry.get("content_scope") == "full_text"
                    and not verified_reuse_license(entry))
                or (entry.get("document_type") == "book" and entry.get("rights_status") != "approved")):
            result["not_accepted"] += 1
            continue
        if not entry.get("file_path"):
            continue
        path = config["root"] / entry["file_path"]
        scope = entry.get("content_scope") or "unknown"
        bucket = files.setdefault(path, {
            "tags": set(),
            "metadata": {
                "title": entry.get("title", ""),
                "doi": entry.get("doi", ""),
                "source_url": entry.get("source_url") or entry.get("url", ""),
                "content_scope": scope,
            },
        })
        bucket["tags"].add(entry["topic_id"])
        bucket["tags"].add(f"content_scope:{scope}")
    for path, bucket in files.items():
        if not path.is_file():
            logging.error("Missing collected file: %s", path)
            result["failed"] += 1
            continue
        status = ingestor.ingest_file(
            path,
            tags=[config["settings"]["collection_id"], *sorted(bucket["tags"])],
            language="en",
            force=force,
            document_metadata=bucket["metadata"],
        )
        result[status] += 1
    return result
