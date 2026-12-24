"""Shared utilities for book parsers: encoding, chapter detection, image staging, chapter splitting."""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
from pathlib import Path
from typing import List, Optional, Tuple

from core.model import (
    Block,
    BookDocument,
    Chapter,
    ChapterKind,
    InlineRun,
    Paragraph,
)

# Headings recognized in plain text / markdown / PDF / RTF
FRONT_TITLES_RE = re.compile(
    r"^(?:предисловие|введение|пролог|от\s+автора|от\s+переводчика|от\s+издателя|"
    r"слово\s+автора|посвящение|аннотация|preface|introduction|prologue|foreword)\b\.?$",
    flags=re.IGNORECASE,
)

BACK_TITLES_RE = re.compile(
    r"^(?:эпилог|заключение|послесловие|благодарности|библиография|список\s+литературы|"
    r"использованная\s+литература|литература|примечания|комментарии|глоссарий|словарь|"
    r"приложение(?:\s+[\dIVXLCDM]+)?|об\s+авторе|epilogue|conclusion|acknowledg(?:e)?ments|"
    r"bibliography|references|notes|appendix(?:\s+[\dA-Z]+)?|about\s+the\s+author)\b.*$",
    flags=re.IGNORECASE,
)

BIBLIOGRAPHY_RE = re.compile(
    r"^(?:библиография|список\s+литературы|использованная\s+литература|литература|bibliography|references)\b",
    flags=re.IGNORECASE,
)

CHAPTER_HEADING_RE = re.compile(
    r"^(?:"
    r"(?:глава|часть|раздел|книга|том|действие|акт|песнь|урок|лекция|шаг)\s+"
    r"(?:[0-9]+|[IVXLCDM]+|перв(?:ая|ый|ое)|втор(?:ая|ой|ое)|трет(?:ья|ий|ье)|"
    r"четв[её]рт(?:ая|ый|ое)|пят(?:ая|ый|ое)|шест(?:ая|ый|ое)|седьм(?:ая|ый|ое)|"
    r"восьм(?:ая|ый|ое)|девят(?:ая|ый|ое)|десят(?:ая|ый|ое))(?:\s*[:.\-–—]\s*.*)?|"
    r"(?:chapter|part|section|book|act|lesson)\s+(?:[0-9]+|[IVXLCDM]+)(?:\s*[:.\-–—]\s*.*)?|"
    r"[IVXLCDM]{1,6}\.?\s+[А-ЯЁA-Z].{1,80}"
    r")$",
    flags=re.IGNORECASE,
)

SEPARATOR_RE = re.compile(r"^\s*(?:\*\s*\*\s*\*|[*#~\-—–=]{3,})\s*$")
BULLET_RE = re.compile(r"^\s*([•▪▫◦‣∙●○■□\-–—\*])\s+(.+)$")
ORDERED_LIST_RE = re.compile(r"^\s*(\d{1,3})[.)]\s+(.+)$")


