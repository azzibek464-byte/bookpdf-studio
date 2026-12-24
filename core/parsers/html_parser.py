"""HTML/HTM parser and shared BeautifulSoup DOM-to-BookDocument helpers (also used by EPUB)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set, Tuple

from bs4 import BeautifulSoup, NavigableString, Tag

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
from core.parsers.utils import classify_chapter_kind, decode_bytes_auto

ImageResolver = Callable[[str], Optional[str]]


def parse_html_file(file_path: str | Path) -> BookDocument:
    """Parse a standalone .html / .htm file into a BookDocument."""
    path = Path(file_path).resolve()
    raw = path.read_bytes()
    html_text, _enc = decode_bytes_auto(raw)

    soup = BeautifulSoup(html_text, "lxml")
    meta = BookMeta(title=path.stem)

    if soup.title and soup.title.get_text(strip=True):
        meta.title = soup.title.get_text(strip=True)

    author_meta = soup.find("meta", attrs={"name": re.compile(r"^author$", re.I)})
    if author_meta and author_meta.get("content"):
        meta.author = author_meta["content"].strip()

    desc_meta = soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)})
    if desc_meta and desc_meta.get("content"):
        meta.annotation = desc_meta["content"].strip()

    def resolve_local_img(src: str) -> Optional[str]:
        if not src or src.startswith(("http://", "https://", "data:")):
            return None
        candidate = (path.parent / src).resolve()
        return str(candidate) if candidate.exists() else None

    body = soup.body or soup
    chapters = parse_html_body_into_chapters(
        body=body,
        default_title=meta.title,
        image_resolver=resolve_local_img,
        footnotes_map={},
    )

    warnings: List[str] = []
    if not chapters:
        warnings.append("HTML-файл не содержит распознаваемого текста.")

    return BookDocument(
        meta=meta,
        chapters=chapters,
        source_path=str(path),
        source_format="html",
        warnings=warnings,
    )


def parse_html_body_into_chapters(
    body: Tag,
    default_title: str = "Глава 1",
    image_resolver: Optional[ImageResolver] = None,
    footnotes_map: Optional[Dict[str, List[InlineRun]]] = None,
    skip_ids: Optional[Set[str]] = None,
) -> List[Chapter]:
    """Convert an HTML body/fragment into a list of Chapters."""
    fn_map = footnotes_map or {}
    skip = skip_ids or set()
    chapters: List[Chapter] = []
    current_ch: Optional[Chapter] = None
    current_sec: Optional[Section] = None

    def ensure_ch() -> Chapter:
        nonlocal current_ch
        if current_ch is None:
            kind, is_bib = classify_chapter_kind(default_title)
            current_ch = Chapter(title=default_title, kind=kind, is_bibliography=is_bib)
            chapters.append(current_ch)
        return current_ch

    def add_block(b: Block):
        if current_sec is not None:
            current_sec.blocks.append(b)
        else:
            ensure_ch().blocks.append(b)

    def walk_container(container: Tag):
        nonlocal current_ch, current_sec
        for node in container.children:
            if isinstance(node, NavigableString):
                txt = re.sub(r"\s+", " ", str(node)).strip()
                if txt:
                    add_block(Paragraph(runs=[InlineRun(text=txt)]))
                continue
            if not isinstance(node, Tag):
                continue

            name = node.name.lower()
            if name in ("script", "style", "head", "nav", "meta", "link", "noscript"):
                continue

            node_id = (node.get("id") or "").strip()
            if node_id and node_id in skip:
                continue
            epub_type = (node.get("epub:type") or node.get("type") or "").lower()
            if "footnote" in epub_type or "endnote" in epub_type:
                continue

            if name in ("h1", "h2", "h3", "h4"):
                heading_txt = re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip()
                if not heading_txt:
                    continue
                if name == "h1" or (name == "h2" and current_ch is None):
                    kind, is_bib = classify_chapter_kind(heading_txt)
                    current_ch = Chapter(title=heading_txt, kind=kind, is_bibliography=is_bib)
                    current_sec = None
                    chapters.append(current_ch)
                else:
                    ch = ensure_ch()
                    lvl = 2 if name == "h2" else 3
                    current_sec = Section(title=heading_txt, level=lvl)
                    ch.subsections.append(current_sec)
            elif name == "p":
                imgs = node.find_all("img")
                if imgs and not node.get_text(strip=True):
                    for img in imgs:
                        ib = _parse_img_tag(img, image_resolver)
                        if ib:
                            add_block(ib)
                else:
                    runs = extract_html_inline_runs(node, fn_map)
                    if runs:
                        add_block(Paragraph(runs=runs))
                    # Also extract any images embedded inside a paragraph after text
                    for img in imgs:
                        ib = _parse_img_tag(img, image_resolver)
                        if ib:
                            add_block(ib)
            elif name == "blockquote":
                q_paras: List[Paragraph] = []
                p_tags = node.find_all("p", recursive=False)
                if p_tags:
                    for pt in p_tags:
                        r = extract_html_inline_runs(pt, fn_map)
                        if r:
                            q_paras.append(Paragraph(runs=r, no_indent=True))
                else:
                    r = extract_html_inline_runs(node, fn_map)
                    if r:
                        q_paras.append(Paragraph(runs=r, no_indent=True))
                if q_paras:
                    add_block(Cite(paragraphs=q_paras))
            elif name in ("ul", "ol"):
                items: List[List[InlineRun]] = []
                for li in node.find_all("li", recursive=False):
                    r = extract_html_inline_runs(li, fn_map)
                    if r:
                        items.append(r)
                if items:
                    add_block(ListBlock(items=items, ordered=(name == "ol")))
            elif name == "table":
                tb = _parse_html_table(node, fn_map)
                if tb:
                    add_block(tb)
            elif name == "hr":
                add_block(Separator(symbol="* * *"))
            elif name == "img":
                ib = _parse_img_tag(node, image_resolver)
                if ib:
                    add_block(ib)
            elif name == "figure":
                img = node.find("img")
                cap = node.find("figcaption")
                if img:
                    ib = _parse_img_tag(img, image_resolver)
                    if ib:
                        if cap:
                            ib.caption = cap.get_text(" ", strip=True)
                        add_block(ib)
            elif name in ("div", "section", "article", "main", "header", "body", "span"):
                # Recurse into structural wrappers
                walk_container(node)

    walk_container(body)
    return [c for c in chapters if c.blocks or c.subsections]


def _parse_img_tag(tag: Tag, resolver: Optional[ImageResolver]) -> Optional[ImageBlock]:
    if resolver is None:
        return None
    src = (tag.get("src") or tag.get("xlink:href") or tag.get("href") or "").strip()
    if not src:
        return None
    resolved = resolver(src)
    if not resolved:
        return None
    alt = (tag.get("alt") or "").strip()
    title = (tag.get("title") or "").strip()
    return ImageBlock(path=resolved, caption=title, alt=alt)


def _parse_html_table(table: Tag, fn_map: Dict[str, List[InlineRun]]) -> Optional[TableBlock]:
    headers: List[List[InlineRun]] = []
    rows: List[List[List[InlineRun]]] = []

    thead = table.find("thead")
    if thead:
        tr = thead.find("tr")
        if tr:
            headers = [
                extract_html_inline_runs(c, fn_map)
                for c in tr.find_all(["th", "td"], recursive=False)
            ]

    for tr in table.find_all("tr"):
        if thead and tr.find_parent("thead"):
            continue
        cells = tr.find_all(["th", "td"], recursive=False)
        if not cells:
            continue
        if not headers and all(c.name.lower() == "th" for c in cells):
            headers = [extract_html_inline_runs(c, fn_map) for c in cells]
        else:
            rows.append([extract_html_inline_runs(c, fn_map) for c in cells])

    if not headers and not rows:
        return None
    return TableBlock(headers=headers, rows=rows)


def extract_html_inline_runs(
    tag: Tag,
    fn_map: Dict[str, List[InlineRun]],
    *,
    bold: bool = False,
    italic: bool = False,
    strike: bool = False,
    sup: bool = False,
    sub: bool = False,
    code: bool = False,
) -> List[InlineRun]:
    runs: List[InlineRun] = []

    for child in tag.children:
        if isinstance(child, NavigableString):
            txt = re.sub(r"[ \t\r\n]+", " ", str(child))
            if txt:
                runs.append(
                    InlineRun(
                        text=txt,
                        bold=bold,
                        italic=italic,
                        strike=strike,
                        sup=sup,
                        sub=sub,
                        code=code,
                    )
                )
        elif isinstance(child, Tag):
            name = child.name.lower()
            if name == "br":
                runs.append(InlineRun(text="\n"))
            elif name == "a":
                href = (child.get("href") or "").strip()
                epub_type = (child.get("epub:type") or "").lower()
                frag = href.split("#", 1)[1] if "#" in href else ""
                if frag and frag in fn_map and (
                    "noteref" in epub_type
                    or child.find_parent("sup") is not None
                    or re.match(r"^[\[\(]?\d{1,4}[\]\)]?$", child.get_text(strip=True))
                ):
                    runs.append(InlineRun(footnote_runs=fn_map[frag]))
                else:
                    runs.extend(
                        extract_html_inline_runs(
                            child, fn_map, bold=bold, italic=italic, strike=strike, sup=sup, sub=sub, code=code
                        )
                    )
            elif name in ("strong", "b"):
                runs.extend(
                    extract_html_inline_runs(
                        child, fn_map, bold=True, italic=italic, strike=strike, sup=sup, sub=sub, code=code
                    )
                )
            elif name in ("em", "i"):
                runs.extend(
                    extract_html_inline_runs(
                        child, fn_map, bold=bold, italic=True, strike=strike, sup=sup, sub=sub, code=code
                    )
                )
            elif name in ("s", "del", "strike"):
                runs.extend(
                    extract_html_inline_runs(
                        child, fn_map, bold=bold, italic=italic, strike=True, sup=sup, sub=sub, code=code
                    )
                )
            elif name == "sup":
                # Check if sup wraps a footnote link
                a_tag = child.find("a", href=True)
                if a_tag:
                    href = a_tag.get("href", "")
                    frag = href.split("#", 1)[1] if "#" in href else ""
                    if frag and frag in fn_map:
                        runs.append(InlineRun(footnote_runs=fn_map[frag]))
                        continue
                runs.extend(
                    extract_html_inline_runs(
                        child, fn_map, bold=bold, italic=italic, strike=strike, sup=True, sub=sub, code=code
                    )
                )
            elif name == "sub":
                runs.extend(
                    extract_html_inline_runs(
                        child, fn_map, bold=bold, italic=italic, strike=strike, sup=sup, sub=True, code=code
                    )
                )
            elif name in ("code", "tt"):
                runs.extend(
                    extract_html_inline_runs(
                        child, fn_map, bold=bold, italic=italic, strike=strike, sup=sup, sub=sub, code=True
                    )
                )
            elif name in ("img", "svg", "script", "style"):
                continue
            else:
                runs.extend(
                    extract_html_inline_runs(
                        child, fn_map, bold=bold, italic=italic, strike=strike, sup=sup, sub=sub, code=code
                    )
                )

    if runs and not runs[0].is_footnote:
        runs[0].text = runs[0].text.lstrip()
    if runs and not runs[-1].is_footnote:
        runs[-1].text = runs[-1].text.rstrip()
    return [r for r in runs if r.is_footnote or r.text]
