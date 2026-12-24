"""Tab 2: Book block layout settings (presets, paper size, margins, fonts, typography, notes padding)."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core.model import (
    BINDING_MARGIN_PRESETS,
    BlockSettings,
    CHAPTER_STYLES,
    CoverSettings,
    DEFAULT_FONT_FALLBACK,
    PAPER_PRESETS,
)
from core.presets import (
    BUILTIN_BOOK_PRESETS,
    load_user_preset,
    save_user_preset,
    user_presets_dir,
)
from core.typst_builder import app_fonts_dir, collect_font_paths


class TabBlockLayout(QWidget):
    """Tab 2: Configure page size, binding margins, fonts, typography, TOC, and notes padding."""

    settings_changed = Signal()
    preset_loaded_with_cover = Signal(object)  # CoverSettings

    def __init__(self, settings: BlockSettings, get_cover_settings: Callable[[], CoverSettings], parent=None):
        super().__init__(parent)
        self.settings = settings
        self._get_cover_settings = get_cover_settings
        self._syncing = False
        self._build_ui()
        self.load_from_settings(settings)

    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setSpacing(12)

        # 1. Quick 1-click presets bar
        preset_group = QGroupBox("Быстрый выбор стиля книги (в 1 клик)")
        p_lay = QHBoxLayout(preset_group)

        self.preset_combo = QComboBox()
        for pid, pinfo in BUILTIN_BOOK_PRESETS.items():
            self.preset_combo.addItem(pinfo["name"], pid)
        p_lay.addWidget(self.preset_combo, 1)

        btn_apply_preset = QPushButton("Применить стиль")
        btn_apply_preset.setProperty("primary", True)
        btn_apply_preset.clicked.connect(self._apply_builtin_preset)
        p_lay.addWidget(btn_apply_preset)

        btn_save_preset = QPushButton("Сохранить свой…")
        btn_save_preset.clicked.connect(self._save_user_preset_dialog)
        p_lay.addWidget(btn_save_preset)

        btn_load_preset = QPushButton("Загрузить…")
        btn_load_preset.clicked.connect(self._load_user_preset_dialog)
        p_lay.addWidget(btn_load_preset)

        layout.addWidget(preset_group)

        # 2. Paper format & Binding margins (side-by-side)
        row_geom = QHBoxLayout()

        paper_group = QGroupBox("Формат бумаги и размер страницы")
        pf = QFormLayout(paper_group)
        self.paper_combo = QComboBox()
        for key, (label, _w, _h) in PAPER_PRESETS.items():
            self.paper_combo.addItem(label, key)
        self.paper_combo.currentIndexChanged.connect(self._on_paper_preset_changed)

        size_row = QHBoxLayout()
        self.spin_w = QDoubleSpinBox()
        self.spin_w.setRange(80.0, 350.0)
        self.spin_w.setSuffix(" мм")
        self.spin_w.setDecimals(1)
        self.spin_h = QDoubleSpinBox()
        self.spin_h.setRange(100.0, 450.0)
        self.spin_h.setSuffix(" мм")
        self.spin_h.setDecimals(1)
        self.spin_w.valueChanged.connect(self._on_any_change)
        self.spin_h.valueChanged.connect(self._on_any_change)
        size_row.addWidget(QLabel("Ш:"))
        size_row.addWidget(self.spin_w)
        size_row.addWidget(QLabel("× В:"))
        size_row.addWidget(self.spin_h)

        pf.addRow("Пресет формата:", self.paper_combo)
        pf.addRow("Размер (Ш × В):", size_row)
        row_geom.addWidget(paper_group, 1)

        margin_group = QGroupBox("Переплёт и зеркальные поля (у корешка больше)")
        mg = QGridLayout(margin_group)
        self.binding_combo = QComboBox()
        for key, (label, *_m) in BINDING_MARGIN_PRESETS.items():
            self.binding_combo.addItem(label, key)
        self.binding_combo.currentIndexChanged.connect(self._on_binding_preset_changed)

        self.spin_m_in = self._mm_spin(8, 45, 21)
        self.spin_m_out = self._mm_spin(6, 40, 14)
        self.spin_m_top = self._mm_spin(8, 40, 18)
        self.spin_m_bot = self._mm_spin(8, 40, 18)

        mg.addWidget(QLabel("Тип переплёта:"), 0, 0)
        mg.addWidget(self.binding_combo, 0, 1, 1, 3)
        mg.addWidget(QLabel("Внутреннее (корешок):"), 1, 0)
        mg.addWidget(self.spin_m_in, 1, 1)
        mg.addWidget(QLabel("Внешнее:"), 1, 2)
        mg.addWidget(self.spin_m_out, 1, 3)
        mg.addWidget(QLabel("Верхнее:"), 2, 0)
        mg.addWidget(self.spin_m_top, 2, 1)
        mg.addWidget(QLabel("Нижнее:"), 2, 2)
        mg.addWidget(self.spin_m_bot, 2, 3)
        row_geom.addWidget(margin_group, 1)

        layout.addLayout(row_geom)

        # 3. Fonts & paragraph geometry
        font_group = QGroupBox("Шрифт и читаемость текста")
        fg = QGridLayout(font_group)

        self.font_combo = QComboBox()
        self.font_combo.setEditable(True)
        self._populate_fonts()
        self.font_combo.currentTextChanged.connect(self._on_font_changed)

        self.btn_add_font = QPushButton("+ Добавить свой шрифт (.ttf / .otf)")
        self.btn_add_font.clicked.connect(self._add_custom_font)

        self.spin_font_size = QDoubleSpinBox()
        self.spin_font_size.setRange(8.0, 14.0)
        self.spin_font_size.setSingleStep(0.5)
        self.spin_font_size.setSuffix(" pt")
        self.spin_font_size.valueChanged.connect(self._on_font_changed)

        self.spin_leading = QDoubleSpinBox()
        self.spin_leading.setRange(0.50, 1.20)
        self.spin_leading.setSingleStep(0.04)
        self.spin_leading.setSuffix(" em")
        self.spin_leading.valueChanged.connect(self._on_any_change)

        self.font_preview = QLabel(
            "«Съешь же ещё этих мягких французских булок, да выпей чаю» — пример книжного набора 12345."
        )
        self.font_preview.setWordWrap(True)
        self.font_preview.setStyleSheet(
            "background: #FAF8F2; border: 1px solid #E2DFD7; border-radius: 5px; padding: 10px;"
        )

        fg.addWidget(QLabel("Основной шрифт:"), 0, 0)
        fg.addWidget(self.font_combo, 0, 1, 1, 2)
        fg.addWidget(self.btn_add_font, 0, 3)
        fg.addWidget(QLabel("Размер шрифта:"), 1, 0)
        fg.addWidget(self.spin_font_size, 1, 1)
        fg.addWidget(QLabel("Межстрочный интервал:"), 1, 2)
        fg.addWidget(self.spin_leading, 1, 3)
        fg.addWidget(self.font_preview, 2, 0, 1, 4)

        layout.addWidget(font_group)

        # 4. Book typography & print rules
        rules_group = QGroupBox("Правила книжной вёрстки и типографики")
        rg = QGridLayout(rules_group)

        self.chk_start_odd = QCheckBox("Начинать главы с правой (нечётной) страницы — стиль магазинной книги")
        self.chk_headers = QCheckBox("Живые колонтитулы (слева: Автор и Название, справа: текущая глава)")
        self.chk_images = QCheckBox("Включать иллюстрации / фото из книги (обложка никогда не дублируется)")
        self.chk_ru_typo = QCheckBox("Русская типографика (неразрывные пробелы у предлогов, тире, инициалов)")
        self.chk_smart_quotes = QCheckBox("Умные русские кавычки «ёлочки» и многоточия")
        self.chk_clean = QCheckBox("Авточистка артефактов и дублей в «Библиографии»")
        self.chk_cols_lists = QCheckBox("Верстать длинные списки коротких слов (словари) в 2–3 колонки")
        self.chk_pure_black = QCheckBox("Чистый чёрный цвет текста для типографии (CMYK 0/0/0/100)")

        self.chapter_style_combo = QComboBox()
        for ckey, clabel in CHAPTER_STYLES.items():
            self.chapter_style_combo.addItem(clabel, ckey)

        self.toc_combo = QComboBox()
        self.toc_combo.addItem("Только главы (уровень 1)", 1)
        self.toc_combo.addItem("Главы + подзаголовки (уровень 1–2)", 2)
        self.toc_combo.addItem("Без содержания", 0)

        self.pnum_combo = QComboBox()
        self.pnum_combo.addItem("По внешним краям внизу (как в магазине)", "outer")
        self.pnum_combo.addItem("По центру внизу", "center")

        self.pad_combo = QComboBox()
        self.pad_combo.addItem("Кратно 4 (стандарт типографии) — добить «Для заметок»", 4)
        self.pad_combo.addItem("Кратно 16 (тетрадный / твёрдый переплёт) — «Для заметок»", 16)
        self.pad_combo.addItem("Кратно 2 (чётное число страниц) — «Для заметок»", 2)
        self.pad_combo.addItem("Без добивки страниц", 0)

        rg.addWidget(self.chk_start_odd, 0, 0, 1, 2)
        rg.addWidget(self.chk_headers, 1, 0, 1, 2)
        rg.addWidget(self.chk_images, 2, 0, 1, 2)
        rg.addWidget(self.chk_ru_typo, 3, 0)
        rg.addWidget(self.chk_smart_quotes, 3, 1)
        rg.addWidget(self.chk_clean, 4, 0)
        rg.addWidget(self.chk_cols_lists, 4, 1)
        rg.addWidget(self.chk_pure_black, 5, 0, 1, 2)

        rg.addWidget(QLabel("Стиль оформления глав:"), 6, 0)
        rg.addWidget(self.chapter_style_combo, 6, 1)
        rg.addWidget(QLabel("Глубина оглавления:"), 7, 0)
        rg.addWidget(self.toc_combo, 7, 1)
        rg.addWidget(QLabel("Номера страниц:"), 8, 0)
        rg.addWidget(self.pnum_combo, 8, 1)
        rg.addWidget(QLabel("Добивка страниц в конце:"), 9, 0)
        rg.addWidget(self.pad_combo, 9, 1)

        for chk in (
            self.chk_start_odd,
            self.chk_headers,
            self.chk_images,
            self.chk_ru_typo,
            self.chk_smart_quotes,
            self.chk_clean,
            self.chk_cols_lists,
            self.chk_pure_black,
        ):
            chk.toggled.connect(self._on_any_change)
        for cmb in (self.chapter_style_combo, self.toc_combo, self.pnum_combo, self.pad_combo):
            cmb.currentIndexChanged.connect(self._on_any_change)

        layout.addWidget(rules_group)
        layout.addStretch(1)

        scroll.setWidget(content)
        outer.addWidget(scroll)

    def _mm_spin(self, lo: float, hi: float, val: float) -> QDoubleSpinBox:
        s = QDoubleSpinBox()
        s.setRange(lo, hi)
        s.setValue(val)
        s.setDecimals(1)
        s.setSuffix(" мм")
        s.valueChanged.connect(self._on_any_change)
        return s

    def _populate_fonts(self):
        """Load bundled fonts into Qt font DB and populate dropdown with best book fonts first."""
        bundled_families = []
        for fdir_str in collect_font_paths():
            fdir = Path(fdir_str)
            if not fdir.exists():
                continue
            for fp in sorted(list(fdir.glob("*.ttf")) + list(fdir.glob("*.otf"))):
                fid = QFontDatabase.addApplicationFont(str(fp))
                if fid != -1:
                    for fam in QFontDatabase.applicationFontFamilies(fid):
                        if fam not in bundled_families:
                            bundled_families.append(fam)

        sys_families = sorted(set(QFontDatabase.families()))
        ordered = []
        for f in bundled_families + DEFAULT_FONT_FALLBACK + sys_families:
            if f not in ordered:
                ordered.append(f)

        current = self.font_combo.currentText()
        self.font_combo.blockSignals(True)
        self.font_combo.clear()
        for fam in ordered:
            self.font_combo.addItem(fam)
        if current:
            self.font_combo.setCurrentText(current)
        self.font_combo.blockSignals(False)

    def _add_custom_font(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Выберите файлы шрифта (.ttf или .otf)",
            "",
            "Шрифты (*.ttf *.otf);;Все файлы (*.*)",
        )
        if not paths:
            return
        dest_dir = app_fonts_dir()
        dest_dir.mkdir(parents=True, exist_ok=True)
        added_family = None
        for p in paths:
            src = Path(p)
            dst = dest_dir / src.name
            try:
                shutil.copy2(src, dst)
                fid = QFontDatabase.addApplicationFont(str(dst))
                if fid != -1:
                    fams = QFontDatabase.applicationFontFamilies(fid)
                    if fams and not added_family:
                        added_family = fams[0]
            except Exception as exc:
                QMessageBox.warning(self, "Ошибка шрифта", f"Не удалось добавить {src.name}: {exc}")

        self._populate_fonts()
        if added_family:
            self.font_combo.setCurrentText(added_family)
            QMessageBox.information(
                self,
                "Шрифт добавлен",
                f"Шрифт «{added_family}» скопирован в папку fonts/ и выбран для вёрстки.",
            )

    def load_from_settings(self, s: BlockSettings):
        self._syncing = True
        try:
            self.settings = s
            idx = self.paper_combo.findData(s.paper_preset)
            if idx >= 0:
                self.paper_combo.setCurrentIndex(idx)
            self.spin_w.setValue(s.page_width_mm)
            self.spin_h.setValue(s.page_height_mm)

            bidx = self.binding_combo.findData(s.binding_preset)
            if bidx >= 0:
                self.binding_combo.setCurrentIndex(bidx)
            self.spin_m_in.setValue(s.margin_inside_mm)
            self.spin_m_out.setValue(s.margin_outside_mm)
            self.spin_m_top.setValue(s.margin_top_mm)
            self.spin_m_bot.setValue(s.margin_bottom_mm)

            self.font_combo.setCurrentText(s.font_family)
            self.spin_font_size.setValue(s.font_size_pt)
            self.spin_leading.setValue(s.line_leading_em)

            self.chk_start_odd.setChecked(s.start_chapters_odd)
            self.chk_headers.setChecked(s.show_running_headers)
            self.chk_images.setChecked(s.include_images)
            self.chk_ru_typo.setChecked(s.russian_typography)
            self.chk_smart_quotes.setChecked(s.smart_quotes)
            self.chk_clean.setChecked(s.clean_artifacts)
            self.chk_cols_lists.setChecked(s.auto_columns_lists)
            self.chk_pure_black.setChecked(s.pure_black_print)

            cs_idx = self.chapter_style_combo.findData(s.chapter_style)
            if cs_idx >= 0:
                self.chapter_style_combo.setCurrentIndex(cs_idx)
            tidx = self.toc_combo.findData(s.toc_depth)
            if tidx >= 0:
                self.toc_combo.setCurrentIndex(tidx)
            pidx = self.pnum_combo.findData(s.page_number_position)
            if pidx >= 0:
                self.pnum_combo.setCurrentIndex(pidx)
            pad_idx = self.pad_combo.findData(s.pad_multiple)
            if pad_idx >= 0:
                self.pad_combo.setCurrentIndex(pad_idx)

            self._update_font_preview()
        finally:
            self._syncing = False

    def _apply_builtin_preset(self):
        pid = self.preset_combo.currentData()
        info = BUILTIN_BOOK_PRESETS.get(pid)
        if not info:
            return
        new_s = BlockSettings.from_dict(info["block"])
        # Mutate in-place so shared reference stays in sync
        for k, v in new_s.to_dict().items():
            setattr(self.settings, k, v)
        self.load_from_settings(self.settings)
        self.settings_changed.emit()

    def _save_user_preset_dialog(self):
        path_str, _ = QFileDialog.getSaveFileName(
            self,
            "Сохранить пресет вёрстки",
            str(user_presets_dir() / "my_book_preset.json"),
            "Пресет JSON (*.json)",
        )
        if not path_str:
            return
        p = Path(path_str)
        save_user_preset(p.stem, self.settings, self._get_cover_settings(), target_path=p)
        QMessageBox.information(self, "Пресет сохранён", f"Настройки сохранены в:\n{p}")

    def _load_user_preset_dialog(self):
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "Загрузить пресет вёрстки",
            str(user_presets_dir()),
            "Пресет JSON (*.json)",
        )
        if not path_str:
            return
        try:
            blk, cov, name = load_user_preset(Path(path_str))
            for k, v in blk.to_dict().items():
                setattr(self.settings, k, v)
            self.load_from_settings(self.settings)
            self.preset_loaded_with_cover.emit(cov)
            self.settings_changed.emit()
            QMessageBox.information(self, "Пресет загружен", f"Применён пресет «{name}».")
        except Exception as exc:
            QMessageBox.warning(self, "Ошибка загрузки", f"Не удалось прочитать пресет:\n{exc}")

    def _on_paper_preset_changed(self):
        if self._syncing:
            return
        key = self.paper_combo.currentData()
        if key in PAPER_PRESETS and key != "custom":
            _lbl, w, h = PAPER_PRESETS[key]
            self._syncing = True
            self.spin_w.setValue(w)
            self.spin_h.setValue(h)
            self._syncing = False
        self._on_any_change()

    def _on_binding_preset_changed(self):
        if self._syncing:
            return
        key = self.binding_combo.currentData()
        if key in BINDING_MARGIN_PRESETS:
            _lbl, m_in, m_out, m_top, m_bot = BINDING_MARGIN_PRESETS[key]
            self._syncing = True
            self.spin_m_in.setValue(m_in)
            self.spin_m_out.setValue(m_out)
            self.spin_m_top.setValue(m_top)
            self.spin_m_bot.setValue(m_bot)
            self._syncing = False
        self._on_any_change()

    def _on_font_changed(self):
        self._update_font_preview()
        self._on_any_change()

    def _update_font_preview(self):
        fam = self.font_combo.currentText().strip() or "PT Serif"
        size = int(round(max(10.0, self.spin_font_size.value() * 1.25)))
        self.font_preview.setFont(QFont(fam, size))

    def _on_any_change(self):
        if self._syncing:
            return
        s = self.settings
        s.paper_preset = self.paper_combo.currentData() or "custom"
        s.page_width_mm = self.spin_w.value()
        s.page_height_mm = self.spin_h.value()
        s.binding_preset = self.binding_combo.currentData() or "kbs"
        s.margin_inside_mm = self.spin_m_in.value()
        s.margin_outside_mm = self.spin_m_out.value()
        s.margin_top_mm = self.spin_m_top.value()
        s.margin_bottom_mm = self.spin_m_bot.value()
        s.font_family = self.font_combo.currentText().strip() or "PT Serif"
        s.font_size_pt = self.spin_font_size.value()
        s.line_leading_em = self.spin_leading.value()
        s.start_chapters_odd = self.chk_start_odd.isChecked()
        s.show_running_headers = self.chk_headers.isChecked()
        s.include_images = self.chk_images.isChecked()
        s.russian_typography = self.chk_ru_typo.isChecked()
        s.smart_quotes = self.chk_smart_quotes.isChecked()
        s.clean_artifacts = self.chk_clean.isChecked()
        s.auto_columns_lists = self.chk_cols_lists.isChecked()
        s.pure_black_print = self.chk_pure_black.isChecked()
        s.chapter_style = self.chapter_style_combo.currentData() or "classic"
        s.toc_depth = int(self.toc_combo.currentData())
        s.page_number_position = self.pnum_combo.currentData()
        s.pad_multiple = int(self.pad_combo.currentData())
        self.settings_changed.emit()
