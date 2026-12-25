"""Typst template, book block, cover spread, and trial-print PDF compiler.

Matches the user's gold-standard VS Code / Typst editorial design (`template.typ` + `cover.typ`)
while supporting all 10+ formats, 4 chapter styles, 7БЦ/КБС/spiral covers, notes padding,
and page exclusions.
"""

from __future__ import annotations

import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pymupdf as fitz  # PyMuPDF
import typst

from core.model import (
    Block,
    BlockSettings,
    BookDocument,
    Chapter,
    Cite,
    CoverSettings,
    DEFAULT_FONT_FALLBACK,
    Epigraph,
    ImageBlock,
    InlineRun,
    ListBlock,
    Paragraph,
    Poem,
    Section,
    Separator,
    TableBlock,
)
from core.preflight import CoverGeometry, calculate_cover_geometry
from core.typography import (
    apply_russian_typography,
    escape_content,
    escape_str,
    is_artifact_line,
)

# Extracts chapter number + clean title from "Глава 1. Название", "1. Название", "Часть II: Название"
_SPLIT_CHAPTER_NUM_RE = re.compile(
    r"^(?:(?:глава|часть|раздел|урок|шаг|chapter|part)\s+)?(\d{1,3}|[IVXLCDM]{1,6})(?:\s*[.:\-–—]\s*|\s+)(.+)$",
    flags=re.IGNORECASE,
)


@dataclass
class BuildResult:
    """Artifacts generated from a Typst compilation."""
    build_dir: Path
    block_pdf: Path
    block_pages: int
    chapter_pages: List[Tuple[str, int]]  # (title, 1-based page number)
    cover_pdf: Optional[Path] = None
    cover_geometry: Optional[CoverGeometry] = None
    raw_block_pages: int = 0
    excluded_pages: List[int] = None  # 1-based excluded pages from raw build

    def __post_init__(self):
        if self.raw_block_pages == 0:
            self.raw_block_pages = self.block_pages
        if self.excluded_pages is None:
            self.excluded_pages = []


def app_fonts_dir() -> Path:
    """Return writable user/app fonts/ directory (next to exe when frozen, or repo/fonts)."""
    import sys

    if getattr(sys, "frozen", False):
        exe_fonts = Path(sys.executable).resolve().parent / "fonts"
        exe_fonts.mkdir(parents=True, exist_ok=True)
        return exe_fonts
    return (Path(__file__).resolve().parent.parent / "fonts").resolve()


def collect_font_paths(extra_font_dirs: Optional[List[Path]] = None) -> List[str]:
    """Return font search paths passed to typst.compile(..., font_paths=...)."""
    import sys

    paths: List[str] = []
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        meipass_fonts = Path(sys._MEIPASS) / "fonts"
        if meipass_fonts.exists():
            paths.append(str(meipass_fonts.resolve()))

    bundled = app_fonts_dir()
    if bundled.exists() and str(bundled) not in paths:
        paths.append(str(bundled))
    user_fonts = Path.home() / ".bookpdf_studio" / "fonts"
    if user_fonts.exists():
        paths.append(str(user_fonts))
    if extra_font_dirs:
        for d in extra_font_dirs:
            if d.exists():
                paths.append(str(d.resolve()))
    return paths


def _build_font_tuple_typst(primary: str) -> str:
    ordered: List[str] = []
    if primary and primary.strip():
        ordered.append(primary.strip())
    for f in DEFAULT_FONT_FALLBACK:
        if f not in ordered:
            ordered.append(f)
    return "(" + ", ".join(f'"{escape_str(f)}"' for f in ordered) + ")"


# ---------------------------------------------------------------------------
# Template generation (template.typ) — Gold-standard VS Code editorial layout
# ---------------------------------------------------------------------------

