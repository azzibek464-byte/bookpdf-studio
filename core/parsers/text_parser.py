"""TXT and Markdown (.txt, .md) parser with automatic encoding and chapter detection."""

from __future__ import annotations

import re
from pathlib import Path
from typing import List, Optional, Tuple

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
    BULLET_RE,
    ORDERED_LIST_RE,
    SEPARATOR_RE,
    classify_chapter_kind,
    decode_bytes_auto,
    is_probable_heading,
)

_MD_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+?)\s*#*$")
_MD_IMAGE_RE = re.compile(r"^!\[([^\]]*)\]\(([^)]+)\)\s*$")
_MD_INLINE_TOKEN_RE = re.compile(
    r"(\*\*\*[^*]+?\*\*\*|\*\*[^*]+?\*\*|__[^_]+?__|~~[^~]+?~~|\*[^*\n]+?\*|_[^_\n]+?_|`[^`\n]+?`)"
)


def parse_md_inline(text: str) -> List[InlineRun]:
    """Parse basic Markdown inline formatting into InlineRun list."""
    if not text:
        return []
    runs: List[InlineRun] = []
    pos = 0
    for m in _MD_INLINE_TOKEN_RE.finditer(text):
        if m.start() > pos:
            runs.append(InlineRun(text=text[pos : m.start()]))
        tok = m.group(0)
        if tok.startswith("***") and tok.endswith("***"):
            runs.append(InlineRun(text=tok[3:-3], bold=True, italic=True))
        elif (tok.startswith("**") and tok.endswith("**")) or (tok.startswith("__") and tok.endswith("__")):
            runs.append(InlineRun(text=tok[2:-2], bold=True))
        elif tok.startswith("~~") and tok.endswith("~~"):
            runs.append(InlineRun(text=tok[2:-2], strike=True))
        elif (tok.startswith("*") and tok.endswith("*")) or (tok.startswith("_") and tok.endswith("_")):
            runs.append(InlineRun(text=tok[1:-1], italic=True))
        elif tok.startswith("`") and tok.endswith("`"):
            runs.append(InlineRun(text=tok[1:-1], code=True))
        else:
            runs.append(InlineRun(text=tok))
        pos = m.end()
    if pos < len(text):
        runs.append(InlineRun(text=text[pos:]))
    return [r for r in runs if r.text]


def parse_text_or_markdown(file_path: str | Path) -> BookDocument:
    """Parse a .txt or .md file into a BookDocument."""
    path = Path(file_path).resolve()
    raw = path.read_bytes()
    text, encoding = decode_bytes_auto(raw)
    is_md = path.suffix.lower() in (".md", ".markdown")

    return parse_text_string(
        text=text,
        title_fallback=path.stem,
        source_path=str(path),
        source_format="md" if is_md else "txt",
        is_markdown=is_md,
        base_dir=path.parent,
        encoding_note=encoding,
    )


