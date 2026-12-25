"""Unified intermediate book model and settings dataclasses for BookPDF Studio."""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import List, Optional, Union, Literal
import uuid


# ---------------------------------------------------------------------------
# Inline & Block AST nodes
# ---------------------------------------------------------------------------

@dataclass
class InlineRun:
    """A single styled span of text or an inline footnote."""
    text: str = ""
    bold: bool = False
    italic: bool = False
    strike: bool = False
    sup: bool = False
    sub: bool = False
    code: bool = False
    # If set, this run represents an inline footnote with its own rich runs
    footnote_runs: Optional[List["InlineRun"]] = None

    @property
    def is_footnote(self) -> bool:
        return self.footnote_runs is not None


@dataclass
class Paragraph:
    runs: List[InlineRun] = field(default_factory=list)
    align: Literal["justify", "left", "center", "right"] = "justify"
    no_indent: bool = False

    def plain_text(self) -> str:
        parts = []
        for r in self.runs:
            if not r.is_footnote:
                parts.append(r.text)
        return "".join(parts)


@dataclass
class Epigraph:
    paragraphs: List[Paragraph] = field(default_factory=list)
    author: str = ""


@dataclass
class Cite:
    paragraphs: List[Paragraph] = field(default_factory=list)
    author: str = ""


@dataclass
class Poem:
    title: str = ""
    stanzas: List[List[List[InlineRun]]] = field(default_factory=list)
    author: str = ""


@dataclass
class ListBlock:
    items: List[List[InlineRun]] = field(default_factory=list)
    ordered: bool = False


@dataclass
class TableBlock:
    headers: List[List[InlineRun]] = field(default_factory=list)
    rows: List[List[List[InlineRun]]] = field(default_factory=list)


@dataclass
class ImageBlock:
    path: str
    caption: str = ""
    alt: str = ""


@dataclass
class Separator:
    symbol: str = "* * *"


Block = Union[
    Paragraph,
    Epigraph,
    Cite,
    Poem,
    ListBlock,
    TableBlock,
    ImageBlock,
    Separator,
]


@dataclass
class Section:
    """A subsection (level 2 or 3) inside a Chapter."""
    title: str = ""
    level: int = 2  # 2 or 3
    blocks: List[Block] = field(default_factory=list)
    subsections: List["Section"] = field(default_factory=list)


ChapterKind = Literal["front", "chapter", "back"]


@dataclass
class Chapter:
    """Top-level structural unit (frontmatter section, chapter, or backmatter)."""
    title: str = ""
    kind: ChapterKind = "chapter"
    blocks: List[Block] = field(default_factory=list)
    subsections: List[Section] = field(default_factory=list)
    enabled: bool = True
    is_bibliography: bool = False
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])

    def total_blocks(self) -> int:
        count = len(self.blocks)
        for sec in self.subsections:
            count += _count_section_blocks(sec)
        return count

    def count_footnotes(self) -> int:
        return _count_chapter_footnotes(self)

    def count_images(self) -> int:
        return _count_chapter_images(self)


def _count_section_blocks(sec: Section) -> int:
    total = len(sec.blocks)
    for sub in sec.subsections:
        total += _count_section_blocks(sub)
    return total


def _count_runs_footnotes(runs: List[InlineRun]) -> int:
    return sum(1 for r in runs if r.is_footnote)


def _count_blocks_footnotes(blocks: List[Block]) -> int:
    total = 0
    for b in blocks:
        if isinstance(b, Paragraph):
            total += _count_runs_footnotes(b.runs)
        elif isinstance(b, (Epigraph, Cite)):
            for p in b.paragraphs:
                total += _count_runs_footnotes(p.runs)
        elif isinstance(b, Poem):
            for st in b.stanzas:
                for line in st:
                    total += _count_runs_footnotes(line)
        elif isinstance(b, ListBlock):
            for item in b.items:
                total += _count_runs_footnotes(item)
        elif isinstance(b, TableBlock):
            for cell in b.headers:
                total += _count_runs_footnotes(cell)
            for row in b.rows:
                for cell in row:
                    total += _count_runs_footnotes(cell)
    return total


