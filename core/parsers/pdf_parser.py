"""PDF text extractor using PyMuPDF (fitz) with header/footer removal and line-break rejoining."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import List

import pymupdf as fitz  # PyMuPDF

from core.model import BookDocument, BookMeta
from core.parsers.text_parser import parse_text_string

_RE_PAGE_NUM = re.compile(r"^\s*(?:[-–—]?\s*\d{1,4}\s*[-–—]?|стр\.\s*\d+)\s*$", re.I)


def parse_pdf(file_path: str | Path) -> BookDocument:
    """Extract readable book text from an input PDF, cleaning headers/footers and broken lines."""
    path = Path(file_path).resolve()
    pdf_doc = fitz.open(str(path))
    try:
        pdf_meta = pdf_doc.metadata or {}
        title = (pdf_meta.get("title") or "").strip() or path.stem
        author = (pdf_meta.get("author") or "").strip()

        page_lines: List[List[str]] = []
        top_counter: Counter[str] = Counter()
        bottom_counter: Counter[str] = Counter()

        for page in pdf_doc:
            rect = page.rect
            blocks = page.get_text("blocks")
            # Sort reading order (top to bottom, left to right)
            blocks.sort(key=lambda b: (round(b[1], 1), round(b[0], 1)))

            lines_on_page: List[str] = []
            for b in blocks:
                if len(b) < 5 or not isinstance(b[4], str):
                    continue
                x0, y0, x1, y1, txt = b[0], b[1], b[2], b[3], b[4]
                raw_lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
                if not raw_lines:
                    continue
                # Track repeated running headers/footers in top 10% and bottom 10%
                if rect.height > 0:
                    if y0 < rect.height * 0.11:
                        top_counter[raw_lines[0]] += 1
                    if y1 > rect.height * 0.89:
                        bottom_counter[raw_lines[-1]] += 1
                lines_on_page.extend(raw_lines)
            page_lines.append(lines_on_page)

        num_pages = len(page_lines)
        repeated_headers = {
            s for s, c in top_counter.items() if num_pages >= 4 and c >= max(3, int(num_pages * 0.35))
        }
        repeated_footers = {
            s for s, c in bottom_counter.items() if num_pages >= 4 and c >= max(3, int(num_pages * 0.35))
        }

        cleaned_paragraphs: List[str] = []
        buffer = ""

        def flush_buf():
            nonlocal buffer
            if buffer.strip():
                cleaned_paragraphs.append(buffer.strip())
            buffer = ""

        for lines in page_lines:
            for idx, ln in enumerate(lines):
                if idx == 0 and ln in repeated_headers:
                    continue
                if idx == len(lines) - 1 and ln in repeated_footers:
                    continue
                if _RE_PAGE_NUM.match(ln):
                    continue

                if not buffer:
                    buffer = ln
                    continue

                # Rejoin hyphenated word breaks: "типо-" + "графия" -> "типография"
                if buffer.endswith("-") and not buffer.endswith((" -", " —", " –")) and ln and ln[0].islower():
                    buffer = buffer[:-1] + ln
                # Continue paragraph if previous line didn't end with sentence punctuation
                # and next line doesn't look like dialogue or a heading
                elif (
                    buffer[-1] not in ".!?…»\"':"
                    and not ln.startswith(("—", "–", "-", "•"))
                    and len(buffer) > 35
                ):
                    buffer = buffer + " " + ln
                else:
                    flush_buf()
                    buffer = ln

        flush_buf()
        full_text = "\n\n".join(cleaned_paragraphs)
    finally:
        pdf_doc.close()

    doc = parse_text_string(
        text=full_text,
        title_fallback=title,
        source_path=str(path),
        source_format="pdf",
        is_markdown=False,
    )
    if author and not doc.meta.author:
        doc.meta.author = author

    doc.warnings.insert(
        0,
        "Внимание: исходник был в формате PDF. Повторяющиеся колонтитулы, номера страниц и "
        "разорванные строки очищены автоматически, но перед отправкой в типографию обязательно "
        "проверьте структуру глав и предпросмотр глазами.",
    )
    return doc
