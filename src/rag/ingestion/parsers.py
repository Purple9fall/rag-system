from __future__ import annotations

"""Adaptive document parsing for rag-system.

PDF strategy:
1. Inspect text layer with pypdf.
2. Digital/text PDF -> Docling with OCR disabled.
3. Scanned/image PDF -> Docling with OCR enabled.
4. If Docling fails or yields too little text, try Unstructured then Tika.

The Docling converter is cached by OCR mode so settings do not leak between files.
All optional Docling knobs are set only when supported by the installed version.
"""
import logging
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

log = logging.getLogger(__name__)

MIN_CHARS = int(os.getenv("INGEST_MIN_CHARS", "50"))
PDF_TEXT_MIN_CHARS = int(os.getenv("PDF_TEXT_MIN_CHARS", "80"))
PDF_TEXT_MIN_RATIO = float(os.getenv("PDF_TEXT_MIN_RATIO", "0.15"))
DOCLING_IMAGE_SCALE = float(os.getenv("DOCLING_IMAGE_SCALE", "1.0"))
DOCLING_NUM_THREADS = int(os.getenv("DOCLING_NUM_THREADS", "2"))
DOCLING_LAYOUT_BATCH_SIZE = int(os.getenv("DOCLING_LAYOUT_BATCH_SIZE", "1"))
DOCLING_OCR_BATCH_SIZE = int(os.getenv("DOCLING_OCR_BATCH_SIZE", "1"))
DOCLING_TABLE_BATCH_SIZE = int(os.getenv("DOCLING_TABLE_BATCH_SIZE", "1"))
DOCLING_FORCE_CPU = os.getenv("DOCLING_FORCE_CPU", "false").lower() in {"1", "true", "yes"}

DOCLING_EXT = {
    ".pdf", ".docx", ".pptx", ".xlsx", ".html", ".htm", ".md",
    ".png", ".jpg", ".jpeg", ".tiff",
}
UNSTRUCTURED_EXT = {
    ".doc", ".ppt", ".rtf", ".odt", ".epub", ".eml", ".msg",
    ".txt", ".csv", ".xml",
}

@dataclass
class ParsedDoc:
    text: str
    parser: str

_docling_converters: dict[bool, object] = {}

def inspect_pdf(path: Path) -> dict[str, int | float | bool]:
    """Estimate whether a PDF has a usable text layer without rendering pages."""
    try:
        from pypdf import PdfReader
        reader = PdfReader(str(path))
        page_count = len(reader.pages)
        lengths = []
        for page in reader.pages:
            try:
                lengths.append(len((page.extract_text() or "").strip()))
            except Exception:
                lengths.append(0)
        total = sum(lengths)
        nonempty = sum(n > 0 for n in lengths)
        ratio = nonempty / max(page_count, 1)
        return {
            "pages": page_count,
            "text_chars": total,
            "text_pages": nonempty,
            "text_page_ratio": ratio,
            "has_text_layer": total >= PDF_TEXT_MIN_CHARS and ratio >= PDF_TEXT_MIN_RATIO,
        }
    except Exception as exc:
        log.warning("PDF inspection failed for %s; choosing OCR path: %s", path.name, exc)
        return {"pages": 0, "text_chars": 0, "text_pages": 0,
                "text_page_ratio": 0.0, "has_text_layer": False}

def _set_if_supported(obj: object, name: str, value: object) -> None:
    if hasattr(obj, name):
        try:
            setattr(obj, name, value)
        except Exception as exc:
            log.debug("Cannot set Docling option %s: %s", name, exc)

