"""Tab 3: Print-ready color cover designer (КБС / Пружина / 7БЦ, photo upload, edge-color matching, AI prompt)."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from core.cover_utils import extract_matching_colors, generate_cover_prompt
from core.model import (
    BlockSettings,
    BookMeta,
    COVER_PALETTES,
    CoverSettings,
    PAPER_THICKNESS_PRESETS,
)
from core.preflight import calculate_cover_geometry


class TabCover(QWidget):
    """Tab 3: Cover binding, spine calculation, front photo/vector design, back cover, and AI prompt."""

    settings_changed = Signal()

    def __init__(
        self,
        cover_settings: CoverSettings,
        get_block_settings: Callable[[], BlockSettings],
        get_book_meta: Callable[[], BookMeta],
        parent=None,
    ):
        super().__init__(parent)
        self.cover = cover_settings
        self._get_block = get_block_settings
        self._get_meta = get_book_meta
        self._block_pages: int = 120
        self._syncing = False
        self._build_ui()
        self.load_from_settings(cover_settings)

    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setSpacing(12)

        # Live calculated geometry summary banner
        self.geom_banner = QLabel("")
        self.geom_banner.setObjectName("InfoBanner")
        self.geom_banner.setWordWrap(True)
        layout.addWidget(self.geom_banner)

        # 1. Binding & Spine geometry
        row1 = QHBoxLayout()

        bind_group = QGroupBox("Переплёт, бумага и точный корешок")
        bf = QFormLayout(bind_group)

        self.bind_combo = QComboBox()
        self.bind_combo.addItem("Мягкий (термоклей / КБС) — единый разворот", "soft_kbs")
        self.bind_combo.addItem("Пружина — 2 отдельные страницы (лицо + задник)", "spiral")
        self.bind_combo.addItem("Твёрдый переплёт (7БЦ) — с кантами, расставом и загибом", "hardcover_7bc")
        self.bind_combo.currentIndexChanged.connect(self._on_binding_changed)

        self.paper_thick_combo = QComboBox()
        for key, (label, _val) in PAPER_THICKNESS_PRESETS.items():
            self.paper_thick_combo.addItem(label, key)
        self.paper_thick_combo.currentIndexChanged.connect(self._on_paper_thick_changed)

        self.spin_sheet_mm = QDoubleSpinBox()
        self.spin_sheet_mm.setRange(0.050, 0.300)
        self.spin_sheet_mm.setDecimals(3)
        self.spin_sheet_mm.setSingleStep(0.005)
        self.spin_sheet_mm.setSuffix(" мм/лист")
        self.spin_sheet_mm.valueChanged.connect(self._on_any_change)

        self.chk_manual_spine = QCheckBox("Задать корешок вручную (значение от типографии):")
        self.spin_manual_spine = QDoubleSpinBox()
        self.spin_manual_spine.setRange(2.0, 90.0)
        self.spin_manual_spine.setDecimals(2)
        self.spin_manual_spine.setSuffix(" мм")
        self.spin_manual_spine.setValue(12.0)
        self.spin_manual_spine.setEnabled(False)
        self.chk_manual_spine.toggled.connect(self._on_manual_spine_toggled)
        self.spin_manual_spine.valueChanged.connect(self._on_any_change)

        manual_row = QHBoxLayout()
        manual_row.addWidget(self.chk_manual_spine)
        manual_row.addWidget(self.spin_manual_spine)

        self.bleed_combo = QComboBox()
        self.bleed_combo.addItem("3 мм (стандарт типографий)", 3.0)
        self.bleed_combo.addItem("5 мм (повышенный запас)", 5.0)
        self.bleed_combo.addItem("0 мм (без вылетов)", 0.0)
        self.bleed_combo.currentIndexChanged.connect(self._on_any_change)

        self.chk_crop_marks = QCheckBox("Добавить метки реза и биговки в поле вылета (если просит типография)")
        self.chk_crop_marks.toggled.connect(self._on_any_change)

        bf.addRow("Тип переплёта:", self.bind_combo)
        bf.addRow("Бумага блока:", self.paper_thick_combo)
        bf.addRow("Толщина 1 листа:", self.spin_sheet_mm)
        bf.addRow(manual_row)
        bf.addRow("Вылеты под обрез:", self.bleed_combo)
        bf.addRow(self.chk_crop_marks)

        # 7БЦ extra params container
        self.hc_widget = QWidget()
        hc_grid = QGridLayout(self.hc_widget)
        hc_grid.setContentsMargins(0, 4, 0, 0)
        self.spin_hc_turnin = QDoubleSpinBox()
        self.spin_hc_turnin.setRange(10.0, 25.0)
        self.spin_hc_turnin.setValue(17.0)
        self.spin_hc_turnin.setSuffix(" мм")
        self.spin_hc_overhang = QDoubleSpinBox()
        self.spin_hc_overhang.setRange(0.0, 6.0)
        self.spin_hc_overhang.setValue(3.0)
        self.spin_hc_overhang.setSuffix(" мм")
        self.spin_hc_hinge = QDoubleSpinBox()
        self.spin_hc_hinge.setRange(0.0, 12.0)
        self.spin_hc_hinge.setValue(7.0)
        self.spin_hc_hinge.setSuffix(" мм")
        for sp in (self.spin_hc_turnin, self.spin_hc_overhang, self.spin_hc_hinge):
            sp.valueChanged.connect(self._on_any_change)
        hc_grid.addWidget(QLabel("Загиб 7БЦ:"), 0, 0)
        hc_grid.addWidget(self.spin_hc_turnin, 0, 1)
        hc_grid.addWidget(QLabel("Канты:"), 0, 2)
        hc_grid.addWidget(self.spin_hc_overhang, 0, 3)
        hc_grid.addWidget(QLabel("Расстав:"), 0, 4)
        hc_grid.addWidget(self.spin_hc_hinge, 0, 5)
        bf.addRow(self.hc_widget)

        row1.addWidget(bind_group, 1)

        # 2. Front cover design (Photo / Vector + Color Matching)
        front_group = QGroupBox("Лицевая сторона (своя картинка или цветная обложка)")
        fg = QVBoxLayout(front_group)

        photo_row = QHBoxLayout()
        self.thumb_lbl = QLabel("Векторная\nобложка")
        self.thumb_lbl.setFixedSize(78, 114)
        self.thumb_lbl.setAlignment(Qt.AlignCenter)
        self.thumb_lbl.setStyleSheet(
            "border: 1px solid #CFCBC0; border-radius: 5px; background: #F0EEE8; color: #5C6573; font-size: 11px;"
        )
        photo_row.addWidget(self.thumb_lbl)

        photo_btns = QVBoxLayout()
        self.btn_choose_img = QPushButton("Загрузить свою картинку обложки (JPG / PNG)…")
        self.btn_choose_img.setProperty("primary", True)
        self.btn_choose_img.clicked.connect(self._choose_cover_image)

        self.btn_match_color = QPushButton("Подобрать цвет задника и корешка под картинку")
        self.btn_match_color.clicked.connect(self._auto_match_colors)

        self.btn_clear_img = QPushButton("Убрать картинку (использовать цветную обложку)")
        self.btn_clear_img.clicked.connect(self._clear_cover_image)

        photo_btns.addWidget(self.btn_choose_img)
        photo_btns.addWidget(self.btn_match_color)
        photo_btns.addWidget(self.btn_clear_img)
        photo_row.addLayout(photo_btns, 1)
        fg.addLayout(photo_row)

        self.chk_img_has_text = QCheckBox("На картинке уже есть название и автор (не печатать текст поверх)")
        self.chk_img_has_text.toggled.connect(self._on_any_change)
        fg.addWidget(self.chk_img_has_text)

        scrim_row = QHBoxLayout()
        scrim_row.addWidget(QLabel("Затемнение под текст:"))
        self.scrim_slider = QSlider(Qt.Horizontal)
        self.scrim_slider.setRange(0, 85)
        self.scrim_slider.setValue(35)
        self.scrim_lbl = QLabel("35%")
        self.scrim_slider.valueChanged.connect(self._on_scrim_changed)
        scrim_row.addWidget(self.scrim_slider, 1)
        scrim_row.addWidget(self.scrim_lbl)
        fg.addLayout(scrim_row)

        pal_row = QHBoxLayout()
        pal_row.addWidget(QLabel("Палитра:"))
        self.palette_combo = QComboBox()
        for pid, pdata in COVER_PALETTES.items():
            self.palette_combo.addItem(pdata["name"], pid)
        self.palette_combo.currentIndexChanged.connect(self._on_palette_changed)
        pal_row.addWidget(self.palette_combo, 1)
        fg.addLayout(pal_row)

        color_row = QHBoxLayout()
        self.btn_col_bg = QPushButton("Цвет фона")
        self.btn_col_accent = QPushButton("Цвет акцента")
        self.btn_col_text = QPushButton("Цвет текста")
        self.btn_col_bg.clicked.connect(lambda: self._pick_color("bg_color_hex"))
        self.btn_col_accent.clicked.connect(lambda: self._pick_color("accent_color_hex"))
        self.btn_col_text.clicked.connect(lambda: self._pick_color("text_color_hex"))
        color_row.addWidget(self.btn_col_bg)
        color_row.addWidget(self.btn_col_accent)
        color_row.addWidget(self.btn_col_text)
        fg.addLayout(color_row)

        self.btn_copy_prompt = QPushButton("Скопировать промпт для генерации обложки (2:3, без текста)")
        self.btn_copy_prompt.clicked.connect(self._copy_ai_prompt)
        fg.addWidget(self.btn_copy_prompt)

        row1.addWidget(front_group, 1)
        layout.addLayout(row1)

        # 3. Back cover & Spine text
        back_group = QGroupBox("Задняя сторонка и корешок")
        bg_grid = QGridLayout(back_group)

        self.ed_back_quote = QPlainTextEdit()
        self.ed_back_quote.setMaximumHeight(54)
        self.ed_back_quote.setPlaceholderText("Короткая яркая цитата из книги или отзыв (необязательно)")

        self.ed_back_ann = QPlainTextEdit()
        self.ed_back_ann.setMaximumHeight(90)
        self.ed_back_ann.setPlaceholderText(
            "Текст аннотации для задней обложки (если оставить пустым — автоматически возьмётся аннотация из вкладки 1)"
        )

        self.ed_back_bullets = QPlainTextEdit()
        self.ed_back_bullets.setMaximumHeight(74)
        self.ed_back_bullets.setPlaceholderText(
            "Ключевые тезисы (по одному на строку, необязательно), например:\n"
            "Практические советы с первого дня\n"
            "Реальные примеры и разборы"
        )

        self.chk_show_isbn = QCheckBox("Показать плашку ISBN внизу задней обложки")
        self.spine_dir_combo = QComboBox()
        self.spine_dir_combo.addItem("-90° снизу вверх (российский книжный стандарт)", "-90")
        self.spine_dir_combo.addItem("+90° сверху вниз (европейский/англоязычный стандарт)", "+90")

        bg_grid.addWidget(QLabel("Цитата сверху:"), 0, 0, Qt.AlignTop)
        bg_grid.addWidget(self.ed_back_quote, 0, 1)
        bg_grid.addWidget(QLabel("Аннотация:"), 1, 0, Qt.AlignTop)
        bg_grid.addWidget(self.ed_back_ann, 1, 1)
        bg_grid.addWidget(QLabel("Тезисы / буллеты:"), 2, 0, Qt.AlignTop)
        bg_grid.addWidget(self.ed_back_bullets, 2, 1)
        bg_grid.addWidget(QLabel("Текст на корешке:"), 3, 0)
        bg_grid.addWidget(self.spine_dir_combo, 3, 1)
        bg_grid.addWidget(self.chk_show_isbn, 4, 1)

        for ed in (self.ed_back_quote, self.ed_back_ann, self.ed_back_bullets):
            ed.textChanged.connect(self._on_any_change)
        self.chk_show_isbn.toggled.connect(self._on_any_change)
        self.spine_dir_combo.currentIndexChanged.connect(self._on_any_change)

        layout.addWidget(back_group)
        layout.addStretch(1)

        scroll.setWidget(content)
        outer.addWidget(scroll)

    def set_block_pages(self, pages: int):
        self._block_pages = max(2, pages)
        self.refresh_geometry_banner()

    def set_extracted_cover_hint(self, cover_img_path: str):
        """If the source FB2/EPUB had a cover image, offer/load it cleanly when user hasn't picked one."""
        if cover_img_path and Path(cover_img_path).exists() and not self.cover.image_path:
            self.cover.image_path = cover_img_path
            self.cover.front_mode = "image"
            self.cover.image_has_text = True
            self._update_thumb()
            try:
                bg, acc, txt = extract_matching_colors(cover_img_path)
                self.cover.bg_color_hex = bg
                self.cover.accent_color_hex = acc
                self.cover.text_color_hex = txt
            except Exception:
                pass
            self.load_from_settings(self.cover)

    def load_from_settings(self, c: CoverSettings):
        self._syncing = True
        try:
            self.cover = c
            idx = self.bind_combo.findData(c.binding_type)
            if idx >= 0:
                self.bind_combo.setCurrentIndex(idx)
            pidx = self.paper_thick_combo.findData(c.paper_preset)
            if pidx >= 0:
                self.paper_thick_combo.setCurrentIndex(pidx)
            self.spin_sheet_mm.setValue(c.sheet_thickness_mm)

            has_manual = c.manual_spine_mm is not None and c.manual_spine_mm > 0
            self.chk_manual_spine.setChecked(has_manual)
            self.spin_manual_spine.setEnabled(has_manual)
            if has_manual:
                self.spin_manual_spine.setValue(float(c.manual_spine_mm))

            bidx = self.bleed_combo.findData(c.bleed_mm)
            if bidx >= 0:
                self.bleed_combo.setCurrentIndex(bidx)
            self.chk_crop_marks.setChecked(c.crop_marks)

            self.spin_hc_turnin.setValue(c.hardcover_turn_in_mm)
            self.spin_hc_overhang.setValue(c.hardcover_overhang_mm)
            self.spin_hc_hinge.setValue(c.hardcover_hinge_mm)
            self.hc_widget.setVisible(c.binding_type == "hardcover_7bc")

            self.chk_img_has_text.setChecked(c.image_has_text)
            pct = int(round(c.scrim_opacity * 100))
            self.scrim_slider.setValue(pct)
            self.scrim_lbl.setText(f"{pct}%")

            pal_idx = self.palette_combo.findData(c.palette_id)
            if pal_idx >= 0:
                self.palette_combo.setCurrentIndex(pal_idx)

            self.ed_back_quote.setPlainText(c.back_quote)
            self.ed_back_ann.setPlainText(c.back_annotation)
            self.ed_back_bullets.setPlainText(c.back_bullets)
            self.chk_show_isbn.setChecked(c.show_isbn)
            sidx = self.spine_dir_combo.findData(c.spine_direction)
            if sidx >= 0:
                self.spine_dir_combo.setCurrentIndex(sidx)

            self._update_color_buttons()
            self._update_thumb()
            self.refresh_geometry_banner()
        finally:
            self._syncing = False

    def refresh_geometry_banner(self):
        geom = calculate_cover_geometry(self._block_pages, self._get_block(), self.cover)
        self.geom_banner.setText(
            f"Расчёт обложки по блоку ({self._block_pages} стр.):  {geom.formula_text}"
        )

    def _update_color_buttons(self):
        for btn, attr, label in (
            (self.btn_col_bg, "bg_color_hex", "Фон"),
            (self.btn_col_accent, "accent_color_hex", "Акцент"),
            (self.btn_col_text, "text_color_hex", "Текст"),
        ):
            hx = getattr(self.cover, attr)
            col = QColor(hx)
            lum = 0.2126 * col.redF() + 0.7152 * col.greenF() + 0.0722 * col.blueF()
            fg = "#111111" if lum > 0.55 else "#FFFFFF"
            btn.setText(f"{label}: {hx}")
            btn.setStyleSheet(
                f"background-color: {hx}; color: {fg}; border: 1px solid #999; font-weight: 600; padding: 6px 10px;"
            )

    def _update_thumb(self):
        has_img = bool(self.cover.image_path and Path(self.cover.image_path).exists())
        self.btn_match_color.setEnabled(has_img)
        self.btn_clear_img.setEnabled(has_img)
        if has_img:
            pix = QPixmap(self.cover.image_path)
            if not pix.isNull():
                self.thumb_lbl.setPixmap(
                    pix.scaled(74, 110, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                )
                return
        self.thumb_lbl.setPixmap(QPixmap())
        self.thumb_lbl.setText("Векторная\nобложка")

    def _choose_cover_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Выберите изображение для лицевой обложки",
            "",
            "Изображения (*.jpg *.jpeg *.png *.webp);;Все файлы (*.*)",
        )
        if not path:
            return
        self.cover.image_path = path
        self.cover.front_mode = "image"
        self._update_thumb()
        # Auto-match back & spine colors right away for seamless look
        try:
            bg, acc, txt = extract_matching_colors(path)
            self.cover.bg_color_hex = bg
            self.cover.accent_color_hex = acc
            self.cover.text_color_hex = txt
            self._update_color_buttons()
        except Exception:
            pass
        self.settings_changed.emit()

    def _clear_cover_image(self):
        self.cover.image_path = ""
        self.cover.front_mode = "vector"
        self._update_thumb()
        self.settings_changed.emit()

    def _auto_match_colors(self):
        if not self.cover.image_path or not Path(self.cover.image_path).exists():
            return
        try:
            bg, acc, txt = extract_matching_colors(self.cover.image_path)
            self.cover.bg_color_hex = bg
            self.cover.accent_color_hex = acc
            self.cover.text_color_hex = txt
            self._update_color_buttons()
            self.settings_changed.emit()
        except Exception as exc:
            QMessageBox.warning(self, "Ошибка анализа", f"Не удалось подобрать цвета:\n{exc}")

    def _pick_color(self, attr_name: str):
        cur = QColor(getattr(self.cover, attr_name))
        chosen = QColorDialog.getColor(cur, self, "Выберите цвет")
        if chosen.isValid():
            setattr(self.cover, attr_name, chosen.name().upper())
            self._update_color_buttons()
            self.settings_changed.emit()

    def _copy_ai_prompt(self):
        prompt = generate_cover_prompt(self._get_meta(), self.cover)
        QApplication.clipboard().setText(prompt)
        QMessageBox.information(
            self,
            "Промпт скопирован",
            "Английский промпт для генерации обложки (формат 2:3, строго без текста) "
            "скопирован в буфер обмена!\n\n"
            "Вставьте его в Nano Banana, Midjourney или другой генератор, а полученную "
            "картинку загрузите кнопкой выше.\n\n"
            f"Текст промпта:\n{prompt}",
        )

    def _on_binding_changed(self):
        if self._syncing:
            return
        btype = self.bind_combo.currentData()
        self.hc_widget.setVisible(btype == "hardcover_7bc")
        self._on_any_change()

    def _on_paper_thick_changed(self):
        if self._syncing:
            return
        key = self.paper_thick_combo.currentData()
        if key in PAPER_THICKNESS_PRESETS and key != "custom":
            _lbl, val = PAPER_THICKNESS_PRESETS[key]
            self._syncing = True
            self.spin_sheet_mm.setValue(val)
            self._syncing = False
        self._on_any_change()

    def _on_manual_spine_toggled(self, checked: bool):
        self.spin_manual_spine.setEnabled(checked)
        self._on_any_change()

    def _on_scrim_changed(self, val: int):
        self.scrim_lbl.setText(f"{val}%")
        self._on_any_change()

    def _on_palette_changed(self):
        if self._syncing:
            return
        pid = self.palette_combo.currentData()
        pal = COVER_PALETTES.get(pid)
        if pal:
            self.cover.palette_id = pid
            self.cover.bg_color_hex = pal["bg"]
            self.cover.accent_color_hex = pal["accent"]
            self.cover.text_color_hex = pal["text"]
            self._update_color_buttons()
        self._on_any_change()

    def _on_any_change(self):
        if self._syncing:
            return
        c = self.cover
        c.binding_type = self.bind_combo.currentData()
        c.paper_preset = self.paper_thick_combo.currentData()
        c.sheet_thickness_mm = self.spin_sheet_mm.value()
        c.manual_spine_mm = self.spin_manual_spine.value() if self.chk_manual_spine.isChecked() else None
        c.bleed_mm = float(self.bleed_combo.currentData())
        c.crop_marks = self.chk_crop_marks.isChecked()
        c.hardcover_turn_in_mm = self.spin_hc_turnin.value()
        c.hardcover_overhang_mm = self.spin_hc_overhang.value()
        c.hardcover_hinge_mm = self.spin_hc_hinge.value()
        c.image_has_text = self.chk_img_has_text.isChecked()
        c.scrim_opacity = self.scrim_slider.value() / 100.0
        c.back_quote = self.ed_back_quote.toPlainText()
        c.back_annotation = self.ed_back_ann.toPlainText()
        c.back_bullets = self.ed_back_bullets.toPlainText()
        c.show_isbn = self.chk_show_isbn.isChecked()
        c.spine_direction = self.spine_dir_combo.currentData()
        self.refresh_geometry_banner()
        self.settings_changed.emit()
