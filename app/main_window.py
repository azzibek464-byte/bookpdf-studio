"""Main PySide6 window for BookPDF Studio coordinating all 5 tabs, projects, merging, and builds."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QStatusBar,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.tab_block_layout import TabBlockLayout
from app.tab_cover import TabCover
from app.tab_export import TabExport
from app.tab_file_meta import TabFileMeta
from app.tab_preview import TabPreview
from app.theme import APP_STYLESHEET
from app.workers import AppendFilesWorker, CompilePdfWorker, ParseBookWorker
from core.model import BlockSettings, BookDocument, BookMeta, CoverSettings
from core.project_io import load_project, save_project
from core.typst_builder import BuildResult


class LogDialog(QDialog):
    """Expandable Russian log & error details dialog."""

    def __init__(self, log_text: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Журнал работы и детали ошибок — BookPDF Studio")
        self.resize(680, 420)
        lay = QVBoxLayout(self)
        ed = QPlainTextEdit(log_text or "Ошибок нет.")
        ed.setReadOnly(True)
        lay.addWidget(ed)
        btns = QDialogButtonBox(QDialogButtonBox.Close)
        btns.button(QDialogButtonBox.Close).setText("Закрыть")
        btns.rejected.connect(self.reject)
        btns.accepted.connect(self.accept)
        lay.addWidget(btns)


class MainWindow(QMainWindow):
    """BookPDF Studio main desktop window."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("BookPDF Studio — Вёрстка книг в типографский PDF")
        self.resize(1180, 770)
        self.setMinimumSize(940, 620)
        self.setAcceptDrops(True)
        self.setStyleSheet(APP_STYLESHEET)

        # Shared application state
        self.doc: Optional[BookDocument] = None
        self.block_settings = BlockSettings()
        self.cover_settings = CoverSettings()
        self.last_result: Optional[BuildResult] = None
        self._build_dir = Path(tempfile.mkdtemp(prefix="bookpdf_session_")).resolve()
        self._dirty = False
        self._excluded_pages: set[int] = set()
        self._log_lines: list[str] = []

        self._parse_worker: Optional[ParseBookWorker] = None
        self._append_worker: Optional[AppendFilesWorker] = None
        self._compile_worker: Optional[CompilePdfWorker] = None

        self._build_ui()

    def _build_ui(self):
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(6)

        # Top slim header bar
        top_bar = QHBoxLayout()
        brand = QLabel("BookPDF Studio")
        brand.setStyleSheet("font-size: 17px; font-weight: 800; color: #1D3557;")
        tagline = QLabel("Книжная вёрстка уровня типографии на движке Typst")
        tagline.setStyleSheet("color: #6C757D; font-size: 12px;")

        self.btn_open_proj = QPushButton("📂 Открыть проект")
        self.btn_open_proj.setToolTip("Открыть ранее сохранённый проект книги (.bookproj)")
        self.btn_open_proj.clicked.connect(self._open_project_dialog)

        self.btn_save_proj = QPushButton("💾 Сохранить проект")
        self.btn_save_proj.setToolTip("Сохранить правки глав, настройки и обложку в файл .bookproj")
        self.btn_save_proj.setEnabled(False)
        self.btn_save_proj.clicked.connect(self._save_project_dialog)

        self.btn_quick_compile = QPushButton("⚡ Собрать PDF и предпросмотр")
        self.btn_quick_compile.setProperty("primary", True)
        self.btn_quick_compile.setEnabled(False)
        self.btn_quick_compile.clicked.connect(self._compile_and_show_preview)

        self.btn_log = QPushButton("Лог")
        self.btn_log.clicked.connect(self._show_log_dialog)

        top_bar.addWidget(brand)
        top_bar.addSpacing(8)
        top_bar.addWidget(tagline)
        top_bar.addStretch(1)
        top_bar.addWidget(self.btn_open_proj)
        top_bar.addWidget(self.btn_save_proj)
        top_bar.addWidget(self.btn_quick_compile)
        top_bar.addWidget(self.btn_log)
        root.addLayout(top_bar)

        # 5 Tabs
        self.tabs = QTabWidget()

        self.tab_file = TabFileMeta()
        self.tab_block = TabBlockLayout(
            self.block_settings,
            get_cover_settings=lambda: self.cover_settings,
        )
        self.tab_cover = TabCover(
            self.cover_settings,
            get_block_settings=lambda: self.block_settings,
            get_book_meta=lambda: self.doc.meta if self.doc else BookMeta(),
        )
        self.tab_preview = TabPreview()
        self.tab_export = TabExport(
            get_doc=lambda: self.doc,
            get_block=lambda: self.block_settings,
            get_cover=lambda: self.cover_settings,
        )

        self.tabs.addTab(self.tab_file, "1. Файл и метаданные")
        self.tabs.addTab(self.tab_block, "2. Вёрстка блока")
        self.tabs.addTab(self.tab_cover, "3. Обложка")
        self.tabs.addTab(self.tab_preview, "4. Предпросмотр")
        self.tabs.addTab(self.tab_export, "5. Экспорт для типографии")

        root.addWidget(self.tabs, 1)
        self.setCentralWidget(central)

        # Status bar with progress bar
        sb = QStatusBar()
        self.status_lbl = QLabel("Готов к работе. Перетащите файл книги (или несколько файлов) в окно.")
        self.progress = QProgressBar()
        self.progress.setMaximumWidth(180)
        self.progress.setRange(0, 0)
        self.progress.setVisible(False)
        sb.addWidget(self.status_lbl, 1)
        sb.addPermanentWidget(self.progress)
        self.setStatusBar(sb)

        # Connect signals
        self.tab_file.files_requested.connect(self.open_book_files)
        self.tab_file.append_files_requested.connect(self.append_book_files)
        self.tab_file.data_changed.connect(self._on_content_changed)
        self.tab_block.settings_changed.connect(self._on_block_settings_changed)
        self.tab_block.preset_loaded_with_cover.connect(self._on_cover_preset_loaded)
        self.tab_cover.settings_changed.connect(self._mark_dirty)
        self.tab_preview.rebuild_requested.connect(self.start_compile)
        self.tab_preview.exclude_pages_requested.connect(self._on_exclude_pages)
        self.tab_preview.restore_pages_requested.connect(self._on_restore_pages)
        self.tab_export.rebuild_requested.connect(self.start_compile)
        self.tabs.currentChanged.connect(self._on_tab_changed)

    def _log(self, msg: str):
        self._log_lines.append(msg)

    def _set_busy(self, busy: bool, status_text: str):
        self.progress.setVisible(busy)
        self.status_lbl.setText(status_text)
        has_doc = self.doc is not None
        self.btn_quick_compile.setEnabled((not busy) and has_doc)
        self.btn_save_proj.setEnabled((not busy) and has_doc)
        self.tab_preview.set_building_state(busy)

    def _mark_dirty(self):
        self._dirty = True
        self.tab_cover.refresh_geometry_banner()

    def _on_content_changed(self):
        self._excluded_pages.clear()
        self._mark_dirty()

    def _on_exclude_pages(self, visible_page_nums: list):
        if not self.last_result:
            return
        kept_raw = [
            p for p in range(1, self.last_result.raw_block_pages + 1)
            if p not in self._excluded_pages
        ]
        changed = False
        for vp in visible_page_nums:
            if 1 <= vp <= len(kept_raw):
                self._excluded_pages.add(kept_raw[vp - 1])
                changed = True
        if changed:
            self._log(f"Исключены страницы из итогового PDF: {sorted(self._excluded_pages)}")
            self.start_compile()

    def _on_restore_pages(self):
        if self._excluded_pages:
            self._excluded_pages.clear()
            self._log("Все исключённые страницы восстановлены.")
            self.start_compile()

    def _on_block_settings_changed(self):
        self._dirty = True
        self.tab_cover.refresh_geometry_banner()

    def _on_cover_preset_loaded(self, cov: CoverSettings):
        for k, v in cov.to_dict().items():
            setattr(self.cover_settings, k, v)
        self.tab_cover.load_from_settings(self.cover_settings)
        self._dirty = True

    def _on_tab_changed(self, idx: int):
        if idx in (3, 4) and self.doc is not None and (self._dirty or self.last_result is None):
            self.start_compile()

    def _compile_and_show_preview(self):
        self.tabs.setCurrentIndex(3)
        self.start_compile()

    # ------------------------------------------------------------------
    # Project Save / Load (.bookproj)
    # ------------------------------------------------------------------

    def _save_project_dialog(self):
        if self.doc is None:
            return
        from app.tab_export import _safe_filename_stem

        stem = _safe_filename_stem(self.doc.meta.title)
        path_str, _ = QFileDialog.getSaveFileName(
            self,
            "Сохранить проект книги",
            f"{stem}.bookproj",
            "Проект BookPDF Studio (*.bookproj)",
        )
        if not path_str:
            return
        try:
            saved = save_project(
                path_str,
                self.doc,
                self.block_settings,
                self.cover_settings,
                self._excluded_pages,
            )
            self._log(f"Проект сохранён: {saved}")
            QMessageBox.information(
                self,
                "Проект сохранён",
                f"Все правки глав, настройки и обложка сохранены в:\n{saved}",
            )
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка сохранения проекта", f"Не удалось сохранить проект:\n{exc}")

    def _open_project_dialog(self):
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "Открыть проект BookPDF Studio",
            "",
            "Проект BookPDF Studio (*.bookproj)",
        )
        if path_str:
            self.open_project_file(path_str)

    def open_project_file(self, path_str: str):
        try:
            doc, blk, cov, excl = load_project(path_str)
            self.doc = doc
            self.last_result = None
            self._excluded_pages = excl
            self._dirty = True

            for k, v in blk.to_dict().items():
                setattr(self.block_settings, k, v)
            for k, v in cov.to_dict().items():
                setattr(self.cover_settings, k, v)

            self.tab_file.load_document(doc)
            self.tab_block.load_from_settings(self.block_settings)
            self.tab_cover.load_from_settings(self.cover_settings)
            self._log(f"Открыт проект: {path_str} («{doc.meta.title}», глав: {len(doc.chapters)})")
            self._set_busy(False, f"Проект «{doc.meta.title}» загружен. Готово к вёрстке.")
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка открытия проекта", f"Не удалось открыть проект:\n{exc}")

    # ------------------------------------------------------------------
    # Opening single file, multi-file collection, or appending files
    # ------------------------------------------------------------------

    def open_book_file(self, file_path: str):
        self.open_book_files([file_path])

    def open_book_files(self, file_paths: List[str]):
        paths = [p for p in file_paths if p]
        if not paths:
            return
        if len(paths) == 1 and Path(paths[0]).suffix.lower() == ".bookproj":
            self.open_project_file(paths[0])
            return
        if self._parse_worker and self._parse_worker.isRunning():
            return

        if len(paths) > 1:
            self._log(f"Склейка сборника из {len(paths)} файлов…")
            self._set_busy(True, f"Чтение и склейка {len(paths)} файлов в один сборник…")
        else:
            self._log(f"Открытие файла: {paths[0]}")
            self._set_busy(True, f"Чтение и разбор книги: {Path(paths[0]).name}…")

        self._parse_worker = ParseBookWorker(paths, self)
        self._parse_worker.finished_ok.connect(self._on_parse_ok)
        self._parse_worker.failed.connect(self._on_worker_error)
        self._parse_worker.start()

    def append_book_files(self, file_paths: List[str]):
        paths = [p for p in file_paths if p]
        if not paths:
            return
        if self.doc is None:
            self.open_book_files(paths)
            return
        if self._append_worker and self._append_worker.isRunning():
            return

        self._log(f"Добавление {len(paths)} файл(ов) в сборник…")
        self._set_busy(True, f"Добавление {len(paths)} файл(ов) в книгу…")

        self._append_worker = AppendFilesWorker(self.doc, paths, self)
        self._append_worker.finished_ok.connect(self._on_append_ok)
        self._append_worker.failed.connect(self._on_worker_error)
        self._append_worker.start()

    def _on_append_ok(self, added_chapters: int):
        if self.doc is None:
            return
        self.doc.source_format = "collection"
        self._excluded_pages.clear()
        self._dirty = True
        self.tab_file.load_document(self.doc)
        msg = f"Добавлено разделов в сборник: {added_chapters} (всего глав: {len(self.doc.chapters)})."
        self._log(msg)
        self._set_busy(False, msg)

    def _on_parse_ok(self, doc: BookDocument):
        self.doc = doc
        self.last_result = None
        self._excluded_pages.clear()
        self._dirty = True

        self.cover_settings.image_path = ""
        self.cover_settings.front_mode = "vector"
        self.cover_settings.image_has_text = False
        self.cover_settings.back_annotation = ""
        self.tab_cover.load_from_settings(self.cover_settings)
        if doc.meta.cover_image_path:
            self.tab_cover.set_extracted_cover_hint(doc.meta.cover_image_path)

        self.tab_file.load_document(doc)
        self._log(
            f"Загружено: «{doc.meta.title}» ({doc.source_format.upper()}), "
            f"глав: {len(doc.chapters)}, сносок: {doc.total_footnotes()}, фото: {doc.total_images()}"
        )
        self._set_busy(False, f"Книга «{doc.meta.title}» загружена ({len(doc.chapters)} глав). Готово к вёрстке.")

    # ------------------------------------------------------------------
    # Compilation
    # ------------------------------------------------------------------

    def start_compile(self):
        if self.doc is None:
            QMessageBox.information(self, "Нет книги", "Сначала перетащите или выберите файл книги на вкладке 1.")
            return
        if self._compile_worker and self._compile_worker.isRunning():
            return

        self._log("Запуск сборки Typst (блок + обложка)…")
        self._set_busy(True, "Вёрстка книжного блока и обложки в Typst…")

        self._compile_worker = CompilePdfWorker(
            doc=self.doc,
            block_settings=self.block_settings,
            cover_settings=self.cover_settings,
            build_dir=self._build_dir,
            compile_cover=True,
            excluded_pages=self._excluded_pages if self._excluded_pages else None,
            parent=self,
        )
        self._compile_worker.finished_ok.connect(self._on_compile_ok)
        self._compile_worker.failed.connect(self._on_worker_error)
        self._compile_worker.start()

    def _on_compile_ok(self, result: BuildResult):
        self.last_result = result
        self._dirty = False
        self.tab_cover.set_block_pages(result.block_pages)
        self.tab_preview.load_build_result(result)
        self.tab_export.update_from_result(result)

        spine_info = (
            f", корешок {result.cover_geometry.spine_mm:.2f} мм"
            if result.cover_geometry and result.cover_geometry.spine_mm > 0
            else ""
        )
        msg = f"Сборка завершена: {result.block_pages} стр.{spine_info}."
        self._log(msg)
        self._set_busy(False, msg)

    def _on_worker_error(self, friendly_msg: str, tb: str):
        self._log(f"ОШИБКА: {friendly_msg}\n{tb}")
        self._set_busy(False, "Произошла ошибка. Нажмите «Лог» для деталей.")

        box = QMessageBox(self)
        box.setIcon(QMessageBox.Critical)
        box.setWindowTitle("Ошибка — BookPDF Studio")
        box.setText(friendly_msg)
        box.setDetailedText(tb)
        box.setStandardButtons(QMessageBox.Ok)
        box.exec()

    def _show_log_dialog(self):
        dlg = LogDialog("\n".join(self._log_lines), self)
        dlg.exec()

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent):
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.toLocalFile()]
        if paths:
            self.tabs.setCurrentIndex(0)
            self.open_book_files(paths)

    def closeEvent(self, event):
        try:
            self.tab_preview._close_pdf()
            if self._build_dir.exists():
                shutil.rmtree(self._build_dir, ignore_errors=True)
        except Exception:
            pass
        super().closeEvent(event)
