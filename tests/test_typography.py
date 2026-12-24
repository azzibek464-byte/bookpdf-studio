"""Tests for Russian typography rules and strict Typst escaping."""

import typst

from core.typography import (
    NBSP,
    apply_russian_typography,
    deduplicate_bibliography_lines,
    escape_content,
    escape_str,
    is_artifact_line,
)


def test_russian_typography_nbsp_and_quotes():
    raw = 'В доме и в саду - тишина, 25 % книг на 120 с. и т. д. "Привет, мир"...'
    res = apply_russian_typography(raw, smart_quotes=True, is_line_start=True)

    assert f"В{NBSP}доме" in res
    assert f"и{NBSP}в{NBSP}саду" in res
    assert f"{NBSP}— " in res
    assert f"25{NBSP}%" in res
    assert f"120{NBSP}с." in res
    assert f"и{NBSP}т.{NBSP}д." in res
    assert "«Привет, мир»" in res
    assert "…" in res


def test_escape_content_handles_typst_specials_and_double_slash():
    tricky = r"Цена $100 #tag @ref *bold* _it_ [box] <lbl> `code` ~tilde~ // Пер. с англ. /* комм */"
    escaped = escape_content(tricky)
    assert r"\/\/" in escaped
    # Must compile cleanly inside Typst content brackets
    typ_src = f"#let p = [{escaped}]\n#p\n"
    pdf_bytes = typst.compile(typ_src.encode("utf-8"))
    assert pdf_bytes[:4] == b"%PDF"


def test_escape_str_only_backslash_and_quotes():
    s = r'Path C:\nvc book\"ННО" // ok #no-escape'
    escaped = escape_str(s)
    assert escaped == r'Path C:\\nvc book\\\"ННО\" // ok #no-escape'
    typ_src = f'#let t = "{escaped}"\n#t\n'
    pdf_bytes = typst.compile(typ_src.encode("utf-8"))
    assert pdf_bytes[:4] == b"%PDF"


def test_artifact_and_bibliography_cleanup():
    assert is_artifact_line("–")
    assert is_artifact_line("[9]")
    assert is_artifact_line("  42 ")
    assert not is_artifact_line("Настоящий абзац текста книги.")

    bib = [
        "Иванов И. И. Типографика. — М., 2020.",
        "Иванов И. И.   Типографика. — М., 2020.",
        "Петров П. П. Книга. — СПб., 2022.",
    ]
    cleaned = deduplicate_bibliography_lines(bib)
    assert len(cleaned) == 2
