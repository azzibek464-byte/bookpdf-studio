"""Tests for preflight checks, spine/cover geometry, Pillow color matching, and AI prompt."""

from pathlib import Path

from PIL import Image

from core.cover_utils import extract_matching_colors, generate_cover_prompt
from core.model import BlockSettings, BookMeta, CoverSettings
from core.preflight import calculate_cover_geometry, calculate_spine_mm, run_preflight


def test_soft_kbs_geometry_and_manual_spine():
    block = BlockSettings(page_width_mm=148.0, page_height_mm=210.0)
    cover = CoverSettings(binding_type="soft_kbs", sheet_thickness_mm=0.105, bleed_mm=3.0)

    # 200 pages = 100 sheets * 0.105 = 10.50 mm spine
    spine = calculate_spine_mm(200, cover)
    assert spine == 10.5

    geom = calculate_cover_geometry(200, block, cover)
    # 3 + 148 + 10.5 + 148 + 3 = 312.5 mm width; 3 + 210 + 3 = 216.0 mm height
    assert geom.total_width_mm == 312.5
    assert geom.total_height_mm == 216.0
    assert geom.page_count == 1

    # Manual spine override
    cover.manual_spine_mm = 14.2
    geom2 = calculate_cover_geometry(200, block, cover)
    assert geom2.spine_mm == 14.2
    assert geom2.total_width_mm == 316.2


def test_spiral_and_hardcover_7bc_geometry():
    block = BlockSettings(page_width_mm=148.0, page_height_mm=210.0)

    spiral = CoverSettings(binding_type="spiral", bleed_mm=3.0)
    g_sp = calculate_cover_geometry(120, block, spiral)
    assert g_sp.page_count == 2
    assert g_sp.spine_mm == 0.0
    assert g_sp.total_width_mm == 154.0
    assert g_sp.total_height_mm == 216.0

    hc = CoverSettings(
        binding_type="hardcover_7bc",
        sheet_thickness_mm=0.105,
        hardcover_overhang_mm=3.0,
        hardcover_hinge_mm=7.0,
        hardcover_turn_in_mm=17.0,
    )
    g_hc = calculate_cover_geometry(200, block, hc)
    # spine = 100*0.105 + 4 = 14.5; board_w = 151, board_h = 216
    # total_w = 2*17 + 2*151 + 2*7 + 14.5 = 34 + 302 + 14 + 14.5 = 364.5
    # total_h = 2*17 + 216 = 250.0
    assert g_hc.spine_mm == 14.5
    assert g_hc.total_width_mm == 364.5
    assert g_hc.total_height_mm == 250.0


def test_preflight_multiples():
    rep = run_preflight(128, BlockSettings(), CoverSettings())
    assert rep.divisible_by_2 and rep.divisible_by_4 and rep.divisible_by_16
    assert rep.sheets_count == 64


def test_pillow_color_matcher_and_ai_prompt(tmp_path: Path):
    img_path = tmp_path / "cover.png"
    img = Image.new("RGB", (200, 300), (24, 52, 92))  # Deep navy
    img.save(img_path)

    bg, accent, text = extract_matching_colors(img_path)
    assert bg.startswith("#") and len(bg) == 7
    assert text == "#F7F3EC"  # Light text on dark background

    prompt = generate_cover_prompt(
        BookMeta(title="Зимний лес", annotation="История о путешествии на север."),
        CoverSettings(bg_color_hex=bg, accent_color_hex=accent),
    )
    assert "2:3" in prompt
    assert "NO TEXT" in prompt
    assert "Зимний лес" in prompt
