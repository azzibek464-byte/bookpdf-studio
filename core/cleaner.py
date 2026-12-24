"""Automatic detector and cleaner for e-book library ads, watermarks, and promo junk."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Tuple

from core.model import BookDocument, Chapter, Paragraph, Section

# Known Russian/CIS e-library promo phrases & site footprints
_AD_PATTERNS = [
    re.compile(r"спасибо,?\s+что\s+скачали\s+книгу", re.I),
    re.compile(r"скачан[оа]\s+(?:с|на|из|в)\s+(?:сайт|библиотек|портал)", re.I),
    re.compile(r"бесплатн(?:ая|ой)\s+электронн(?:ая|ой)\s+библиотек", re.I),
    re.compile(r"электронн(?:ая|ой)\s+библиотек[аеиу]\s+[«\"']?(?:royallib|litmir|flibusta|loveread|libking|aldebaran|litres)", re.I),
    re.compile(r"\b(?:royallib\.(?:com|ru|org)|litmir\.(?:me|co|info|club)|flibusta\.(?:is|net|site|club)|loveread\.(?:ec|me|ws)|litres\.ru|knigavuhe|readli\.net|e-reading\.(?:club|mob)|aldebaran\.ru|bookscafe\.net|fb2\.top|coollib\.(?:net|cc|xyz)|mybook\.ru)\b", re.I),
    re.compile(r"эта\s+же\s+книга\s+в\s+других\s+форматах", re.I),
    re.compile(r"все\s+книги\s+автора\s*:", re.I),
    re.compile(r"приятного\s+(?:вам\s+)?чтения!?\s*$", re.I),
    re.compile(r"книга\s+предоставлена\s+(?:сайтом|библиотекой|проектом)", re.I),
    re.compile(r"подписывайтесь\s+на\s+наш\s+(?:telegram|телеграм|канал)", re.I),
    re.compile(r"приобрести\s+полную\s+версию\s+книги", re.I),
    re.compile(r"ознакомительный\s+фрагмент\s+предоставлен", re.I),
]

_AD_CHAPTER_TITLE_RE = re.compile(
    r"^(?:от\s+библиотеки|информация\s+о\s+файле|о\s+файле|скачано\s+с|реклама|литрес|royallib|flibusta)\b",
    re.I,
)


@dataclass
class CleanReport:
    removed_paragraphs: int = 0
    disabled_chapters: int = 0
    examples: List[str] = None

    def __post_init__(self):
        if self.examples is None:
            self.examples = []

    @property
    def total_cleaned(self) -> int:
        return self.removed_paragraphs + self.disabled_chapters


def is_library_ad_text(text: str) -> bool:
    """Return True if a short/medium paragraph matches known e-library promo/watermark junk."""
    s = text.strip()
    if not s or len(s) > 420:
        return False
    return any(p.search(s) for p in _AD_PATTERNS)


def _clean_blocks_list(blocks: list, report: CleanReport) -> list:
    kept = []
    for b in blocks:
        if isinstance(b, Paragraph):
            txt = b.plain_text().strip()
            if is_library_ad_text(txt):
                report.removed_paragraphs += 1
                if len(report.examples) < 5:
                    short = txt if len(txt) <= 80 else txt[:77] + "…"
                    report.examples.append(short)
                continue
        kept.append(b)
    return kept


def _clean_section(sec: Section, report: CleanReport):
    sec.blocks = _clean_blocks_list(sec.blocks, report)
    for sub in sec.subsections:
        _clean_section(sub, report)


def clean_library_ads(doc: BookDocument) -> CleanReport:
    """Scan BookDocument and remove e-library ad paragraphs & disable pure ad chapters."""
    report = CleanReport()

    for ch in doc.chapters:
        if not ch.enabled:
            continue

        # Check if chapter title itself is a pure library promo section
        if _AD_CHAPTER_TITLE_RE.match(ch.title.strip()):
            ch.enabled = False
            report.disabled_chapters += 1
            if len(report.examples) < 5:
                report.examples.append(f"Раздел «{ch.title}»")
            continue

        before_total = ch.total_blocks()
        ch.blocks = _clean_blocks_list(ch.blocks, report)
        for sec in ch.subsections:
            _clean_section(sec, report)

        # If removing ad paragraphs emptied the entire chapter, disable it cleanly
        if before_total > 0 and ch.total_blocks() == 0:
            ch.enabled = False
            report.disabled_chapters += 1
            if len(report.examples) < 5:
                report.examples.append(f"Пустой рекламный раздел «{ch.title}»")

    return report


def count_library_ads(doc: BookDocument) -> int:
    """Non-destructive count of detected e-library ad paragraphs/chapters."""
    count = 0
    for ch in doc.enabled_chapters:
        if _AD_CHAPTER_TITLE_RE.match(ch.title.strip()):
            count += 1
            continue
        for b in ch.blocks:
            if isinstance(b, Paragraph) and is_library_ad_text(b.plain_text()):
                count += 1
        for sec in ch.subsections:
            count += _count_section_ads(sec)
    return count


def _count_section_ads(sec: Section) -> int:
    c = sum(1 for b in sec.blocks if isinstance(b, Paragraph) and is_library_ad_text(b.plain_text()))
    for sub in sec.subsections:
        c += _count_section_ads(sub)
    return c
