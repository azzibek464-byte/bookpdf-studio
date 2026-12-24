"""DOCX parser using python-docx + lxml (including real word/footnotes.xml extraction)."""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from typing import Dict, List, Optional

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph as DocxParagraph
from lxml import etree

from core.model import (
    Block,
    BookDocument,
    BookMeta,
    Chapter,
    Cite,
    ImageBlock,
    InlineRun,
    ListBlock,
    Paragraph,
    Section,
    Separator,
    TableBlock,
)
from core.parsers.utils import (
    SEPARATOR_RE,
    classify_chapter_kind,
    create_assets_dir,
    is_probable_heading,
    save_image_bytes,
)

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"


def _extract_docx_footnotes(path: Path) -> Dict[str, List[InlineRun]]:
    """Read real footnotes from word/footnotes.xml inside the DOCX archive."""
    fn_map: Dict[str, List[InlineRun]] = {}
    try:
        with zipfile.ZipFile(path, "r") as zf:
            if "word/footnotes.xml" not in zf.namelist():
                return fn_map
            xml_bytes = zf.read("word/footnotes.xml")
    except Exception:
        return fn_map

    root = etree.fromstring(xml_bytes)
    for fn in root.findall(f"{{{W_NS}}}footnote"):
        fid = fn.get(f"{{{W_NS}}}id")
        ftype = fn.get(f"{{{W_NS}}}type", "")
        if not fid or ftype in ("separator", "continuationSeparator"):
            continue
        texts = []
        for p in fn.findall(f"{{{W_NS}}}p"):
            t = "".join(p.itertext()).strip()
            if t:
                texts.append(t)
        full = " ".join(texts).strip()
        if full:
            fn_map[fid] = [InlineRun(text=full)]
    return fn_map


def parse_docx(file_path: str | Path) -> BookDocument:
    """Parse a .docx document into a BookDocument."""
    path = Path(file_path).resolve()
    doc = Document(str(path))
    assets_dir = create_assets_dir("bookpdf_docx_")
    warnings: List[str] = []

    props = doc.core_properties
    meta = BookMeta(
        title=(props.title or "").strip() or path.stem,
        author=(props.author or "").strip(),
        annotation=(props.comments or props.subject or "").strip(),
    )
    if props.created:
        meta.year = str(props.created.year)

    fn_map = _extract_docx_footnotes(path)

    # Pre-extract embedded media images keyed by relationship ID
    rel_images: Dict[str, str] = {}
    for rel_id, rel in doc.part.rels.items():
        if "image" in (rel.reltype or ""):
            try:
                blob = rel.target_part.blob
                saved = save_image_bytes(
                    blob,
                    assets_dir,
                    Path(rel.target_ref).name,
                    getattr(rel.target_part, "content_type", ""),
                )
                if saved:
                    rel_images[rel_id] = saved
            except Exception:
                continue

    chapters: List[Chapter] = []
    current_ch: Optional[Chapter] = None
    current_sec: Optional[Section] = None
    pending_list_items: List[List[InlineRun]] = []
    pending_list_ordered: bool = False

    def ensure_ch() -> Chapter:
        nonlocal current_ch
        if current_ch is None:
            current_ch = Chapter(title="Глава 1", kind="chapter")
            chapters.append(current_ch)
        return current_ch

    def add_block(b: Block):
        if current_sec is not None:
            current_sec.blocks.append(b)
        else:
            ensure_ch().blocks.append(b)

    def flush_list():
        nonlocal pending_list_items
        if pending_list_items:
            add_block(ListBlock(items=pending_list_items, ordered=pending_list_ordered))
            pending_list_items = []

    # Iterate body children in exact document order (paragraphs & tables)
    body = doc.element.body
    for child in body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            p = DocxParagraph(child, doc)
            style_name = (p.style.name or "").lower() if p.style else ""
            raw_text = p.text.strip()

            # Check for embedded images inside this paragraph
            p_images = _find_paragraph_images(child, rel_images)

            if not raw_text and not p_images:
                flush_list()
                continue

            # Headings by style
            heading_level = _detect_docx_heading_level(style_name)
            if heading_level == 0 and raw_text and not p_images:
                is_head, _k, _b = is_probable_heading(raw_text)
                if is_head:
                    heading_level = 1

            if heading_level == 1:
                flush_list()
                kind, is_bib = classify_chapter_kind(raw_text)
                current_ch = Chapter(title=raw_text, kind=kind, is_bibliography=is_bib)
                current_sec = None
                chapters.append(current_ch)
                continue
            elif heading_level in (2, 3):
                flush_list()
                ch = ensure_ch()
                current_sec = Section(title=raw_text, level=heading_level)
                ch.subsections.append(current_sec)
                continue

            if SEPARATOR_RE.match(raw_text) and not p_images:
                flush_list()
                add_block(Separator(symbol="* * *"))
                continue

            runs = _extract_docx_runs(p, fn_map)

            # Check list styles or numbering XML
            is_list, is_ordered = _is_docx_list_paragraph(child, style_name)
            if is_list and runs:
                if pending_list_items and pending_list_ordered != is_ordered:
                    flush_list()
                pending_list_ordered = is_ordered
                pending_list_items.append(runs)
                continue

            flush_list()

            if "quote" in style_name or "цитата" in style_name:
                if runs:
                    add_block(Cite(paragraphs=[Paragraph(runs=runs, no_indent=True)]))
            elif runs:
                add_block(Paragraph(runs=runs))

            for img_path in p_images:
                add_block(ImageBlock(path=img_path))

        elif tag == "tbl":
            flush_list()
            tbl = Table(child, doc)
            tb = _parse_docx_table(tbl, fn_map)
            if tb:
                add_block(tb)

    flush_list()

    if not chapters:
        warnings.append("В документе DOCX не найдено текстового содержимого.")
    elif len(chapters) == 1 and chapters[0].total_blocks() > 30:
        warnings.append(
            "В документе DOCX не найдены стили заголовков (Heading 1). "
            "Вы можете добавить главы или нажать «Авторазбивка на главы»."
        )

    return BookDocument(
        meta=meta,
        chapters=chapters,
        source_path=str(path),
        source_format="docx",
        warnings=warnings,
        assets_dir=assets_dir,
    )


