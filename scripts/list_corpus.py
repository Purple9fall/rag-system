"""Liệt kê file đã accepted trong manifest để chọn ref_docs cho benchmark.
python list_corpus.py [data/metadata/documents.jsonl] [--scope full_text|abstract_only] [--topic ID]
"""
import argparse, json
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("manifest", nargs="?", default="data/metadata/documents.jsonl")
ap.add_argument("--scope")
ap.add_argument("--topic")
a = ap.parse_args()

latest = {}
for line in Path(a.manifest).read_text(encoding="utf-8").splitlines():
    if line.strip():
        e = json.loads(line)
        latest[(e.get("identity"), e.get("topic_id"))] = e
files = {}
for e in latest.values():
    fp = e.get("file_path")
    if not fp or e.get("review_status") != "accepted":
        continue
    if a.scope and e.get("content_scope") != a.scope:
        continue
    if a.topic and e.get("topic_id") != a.topic:
        continue
    d = files.setdefault(Path(fp).name, {"title": e.get("title", ""), "scope": e.get("content_scope"), "topics": set()})
    d["topics"].add(e["topic_id"])
for name, d in sorted(files.items(), key=lambda x: x[1]["title"]):
    print(f"{name}\t{d['scope']}\t{','.join(sorted(d['topics']))}\t{d['title'][:90]}")
print(f"\n{len(files)} file")
