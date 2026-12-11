from pathlib import Path

from rag.ingestion.tagging import folder_tags, list_files, merge_tags, slugify


def test_slugify_vietnamese_and_symbols():
    assert slugify("Hợp đồng 2025") == "hop-dong-2025"
    assert slugify("Đề án_Quý 3 (bản cuối)") == "de-an-quy-3-ban-cuoi"
    assert slugify("  ### ") == ""


def test_folder_tags_use_every_folder_between_root_and_file():
    root = Path("data/raw")
    assert folder_tags(root / "Papers" / "Wafer Inspection" / "a.pdf", root) == [
        "papers",
        "wafer-inspection",
    ]
    assert folder_tags(root / "a.pdf", root) == []
    assert folder_tags(Path("other") / "a.pdf", root) == []


def test_folder_tags_skip_hidden_and_duplicates():
    root = Path("r")
    assert folder_tags(root / ".cache" / "Papers" / "papers" / "a.pdf", root) == ["papers"]


def test_merge_tags_keeps_order_and_removes_duplicates():
    assert merge_tags(["a", "b"], ["b", "c"], [""]) == ["a", "b", "c"]


def test_list_files_skips_hidden_and_os_junk(tmp_path):
    for rel in ["a.pdf", "Sub/b.docx", ".git/x.txt", "Sub/Thumbs.db", ".gitkeep", ".hidden/c.pdf"]:
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x")
    names = [str(p.relative_to(tmp_path)).replace("\\", "/") for p in list_files(tmp_path)]
    assert names == ["Sub/b.docx", "a.pdf"]
    assert list_files(tmp_path / "a.pdf") == [tmp_path / "a.pdf"]
