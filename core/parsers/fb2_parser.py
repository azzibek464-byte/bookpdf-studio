"""High-fidelity FB2 and FB2.ZIP parser ignoring XML namespaces."""

from __future__ import annotations

import base64
import re
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from lxml import etree

from core.model import (
    Block,
    BookDocument,
    BookMeta,
    Chapter,
    Cite,
    Epigraph,
    ImageBlock,
    InlineRun,
    Paragraph,
    Poem,
    Section,
    Separator,
    TableBlock,
)
from core.parsers.utils import (
    classify_chapter_kind,
    create_assets_dir,
    save_image_bytes,
)


def _local(tag) -> str:
    if not isinstance(tag, str):
        return ""
    if "}" in tag:
        return tag.rsplit("}", 1)[1].lower()
    return tag.lower()


def _attr_ci(elem, local_name: str) -> str:
    target = local_name.lower()
    for k, v in elem.attrib.items():
        lk = k.rsplit("}", 1)[-1].lower() if "}" in k else k.lower()
        if lk == target:
            return v or ""
    return ""


def _child_by_local(elem, name: str):
    target = name.lower()
    for child in elem:
        if _local(child.tag) == target:
            return child
    return None


def _children_by_local(elem, name: str) -> List:
    target = name.lower()
    return [c for c in elem if _local(c.tag) == target]


def _plain_text(elem) -> str:
    return re.sub(r"\s+", " ", "".join(elem.itertext())).strip()


def _load_fb2_bytes(path: Path) -> bytes:
    name_lower = path.name.lower()
    if name_lower.endswith(".zip") or zipfile.is_zipfile(path):
        with zipfile.ZipFile(path, "r") as zf:
            fb2_names = [n for n in zf.namelist() if n.lower().endswith(".fb2")]
            if not fb2_names:
                fb2_names = [n for n in zf.namelist() if not n.endswith("/")]
            if not fb2_names:
                raise ValueError("ZIP-архив не содержит файла .fb2.")
            return zf.read(fb2_names[0])
    return path.read_bytes()


def parse_fb2(file_path: str | Path) -> BookDocument:
    """Parse an .fb2 or .fb2.zip file into a BookDocument."""
    path = Path(file_path).resolve()
    raw = _load_fb2_bytes(path)

    parser = etree.XMLParser(recover=True, resolve_entities=False, huge_tree=True)
    root = etree.fromstring(raw, parser=parser)
    if root is None:
        raise ValueError(f"Не удалось разобрать XML-структуру файла: {path.name}")

    assets_dir = create_assets_dir("bookpdf_fb2_")
    warnings: List[str] = []

    # 1. Extract all <binary> assets
    binaries: Dict[str, str] = {}
    for bin_el in _children_by_local(root, "binary"):
        bid = _attr_ci(bin_el, "id").strip()
        ctype = _attr_ci(bin_el, "content-type")
        b64 = "".join(bin_el.itertext()).strip()
        if not bid or not b64:
            continue
        try:
            img_bytes = base64.b64decode(b64, validate=False)
            saved = save_image_bytes(img_bytes, assets_dir, bid, ctype)
            if saved:
                binaries[bid] = saved
                binaries[bid.lstrip("#")] = saved
        except Exception:
            warnings.append(f"Не удалось декодировать встроенное изображение «{bid}».")

    # 2. Metadata (<description>)
    meta = BookMeta(title=path.stem)
    cover_ids: set[str] = set()
    desc = _child_by_local(root, "description")
    if desc is not None:
        _parse_description(desc, meta, binaries, cover_ids)

    # 3. Bodies: main body vs notes/comments bodies
    bodies = _children_by_local(root, "body")
    main_bodies = []
    notes_map: Dict[str, List[InlineRun]] = {}

    for body in bodies:
        bname = _attr_ci(body, "name").strip().lower()
        if bname in ("notes", "comments", "footnotes"):
            _collect_notes_body(body, notes_map)
        else:
            main_bodies.append(body)

    if not main_bodies and bodies:
        main_bodies = [bodies[0]]

    # 4. Parse chapters from main bodies
    chapters: List[Chapter] = []
    ctx = _FB2Context(binaries=binaries, cover_ids=cover_ids, notes_map=notes_map)

    for body in main_bodies:
        body_sections = _children_by_local(body, "section")
        # Collect any body-level epigraphs before first section
        body_epigraphs: List[Block] = []
        for child in body:
            lt = _local(child.tag)
            if lt == "epigraph":
                body_epigraphs.append(_parse_epigraph(child, ctx))
            elif lt == "section":
                break

        if body_sections:
            for idx, sec in enumerate(body_sections):
                ch = _parse_top_section(sec, ctx)
                if idx == 0 and body_epigraphs:
                    ch.blocks = body_epigraphs + ch.blocks
                if ch.blocks or ch.subsections or ch.title:
                    chapters.append(ch)
        else:
            # Body without <section> tags
            blocks = _parse_flow_children(body, ctx)
            if blocks:
                chapters.append(
                    Chapter(
                        title=meta.title or "Текст книги",
                        kind="chapter",
                        blocks=blocks,
                    )
                )

    if not chapters:
        warnings.append("В файле FB2 не найдено текстовых разделов.")

    return BookDocument(
        meta=meta,
        chapters=chapters,
        source_path=str(path),
        source_format="fb2",
        warnings=warnings,
        assets_dir=assets_dir,
    )


