"""RTF parser using striprtf with optional pandoc fallback."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from core.model import BookDocument
from core.parsers.docx_parser import parse_docx
from core.parsers.text_parser import parse_text_string
from core.parsers.utils import decode_bytes_auto


def parse_rtf(file_path: str | Path) -> BookDocument:
    """Parse an .rtf file via pandoc (if available for richer structure) or striprtf."""
    path = Path(file_path).resolve()

    # If pandoc is installed, converting RTF -> DOCX preserves headings/bold/italic cleanly
    pandoc = shutil.which("pandoc")
    if pandoc:
        try:
            tmp_dir = Path(tempfile.mkdtemp(prefix="bookpdf_rtf_"))
            tmp_docx = tmp_dir / f"{path.stem}.docx"
            proc = subprocess.run(
                [pandoc, str(path), "-o", str(tmp_docx)],
                capture_output=True,
                text=True,
                timeout=60,
            )
            if proc.returncode == 0 and tmp_docx.exists():
                doc = parse_docx(tmp_docx)
                doc.source_path = str(path)
                doc.source_format = "rtf"
                return doc
        except Exception:
            pass

    try:
        from striprtf.striprtf import rtf_to_text  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "Для чтения файлов .rtf установите библиотеку striprtf или утилиту pandoc."
        ) from exc

    raw = path.read_bytes()
    rtf_str, _enc = decode_bytes_auto(raw)
    plain = rtf_to_text(rtf_str, errors="ignore")
    doc = parse_text_string(
        text=plain,
        title_fallback=path.stem,
        source_path=str(path),
        source_format="rtf",
        is_markdown=False,
    )
    doc.warnings.append(
        "RTF сконвертирован в текст без части стилей (если нужен курсив/жирный — "
        "пересохраните файл в .docx или установите pandoc)."
    )
    return doc
