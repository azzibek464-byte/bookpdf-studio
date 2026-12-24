"""Unified format dispatcher for BookPDF Studio parsers."""

from __future__ import annotations

from pathlib import Path
from typing import Tuple

from core.model import BookDocument

SUPPORTED_EXTENSIONS = (
    ".fb2",
    ".fb2.zip",
    ".epub",
    ".docx",
    ".txt",
    ".md",
    ".markdown",
    ".mobi",
    ".azw3",
    ".html",
    ".htm",
    ".rtf",
    ".odt",
    ".pdf",
)


def detect_format(file_path: str | Path) -> str:
    """Return normalized format key for a book path."""
    name = Path(file_path).name.lower()
    if name.endswith(".fb2.zip"):
        return "fb2"
    suffix = Path(file_path).suffix.lower()
    mapping = {
        ".fb2": "fb2",
        ".zip": "fb2",  # Assume zipped FB2 if user dropped .zip
        ".epub": "epub",
        ".docx": "docx",
        ".txt": "txt",
        ".md": "md",
        ".markdown": "md",
        ".mobi": "mobi",
        ".azw3": "azw3",
        ".html": "html",
        ".htm": "html",
        ".rtf": "rtf",
        ".odt": "odt",
        ".pdf": "pdf",
    }
    return mapping.get(suffix, "")


def parse_book(file_path: str | Path) -> BookDocument:
    """Parse any supported book format into a unified BookDocument."""
    path = Path(file_path).resolve()
    if not path.exists():
        raise FileNotFoundError(f"Файл не найден: {path}")

    fmt = detect_format(path)
    if not fmt:
        raise ValueError(
            f"Формат файла «{path.suffix or path.name}» пока не поддерживается.\n"
            f"Поддерживаемые форматы: FB2, FB2.ZIP, EPUB, DOCX, TXT, MD, MOBI, AZW3, HTML, RTF, ODT, PDF."
        )

    if fmt == "fb2":
        from core.parsers.fb2_parser import parse_fb2
        return parse_fb2(path)
    if fmt == "epub":
        from core.parsers.epub_parser import parse_epub
        return parse_epub(path)
    if fmt == "docx":
        from core.parsers.docx_parser import parse_docx
        return parse_docx(path)
    if fmt in ("txt", "md"):
        from core.parsers.text_parser import parse_text_or_markdown
        return parse_text_or_markdown(path)
    if fmt in ("mobi", "azw3"):
        from core.parsers.mobi_parser import parse_mobi
        return parse_mobi(path)
    if fmt == "html":
        from core.parsers.html_parser import parse_html_file
        return parse_html_file(path)
    if fmt == "rtf":
        from core.parsers.rtf_parser import parse_rtf
        return parse_rtf(path)
    if fmt == "odt":
        from core.parsers.odt_parser import parse_odt
        return parse_odt(path)
    if fmt == "pdf":
        from core.parsers.pdf_parser import parse_pdf
        return parse_pdf(path)

    raise ValueError(f"Неизвестный формат: {fmt}")


def file_dialog_filter() -> str:
    return (
        "Все поддерживаемые книги (*.fb2 *.fb2.zip *.zip *.epub *.docx *.txt *.md *.mobi *.azw3 *.html *.htm *.rtf *.odt *.pdf);;"
        "FB2 (*.fb2 *.fb2.zip *.zip);;"
        "EPUB (*.epub);;"
        "Word DOCX (*.docx);;"
        "Текст и Markdown (*.txt *.md);;"
        "Kindle MOBI/AZW3 (*.mobi *.azw3);;"
        "HTML / RTF / ODT / PDF (*.html *.htm *.rtf *.odt *.pdf);;"
        "Все файлы (*.*)"
    )
