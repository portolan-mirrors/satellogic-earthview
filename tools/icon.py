#!/usr/bin/env python3
"""Draw the catalog icon as a 64 px PNG: a scatter of image tiles over a dark ground.

No third-party logo. stac-js rejects SVG icons, hence PNG.

    python3 tools/icon.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "catalog" / "_assets" / "icon.png"
S = 256  # drawn at 4x, saved at 64 px
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle([0, 0, S - 1, S - 1], radius=48, fill="#14324a")
# A 4 x 4 grid of tiles, some imaged (warm), some empty, like EarthView's
# 384 m chips scattered over a region.
on = {(0, 1), (1, 0), (1, 1), (1, 2), (2, 1), (2, 2), (2, 3), (3, 2)}
cols = ["#e9b44c", "#9bc53d", "#e9b44c", "#5bc0be"]
step, pad, gap = 52, 28, 8
for r in range(4):
    for c in range(4):
        x, y = pad + c * step, pad + r * step
        box = [x, y, x + step - gap, y + step - gap]
        if (r, c) in on:
            d.rectangle(box, fill=cols[(r + c) % 4])
        else:
            d.rectangle(box, outline="#3d6a8a", width=4)
img.resize((64, 64), Image.LANCZOS).save(OUT)
print(OUT)
