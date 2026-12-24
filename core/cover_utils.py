"""Cover utilities: Pillow edge-color matching and AI cover prompt generator (2:3, no text)."""

from __future__ import annotations

import colorsys
from pathlib import Path
from typing import Tuple

from PIL import Image

from core.model import BookMeta, CoverSettings, COVER_PALETTES


def _rgb_to_hex(rgb: Tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(
        max(0, min(255, int(rgb[0]))),
        max(0, min(255, int(rgb[1]))),
        max(0, min(255, int(rgb[2]))),
    )


def _luminance(rgb: Tuple[int, int, int]) -> float:
    r, g, b = [c / 255.0 for c in rgb]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def extract_matching_colors(image_path: str | Path) -> Tuple[str, str, str]:
    """Analyze the edges of a cover image and return (bg_hex, accent_hex, text_hex).

    Samples pixels along the left edge (where spine meets front cover) and outer borders
    so the spine and back cover visually flow from the front artwork.
    """
    path = Path(image_path)
    if not path.exists():
        raise FileNotFoundError(f"Изображение не найдено: {path}")

    with Image.open(path) as img:
        rgb_img = img.convert("RGB")
        # Resize for fast & smooth sampling
        w, h = rgb_img.size
        small = rgb_img.resize((max(32, min(w, 160)), max(32, min(h, 240))), Image.Resampling.LANCZOS)
        sw, sh = small.size
        pixels = small.load()

        # Sample predominantly the left strip (spine transition) + top/bottom/right borders
        edge_pixels = []
        strip_w = max(4, sw // 10)
        for y in range(sh):
            for x in range(strip_w):
                edge_pixels.append(pixels[x, y])
                edge_pixels.append(pixels[x, y])  # Extra weight on spine edge
            for x in range(sw - max(2, strip_w // 2), sw):
                edge_pixels.append(pixels[x, y])

        # Compute median-ish average of edge colors via quantized palette
        edge_strip = Image.new("RGB", (len(edge_pixels), 1))
        edge_strip.putdata(edge_pixels)
        quant = edge_strip.quantize(colors=6, method=Image.Quantize.MEDIANCUT)
        pal = quant.getpalette()
        counts = sorted(quant.getcolors() or [], reverse=True)

        if counts and pal:
            dom_idx = counts[0][1]
            bg_rgb = (pal[dom_idx * 3], pal[dom_idx * 3 + 1], pal[dom_idx * 3 + 2])
        else:
            r_avg = sum(p[0] for p in edge_pixels) // max(1, len(edge_pixels))
            g_avg = sum(p[1] for p in edge_pixels) // max(1, len(edge_pixels))
            b_avg = sum(p[2] for p in edge_pixels) // max(1, len(edge_pixels))
            bg_rgb = (r_avg, g_avg, b_avg)

        # Pick readable text color based on luminance
        lum = _luminance(bg_rgb)
        text_hex = "#1C1A19" if lum > 0.54 else "#F7F3EC"

        # Find a harmonious accent color from the whole image or derive one via HSV
        full_quant = small.quantize(colors=8, method=Image.Quantize.MEDIANCUT)
        fpal = full_quant.getpalette()
        fcounts = sorted(full_quant.getcolors() or [], reverse=True)
        accent_rgb = None
        best_score = -1.0
        if fcounts and fpal:
            for _cnt, idx in fcounts:
                cand = (fpal[idx * 3], fpal[idx * 3 + 1], fpal[idx * 3 + 2])
                h_c, s_c, v_c = colorsys.rgb_to_hsv(cand[0] / 255.0, cand[1] / 255.0, cand[2] / 255.0)
                lum_diff = abs(_luminance(cand) - lum)
                score = s_c * 0.6 + lum_diff * 0.8
                if lum_diff > 0.18 and score > best_score:
                    best_score = score
                    accent_rgb = cand

        if accent_rgb is None:
            # Fallback tasteful gold/warm accent with good contrast
            accent_rgb = (140, 82, 45) if lum > 0.54 else (218, 184, 118)

        return _rgb_to_hex(bg_rgb), _rgb_to_hex(accent_rgb), text_hex


def generate_cover_prompt(meta: BookMeta, cover: CoverSettings) -> str:
    """Build a tasteful English prompt (2:3, strictly NO TEXT) for AI cover generators."""
    title = (meta.title or "Untitled Book").strip()
    annotation_hint = (meta.annotation or cover.back_annotation or "").strip()
    if len(annotation_hint) > 220:
        annotation_hint = annotation_hint[:220].rsplit(" ", 1)[0] + "..."

    pal_info = COVER_PALETTES.get(cover.palette_id, {})
    palette_desc = (
        f"color palette anchored in {cover.bg_color_hex} background with subtle "
        f"{cover.accent_color_hex} highlights"
    )
    if pal_info.get("name"):
        palette_desc += f" ({pal_info['name']})"

    theme_line = f'Inspired by the book "{title}".'
    if annotation_hint:
        theme_line += f" Mood and themes: {annotation_hint}"

    prompt = (
        f"Editorial fine-art book cover illustration, vertical 2:3 portrait aspect ratio, "
        f"museum-quality print publishing aesthetic. {theme_line} "
        f"Rich painterly texture with subtle linen paper grain, balanced atmospheric composition "
        f"leaving clean quiet negative space in the upper third and bottom margin for future book "
        f"typography, {palette_desc}. Soft directional lighting, timeless literary bookstore edition "
        f"feel, ultra-crisp 300 DPI print-ready detail. "
        f"STRICTLY NO TEXT, no letters, no words, no title, no author name, no numbers, "
        f"no watermark, no book mockup, flat full-bleed artwork only. --ar 2:3"
    )
    return prompt