def _count_chapter_footnotes(ch: Chapter) -> int:
    total = _count_blocks_footnotes(ch.blocks)

    def walk(sec: Section) -> int:
        s = _count_blocks_footnotes(sec.blocks)
        for sub in sec.subsections:
            s += walk(sub)
        return s

    for sec in ch.subsections:
        total += walk(sec)
    return total


def _count_chapter_images(ch: Chapter) -> int:
    total = sum(1 for b in ch.blocks if isinstance(b, ImageBlock))

    def walk(sec: Section) -> int:
        s = sum(1 for b in sec.blocks if isinstance(b, ImageBlock))
        for sub in sec.subsections:
            s += walk(sub)
        return s

    for sec in ch.subsections:
        total += walk(sec)
    return total


# ---------------------------------------------------------------------------
# Book metadata and root document
# ---------------------------------------------------------------------------

@dataclass
class BookMeta:
    title: str = "Без названия"
    subtitle: str = ""
    author: str = ""
    translator: str = ""
    publisher: str = ""
    city: str = ""
    year: str = ""
    isbn: str = ""
    udc: str = ""
    bbk: str = ""
    annotation: str = ""
    copyright_text: str = ""
    cover_image_path: str = ""  # Extracted cover image (never duplicated into block)


@dataclass
class BookDocument:
    meta: BookMeta = field(default_factory=BookMeta)
    chapters: List[Chapter] = field(default_factory=list)
    source_path: str = ""
    source_format: str = ""
    warnings: List[str] = field(default_factory=list)
    assets_dir: str = ""

    @property
    def enabled_chapters(self) -> List[Chapter]:
        return [c for c in self.chapters if c.enabled]

    def total_footnotes(self) -> int:
        return sum(c.count_footnotes() for c in self.chapters)

    def total_images(self) -> int:
        return sum(c.count_images() for c in self.chapters)

    def total_paragraphs(self) -> int:
        return sum(c.total_blocks() for c in self.chapters)


# ---------------------------------------------------------------------------
# Block & Cover layout settings
# ---------------------------------------------------------------------------

PAPER_PRESETS = {
    "A5": ("A5 (148×210 мм) — книжный стандарт", 148.0, 210.0),
    "145x205": ("145×205 мм — классическая книга", 145.0, 205.0),
    "B5": ("B5 (170×240 мм) — нон-фикшн / учебник", 170.0, 240.0),
    "A4": ("A4 (210×297 мм) — крупный формат", 210.0, 297.0),
    "115x180": ("115×180 мм — покетбук (карманная)", 115.0, 180.0),
    "custom": ("Свой размер (мм)", 148.0, 210.0),
}

BINDING_MARGIN_PRESETS = {
    "kbs": ("Термоклей / КБС", 21.0, 14.0, 18.0, 18.0),
    "hardcover": ("Твёрдый переплёт / ниткошвейка (7БЦ)", 20.0, 14.0, 18.0, 18.0),
    "spiral": ("Пружина", 18.0, 14.0, 18.0, 18.0),
    "home": ("Домашняя печать / скоба", 16.0, 14.0, 18.0, 18.0),
}

PAPER_THICKNESS_PRESETS = {
    "offset_80": ("Офсет 80 г/м² (~0.105 мм/лист)", 0.105),
    "bulky_80": ("Пухлая книжная 80 г/м² (~0.135 мм/лист)", 0.135),
    "offset_90": ("Офсет 90 г/м² (~0.115 мм/лист)", 0.115),
    "bulky_65": ("Газетная/пухлая 65 г/м² (~0.120 мм/лист)", 0.120),
    "custom": ("Своя толщина листа (мм)", 0.105),
}

DEFAULT_FONT_FALLBACK = [
    "Literata",
    "PT Serif",
    "EB Garamond",
    "Lora",
    "Georgia",
    "Liberation Serif",
    "Times New Roman",
]