def _build_docling_converter(enable_ocr: bool):
    from docling.document_converter import DocumentConverter, PdfFormatOption
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions

    options = PdfPipelineOptions()
    _set_if_supported(options, "do_ocr", enable_ocr)
    _set_if_supported(options, "do_table_structure", True)
    _set_if_supported(options, "images_scale", DOCLING_IMAGE_SCALE)
    _set_if_supported(options, "generate_page_images", False)
    _set_if_supported(options, "generate_picture_images", False)

    # Docling releases expose these knobs in slightly different versions.
    _set_if_supported(options, "layout_batch_size", max(1, DOCLING_LAYOUT_BATCH_SIZE))
    _set_if_supported(options, "ocr_batch_size", max(1, DOCLING_OCR_BATCH_SIZE))
    _set_if_supported(options, "table_batch_size", max(1, DOCLING_TABLE_BATCH_SIZE))

    try:
        from docling.datamodel.accelerator_options import AcceleratorOptions, AcceleratorDevice
        accelerator = AcceleratorOptions(
            num_threads=max(1, DOCLING_NUM_THREADS),
            device=AcceleratorDevice.CPU if DOCLING_FORCE_CPU else AcceleratorDevice.AUTO,
        )
        _set_if_supported(options, "accelerator_options", accelerator)
    except (ImportError, AttributeError, TypeError):
        pass

    return DocumentConverter(
        format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_options=options)
        }
    )

def parse_docling(path: Path, enable_ocr: bool | None = None) -> str:
    global _docling_converters
    # Non-PDF formats use Docling defaults. PDF converter is cached per OCR mode.
    if path.suffix.lower() == ".pdf":
        if enable_ocr is None:
            enable_ocr = not bool(inspect_pdf(path)["has_text_layer"])
        if enable_ocr not in _docling_converters:
            _docling_converters[enable_ocr] = _build_docling_converter(enable_ocr)
        converter = _docling_converters[enable_ocr]
    else:
        if "default" not in _docling_converters:
            from docling.document_converter import DocumentConverter
            _docling_converters["default"] = DocumentConverter()
        converter = _docling_converters["default"]
    result = converter.convert(str(path))
    return result.document.export_to_markdown()

def parse_unstructured(path: Path) -> str:
    from unstructured.partition.auto import partition
    elements = partition(filename=str(path))
    return "\n\n".join(el.text for el in elements if getattr(el, "text", None))

def parse_tika(path: Path) -> str:
    from tika import parser
    parsed = parser.from_file(str(path))
    return (parsed.get("content") or "").strip()

PARSERS: dict[str, Callable] = {
    "docling": parse_docling,
    "unstructured": parse_unstructured,
    "tika": parse_tika,
}

def parser_order(ext: str) -> list[str]:
    if ext in DOCLING_EXT:
        return ["docling", "unstructured", "tika"]
    if ext in UNSTRUCTURED_EXT:
        return ["unstructured", "tika"]
    return ["tika", "unstructured"]

def parse_file(path: Path) -> ParsedDoc:
    """Parse with adaptive PDF OCR selection and resilient parser fallback."""
    errors: list[str] = []
    ext = path.suffix.lower()
    attempts: list[tuple[str, bool | None]] = []

    if ext == ".pdf":
        report = inspect_pdf(path)
        use_ocr = not bool(report["has_text_layer"])
        log.info(
            "PDF analysis %s: pages=%s text_chars=%s text_page_ratio=%.2f strategy=%s",
            path.name, report["pages"], report["text_chars"],
            float(report["text_page_ratio"]), "OCR" if use_ocr else "text/no-OCR",
        )
        attempts.append(("docling", use_ocr))
        # If text extraction was misleading, try the opposite OCR mode once.
        attempts.append(("docling", not use_ocr))
        attempts.extend((name, None) for name in ["unstructured", "tika"])
    else:
        attempts.extend((name, None) for name in parser_order(ext))

    seen: set[tuple[str, bool | None]] = set()
    for name, ocr in attempts:
        if (name, ocr) in seen:
            continue
        seen.add((name, ocr))
        try:
            if name == "docling" and ext == ".pdf":
                text = PARSERS[name](path, enable_ocr=ocr)
                label = f"docling-{'ocr' if ocr else 'no-ocr'}"
            else:
                text = PARSERS[name](path)
                label = name
            if len(text.strip()) >= MIN_CHARS:
                return ParsedDoc(text=text, parser=label)
            errors.append(f"{label}: content too short ({len(text.strip())} chars)")
        except Exception as exc:  # parser fallback is intentional
            label = f"{name}-{'ocr' if ocr else 'no-ocr'}" if name == "docling" and ext == ".pdf" else name
            errors.append(f"{label}: {exc}")
            log.warning("Parser %s failed for %s: %s", label, path.name, exc)

    raise ValueError(f"No parser could read {path.name}: {'; '.join(errors)}")