def _detect_docx_heading_level(style_name: str) -> int:
    s = style_name.lower()
    if s in ("heading 1", "заголовок 1", "title", "название"):
        return 1
    if s in ("heading 2", "заголовок 2", "subtitle", "подзаголовок"):
        return 2
    if s in ("heading 3", "заголовок 3", "heading 4", "заголовок 4"):
        return 3
    m = re.match(r"^(?:heading|заголовок)\s*(\d)$", s)
    if m:
        return min(int(m.group(1)), 3)
    return 0


def _is_docx_list_paragraph(p_el, style_name: str) -> tuple[bool, bool]:
    if "list bullet" in style_name or "маркирован" in style_name:
        return True, False
    if "list number" in style_name or "нумерован" in style_name:
        return True, True
    pPr = p_el.find(f"{{{W_NS}}}pPr")
    if pPr is not None and pPr.find(f"{{{W_NS}}}numPr") is not None:
        return True, ("number" in style_name or "нумер" in style_name)
    return False, False


def _find_paragraph_images(p_el, rel_images: Dict[str, str]) -> List[str]:
    found: List[str] = []
    for blip in p_el.iter(f"{{{A_NS}}}blip"):
        rid = blip.get(f"{{{R_NS}}}embed")
        if rid and rid in rel_images:
            found.append(rel_images[rid])
    return found


def _extract_docx_runs(p: DocxParagraph, fn_map: Dict[str, List[InlineRun]]) -> List[InlineRun]:
    runs: List[InlineRun] = []
    for r in p.runs:
        r_el = r._element
        # Check for footnoteReference inside this run
        for fn_ref in r_el.findall(f"{{{W_NS}}}footnoteReference"):
            fid = fn_ref.get(f"{{{W_NS}}}id")
            if fid and fid in fn_map:
                runs.append(InlineRun(footnote_runs=fn_map[fid]))

        txt = r.text
        if not txt:
            continue
        vert = ""
        rPr = r_el.find(f"{{{W_NS}}}rPr")
        if rPr is not None:
            va = rPr.find(f"{{{W_NS}}}vertAlign")
            if va is not None:
                vert = va.get(f"{{{W_NS}}}val", "")

        runs.append(
            InlineRun(
                text=txt,
                bold=bool(r.bold),
                italic=bool(r.italic),
                strike=bool(r.font.strike) if r.font else False,
                sup=(vert == "superscript"),
                sub=(vert == "subscript"),
            )
        )
    return runs


def _parse_docx_table(tbl: Table, fn_map: Dict[str, List[InlineRun]]) -> Optional[TableBlock]:
    all_rows: List[List[List[InlineRun]]] = []
    for row in tbl.rows:
        row_cells: List[List[InlineRun]] = []
        for cell in row.cells:
            cell_runs: List[InlineRun] = []
            for p in cell.paragraphs:
                if cell_runs:
                    cell_runs.append(InlineRun(text=" "))
                cell_runs.extend(_extract_docx_runs(p, fn_map))
            row_cells.append(cell_runs)
        if any(cell_runs for cell_runs in row_cells):
            all_rows.append(row_cells)

    if not all_rows:
        return None
    if len(all_rows) >= 2:
        return TableBlock(headers=all_rows[0], rows=all_rows[1:])
    return TableBlock(headers=[], rows=all_rows)
