"""MOBI and AZW3 parser using the `mobi` Python package with Calibre fallback."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from core.model import BookDocument
from core.parsers.epub_parser import parse_epub
from core.parsers.html_parser import parse_html_file


def parse_mobi(file_path: str | Path) -> BookDocument:
    """Parse a .mobi or .azw3 file by extracting to EPUB/HTML or via Calibre."""
    path = Path(file_path).resolve()
    ext = path.suffix.lower().lstrip(".")

    # Primary: python `mobi` library
    try:
        import mobi  # type: ignore

        tempdir, extracted_path = mobi.extract(str(path))
        extracted = Path(extracted_path)
        if extracted.suffix.lower() == ".epub":
            doc = parse_epub(extracted)
        elif extracted.suffix.lower() in (".html", ".htm", ".xhtml"):
            doc = parse_html_file(extracted)
        else:
            # Look inside tempdir for epub or html
            epubs = list(Path(tempdir).rglob("*.epub"))
            htmls = list(Path(tempdir).rglob("*.html")) + list(Path(tempdir).rglob("*.htm"))
            if epubs:
                doc = parse_epub(epubs[0])
            elif htmls:
                doc = parse_html_file(htmls[0])
            else:
                raise RuntimeError("Распакованный файл MOBI не содержит EPUB или HTML.")
        doc.source_path = str(path)
        doc.source_format = ext
        if not doc.meta.title or doc.meta.title in ("book", "book7", "book8"):
            doc.meta.title = path.stem
        return doc
    except Exception as mobi_err:
        # Fallback: Calibre ebook-convert if installed
        ebook_convert = shutil.which("ebook-convert")
        if ebook_convert:
            tmp_dir = Path(tempfile.mkdtemp(prefix="bookpdf_calibre_"))
            tmp_epub = tmp_dir / f"{path.stem}.epub"
            proc = subprocess.run(
                [ebook_convert, str(path), str(tmp_epub)],
                capture_output=True,
                text=True,
                timeout=120,
            )
            if proc.returncode == 0 and tmp_epub.exists():
                doc = parse_epub(tmp_epub)
                doc.source_path = str(path)
                doc.source_format = ext
                return doc

        raise RuntimeError(
            f"Не удалось открыть файл .{ext} (возможно, файл защищён DRM или повреждён). "
            f"Для надёжной конвертации редких MOBI/AZW3 установите бесплатный Calibre "
            f"(утилита ebook-convert) или пересохраните книгу в EPUB/FB2.\n"
            f"Детали: {mobi_err}"
        ) from mobi_err