def generate_template_typ() -> str:
    """Return the bookstore-grade Typst template (`template.typ`).

    IMPORTANT: All `#show` rules are declared strictly INSIDE `#let book(...) = { ... }`
    so Typst applies them when imported by `book.typ`.
    """
    return r'''// BookPDF Studio — эталонный шаблон книги для чтения и типографии (Typst)

#let chap-title = state("chap-title", "")
#let in-body = state("in-body", false)
#let ch-style-state = state("ch-style", "editorial")

#let recto-break(start-odd: true) = {
  if start-odd {
    [#metadata(none) <recto-end>]
    pagebreak(weak: true, to: "odd")
  } else {
    pagebreak(weak: true)
  }
}

#let chapter(num, title, start-odd: true, body) = {
  recto-break(start-odd: start-odd)
  in-body.update(true)
  chap-title.update(if num != "" { "Глава " + num + ". " + title } else { title })
  context {
    let st = ch-style-state.get()
    if st == "classic" or st == "dropcap" {
      block(above: 16mm, below: 9mm, width: 100%, sticky: true)[
        #set par(justify: false, first-line-indent: 0pt)
        #align(center)[
          #if num != "" [
            #text(size: 9pt, tracking: 0.14em, fill: luma(100))[ГЛАВА #num]
            #v(2.5mm)
          ]
          #heading(level: 1, outlined: true, bookmarked: true)[#(if num != "" { num + ". " + title } else { title })]
          #v(3mm)
          #line(length: 22mm, stroke: 0.6pt + luma(110))
        ]
      ]
    } else if st == "minimal" {
      block(above: 12mm, below: 7mm, width: 100%, sticky: true)[
        #set par(justify: false, first-line-indent: 0pt)
        #heading(level: 1, outlined: true, bookmarked: true)[#(if num != "" { num + ". " + title } else { title })]
        #v(2.5mm)
        #line(length: 100%, stroke: 0.45pt + luma(170))
      ]
    } else {
      // "editorial" — точный эталон из VS Code гайда
      block(above: 14mm, below: 8mm, sticky: true)[
        #set par(justify: false, first-line-indent: 0pt)
        #if num != "" [
          #text(size: 9.5pt, tracking: 0.14em, fill: luma(100))[ГЛАВА #num]
          #v(2.5mm)
        ]
        #heading(level: 1, outlined: true, bookmarked: true)[#(if num != "" { num + ". " + title } else { title })]
        #v(2.5mm)
        #line(length: 22mm, stroke: 0.8pt + black)
      ]
    }
  }
  body
}

#let frontsec(title, start-odd: true, body) = {
  recto-break(start-odd: start-odd)
  in-body.update(true)
  chap-title.update(title)
  context {
    let st = ch-style-state.get()
    if st == "classic" or st == "dropcap" {
      block(above: 14mm, below: 8mm, width: 100%, sticky: true)[
        #set par(justify: false, first-line-indent: 0pt)
        #align(center)[
          #heading(level: 1, outlined: true, bookmarked: true)[#title]
          #v(3mm)
          #line(length: 20mm, stroke: 0.6pt + luma(110))
        ]
      ]
    } else if st == "minimal" {
      block(above: 12mm, below: 6mm, width: 100%, sticky: true)[
        #set par(justify: false, first-line-indent: 0pt)
        #heading(level: 1, outlined: true, bookmarked: true)[#title]
        #v(2.5mm)
        #line(length: 100%, stroke: 0.45pt + luma(170))
      ]
    } else {
      // "editorial" — точный эталон из VS Code гайда
      block(above: 12mm, below: 6mm, sticky: true)[
        #set par(justify: false, first-line-indent: 0pt)
        #heading(level: 1, outlined: true, bookmarked: true)[#title]
        #v(2mm)
        #line(length: 20mm, stroke: 0.6pt + luma(90))
      ]
    }
  }
  body
}

#let dropcap-para(lead, rest) = {
  par(first-line-indent: 0pt)[#box(inset: (right: 1.5pt))[#text(size: 2.35em, weight: "bold")[#lead]]#rest]
}

// --- Спецблоки (точные пропорции из эталонного шаблона) ---
#let epigraph(author: "", body) = block(
  inset: (left: 16mm, top: 2mm, bottom: 2mm),
  above: 1mm,
  below: 5mm,
  breakable: false,
)[
  #set text(size: 8.6pt, style: "italic", fill: luma(50))
  #set par(first-line-indent: 0pt, leading: 0.58em, justify: false)
  #body
  #if author != "" [
    #v(0.35em)
    #align(right)[#text(style: "normal", weight: "medium")[— #author]]
  ]
]

#let book-cite(author: "", body) = block(
  inset: (left: 6mm, right: 3mm, top: 2mm, bottom: 2mm),
  above: 3mm,
  below: 3mm,
  stroke: (left: 1.2pt + luma(180)),
  breakable: true,
)[
  #set text(size: 8.7pt)
  #set par(first-line-indent: 0pt, leading: 0.58em)
  #body
  #if author != "" [
    #v(0.3em)
    #align(right)[#text(size: 8.2pt, style: "italic", fill: luma(70))[— #author]]
  ]
]

#let poem(title: "", author: "", body) = block(
  inset: (left: 10mm, top: 2mm, bottom: 2mm),
  above: 4mm,
  below: 4mm,
  breakable: true,
)[
  #set text(size: 8.8pt, style: "italic")
  #set par(justify: false, first-line-indent: 0pt, leading: 0.6em)
  #if title != "" [
    #text(style: "normal", weight: "bold")[#title]
    #v(0.35em)
  ]
  #body
  #if author != "" [
    #v(0.45em)
    #text(style: "normal", size: 8.4pt, weight: "medium")[#author]
  ]
]

#let bitem(body) = block(above: 0.22em, below: 0.22em)[
  #set par(first-line-indent: 0pt, hanging-indent: 0.42cm, leading: 0.55em, justify: true)
  • #body
]

#let label-block(body) = block(above: 0.85em, below: 0.28em, sticky: true)[
  #set par(first-line-indent: 0pt, justify: false)
  #set text(weight: "bold")
  #body
]

#let word-cols(cols: 3, words) = block(
  inset: (x: 2mm, top: 2.5mm, bottom: 3mm),
  above: 1.5mm,
  below: 2.5mm,
  width: 100%,
)[
  #set text(size: 8.1pt)
  #set par(justify: false, first-line-indent: 0pt, leading: 0.5em)
  #columns(cols, gutter: 9pt)[#words.join([\ ])]
]

#let scene-sep(mark: "* * *") = align(center)[
  #v(1.5mm)
  #if mark == "* * *" or mark == "***" [
    #text(size: 9pt, fill: luma(120), tracking: 0.4em)[#sym.ast #sym.ast #sym.ast]
  ] else [
    #text(size: 9pt, fill: luma(120), tracking: 0.25em)[#mark]
  ]
  #v(1.5mm)
]

#let book-image(path, caption: "", max-height: 110mm) = {
  v(0.55em, weak: true)
  align(center)[
    #block(breakable: false)[
      #image(path, width: 85%, height: max-height, fit: "contain")
      #if caption != "" [
        #v(0.3em)
        #block(sticky: true)[
          #text(size: 8.2pt, style: "italic", fill: luma(70))[#caption]
        ]
      ]
    ]
  ]
  v(0.65em, weak: true)
}

#let bib-section(body) = {
  set par(
    justify: false,
    first-line-indent: 0pt,
    hanging-indent: 0.6cm,
    leading: 0.58em,
    spacing: 0.42em,
  )
  set text(size: 8.6pt)
  body
}

#let notes-page() = {
  set par(first-line-indent: 0pt, spacing: 0pt)
  set block(spacing: 0pt)
  v(0.5cm)
  align(center)[
    #text(size: 10pt, weight: "semibold", tracking: 0.1em, fill: luma(70))[ДЛЯ ЗАМЕТОК]
  ]
  v(0.5cm)
  layout(avail => {
    let line-step = 8.5mm
    let count = calc.max(6, calc.floor((avail.height - 18mm) / line-step))
    stack(
      dir: ttb,
      spacing: line-step,
      ..range(count).map(_ => line(length: 100%, stroke: 0.35pt + luma(185))),
    )
  })
}

#let pad-notes(mult: 4) = {
  if mult > 1 {
    [#metadata(none) <book-body-end>]
    context {
      let end-marks = query(<book-body-end>)
      let last-p = if end-marks.len() > 0 { end-marks.first().location().page() } else { here().page() }
      let rem = calc.rem(last-p, mult)
      if rem != 0 {
        let extra = mult - rem
        [#metadata(none) <notes-start>]
        for _ in range(extra) {
          pagebreak()
          notes-page()
        }
      }
    }
  }
}

#let book(
  title: "Без названия",
  subtitle: "",
  author: "",
  translator: "",
  publisher: "",
  city: "",
  year: "",
  isbn: "",
  udc: "",
  bbk: "",
  annotation: "",
  copyright-text: "",
  page-width: 148mm,
  page-height: 210mm,
  margin-inside: 20mm,
  margin-outside: 14mm,
  margin-top: 18mm,
  margin-bottom: 18mm,
  body-font: ("Literata", "PT Serif", "EB Garamond", "Georgia", "Liberation Serif", "Times New Roman"),
  font-size: 9.2pt,
  line-leading: 0.62em,
  first-line-indent: 0.65cm,
  chapter-style: "editorial",
  toc-depth: 2,
  show-headers: true,
  page-num-pos: "outer",
  text-fill: luma(0),
  body,
) = {
  set document(
    title: title,
    author: if author != "" { (author,) } else { () },
  )

  ch-style-state.update(chapter-style)

  // --- Типографика русского текста ---
  set text(
    font: body-font,
    size: font-size,
    lang: "ru",
    region: "RU",
    hyphenate: true,
    fallback: true,
    fill: text-fill,
  )

  set par(
    justify: true,
    first-line-indent: first-line-indent,
    leading: line-leading,
    spacing: line-leading,
  )

  // --- Сноски внизу страницы ---
  set footnote.entry(
    separator: line(length: 30%, stroke: 0.4pt + luma(120)),
    indent: 0pt,
    gap: 0.45em,
  )
  show footnote.entry: set text(size: 7.8pt)
  show footnote.entry: set par(leading: 0.55em, first-line-indent: 0pt)

  // --- Все #show правила заголовков строго ВНУТРИ book() ---
  show heading: set block(sticky: true)

  show heading.where(level: 1): it => text(size: 15.5pt, weight: "bold", hyphenate: false)[#it.body]

  show heading.where(level: 2): it => block(above: 1.5em, below: 0.65em, sticky: true)[
    #set text(size: 11.2pt, weight: "bold", hyphenate: false)
    #set par(justify: false, first-line-indent: 0pt)
    #it.body
  ]

  show heading.where(level: 3): it => block(above: 1.2em, below: 0.45em, sticky: true)[
    #set text(size: 10pt, weight: "bold", style: "italic", hyphenate: false)
    #set par(justify: false, first-line-indent: 0pt)
    #it.body
  ]

  // Таблицы и списки
  set table(
    stroke: 0.45pt + luma(150),
    inset: (x: 6pt, y: 4.5pt),
  )
  show table: set text(size: 8.6pt)
  show table: set par(first-line-indent: 0pt, justify: false)
  set enum(indent: 0.7em, body-indent: 0.45em)

  // --- Оглавление (как в эталоне) ---
  show outline.entry.where(level: 1): it => {
    v(0.45em, weak: true)
    strong(it)
  }

  let even-header-label = if author != "" { author + ". " + title } else { title }

  // --- Параметры страницы и зеркальные поля ---
  set page(
    width: page-width,
    height: page-height,
    binding: left,
    margin: (
      inside: margin-inside,
      outside: margin-outside,
      top: margin-top,
      bottom: margin-bottom,
    ),
    header: context {
      if not show-headers { return }
      let p = here().page()
      if not in-body.get() { return }
      // Чистые пустые обороты перед главами (без линии колонтитула и номера!)
      let is-blank = calc.even(p) and query(<recto-end>).any(m => m.location().page() == p - 1)
      if is-blank { return }
      // Без колонтитула на страницах заметок
      let notes-m = query(<notes-start>)
      if notes-m.len() > 0 and p >= notes-m.first().location().page() { return }
      // Без колонтитула на первых страницах глав
      let starts-here = query(heading.where(level: 1)).any(h => h.location().page() == p)
      if starts-here { return }

      set text(size: 7.5pt, fill: luma(95), style: "italic")
      if calc.even(p) {
        align(left)[#even-header-label]
      } else {
        align(right)[#chap-title.get()]
      }
      v(-0.6em)
      line(length: 100%, stroke: 0.3pt + luma(190))
    },
    footer: context {
      let p = here().page()
      if not in-body.get() { return }
      let is-blank = calc.even(p) and query(<recto-end>).any(m => m.location().page() == p - 1)
      if is-blank { return }

      set text(size: 8.5pt, fill: luma(60))
      if page-num-pos == "center" {
        align(center)[#p]
      } else if calc.even(p) {
        align(left)[#p]
      } else {
        align(right)[#p]
      }
    },
  )

  // --- Титульный лист (стр. 1) ---
  page(margin: (inside: 18mm, outside: 18mm, top: 25mm, bottom: 20mm))[
    #set par(first-line-indent: 0pt, justify: false)
    #align(center)[
      #v(22mm)
      #if author != "" [
        #text(size: 13.5pt, tracking: 0.08em)[#upper(author)]
        #v(10mm)
      ]
      #text(size: 21pt, weight: "bold", hyphenate: false)[#title]
      #if subtitle != "" [
        #v(6mm)
        #line(length: 28mm, stroke: 0.7pt + luma(60))
        #v(5mm)
        #text(size: 9.5pt, style: "italic", fill: luma(80))[#subtitle]
      ]
      #if translator != "" [
        #v(7mm)
        #text(size: 8.8pt, fill: luma(80))[Перевод: #translator]
      ]
      #v(1fr)
      #text(size: 9pt)[
        #if publisher != "" [#publisher \ ]
        #if city != "" and year != "" [#(city + ", " + year)] else if city != "" [#city] else if year != "" [#year]
      ]
      #v(8mm)
    ]
  ]

  // --- Оборот титула (стр. 2) ---
  page(margin: (inside: margin-inside, outside: margin-outside, top: margin-top, bottom: margin-bottom))[
    #set text(size: 8.2pt)
    #set par(first-line-indent: 0pt, leading: 0.58em, justify: false)
    #if udc != "" or bbk != "" [
      #if udc != "" [УДК #udc \ ]
      #if bbk != "" [ББК #bbk \ ]
      #v(3mm)
    ]
    #if publisher != "" [*#publisher* \ ]
    #if isbn != "" [*ISBN #isbn* \ ]
    #if translator != "" [Перевод: #translator \ ]
    #if annotation != "" [
      #v(6mm)
      #line(length: 100%, stroke: 0.4pt + luma(160))
      #v(4mm)
      #block[#set par(justify: true); #annotation]
    ]
    #v(1fr)
    #if copyright-text != "" [
      #text(size: 7.5pt, fill: luma(90))[#copyright-text]
    ] else [
      #text(size: 7.5pt, fill: luma(90))[
        #(if author != "" { author + ". " + title } else { title })#if year != "" [ — #year]
      ]
    ]
  ]

  // --- Содержание (начинается справа, стр. 3, без колонтитула и номера страницы) ---
  if toc-depth > 0 {
    pagebreak(weak: true, to: "odd")
    block(above: 8mm, below: 6mm)[
      #set par(first-line-indent: 0pt, justify: false)
      #text(size: 16pt, weight: "bold")[Содержание]
    ]
    v(3mm)
    {
      set text(size: 8.6pt)
      set par(leading: 0.52em, first-line-indent: 0pt)
      outline(title: none, indent: 1.2em, depth: toc-depth)
    }
  }

  body
}
'''


