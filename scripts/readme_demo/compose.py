#!/usr/bin/env python3
"""Builds the README images in docs/screenshots from the raw captures (shots_web.py and the Android emulator).

    compose.py RAW_DIR OUT_DIR        RAW_DIR holds web-*.png (see shots_web.py) and and-hero.png
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

BRAND_TOP, BRAND_BOTTOM = (46, 36, 104), (14, 22, 52)  # the purple to navy of the app icon


def background(width: int, height: int) -> Image.Image:
    image = Image.new("RGB", (width, height))
    pixels = image.load()
    for y in range(height):
        mix = y / max(1, height - 1)
        row = tuple(round(a + (b - a) * mix) for a, b in zip(BRAND_TOP, BRAND_BOTTOM, strict=True))
        for x in range(width):
            pixels[x, y] = row
    return image


def rounded(image: Image.Image, radius: int) -> Image.Image:
    mask = Image.new("L", image.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, *image.size), radius, fill=255)
    out = image.convert("RGBA")
    out.putalpha(mask)
    return out


def place(canvas: Image.Image, image: Image.Image, xy: tuple[int, int], radius: int, shadow: int = 28) -> None:
    layer = rounded(image, radius)
    glow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(glow).rounded_rectangle((xy[0], xy[1] + 10, xy[0] + image.width, xy[1] + image.height + 10), radius,
                                           fill=(0, 0, 0, 150))
    canvas.alpha_composite(glow.filter(ImageFilter.GaussianBlur(shadow)))
    canvas.alpha_composite(layer, xy)


def scaled(image: Image.Image, width: int = 0, height: int = 0) -> Image.Image:
    ratio = width / image.width if width else height / image.height
    return image.resize((round(image.width * ratio), round(image.height * ratio)), Image.LANCZOS)


def hero(raw: Path, out: Path) -> None:
    canvas = background(1800, 1000).convert("RGBA")
    desktop = scaled(Image.open(raw / "web-chat.png").convert("RGB"), width=1380)
    phone = Image.open(raw / "and-hero.png").convert("RGB")
    phone = scaled(phone, height=880)
    place(canvas, desktop, (50, 70), 22)
    frame = Image.new("RGB", (phone.width + 16, phone.height + 16), (12, 14, 20))
    frame.paste(phone, (8, 8))
    place(canvas, frame, (1372, 60), 46)
    canvas.convert("RGB").save(out / "01-hero.png", optimize=True)


def orchestrator(raw: Path, out: Path) -> None:
    scaled(Image.open(raw / "web-orch-1.png").convert("RGB"), width=1800).save(out / "08-orchestrator.png", optimize=True)


def knowledge(raw: Path, out: Path) -> None:
    pieces = []
    for name in ("web-knowledge", "web-knowledge-proposals"):
        x, y, w, h = (v * 2 for v in json.loads((raw / f"{name}.json").read_text()))
        pieces.append(Image.open(raw / f"{name}.png").convert("RGB").crop((round(x), round(y), round(x + w), round(y + h))))
    height = max(p.height for p in pieces)
    canvas = background(sum(p.width for p in pieces) + 3 * 90, height + 2 * 90).convert("RGBA")
    x = 90
    for piece in pieces:
        place(canvas, piece, (x, 90), 26)
        x += piece.width + 90
    scaled(canvas.convert("RGB"), width=1800).save(out / "09-knowledge.png", optimize=True)


def themes(raw: Path, out: Path) -> None:
    """The same screen at 600 px in three palettes, side by side."""
    shots = [Image.open(raw / f"web-theme-{n}.png").convert("RGB").resize((600, 900), Image.LANCZOS) for n in "abc"]
    canvas = Image.new("RGB", (1800, 900))
    for i, shot in enumerate(shots):
        canvas.paste(shot, (i * 600, 0))
    draw = ImageDraw.Draw(canvas)
    for i in (1, 2):
        draw.line((i * 600, 0, i * 600, 900), fill=(255, 255, 255), width=2)
    canvas.save(out / "10-themes.png", optimize=True)


def pairing(raw: Path, out: Path) -> None:
    image = Image.open(raw / "web-pair.png").convert("RGB")
    image.crop((660, 0, 2220, 1345)).save(out / "11-pairing.png", optimize=True)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    raw_dir, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    for step in (hero, orchestrator, knowledge, themes, pairing):
        try:
            step(raw_dir, out_dir)
            print("ok:", step.__name__)
        except FileNotFoundError as exc:
            print("skipped:", step.__name__, exc)
