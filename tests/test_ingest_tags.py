import rag.ingestion.pipeline as pl
from rag.embeddings.encoders import DocVectors
from rag.ingestion.parsers import ParsedDoc


class FakeMetadata:
    def __init__(self):
        self.docs = {}  # sha256 -> dict

    def get_document_by_hash(self, sha):
        return self.docs.get(sha)

    def add_document(self, **kw):
        self.docs[kw["sha256"]] = {"id": kw["doc_id"], "file_name": kw["file_name"], "tags": list(kw["tags"])}

    def update_tags(self, doc_id, tags):
        for d in self.docs.values():
            if d["id"] == doc_id:
                d["tags"] = list(tags)

    def delete_document(self, doc_id):
        self.docs = {k: v for k, v in self.docs.items() if v["id"] != doc_id}


class FakeVectors:
    def __init__(self):
        self.upserts = 0

    def upsert(self, items):
        self.upserts += len(items)

    def delete_by_doc(self, doc_id):
        pass


class FakeEncoder:
    def encode_documents(self, texts):
        return [DocVectors([0.0], [1], [1.0]) for _ in texts]


def make(monkeypatch):
    monkeypatch.setattr(pl, "parse_file", lambda p: ParsedDoc(p.read_text(encoding="utf-8"), "fake"))
    monkeypatch.setattr(pl, "chunk_text", lambda text, size, overlap: [text])
    meta, vec = FakeMetadata(), FakeVectors()
    return pl.Ingestor(meta, vec, FakeEncoder(), 512, 64), meta, vec


def write(root, rel, text):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def tags_of(meta, name):
    return next(d["tags"] for d in meta.docs.values() if d["file_name"] == name)


def test_folder_names_become_tags_and_combine_with_manual_tags(tmp_path, monkeypatch):
    ing, meta, _ = make(monkeypatch)
    write(tmp_path, "Papers/Wafer Inspection/a.pdf", "A" * 80)
    write(tmp_path, "Hợp đồng 2025/b.docx", "B" * 80)
    write(tmp_path, "c.txt", "C" * 80)
    summary = ing.ingest_path(tmp_path, tags=["noi-bo"])
    assert summary == {"ingested": 3, "updated": 0, "skipped": 0, "failed": 0}
    assert tags_of(meta, "a.pdf") == ["noi-bo", "papers", "wafer-inspection"]
    assert tags_of(meta, "b.docx") == ["noi-bo", "hop-dong-2025"]
    assert tags_of(meta, "c.txt") == ["noi-bo"]


def test_rerun_skips_and_retag_updates_without_reembedding(tmp_path, monkeypatch):
    ing, meta, vec = make(monkeypatch)
    write(tmp_path, "Papers/a.pdf", "A" * 80)
    ing.ingest_path(tmp_path, use_folder_tags=False)
    assert tags_of(meta, "a.pdf") == []
    upserts = vec.upserts

    assert ing.ingest_path(tmp_path) == {"ingested": 0, "updated": 1, "skipped": 0, "failed": 0}
    assert tags_of(meta, "a.pdf") == ["papers"]
    assert ing.ingest_path(tmp_path) == {"ingested": 0, "updated": 0, "skipped": 1, "failed": 0}
    assert vec.upserts == upserts  # khong nhung lai


def test_same_content_in_two_folders_merges_tags_and_never_removes(tmp_path, monkeypatch):
    ing, meta, _ = make(monkeypatch)
    write(tmp_path, "A/x.pdf", "same" * 30)
    write(tmp_path, "B/y.pdf", "same" * 30)
    ing.ingest_path(tmp_path)
    assert len(meta.docs) == 1
    assert sorted(next(iter(meta.docs.values()))["tags"]) == ["a", "b"]
    ing.ingest_path(tmp_path / "A", use_folder_tags=False)  # khong xoa tag cu
    assert sorted(next(iter(meta.docs.values()))["tags"]) == ["a", "b"]


def test_single_file_ingest_has_no_folder_tags(tmp_path, monkeypatch):
    ing, meta, _ = make(monkeypatch)
    f = write(tmp_path, "Papers/a.pdf", "A" * 80)
    ing.ingest_path(f, tags=["x"])
    assert tags_of(meta, "a.pdf") == ["x"]