class _FB2Context:
    def __init__(
        self,
        binaries: Dict[str, str],
        cover_ids: set[str],
        notes_map: Dict[str, List[InlineRun]],
    ):
        self.binaries = binaries
        self.cover_ids = cover_ids
        self.notes_map = notes_map


def _parse_person(person_el) -> str:
    parts = []
    for tag in ("first-name", "middle-name", "last-name"):
        el = _child_by_local(person_el, tag)
        if el is not None:
            txt = _plain_text(el)
            if txt:
                parts.append(txt)
    if not parts:
        nick = _child_by_local(person_el, "nickname")
        if nick is not None:
            return _plain_text(nick)
    return " ".join(parts)


def _parse_description(desc, meta: BookMeta, binaries: Dict[str, str], cover_ids: set[str]):
    ti = _child_by_local(desc, "title-info")
    if ti is not None:
        bt = _child_by_local(ti, "book-title")
        if bt is not None and _plain_text(bt):
            meta.title = _plain_text(bt)

        authors = [_parse_person(a) for a in _children_by_local(ti, "author")]
        authors = [a for a in authors if a]
        if authors:
            meta.author = ", ".join(authors)

        translators = [_parse_person(t) for t in _children_by_local(ti, "translator")]
        translators = [t for t in translators if t]
        if translators:
            meta.translator = ", ".join(translators)

        ann = _child_by_local(ti, "annotation")
        if ann is not None:
            ann_paras = [_plain_text(p) for p in _children_by_local(ann, "p")]
            ann_paras = [p for p in ann_paras if p]
            if ann_paras:
                meta.annotation = "\n\n".join(ann_paras)
            else:
                meta.annotation = _plain_text(ann)

        date_el = _child_by_local(ti, "date")
        if date_el is not None:
            dtxt = _plain_text(date_el) or _attr_ci(date_el, "value")
            if dtxt:
                meta.year = dtxt[:4] if re.match(r"^\d{4}", dtxt) else dtxt

        cp = _child_by_local(ti, "coverpage")
        if cp is not None:
            for img in _children_by_local(cp, "image"):
                href = _attr_ci(img, "href").lstrip("#")
                if href:
                    cover_ids.add(href)
                    if not meta.cover_image_path and href in binaries:
                        meta.cover_image_path = binaries[href]

    pi = _child_by_local(desc, "publish-info")
    if pi is not None:
        for xml_tag, attr_name in (
            ("publisher", "publisher"),
            ("city", "city"),
            ("year", "year"),
            ("isbn", "isbn"),
        ):
            el = _child_by_local(pi, xml_tag)
            if el is not None:
                val = _plain_text(el)
                if val:
                    setattr(meta, attr_name, val)


def _collect_notes_body(body, notes_map: Dict[str, List[InlineRun]]):
    empty_ctx = _FB2Context(binaries={}, cover_ids=set(), notes_map={})

    def walk(elem):
        for sec in _children_by_local(elem, "section"):
            sid = _attr_ci(sec, "id").strip()
            if sid:
                runs: List[InlineRun] = []
                for child in sec:
                    lt = _local(child.tag)
                    if lt == "title":
                        continue
                    elif lt == "p":
                        if runs:
                            runs.append(InlineRun(text=" "))
                        runs.extend(_parse_inline_runs(child, empty_ctx))
                if runs:
                    notes_map[sid] = runs
            walk(sec)

    walk(body)


def _extract_title_text(section_el) -> str:
    title_el = _child_by_local(section_el, "title")
    if title_el is None:
        return ""
    parts = []
    for child in title_el:
        if _local(child.tag) == "p":
            t = _plain_text(child)
            if t:
                parts.append(t)
    if parts:
        return ". ".join(parts)
    return _plain_text(title_el)