# ---------------------------------------------------------------------------
# Book content generation (book.typ)
# ---------------------------------------------------------------------------

class _AssetCollector:
    """Copies referenced images into `build_dir/assets/` with safe ASCII filenames."""

    def __init__(self, assets_dir: Path):
        self.assets_dir = assets_dir
        self.assets_dir.mkdir(parents=True, exist_ok=True)
        self._map: Dict[str, str] = {}
        self._counter = 0

    def register(self, src_path: str, prefix: str = "img") -> Optional[str]:
        if not src_path:
            return None
        src = Path(src_path)
        if not src.exists() or not src.is_file():
            return None
        key = str(src.resolve())
        if key in self._map:
            return self._map[key]

        ext = src.suffix.lower() or ".png"
        if ext == ".webp":
            try:
                from PIL import Image

                self._counter += 1
                dest_name = f"{prefix}_{self._counter:03d}.png"
                dest = self.assets_dir / dest_name
                with Image.open(src) as im:
                    im.convert("RGBA").save(dest, "PNG")
                rel = f"assets/{dest_name}"
                self._map[key] = rel
                return rel
            except Exception:
                return None

        self._counter += 1
        dest_name = f"{prefix}_{self._counter:03d}{ext}"
        dest = self.assets_dir / dest_name
        shutil.copy2(src, dest)
        rel = f"assets/{dest_name}"
        self._map[key] = rel
        return rel