def decode_bytes_auto(raw: bytes) -> Tuple[str, str]:
    """Decode bytes with automatic encoding detection (utf-8-sig, utf-8, cp1251, koi8-r, latin1)."""
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig"), "utf-8-sig"
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return raw.decode("utf-16"), "utf-16"
        except UnicodeDecodeError:
            pass

    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass

    for enc in ("cp1251", "koi8-r", "cp866", "latin-1"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8-replace"


def classify_chapter_kind(title: str) -> Tuple[ChapterKind, bool]:
    """Classify a chapter title into (kind, is_bibliography)."""
    clean = title.strip()
    if not clean:
        return "chapter", False
    is_bib = bool(BIBLIOGRAPHY_RE.match(clean))
    if FRONT_TITLES_RE.match(clean):
        return "front", False
    if BACK_TITLES_RE.match(clean):
        return "back", is_bib
    return "chapter", is_bib


def is_probable_heading(line: str) -> Tuple[bool, ChapterKind, bool]:
    """Check if a plain text line looks like a Russian/English chapter or section heading."""
    s = line.strip()
    if not s or len(s) > 120:
        return False, "chapter", False

    if FRONT_TITLES_RE.match(s):
        return True, "front", False
    if BACK_TITLES_RE.match(s):
        return True, "back", bool(BIBLIOGRAPHY_RE.match(s))
    if CHAPTER_HEADING_RE.match(s):
        return True, "chapter", False

    return False, "chapter", False


def create_assets_dir(prefix: str = "bookpdf_assets_") -> str:
    """Create a dedicated temporary directory for extracted book images."""
    return tempfile.mkdtemp(prefix=prefix)


def save_image_bytes(
    data: bytes,
    assets_dir: str,
    suggested_name: str = "img",
    content_type: str = "",
) -> Optional[str]:
    """Save raw image bytes into assets_dir with a safe filename (ASCII + hash)."""
    if not data:
        return None

    ext = _guess_image_ext(data, suggested_name, content_type)
    if not ext:
        return None

    digest = hashlib.sha1(data).hexdigest()[:10]
    stem = re.sub(r"[^a-zA-Z0-9_-]", "_", Path(suggested_name).stem)[:32] or "img"
    filename = f"{stem}_{digest}{ext}"
    out_path = Path(assets_dir) / filename
    out_path.write_bytes(data)
    return str(out_path.resolve())


def _guess_image_ext(data: bytes, name: str, content_type: str) -> str:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    if b"<svg" in data[:512].lower():
        return ".svg"

    ct = (content_type or "").lower()
    if "png" in ct:
        return ".png"
    if "jpeg" in ct or "jpg" in ct:
        return ".jpg"
    if "gif" in ct:
        return ".gif"
    if "svg" in ct:
        return ".svg"

    suffix = Path(name).suffix.lower()
    if suffix in (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp"):
        return ".jpg" if suffix == ".jpeg" else suffix
    return ""


def auto_split_single_chapter_book(doc: BookDocument, target_paragraphs_per_chapter: int = 35) -> int:
    """If a book has only 1 giant chapter without headings, split it into clean numbered chapters.

    First tries splitting at `***` separators; if none exist, splits by paragraph count.
    Returns the new number of chapters.
    """
    from core.model import Separator

    if len(doc.chapters) != 1:
        return len(doc.chapters)

    only = doc.chapters[0]
    blocks = only.blocks
    if len(blocks) < 12:
        return 1

    # Strategy 1: split on Separator blocks if there are at least 2 of them
    sep_indices = [i for i, b in enumerate(blocks) if isinstance(b, Separator)]
    if len(sep_indices) >= 2:
        new_chapters: List[Chapter] = []
        start = 0
        part_num = 1
        for idx in sep_indices + [len(blocks)]:
            chunk = blocks[start:idx]
            start = idx + 1
            if chunk:
                new_chapters.append(
                    Chapter(
                        title=f"Глава {part_num}",
                        kind="chapter",
                        blocks=chunk,
                    )
                )
                part_num += 1
        if len(new_chapters) >= 2:
            doc.chapters = new_chapters
            return len(doc.chapters)

    # Strategy 2: split evenly by paragraph count
    new_chapters = []
    part_num = 1
    for i in range(0, len(blocks), max(10, target_paragraphs_per_chapter)):
        chunk = blocks[i : i + max(10, target_paragraphs_per_chapter)]
        if chunk:
            new_chapters.append(
                Chapter(
                    title=f"Глава {part_num}",
                    kind="chapter",
                    blocks=chunk,
                )
            )
            part_num += 1

    if new_chapters:
        doc.chapters = new_chapters
    return len(doc.chapters)


def make_plain_paragraph(text: str, no_indent: bool = False) -> Paragraph:
    return Paragraph(runs=[InlineRun(text=text)], no_indent=no_indent)