def _parse_top_section(sec_el, ctx: _FB2Context) -> Chapter:
    title = _extract_title_text(sec_el)
    kind, is_bib = classify_chapter_kind(title)

    blocks: List[Block] = []
    subsections: List[Section] = []

    for child in sec_el:
        lt = _local(child.tag)
        if lt == "title":
            continue
        elif lt == "section":
            subsections.append(_parse_subsection(child, ctx, level=2))
        else:
            parsed = _parse_block_element(child, ctx)
            if parsed is not None:
                blocks.append(parsed)

    # If a top-level wrapper section has only subsections and no own title/blocks, keep clean title
    if not title and subsections and not blocks:
        title = subsections[0].title or "Раздел"

    return Chapter(
        title=title or "Без названия",
        kind=kind,
        blocks=blocks,
        subsections=subsections,
        is_bibliography=is_bib,
    )


def _parse_subsection(sec_el, ctx: _FB2Context, level: int = 2) -> Section:
    title = _extract_title_text(sec_el)
    blocks: List[Block] = []
    subsections: List[Section] = []

    for child in sec_el:
        lt = _local(child.tag)
        if lt == "title":
            continue
        elif lt == "section":
            subsections.append(_parse_subsection(child, ctx, level=min(level + 1, 3)))
        else:
            parsed = _parse_block_element(child, ctx)
            if parsed is not None:
                blocks.append(parsed)

    return Section(title=title, level=level, blocks=blocks, subsections=subsections)


def _parse_flow_children(parent, ctx: _FB2Context) -> List[Block]:
    blocks: List[Block] = []
    for child in parent:
        lt = _local(child.tag)
        if lt == "title":
            continue
        b = _parse_block_element(child, ctx)
        if b is not None:
            blocks.append(b)
    return blocks


def _parse_block_element(elem, ctx: _FB2Context) -> Optional[Block]:
    lt = _local(elem.tag)
    if lt == "p":
        # Check if paragraph contains ONLY an inline image
        children = list(elem)
        if len(children) == 1 and _local(children[0].tag) == "image" and not (elem.text or "").strip():
            return _parse_image(children[0], ctx)
        runs = _parse_inline_runs(elem, ctx)
        if runs:
            return Paragraph(runs=runs)
        return None
    if lt == "subtitle":
        txt = _plain_text(elem)
        if txt:
            return Paragraph(
                runs=[InlineRun(text=txt, bold=True)],
                align="center",
                no_indent=True,
            )
        return None
    if lt == "empty-line":
        return Separator(symbol="* * *")
    if lt == "epigraph":
        return _parse_epigraph(elem, ctx)
    if lt == "cite":
        return _parse_cite(elem, ctx)
    if lt == "poem":
        return _parse_poem(elem, ctx)
    if lt == "table":
        return _parse_table(elem, ctx)
    if lt == "image":
        return _parse_image(elem, ctx)
    return None


def _parse_epigraph(elem, ctx: _FB2Context) -> Epigraph:
    paras: List[Paragraph] = []
    authors: List[str] = []
    for child in elem:
        lt = _local(child.tag)
        if lt == "p":
            runs = _parse_inline_runs(child, ctx)
            if runs:
                paras.append(Paragraph(runs=runs, no_indent=True))
        elif lt == "poem":
            poem = _parse_poem(child, ctx)
            for st in poem.stanzas:
                for line in st:
                    paras.append(Paragraph(runs=line, no_indent=True))
        elif lt == "text-author":
            t = _plain_text(child)
            if t:
                authors.append(t)
    return Epigraph(paragraphs=paras, author=", ".join(authors))


def _parse_cite(elem, ctx: _FB2Context) -> Cite:
    paras: List[Paragraph] = []
    authors: List[str] = []
    for child in elem:
        lt = _local(child.tag)
        if lt == "p":
            runs = _parse_inline_runs(child, ctx)
            if runs:
                paras.append(Paragraph(runs=runs, no_indent=True))
        elif lt == "text-author":
            t = _plain_text(child)
            if t:
                authors.append(t)
    return Cite(paragraphs=paras, author=", ".join(authors))


def _parse_poem(elem, ctx: _FB2Context) -> Poem:
    title = ""
    stanzas: List[List[List[InlineRun]]] = []
    authors: List[str] = []

    for child in elem:
        lt = _local(child.tag)
        if lt == "title":
            title = _plain_text(child)
        elif lt == "stanza":
            lines: List[List[InlineRun]] = []
            for v in child:
                if _local(v.tag) == "v":
                    runs = _parse_inline_runs(v, ctx)
                    if runs:
                        lines.append(runs)
            if lines:
                stanzas.append(lines)
        elif lt == "text-author":
            t = _plain_text(child)
            if t:
                authors.append(t)
    return Poem(title=title, stanzas=stanzas, author=", ".join(authors))


