"""Background QThread workers so parsing, merging, and Typst compilation never freeze the GUI."""

from __future__ import annotations

import traceback
from pathlib import Path
from typing import List, Optional, Sequence

from PySide6.QtCore import QThread, Signal

from core.merger import append_files_to_book, merge_books
from core.model import BlockSettings, BookDocument, CoverSettings
from core.parsers import parse_book
from core.typst_builder import BuildResult, compile_book_and_cover


class ParseBookWorker(QThread):
    """Parses one book file or merges multiple book files into a single BookDocument."""

    finished_ok = Signal(object)       # BookDocument
    failed = Signal(str, str)          # (friendly_message, detailed_traceback)

    def __init__(self, file_paths: str | Sequence[str], parent=None):
        super().__init__(parent)
        if isinstance(file_paths, (str, Path)):
            self.file_paths: List[str] = [str(file_paths)]
        else:
            self.file_paths = [str(p) for p in file_paths]

    def run(self):
        try:
            if len(self.file_paths) > 1:
                doc = merge_books(self.file_paths)
            else:
                doc = parse_book(self.file_paths[0])
            self.finished_ok.emit(doc)
        except Exception as exc:
            self.failed.emit(
                f"Не удалось открыть книгу:\n{exc}",
                traceback.format_exc(),
            )


class AppendFilesWorker(QThread):
    """Appends additional book files as chapters into an existing BookDocument."""

    finished_ok = Signal(int)          # number of added chapters
    failed = Signal(str, str)

    def __init__(self, target_doc: BookDocument, file_paths: Sequence[str], parent=None):
        super().__init__(parent)
        self.target_doc = target_doc
        self.file_paths = [str(p) for p in file_paths]

    def run(self):
        try:
            added = append_files_to_book(self.target_doc, self.file_paths)
            self.finished_ok.emit(added)
        except Exception as exc:
            self.failed.emit(
                f"Не удалось добавить файлы в сборник:\n{exc}",
                traceback.format_exc(),
            )


class CompilePdfWorker(QThread):
    """Compiles block.pdf and cover.pdf via Typst in a background thread."""

    finished_ok = Signal(object)       # BuildResult
    failed = Signal(str, str)          # (friendly_message, detailed_traceback)

    def __init__(
        self,
        doc: BookDocument,
        block_settings: BlockSettings,
        cover_settings: CoverSettings,
        build_dir: Optional[Path] = None,
        compile_cover: bool = True,
        excluded_pages: Optional[set[int]] = None,
        parent=None,
    ):
        super().__init__(parent)
        self.doc = doc
        self.block_settings = block_settings
        self.cover_settings = cover_settings
        self.build_dir = build_dir
        self.compile_cover = compile_cover
        self.excluded_pages = set(excluded_pages) if excluded_pages else None

    def run(self):
        try:
            result = compile_book_and_cover(
                doc=self.doc,
                block_settings=self.block_settings,
                cover_settings=self.cover_settings,
                build_dir=self.build_dir,
                compile_cover=self.compile_cover,
                excluded_pages=self.excluded_pages,
            )
            self.finished_ok.emit(result)
        except Exception as exc:
            self.failed.emit(
                f"Ошибка сборки PDF:\n{exc}",
                traceback.format_exc(),
            )
