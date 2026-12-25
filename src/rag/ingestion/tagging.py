from __future__ import annotations

import re
import unicodedata
from pathlib import Path

SKIP_NAMES = {".gitkeep", "Thumbs.db", "desktop.ini"}


def slugify(name: str) -> str:
    """'Hợp đồng 2025' -> 'hop-dong-2025'."""
    text = name.replace("đ", "d").replace("Đ", "D")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def merge_tags(*groups: list[str]) -> list[str]:
    merged: list[str] = []
    for group in groups:
        for tag in group:
            if tag and tag not in merged:
                merged.append(tag)
    return merged


def folder_tags(file: Path, root: Path) -> list[str]:
    """Moi thu muc nam giua root va file tro thanh mot tag (da slugify)."""
    try:
        parts = file.relative_to(root).parts[:-1]
    except ValueError:
        return []
    return merge_tags([slugify(p) for p in parts if not p.startswith(".")])


def list_files(path: Path) -> list[Path]:
    """Liet ke file can nap, bo qua file va thu muc an cung file rac cua he dieu hanh."""
    if path.is_file():
        return [path]
    files = []
    for p in sorted(path.rglob("*")):
        if not p.is_file() or p.name in SKIP_NAMES:
            continue
        if any(part.startswith(".") for part in p.relative_to(path).parts):
            continue
        files.append(p)
    return files
