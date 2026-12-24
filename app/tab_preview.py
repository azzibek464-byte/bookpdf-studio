"""Tab 4: Embedded PyMuPDF PDF previewer supporting Single Page and Book Spread modes."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Tuple

import pymupdf as fitz
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QImage, QPainter, QPen, QPixmap, QColor
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core.typst_builder import BuildResult


class TabPreview(QWidget):
    """Tab 4: Built-in viewer for block.pdf (single / spread) and cover.pdf."""

    rebuild_requested = Signal()
    exclude_pages_requested = Signal(list)   # list of 1-based page numbers in current view
    restore_pages_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._result: Optional[BuildResult] = None
        self._pdf_doc: Optional[fitz.Document] = None
        self._mode_target: str = "block"   # "block" | "cover"
        self._view_mode: str = "spread"    # "spread" | "single"
        self._current_idx: int = 0         # Index in spread list or 0-based page
        self._zoom: float = 1.0
        self._spreads: List[Tuple[Optional[int], Optional[int]]] = []
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        # Toolbar row 1
        bar1 = QHBoxLayout()

        self.btn_show_block = QPushButton("Книжный блок")
        self.btn_show_block.setCheckable(True)
        self.btn_show_block.setChecked(True)
        self.btn_show_block.clicked.connect(lambda: self._switch_target("block"))

        self.btn_show_cover = QPushButton("Обложка")
        self.btn_show_cover.setCheckable(True)
        self.btn_show_cover.clicked.connect(lambda: self._switch_target("cover"))

        self.view_mode_combo = QComboBox()
        self.view_mode_combo.addItem("Разворот книги (титул отдельно, далее пары)", "spread")
        self.view_mode_combo.addItem("Одна страница", "single")
        self.view_mode_combo.currentIndexChanged.connect(self._on_view_mode_changed)

        self.chapter_combo = QComboBox()
        self.chapter_combo.setMinimumWidth(200)
        self.chapter_combo.addItem("Переход к главе…", -1)
        self.chapter_combo.currentIndexChanged.connect(self._on_chapter_jump)

        self.btn_rebuild = QPushButton("Обновить предпросмотр")
        self.btn_rebuild.setProperty("primary", True)
        self.btn_rebuild.clicked.connect(self.rebuild_requested.emit)

        bar1.addWidget(self.btn_show_block)
        bar1.addWidget(self.btn_show_cover)
        bar1.addSpacing(8)
        bar1.addWidget(self.view_mode_combo)
        bar1.addSpacing(8)
        bar1.addWidget(self.chapter_combo, 1)
        bar1.addWidget(self.btn_rebuild)
        layout.addLayout(bar1)

        # Toolbar row 2: navigation & zoom
        bar2 = QHBoxLayout()

        self.btn_prev = QPushButton("◀ Назад")
        self.btn_prev.clicked.connect(self._prev_page)
        self.btn_next = QPushButton("Вперёд ▶")
        self.btn_next.clicked.connect(self._next_page)

        self.page_spin = QSpinBox()
        self.page_spin.setMinimum(1)
        self.page_spin.setMaximum(1)
        self.page_spin.setPrefix("Стр. ")
        self.page_spin.valueChanged.connect(self._on_page_spin_changed)

        self.page_info_lbl = QLabel("Нет данных")
        self.page_info_lbl.setStyleSheet("color: #495057; font-weight: 500;")

        self.btn_zoom_out = QPushButton("−")
        self.btn_zoom_out.setFixedWidth(34)
        self.btn_zoom_out.clicked.connect(lambda: self._change_zoom(-0.15))
        self.zoom_lbl = QLabel("100%")
        self.zoom_lbl.setFixedWidth(48)
        self.zoom_lbl.setAlignment(Qt.AlignCenter)
        self.btn_zoom_in = QPushButton("+")
        self.btn_zoom_in.setFixedWidth(34)
        self.btn_zoom_in.clicked.connect(lambda: self._change_zoom(0.15))
        self.btn_zoom_reset = QPushButton("100%")
        self.btn_zoom_reset.clicked.connect(self._reset_zoom)

        self.btn_exclude_page = QPushButton("Исключить стр…")
        self.btn_exclude_page.setToolTip(
            "Убрать конкретную страницу из итогового PDF (например, лишний оборот) с пересчётом корешка обложки."
        )
        self.btn_exclude_page.clicked.connect(self._ask_exclude_page)

        self.btn_restore_pages = QPushButton("Вернуть все стр.")
        self.btn_restore_pages.setVisible(False)
        self.btn_restore_pages.clicked.connect(self.restore_pages_requested.emit)

        self.status_badge = QLabel("Ожидание сборки")
        self.status_badge.setStyleSheet("color: #5C6573;")

        bar2.addWidget(self.btn_prev)
        bar2.addWidget(self.btn_next)
        bar2.addWidget(self.page_spin)
        bar2.addWidget(self.page_info_lbl)
        bar2.addSpacing(8)
        bar2.addWidget(self.btn_exclude_page)
        bar2.addWidget(self.btn_restore_pages)
        bar2.addStretch(1)
        bar2.addWidget(self.status_badge)
        bar2.addSpacing(12)
        bar2.addWidget(self.btn_zoom_out)
        bar2.addWidget(self.zoom_lbl)
        bar2.addWidget(self.btn_zoom_in)
        bar2.addWidget(self.btn_zoom_reset)
        layout.addLayout(bar2)

        # Scrollable canvas
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setAlignment(Qt.AlignCenter)
        self.scroll_area.setStyleSheet("background-color: #DCD9D0; border-radius: 6px;")

        self.canvas_lbl = QLabel("Загрузите книгу и нажмите «Обновить предпросмотр».")
        self.canvas_lbl.setAlignment(Qt.AlignCenter)
        self.canvas_lbl.setStyleSheet("background-color: #DCD9D0; color: #495057; padding: 24px;")
        self.scroll_area.setWidget(self.canvas_lbl)
        layout.addWidget(self.scroll_area, 1)

    def _ask_exclude_page(self):
        if not self._result or self._mode_target != "block":
            return
        cur_p = self.page_spin.value()
        text, ok = QInputDialog.getText(
            self,
            "Исключить страницы из PDF",
            "Укажите номера страниц для исключения (через запятую, например: 4 или 4, 6).\n"
            "Корешок обложки пересчитается автоматически.\n"
            "Совет: чтобы удалить текст внутри главы без сбоя нумерации, лучше использовать «Редактировать текст» на вкладке 1.",
            text=str(cur_p),
        )
        if not ok or not text.strip():
            return
        nums = []
        for part in text.replace(";", ",").split(","):
            p = part.strip()
            if p.isdigit():
                n = int(p)
                if 1 <= n <= self._result.block_pages:
                    nums.append(n)
        if not nums:
            QMessageBox.warning(self, "Некорректный номер", "Введите корректные номера страниц.")
            return
        self.exclude_pages_requested.emit(nums)

    def set_building_state(self, building: bool):
        self.btn_rebuild.setEnabled(not building)
        self.status_badge.setText("⏳ Сборка PDF…" if building else "✓ Готово")

    def load_build_result(self, result: BuildResult):
        self._result = result
        excl_note = f" (искл.: {len(result.excluded_pages)})" if result.excluded_pages else ""
        self.status_badge.setText(f"✓ Собрано ({result.block_pages} стр.{excl_note})")
        self.btn_restore_pages.setVisible(bool(result.excluded_pages))
        if result.excluded_pages:
            self.btn_restore_pages.setText(f"Вернуть все стр. ({len(result.excluded_pages)})")

        # Populate chapter jump combo
        self.chapter_combo.blockSignals(True)
        self.chapter_combo.clear()
        self.chapter_combo.addItem("Переход к главе…", -1)
        self.chapter_combo.addItem("Титульный лист (стр. 1)", 1)
        if result.block_pages >= 3:
            self.chapter_combo.addItem("Содержание (стр. 3)", 3)
        for title, pno in result.chapter_pages:
            short = title if len(title) <= 44 else title[:41] + "…"
            self.chapter_combo.addItem(f"{short} (стр. {pno})", pno)
        self.chapter_combo.blockSignals(False)

        self._open_active_pdf(keep_position=True)

    def _close_pdf(self):
        if self._pdf_doc is not None:
            try:
                self._pdf_doc.close()
            except Exception:
                pass
            self._pdf_doc = None

    def _switch_target(self, target: str):
        self._mode_target = target
        self.btn_show_block.setChecked(target == "block")
        self.btn_show_cover.setChecked(target == "cover")
        self.view_mode_combo.setEnabled(target == "block")
        self.chapter_combo.setEnabled(target == "block")
        self.btn_exclude_page.setEnabled(target == "block")
        self._open_active_pdf(keep_position=False)

    def _open_active_pdf(self, keep_position: bool = False):
        self._close_pdf()
        if not self._result:
            return
        pdf_path = (
            self._result.cover_pdf
            if self._mode_target == "cover" and self._result.cover_pdf
            else self._result.block_pdf
        )
        if not pdf_path or not pdf_path.exists():
            self.canvas_lbl.setText("PDF ещё не собран.")
            return

        self._pdf_doc = fitz.open(str(pdf_path))
        total = self._pdf_doc.page_count
        self._rebuild_spreads(total)

        if not keep_position or self._current_idx >= len(self._spreads):
            self._current_idx = 0

        self.page_spin.blockSignals(True)
        self.page_spin.setMaximum(max(1, total))
        self.page_spin.blockSignals(False)
        self._render_current()

    def _rebuild_spreads(self, total_pages: int):
        self._spreads = []
        if total_pages <= 0:
            return
        if self._mode_target == "cover" or self._view_mode == "single":
            self._spreads = [(i, None) for i in range(total_pages)]
            return
        # Book spread mode: Page 1 (title) solo on right, then pairs (2,3), (4,5), ...
        self._spreads.append((None, 0))
        p = 1
        while p < total_pages:
            left = p
            right = p + 1 if p + 1 < total_pages else None
            self._spreads.append((left, right))
            p += 2

    def _on_view_mode_changed(self):
        self._view_mode = self.view_mode_combo.currentData()
        if self._pdf_doc:
            self._rebuild_spreads(self._pdf_doc.page_count)
            self._current_idx = min(self._current_idx, max(0, len(self._spreads) - 1))
            self._render_current()

    def _on_chapter_jump(self):
        pno = self.chapter_combo.currentData()
        if not pno or pno < 1 or not self._pdf_doc:
            return
        self._jump_to_page_1based(int(pno))

    def _on_page_spin_changed(self, val: int):
        if self._pdf_doc:
            self._jump_to_page_1based(val)

    def _jump_to_page_1based(self, page_1: int):
        target0 = max(0, min(self._pdf_doc.page_count - 1, page_1 - 1))
        for idx, (l, r) in enumerate(self._spreads):
            if l == target0 or r == target0:
                self._current_idx = idx
                self._render_current()
                return

    def _prev_page(self):
        if self._current_idx > 0:
            self._current_idx -= 1
            self._render_current()

    def _next_page(self):
        if self._current_idx + 1 < len(self._spreads):
            self._current_idx += 1
            self._render_current()

    def _change_zoom(self, delta: float):
        self._zoom = max(0.45, min(2.5, round(self._zoom + delta, 2)))
        self.zoom_lbl.setText(f"{int(round(self._zoom * 100))}%")
        self._render_current()

    def _reset_zoom(self):
        self._zoom = 1.0
        self.zoom_lbl.setText("100%")
        self._render_current()

    def _render_page_qimage(self, pno: int, scale: float) -> QImage:
        page = self._pdf_doc.load_page(pno)
        mat = fitz.Matrix(scale, scale)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888)
        return img.copy()

    def _render_current(self):
        if not self._pdf_doc or not self._spreads:
            return

        total = self._pdf_doc.page_count
        left_p, right_p = self._spreads[self._current_idx]
        base_scale = 1.35 * self._zoom if self._mode_target == "block" else 1.15 * self._zoom

        if self._mode_target == "cover" or self._view_mode == "single":
            pno = left_p if left_p is not None else right_p
            qimg = self._render_page_qimage(pno, base_scale)
            canvas = QPixmap(qimg.width() + 24, qimg.height() + 24)
            canvas.fill(QColor("#DCD9D0"))
            painter = QPainter(canvas)
            painter.drawImage(12, 12, qimg)
            painter.setPen(QPen(QColor("#A8A49B"), 1))
            painter.drawRect(12, 12, qimg.width() - 1, qimg.height() - 1)
            painter.end()
            self.canvas_lbl.setPixmap(canvas)
            self.page_info_lbl.setText(f"Страница {pno + 1} из {total}")
            self._sync_spin(pno + 1)
        else:
            # Spread mode
            ref_p = left_p if left_p is not None else right_p
            ref_img = self._render_page_qimage(ref_p, base_scale)
            pw, ph = ref_img.width(), ref_img.height()
            left_img = self._render_page_qimage(left_p, base_scale) if left_p is not None else None
            right_img = self._render_page_qimage(right_p, base_scale) if right_p is not None else None

            if left_img is None and right_img is not None:
                # Title page solo (centered cleanly)
                canvas = QPixmap(pw + 32, ph + 32)
                canvas.fill(QColor("#DCD9D0"))
                painter = QPainter(canvas)
                painter.drawImage(16, 16, right_img)
                painter.setPen(QPen(QColor("#A8A49B"), 1))
                painter.drawRect(16, 16, pw - 1, ph - 1)
                painter.end()
                self.canvas_lbl.setPixmap(canvas)
                self.page_info_lbl.setText(f"Титульный лист (стр. {right_p + 1} из {total})")
                self._sync_spin(right_p + 1)
            else:
                canvas = QPixmap(pw * 2 + 34, ph + 32)
                canvas.fill(QColor("#DCD9D0"))
                painter = QPainter(canvas)
                if left_img is not None:
                    painter.drawImage(16, 16, left_img)
                if right_img is not None:
                    painter.drawImage(16 + pw + 2, 16, right_img)
                # Subtle center spine shadow line
                painter.setPen(QPen(QColor("#99948A"), 2))
                painter.drawLine(16 + pw + 1, 16, 16 + pw + 1, 16 + ph)
                painter.setPen(QPen(QColor("#A8A49B"), 1))
                painter.drawRect(16, 16, pw * 2 + 1, ph - 1)
                painter.end()
                self.canvas_lbl.setPixmap(canvas)

                if left_p is not None and right_p is not None:
                    self.page_info_lbl.setText(f"Разворот: стр. {left_p + 1}–{right_p + 1} из {total}")
                    self._sync_spin(left_p + 1)
                else:
                    self.page_info_lbl.setText(f"Страница {left_p + 1} из {total}")
                    self._sync_spin(left_p + 1)

        self.btn_prev.setEnabled(self._current_idx > 0)
        self.btn_next.setEnabled(self._current_idx + 1 < len(self._spreads))

    def _sync_spin(self, val: int):
        self.page_spin.blockSignals(True)
        self.page_spin.setValue(val)
        self.page_spin.blockSignals(False)

    def closeEvent(self, event):
        self._close_pdf()
        super().closeEvent(event)
