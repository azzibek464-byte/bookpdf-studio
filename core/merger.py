"""Multi-file book merger (combine multiple stories/chapters/files into one unified BookDocument)."""

from __future__ import annotations

from pathlib import Path
from typing import List, Sequence

from core.model import BookDocument, BookMeta, Chapter
from core.parsers import parse_book


def merge_books(file_paths: Sequence[str | Path], collection_title: str = "") -> BookDocument:
    """Parse and merge multiple book files of any supported formats into a single BookDocument."""
    paths = [Path(p).resolve() for p in file_paths if p]
    if not paths:
        raise ValueError("Не выбрано ни одного файла для объединения.")
    if len(paths) == 1:
        return parse_book(paths[0])

    docs: List[BookDocument] = []
    warnings: List[str] = []
    authors: List[str] = []
    first_cover = ""

    for p in paths:
        d = parse_book(p)
        docs.append(d)
        if d.meta.author:
            for a in [x.strip() for x in d.meta.author.split(",") if x.strip()]:
                if a not in authors:
                    authors.append(a)
        if not first_cover and d.meta.cover_image_path:
            first_cover = d.meta.cover_image_path
        for w in d.warnings:
            warnings.append(f"[{p.name}] {w}")

    merged_chapters: List[Chapter] = []
    for idx, d in enumerate(docs, start=1):
        _append_doc_chapters(merged_chapters, d, fallback_idx=idx)

    title = collection_title.strip() or f"Сборник ({len(docs)} книг)"
    if len(authors) == 1:
        author_str = authors[0]
    elif 1 < len(authors) <= 3:
        author_str = ", ".join(authors)
    elif len(authors) > 3:
        author_str = "Коллектив авторов"
    else:
        author_str = ""

    meta = BookMeta(
        title=title,
        author=author_str,
        year=docs[0].meta.year,
        publisher=docs[0].meta.publisher,
        city=docs[0].meta.city,
        cover_image_path=first_cover,
    )

    return BookDocument(
        meta=meta,
        chapters=merged_chapters,
        source_path=str(paths[0]),
        source_format="collection",
        warnings=warnings,
    )


def append_files_to_book(target_doc: BookDocument, file_paths: Sequence[str | Path]) -> int:
    """Parse additional files and append their chapters to an existing BookDocument.

    Returns the number of chapters added.
    """
    added = 0
    start_idx = len(target_doc.chapters)
    for offset, fp in enumerate(file_paths, start=1):
        p = Path(fp).resolve()
        extra = parse_book(p)
        before = len(target_doc.chapters)
        _append_doc_chapters(target_doc.chapters, extra, fallback_idx=start_idx + offset)
        added += len(target_doc.chapters) - before
        for w in extra.warnings:
            target_doc.warnings.append(f"[{p.name}] {w}")
    return added


def _append_doc_chapters(dest: List[Chapter], src_doc: BookDocument, fallback_idx: int):
    """Append chapters from src_doc into dest with clean titles for single-chapter inputs."""
    src_chapters = src_doc.chapters
    file_label = src_doc.meta.title.strip() or Path(src_doc.source_path).stem or f"Раздел {fallback_idx}"

    if len(src_chapters) == 1:
        ch = src_chapters[0]
        # Replace generic placeholder title ("Глава 1", "Без названия", etc.) with the file/book title
        if ch.title.strip().lower() in ("глава 1", "без названия", "текст книги", ""):
            ch.title = file_label
        dest.append(ch)
    else:
        for ch in src_chapters:
            dest.append(ch)
