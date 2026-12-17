"""How Loro starts itself: from the packaged app, from the source checkout or from a pip install."""

from __future__ import annotations

import sys
from pathlib import Path


def server_command(*, windowless: bool = False) -> list[str]:
    """The command that runs the server: the app binary, `main.py` in a checkout, or `-m loro_api` once installed.

    `windowless` asks for `pythonw.exe` on Windows, so a login entry does not open a console window.
    """
    if getattr(sys, "frozen", False):
        return [sys.executable]
    python = sys.executable
    if windowless and sys.platform == "win32":
        quiet = Path(python).with_name("pythonw.exe")
        python = str(quiet) if quiet.is_file() else python
    main_script = Path(__file__).resolve().parent.parent / "main.py"
    if main_script.is_file():
        return [python, str(main_script)]
    return [python, "-m", "loro_api"]


def working_directory(command: list[str]) -> str:
    """Where a login entry starts the server: next to `main.py`, or the home folder for the other ways."""
    script = Path(command[-1])
    return str(script.parent) if script.name == "main.py" else str(Path.home())
