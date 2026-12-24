"""Typst template, book block, cover spread, and trial-print PDF compiler."""

from __future__ import annotations

import os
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
    deduplicate_bibliography_lines,
    escape_content,
    escape_str,
    is_artifact_line,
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
# Template generation (template.typ)
# ---------------------------------------------------------------------------

def generate_template_typ() -> str:
    """Return the reusable bookstore-grade Typst template (`template.typ`).

    IMPORTANT: All `#show` rules are declared strictly INSIDE `#let book(...) = { ... }`
    so Typst applies them when imported by `book.typ`.
    """
    return r'''// BookPDF Studio — типографский шаблон книжной вёрстки (Typst)

#let recto-break(start-odd: true) = {
  if start-odd {
    [#metadata(none) <recto-end>]
    pagebreak(weak: true, to: "odd")
  } else {
    pagebreak(weak: true)
  }
}

#let ch-num-state = state("book-ch-num", 0)
#let ch-is-front = state("book-ch-front", false)

#let chapter(title, start-odd: true, body) = {
  recto-break(start-odd: start-odd)
  ch-is-front.update(false)
  ch-num-state.update(n => n + 1)
  heading(level: 1, title)
  body
}

#let frontsec(title, start-odd: true, body) = {
  recto-break(start-odd: start-odd)
  ch-is-front.update(true)
  heading(level: 1, title)
  body
}

#let dropcap-para(lead, rest) = {
  par(first-line-indent: 0pt)[#box(inset: (right: 1.5pt))[#text(size: 2.35em, weight: "bold")[#lead]]#rest]
}

#let epigraph(author: "", body) = {
  v(0.35em)
  align(right)[
    #block(width: 72%, breakable: false)[
      #set align(left)
      #set par(first-line-indent: 0pt, justify: false, leading: 0.62em)
      #set text(size: 0.9em, style: "italic")
      #body
      #if author != "" [
        #v(0.35em)
        #align(right)[#text(style: "normal", weight: "medium")[#author]]
      ]
    ]
  ]
  v(0.95em)
}

#let book-cite(author: "", body) = {
  v(0.45em)
  pad(left: 1.0em, right: 0.5em)[
    #block(
      stroke: (left: 1pt + luma(140)),
      inset: (left: 0.8em, top: 0.2em, bottom: 0.2em),
      breakable: true,
    )[
      #set par(first-line-indent: 0pt, leading: 0.64em)
      #set text(size: 0.93em)
      #body
      #if author != "" [
        #v(0.3em)
        #align(right)[#text(size: 0.9em, style: "italic")[— #author]]
      ]
    ]
  ]
  v(0.55em)
}

#let poem(title: "", author: "", body) = {
  v(0.55em)
  pad(left: 1.8em, right: 0.8em)[
    #block(breakable: true)[
      #set par(first-line-indent: 0pt, justify: false, leading: 0.62em)
      #if title != "" [
        #text(weight: "bold", size: 0.96em)[#title]
        #v(0.35em)
      ]
      #body
      #if author != "" [
        #v(0.35em)
        #align(right)[#text(style: "italic", size: 0.9em)[#author]]
      ]
    ]
  ]
  v(0.65em)
}

#let scene-sep(sym: "* * *") = {
  v(0.85em, weak: true)
  align(center)[#text(tracking: 0.25em, size: 0.95em)[#sym]]
  v(0.85em, weak: true)
}

#let book-image(path, caption: "", max-height: 110mm) = {
  v(0.65em, weak: true)
  align(center)[
    #block(breakable: false)[
      #image(path, width: 92%, height: max-height, fit: "contain")
      #if caption != "" [
        #v(0.35em)
        #block(sticky: true)[
          #text(size: 0.85em, style: "italic", fill: luma(60))[#caption]
        ]
      ]
    ]
  ]
  v(0.75em, weak: true)
}

#let bib-section(body) = {
  set par(
    justify: false,
    first-line-indent: 0pt,
    hanging-indent: 0.6cm,
    leading: 0.62em,
    spacing: 0.45em,
  )
  set text(size: 0.92em)
  body
}

#let notes-page() = {
  set par(first-line-indent: 0pt, spacing: 0pt)
  set block(spacing: 0pt)
  v(0.5cm)
  align(center)[
    #text(size: 10.5pt, weight: "semibold", tracking: 0.1em, fill: luma(60))[ДЛЯ ЗАМЕТОК]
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
  margin-inside: 21mm,
  margin-outside: 14mm,
  margin-top: 18mm,
  margin-bottom: 18mm,
  body-font: ("PT Serif", "EB Garamond", "Georgia", "Liberation Serif"),
  font-size: 10pt,
  line-leading: 0.72em,
  first-line-indent: 0.65cm,
  chapter-style: "classic",
  toc-depth: 1,
  show-headers: true,
  page-num-pos: "outer",
  text-fill: luma(0),
  body,
) = {
  set document(
    title: title,
    author: if author != "" { (author,) } else { () },
  )

  set text(
    font: body-font,
    size: font-size,
    lang: "ru",
    region: "RU",
    hyphenate: true,
    fill: text-fill,
  )

  set par(
    justify: true,
    first-line-indent: first-line-indent,
    leading: line-leading,
    spacing: 0.52em,
  )

  // Footnote typography
  set footnote.entry(
    separator: line(length: 32%, stroke: 0.45pt + luma(110)),
    indent: 0.6em,
    gap: 0.4em,
  )
  show footnote.entry: set text(size: 0.83em)
  show footnote.entry: set par(leading: 0.58em, justify: true)

  // All heading #show rules strictly INSIDE #let book(...)
  show heading: set block(sticky: true)

  show heading.where(level: 1): it => {
    set par(first-line-indent: 0pt, justify: false)
    if chapter-style == "minimal" {
      v(1.25cm, weak: false)
      block(sticky: true, width: 100%)[
        #text(size: 1.48em, weight: "bold", tracking: 0.01em)[#it.body]
        #v(0.35em)
        #line(length: 100%, stroke: 0.45pt + luma(170))
      ]
      v(0.75cm, weak: false)
    } else if chapter-style == "magazine" {
      v(1.15cm, weak: false)
      block(sticky: true, width: 100%)[
        #context {
          let is-fr = ch-is-front.get()
          let num = ch-num-state.get()
          if not is-fr and num > 0 [
            #let num-str = if num < 10 { "0" + str(num) } else { str(num) }
            #text(size: 0.78em, weight: "semibold", tracking: 0.16em, fill: luma(95))[#("ГЛАВА " + num-str)]
            #v(0.25em)
          ]
        }
        #text(size: 1.52em, weight: "bold", tracking: 0.01em)[#it.body]
        #v(0.45em)
        #line(length: 2.0cm, stroke: 1.5pt + luma(45))
      ]
      v(0.8cm, weak: false)
    } else {
      v(1.6cm, weak: false)
      align(center)[
        #block(sticky: true)[
          #text(size: 1.42em, weight: "bold", tracking: 0.02em)[#it.body]
          #v(0.45em)
          #line(length: 2.2cm, stroke: 0.55pt + luma(130))
        ]
      ]
      v(0.9cm, weak: false)
    }
  }

  show heading.where(level: 2): it => {
    set par(first-line-indent: 0pt, justify: false)
    v(1.15em, weak: true)
    block(sticky: true)[
      #text(size: 1.15em, weight: "bold")[#it.body]
    ]
    v(0.55em, weak: true)
  }

  show heading.where(level: 3): it => {
    set par(first-line-indent: 0pt, justify: false)
    v(0.85em, weak: true)
    block(sticky: true)[
      #text(size: 1.02em, weight: "semibold", style: "italic")[#it.body]
    ]
    v(0.4em, weak: true)
  }

  // Table styling
  set table(
    stroke: 0.45pt + luma(150),
    inset: (x: 6pt, y: 4.5pt),
  )
  show table: set text(size: 0.9em)
  show table: set par(first-line-indent: 0pt, justify: false)

  // List styling
  set list(indent: 0.8em, body-indent: 0.5em, marker: [—])
  set enum(indent: 0.8em, body-indent: 0.5em)

  // Outline styling
  show outline.entry.where(level: 1): it => {
    v(0.35em, weak: true)
    link(
      it.element.location(),
      it.indented(it.prefix(), [
        #text(weight: "medium")[#it.body()]
        #box(width: 1fr, repeat([.], gap: 0.35em))
        #text(weight: "medium")[#it.page()]
      ]),
    )
  }

  show outline.entry.where(level: 2): it => {
    link(
      it.element.location(),
      it.indented(it.prefix(), [
        #text(size: 0.92em, fill: luma(50))[#it.body()]
        #box(width: 1fr, repeat([.], gap: 0.35em))
        #text(size: 0.92em, fill: luma(50))[#it.page()]
      ]),
    )
  }

  let even-header-label = if author != "" { author + ". " + title } else { title }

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
    header-ascent: 26%,
    footer-descent: 30%,
    header: context {
      if not show-headers { return none }
      let p = here().page()
      if p <= 2 { return none }

      // Blank verso page before odd-starting chapter: 100% clean
      let is-blank-verso = calc.even(p) and query(<recto-end>).any(m => m.location().page() == p - 1)
      if is-blank-verso { return none }

      // Hide on TOC pages
      let toc-s = query(<toc-start>)
      let toc-e = query(<toc-end>)
      if toc-s.len() > 0 and toc-e.len() > 0 {
        if p >= toc-s.first().location().page() and p <= toc-e.last().location().page() {
          return none
        }
      }

      // Hide on Notes pages
      let notes-m = query(<notes-start>)
      if notes-m.len() > 0 and p >= notes-m.first().location().page() {
        return none
      }

      // Hide on first page of any chapter (level 1 heading)
      let starts-chapter = query(heading.where(level: 1)).any(h => h.location().page() == p)
      if starts-chapter { return none }

      set text(size: 0.78em, style: "italic", fill: luma(85))
      if calc.even(p) {
        block(width: 100%)[
          #align(left)[#even-header-label]
          #v(-0.55em)
          #line(length: 100%, stroke: 0.3pt + luma(180))
        ]
      } else {
        let prev-chapters = query(heading.where(level: 1)).filter(h => h.location().page() <= p)
        let cur-title = if prev-chapters.len() > 0 { prev-chapters.last().body } else { title }
        block(width: 100%)[
          #align(right)[#cur-title]
          #v(-0.55em)
          #line(length: 100%, stroke: 0.3pt + luma(180))
        ]
      }
    },
    footer: context {
      let p = here().page()
      if p <= 2 { return none }

      let is-blank-verso = calc.even(p) and query(<recto-end>).any(m => m.location().page() == p - 1)
      if is-blank-verso { return none }

      set text(size: 0.85em, fill: luma(50))
      let p-align = if page-num-pos == "center" {
        center
      } else if calc.even(p) {
        left
      } else {
        right
      }
      align(p-align)[#str(p)]
    },
  )

  // =========================================================================
  // Page 1: Title page (Титульный лист)
  // =========================================================================
  {
    set par(first-line-indent: 0pt, justify: false)
    v(1.4cm)
    if author != "" [
      #align(center)[
        #text(size: 1.25em, tracking: 0.08em, weight: "regular")[#upper(author)]
      ]
    ]
    v(1fr)
    align(center)[
      #text(size: 2.15em, weight: "bold", tracking: 0.02em)[#title]
      #if subtitle != "" [
        #v(0.55em)
        #text(size: 1.12em, style: "italic", fill: luma(55))[#subtitle]
      ]
      #v(0.95em)
      #line(length: 3.2cm, stroke: 0.7pt + luma(110))
      #if translator != "" [
        #v(0.85em)
        #text(size: 0.92em, fill: luma(70))[Перевод: #translator]
      ]
    ]
    v(1.4fr)
    align(center)[
      #text(size: 0.92em, fill: luma(50))[
        #if publisher != "" [
          #publisher
          #linebreak()
        ]
        #if city != "" and year != "" [
          #(city + ", " + year)
        ] else if city != "" [
          #city
        ] else if year != "" [
          #year
        ]
      ]
    ]
    v(0.6cm)
  }

  // =========================================================================
  // Page 2: Title Verso (Оборот титула)
  // =========================================================================
  pagebreak()
  {
    set par(first-line-indent: 0pt, justify: false, leading: 0.62em)
    set text(size: 0.82em, fill: luma(35))

    if udc != "" or bbk != "" [
      #block[
        #if udc != "" [УДК #udc #linebreak()]
        #if bbk != "" [ББК #bbk]
      ]
      #v(0.8em)
    ]

    block[
      #if author != "" [
        #text(weight: "bold")[#author]
        #linebreak()
      ]
      #text(weight: "semibold")[#title]#if subtitle != "" [ — #subtitle]#if translator != "" [ \/ пер. #translator]#if city != "" or publisher != "" or year != "" {
        let pub-parts = ()
        if city != "" { pub-parts.push(city) }
        if publisher != "" { pub-parts.push(publisher) }
        if year != "" { pub-parts.push(year) }
        ". — " + pub-parts.join(", ") + "."
      }
    ]

    if annotation != "" [
      #v(1.1em)
      #pad(left: 0.6cm, right: 0.4cm)[
        #set par(justify: true, leading: 0.6em)
        #annotation
      ]
    ]

    v(1fr)
    if isbn != "" [
      #text(weight: "semibold")[ISBN #isbn]
      #v(0.45em)
    ]
    if copyright-text != "" [
      #copyright-text
    ] else if author != "" or year != "" [
      #let c-parts = ()
      #if author != "" { c-parts.push(author) }
      #if year != "" { c-parts.push(year) }
      © #c-parts.join(", ")
    ]
  }

  // =========================================================================
  // Page 3+: Automatic Table of Contents (Содержание)
  // =========================================================================
  if toc-depth > 0 {
    pagebreak()
    [#metadata(none) <toc-start>]
    {
      set par(first-line-indent: 0pt, justify: false)
      v(1.0cm)
      align(center)[
        #text(size: 1.38em, weight: "bold", tracking: 0.03em)[Содержание]
        #v(0.4em)
        #line(length: 2.2cm, stroke: 0.55pt + luma(130))
      ]
      v(0.8cm)
      outline(
        title: none,
        depth: toc-depth,
        indent: 1.2em,
      )
    }
    [#metadata(none) <toc-end>]
  }

  // =========================================================================
  // Main book body
  // =========================================================================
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
            # Convert WebP to PNG via Pillow so Typst never chokes on uncommon formats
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

        # Preserve explicit linebreaks inside a run
        if "\n" in r.text:
            segs = r.text.split("\n")
            rendered = " \\\n".join(
                _render_text_node(seg, settings, is_line_start=(idx == 0 and s_i == 0))
                for s_i, seg in enumerate(segs)
            )
        else:
            rendered = _render_text_node(r.text, settings, is_line_start=(idx == 0))

        # Wrap with explicit function calls (#emph[...], #strong[...]) for safe nesting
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
            return f"#align(center)[#block(sticky: true)[{content}]]\n"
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
        lines = []
        for idx, item_runs in enumerate(block.items, start=1):
            item_s = _render_runs(item_runs, settings).strip()
            if not item_s:
                continue
            if block.ordered:
                lines.append(f"+ {item_s}")
            else:
                lines.append(f"- {item_s}")
        if not lines:
            return ""
        list_body = "\n".join(lines)
        if cols > 1:
            return f"#columns({cols}, gutter: 1.2em)[\n{list_body}\n]\n"
        return list_body + "\n"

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
        return f'#scene-sep(sym: "{escape_str(block.symbol or "* * *")}")\n'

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


def _render_chapter(ch: Chapter, settings: BlockSettings, assets: _AssetCollector) -> str:
    title_rendered = _render_text_node(ch.title.strip() or "Глава", settings, is_line_start=True)
    fn_name = "frontsec" if ch.kind in ("front", "back") else "chapter"
    start_odd_str = "true" if settings.start_chapters_odd else "false"

    blocks_to_render = ch.blocks
    if ch.is_bibliography and settings.clean_artifacts:
        # Deduplicate identical bibliographic entries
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

    return f"#{fn_name}([{title_rendered}], start-odd: {start_odd_str})[\n{inner}\n]\n"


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
  chapter-style: "{escape_str(settings.chapter_style or 'classic')}",
  toc-depth: {int(settings.toc_depth)},
  show-headers: {"true" if settings.show_running_headers else "false"},
  page-num-pos: "{escape_str(settings.page_number_position)}",
  text-fill: {text_fill},
)
'''

    chapters_typ = []
    for ch in doc.enabled_chapters:
        chapters_typ.append(_render_chapter(ch, settings, assets))

    pad_typ = f"\n#pad-notes(mult: {int(settings.pad_multiple)})\n" if settings.pad_multiple > 1 else ""
    return header + "\n" + "\n".join(chapters_typ) + pad_typ


