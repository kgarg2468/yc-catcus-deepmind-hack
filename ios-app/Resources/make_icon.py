"""Generate 1024x1024 Wooly app icon.

Run once:
    python3 ios-app/Resources/make_icon.py
"""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

SIZE = 1024
OUT = Path(__file__).resolve().parent / "Assets.xcassets" / "AppIcon.appiconset" / "icon.png"


def radial(size: int, inner: tuple[int, int, int], outer: tuple[int, int, int]) -> Image.Image:
    grad = Image.radial_gradient("L").resize((size, size), Image.BICUBIC)
    inner_img = Image.new("RGB", (size, size), inner)
    base = Image.new("RGB", (size, size), outer)
    base.paste(inner_img, (0, 0), grad)
    return base


def main() -> None:
    # Deep violet core → near-black navy edges
    bg = radial(SIZE, inner=(96, 58, 196), outer=(9, 5, 28))

    # Cyan rim — subtle conic-ish highlight via second gradient at offset
    rim = radial(SIZE, inner=(9, 5, 28), outer=(15, 190, 240))
    bg = Image.blend(bg, rim, 0.20)

    # Waveform bars (soundwave glyph), white with glow
    layer = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    cx = SIZE / 2
    cy = SIZE / 2
    heights = [0.30, 0.55, 0.90, 0.55, 0.30]
    bar_w = SIZE * 0.085
    gap = SIZE * 0.050
    n = len(heights)
    total_w = n * bar_w + (n - 1) * gap
    start_x = (SIZE - total_w) / 2
    for i, h in enumerate(heights):
        x0 = start_x + i * (bar_w + gap)
        x1 = x0 + bar_w
        bh = SIZE * 0.48 * h
        y0 = cy - bh / 2
        y1 = cy + bh / 2
        d.rounded_rectangle((x0, y0, x1, y1), radius=int(bar_w * 0.45), fill=(255, 255, 255, 255))

    # Soft glow layer
    glow = layer.filter(ImageFilter.GaussianBlur(radius=48))
    img = bg.convert("RGBA")
    img = Image.alpha_composite(img, glow)
    img = Image.alpha_composite(img, layer)

    # Final slight vignette
    vignette = Image.new("L", (SIZE, SIZE), 0)
    vd = ImageDraw.Draw(vignette)
    vd.ellipse((-SIZE * 0.2, -SIZE * 0.2, SIZE * 1.2, SIZE * 1.2), fill=255)
    vignette = vignette.filter(ImageFilter.GaussianBlur(radius=180))
    vig_rgba = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 255))
    vig_rgba.putalpha(Image.eval(vignette, lambda v: 255 - v))
    img = Image.alpha_composite(img, vig_rgba)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(OUT, "PNG", optimize=True)
    print(f"wrote {OUT} ({SIZE}x{SIZE})")


if __name__ == "__main__":
    main()