def _render_text_node(text: str, settings: BlockSettings, is_line_start: bool = False) -> str:
    if not text:
        return ""
    s = text
    if settings.russian_typography:
        s = apply_russian_typography(
            s,
            smart_quotes=settings.smart_quotes,
            is_line_start=is_line_start,
        )
    elif settings.smart_quotes:
        from core.typography import apply_smart_quotes
        s = apply_smart_quotes(s)
    return escape_content(s)


def _render_runs(runs: List[InlineRun], settings: BlockSettings) -> str:
    """Render a list of InlineRun objects into Typst markup using #emph/#strong."""
    parts: List[str] = []
    for idx, r in enumerate(runs):
        if r.is_footnote:
            fn_content = _render_runs(r.footnote_runs or [], settings).strip()
            if fn_content:
                parts.append(f"#footnote[{fn_content}]")
            continue

        if not r.text:
            continue

        if r.code:
            parts.append(f'#raw("{escape_str(r.text)}")')
            continue

        if "\n" in r.text:
            segs = r.text.split("\n")
            rendered = " \\\n".join(
                _render_text_node(seg, settings, is_line_start=(idx == 0 and s_i == 0))
                for s_i, seg in enumerate(segs)
            )
        else:
            rendered = _render_text_node(r.text, settings, is_line_start=(idx == 0))

        if r.italic:
            rendered = f"#emph[{rendered}]"
        if r.bold:
            rendered = f"#strong[{rendered}]"
        if r.strike:
            rendered = f"#strike[{rendered}]"
        if r.sup:
            rendered = f"#super[{rendered}]"
        if r.sub:
            rendered = f"#sub[{rendered}]"
        parts.append(rendered)
    return "".join(parts)


def _should_render_list_as_columns(lb: ListBlock, settings: BlockSettings) -> int:
    """Return number of columns (2 or 3) if auto_columns_lists applies, else 1."""
    if not settings.auto_columns_lists or lb.ordered:
        return 1
    if len(lb.items) < 12:
        return 1
    lengths = [len("".join(r.text for r in item if not r.is_footnote).strip()) for item in lb.items]
    avg_len = sum(lengths) / max(1, len(lengths))
    max_len = max(lengths) if lengths else 0
    if avg_len <= 24 and max_len <= 42:
        return 3 if len(lb.items) >= 24 and avg_len <= 16 else 2
    return 1


def _render_block(
    block: Block,
    settings: BlockSettings,
    assets: _AssetCollector,
    is_bibliography: bool = False,
) -> str:
    if isinstance(block, Paragraph):
        plain = block.plain_text()
        if settings.clean_artifacts and is_artifact_line(plain):
            return ""
        content = _render_runs(block.runs, settings).strip()
        if not content:
            return ""
        if block.align == "center":
            return f"#label-block[{content}]\n"
        if block.align == "right":
            return f"#align(right)[{content}]\n"
        if block.no_indent and not is_bibliography:
            return f"#par(first-line-indent: 0pt)[{content}]\n"
        return f"{content}\n"

    if isinstance(block, Epigraph):
        inner = "\n\n".join(
            _render_runs(p.runs, settings).strip()
            for p in block.paragraphs
            if p.runs
        )
        if not inner:
            return ""
        auth = escape_str(
            apply_russian_typography(block.author, smart_quotes=settings.smart_quotes, is_line_start=False)
            if settings.russian_typography and block.author
            else block.author
        )
        return f'#epigraph(author: "{auth}")[\n{inner}\n]\n'

    if isinstance(block, Cite):
        inner = "\n\n".join(
            _render_runs(p.runs, settings).strip()
            for p in block.paragraphs
            if p.runs
        )
        if not inner:
            return ""
        auth = escape_str(block.author)
        return f'#book-cite(author: "{auth}")[\n{inner}\n]\n'

    if isinstance(block, Poem):
        stanza_strs = []
        for st in block.stanzas:
            lines_s = []
            for line_runs in st:
                lr = _render_runs(line_runs, settings).strip()
                if lr:
                    lines_s.append(lr)
            if lines_s:
                stanza_strs.append(" \\\n".join(lines_s))
        if not stanza_strs:
            return ""
        inner = "\n\n".join(stanza_strs)
        t = escape_str(block.title)
        a = escape_str(block.author)
        return f'#poem(title: "{t}", author: "{a}")[\n{inner}\n]\n'

    if isinstance(block, ListBlock):
        if not block.items:
            return ""
        cols = _should_render_list_as_columns(block, settings)
        if cols > 1:
            word_items = [
                f"[{_render_runs(item_runs, settings).strip()}]"
                for item_runs in block.items
                if _render_runs(item_runs, settings).strip()
            ]
            if not word_items:
                return ""
            return f"#word-cols(cols: {cols}, (" + ", ".join(word_items) + "))\n"

        lines = []
        for item_runs in block.items:
            item_s = _render_runs(item_runs, settings).strip()
            if not item_s:
                continue
            if block.ordered:
                lines.append(f"+ {item_s}")
            else:
                lines.append(f"#bitem[{item_s}]")
        if not lines:
            return ""
        return "\n".join(lines) + "\n"

    if isinstance(block, TableBlock):
        num_cols = max(
            len(block.headers),
            max((len(r) for r in block.rows), default=0),
        )
        if num_cols == 0:
            return ""
        parts = [f"#table(columns: {num_cols},"]
        if block.headers:
            hdr_cells = [
                f"[#strong[{_render_runs(c, settings).strip()}]]"
                for c in (block.headers + [[]] * (num_cols - len(block.headers)))[:num_cols]
            ]
            parts.append("  table.header(" + ", ".join(hdr_cells) + "),")
        for row in block.rows:
            padded = (row + [[]] * (num_cols - len(row)))[:num_cols]
            row_cells = [f"[{_render_runs(c, settings).strip()}]" for c in padded]
            parts.append("  " + ", ".join(row_cells) + ",")
        parts.append(")")
        return "\n".join(parts) + "\n"

    if isinstance(block, ImageBlock):
        if not settings.include_images:
            return ""
        rel = assets.register(block.path, prefix="img")
        if not rel:
            return ""
        cap = escape_str(block.caption or "")
        max_h = round(settings.page_height_mm * 0.52, 1)
        return f'#book-image("{escape_str(rel)}", caption: "{cap}", max-height: {max_h}mm)\n'

    if isinstance(block, Separator):
        return f'#scene-sep(mark: "{escape_str(block.symbol or "* * *")}")\n'

    return ""