def parse_text_string(
    text: str,
    title_fallback: str = "Без названия",
    source_path: str = "",
    source_format: str = "txt",
    is_markdown: bool = False,
    base_dir: Optional[Path] = None,
    encoding_note: str = "",
) -> BookDocument:
    """Parse raw text or markdown string into BookDocument (reused by RTF/PDF/TXT/MD)."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    meta = BookMeta(title=title_fallback)
    warnings: List[str] = []
    if encoding_note and encoding_note not in ("utf-8", "utf-8-sig"):
        warnings.append(f"Кодировка определена автоматически: {encoding_note}.")

    chapters: List[Chapter] = []
    current_chapter: Optional[Chapter] = None
    current_section: Optional[Section] = None

    def ensure_chapter(default_title: str = "Глава 1") -> Chapter:
        nonlocal current_chapter
        if current_chapter is None:
            current_chapter = Chapter(title=default_title, kind="chapter")
            chapters.append(current_chapter)
        return current_chapter

    def add_block(block: Block):
        if current_section is not None:
            current_section.blocks.append(block)
        else:
            ensure_chapter().blocks.append(block)

    def start_chapter(title: str):
        nonlocal current_chapter, current_section
        kind, is_bib = classify_chapter_kind(title)
        current_chapter = Chapter(title=title.strip(), kind=kind, is_bibliography=is_bib)
        current_section = None
        chapters.append(current_chapter)

    def start_section(title: str, level: int):
        nonlocal current_section
        ch = ensure_chapter()
        sec = Section(title=title.strip(), level=min(max(level, 2), 3))
        ch.subsections.append(sec)
        current_section = sec

    def make_runs(s: str) -> List[InlineRun]:
        return parse_md_inline(s) if is_markdown else [InlineRun(text=s)]

    i = 0
    n = len(lines)
    seen_any_content = False

    while i < n:
        raw_line = lines[i]
        stripped = raw_line.strip()

        if not stripped:
            i += 1
            continue

        # Markdown headings
        if is_markdown:
            hm = _MD_HEADING_RE.match(stripped)
            if hm:
                level = len(hm.group(1))
                htitle = hm.group(2).strip()
                if level == 1:
                    if not seen_any_content and not chapters and meta.title == title_fallback:
                        # First # Title in markdown can be book title if followed by another heading
                        meta.title = htitle
                        start_chapter(htitle)
                    else:
                        start_chapter(htitle)
                else:
                    start_section(htitle, level)
                seen_any_content = True
                i += 1
                continue

            # Markdown image
            im = _MD_IMAGE_RE.match(stripped)
            if im:
                alt = im.group(1).strip()
                img_ref = im.group(2).strip()
                img_path = Path(img_ref)
                if not img_path.is_absolute() and base_dir is not None:
                    img_path = (base_dir / img_path).resolve()
                if img_path.exists():
                    add_block(ImageBlock(path=str(img_path), caption=alt, alt=alt))
                seen_any_content = True
                i += 1
                continue

            # Markdown blockquote
            if stripped.startswith(">"):
                q_paras: List[Paragraph] = []
                while i < n and lines[i].strip().startswith(">"):
                    q_txt = lines[i].strip().lstrip(">").strip()
                    if q_txt:
                        q_paras.append(Paragraph(runs=make_runs(q_txt), no_indent=True))
                    i += 1
                if q_paras:
                    add_block(Cite(paragraphs=q_paras))
                    seen_any_content = True
                continue

            # Markdown pipe table
            if "|" in stripped and i + 1 < n and re.match(r"^\s*\|?[\s:\-|]+\|[\s:\-|]*$", lines[i + 1]):
                header_cells = [c.strip() for c in stripped.strip("|").split("|")]
                i += 2
                table_rows = []
                while i < n and "|" in lines[i].strip():
                    row_cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                    table_rows.append([make_runs(c) for c in row_cells])
                    i += 1
                add_block(
                    TableBlock(
                        headers=[make_runs(c) for c in header_cells],
                        rows=table_rows,
                    )
                )
                seen_any_content = True
                continue

        # Separator line (***, ---, etc.)
        if SEPARATOR_RE.match(stripped):
            add_block(Separator(symbol="* * *"))
            seen_any_content = True
            i += 1
            continue

        # Probable chapter/section heading in plain text
        is_head, _kind, _bib = is_probable_heading(stripped)
        if is_head:
            start_chapter(stripped)
            seen_any_content = True
            i += 1
            continue

        # Bulleted list (note: avoid confusing Russian dialogue "— Привет!" with bullet list)
        bm = BULLET_RE.match(raw_line)
        if bm and not _looks_like_russian_dialogue(raw_line, lines, i):
            items: List[List[InlineRun]] = []
            while i < n:
                m2 = BULLET_RE.match(lines[i])
                if not m2 or _looks_like_russian_dialogue(lines[i], lines, i):
                    break
                items.append(make_runs(m2.group(2).strip()))
                i += 1
            if items:
                add_block(ListBlock(items=items, ordered=False))
                seen_any_content = True
                continue

        # Ordered list
        om = ORDERED_LIST_RE.match(raw_line)
        if om:
            # Check that either there's a second numbered item or it's clearly a list
            next_is_ord = (i + 1 < n) and bool(ORDERED_LIST_RE.match(lines[i + 1]))
            if next_is_ord or int(om.group(1)) == 1:
                items = []
                while i < n:
                    m2 = ORDERED_LIST_RE.match(lines[i])
                    if not m2:
                        break
                    items.append(make_runs(m2.group(2).strip()))
                    i += 1
                if len(items) >= 2:
                    add_block(ListBlock(items=items, ordered=True))
                    seen_any_content = True
                    continue
                elif len(items) == 1:
                    # Single numbered line -> treat as regular paragraph
                    add_block(Paragraph(runs=make_runs(stripped)))
                    seen_any_content = True
                    continue

        # Regular paragraph
        add_block(Paragraph(runs=make_runs(stripped)))
        seen_any_content = True
        i += 1

    # Remove empty leading chapter if a real heading immediately followed # BookTitle
    if len(chapters) > 1 and not chapters[0].blocks and not chapters[0].subsections:
        if chapters[0].title and meta.title == title_fallback:
            meta.title = chapters[0].title
        chapters.pop(0)

    if not chapters:
        warnings.append("Файл пустой или не содержит распознаваемого текста.")
    elif len(chapters) == 1 and chapters[0].total_blocks() > 30:
        warnings.append(
            "Главы в тексте не распознаны автоматически. Вы можете добавить главы или нажать "
            "«Авторазбивка на главы» в списке структуры ниже."
        )

    return BookDocument(
        meta=meta,
        chapters=chapters,
        source_path=source_path,
        source_format=source_format,
        warnings=warnings,
    )


def _looks_like_russian_dialogue(line: str, all_lines: List[str], idx: int) -> bool:
    """Distinguish Russian dialogue lines ('- Привет, — сказал он.') from bullet list items."""
    stripped = line.lstrip()
    if stripped.startswith(("•", "▪", "▫", "◦", "‣", "∙", "●", "○", "■", "□", "*")):
        return False
    # Leading em-dash or en-dash with capital letter or speech dash inside is usually dialogue
    if stripped.startswith(("—", "–")):
        return True
    # Leading hyphen: if next line is also a hyphen bullet of short phrases, treat as list;
    # if it contains dialogue punctuation (— сказал, ? —, ! —) treat as dialogue.
    if stripped.startswith("-"):
        if re.search(r"[,!?]\s+[–—-]\s+[а-яё]", stripped):
            return True
        # Check if adjacent lines are also hyphen bullets
        prev_is_bullet = idx > 0 and all_lines[idx - 1].lstrip().startswith("- ")
        next_is_bullet = idx + 1 < len(all_lines) and all_lines[idx + 1].lstrip().startswith("- ")
        if not prev_is_bullet and not next_is_bullet and len(stripped) > 45:
            return True
    return False
