import os
import uuid

import pytest

from rag.memory.toolbox import RestorableToolBox
from rag.models import Candidate, FunnelResult, FunnelStats


class FakeFunnel:
    def __init__(self):
        self.n = 0

    def search(self, query, filters=None, final_top_k=None):
        self.n += 1
        c = Candidate(f"chunk-{self.n}", "d", self.n, 0.9, text=f"text {self.n}", file_name="a.pdf")
        return FunnelResult([c], FunnelStats(None, 1, 1, True))


class NoCatalog:
    def get_neighbors(self, chunk_id, window=1):
        return [{"chunk_index": 0, "text": f"ctx of {chunk_id}", "file_name": "a.pdf"}]

    def list_documents(self, **kw):
        return []


def test_restored_refs_are_never_reused_even_with_gaps():
    box = RestorableToolBox(FakeFunnel(), NoCatalog())
    # lich su co khoang trong: S1, S2 va S5 (S3, S4 khong duoc luu)
    box.restore_sources(
        [
            {"ref": "S1", "chunk_id": "old-1", "file_name": "a.pdf", "chunk_index": 1},
            {"ref": "S2", "chunk_id": "old-2", "file_name": "a.pdf", "chunk_index": 2},
            {"ref": "S5", "chunk_id": "old-5", "file_name": "b.pdf", "chunk_index": 5},
            {"ref": "bad", "chunk_id": "x"},
            {"ref": "S9"},
        ]
    )
    assert sorted(box.sources) == ["S1", "S2", "S5"]
    box.run("search_documents", {"query": "moi"})
    assert "S6" in box.sources and box.sources["S6"]["chunk_id"] == "chunk-1"
    # nguon cu van doc duoc ngu canh
    assert "ctx of old-5" in box.run("read_context", {"ref": "S5"})
    # tim lai chunk cu khong tao ma moi
    assert box._ref_for(Candidate("old-2", "d", 2, 0.1, file_name="a.pdf")) == "S2"


def test_reset_restarts_numbering():
    box = RestorableToolBox(FakeFunnel(), NoCatalog())
    box.run("search_documents", {"query": "a"})
    box.reset()
    assert box.sources == {}
    box.run("search_documents", {"query": "b"})
    assert list(box.sources) == ["S1"]


DSN = os.getenv("TEST_DATABASE_URL")


@pytest.mark.skipif(not DSN, reason="Dat TEST_DATABASE_URL de chay test PostgreSQL that")
def test_history_store_roundtrip_on_real_postgres():
    pytest.importorskip("psycopg")
    from pathlib import Path

    from rag.memory.history import HistoryStore
    from rag.storage.relational import PostgresStore

    PostgresStore(DSN).apply_schema(Path(__file__).resolve().parent.parent / "sql" / "schema.sql")
    store = HistoryStore(DSN)
    marker = uuid.uuid4().hex[:10]
    sid = store.create_session()
    try:
        store.add_turn(sid, f"Cau hoi {marker} 100% dung_sai", "Tra loi mot [S1]", [{"ref": "S1", "chunk_id": "c1", "cited": True}], [])
        assert store.add_turn(sid, "Cau hai", "Tra loi hai", [], [{"name": "search_documents"}]) == 2

        turns = store.get_turns(sid)
        assert [t["turn_index"] for t in turns] == [1, 2]
        assert turns[0]["sources"][0]["chunk_id"] == "c1" and turns[1]["steps"][0]["name"] == "search_documents"

        listed = next(s for s in store.list_sessions(50) if str(s["id"]) == sid)
        assert listed["turns"] == 2 and listed["title"].startswith(f"Cau hoi {marker}")

        assert store.resolve_session(sid[:8]) == sid
        assert store.resolve_session("zz") is None
        assert [h["turn_index"] for h in store.search(marker)] == [1]
        assert store.search("100% dung_sai")  # ky tu dac biet LIKE duoc escape
        assert store.search("%") == [] or all("%" in h["question"] + h["answer"] for h in store.search("%"))
    finally:
        assert store.delete_session(sid) is True
    assert store.get_turns(sid) == []