def _render_section(sec: Section, settings: BlockSettings, assets: _AssetCollector, is_bib: bool) -> str:
    out: List[str] = []
    if sec.title.strip():
        t = _render_text_node(sec.title.strip(), settings, is_line_start=True)
        lvl = min(max(sec.level, 2), 3)
        out.append(f"#heading(level: {lvl})[{t}]\n")
    for b in sec.blocks:
        rendered = _render_block(b, settings, assets, is_bibliography=is_bib)
        if rendered:
            out.append(rendered)
    for sub in sec.subsections:
        out.append(_render_section(sub, settings, assets, is_bib))
    return "\n".join(out)


def _render_dropcap_paragraph(para: Paragraph, settings: BlockSettings) -> Optional[str]:
    """Render a paragraph with a raised Cyrillic/Latin initial letter (буквица)."""
    if not para.runs or para.align != "justify":
        return None
    first = para.runs[0]
    if first.is_footnote or first.code or not first.text:
        return None
    stripped = first.text.lstrip()
    if len(stripped) < 2 or not stripped[0].isalpha():
        return None

    lead_char = escape_content(stripped[0].upper())
    rest_first = InlineRun(
        text=stripped[1:],
        bold=first.bold,
        italic=first.italic,
        strike=first.strike,
        sup=first.sup,
        sub=first.sub,
        code=first.code,
    )
    rest_runs = [rest_first] + para.runs[1:]
    rest_rendered = _render_runs(rest_runs, settings)
    return f"#dropcap-para([{lead_char}])[{rest_rendered}]\n"


def _split_chapter_number(raw_title: str) -> Tuple[str, str]:
    """Extract (num, clean_title) from headings like 'Глава 1. Начало' or '1. Начало'."""
    s = raw_title.strip()
    m = _SPLIT_CHAPTER_NUM_RE.match(s)
    if m:
        num = m.group(1).strip()
        rest = m.group(2).strip()
        if rest:
            return num, rest
    return "", s


def _render_chapter(ch: Chapter, settings: BlockSettings, assets: _AssetCollector, auto_num: int = 0) -> str:
    raw_title = ch.title.strip() or "Глава"
    start_odd_str = "true" if settings.start_chapters_odd else "false"

    blocks_to_render = ch.blocks
    if ch.is_bibliography and settings.clean_artifacts:
        kept_blocks: List[Block] = []
        seen_keys = set()
        for b in ch.blocks:
            if isinstance(b, Paragraph):
                key = " ".join(b.plain_text().strip().lower().split())
                if not key or key in seen_keys:
                    continue
                seen_keys.add(key)
            kept_blocks.append(b)
        blocks_to_render = kept_blocks

    use_dropcap = (settings.chapter_style == "dropcap") and (not ch.is_bibliography)
    dropcap_done = False

    body_parts: List[str] = []
    for b in blocks_to_render:
        if use_dropcap and not dropcap_done and isinstance(b, Paragraph):
            plain = b.plain_text()
            if not (settings.clean_artifacts and is_artifact_line(plain)):
                dc = _render_dropcap_paragraph(b, settings)
                if dc:
                    body_parts.append(dc)
                    dropcap_done = True
                    continue
        rendered = _render_block(b, settings, assets, is_bibliography=ch.is_bibliography)
        if rendered:
            body_parts.append(rendered)

    for sec in ch.subsections:
        s_rendered = _render_section(sec, settings, assets, ch.is_bibliography)
        if s_rendered.strip():
            body_parts.append(s_rendered)

    inner = "\n".join(body_parts)
    if ch.is_bibliography:
        inner = f"#bib-section[\n{inner}\n]"

    if ch.kind in ("front", "back"):
        t_esc = escape_str(
            apply_russian_typography(raw_title, smart_quotes=settings.smart_quotes, is_line_start=False)
            if settings.russian_typography
            else raw_title
        )
        return f'#frontsec("{t_esc}", start-odd: {start_odd_str})[\n{inner}\n]\n'

    num, clean_t = _split_chapter_number(raw_title)
    if not num and settings.chapter_style == "editorial" and auto_num > 0:
        num = str(auto_num)
    if settings.russian_typography and clean_t:
        clean_t = apply_russian_typography(clean_t, smart_quotes=settings.smart_quotes, is_line_start=False)

    return f'#chapter("{escape_str(num)}", "{escape_str(clean_t)}", start-odd: {start_odd_str})[\n{inner}\n]\n'


def generate_book_typ(
    doc: BookDocument,
    settings: BlockSettings,
    assets: _AssetCollector,
) -> str:
    """Generate `book.typ` from BookDocument and BlockSettings."""
    m = doc.meta
    font_tuple = _build_font_tuple_typst(settings.font_family)
    text_fill = "cmyk(0%, 0%, 0%, 100%)" if settings.pure_black_print else "luma(18)"

    def meta_val(val: str) -> str:
        s = val.strip()
        if settings.russian_typography and s:
            s = apply_russian_typography(s, smart_quotes=settings.smart_quotes, is_line_start=False)
        return escape_str(s)

    header = f'''#import "template.typ": *

#show: book.with(
  title: "{meta_val(m.title or 'Без названия')}",
  subtitle: "{meta_val(m.subtitle)}",
  author: "{meta_val(m.author)}",
  translator: "{meta_val(m.translator)}",
  publisher: "{meta_val(m.publisher)}",
  city: "{meta_val(m.city)}",
  year: "{meta_val(m.year)}",
  isbn: "{escape_str(m.isbn.strip())}",
  udc: "{escape_str(m.udc.strip())}",
  bbk: "{escape_str(m.bbk.strip())}",
  annotation: "{meta_val(m.annotation)}",
  copyright-text: "{meta_val(m.copyright_text)}",
  page-width: {settings.page_width_mm:.2f}mm,
  page-height: {settings.page_height_mm:.2f}mm,
  margin-inside: {settings.margin_inside_mm:.2f}mm,
  margin-outside: {settings.margin_outside_mm:.2f}mm,
  margin-top: {settings.margin_top_mm:.2f}mm,
  margin-bottom: {settings.margin_bottom_mm:.2f}mm,
  body-font: {font_tuple},
  font-size: {settings.font_size_pt:.2f}pt,
  line-leading: {settings.line_leading_em:.2f}em,
  first-line-indent: {settings.first_line_indent_cm:.2f}cm,
  chapter-style: "{escape_str(settings.chapter_style or 'editorial')}",
  toc-depth: {int(settings.toc_depth)},
  show-headers: {"true" if settings.show_running_headers else "false"},
  page-num-pos: "{escape_str(settings.page_number_position)}",
  text-fill: {text_fill},
)
'''

    chapters_typ = []
    ch_seq = 0
    for ch in doc.enabled_chapters:
        if ch.kind == "chapter":
            ch_seq += 1
            chapters_typ.append(_render_chapter(ch, settings, assets, auto_num=ch_seq))
        else:
            chapters_typ.append(_render_chapter(ch, settings, assets, auto_num=0))

    pad_typ = f"\n#pad-notes(mult: {int(settings.pad_multiple)})\n" if settings.pad_multiple > 1 else ""
    return header + "\n" + "\n".join(chapters_typ) + pad_typ


