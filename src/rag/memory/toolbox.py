from __future__ import annotations

from typing import Any

from ..agent.tools import ToolBox
from ..models import Candidate


class RestorableToolBox(ToolBox):
    """ToolBox khoi phuc duoc bang ma nguon [S#] tu lich su va khong bao gio cap trung ma."""

    def __init__(self, funnel, catalog, max_chars: int = 1200):
        super().__init__(funnel, catalog, max_chars)
        self._next_ref = 1

    def reset(self) -> None:
        super().reset()
        self._next_ref = 1

    def _ref_for(self, cand: Candidate) -> str:
        if cand.chunk_id in self._ref_by_chunk:
            return self._ref_by_chunk[cand.chunk_id]
        ref = f"S{self._next_ref}"
        self._next_ref += 1
        self.sources[ref] = {
            "chunk_id": cand.chunk_id,
            "file_name": cand.file_name,
            "chunk_index": cand.chunk_index,
        }
        self._ref_by_chunk[cand.chunk_id] = ref
        return ref

    def restore_sources(self, sources: list[dict[str, Any]]) -> None:
        for s in sources:
            ref = str(s.get("ref", "")).upper()
            if not (ref.startswith("S") and ref[1:].isdigit() and s.get("chunk_id")):
                continue
            self.sources[ref] = {
                "chunk_id": s["chunk_id"],
                "file_name": s.get("file_name", ""),
                "chunk_index": int(s.get("chunk_index", 0)),
            }
            self._ref_by_chunk[s["chunk_id"]] = ref
            self._next_ref = max(self._next_ref, int(ref[1:]) + 1)
