"""Headless PySide6 GUI smoke test verifying all 5 tabs, chapter editor, and PDF preview."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from app.main_window import MainWindow
from core.model import Chapter, InlineRun, Paragraph
from core.parsers import parse_book
from core.typst_builder import compile_book_and_cover


def test_gui_main_window_smoke(tmp_path: Path):
    app = QApplication.instance() or QApplication([])

    txt = tmp_path / "demo.txt"
    txt.write_text(
        "Глава 1. Старт\n\nПервый абзац демонстрационной книги для проверки GUI.\n\n"
        "Глава 2. Продолжение\n\nВторой абзац книги.\n",
        encoding="utf-8",
    )

    win = MainWindow()
    assert win.tabs.count() == 5

    # Load parsed document directly into GUI
    doc = parse_book(txt)
    win._on_parse_ok(doc)
    assert win.tab_file.chapter_list.count() == 2

    # Add a custom Introduction programmatically like the dialog does
    intro = Chapter(
        title="Введение",
        kind="front",
        blocks=[Paragraph(runs=[InlineRun(text="Авторское введение.")])],
    )
    win.doc.chapters.insert(0, intro)
    win.tab_file._refresh_chapter_list()
    assert win.tab_file.chapter_list.count() == 3

    # Compile and feed result into Preview + Export tabs
    res = compile_book_and_cover(
        win.doc,
        win.block_settings,
        win.cover_settings,
        build_dir=tmp_path / "gui_build",
    )
    win._on_compile_ok(res)

    assert win.tab_export.btn_save_block.isEnabled()
    assert win.tab_export.btn_save_cover.isEnabled()
    assert win.tab_preview._pdf_doc is not None
    assert win.tab_preview.canvas_lbl.pixmap() is not None
    assert not win.tab_preview.canvas_lbl.pixmap().isNull()

    # Test EditChapterDialog paragraph editing & rich block preservation
    from app.tab_file_meta import EditChapterDialog

    dlg = EditChapterDialog(win.doc.chapters[1])
    assert "Первый абзац" in dlg.editor.toPlainText()
    dlg.editor.setPlainText("Отредактированный абзац главы.")
    dlg._apply_and_accept()
    assert win.doc.chapters[1].blocks[0].plain_text() == "Отредактированный абзац главы."

    # Switch to Cover preview and Single page mode
    win.tab_preview._switch_target("cover")
    assert not win.tab_preview.canvas_lbl.pixmap().isNull()

    win.close()
    app.processEvents()