# ---------------------------------------------------------------------------
# Cover generation (cover.typ) — Flush #grid spread matching VS Code gold standard
# ---------------------------------------------------------------------------

def generate_cover_typ(
    doc: BookDocument,
    block_settings: BlockSettings,
    cover_settings: CoverSettings,
    geom: CoverGeometry,
    assets: _AssetCollector,
) -> str:
    """Generate print-shop `cover.typ` with exact calculated dimensions and spine."""
    m = doc.meta
    font_tuple = _build_font_tuple_typst(block_settings.font_family)

    title_str = m.title.strip() or "Без названия"
    subtitle_str = m.subtitle.strip()
    author_str = m.author.strip()
    isbn_esc = escape_str(m.isbn.strip())

    bg = escape_str(cover_settings.bg_color_hex or "#2B1D38")
    accent = escape_str(cover_settings.accent_color_hex or "#C97343")
    fg = escape_str(cover_settings.text_color_hex or "#F6F0E6")

    front_img_rel = ""
    if cover_settings.front_mode == "image" and cover_settings.image_path:
        front_img_rel = assets.register(cover_settings.image_path, prefix="cover_front") or ""

    back_ann = (cover_settings.back_annotation or m.annotation or "").strip()
    if block_settings.russian_typography and back_ann:
        back_ann = apply_russian_typography(back_ann, smart_quotes=block_settings.smart_quotes, is_line_start=False)
    back_ann_typ = "\n\n".join(
        escape_content(p.strip()) for p in back_ann.splitlines() if p.strip()
    )

    back_quote = (cover_settings.back_quote or "").strip()
    if block_settings.russian_typography and back_quote:
        back_quote = apply_russian_typography(back_quote, smart_quotes=block_settings.smart_quotes, is_line_start=False)
    back_quote_typ = escape_content(back_quote)

    bullets_lines = [
        ln.strip().lstrip("•-*— ").strip()
        for ln in (cover_settings.back_bullets or "").splitlines()
        if ln.strip()
    ]
    bullets_typ = "\n".join(f"- {escape_content(ln)}" for ln in bullets_lines)

    spine_angle = "-90deg" if cover_settings.spine_direction == "-90" else "90deg"
    # transparentize(X%) means X% transparent; opacity = 1 - X%
    scrim_transp = int(round((1.0 - max(0.0, min(0.85, cover_settings.scrim_opacity))) * 100))

    common_header = f'''// BookPDF Studio — эталонная обложка для типографии ({geom.formula_text})
#set document(title: "{escape_str(title_str)} — Обложка")
#set text(font: {font_tuple}, lang: "ru", region: "RU", fill: rgb("{fg}"))

#let c-bg = rgb("{bg}")
#let c-bg-dark = c-bg.darken(22%)
#let c-accent = rgb("{accent}")
#let c-fg = rgb("{fg}")
#let c-muted = c-fg.transparentize(25%)

#let front-box(total-w, pad-l, pad-r, pad-t, pad-b) = {{
  box(width: total-w, height: 100%, fill: c-bg, clip: true)[
    #if "{escape_str(front_img_rel)}" != "" [
      #place(top + left, image("{escape_str(front_img_rel)}", width: 100%, height: 100%, fit: "cover"))
      #if {"false" if cover_settings.image_has_text else "true"} and {scrim_transp} < 100 [
        #place(top + left, rect(width: 100%, height: 100%, fill: c-bg-dark.transparentize({scrim_transp}%), stroke: none))
      ]
    ]
    #if {"false" if (front_img_rel and cover_settings.image_has_text) else "true"} [
      #pad(left: pad-l, right: pad-r, top: pad-t, bottom: pad-b)[
        #set par(first-line-indent: 0pt, justify: false)
        #align(center)[
          #text(size: 19pt, weight: "bold", hyphenate: false, fill: c-fg)[{escape_content(title_str)}]
          #if "{escape_str(subtitle_str)}" != "" [
            #v(3mm)
            #text(size: 11pt, style: "italic", fill: c-fg)[{escape_content(subtitle_str)}]
          ]
          #v(1fr)
          #line(length: 26mm, stroke: 0.8pt + c-accent)
          #v(5mm)
          #if "{escape_str(author_str)}" != "" [
            #text(size: 11.5pt, tracking: 0.14em, fill: c-fg)[{escape_content(author_str)}]
          ]
        ]
      ]
    ]
  ]
}}

#let back-box(total-w, pad-l, pad-r, pad-t, pad-b) = {{
  box(width: total-w, height: 100%, fill: c-bg, clip: true)[
    #pad(left: pad-l, right: pad-r, top: pad-t, bottom: pad-b)[
      #set par(justify: true, first-line-indent: 0pt, leading: 0.62em)
      #if "{escape_str(back_quote)}" != "" [
        #block(
          stroke: (left: 1.5pt + c-accent),
          inset: (left: 7pt, y: 2pt),
        )[
          #text(size: 9.2pt, style: "italic", fill: c-accent)[{back_quote_typ}]
        ]
        #v(4mm)
      ]
      #if "{escape_str(back_ann)}" != "" [
        #text(size: 9pt, fill: c-fg)[
          {back_ann_typ}
        ]
        #v(4mm)
      ]
      #if {len(bullets_lines)} > 0 [
        #set list(marker: text(fill: c-accent)[•], indent: 0.3em)
        #text(size: 8.6pt, fill: c-fg)[
{bullets_typ}
        ]
      ]
      #v(1fr)
      #if {"true" if cover_settings.show_isbn else "false"} and "{isbn_esc}" != "" [
        #line(length: 100%, stroke: 0.4pt + c-muted.transparentize(40%))
        #v(2.5mm)
        #text(size: 7.4pt, fill: c-muted)[ISBN {isbn_esc}]
      ]
    ]
  ]
}}
'''

    if geom.binding_type == "spiral":
        bleed = geom.bleed_or_turn_in_mm
        marks = _crop_marks_typst_single(geom) if cover_settings.crop_marks else ""
        return common_header + f'''
#set page(
  width: {geom.total_width_mm:.2f}mm,
  height: {geom.total_height_mm:.2f}mm,
  margin: 0mm,
  fill: c-bg,
)

// Страница 1: Лицевая обложка (раздельно / пружина)
#front-box(100%, {bleed + 13.0:.2f}mm, {bleed + 13.0:.2f}mm, {bleed + 20.0:.2f}mm, {bleed + 18.0:.2f}mm)
{marks}

#pagebreak()

// Страница 2: Задняя обложка (раздельно / пружина)
#back-box(100%, {bleed + 14.0:.2f}mm, {bleed + 14.0:.2f}mm, {bleed + 20.0:.2f}mm, {bleed + 16.0:.2f}mm)
{marks}
'''

    # Spread cover: soft_kbs or hardcover_7bc using flush #grid
    bleed = geom.bleed_or_turn_in_mm
    pw = geom.panel_width_mm
    hinge = geom.hinge_mm
    spine = geom.spine_mm

    back_col_w = bleed + pw + hinge
    front_col_w = hinge + pw + bleed
    spine_font_pt = max(6.2, min(8.8, (spine - 2.0) * 1.15)) if spine >= 5.0 else 0.0

    spine_inner = ""
    if spine >= 5.0:
        if author_str:
            spine_text_typ = (
                f'*#upper("{escape_str(author_str)}")* #h(6mm) • #h(6mm) #upper("{escape_str(title_str)}")'
            )
        else:
            spine_text_typ = f'*#upper("{escape_str(title_str)}")*'
        spine_inner = f'''
    #align(center + horizon)[
      #rotate({spine_angle}, reflow: true)[
        #set text(size: {spine_font_pt:.2f}pt, tracking: 0.06em, fill: c-fg)
        {spine_text_typ}
      ]
    ]'''

    back_x = bleed
    spine_x = bleed + pw + hinge
    front_x = spine_x + spine + hinge
    marks = _crop_marks_typst_spread(geom, back_x, spine_x, front_x) if cover_settings.crop_marks else ""

    return common_header + f'''
#set page(
  width: {geom.total_width_mm:.2f}mm,
  height: {geom.total_height_mm:.2f}mm,
  margin: 0mm,
  fill: c-bg,
)

#grid(
  columns: ({back_col_w:.2f}mm, {spine:.2f}mm, {front_col_w:.2f}mm),
  rows: ({geom.total_height_mm:.2f}mm,),
  gutter: 0pt,

  // Задник
  back-box({back_col_w:.2f}mm, {bleed + 14.0:.2f}mm, {hinge + 14.0:.2f}mm, {bleed + 20.0:.2f}mm, {bleed + 16.0:.2f}mm),

  // Корешок ({spine:.2f} мм)
  box(width: {spine:.2f}mm, height: 100%, fill: c-bg-dark)[{spine_inner}
  ],

  // Лицо
  front-box({front_col_w:.2f}mm, {hinge + 13.0:.2f}mm, {bleed + 13.0:.2f}mm, {bleed + 20.0:.2f}mm, {bleed + 18.0:.2f}mm),
)

{marks}
'''