# ---------------------------------------------------------------------------
# Cover generation (cover.typ)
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

    title_esc = escape_str(m.title.strip() or "Без названия")
    subtitle_esc = escape_str(m.subtitle.strip())
    author_esc = escape_str(m.author.strip())
    publisher_esc = escape_str(m.publisher.strip())
    year_esc = escape_str(m.year.strip())
    isbn_esc = escape_str(m.isbn.strip())

    bg = escape_str(cover_settings.bg_color_hex or "#14213D")
    accent = escape_str(cover_settings.accent_color_hex or "#D4AF37")
    fg = escape_str(cover_settings.text_color_hex or "#F8F5EE")

    # Register cover image if in image mode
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
    scrim_pct = int(round(max(0.0, min(0.85, cover_settings.scrim_opacity)) * 100))

    # Build reusable front & back panel Typst functions
    common_header = f'''// BookPDF Studio — макет обложки для типографии ({geom.formula_text})
#set document(title: "{title_esc} — Обложка")
#set text(font: {font_tuple}, lang: "ru", region: "RU", fill: rgb("{fg}"))

#let bg-color = rgb("{bg}")
#let accent-color = rgb("{accent}")
#let fg-color = rgb("{fg}")

#let front-panel(pw, ph, ext-right: 0mm, ext-tb: 0mm) = {{
  box(width: pw, height: ph)[
    #if "{escape_str(front_img_rel)}" != "" [
      #place(top + left, dx: 0mm, dy: -ext-tb)[
        #image("{escape_str(front_img_rel)}", width: pw + ext-right, height: ph + 2 * ext-tb, fit: "cover")
      ]
      #if {"false" if cover_settings.image_has_text else "true"} and {scrim_pct} > 0 [
        #place(top + left, dx: 0mm, dy: -ext-tb)[
          #rect(width: pw + ext-right, height: ph + 2 * ext-tb, fill: rgb(0, 0, 0, {scrim_pct}%), stroke: none)
        ]
      ]
    ] else [
      // Vector bookstore cover frame
      #place(center + horizon)[
        #rect(
          width: pw - 16mm,
          height: ph - 16mm,
          stroke: 0.75pt + accent-color,
          fill: none,
        )
      ]
      #place(center + horizon)[
        #rect(
          width: pw - 20mm,
          height: ph - 20mm,
          stroke: 0.3pt + accent-color,
          fill: none,
        )
      ]
    ]

    #if {"false" if (front_img_rel and cover_settings.image_has_text) else "true"} [
      #pad(x: 15mm, y: 18mm)[
        #set par(first-line-indent: 0pt, justify: false)
        #align(center)[
          #if "{author_esc}" != "" [
            #text(size: 11.5pt, tracking: 0.12em, fill: accent-color)[#upper("{author_esc}")]
          ]
          #v(1fr)
          #text(size: 24pt, weight: "bold", fill: fg-color, tracking: 0.02em)[{escape_content(m.title.strip() or "Без названия")}]
          #if "{subtitle_esc}" != "" [
            #v(0.5em)
            #text(size: 11pt, style: "italic", fill: fg-color)[{escape_content(m.subtitle.strip())}]
          ]
          #v(0.9em)
          #line(length: 34mm, stroke: 0.9pt + accent-color)
          #v(1.3fr)
          #if "{publisher_esc}" != "" or "{year_esc}" != "" [
            #text(size: 9pt, tracking: 0.06em, fill: accent-color)[
              #let p-str = if "{publisher_esc}" != "" and "{year_esc}" != "" {{ "{publisher_esc} • {year_esc}" }} else if "{publisher_esc}" != "" {{ "{publisher_esc}" }} else {{ "{year_esc}" }}
              #p-str
            ]
          ]
        ]
      ]
    ]
  ]
}}

#let back-panel(pw, ph) = {{
  box(width: pw, height: ph)[
    #pad(x: 15mm, y: 17mm)[
      #set par(first-line-indent: 0pt, justify: true, leading: 0.65em)
      #if "{escape_str(back_quote)}" != "" [
        #block(
          stroke: (left: 1.5pt + accent-color),
          inset: (left: 7pt, y: 2pt),
        )[
          #text(size: 9.5pt, style: "italic", fill: accent-color)[{back_quote_typ}]
        ]
        #v(0.8em)
      ]
      #if "{escape_str(back_ann)}" != "" [
        #text(size: 9.2pt, fill: fg-color)[
          {back_ann_typ}
        ]
        #v(0.8em)
      ]
      #if {len(bullets_lines)} > 0 [
        #set list(marker: text(fill: accent-color)[•], indent: 0.3em)
        #text(size: 8.8pt, fill: fg-color)[
{bullets_typ}
        ]
      ]
      #v(1fr)
      #if {"true" if cover_settings.show_isbn else "false"} and "{isbn_esc}" != "" [
        #align(right)[
          #box(
            fill: rgb("#FFFFFF"),
            inset: (x: 8pt, y: 5pt),
            radius: 1.5pt,
          )[
            #text(size: 8.5pt, weight: "bold", fill: rgb("#111111"))[ISBN {isbn_esc}]
          ]
        ]
      ]
    ]
  ]
}}
'''

    if geom.binding_type == "spiral":
        bleed = geom.bleed_or_turn_in_mm
        pw = geom.panel_width_mm
        ph = geom.panel_height_mm
        marks = _crop_marks_typst_single(geom) if cover_settings.crop_marks else ""
        return common_header + f'''
#set page(
  width: {geom.total_width_mm:.2f}mm,
  height: {geom.total_height_mm:.2f}mm,
  margin: 0mm,
  fill: bg-color,
)

// Страница 1: Лицевая обложка (пружина)
#place(top + left, dx: {bleed:.2f}mm, dy: {bleed:.2f}mm)[
  #front-panel({pw:.2f}mm, {ph:.2f}mm, ext-right: {bleed:.2f}mm, ext-tb: {bleed:.2f}mm)
]
{marks}

#pagebreak()

// Страница 2: Задняя обложка (пружина)
#place(top + left, dx: {bleed:.2f}mm, dy: {bleed:.2f}mm)[
  #back-panel({pw:.2f}mm, {ph:.2f}mm)
]
{marks}
'''

    # Spread cover: soft_kbs or hardcover_7bc
    bleed = geom.bleed_or_turn_in_mm
    pw = geom.panel_width_mm
    ph = geom.panel_height_mm
    hinge = geom.hinge_mm
    spine = geom.spine_mm

    back_x = bleed
    spine_x = bleed + pw + hinge
    front_x = spine_x + spine + hinge

    spine_font_pt = max(6.5, min(11.0, (spine - 2.4) * 1.65)) if spine >= 5.0 else 0.0
    spine_label = (
        f"{m.author.strip()}  •  {m.title.strip()}"
        if m.author.strip()
        else (m.title.strip() or "Без названия")
    )

    spine_block = ""
    if spine >= 5.0:
        spine_block = f'''
// Корешок ({spine:.2f} мм)
#place(top + left, dx: {spine_x:.2f}mm, dy: {bleed:.2f}mm)[
  #box(width: {spine:.2f}mm, height: {ph:.2f}mm)[
    #align(center + horizon)[
      #rotate({spine_angle}, reflow: true)[
        #box(width: {max(30.0, ph - 26.0):.2f}mm)[
          #align(center)[
            #text(size: {spine_font_pt:.2f}pt, weight: "semibold", fill: fg-color, tracking: 0.04em)[{escape_content(spine_label)}]
          ]
        ]
      ]
    ]
  ]
]
'''

    marks = _crop_marks_typst_spread(geom, back_x, spine_x, front_x) if cover_settings.crop_marks else ""

    return common_header + f'''
#set page(
  width: {geom.total_width_mm:.2f}mm,
  height: {geom.total_height_mm:.2f}mm,
  margin: 0mm,
  fill: bg-color,
)

// Задняя сторонка
#place(top + left, dx: {back_x:.2f}mm, dy: {bleed:.2f}mm)[
  #back-panel({pw:.2f}mm, {ph:.2f}mm)
]

{spine_block}

// Лицевая сторонка
#place(top + left, dx: {front_x:.2f}mm, dy: {bleed:.2f}mm)[
  #front-panel({pw:.2f}mm, {ph:.2f}mm, ext-right: {bleed:.2f}mm, ext-tb: {bleed:.2f}mm)
]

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
    """Copy src_pdf to dst_pdf omitting 1-based page numbers in excluded_1based.

    Returns (raw_page_count, new_page_count). Never removes all pages.
    """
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

    # 1. Write template.typ and book.typ
    template_path = build_dir / "template.typ"
    book_typ_path = build_dir / "book.typ"
    raw_pdf_path = build_dir / "block_raw.pdf"
    block_pdf_path = build_dir / "block.pdf"

    template_path.write_text(generate_template_typ(), encoding="utf-8")
    book_typ_path.write_text(generate_book_typ(doc, block_settings, assets), encoding="utf-8")

    # 2. Compile block_raw.pdf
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

    # 3. Optionally exclude specific pages & inspect final page count / bookmarks
    active_excluded: List[int] = []
    if excluded_pages:
        raw_total, _new_total = apply_excluded_pages_to_pdf(raw_pdf_path, block_pdf_path, excluded_pages)
        active_excluded = sorted(p for p in excluded_pages if 1 <= p <= raw_total)
        # Re-read chapter TOC from raw PDF and remap page indices after exclusions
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

    # 4. Generate & compile cover.typ with exact compiled page count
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

        # Page 1: Title page (0-indexed: 0)
        if total >= 1:
            selected.append(0)
        # Page 3: TOC (0-indexed: 2) if exists, else page 2
        if total >= 3:
            selected.append(2)
        elif total >= 2:
            selected.append(1)

        # First chapter start + next page (2-page spread)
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

        # Fill up to 4 pages if fewer were picked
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
