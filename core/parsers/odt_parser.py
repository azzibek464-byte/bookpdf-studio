"""ODT (OpenDocument Text) parser via odfpy with pandoc/Calibre fallback."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import List, Optional

from core.model import (
    Block,
    BookDocument,
    BookMeta,
    Chapter,
    InlineRun,
    ListBlock,
    Paragraph,
    Section,
)
from core.parsers.docx_parser import parse_docx
from core.parsers.utils import classify_chapter_kind


def parse_odt(file_path: str | Path) -> BookDocument:
    """Parse an .odt file into a BookDocument."""
    path = Path(file_path).resolve()

    try:
        from odf import meta as odf_meta  # type: ignore
        from odf import text as odf_text  # type: ignore
        from odf import teletype  # type: ignore
        from odf.opendocument import load  # type: ignore

        odf_doc = load(str(path))
        meta = BookMeta(title=path.stem)

        # Basic metadata
        for title_el in odf_doc.meta.getElementsByType(odf_meta.InitialCreator):
            t = teletype.extractText(title_el).strip()
            if t:
                meta.author = t

        chapters: List[Chapter] = []
        current_ch: Optional[Chapter] = None
        current_sec: Optional[Section] = None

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

        for node in odf_doc.text.childNodes:
            qname = getattr(node, "qname", None)
            local = qname[1] if qname else ""
            if local == "h":
                txt = teletype.extractText(node).strip()
                if not txt:
                    continue
                lvl = int(node.getAttribute("outlinelevel") or 1)
                if lvl == 1:
                    kind, is_bib = classify_chapter_kind(txt)
                    current_ch = Chapter(title=txt, kind=kind, is_bibliography=is_bib)
                    current_sec = None
                    chapters.append(current_ch)
                else:
                    ch = ensure_ch()
                    current_sec = Section(title=txt, level=min(lvl, 3))
                    ch.subsections.append(current_sec)
            elif local == "p":
                txt = teletype.extractText(node).strip()
                if txt:
                    add_block(Paragraph(runs=[InlineRun(text=txt)]))
            elif local == "list":
                items: List[List[InlineRun]] = []
                for li in node.getElementsByType(odf_text.ListItem):
                    txt = teletype.extractText(li).strip()
                    if txt:
                        items.append([InlineRun(text=txt)])
                if items:
                    add_block(ListBlock(items=items, ordered=False))

        warnings = []
        if not chapters:
            warnings.append("В документе ODT не найдено текстового содержимого.")

        return BookDocument(
            meta=meta,
            chapters=chapters,
            source_path=str(path),
            source_format="odt",
            warnings=warnings,
        )
    except Exception as odf_err:
        pandoc = shutil.which("pandoc")
        if pandoc:
            tmp_dir = Path(tempfile.mkdtemp(prefix="bookpdf_odt_"))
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
                doc.source_format = "odt"
                return doc

        raise RuntimeError(
            f"Не удалось прочитать файл .odt. Убедитесь, что установлена библиотека odfpy "
            f"или pandoc, либо пересохраните файл в .docx.\nДетали: {odf_err}"
        ) from odf_err
