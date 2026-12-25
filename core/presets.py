"""Built-in bookshop layout presets and user JSON preset persistence."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List

from core.model import BlockSettings, CoverSettings

BUILTIN_BOOK_PRESETS: Dict[str, dict] = {
    "editorial_a5": {
        "name": "Эталон из гайда (A5, Literata/PT Serif, 9.2 pt)",
        "description": "Точный стиль из VS Code гайда: A5, КБС 20 мм, 9.2 pt, интервал 0.62 em, ГЛАВА N слева.",
        "block": BlockSettings(
            paper_preset="A5",
            page_width_mm=148.0,
            page_height_mm=210.0,
            binding_preset="kbs",
            margin_inside_mm=20.0,
            margin_outside_mm=14.0,
            margin_top_mm=18.0,
            margin_bottom_mm=18.0,
            font_family="Literata",
            font_size_pt=9.2,
            line_leading_em=0.62,
            chapter_style="editorial",
            start_chapters_odd=True,
            toc_depth=2,
            pad_multiple=4,
        ).to_dict(),
    },
    "classic_a5": {
        "name": "Художественная классика (A5, PT Serif, 10 pt)",
        "description": "Классическая художественная книга: заголовки по центру, 10 pt.",
        "block": BlockSettings(
            paper_preset="A5",
            page_width_mm=148.0,
            page_height_mm=210.0,
            binding_preset="kbs",
            margin_inside_mm=20.0,
            margin_outside_mm=14.0,
            margin_top_mm=18.0,
            margin_bottom_mm=18.0,
            font_family="PT Serif",
            font_size_pt=10.0,
            line_leading_em=0.68,
            chapter_style="classic",
            start_chapters_odd=True,
            toc_depth=1,
            pad_multiple=4,
        ).to_dict(),
    },
    "literary_145": {
        "name": "Изысканная проза (145×205, EB Garamond)",
        "description": "Классический советско-российский книжный формат 145×205, гарнитура EB Garamond.",
        "block": BlockSettings(
            paper_preset="145x205",
            page_width_mm=145.0,
            page_height_mm=205.0,
            binding_preset="hardcover",
            margin_inside_mm=20.0,
            margin_outside_mm=14.0,
            margin_top_mm=18.0,
            margin_bottom_mm=19.0,
            font_family="EB Garamond",
            font_size_pt=10.5,
            line_leading_em=0.74,
            start_chapters_odd=True,
            toc_depth=1,
            pad_multiple=16,
        ).to_dict(),
    },
    "nonfiction_b5": {
        "name": "Нон-фикшн / учебник (B5, PT Serif)",
        "description": "Увеличенный формат 170×240 мм, подробное оглавление (главы + подглавы).",
        "block": BlockSettings(
            paper_preset="B5",
            page_width_mm=170.0,
            page_height_mm=240.0,
            binding_preset="kbs",
            margin_inside_mm=22.0,
            margin_outside_mm=15.0,
            margin_top_mm=19.0,
            margin_bottom_mm=19.0,
            font_family="PT Serif",
            font_size_pt=10.5,
            line_leading_em=0.74,
            start_chapters_odd=True,
            toc_depth=2,
            pad_multiple=4,
        ).to_dict(),
    },
    "large_a4": {
        "name": "Крупный формат A4 (удобно читать)",
        "description": "Формат A4, крупный комфортный шрифт 11.5 pt, экономия пустых оборотов.",
        "block": BlockSettings(
            paper_preset="A4",
            page_width_mm=210.0,
            page_height_mm=297.0,
            binding_preset="spiral",
            margin_inside_mm=20.0,
            margin_outside_mm=16.0,
            margin_top_mm=20.0,
            margin_bottom_mm=20.0,
            font_family="PT Serif",
            font_size_pt=11.5,
            line_leading_em=0.76,
            start_chapters_odd=False,
            toc_depth=2,
            pad_multiple=2,
        ).to_dict(),
    },
    "pocket_115": {
        "name": "Покетбук (115×180 мм, карманная)",
        "description": "Компактная карманная книга, аккуратный 9.2 pt кегль, без лишних пустых страниц.",
        "block": BlockSettings(
            paper_preset="115x180",
            page_width_mm=115.0,
            page_height_mm=180.0,
            binding_preset="kbs",
            margin_inside_mm=18.0,
            margin_outside_mm=11.0,
            margin_top_mm=14.0,
            margin_bottom_mm=15.0,
            font_family="PT Serif",
            font_size_pt=9.2,
            line_leading_em=0.68,
            start_chapters_odd=False,
            toc_depth=1,
            pad_multiple=4,
        ).to_dict(),
    },
}


def user_presets_dir() -> Path:
    d = Path.home() / ".bookpdf_studio" / "presets"
    d.mkdir(parents=True, exist_ok=True)
    return d


def save_user_preset(
    name: str,
    block: BlockSettings,
    cover: CoverSettings,
    target_path: Path | None = None,
) -> Path:
    """Save block + cover settings to a JSON preset file."""
    safe = "".join(c if c.isalnum() or c in " _-." else "_" for c in name).strip() or "preset"
    path = target_path or (user_presets_dir() / f"{safe}.json")
    payload = {
        "name": name,
        "block": block.to_dict(),
        "cover": cover.to_dict(),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_user_preset(path: Path) -> tuple[BlockSettings, CoverSettings, str]:
    """Load block + cover settings from a JSON preset file."""
    data = json.loads(path.read_text(encoding="utf-8"))
    block = BlockSettings.from_dict(data.get("block", {}))
    cover = CoverSettings.from_dict(data.get("cover", {}))
    name = str(data.get("name") or path.stem)
    return block, cover, name


def list_user_presets() -> List[Path]:
    return sorted(user_presets_dir().glob("*.json"))