def _crop_marks_typst_single(geom: CoverGeometry) -> str:
    b = geom.bleed_or_turn_in_mm
    if b < 1.5:
        return ""
    w = geom.total_width_mm
    h = geom.total_height_mm
    mlen = min(b - 0.5, 4.0)
    return f'''
// Метки реза (только в поле вылета)
#let mk = 0.25pt + rgb("#000000")
#place(top + left, dx: {b:.2f}mm, dy: 0mm)[#line(length: {mlen:.2f}mm, angle: 90deg, stroke: mk)]
#place(top + left, dx: {w - b:.2f}mm, dy: 0mm)[#line(length: {mlen:.2f}mm, angle: 90deg, stroke: mk)]
#place(top + left, dx: {b:.2f}mm, dy: {h - mlen:.2f}mm)[#line(length: {mlen:.2f}mm, angle: 90deg, stroke: mk)]
#place(top + left, dx: {w - b:.2f}mm, dy: {h - mlen:.2f}mm)[#line(length: {mlen:.2f}mm, angle: 90deg, stroke: mk)]
#place(top + left, dx: 0mm, dy: {b:.2f}mm)[#line(length: {mlen:.2f}mm, stroke: mk)]
#place(top + left, dx: {w - mlen:.2f}mm, dy: {b:.2f}mm)[#line(length: {mlen:.2f}mm, stroke: mk)]
#place(top + left, dx: 0mm, dy: {h - b:.2f}mm)[#line(length: {mlen:.2f}mm, stroke: mk)]
#place(top + left, dx: {w - mlen:.2f}mm, dy: {h - b:.2f}mm)[#line(length: {mlen:.2f}mm, stroke: mk)]
'''


def _crop_marks_typst_spread(geom: CoverGeometry, back_x: float, spine_x: float, front_x: float) -> str:
    b = geom.bleed_or_turn_in_mm
    if b < 1.5:
        return ""
    w = geom.total_width_mm
    h = geom.total_height_mm
    mlen = min(b - 0.5, 4.0)
    xs = [back_x, spine_x, spine_x + geom.spine_mm, front_x + geom.panel_width_mm]
    lines = ["// Метки реза и биговки корешка", '#let mk = 0.25pt + rgb("#000000")']
    for x in xs:
        lines.append(f"#place(top + left, dx: {x:.2f}mm, dy: 0mm)[#line(length: {mlen:.2f}mm, angle: 90deg, stroke: mk)]")
        lines.append(f"#place(top + left, dx: {x:.2f}mm, dy: {h - mlen:.2f}mm)[#line(length: {mlen:.2f}mm, angle: 90deg, stroke: mk)]")
    lines.append(f"#place(top + left, dx: 0mm, dy: {b:.2f}mm)[#line(length: {mlen:.2f}mm, stroke: mk)]")
    lines.append(f"#place(top + left, dx: {w - mlen:.2f}mm, dy: {b:.2f}mm)[#line(length: {mlen:.2f}mm, stroke: mk)]")
    lines.append(f"#place(top + left, dx: 0mm, dy: {h - b:.2f}mm)[#line(length: {mlen:.2f}mm, stroke: mk)]")
    lines.append(f"#place(top + left, dx: {w - mlen:.2f}mm, dy: {h - b:.2f}mm)[#line(length: {mlen:.2f}mm, stroke: mk)]")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Compilation orchestrator
