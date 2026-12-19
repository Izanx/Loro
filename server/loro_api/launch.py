"""How Loro starts itself: from the packaged app, from the source checkout or from a pip install."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

# Seconds uvicorn waits for open connections (WebSockets, streams) before cancelling them when the server stops.
GRACEFUL_SHUTDOWN_SECONDS = 5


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
    # MP84-03: Windows reads what its tools print (git, node, the shell) with the ANSI code page unless Python runs in UTF-8
    # mode, so «Á», «Í» and many emojis raised UnicodeDecodeError in Git diffs, pull requests and the changes of a turn.
    utf8 = ["-X", "utf8"] if sys.platform == "win32" else []
    main_script = Path(__file__).resolve().parent.parent / "main.py"
    if main_script.is_file():
        return [python, *utf8, str(main_script)]
    return [python, *utf8, "-m", "loro_api"]


def working_directory(command: list[str]) -> str:
    """Where a login entry starts the server: next to `main.py`, or the home folder for the other ways."""
    script = Path(command[-1])
    return str(script.parent) if script.name == "main.py" else str(Path.home())


def ensure_std_streams() -> None:
    """`pythonw.exe` (the login entry on Windows) has no console: `sys.stdout` and `sys.stderr` are None, and uvicorn
    cannot even configure its logging («Unable to configure formatter 'default'»), so the server died at once and
    Loro never started by itself. The log goes to files (`logging_setup`); the console streams go nowhere."""
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))  # noqa: SIM115 - lives as long as the process


def has_console() -> bool:
    """Is a console window attached to this process? On Windows `isatty()` is also true for the `NUL` device that `pythonw.exe`
    (the login entry) gets as its output, so the system is asked; elsewhere a terminal is what `isatty()` says."""
    if sys.platform == "win32":
        import ctypes

        return bool(ctypes.windll.kernel32.GetConsoleWindow())  # type: ignore[attr-defined]
    return bool(sys.stdout is not None and sys.stdout.isatty())


def should_detach(*, platform: str, frozen: bool, headless: bool, foreground: bool, console: bool, forced_foreground: bool) -> bool:
    """On Windows `loro` typed in a console runs inside it and ends when the window closes. It should go on in the
    background (with its tray icon) unless it is a service (`--headless`), a packaged app, or `--foreground`."""
    return platform == "win32" and console and not (frozen or headless or foreground or forced_foreground)


def relaunch_detached(argv: list[str]) -> bool:
    """Start the same command again with no console and detached from this one. False if it could not start."""
    DETACHED_PROCESS, CREATE_NEW_PROCESS_GROUP, CREATE_NO_WINDOW = 0x00000008, 0x00000200, 0x08000000
    try:
        subprocess.Popen([*server_command(windowless=True), *argv, "--foreground"], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True,
                         creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW)
    except OSError:
        return False
    return True
