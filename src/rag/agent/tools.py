from __future__ import annotations

from typing import Any

from ..models import Candidate, SearchFilters

TOOL_SPECS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "search_documents",
            "description": (
                "Tim cac doan van lien quan trong kho tai lieu (loc -> hybrid -> rerank). "
                "Co the goi nhieu lan voi cau truy van khac nhau. Moi ket qua co ma nguon "
                "dang [S1], [S2]... dung de trich dan."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Cau truy van. Viet bang ngon ngu cua tai lieu.",
                    },
                    "tags": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Chi tim trong tai lieu co mot trong cac tag nay.",
                    },
                    "file_types": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Chi tim trong cac loai file nay, vi du pdf, docx.",
                    },
                    "top_k": {
                        "type": "integer",
                        "description": "So doan tra ve, 1 den 8, mac dinh 5.",
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_documents",
            "description": (
                "Liet ke tai lieu dang co trong kho (ten file, loai, ngon ngu, tag, so chunk). "
                "Dung khi chua biet kho co tai lieu nao hoac can biet tag de loc."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "tag": {"type": "string", "description": "Chi liet ke tai lieu co tag nay."},
                    "file_type": {"type": "string", "description": "Vi du pdf, docx."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_context",
            "description": (
                "Doc cac doan nam truoc va sau mot nguon da tim thay, khi doan do bi cat "
                "ngang hoac thieu ngu canh."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "ref": {"type": "string", "description": "Ma nguon, vi du S3."},
                    "window": {
                        "type": "integer",
                        "description": "So doan moi phia, 1 den 3, mac dinh 1.",
                    },
                },
                "required": ["ref"],
            },
        },
    },
]


def _str_list(value: Any) -> list[str] | None:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return None
    items = [str(v).strip() for v in value if str(v).strip()]
    return items or None


def _int(value: Any, default: int, low: int, high: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))


def _clip(text: str, limit: int) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[:limit].rstrip() + " ..."


class ToolBox:
    """Cong cu cho agent. Giu bang ma nguon [S#] -> chunk de trich dan va doc ngu canh."""

    def __init__(self, funnel, catalog, max_chars: int = 1200):
        self.funnel = funnel
        self.catalog = catalog
        self.max_chars = max_chars
        self.sources: dict[str, dict] = {}
        self._ref_by_chunk: dict[str, str] = {}

    def reset(self) -> None:
        self.sources.clear()
        self._ref_by_chunk.clear()

    def _ref_for(self, cand: Candidate) -> str:
        if cand.chunk_id in self._ref_by_chunk:
            return self._ref_by_chunk[cand.chunk_id]
        ref = f"S{len(self.sources) + 1}"
        self.sources[ref] = {
            "chunk_id": cand.chunk_id,
            "file_name": cand.file_name,
            "chunk_index": cand.chunk_index,
        }
        self._ref_by_chunk[cand.chunk_id] = ref
        return ref

    def run(self, name: str, args: dict[str, Any]) -> str:
        try:
            if name == "search_documents":
                return self._search(args)
            if name == "list_documents":
                return self._list(args)
            if name == "read_context":
                return self._read_context(args)
            return f"Cong cu khong ton tai: {name}"
        except Exception as exc:  # noqa: BLE001
            return f"Loi khi chay cong cu {name}: {exc}"

    def _search(self, args: dict[str, Any]) -> str:
        query = str(args.get("query", "")).strip()
        if not query:
            return "Thieu tham so query."
        filters = SearchFilters(
            tags=_str_list(args.get("tags")),
            file_types=_str_list(args.get("file_types")),
        )
        result = self.funnel.search(
            query, filters=filters, final_top_k=_int(args.get("top_k"), 5, 1, 8)
        )
        if result.stats.candidate_docs == 0:
            return "Bo loc khong khop tai lieu nao. Hay goi list_documents de xem tag va loai file."
        if not result.candidates:
            return "Khong tim thay doan nao phu hop."
        lines = [f"Tim thay {len(result.candidates)} doan:"]
        for cand in result.candidates:
            ref = self._ref_for(cand)
            lines.append(
                f"\n[{ref}] {cand.file_name} (chunk {cand.chunk_index})\n"
                f"{_clip(cand.text, self.max_chars)}"
            )
        return "\n".join(lines)

    def _list(self, args: dict[str, Any]) -> str:
        tag = str(args.get("tag") or "").strip() or None
        file_type = str(args.get("file_type") or "").strip() or None
        docs = self.catalog.list_documents(tag=tag, file_type=file_type)
        if not docs:
            return "Khong co tai lieu nao khop."
        lines = [f"Co {len(docs)} tai lieu (toi da 50):"]
        for d in docs:
            tags = ", ".join(d["tags"]) if d["tags"] else "khong tag"
            lines.append(
                f"- {d['file_name']} ({d['file_type']}, {d['language']}, {tags}, "
                f"{d['chunks']} chunk)"
            )
        return "\n".join(lines)

    def _read_context(self, args: dict[str, Any]) -> str:
        ref = str(args.get("ref", "")).strip().strip("[]").upper()
        source = self.sources.get(ref)
        if source is None:
            return f"Khong co nguon {ref}. Hay tim bang search_documents truoc."
        window = _int(args.get("window"), 1, 1, 3)
        chunks = self.catalog.get_neighbors(source["chunk_id"], window)
        if not chunks:
            return f"Khong doc duoc ngu canh cua {ref}."
        lines = [f"Ngu canh quanh [{ref}] ({source['file_name']}):"]
        for c in chunks:
            lines.append(f"\n(chunk {c['chunk_index']})\n{_clip(c['text'], self.max_chars)}")
        return "\n".join(lines)