# ---------------------------------------------------------------------------

def apply_excluded_pages_to_pdf(
    src_pdf: Path,
    dst_pdf: Path,
    excluded_1based: set[int],
) -> Tuple[int, int]:
    """Copy src_pdf to dst_pdf omitting 1-based page numbers in excluded_1based."""
    src = fitz.open(str(src_pdf))
    dst = fitz.open()
    try:
        raw_total = src.page_count
        kept = [i for i in range(raw_total) if (i + 1) not in excluded_1based]
        if not kept:
            kept = [0]
        for idx in kept:
            dst.insert_pdf(src, from_page=idx, to_page=idx)
        dst.save(str(dst_pdf))
        return raw_total, dst.page_count
    finally:
        dst.close()
        src.close()


def compile_book_and_cover(
    doc: BookDocument,
    block_settings: BlockSettings,
    cover_settings: CoverSettings,
    build_dir: Optional[Path] = None,
    extra_font_dirs: Optional[List[Path]] = None,
    compile_cover: bool = True,
    excluded_pages: Optional[set[int]] = None,
) -> BuildResult:
    """Write template.typ, book.typ, cover.typ and compile to PDFs via Python `typst`."""
    if build_dir is None:
        build_dir = Path(tempfile.mkdtemp(prefix="bookpdf_build_")).resolve()
    else:
        build_dir = Path(build_dir).resolve()
        build_dir.mkdir(parents=True, exist_ok=True)

    assets = _AssetCollector(build_dir / "assets")
    font_paths = collect_font_paths(extra_font_dirs)

    template_path = build_dir / "template.typ"
    book_typ_path = build_dir / "book.typ"
    raw_pdf_path = build_dir / "block_raw.pdf"
    block_pdf_path = build_dir / "block.pdf"

    template_path.write_text(generate_template_typ(), encoding="utf-8")
    book_typ_path.write_text(generate_book_typ(doc, block_settings, assets), encoding="utf-8")

    target_compile_path = raw_pdf_path if excluded_pages else block_pdf_path
    try:
        typst.compile(
            input=str(book_typ_path),
            output=str(target_compile_path),
            root=str(build_dir),
            font_paths=font_paths,
        )
    except Exception as exc:
        raise RuntimeError(f"Ошибка компиляции книжного блока в Typst:\n{exc}") from exc

    active_excluded: List[int] = []
    if excluded_pages:
        raw_total, _new_total = apply_excluded_pages_to_pdf(raw_pdf_path, block_pdf_path, excluded_pages)
        active_excluded = sorted(p for p in excluded_pages if 1 <= p <= raw_total)
        _, raw_chapters = _inspect_compiled_block_pdf(raw_pdf_path)
        block_pages, _ = _inspect_compiled_block_pdf(block_pdf_path)
        chapter_pages = []
        for title, orig_p in raw_chapters:
            if orig_p in excluded_pages:
                continue
            shift = sum(1 for ep in active_excluded if ep < orig_p)
            chapter_pages.append((title, max(1, orig_p - shift)))
    else:
        block_pages, chapter_pages = _inspect_compiled_block_pdf(block_pdf_path)
        raw_total = block_pages

    result = BuildResult(
        build_dir=build_dir,
        block_pdf=block_pdf_path,
        block_pages=block_pages,
        chapter_pages=chapter_pages,
        raw_block_pages=raw_total,
        excluded_pages=active_excluded,
    )

    if compile_cover:
        geom = calculate_cover_geometry(block_pages, block_settings, cover_settings)
        cover_typ_path = build_dir / "cover.typ"
        cover_pdf_path = build_dir / "cover.pdf"
        cover_typ_path.write_text(
            generate_cover_typ(doc, block_settings, cover_settings, geom, assets),
            encoding="utf-8",
        )
        try:
            typst.compile(
                input=str(cover_typ_path),
                output=str(cover_pdf_path),
                root=str(build_dir),
                font_paths=font_paths,
            )
        except Exception as exc:
            raise RuntimeError(f"Ошибка компиляции обложки в Typst:\n{exc}") from exc

        result.cover_pdf = cover_pdf_path
        result.cover_geometry = geom

    return result


def _inspect_compiled_block_pdf(pdf_path: Path) -> Tuple[int, List[Tuple[str, int]]]:
    pdf = fitz.open(str(pdf_path))
    try:
        page_count = pdf.page_count
        toc = pdf.get_toc() or []
        chapters = [(title, int(page)) for level, title, page in toc if level == 1]
        return page_count, chapters
    finally:
        pdf.close()


def create_trial_print_pdf(block_pdf_path: Path, chapter_pages: List[Tuple[str, int]], output_path: Path) -> Path:
    """Extract a 4-page trial print PDF: Title page + TOC + First chapter spread."""
    src = fitz.open(str(block_pdf_path))
    dst = fitz.open()
    try:
        total = src.page_count
        selected: List[int] = []

        if total >= 1:
            selected.append(0)
        if total >= 3:
            selected.append(2)
        elif total >= 2:
            selected.append(1)

        first_ch_idx = None
        if chapter_pages:
            p = chapter_pages[0][1] - 1
            if 0 <= p < total:
                first_ch_idx = p
        if first_ch_idx is None:
            first_ch_idx = min(4, total - 1) if total > 4 else min(2, total - 1)

        for idx in (first_ch_idx, first_ch_idx + 1):
            if 0 <= idx < total and idx not in selected:
                selected.append(idx)

        for idx in range(total):
            if len(selected) >= 4:
                break
            if idx not in selected:
                selected.append(idx)

        for pno in selected[:4]:
            dst.insert_pdf(src, from_page=pno, to_page=pno)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        dst.save(str(output_path))
        return output_path
    finally:
        dst.close()
        src.close()


def export_typst_sources(build_dir: Path, target_dir: Path) -> Path:
    """Copy generated .typ sources and assets/ into a clean user-chosen folder."""
    target_dir = Path(target_dir).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)

    for fname in ("template.typ", "book.typ", "cover.typ"):
        src = build_dir / fname
        if src.exists():
            shutil.copy2(src, target_dir / fname)

    src_assets = build_dir / "assets"
    dst_assets = target_dir / "assets"
    if src_assets.exists():
        if dst_assets.exists():
            shutil.rmtree(dst_assets)
        shutil.copytree(src_assets, dst_assets)

    return target_dir
