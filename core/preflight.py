"""Preflight print-readiness checks, spine calculator, and cover geometry."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List

from core.model import BlockSettings, CoverSettings


@dataclass
class CoverGeometry:
    """Exact physical dimensions (mm) of the generated cover PDF."""
    binding_type: str
    spine_mm: float
    total_width_mm: float
    total_height_mm: float
    page_count: int  # 1 for spread (КБС/7БЦ), 2 for spiral
    bleed_or_turn_in_mm: float
    panel_width_mm: float
    panel_height_mm: float
    hinge_mm: float = 0.0
    formula_text: str = ""


@dataclass
class PreflightReport:
    """Summary of print-shop readiness for the compiled book."""
    block_pages: int
    sheets_count: int
    divisible_by_2: bool
    divisible_by_4: bool
    divisible_by_16: bool
    geometry: CoverGeometry
    warnings: List[str] = field(default_factory=list)
    ok_notes: List[str] = field(default_factory=list)


def calculate_spine_mm(block_pages: int, cover: CoverSettings) -> float:
    """Compute exact spine width in millimeters."""
    if cover.binding_type == "spiral":
        return 0.0
    if cover.manual_spine_mm is not None and cover.manual_spine_mm > 0:
        return round(float(cover.manual_spine_mm), 2)
    sheets = math.ceil(max(block_pages, 2) / 2)
    # For hardcover 7БЦ, boards add ~4mm to the outer spine casing unless manual override given
    extra = 4.0 if cover.binding_type == "hardcover_7bc" else 0.0
    return round(sheets * cover.sheet_thickness_mm + extra, 2)


def calculate_cover_geometry(
    block_pages: int,
    block: BlockSettings,
    cover: CoverSettings,
) -> CoverGeometry:
    """Calculate exact cover PDF dimensions in millimeters."""
    spine = calculate_spine_mm(block_pages, cover)
    bw = block.page_width_mm
    bh = block.page_height_mm

    if cover.binding_type == "spiral":
        bleed = max(0.0, cover.bleed_mm)
        w = round(bleed + bw + bleed, 2)
        h = round(bleed + bh + bleed, 2)
        formula = f"2 стр. по {bw:.1f}×{bh:.1f} мм + вылеты {bleed:.1f} мм = {w:.1f}×{h:.1f} мм"
        return CoverGeometry(
            binding_type="spiral",
            spine_mm=0.0,
            total_width_mm=w,
            total_height_mm=h,
            page_count=2,
            bleed_or_turn_in_mm=bleed,
            panel_width_mm=bw,
            panel_height_mm=bh,
            formula_text=formula,
        )

    if cover.binding_type == "hardcover_7bc":
        overhang = max(0.0, cover.hardcover_overhang_mm)
        hinge = max(0.0, cover.hardcover_hinge_mm)
        turn_in = max(0.0, cover.hardcover_turn_in_mm)
        board_w = bw + overhang
        board_h = bh + 2 * overhang
        w = round(2 * turn_in + 2 * board_w + 2 * hinge + spine, 2)
        h = round(2 * turn_in + board_h, 2)
        formula = (
            f"7БЦ: загиб {turn_in:.1f} + сторонка {board_w:.1f} + расстав {hinge:.1f} "
            f"+ корешок {spine:.2f} + расстав {hinge:.1f} + сторонка {board_w:.1f} "
            f"+ загиб {turn_in:.1f} = {w:.2f}×{h:.2f} мм"
        )
        return CoverGeometry(
            binding_type="hardcover_7bc",
            spine_mm=spine,
            total_width_mm=w,
            total_height_mm=h,
            page_count=1,
            bleed_or_turn_in_mm=turn_in,
            panel_width_mm=board_w,
            panel_height_mm=board_h,
            hinge_mm=hinge,
            formula_text=formula,
        )

    # Default: soft_kbs (термоклей / КБС)
    bleed = max(0.0, cover.bleed_mm)
    w = round(bleed + bw + spine + bw + bleed, 2)
    h = round(bleed + bh + bleed, 2)
    formula = (
        f"КБС: вылет {bleed:.1f} + задник {bw:.1f} + корешок {spine:.2f} "
        f"+ лицо {bw:.1f} + вылет {bleed:.1f} = {w:.2f}×{h:.2f} мм"
    )
    return CoverGeometry(
        binding_type="soft_kbs",
        spine_mm=spine,
        total_width_mm=w,
        total_height_mm=h,
        page_count=1,
        bleed_or_turn_in_mm=bleed,
        panel_width_mm=bw,
        panel_height_mm=bh,
        formula_text=formula,
    )


def run_preflight(
    block_pages: int,
    block: BlockSettings,
    cover: CoverSettings,
) -> PreflightReport:
    """Analyze compiled book page count and settings for print-shop readiness."""
    sheets = math.ceil(block_pages / 2)
    div2 = (block_pages % 2) == 0
    div4 = (block_pages % 4) == 0
    div16 = (block_pages % 16) == 0
    geom = calculate_cover_geometry(block_pages, block, cover)

    warnings: List[str] = []
    ok_notes: List[str] = []

    if block_pages < 4:
        warnings.append("В книге меньше 4 страниц — проверьте, что исходный файл распарсился полностью.")

    if not div2:
        warnings.append(
            f"Нечётное число страниц ({block_pages}). Для двусторонней печати лучше добить "
            f"до кратности 2 или 4 страницами «Для заметок»."
        )
    elif not div4:
        warnings.append(
            f"Число страниц ({block_pages}) не кратно 4. Для термоклея (КБС) обычно подходит чётное число, "
            f"но для тетрадного/твёрдого переплёта типография может попросить кратность 4 или 16."
        )
    else:
        ok_notes.append(f"Число страниц ({block_pages}) кратно 4" + (" и кратно 16!" if div16 else "."))

    if block.margin_inside_mm < 15.0:
        warnings.append(
            f"Внутреннее поле у корешка ({block.margin_inside_mm:.0f} мм) маловато — "
            f"для термоклея и твёрдого переплёта рекомендуется 20–22 мм."
        )
    else:
        ok_notes.append(
            f"Зеркальные поля настроены корректно (внутри {block.margin_inside_mm:.0f} мм, "
            f"снаружи {block.margin_outside_mm:.0f} мм)."
        )

    if cover.binding_type == "soft_kbs" and block_pages < 48:
        warnings.append(
            f"Для термоклея (КБС) корешок получается тонким ({geom.spine_mm:.2f} мм). "
            f"Надпись на корешке рекомендуется только при толщине от 5 мм."
        )
    elif cover.binding_type != "spiral" and geom.spine_mm >= 5.0:
        ok_notes.append(f"Корешок {geom.spine_mm:.2f} мм — достаточно места для читаемой надписи.")

    if cover.binding_type == "soft_kbs" and cover.bleed_mm < 3.0:
        warnings.append("Вылеты обложки меньше 3 мм — большинство типографий требуют вылеты 3–5 мм под обрез.")

    if cover.binding_type == "hardcover_7bc" and cover.hardcover_turn_in_mm < 15.0:
        warnings.append("Для твёрдого переплёта 7БЦ загиб под крышку обычно должен быть 15–20 мм.")

    return PreflightReport(
        block_pages=block_pages,
        sheets_count=sheets,
        divisible_by_2=div2,
        divisible_by_4=div4,
        divisible_by_16=div16,
        geometry=geom,
        warnings=warnings,
        ok_notes=ok_notes,
    )
