"""Tests for 4 chapter styles (incl. dropcap), library ad cleaner, .bookproj save/load, and multi-file merger."""

from __future__ import annotations

from pathlib import Path

import pymupdf as fitz
from docx import Document as DocxDocument
from PIL import Image

from core.cleaner import clean_library_ads, count_library_ads
from core.merger import append_files_to_book, merge_books
from core.model import (
    BlockSettings,
    BookDocument,
    BookMeta,
    CHAPTER_STYLES,
    Chapter,
    CoverSettings,
    ImageBlock,
    InlineRun,
    Paragraph,
)
from core.project_io import load_project, save_project
from core.typst_builder import compile_book_and_cover


def test_all_four_chapter_styles_compile_cleanly(tmp_path: Path):
    doc = BookDocument(
        meta=BookMeta(title="Стили глав", author="Анна Типограф"),
        chapters=[
            Chapter(
                title="Введение",
                kind="front",
                blocks=[Paragraph(runs=[InlineRun(text="Короткое введение в книгу о красивой вёрстке.")])],
            ),
            Chapter(
                title="Первые шаги",
                kind="chapter",
                blocks=[
                    Paragraph(
                        runs=[
                            InlineRun(text="Красивая буквица открывает главу и задаёт ритм всей странице."),
                        ]
                    ),
                    Paragraph(runs=[InlineRun(text="Второй абзац книги идёт с классической красной строкой.")]),
                ],
            ),
        ],
    )

    for style_key in CHAPTER_STYLES.keys():
        res = compile_book_and_cover(
            doc,
            BlockSettings(chapter_style=style_key, pad_multiple=4),
            CoverSettings(),
            build_dir=tmp_path / f"style_{style_key}",
            compile_cover=False,
        )
        assert res.block_pdf.exists()
        assert res.block_pages >= 4
        pdf = fitz.open(str(res.block_pdf))
        full = "\n".join(p.get_text() for p in pdf)
        pdf.close()
        assert "Первые шаги" in full
        if style_key == "editorial":
            assert "ГЛАВА1" in full.replace(" ", "")


def test_library_ad_cleaner():
    doc = BookDocument(
        meta=BookMeta(title="Роман"),
        chapters=[
            Chapter(
                title="От библиотеки",
                kind="front",
                blocks=[Paragraph(runs=[InlineRun(text="Скачано с сайта royallib.com")])],
            ),
            Chapter(
                title="Глава 1",
                kind="chapter",
                blocks=[
                    Paragraph(runs=[InlineRun(text="Спасибо, что скачали книгу в бесплатной электронной библиотеке Royallib.com!")]),
                    Paragraph(runs=[InlineRun(text="Настоящий художественный абзац книги.")]),
                    Paragraph(runs=[InlineRun(text="Эта же книга в других форматах доступна на flibusta.is")]),
                    Paragraph(runs=[InlineRun(text="Приятного чтения!")]),
                ],
            ),
        ],
    )

    assert count_library_ads(doc) == 4
    rep = clean_library_ads(doc)
    assert rep.disabled_chapters == 1
    assert rep.removed_paragraphs == 3
    assert doc.chapters[0].enabled is False
    assert len(doc.chapters[1].blocks) == 1
    assert doc.chapters[1].blocks[0].plain_text() == "Настоящий художественный абзац книги."
    assert count_library_ads(doc) == 0


def test_portable_bookproj_save_and_load(tmp_path: Path):
    # Create an image and cover photo, save project, delete originals, then reload & compile!
    src_img = tmp_path / "pic.png"
    src_cov = tmp_path / "cov.png"
    Image.new("RGB", (100, 80), (120, 40, 40)).save(src_img)
    Image.new("RGB", (160, 240), (20, 40, 80)).save(src_cov)

    doc = BookDocument(
        meta=BookMeta(title="Сохранённый проект", author="Иван Автор", year="2026"),
        chapters=[
            Chapter(
                title="Глава 1. Проект",
                blocks=[
                    Paragraph(runs=[InlineRun(text="Текст с "), InlineRun(text="курсивом", italic=True)]),
                    ImageBlock(path=str(src_img), caption="Картинка"),
                ],
            )
        ],
    )
    blk = BlockSettings(paper_preset="A4", page_width_mm=210.0, page_height_mm=297.0, chapter_style="dropcap")
    cov = CoverSettings(front_mode="image", image_path=str(src_cov), bleed_mm=5.0)

    proj_file = save_project(tmp_path / "my_book.bookproj", doc, blk, cov, excluded_pages={4})
    assert proj_file.exists()

    # Delete original image files to verify true portability!
    src_img.unlink()
    src_cov.unlink()

    doc2, blk2, cov2, excl2 = load_project(proj_file)
    assert doc2.meta.title == "Сохранённый проект"
    assert blk2.chapter_style == "dropcap"
    assert blk2.page_width_mm == 210.0
    assert excl2 == {4}
    assert Path(cov2.image_path).exists()
    assert Path(doc2.chapters[0].blocks[1].path).exists()

    # Compile reloaded project cleanly
    res = compile_book_and_cover(doc2, blk2, cov2, build_dir=tmp_path / "build_reloaded", excluded_pages=excl2)
    assert res.block_pdf.exists()
    assert res.cover_pdf and res.cover_pdf.exists()


def test_multi_file_book_merger_and_append(tmp_path: Path):
    f1 = tmp_path / "Рассказ первый.txt"
    f1.write_text("Жил-был программист, который любил печатные книги.", encoding="utf-8")

    f2 = tmp_path / "Рассказ второй.md"
    f2.write_text("# Зимняя дорога\n\nСнег мягко ложился на старые крыши.\n", encoding="utf-8")

    f3 = tmp_path / "Рассказ третий.docx"
    d = DocxDocument()
    d.core_properties.title = "Весенний ветер"
    d.add_paragraph("Весна пришла неожиданно быстро.")
    d.save(str(f3))

    merged = merge_books([f1, f2])
    assert merged.source_format == "collection"
    assert len(merged.chapters) == 2
    assert merged.chapters[0].title == "Рассказ первый"
    assert merged.chapters[1].title == "Зимняя дорога"

    added = append_files_to_book(merged, [f3])
    assert added == 1
    assert len(merged.chapters) == 3
    assert merged.chapters[2].title == "Весенний ветер"

    res = compile_book_and_cover(
        merged,
        BlockSettings(chapter_style="editorial", pad_multiple=4),
        CoverSettings(),
        build_dir=tmp_path / "build_merged",
    )
    assert res.block_pdf.exists()
    assert len(res.chapter_pages) == 3
