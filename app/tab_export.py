"""Tab 5: Print-shop preflight summary and 1-click PDF / Typst source export."""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.model import BlockSettings, BookDocument, CoverSettings
from core.preflight import PreflightReport, run_preflight
from core.typst_builder import (
    BuildResult,
    create_trial_print_pdf,
    export_typst_sources,
)


def _safe_filename_stem(title: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", (title or "book").strip())
    cleaned = re.sub(r"\s+", "_", cleaned).strip("._")
    return cleaned[:64] or "book"


class TabExport(QWidget):
    """Tab 5: Preflight check summary and export actions for print shops."""

    rebuild_requested = Signal()

    def __init__(
        self,
        get_doc: Callable[[], Optional[BookDocument]],
        get_block: Callable[[], BlockSettings],
        get_cover: Callable[[], CoverSettings],
        parent=None,
    ):
        super().__init__(parent)
        self._get_doc = get_doc
        self._get_block = get_block
        self._get_cover = get_cover
        self._result: Optional[BuildResult] = None
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(14)

        # 1. Print summary metrics grid
        summary_group = QGroupBox("Сводка для типографии (проверка готовности)")
        sg = QGridLayout(summary_group)
        sg.setHorizontalSpacing(18)
        sg.setVerticalSpacing(10)

        self.val_pages = self._metric_label("—")
        self.val_sheets = self._metric_label("—")
        self.val_multiples = self._metric_label("—")
        self.val_spine = self._metric_label("—")
        self.val_block_size = self._metric_label("—")
        self.val_cover_size = self._metric_label("—")

        sg.addWidget(QLabel("Итого страниц в блоке:"), 0, 0)
        sg.addWidget(self.val_pages, 0, 1)
        sg.addWidget(QLabel("Листов бумаги (двусторонняя):"), 0, 2)
        sg.addWidget(self.val_sheets, 0, 3)

        sg.addWidget(QLabel("Кратность 2 / 4 / 16:"), 1, 0)
        sg.addWidget(self.val_multiples, 1, 1)
        sg.addWidget(QLabel("Толщина корешка:"), 1, 2)
        sg.addWidget(self.val_spine, 1, 3)

        sg.addWidget(QLabel("Формат блока:"), 2, 0)
        sg.addWidget(self.val_block_size, 2, 1)
        sg.addWidget(QLabel("Размер файла обложки:"), 2, 2)
        sg.addWidget(self.val_cover_size, 2, 3)

        layout.addWidget(summary_group)

        # 2. Preflight status banners
        self.ok_banner = QLabel("Нажмите «Собрать и проверить», чтобы сформировать готовые PDF для печати.")
        self.ok_banner.setObjectName("OkBanner")
        self.ok_banner.setWordWrap(True)
        layout.addWidget(self.ok_banner)

        self.warn_banner = QLabel("")
        self.warn_banner.setObjectName("WarnBanner")
        self.warn_banner.setWordWrap(True)
        self.warn_banner.setVisible(False)
        layout.addWidget(self.warn_banner)

        # Reminder for print shops
        tip_banner = QLabel(
            "💡 Памятка для типографии: спуск полос в буклет делать НЕ нужно — "
            "типография делает спуск сама из пополосного PDF (block.pdf). "
            "Отправляйте в типографию 2 файла: внутренний блок (*_block.pdf) и разворот обложки (*_cover.pdf)."
        )
        tip_banner.setObjectName("InfoBanner")
        tip_banner.setWordWrap(True)
        layout.addWidget(tip_banner)

        # 3. Export action buttons
        actions_group = QGroupBox("Сохранение готовых файлов")
        ag = QGridLayout(actions_group)
        ag.setSpacing(12)

        self.btn_rebuild = QPushButton("🔄 Пересобрать блок и обложку сейчас")
        self.btn_rebuild.clicked.connect(self.rebuild_requested.emit)

        self.btn_save_block = QPushButton("📘 Сохранить внутренний блок (*_block.pdf)")
        self.btn_save_block.setProperty("primary", True)
        self.btn_save_block.setMinimumHeight(46)
        self.btn_save_block.clicked.connect(self._save_block_pdf)

        self.btn_save_cover = QPushButton("🎨 Сохранить обложку с корешком (*_cover.pdf)")
        self.btn_save_cover.setProperty("accent", True)
        self.btn_save_cover.setMinimumHeight(46)
        self.btn_save_cover.clicked.connect(self._save_cover_pdf)

        self.btn_save_both = QPushButton("📦 Сохранить оба PDF в выбранную папку (блок + обложка)")
        self.btn_save_both.setMinimumHeight(40)
        self.btn_save_both.clicked.connect(self._save_both_pdfs)

        self.btn_trial_print = QPushButton("🖨 Пробная печать (4 стр.: титул + содержание + разворот главы)")
        self.btn_trial_print.setMinimumHeight(38)
        self.btn_trial_print.clicked.connect(self._save_trial_print)

        self.btn_save_typst = QPushButton("🛠 Сохранить исходники Typst (.typ + assets/) для ручной правки")
        self.btn_save_typst.setMinimumHeight(38)
        self.btn_save_typst.clicked.connect(self._save_typst_sources)

        ag.addWidget(self.btn_save_block, 0, 0)
        ag.addWidget(self.btn_save_cover, 0, 1)
        ag.addWidget(self.btn_save_both, 1, 0, 1, 2)
        ag.addWidget(self.btn_trial_print, 2, 0)
        ag.addWidget(self.btn_save_typst, 2, 1)
        ag.addWidget(self.btn_rebuild, 3, 0, 1, 2)

        layout.addWidget(actions_group)
        layout.addStretch(1)
        self._set_export_buttons_enabled(False)

    def _metric_label(self, txt: str) -> QLabel:
        lbl = QLabel(txt)
        lbl.setStyleSheet("font-size: 14px; font-weight: 700; color: #1D3557;")
        return lbl

    def _set_export_buttons_enabled(self, enabled: bool):
        for btn in (
            self.btn_save_block,
            self.btn_save_cover,
            self.btn_save_both,
            self.btn_trial_print,
            self.btn_save_typst,
        ):
            btn.setEnabled(enabled)

    def update_from_result(self, result: BuildResult):
        self._result = result
        block = self._get_block()
        cover = self._get_cover()
        report: PreflightReport = run_preflight(result.block_pages, block, cover)

        self.val_pages.setText(f"{report.block_pages} стр.")
        self.val_sheets.setText(f"{report.sheets_count} листов")

        m2 = "✓ 2" if report.divisible_by_2 else "✗ 2"
        m4 = "✓ 4" if report.divisible_by_4 else "✗ 4"
        m16 = "✓ 16" if report.divisible_by_16 else "✗ 16"
        self.val_multiples.setText(f"{m2}   |   {m4}   |   {m16}")

        g = report.geometry
        if g.binding_type == "spiral":
            self.val_spine.setText("Без корешка (пружина)")
        else:
            self.val_spine.setText(f"{g.spine_mm:.2f} мм")

        self.val_block_size.setText(f"{block.page_width_mm:.1f} × {block.page_height_mm:.1f} мм")
        pages_suffix = f" ({g.page_count} стр.)" if g.page_count > 1 else " (разворот)"
        self.val_cover_size.setText(f"{g.total_width_mm:.2f} × {g.total_height_mm:.2f} мм{pages_suffix}")

        if report.ok_notes:
            self.ok_banner.setText("✓ " + "\n✓ ".join(report.ok_notes))
            self.ok_banner.setVisible(True)
        else:
            self.ok_banner.setVisible(False)

        if report.warnings:
            self.warn_banner.setText("⚠ " + "\n⚠ ".join(report.warnings))
            self.warn_banner.setVisible(True)
        else:
            self.warn_banner.setVisible(False)

        self._set_export_buttons_enabled(True)

    def _default_stem(self) -> str:
        doc = self._get_doc()
        return _safe_filename_stem(doc.meta.title if doc else "book")

    def _save_block_pdf(self):
        if not self._result or not self._result.block_pdf.exists():
            return
        stem = self._default_stem()
        path_str, _ = QFileDialog.getSaveFileName(
            self,
            "Сохранить внутренний блок книги",
            f"{stem}_block.pdf",
            "PDF-документ (*.pdf)",
        )
        if not path_str:
            return
        shutil.copy2(self._result.block_pdf, Path(path_str))
        QMessageBox.information(self, "Готово", f"Внутренний блок сохранён:\n{path_str}")

    def _save_cover_pdf(self):
        if not self._result or not self._result.cover_pdf or not self._result.cover_pdf.exists():
            return
        stem = self._default_stem()
        path_str, _ = QFileDialog.getSaveFileName(
            self,
            "Сохранить обложку для типографии",
            f"{stem}_cover.pdf",
            "PDF-документ (*.pdf)",
        )
        if not path_str:
            return
        shutil.copy2(self._result.cover_pdf, Path(path_str))
        QMessageBox.information(self, "Готово", f"Обложка сохранена:\n{path_str}")

    def _save_both_pdfs(self):
        if not self._result or not self._result.block_pdf.exists():
            return
        folder = QFileDialog.getExistingDirectory(self, "Выберите папку для сохранения PDF")
        if not folder:
            return
        out_dir = Path(folder)
        stem = self._default_stem()
        blk_dst = out_dir / f"{stem}_block.pdf"
        shutil.copy2(self._result.block_pdf, blk_dst)
        msg = f"Сохранены файлы:\n• {blk_dst}"
        if self._result.cover_pdf and self._result.cover_pdf.exists():
            cov_dst = out_dir / f"{stem}_cover.pdf"
            shutil.copy2(self._result.cover_pdf, cov_dst)
            msg += f"\n• {cov_dst}"
        QMessageBox.information(self, "Экспорт завершён", msg)

    def _save_trial_print(self):
        if not self._result or not self._result.block_pdf.exists():
            return
        stem = self._default_stem()
        path_str, _ = QFileDialog.getSaveFileName(
            self,
            "Сохранить пробную печать (4 страницы)",
            f"{stem}_trial_4pages.pdf",
            "PDF-документ (*.pdf)",
        )
        if not path_str:
            return
        create_trial_print_pdf(self._result.block_pdf, self._result.chapter_pages, Path(path_str))
        QMessageBox.information(
            self,
            "Пробная печать готова",
            f"Файл пробной печати (4 страницы: титул, содержание, разворот первой главы) сохранён:\n{path_str}",
        )

    def _save_typst_sources(self):
        if not self._result or not self._result.build_dir.exists():
            return
        folder = QFileDialog.getExistingDirectory(self, "Выберите папку для сохранения исходников Typst")
        if not folder:
            return
        stem = self._default_stem()
        target = Path(folder) / f"{stem}_typst_src"
        export_typst_sources(self._result.build_dir, target)
        QMessageBox.information(
            self,
            "Исходники Typst сохранены",
            f"Файлы template.typ, book.typ, cover.typ и assets/ сохранены в:\n{target}",
        )
