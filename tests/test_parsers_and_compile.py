"""End-to-end tests: synthetic FB2, FB2.ZIP, TXT (CP1251/UTF-8), MD, DOCX, EPUB, HTML, RTF -> Typst PDF."""

from __future__ import annotations

import base64
import io
import zipfile
from pathlib import Path

import pymupdf as fitz
from docx import Document as DocxDocument
from ebooklib import epub
from PIL import Image

from core.model import BlockSettings, CoverSettings
from core.parsers import parse_book
from core.typst_builder import (
    compile_book_and_cover,
    create_trial_print_pdf,
    export_typst_sources,
)


def _make_png_bytes(color=(40, 120, 180), size=(120, 80)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


def _create_synthetic_fb2(target_path: Path) -> Path:
    cover_b64 = base64.b64encode(_make_png_bytes((15, 35, 70), (200, 300))).decode("ascii")
    photo_b64 = base64.b64encode(_make_png_bytes((180, 90, 40), (160, 100))).decode("ascii")

    fb2_xml = f'''<?xml version="1.0" encoding="utf-8"?>
<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0"
             xmlns:l="http://www.w3.org/1999/xlink">
  <description>
    <title-info>
      <author>
        <first-name>Иван</first-name>
        <last-name>Гончаров</last-name>
      </author>
      <book-title>Тестовая книга про вёрстку</book-title>
      <annotation><p>Аннотация тестовой книги с «кавычками» и тире.</p></annotation>
      <date>2026</date>
      <coverpage><image l:href="#cover.png"/></coverpage>
    </title-info>
    <publish-info>
      <publisher>Типография Про</publisher>
      <city>Москва</city>
      <year>2026</year>
      <isbn>978-5-900000-12-3</isbn>
    </publish-info>
  </description>
  <body>
    <section>
      <title><p>Введение</p></title>
      <p>Книга начинается с вводного слова — и содержит ссылку // Пер. с англ. без поломки Typst.</p>
    </section>
    <section>
      <title><p>Глава 1. Сноски, стихи и картинки</p></title>
      <epigraph>
        <p>Порядок — душа типографики.</p>
        <text-author>Мастер печати</text-author>
      </epigraph>
      <p>Обычный текст с <strong>жирным</strong>, <emphasis>курсивом</emphasis>, <strikethrough>зачёркнутым</strikethrough>, H<sub>2</sub>O и E=mc<sup>2</sup> и сноской<a l:href="#n1" type="note">[1]</a>.</p>
      <poem>
        <title><p>Строфа о книге</p></title>
        <stanza>
          <v>Шуршит страница в тишине,</v>
          <v>И буквы ровно встали в ряд.</v>
        </stanza>
        <text-author>Поэт</text-author>
      </poem>
      <cite>
        <p>«Хорошая книга читается легко.»</p>
        <text-author>Читатель</text-author>
      </cite>
      <empty-line/>
      <image l:href="#photo1.png" title="Рисунок 1. Тестовая иллюстрация"/>
      <image l:href="#cover.png"/>
    </section>
    <section>
      <title><p>Библиография</p></title>
      <p>Чихольд Я. Облик книги. — М., 2020.</p>
      <p>Чихольд Я. Облик книги. — М., 2020.</p>
      <p>Кричевский В. Типографика в терминах и образах. — М., 2021.</p>
    </section>
  </body>
  <body name="notes">
    <section id="n1">
      <title><p>1</p></title>
      <p>Это настоящая книжная сноска из body name="notes".</p>
    </section>
  </body>
  <binary id="cover.png" content-type="image/png">{cover_b64}</binary>
  <binary id="photo1.png" content-type="image/png">{photo_b64}</binary>
</FictionBook>
'''
    target_path.write_text(fb2_xml, encoding="utf-8")
    return target_path


def test_fb2_full_pipeline_blank_verso_and_cover(tmp_path: Path):
    # Use Cyrillic + spaces in directory path (Windows 10 edge case)
    book_dir = tmp_path / "моя книга папка"
    book_dir.mkdir()
    fb2_path = _create_synthetic_fb2(book_dir / "Тестовая книга.fb2")

    doc = parse_book(fb2_path)
    assert doc.source_format == "fb2"
    assert doc.meta.title == "Тестовая книга про вёрстку"
    assert doc.meta.author == "Иван Гончаров"
    assert doc.meta.cover_image_path and Path(doc.meta.cover_image_path).exists()
    assert doc.total_footnotes() == 1
    # Cover image was skipped inside body, so only photo1.png remains!
    assert doc.total_images() == 1
    assert len(doc.chapters) == 3
    assert doc.chapters[2].is_bibliography is True

    block_settings = BlockSettings(
        paper_preset="A5",
        page_width_mm=148.0,
        page_height_mm=210.0,
        start_chapters_odd=True,
        include_images=True,
        pad_multiple=4,
    )
    cover_settings = CoverSettings(
        binding_type="soft_kbs",
        front_mode="image",
        image_path=doc.meta.cover_image_path,
        image_has_text=False,
        bleed_mm=3.0,
        crop_marks=True,
    )

    res = compile_book_and_cover(doc, block_settings, cover_settings, build_dir=tmp_path / "build_fb2")
    assert res.block_pdf.exists()
    assert res.cover_pdf and res.cover_pdf.exists()
    assert res.block_pages % 4 == 0

    pdf = fitz.open(str(res.block_pdf))
    try:
        # Check exact A5 size (148x210 mm)
        p0 = pdf[0]
        assert abs(p0.rect.width * 25.4 / 72.0 - 148.0) < 0.3
        assert abs(p0.rect.height * 25.4 / 72.0 - 210.0) < 0.3

        # Verify chapter start pages are ODD and TOC matches real pages
        assert len(res.chapter_pages) == 3
        for ch_title, ch_pno in res.chapter_pages:
            assert ch_pno % 2 == 1, f"Chapter {ch_title} should start on odd page, got {ch_pno}"
            # The preceding even page must be 100% blank if previous chapter ended on odd page
            prev_page = pdf[ch_pno - 2]
            if prev_page.get_text().strip() == "":
                # Verify NO header line or drawings on blank verso!
                assert len(prev_page.get_drawings()) == 0, f"Blank verso page {ch_pno-1} has stray drawings!"

        # Check // escaped text & footnote text rendered in PDF
        full_text = "\n".join(p.get_text() for p in pdf).replace("\u00A0", " ")
        assert "// Пер." in full_text
        assert "настоящая книжная сноска" in full_text
        # Check duplicate bibliography entry was removed (should appear only once)
        assert full_text.count("Чихольд Я. Облик книги.") == 1
        # Check content image was embedded (at least 1 image in block PDF)
        total_embedded_imgs = sum(len(p.get_images()) for p in pdf)
        assert total_embedded_imgs >= 1
    finally:
        pdf.close()

    # Check exact cover dimensions in mm
    cpdf = fitz.open(str(res.cover_pdf))
    try:
        cp0 = cpdf[0]
        actual_w = cp0.rect.width * 25.4 / 72.0
        actual_h = cp0.rect.height * 25.4 / 72.0
        assert abs(actual_w - res.cover_geometry.total_width_mm) < 0.3
        assert abs(actual_h - res.cover_geometry.total_height_mm) < 0.3
    finally:
        cpdf.close()

    # Test include_images=False removes illustrations from block
    block_settings.include_images = False
    res_no_img = compile_book_and_cover(doc, block_settings, cover_settings, build_dir=tmp_path / "build_noimg", compile_cover=False)
    pdf_no_img = fitz.open(str(res_no_img.block_pdf))
    try:
        assert sum(len(p.get_images()) for p in pdf_no_img) == 0
    finally:
        pdf_no_img.close()

    # Test Trial Print (4 pages) and Typst source export
    trial = create_trial_print_pdf(res.block_pdf, res.chapter_pages, tmp_path / "trial.pdf")
    tpdf = fitz.open(str(trial))
    assert tpdf.page_count == 4
    tpdf.close()

    exported = export_typst_sources(res.build_dir, tmp_path / "typst_src")
    assert (exported / "template.typ").exists()
    assert (exported / "book.typ").exists()
    assert (exported / "cover.typ").exists()


def test_fb2_zip_parsing(tmp_path: Path):
    fb2_path = _create_synthetic_fb2(tmp_path / "inner.fb2")
    zip_path = tmp_path / "book.fb2.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.write(fb2_path, arcname="inner.fb2")
    doc = parse_book(zip_path)
    assert doc.meta.title == "Тестовая книга про вёрстку"
    assert len(doc.chapters) == 3


def test_txt_cp1251_and_utf8_with_cyrillic_spaces(tmp_path: Path):
    folder = tmp_path / "nvc book тест"
    folder.mkdir()
    sample_text = (
        "Предисловие\n\n"
        "Добро пожаловать в книгу.\n\n"
        "Глава 1. Основные идеи\n\n"
        "Первый абзац текста - с тире и предлогами в и на.\n\n"
        "• Первый пункт\n"
        "• Второй пункт\n\n"
        "***\n\n"
        "Заключение\n\n"
        "Спасибо за чтение.\n"
    )

    cp1251_path = folder / "ННО cp1251.txt"
    cp1251_path.write_bytes(sample_text.encode("cp1251"))
    doc1 = parse_book(cp1251_path)
    assert len(doc1.chapters) == 3
    assert doc1.chapters[0].title == "Предисловие"
    assert doc1.chapters[1].title == "Глава 1. Основные идеи"
    assert doc1.chapters[2].title == "Заключение"

    utf8_path = folder / "ННО utf8.txt"
    utf8_path.write_text(sample_text, encoding="utf-8-sig")
    doc2 = parse_book(utf8_path)
    assert len(doc2.chapters) == 3

    # Compile A4 mode
    res = compile_book_and_cover(
        doc1,
        BlockSettings(paper_preset="A4", page_width_mm=210.0, page_height_mm=297.0, pad_multiple=2),
        CoverSettings(binding_type="spiral"),
        build_dir=tmp_path / "build_txt",
    )
    pdf = fitz.open(str(res.block_pdf))
    assert abs(pdf[0].rect.width * 25.4 / 72.0 - 210.0) < 0.3
    pdf.close()

    cpdf = fitz.open(str(res.cover_pdf))
    assert cpdf.page_count == 2  # Spiral has 2 separate pages
    cpdf.close()


def test_docx_parser_and_compile(tmp_path: Path):
    docx_path = tmp_path / "sample.docx"
    d = DocxDocument()
    d.core_properties.title = "Документ Word"
    d.core_properties.author = "Мария Петрова"
    d.add_heading("Глава 1. Вводная", level=1)
    p = d.add_paragraph("Текст с ")
    r_b = p.add_run("жирным")
    r_b.bold = True
    p.add_run(" и ")
    r_i = p.add_run("курсивом")
    r_i.italic = True
    d.add_heading("Подглава 1.1", level=2)
    d.add_paragraph("Пункт первый", style="List Bullet")
    d.add_paragraph("Пункт второй", style="List Bullet")
    tbl = d.add_table(rows=2, cols=2)
    tbl.cell(0, 0).text = "Параметр"
    tbl.cell(0, 1).text = "Значение"
    tbl.cell(1, 0).text = "Формат"
    tbl.cell(1, 1).text = "A5"
    d.save(str(docx_path))

    doc = parse_book(docx_path)
    assert doc.meta.title == "Документ Word"
    assert doc.meta.author == "Мария Петрова"
    assert len(doc.chapters) == 1
    assert len(doc.chapters[0].subsections) == 1

    res = compile_book_and_cover(
        doc,
        BlockSettings(toc_depth=2, pad_multiple=4),
        CoverSettings(binding_type="hardcover_7bc"),
        build_dir=tmp_path / "build_docx",
    )
    assert res.block_pdf.exists()
    assert res.cover_pdf and res.cover_pdf.exists()
    assert res.block_pages % 4 == 0


def test_epub_parser_and_compile(tmp_path: Path):
    epub_path = tmp_path / "sample.epub"
    book = epub.EpubBook()
    book.set_identifier("isbn:978-5-0000-0001-1")
    book.set_title("Книга EPUB")
    book.set_language("ru")
    book.add_author("Пётр Сидоров")

    c1 = epub.EpubHtml(title="Глава 1", file_name="chap_01.xhtml", lang="ru")
    c1.content = (
        "<html><body><h1>Глава 1. Начало</h1>"
        "<p>Абзац с <em>курсивом</em> и <strong>жирным</strong><sup><a href='#fn1'>1</a></sup>.</p>"
        "<ul><li>Элемент А</li><li>Элемент Б</li></ul>"
        "<aside epub:type='footnote' id='fn1'>Примечание из EPUB.</aside>"
        "</body></html>"
    )
    book.add_item(c1)
    book.toc = (epub.Link("chap_01.xhtml", "Глава 1", "ch1"),)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", c1]
    epub.write_epub(str(epub_path), book)

    doc = parse_book(epub_path)
    assert doc.meta.title == "Книга EPUB"
    assert "Пётр Сидоров" in doc.meta.author
    assert len(doc.chapters) >= 1
    assert doc.total_footnotes() == 1

    res = compile_book_and_cover(doc, BlockSettings(), CoverSettings(), build_dir=tmp_path / "build_epub")
    assert res.block_pdf.exists()
    pdf = fitz.open(str(res.block_pdf))
    full_text = "\n".join(p.get_text() for p in pdf)
    pdf.close()
    assert "Примечание из EPUB" in full_text.replace("\u00A0", " ")


def test_markdown_html_rtf_pdf_parsers(tmp_path: Path):
    # Markdown
    md_path = tmp_path / "notes.md"
    md_path.write_text(
        "# Книга Markdown\n\n## Раздел 1\n\nТекст **жирный** и *курсив*.\n\n> Цитата из текста.\n",
        encoding="utf-8",
    )
    md_doc = parse_book(md_path)
    assert md_doc.meta.title == "Книга Markdown"
    assert len(md_doc.chapters) >= 1

    # HTML
    html_path = tmp_path / "page.html"
    html_path.write_text(
        "<html><head><title>HTML Книга</title></head><body><h1>Глава 1</h1><p>Привет, мир!</p></body></html>",
        encoding="utf-8",
    )
    html_doc = parse_book(html_path)
    assert html_doc.meta.title == "HTML Книга"
    assert len(html_doc.chapters) == 1

    # RTF
    rtf_path = tmp_path / "doc.rtf"
    rtf_path.write_text(r"{\rtf1\ansi\deff0 Chapter 1\par Hello world from RTF.}", encoding="ascii")
    rtf_doc = parse_book(rtf_path)
    assert len(rtf_doc.chapters) == 1

    # PDF input (compile MD book -> parse its PDF back!)
    built = compile_book_and_cover(md_doc, BlockSettings(), CoverSettings(), build_dir=tmp_path / "build_md", compile_cover=False)
    pdf_in_doc = parse_book(built.block_pdf)
    assert pdf_in_doc.source_format == "pdf"
    assert any("PDF" in w for w in pdf_in_doc.warnings)
    assert len(pdf_in_doc.chapters) >= 1


def test_excluded_pages_and_spine_recalc(tmp_path: Path):
    txt = tmp_path / "book.txt"
    txt.write_text(
        "Глава 1. Первая\n\nТекст первой главы.\n\nГлава 2. Вторая\n\nТекст второй главы.\n",
        encoding="utf-8",
    )
    doc = parse_book(txt)
    full = compile_book_and_cover(
        doc,
        BlockSettings(pad_multiple=4),
        CoverSettings(binding_type="soft_kbs", sheet_thickness_mm=0.2),
        build_dir=tmp_path / "build_full",
    )
    filtered = compile_book_and_cover(
        doc,
        BlockSettings(pad_multiple=4),
        CoverSettings(binding_type="soft_kbs", sheet_thickness_mm=0.2),
        build_dir=tmp_path / "build_excl",
        excluded_pages={4, 6},
    )
    assert filtered.raw_block_pages == full.block_pages
    assert filtered.block_pages == full.block_pages - 2
    assert filtered.excluded_pages == [4, 6]
    assert filtered.cover_geometry.spine_mm < full.cover_geometry.spine_mm

