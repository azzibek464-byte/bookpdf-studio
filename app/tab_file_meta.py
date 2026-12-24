"""Tab 1: File drag-and-drop, metadata editor, and simple chapter/intro structure manager."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from core.cleaner import clean_library_ads, count_library_ads
from core.model import BookDocument, BookMeta, Chapter, InlineRun, Paragraph
from core.parsers import file_dialog_filter
from core.parsers.utils import auto_split_single_chapter_book, classify_chapter_kind


class DropZoneFrame(QFrame):
    """Drag & drop zone supporting single book, multi-file collection, or .bookproj project."""

    files_dropped = Signal(list)
    append_files_clicked = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)
        self.setMinimumHeight(92)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 12, 18, 12)
        layout.setSpacing(12)

        text_box = QVBoxLayout()
        self.title_lbl = QLabel("Перетащите файл книги (или сразу несколько для сборника)")
        self.title_lbl.setStyleSheet("font-size: 15px; font-weight: 700; color: #1D3557; background: transparent;")
        self.sub_lbl = QLabel(
            "FB2, FB2.ZIP, EPUB, DOCX, TXT, MD, MOBI, AZW3, HTML, RTF, ODT, PDF или проект .bookproj"
        )
        self.sub_lbl.setStyleSheet("color: #5C6573; font-size: 12px; background: transparent;")
        self.sub_lbl.setWordWrap(True)
        text_box.addWidget(self.title_lbl)
        text_box.addWidget(self.sub_lbl)
        layout.addLayout(text_box, 1)

        self.append_btn = QPushButton("+ Добавить в сборник…")
        self.append_btn.setToolTip(
            "Доклеить ещё один или несколько файлов (рассказы, главы) в конец текущей книги."
        )
        self.append_btn.setEnabled(False)
        self.append_btn.clicked.connect(self._choose_append_files)
        layout.addWidget(self.append_btn)

        self.browse_btn = QPushButton("Выбрать файл(ы)…")
        self.browse_btn.setProperty("primary", True)
        self.browse_btn.clicked.connect(self._choose_files)
        layout.addWidget(self.browse_btn)

    def _choose_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Выберите книгу (или несколько файлов для склейки в сборник)",
            "",
            file_dialog_filter() + ";;Проект BookPDF Studio (*.bookproj)",
        )
        if paths:
            self.files_dropped.emit(paths)

    def _choose_append_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Выберите файлы для добавления в сборник",
            "",
            file_dialog_filter(),
        )
        if paths:
            self.append_files_clicked.emit(paths)

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self.setProperty("dragActive", True)
            self.style().polish(self)
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self.setProperty("dragActive", False)
        self.style().polish(self)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent):
        self.setProperty("dragActive", False)
        self.style().polish(self)
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.toLocalFile()]
        if paths:
            self.files_dropped.emit(paths)


class AddSectionDialog(QDialog):
    """Simple dialog to add an Introduction, Preface, or Chapter directly in the UI."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Добавить раздел или главу")
        self.setMinimumWidth(460)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.kind_combo = QComboBox()
        self.kind_combo.addItem("Введение / Предисловие (в начало книги)", "front")
        self.kind_combo.addItem("Обычная глава (в конец списка)", "chapter")
        self.kind_combo.addItem("Заключение / Приложение (в конец книги)", "back")
        self.kind_combo.currentIndexChanged.connect(self._on_kind_change)

        self.title_edit = QLineEdit("Введение")
        self.body_edit = QPlainTextEdit()
        self.body_edit.setPlaceholderText(
            "Введите или вставьте текст раздела. Каждый абзац — с новой строки."
        )
        self.body_edit.setMinimumHeight(160)

        form.addRow("Тип раздела:", self.kind_combo)
        form.addRow("Название:", self.title_edit)
        form.addRow("Текст:", self.body_edit)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Добавить")
        buttons.button(QDialogButtonBox.Cancel).setText("Отмена")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _on_kind_change(self, idx: int):
        defaults = {0: "Введение", 1: "Новая глава", 2: "Заключение"}
        cur = self.title_edit.text().strip()
        if cur in ("Введение", "Новая глава", "Заключение", ""):
            self.title_edit.setText(defaults.get(idx, "Новая глава"))

    def build_chapter(self) -> Chapter:
        kind = self.kind_combo.currentData()
        title = self.title_edit.text().strip() or "Без названия"
        _k, is_bib = classify_chapter_kind(title)
        raw_lines = [ln.strip() for ln in self.body_edit.toPlainText().splitlines() if ln.strip()]
        blocks = [Paragraph(runs=[InlineRun(text=ln)]) for ln in raw_lines]
        return Chapter(
            title=title,
            kind=kind,
            blocks=blocks,
            enabled=True,
            is_bibliography=is_bib,
        )


