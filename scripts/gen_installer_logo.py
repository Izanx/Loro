#!/usr/bin/env python3
"""The parrot of the installers as terminal art (half blocks, 24-bit colour).

    gen_installer_logo.py render   # branding/loro-cabeza.svg -> scripts/installer/logo.txt (needs Chrome and Pillow)
    gen_installer_logo.py inject   # copies logo.txt into install.sh, install.ps1 and loro_api/setup_wizard.py

Every line keeps its escape as the text `{E}`, which each script turns into the real character when it prints.
`server/tests/test_installer.py` fails if the three copies drift from logo.txt.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SVG = ROOT / "branding" / "loro-cabeza.svg"
LOGO = ROOT / "scripts" / "installer" / "logo.txt"
TARGETS = {
    ROOT / "install.sh": ("# LOGO-BEGIN", "# LOGO-END", "{}"),
    ROOT / "install.ps1": ("# LOGO-BEGIN", "# LOGO-END", "{}"),
    ROOT / "server" / "loro_api" / "setup_wizard.py": ("# LOGO-BEGIN", "# LOGO-END", '    "{}",'),
}
CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
COLUMNS = 34
ALPHA_MIN = 90


def render_png(out: Path) -> None:
    page = out.with_suffix(".html")
    page.write_text(
        f'<html><body style="margin:0;background:transparent"><img src="{SVG.as_uri()}" width="480" height="480">'
        "</body></html>",
        encoding="utf-8",
    )
    subprocess.run(
        [str(CHROME), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--default-background-color=00000000",
         "--window-size=480,480", f"--screenshot={out}", page.as_uri()],
        check=True, capture_output=True,
    )


def to_lines(png: Path) -> list[str]:
    from PIL import Image

    image = Image.open(png).convert("RGBA")
    image = image.crop(image.getchannel("A").getbbox())
    width = COLUMNS
    height = round(image.height * width / image.width / 2) * 2
    image = image.resize((width, height), Image.LANCZOS)
    pixels = image.load()

    def cell(x: int, y: int) -> tuple[int, int, int] | None:
        r, g, b, a = pixels[x, y]
        # Colours snap to a coarse grid so neighbouring cells share one escape and the script stays small.
        return tuple(min(255, round(v / 24) * 24) for v in (r, g, b)) if a >= ALPHA_MIN else None

    lines = []
    for y in range(0, height, 2):
        out, last = [], ""
        for x in range(width):
            top, bottom = cell(x, y), cell(x, y + 1)
            if top is None and bottom is None:
                code, char = "{E}[0m", " "
            elif bottom is None:
                code, char = "{E}[0;38;2;%d;%d;%dm" % top, "▀"
            elif top is None:
                code, char = "{E}[0;38;2;%d;%d;%dm" % bottom, "▄"
            else:
                code, char = "{E}[38;2;%d;%d;%d;48;2;%d;%d;%dm" % (*top, *bottom), "▀"
            if code == last:
                code = ""
            else:
                last = code
            out.append(code + char)
        lines.append("".join(out).rstrip(" ") + "{E}[0m")
    return lines


def render() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "head.png"
        render_png(png)
        LOGO.write_text("\n".join(to_lines(png)) + "\n", encoding="utf-8")
    print(f"{LOGO} written")


def inject() -> None:
    lines = LOGO.read_text(encoding="utf-8").splitlines()
    for path, (begin, end, template) in TARGETS.items():
        if not path.is_file():
            print(f"skipped (missing): {path}")
            continue
        text = path.read_text(encoding="utf-8")
        head, rest = text.split(begin, 1)
        _, tail = rest.split(end, 1)
        if path.suffix == ".ps1":  # the script is plain ASCII: the two block characters travel as tokens
            lines_here = [line.replace("▀", "{T}").replace("▄", "{B}") for line in lines]
        else:
            lines_here = lines
        block = "\n".join(template.format(line) for line in lines_here)
        path.write_text(f"{head}{begin}\n{block}\n{end}{tail}", encoding="utf-8")
        print(f"updated: {path}")


if __name__ == "__main__":
    {"render": render, "inject": inject}.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: sys.exit(__doc__))()
