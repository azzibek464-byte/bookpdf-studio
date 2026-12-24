"""EPUB parser using ebooklib + BeautifulSoup4 + lxml."""

from __future__ import annotations

import posixpath
import re
from pathlib import Path
from typing import Dict, List, Optional, Set
from urllib.parse import unquote

import warnings

import ebooklib
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning
from ebooklib import epub

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

from core.model import BookDocument, BookMeta, Chapter, InlineRun
from core.parsers.html_parser import (
    extract_html_inline_runs,
    parse_html_body_into_chapters,
)
from core.parsers.utils import create_assets_dir, save_image_bytes


def _first_meta(book: epub.EpubBook, namespace: str, name: str) -> str:
    vals = book.get_metadata(namespace, name)
    if not vals:
        return ""
    texts = [str(v[0]).strip() for v in vals if v and v[0]]
    return ", ".join(texts)


def parse_epub(file_path: str | Path) -> BookDocument:
    """Parse an .epub file into a BookDocument following spine order."""
    path = Path(file_path).resolve()
    book = epub.read_epub(str(path), options={"ignore_ncx": False})
    assets_dir = create_assets_dir("bookpdf_epub_")
    warnings: List[str] = []

    meta = BookMeta(
        title=_first_meta(book, "DC", "title") or path.stem,
        author=_first_meta(book, "DC", "creator"),
        publisher=_first_meta(book, "DC", "publisher"),
        annotation=BeautifulSoup(
            _first_meta(book, "DC", "description"), "lxml"
        ).get_text(" ", strip=True),
    )

    date_val = _first_meta(book, "DC", "date")
    if date_val:
        m = re.search(r"\d{4}", date_val)
        meta.year = m.group(0) if m else date_val

    for ident_val, attrs in book.get_metadata("DC", "identifier"):
        val_str = str(ident_val or "").strip()
        if "isbn" in val_str.lower() or "isbn" in str(attrs).lower():
            meta.isbn = re.sub(r"^urn:isbn:", "", val_str, flags=re.I).strip()
            break

    # Extract all image items and detect cover image
    image_map: Dict[str, str] = {}
    cover_names: Set[str] = set()

    # Check OPF cover meta
    for _val, attrs in book.get_metadata("OPF", "cover"):
        if isinstance(attrs, dict) and attrs.get("content"):
            cover_names.add(attrs["content"].lower())

    for item in book.get_items():
        if item.get_type() in (ebooklib.ITEM_IMAGE, ebooklib.ITEM_COVER):
            raw_name = item.get_name()
            saved = save_image_bytes(
                item.get_content(),
                assets_dir,
                Path(raw_name).name,
                item.media_type or "",
            )
            if saved:
                norm = posixpath.normpath(raw_name).lstrip("/")
                image_map[norm] = saved
                image_map[Path(norm).name] = saved
                is_cover = (
                    item.get_type() == ebooklib.ITEM_COVER
                    or "cover" in (item.get_id() or "").lower()
                    or "cover" in Path(norm).stem.lower()
                    or (item.get_id() or "").lower() in cover_names
                )
                if is_cover:
                    cover_names.add(norm)
                    cover_names.add(Path(norm).name)
                    if not meta.cover_image_path:
                        meta.cover_image_path = saved

    # Gather ordered spine documents
    spine_items = []
    for item_id, _linear in book.spine:
        item = book.get_item_with_id(item_id)
        if item is not None and item.get_type() == ebooklib.ITEM_DOCUMENT:
            spine_items.append(item)
    if not spine_items:
        spine_items = [
            it for it in book.get_items_of_type(ebooklib.ITEM_DOCUMENT)
        ]

    # First pass: collect footnote definitions across all spine docs
    footnotes_map: Dict[str, List[InlineRun]] = {}
    footnote_ids: Set[str] = set()
    parsed_soups = []

    for item in spine_items:
        html_bytes = item.get_content()
        soup = BeautifulSoup(html_bytes, "lxml")
        parsed_soups.append((item, soup))

        # EPUB3 <aside epub:type="footnote" id="..."> or <div/li/p id="note...">
        for aside in soup.find_all(["aside", "div", "li", "section", "p"]):
            aid = (aside.get("id") or "").strip()
            if not aid:
                continue
            etype = (aside.get("epub:type") or "").lower()
            cls = " ".join(aside.get("class") or []).lower()
            is_fn = (
                "footnote" in etype
                or "endnote" in etype
                or "footnote" in cls
                or re.match(r"^(?:fn|note|footnote|endnote)[_-]?\d+", aid, re.I) is not None
            )
            if is_fn:
                runs = extract_html_inline_runs(aside, {})
                if runs:
                    footnotes_map[aid] = runs
                    footnote_ids.add(aid)

    # Second pass: build chapters from spine docs
    chapters: List[Chapter] = []
    for idx, (item, soup) in enumerate(parsed_soups):
        item_name = posixpath.normpath(item.get_name()).lstrip("/")
        item_dir = posixpath.dirname(item_name)

        # Skip pure cover/nav xhtml pages so cover isn't duplicated inside book block
        lower_name = item_name.lower()
        body = soup.body or soup
        plain = body.get_text(" ", strip=True)
        if ("cover" in lower_name or "titlepage" in lower_name) and len(plain) < 80:
            continue
        if "nav" in lower_name and body.find("nav") and len(plain) < 600:
            continue

        def make_resolver(base_dir: str):
            def _resolve(src: str) -> Optional[str]:
                clean_src = unquote(src.split("#", 1)[0].split("?", 1)[0])
                joined = posixpath.normpath(posixpath.join(base_dir, clean_src)).lstrip("/")
                if joined in cover_names or Path(joined).name in cover_names:
                    return None
                return image_map.get(joined) or image_map.get(Path(joined).name)
            return _resolve

        # Infer chapter title from <title> or heading or fallback
        doc_title = ""
        h = body.find(["h1", "h2"])
        if h:
            doc_title = h.get_text(" ", strip=True)
        elif soup.title and soup.title.get_text(strip=True):
            t = soup.title.get_text(strip=True)
            if t.lower() not in (meta.title.lower(), "unknown", "cover", "toc"):
                doc_title = t

        doc_chapters = parse_html_body_into_chapters(
            body=body,
            default_title=doc_title or f"Глава {len(chapters) + 1}",
            image_resolver=make_resolver(item_dir),
            footnotes_map=footnotes_map,
            skip_ids=footnote_ids,
        )
        chapters.extend(doc_chapters)

    if not chapters:
        warnings.append("В EPUB-файле не найдено текстовых глав.")

    return BookDocument(
        meta=meta,
        chapters=chapters,
        source_path=str(path),
        source_format="epub",
        warnings=warnings,
        assets_dir=assets_dir,
    )
