"""Lazy retrieval; remote/local encoder configuration stays in the existing factory."""
from __future__ import annotations

import json
from pathlib import Path

from ..schemas import Evidence


class RetrievalTool:
    def __init__(self, settings, funnel=None):
        self.settings = settings
        self.funnel = funnel
        self._manifest = None

    def search(self, query: str) -> list[Evidence]:
        if self.funnel is None:
            from rag.factory import build_funnel
            self.funnel = build_funnel(self.settings)
        result = self.funnel.search(query, final_top_k=5)
        if self._manifest is None:
            self._manifest = {}
            path = Path("data/metadata/documents.jsonl")
            if path.exists():
                for line in path.read_text(encoding="utf-8").splitlines():
                    try:
                        row = json.loads(line)
                        if row.get("file_path"):
                            self._manifest[Path(row["file_path"]).name] = row
                    except (ValueError, TypeError):
                        continue
        evidence = []
        for item in result.candidates:
            meta = self._manifest.get(item.file_name, {})
            evidence.append(Evidence(evidence_id=f"chunk:{item.chunk_id}", doc_id=item.doc_id,
                                     chunk_id=item.chunk_id, chunk_index=item.chunk_index,
                                     file_name=item.file_name, text=item.text,
                                     content_scope=meta.get("content_scope", "unknown"),
                                     doi=meta.get("doi"), url=meta.get("url")))
        return evidence

