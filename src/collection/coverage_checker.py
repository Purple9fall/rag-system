"""Count latest saved full-text records per identity and topic."""
import json
from pathlib import Path

def topic_coverage(manifest: Path, topic_ids: list[str]) -> dict[str, int]:
    counts = dict.fromkeys(topic_ids, 0)
    if manifest.exists():
        entries = {}
        for line in manifest.read_text(encoding="utf-8").splitlines():
            entry = json.loads(line)
            entries[(entry.get("identity"), entry.get("topic_id"))] = entry
        for entry in entries.values():
            topic = entry.get("topic_id")
            if topic in counts and entry.get("file_path") and entry.get("content_scope") != "abstract_only":
                counts[topic] += 1
    return counts