def _parse_table(elem, ctx: _FB2Context) -> Optional[TableBlock]:
    headers: List[List[InlineRun]] = []
    rows: List[List[List[InlineRun]]] = []
    for tr in _children_by_local(elem, "tr"):
        th_cells = _children_by_local(tr, "th")
        td_cells = _children_by_local(tr, "td")
        if th_cells and not headers and not td_cells:
            headers = [_parse_inline_runs(c, ctx) for c in th_cells]
        else:
            row = [_parse_inline_runs(c, ctx) for c in tr if _local(c.tag) in ("td", "th")]
            if row:
                rows.append(row)
    if not headers and not rows:
        return None
    return TableBlock(headers=headers, rows=rows)


def _parse_image(elem, ctx: _FB2Context) -> Optional[ImageBlock]:
    href = _attr_ci(elem, "href").lstrip("#")
    if not href or href in ctx.cover_ids:
        # Never duplicate cover image into book block
        return None
    img_path = ctx.binaries.get(href)
    if not img_path:
        return None
    title = _attr_ci(elem, "title")
    alt = _attr_ci(elem, "alt")
    return ImageBlock(path=img_path, caption=title, alt=alt)


def _parse_inline_runs(
    elem,
    ctx: _FB2Context,
    *,
    bold: bool = False,
    italic: bool = False,
    strike: bool = False,
    sup: bool = False,
    sub: bool = False,
    code: bool = False,
) -> List[InlineRun]:
    runs: List[InlineRun] = []

    def add_text(txt: Optional[str]):
        if not txt:
            return
        cleaned = re.sub(r"[ \t\r\n]+", " ", txt)
        if not cleaned:
            return
        runs.append(
            InlineRun(
                text=cleaned,
                bold=bold,
                italic=italic,
                strike=strike,
                sup=sup,
                sub=sub,
                code=code,
            )
        )

    add_text(elem.text)

    for child in elem:
        lt = _local(child.tag)
        if lt == "a":
            href = _attr_ci(child, "href").lstrip("#")
            link_type = _attr_ci(child, "type").lower()
            if href and href in ctx.notes_map and (link_type == "note" or not link_type):
                runs.append(InlineRun(footnote_runs=ctx.notes_map[href]))
            else:
                runs.extend(
                    _parse_inline_runs(
                        child, ctx, bold=bold, italic=italic, strike=strike, sup=sup, sub=sub, code=code
                    )
                )
        elif lt == "strong":
            runs.extend(
                _parse_inline_runs(
                    child, ctx, bold=True, italic=italic, strike=strike, sup=sup, sub=sub, code=code
                )
            )
        elif lt == "emphasis":
            runs.extend(
                _parse_inline_runs(
                    child, ctx, bold=bold, italic=True, strike=strike, sup=sup, sub=sub, code=code
                )
            )
        elif lt == "strikethrough":
            runs.extend(
                _parse_inline_runs(
                    child, ctx, bold=bold, italic=italic, strike=True, sup=sup, sub=sub, code=code
                )
            )
        elif lt == "sup":
            runs.extend(
                _parse_inline_runs(
                    child, ctx, bold=bold, italic=italic, strike=strike, sup=True, sub=sub, code=code
                )
            )
        elif lt == "sub":
            runs.extend(
                _parse_inline_runs(
                    child, ctx, bold=bold, italic=italic, strike=strike, sup=sup, sub=True, code=code
                )
            )
        elif lt == "code":
            runs.extend(
                _parse_inline_runs(
                    child, ctx, bold=bold, italic=italic, strike=strike, sup=sup, sub=sub, code=True
                )
            )
        elif lt == "style":
            runs.extend(
                _parse_inline_runs(
                    child, ctx, bold=bold, italic=italic, strike=strike, sup=sup, sub=sub, code=code
                )
            )
        # Skip inline <image> inside text runs to prevent malformed Typst

        add_text(child.tail)

    # Trim leading/trailing whitespace of paragraph runs cleanly
    if runs and not runs[0].is_footnote:
        runs[0].text = runs[0].text.lstrip()
    if runs and not runs[-1].is_footnote:
        runs[-1].text = runs[-1].text.rstrip()
    return [r for r in runs if r.is_footnote or r.text]
