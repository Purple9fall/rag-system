import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "apply_lc_patches.py"
spec = importlib.util.spec_from_file_location("apply_lc_patches", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def fake_repo(root: Path, drift: bool = False) -> None:
    files = {
        "src/rag/models.py": 'class C:\n    file_name: str = ""\n    rerank_score: float | None = None\n\n\n'
                             'class F:\n    created_before: datetime | None = None\n\n    def is_empty(self) -> bool:\n        pass\n',
        "src/rag/storage/relational.py": '        if f.tags:\n            clauses.append("tags && %s::text[]")\n            params.append(f.tags)\n'
                                         '"""\nSELECT c.id, c.doc_id, c.chunk_index, c.text, d.file_name\nFROM x"""\n',
        "src/rag/retrieval/funnel.py": '            hit.file_name = row["file_name"]\n',
        "src/rag/agent/tools.py": '        filters = SearchFilters(\n            tags=_str_list(args.get("tags")),\n'
                                  '            file_types=_str_list(args.get("file_types")),\n        )\n'
                                  '            lines.append(\n                f"\\n[{ref}] {cand.file_name} (chunk {cand.chunk_index})\\n"\n                f"x"\n            )\n',
        "pyproject.toml": 'dev = ["pytest>=8"]\nui = ["chainlit>=2.0,<3"]\n',
        "src/rag/config.py": 'final_top_k=int(_str("FINAL_TOP_K", "50")),\n',
    }
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("# đã sửa tay\n" + text if drift and rel.endswith("funnel.py") else text, encoding="utf-8")


def test_patches_dry_run_apply_and_idempotent(tmp_path, monkeypatch, capsys):
    fake_repo(tmp_path)
    monkeypatch.setattr(mod, "ROOT", tmp_path)
    before = (tmp_path / "src/rag/models.py").read_text()
    assert mod.run(mod.PATCHES + mod.OPTIONAL, apply=False) == 0
    assert (tmp_path / "src/rag/models.py").read_text() == before  # dry-run không sửa gì
    assert mod.run(mod.PATCHES + mod.OPTIONAL, apply=True) == 0
    models = (tmp_path / "src/rag/models.py").read_text()
    assert "tags: list[str] = field(default_factory=list)" in models and "tags_match_all: bool = False" in models
    assert "@>" in (tmp_path / "src/rag/storage/relational.py").read_text()
    assert "d.file_name, d.tags" in (tmp_path / "src/rag/storage/relational.py").read_text()
    assert "tags_match_all=True" in (tmp_path / "src/rag/agent/tools.py").read_text()
    assert "CHỈ ABSTRACT" in (tmp_path / "src/rag/agent/tools.py").read_text()
    assert '"FINAL_TOP_K", "5"' in (tmp_path / "src/rag/config.py").read_text()
    snapshot = {p: p.read_text() for p in tmp_path.rglob("*") if p.is_file()}
    assert mod.run(mod.PATCHES + mod.OPTIONAL, apply=True) == 0  # chạy lại không đổi gì
    assert snapshot == {p: p.read_text() for p in tmp_path.rglob("*") if p.is_file()}


def test_patch_fails_loudly_when_file_missing_or_drifted(tmp_path, monkeypatch, capsys):
    fake_repo(tmp_path)
    (tmp_path / "src/rag/retrieval/funnel.py").write_text("khác hẳn\n")
    monkeypatch.setattr(mod, "ROOT", tmp_path)
    assert mod.run(mod.PATCHES, apply=True) == 1
    assert "khớp 0 lần" in capsys.readouterr().out
    (tmp_path / "pyproject.toml").unlink()
    assert mod.run(mod.PATCHES, apply=True) == 2
