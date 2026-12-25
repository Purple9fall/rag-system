from pathlib import Path
from rag.ingestion import parsers

def test_parser_order_for_pdf():
    assert parsers.parser_order(".pdf")[0] == "docling"

def test_digital_pdf_selects_no_ocr(monkeypatch, tmp_path):
    path = tmp_path / "digital.pdf"
    path.write_bytes(b"%PDF-test")
    monkeypatch.setattr(parsers, "inspect_pdf", lambda p: {
        "pages": 2, "text_chars": 500, "text_pages": 2,
        "text_page_ratio": 1.0, "has_text_layer": True,
    })
    calls = []
    monkeypatch.setitem(parsers.PARSERS, "docling",
                        lambda p, enable_ocr=None: calls.append(enable_ocr) or ("x" * 100))
    result = parsers.parse_file(path)
    assert result.parser == "docling-no-ocr"
    assert calls == [False]

def test_scanned_pdf_selects_ocr(monkeypatch, tmp_path):
    path = tmp_path / "scan.pdf"
    path.write_bytes(b"%PDF-test")
    monkeypatch.setattr(parsers, "inspect_pdf", lambda p: {
        "pages": 2, "text_chars": 0, "text_pages": 0,
        "text_page_ratio": 0.0, "has_text_layer": False,
    })
    calls = []
    monkeypatch.setitem(parsers.PARSERS, "docling",
                        lambda p, enable_ocr=None: calls.append(enable_ocr) or ("x" * 100))
    result = parsers.parse_file(path)
    assert result.parser == "docling-ocr"
    assert calls == [True]
