#!/usr/bin/env python3
"""Screenshots of the installers, as the owner sees them: a real run in a pseudo-terminal, drawn as an image.

    /tmp/shotvenv/bin/python scripts/capturas_instalador.py OUT_DIR [--lang es] [--uninstall]

Needs `pyte` (`pip install pyte` in a throwaway venv) and Chrome. It runs `install.sh` with a made-up HOME and the
port 8799 (never the real server), plays the keys of an owner (arrow down, space, Enter) and saves PNGs of the
screens in OUT_DIR. Captures go to interno/capturas/ (ignored by Git).
"""

from __future__ import annotations

import argparse
import fcntl
import html
import os
import pty
import select
import shutil
import struct
import subprocess
import sys
import termios
import time
from pathlib import Path

import pyte

ROOT = Path(__file__).resolve().parent.parent
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
COLS, ROWS = 104, 64
PALETTE = {
    "default": None, "black": "#45475a", "red": "#f38ba8", "green": "#a6e3a1", "brown": "#f9e2af",
    "blue": "#89b4fa", "magenta": "#f5c2e7", "cyan": "#94e2d5", "white": "#cdd6f4",
    "brightblack": "#585b70", "brightred": "#f38ba8", "brightgreen": "#a6e3a1", "brightbrown": "#f9e2af",
    "brightblue": "#89b4fa", "brightmagenta": "#f5c2e7", "brightcyan": "#94e2d5", "brightwhite": "#ffffff",
}
BACKGROUND, FOREGROUND = "#1e1e2e", "#cdd6f4"


def colour(value: str, fallback: str | None) -> str | None:
    if len(value) == 6 and all(c in "0123456789abcdef" for c in value):
        return "#" + value
    return PALETTE.get(value, fallback)


def render_html(screen: pyte.Screen) -> str:
    last = max((y for y in range(screen.lines) if any(c.data.strip() for c in screen.buffer[y].values())), default=0)
    rows = []
    for y in range(last + 1):
        cells = []
        for x in range(screen.columns):
            cell = screen.buffer[y][x]
            fg, bg = colour(cell.fg, None), colour(cell.bg, None)
            if cell.reverse:
                fg, bg = bg or BACKGROUND, fg or FOREGROUND
            style = ";".join(filter(None, [
                f"color:{fg}" if fg else "", f"background:{bg}" if bg else "", "font-weight:700" if cell.bold else "",
            ]))
            char = html.escape(cell.data or " ")
            cells.append(f'<span style="{style}">{char}</span>' if style else char)
        rows.append("".join(cells))
    return (
        f"<html><body style='margin:0;background:{BACKGROUND}'><pre style=\"margin:0;padding:18px 22px;"
        f"color:{FOREGROUND};font:14px/16px Menlo,'Apple Symbols',monospace;\">" + "\n".join(rows) + "</pre></body></html>"
    ), last + 1


def save_png(screen: pyte.Screen, out: Path) -> None:
    page, lines = render_html(screen)
    page = page.replace("/tmp/loro-shots-run/home", "~")  # the made-up HOME of the run reads as the owner's own
    out.parent.mkdir(parents=True, exist_ok=True)
    page_path = out.with_suffix(".html")
    page_path.write_text(page, encoding="utf-8")
    width, height = int(COLS * 8.43) + 48, lines * 16 + 40
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--window-size={width},{height}",
                    f"--screenshot={out}", page_path.as_uri()], check=True, capture_output=True)
    page_path.unlink()
    print(f"captura: {out}")


class Session:
    """A command running in a pseudo-terminal whose screen can be read and photographed."""

    def __init__(self, argv: list[str], env: dict[str, str]) -> None:
        self.screen = pyte.Screen(COLS, ROWS)
        self.stream = pyte.ByteStream(self.screen)
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            os.execvpe(argv[0], argv, env)
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLS, 0, 0))
        self.alive = True

    def pump(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end and self.alive:
            if select.select([self.fd], [], [], 0.05)[0]:
                try:
                    data = os.read(self.fd, 65536)
                except OSError:
                    data = b""
                if not data:
                    self.alive = False
                    break
                self.stream.feed(data)

    def text(self) -> str:
        return "\n".join(line.rstrip() for line in self.screen.display)

    def wait_for(self, needle: str, timeout: float = 120.0) -> None:
        end = time.monotonic() + timeout
        while needle not in self.text():
            if time.monotonic() > end or not self.alive:
                raise SystemExit(f"never saw {needle!r}:\n{self.text()}")
            self.pump(0.2)

    def send(self, keys: bytes) -> None:
        os.write(self.fd, keys)
        self.pump(0.4)

    def finish(self) -> None:
        self.pump(3)
        try:
            os.waitpid(self.pid, 0)
        except ChildProcessError:
            pass


def stop_test_server() -> None:
    """Stops the server a previous run left on port 8799, but only if it belongs to this test (its HOME says so)."""
    listeners = subprocess.run(["lsof", "-tnP", "-iTCP:8799", "-sTCP:LISTEN"], capture_output=True, text=True).stdout
    for pid in listeners.split():
        environment = subprocess.run(["ps", "eww", "-p", pid], capture_output=True, text=True).stdout
        if "loro-shots-run" in environment:
            os.kill(int(pid), 15)
            time.sleep(1)


def main() -> None:
    global COLS
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--lang", default="en_US.UTF-8")
    parser.add_argument("--uninstall", action="store_true")
    parser.add_argument("--cols", type=int, default=COLS, help="width of the terminal")
    parser.add_argument("--extra", nargs="*", default=[], help="extra installer options")
    args = parser.parse_args()
    args.out = args.out.resolve()
    COLS = args.cols

    base = Path("/tmp/loro-shots-run")
    stop_test_server()
    home = base / "home"
    if not args.uninstall:  # removing needs what the last installation left
        shutil.rmtree(base, ignore_errors=True)
        config = home / "Library" / "Application Support" / "Loro"
        config.mkdir(parents=True)
        (config / "config.json").write_text('{"port": 8799}', encoding="utf-8")
    env = {"HOME": str(home), "TMPDIR": str(base), "PATH": "/usr/bin:/bin:/opt/homebrew/bin", "TERM": "xterm-256color",
           "COLORTERM": "truecolor", "LANG": args.lang, "LORO_LANG": args.lang}
    command = ["sh", str(ROOT / "install.sh"), "--no-open", *args.extra]

    if args.uninstall:
        session = Session(command + ["--uninstall"], env)
        session.wait_for("Your data stays" if args.lang.startswith("en") else "Tus datos siguen")
        save_png(session.screen, args.out / "uninstall.png")
        session.finish()
        return

    session = Session(command, env)
    session.wait_for("What do you want?" if args.lang.startswith("en") else "¿Qué quieres?")
    session.pump(0.5)
    save_png(session.screen, args.out / "1-menu.png")
    session.send(b"\x1b[B")  # arrow down: the cursor goes to "keep awake"
    session.send(b" ")  # space: tick it
    session.send(b"\x1b[B")
    session.send(b"\x1b[B")  # down to the last one and back up with the wrap-around
    session.send(b"\x1b[A")
    save_png(session.screen, args.out / "2-menu-con-teclas.png")
    session.send(b"\r")
    session.wait_for("Ready." if args.lang.startswith("en") else "Listo.", timeout=90)
    session.pump(0.5)
    save_png(session.screen, args.out / "3-listo.png")
    session.finish()
    stop_test_server()


if __name__ == "__main__":
    sys.exit(main())