CHAPTER_STYLES = {
    "editorial": "Эталон из гайда (ГЛАВА N + короткая линия слева)",
    "classic": "Классика с линейкой (по центру)",
    "dropcap": "Классика с буквицей (крупная заглавная буква)",
    "minimal": "Современный минимализм (линия во всю ширину)",
}


@dataclass
class BlockSettings:
    paper_preset: str = "A5"
    page_width_mm: float = 148.0
    page_height_mm: float = 210.0

    binding_preset: str = "kbs"
    margin_inside_mm: float = 20.0
    margin_outside_mm: float = 14.0
    margin_top_mm: float = 18.0
    margin_bottom_mm: float = 18.0

    font_family: str = "Literata"
    font_size_pt: float = 9.2
    line_leading_em: float = 0.62  # Exact gold-standard A5 leading & spacing
    first_line_indent_cm: float = 0.65
    chapter_style: str = "editorial"  # editorial | classic | dropcap | minimal

    start_chapters_odd: bool = True
    toc_depth: int = 2  # 0 = no TOC, 1 = chapters only, 2 = chapters + subsections
    show_running_headers: bool = True
    page_number_position: Literal["outer", "center"] = "outer"

    include_images: bool = True
    russian_typography: bool = True
    smart_quotes: bool = True
    clean_artifacts: bool = True
    auto_columns_lists: bool = False
    pad_multiple: int = 4  # 0, 2, 4, 16
    pure_black_print: bool = True  # Use pure K for print shops

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "BlockSettings":
        valid = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**valid)


COVER_PALETTES = {
    "plum_terracotta": {
        "name": "Эталон: глубокий сливовый и терракот",
        "bg": "#2B1D38",
        "accent": "#C97343",
        "text": "#F6F0E6",
    },
    "navy_gold": {
        "name": "Классика: глубокий синий и золото",
        "bg": "#14213D",
        "accent": "#D4AF37",
        "text": "#F8F5EE",
    },
    "burgundy_cream": {
        "name": "Бордовый велюр и крем",
        "bg": "#4A1525",
        "accent": "#E6C79C",
        "text": "#FDF8F2",
    },
    "emerald_ivory": {
        "name": "Изумруд и слоновая кость",
        "bg": "#123524",
        "accent": "#D8C3A5",
        "text": "#F6F4EF",
    },
    "craft_minimal": {
        "name": "Светлый крафт и тёмный графит",
        "bg": "#F2E9DC",
        "accent": "#8C4A2F",
        "text": "#231F20",
    },
    "graphite_modern": {
        "name": "Современный графит и терракота",
        "bg": "#22252A",
        "accent": "#E07A5F",
        "text": "#F4F4F4",
    },
}


@dataclass
class CoverSettings:
    binding_type: Literal["soft_kbs", "spiral", "hardcover_7bc"] = "soft_kbs"
    paper_preset: str = "offset_80"
    sheet_thickness_mm: float = 0.105
    manual_spine_mm: Optional[float] = None  # Overrides auto calculation if set (>0)

    bleed_mm: float = 3.0
    # 7БЦ hardcover extras
    hardcover_overhang_mm: float = 3.0  # Канты крышки
    hardcover_hinge_mm: float = 7.0     # Расстав (шарнир)
    hardcover_turn_in_mm: float = 17.0  # Загиб под крышку (клапаны 15-20 мм)
    crop_marks: bool = False

    front_mode: Literal["vector", "image"] = "vector"
    image_path: str = ""
    image_has_text: bool = False
    scrim_opacity: float = 0.50  # 0.0 .. 0.85

    palette_id: str = "plum_terracotta"
    bg_color_hex: str = "#2B1D38"
    accent_color_hex: str = "#C97343"
    text_color_hex: str = "#F6F0E6"

    back_annotation: str = ""
    back_quote: str = ""
    back_bullets: str = ""
    show_isbn: bool = True
    spine_direction: Literal["-90", "+90"] = "-90"  # -90° = Russian standard bottom-to-top

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "CoverSettings":
        valid = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**valid)