class EditChapterDialog(QDialog):
    """Edit or delete paragraphs inside a chapter, or split it into two chapters at cursor."""

    def __init__(self, chapter: Chapter, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Редактор главы: {chapter.title}")
        self.resize(680, 520)
        self._chapter = chapter
        self._token_map: dict[str, object] = {}
        self.split_chapter: Optional[Chapter] = None

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.title_edit = QLineEdit(chapter.title)
        self.kind_combo = QComboBox()
        self.kind_combo.addItem("Вводный раздел (Введение / Предисловие)", "front")
        self.kind_combo.addItem("Обычная глава", "chapter")
        self.kind_combo.addItem("Финальный раздел (Заключение / Библиография)", "back")
        kidx = self.kind_combo.findData(chapter.kind)
        if kidx >= 0:
            self.kind_combo.setCurrentIndex(kidx)

        form.addRow("Название:", self.title_edit)
        form.addRow("Тип:", self.kind_combo)
        layout.addLayout(form)

        tip = QLabel(
            "Вы можете удалять или править любые абзацы. После сохранения книга полностью переверстается "
            "(номера страниц, оглавление и корешок обновятся автоматически). "
            "Служебные строки вида [[БЛОК #1]] сохраняют картинки, стихи и таблицы — удалите такую строку, чтобы убрать элемент."
        )
        tip.setWordWrap(True)
        tip.setStyleSheet("color: #5C6573; font-size: 12px;")
        layout.addWidget(tip)

        self.editor = QPlainTextEdit()
        self.editor.setPlainText(self._serialize_blocks(chapter.blocks))
        layout.addWidget(self.editor, 1)

        bottom = QHBoxLayout()
        self.btn_split = QPushButton("✂ Разделить главу в месте курсора")
        self.btn_split.setToolTip(
            "Весь текст ниже курсора станет новой отдельной главой — удобно, если в исходнике слились главы."
        )
        self.btn_split.clicked.connect(self._split_at_cursor)
        bottom.addWidget(self.btn_split)
        bottom.addStretch(1)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("Сохранить и переверстать")
        buttons.button(QDialogButtonBox.Cancel).setText("Отмена")
        buttons.accepted.connect(self._apply_and_accept)
        buttons.rejected.connect(self.reject)
        bottom.addWidget(buttons)
        layout.addLayout(bottom)

    def _serialize_blocks(self, blocks: list) -> str:
        chunks = []
        tok_num = 1
        for b in blocks:
            if isinstance(b, Paragraph) and not any(r.is_footnote or r.bold or r.italic for r in b.runs):
                txt = b.plain_text().strip()
                if txt:
                    chunks.append(txt)
            elif isinstance(b, Paragraph):
                # Keep plain editable view while preserving footnotes/formatting if unchanged
                txt = b.plain_text().strip()
                if txt:
                    self._token_map[f"__ORIG_PARA_{txt}"] = b
                    chunks.append(txt)
            else:
                kind_name = type(b).__name__
                token = f"[[БЛОК #{tok_num}: {kind_name}]]"
                self._token_map[token] = b
                chunks.append(token)
                tok_num += 1
        return "\n\n".join(chunks)

    def _parse_text_to_blocks(self, text: str) -> list:
        blocks = []
        for raw_chunk in text.split("\n\n"):
            chunk = raw_chunk.strip()
            if not chunk:
                continue
            if chunk in self._token_map:
                blocks.append(self._token_map[chunk])
            elif f"__ORIG_PARA_{chunk}" in self._token_map:
                blocks.append(self._token_map[f"__ORIG_PARA_{chunk}"])
            else:
                for line in [ln.strip() for ln in chunk.splitlines() if ln.strip()]:
                    if line in self._token_map:
                        blocks.append(self._token_map[line])
                    else:
                        blocks.append(Paragraph(runs=[InlineRun(text=line)]))
        return blocks

    def _split_at_cursor(self):
        pos = self.editor.textCursor().position()
        full = self.editor.toPlainText()
        before = full[:pos].strip()
        after = full[pos:].strip()
        if not before or not after:
            QMessageBox.information(
                self,
                "Поставьте курсор в текст",
                "Поставьте курсор между абзацами, где должна начинаться новая глава.",
            )
            return
        new_title, ok = QInputDialog.getText(
            self,
            "Название новой главы",
            "Введите название для отделяемой главы:",
            text="Новая глава",
        )
        if not ok or not new_title.strip():
            return
        self._chapter.title = self.title_edit.text().strip() or self._chapter.title
        self._chapter.kind = self.kind_combo.currentData()
        self._chapter.blocks = self._parse_text_to_blocks(before)

        nt = new_title.strip()
        nkind, nbib = classify_chapter_kind(nt)
        self.split_chapter = Chapter(
            title=nt,
            kind=nkind,
            blocks=self._parse_text_to_blocks(after),
            enabled=True,
            is_bibliography=nbib,
        )
        self.accept()

    def _apply_and_accept(self):
        self._chapter.title = self.title_edit.text().strip() or self._chapter.title
        self._chapter.kind = self.kind_combo.currentData()
        _k, self._chapter.is_bibliography = classify_chapter_kind(self._chapter.title)
        self._chapter.blocks = self._parse_text_to_blocks(self.editor.toPlainText())
        self.accept()


class TabFileMeta(QWidget):
    """Tab 1: File selection, collection merging, metadata, ad cleaning, and chapter list editor."""

    files_requested = Signal(list)
    append_files_requested = Signal(list)
    data_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._doc: Optional[BookDocument] = None
        self._syncing = False
        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        # 1. Drop zone
        self.drop_zone = DropZoneFrame()
        self.drop_zone.files_dropped.connect(self.files_requested.emit)
        self.drop_zone.append_files_clicked.connect(self.append_files_requested.emit)
        root.addWidget(self.drop_zone)

        # 2. Stats & warnings banners
        self.stats_label = QLabel("Файл ещё не загружен. Перетащите книгу в область выше или нажмите «Выбрать файл…».")
        self.stats_label.setObjectName("InfoBanner")
        self.stats_label.setWordWrap(True)
        root.addWidget(self.stats_label)

        self.warn_label = QLabel("")
        self.warn_label.setObjectName("WarnBanner")
        self.warn_label.setWordWrap(True)
        self.warn_label.setVisible(False)
        root.addWidget(self.warn_label)

        # 3. Main splitter: left = Metadata, right = Chapter structure
        splitter = QSplitter(Qt.Horizontal)

        # --- Left: Metadata scroll area ---
        meta_scroll = QScrollArea()
        meta_scroll.setWidgetResizable(True)
        meta_container = QWidget()
        meta_layout = QVBoxLayout(meta_container)
        meta_layout.setContentsMargins(0, 0, 6, 0)

        meta_group = QGroupBox("Метаданные титульного листа и оборота титула")
        grid = QGridLayout(meta_group)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(7)

        self.ed_title = QLineEdit()
        self.ed_subtitle = QLineEdit()
        self.ed_author = QLineEdit()
        self.ed_translator = QLineEdit()
        self.ed_publisher = QLineEdit()
        self.ed_city = QLineEdit()
        self.ed_year = QLineEdit()
        self.ed_isbn = QLineEdit()
        self.ed_udc = QLineEdit()
        self.ed_bbk = QLineEdit()
        self.ed_copyright = QLineEdit()
        self.ed_annotation = QPlainTextEdit()
        self.ed_annotation.setMaximumHeight(96)
        self.ed_annotation.setPlaceholderText("Краткая аннотация (печатается на обороте титула и заднике обложки)")

        fields = [
            ("Название книги:", self.ed_title, "Автор:", self.ed_author),
            ("Подзаголовок:", self.ed_subtitle, "Переводчик:", self.ed_translator),
            ("Издательство:", self.ed_publisher, "Город:", self.ed_city),
            ("Год издания:", self.ed_year, "ISBN:", self.ed_isbn),
            ("УДК:", self.ed_udc, "ББК:", self.ed_bbk),
        ]
        for row_idx, (l1, w1, l2, w2) in enumerate(fields):
            grid.addWidget(QLabel(l1), row_idx, 0)
            grid.addWidget(w1, row_idx, 1)
            grid.addWidget(QLabel(l2), row_idx, 2)
            grid.addWidget(w2, row_idx, 3)

        grid.addWidget(QLabel("Копирайт (©):"), len(fields), 0)
        grid.addWidget(self.ed_copyright, len(fields), 1, 1, 3)

        grid.addWidget(QLabel("Аннотация:"), len(fields) + 1, 0, Qt.AlignTop)
        grid.addWidget(self.ed_annotation, len(fields) + 1, 1, 1, 3)

        for ed in (
            self.ed_title,
            self.ed_subtitle,
            self.ed_author,
            self.ed_translator,
            self.ed_publisher,
            self.ed_city,
            self.ed_year,
            self.ed_isbn,
            self.ed_udc,
            self.ed_bbk,
            self.ed_copyright,
        ):
            ed.textChanged.connect(self._on_meta_edited)
        self.ed_annotation.textChanged.connect(self._on_meta_edited)

        meta_layout.addWidget(meta_group)
        meta_layout.addStretch(1)
        meta_scroll.setWidget(meta_container)
        splitter.addWidget(meta_scroll)

        # --- Right: Chapter Structure Editor ---
        struct_group = QGroupBox("Структура книги (главы и разделы для оглавления)")
        s_lay = QVBoxLayout(struct_group)
        s_lay.setSpacing(8)

        hint = QLabel(
            "Снимите галочку, чтобы скрыть лишний раздел (например, рекламу). "
            "Двойной клик — переименовать. Номера страниц в оглавлении обновятся автоматически."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #5C6573; font-size: 12px;")
        s_lay.addWidget(hint)

        self.chapter_list = QListWidget()
        self.chapter_list.itemChanged.connect(self._on_chapter_checked)
        self.chapter_list.itemDoubleClicked.connect(self._rename_selected_chapter)
        s_lay.addWidget(self.chapter_list, 1)

        btn_row1 = QHBoxLayout()
        self.btn_add_ch = QPushButton("+ Добавить Введение / Главу")
        self.btn_add_ch.clicked.connect(self._add_chapter_dialog)
        self.btn_autosplit = QPushButton("Авторазбивка на главы")
        self.btn_autosplit.setToolTip(
            "Если книга загрузилась одним сплошным текстом без глав — разобьёт на аккуратные главы."
        )
        self.btn_autosplit.clicked.connect(self._auto_split_chapters)
        btn_row1.addWidget(self.btn_add_ch)
        btn_row1.addWidget(self.btn_autosplit)
        s_lay.addLayout(btn_row1)

        btn_row2 = QHBoxLayout()
        self.btn_edit_ch = QPushButton("Редактировать текст")
        self.btn_edit_ch.clicked.connect(self._edit_selected_chapter)
        self.btn_rename_ch = QPushButton("Имя")
        self.btn_rename_ch.clicked.connect(self._rename_selected_chapter)
        self.btn_up = QPushButton("↑")
        self.btn_up.setFixedWidth(34)
        self.btn_up.clicked.connect(lambda: self._move_chapter(-1))
        self.btn_down = QPushButton("↓")
        self.btn_down.setFixedWidth(34)
        self.btn_down.clicked.connect(lambda: self._move_chapter(1))
        self.btn_del_ch = QPushButton("Удалить")
        self.btn_del_ch.clicked.connect(self._delete_selected_chapter)
        btn_row2.addWidget(self.btn_edit_ch)
        btn_row2.addWidget(self.btn_rename_ch)
        btn_row2.addWidget(self.btn_up)
        btn_row2.addWidget(self.btn_down)
        btn_row2.addWidget(self.btn_del_ch)
        s_lay.addLayout(btn_row2)

        self.btn_clean_ads = QPushButton("🧹 Очистить рекламу электронных библиотек")
        self.btn_clean_ads.setToolTip(
            "Находит и убирает рекламные вставки сайтов (ЛитРес, Флибуста, RoyalLib, «Спасибо, что скачали…»)."
        )
        self.btn_clean_ads.clicked.connect(self._clean_library_ads)
        s_lay.addWidget(self.btn_clean_ads)

        splitter.addWidget(struct_group)
        splitter.setStretchFactor(0, 58)
        splitter.setStretchFactor(1, 42)
        root.addWidget(splitter, 1)

    def load_document(self, doc: BookDocument):
        self._doc = doc
        self._syncing = True
        try:
            m = doc.meta
            self.ed_title.setText(m.title)
            self.ed_subtitle.setText(m.subtitle)
            self.ed_author.setText(m.author)
            self.ed_translator.setText(m.translator)
            self.ed_publisher.setText(m.publisher)
            self.ed_city.setText(m.city)
            self.ed_year.setText(m.year)
            self.ed_isbn.setText(m.isbn)
            self.ed_udc.setText(m.udc)
            self.ed_bbk.setText(m.bbk)
            self.ed_copyright.setText(m.copyright_text)
            self.ed_annotation.setPlainText(m.annotation)

            self.drop_zone.append_btn.setEnabled(True)
            if doc.source_format == "collection":
                self.drop_zone.title_lbl.setText(f"Открыт сборник: {m.title}")
            else:
                fname = Path(doc.source_path).name if doc.source_path else "Документ"
                self.drop_zone.title_lbl.setText(f"Открыта книга: {fname}")
            self._refresh_stats()
            self._refresh_chapter_list()
            self._refresh_ad_badge()

            if doc.warnings:
                self.warn_label.setText("⚠ " + "\n⚠ ".join(doc.warnings))
                self.warn_label.setVisible(True)
            else:
                self.warn_label.setVisible(False)
        finally:
            self._syncing = False

    def _refresh_ad_badge(self):
        if not self._doc:
            self.btn_clean_ads.setText("🧹 Очистить рекламу электронных библиотек")
            return
        found = count_library_ads(self._doc)
        if found > 0:
            self.btn_clean_ads.setText(f"🧹 Очистить рекламу библиотек (найдено: {found})")
        else:
            self.btn_clean_ads.setText("🧹 Проверить на рекламу библиотек (чисто)")

    def _clean_library_ads(self):
        if not self._doc:
            QMessageBox.information(self, "Сначала откройте книгу", "Перетащите или выберите файл книги.")
            return
        report = clean_library_ads(self._doc)
        self._refresh_chapter_list()
        self._refresh_stats()
        self._refresh_ad_badge()
        if report.total_cleaned == 0:
            QMessageBox.information(
                self,
                "Реклама не найдена",
                "В тексте книги не обнаружено рекламных вставок электронных библиотек.",
            )
            return
        self.data_changed.emit()
        details = "\n• ".join(report.examples) if report.examples else ""
        msg = (
            f"Очистка завершена!\n"
            f"Удалено рекламных абзацев: {report.removed_paragraphs}\n"
            f"Скрыто рекламных разделов: {report.disabled_chapters}"
        )
        if details:
            msg += f"\n\nПримеры убранного мусора:\n• {details}"
        QMessageBox.information(self, "Реклама очищена", msg)

    def _refresh_stats(self):
        if not self._doc:
            return
        d = self._doc
        enabled = len(d.enabled_chapters)
        total = len(d.chapters)
        self.stats_label.setText(
            f"Формат: {d.source_format.upper()}  •  "
            f"Глав/разделов: {enabled} из {total}  •  "
            f"Абзацев/блоков: {d.total_paragraphs()}  •  "
            f"Сносок: {d.total_footnotes()}  •  "
            f"Иллюстраций: {d.total_images()}"
        )

    def _refresh_chapter_list(self):
        self._syncing = True
        try:
            self.chapter_list.clear()
            if not self._doc:
                return
            kind_badge = {"front": "[Вводный]", "chapter": "[Глава]", "back": "[Финал]"}
            for ch in self._doc.chapters:
                badge = kind_badge.get(ch.kind, "")
                if ch.is_bibliography:
                    badge = "[Библиогр.]"
                item = QListWidgetItem(f"{badge} {ch.title} ({ch.total_blocks()} бл.)")
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable | Qt.ItemIsEnabled)
                item.setCheckState(Qt.Checked if ch.enabled else Qt.Unchecked)
                self.chapter_list.addItem(item)
        finally:
            self._syncing = False

    def _on_meta_edited(self):
        if self._syncing or not self._doc:
            return
        m = self._doc.meta
        m.title = self.ed_title.text()
        m.subtitle = self.ed_subtitle.text()
        m.author = self.ed_author.text()
        m.translator = self.ed_translator.text()
        m.publisher = self.ed_publisher.text()
        m.city = self.ed_city.text()
        m.year = self.ed_year.text()
        m.isbn = self.ed_isbn.text()
        m.udc = self.ed_udc.text()
        m.bbk = self.ed_bbk.text()
        m.copyright_text = self.ed_copyright.text()
        m.annotation = self.ed_annotation.toPlainText()
        self.data_changed.emit()

    def _on_chapter_checked(self, item: QListWidgetItem):
        if self._syncing or not self._doc:
            return
        row = self.chapter_list.row(item)
        if 0 <= row < len(self._doc.chapters):
            self._doc.chapters[row].enabled = (item.checkState() == Qt.Checked)
            self._refresh_stats()
            self.data_changed.emit()

    def _add_chapter_dialog(self):
        if not self._doc:
            QMessageBox.information(self, "Сначала откройте книгу", "Перетащите или выберите файл книги.")
            return
        dlg = AddSectionDialog(self)
        if dlg.exec() == QDialog.Accepted:
            ch = dlg.build_chapter()
            if ch.kind == "front":
                self._doc.chapters.insert(0, ch)
            else:
                self._doc.chapters.append(ch)
            self._refresh_chapter_list()
            self._refresh_stats()
            self.data_changed.emit()

    def _edit_selected_chapter(self):
        if not self._doc:
            return
        row = self.chapter_list.currentRow()
        if row < 0 or row >= len(self._doc.chapters):
            QMessageBox.information(self, "Выберите главу", "Нажмите на главу в списке, чтобы открыть её текст.")
            return
        ch = self._doc.chapters[row]
        dlg = EditChapterDialog(ch, self)
        if dlg.exec() == QDialog.Accepted:
            if dlg.split_chapter is not None:
                self._doc.chapters.insert(row + 1, dlg.split_chapter)
            self._refresh_chapter_list()
            self._refresh_stats()
            self.chapter_list.setCurrentRow(row)
            self.data_changed.emit()

    def _rename_selected_chapter(self):
        if not self._doc:
            return
        row = self.chapter_list.currentRow()
        if row < 0 or row >= len(self._doc.chapters):
            return
        ch = self._doc.chapters[row]
        new_title, ok = QInputDialog.getText(
            self,
            "Переименовать раздел",
            "Новое название главы / раздела:",
            text=ch.title,
        )
        if ok and new_title.strip():
            ch.title = new_title.strip()
            ch.kind, ch.is_bibliography = classify_chapter_kind(ch.title)
            self._refresh_chapter_list()
            self.chapter_list.setCurrentRow(row)
            self.data_changed.emit()

    def _move_chapter(self, delta: int):
        if not self._doc:
            return
        row = self.chapter_list.currentRow()
        target = row + delta
        if row < 0 or target < 0 or target >= len(self._doc.chapters):
            return
        chs = self._doc.chapters
        chs[row], chs[target] = chs[target], chs[row]
        self._refresh_chapter_list()
        self.chapter_list.setCurrentRow(target)
        self.data_changed.emit()

    def _delete_selected_chapter(self):
        if not self._doc:
            return
        row = self.chapter_list.currentRow()
        if row < 0 or row >= len(self._doc.chapters):
            return
        ch = self._doc.chapters[row]
        ans = QMessageBox.question(
            self,
            "Удалить раздел?",
            f"Удалить раздел «{ch.title}» из книги? (Исходный файл на диске не изменится.)",
        )
        if ans == QMessageBox.Yes:
            self._doc.chapters.pop(row)
            self._refresh_chapter_list()
            self._refresh_stats()
            self.data_changed.emit()

    def _auto_split_chapters(self):
        if not self._doc:
            QMessageBox.information(self, "Сначала откройте книгу", "Перетащите или выберите файл книги.")
            return
        if len(self._doc.chapters) > 1:
            QMessageBox.information(
                self,
                "Главы уже найдены",
                f"В книге уже определено {len(self._doc.chapters)} глав/разделов. "
                "Авторазбивка нужна только если вся книга загрузилась одним сплошным разделом.",
            )
            return
        new_count = auto_split_single_chapter_book(self._doc)
        if new_count > 1:
            self._refresh_chapter_list()
            self._refresh_stats()
            self.data_changed.emit()
            QMessageBox.information(
                self,
                "Готово",
                f"Текст аккуратно разбит на {new_count} глав! Теперь вы можете переименовать их двойным кликом.",
            )
        else:
            QMessageBox.information(
                self,
                "Недостаточно текста",
                "В тексте слишком мало абзацев для автоматической разбивки — вы можете добавить главы вручную.",
            )
