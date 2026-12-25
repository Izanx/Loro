"""Finding an agent's program when it is not on the PATH the server was started with.

The server does not always start from the owner's terminal: a login entry, the tray app or a service gets a short
PATH. The agents live in places that only a shell setup puts on it (npm's global folder, `~/.local/bin`, nvm, winget's
links), so they would show as «not installed» although they run fine in a terminal. Looked at here: the PATH first,
then these usual folders.
"""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
from pathlib import Path

_npm_prefix_cache: list[Path] | None = None


def _npm_global_dirs() -> list[Path]:
    """Where `npm install -g` puts programs, asked to npm once (it is the most usual way to install an agent)."""
    global _npm_prefix_cache
    if _npm_prefix_cache is not None:
        return _npm_prefix_cache
    found: list[Path] = []
    npm = shutil.which("npm")
    if npm:
        try:
            done = subprocess.run([npm, "config", "get", "prefix"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=8)
            prefix = Path(done.stdout.strip()) if done.returncode == 0 and done.stdout.strip() else None
        except (OSError, subprocess.SubprocessError):
            prefix = None
        if prefix:
            found.append(prefix if platform.system() == "Windows" else prefix / "bin")
    _npm_prefix_cache = found
    return found


def _version_key(name: str) -> tuple[int, ...]:
    """`v22.11.0` after `v9.11.2`: versions compare by number, not as text."""
    return tuple(int(part) for part in re.findall(r"\d+", name))


def widen_path() -> None:
    """Adds the usual program folders to this process's PATH (at the end: the system ones still win).

    Started by launchd, the Finder or systemd, the server inherits a bare PATH; a program found in
    /opt/homebrew/bin or nvm is then launched by us without its `node`, and dies with code 127 (FAB84-05).
    """
    current = os.environ.get("PATH", "")
    present = {part for part in current.split(os.pathsep) if part}
    extra = [str(folder) for folder in extra_dirs() if str(folder) not in present]
    if extra:
        os.environ["PATH"] = os.pathsep.join([*([current] if current else []), *extra])


def extra_dirs() -> list[Path]:
    """The usual folders for agent programs outside the PATH, only the ones that exist."""
    home = Path.home()
    system = platform.system()
    dirs: list[Path] = [home / ".local" / "bin", home / ".opencode" / "bin", home / ".claude" / "local",
                        home / ".bun" / "bin", home / ".volta" / "bin", home / ".npm-global" / "bin",
                        home / ".cargo" / "bin"]
    if system == "Windows":
        appdata, local = os.environ.get("APPDATA"), os.environ.get("LOCALAPPDATA")
        if appdata:
            dirs.append(Path(appdata) / "npm")
        if local:
            dirs += [Path(local) / "Microsoft" / "WinGet" / "Links", Path(local) / "Volta" / "bin",
                     Path(local) / "Programs" / "Antigravity" / "bin"]
        dirs += [home / "scoop" / "shims", Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "nodejs",
                 Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Git" / "cmd"]  # Git for Windows, even if the PATH is old
        if local:
            dirs.append(Path(local) / "Programs" / "Git" / "cmd")
    else:
        dirs += [Path("/opt/homebrew/bin"), Path("/usr/local/bin"), Path("/home/linuxbrew/.linuxbrew/bin"),
                 Path("/snap/bin")]
        nvm = home / ".nvm" / "versions" / "node"
        if nvm.is_dir():
            dirs += sorted(nvm.glob("*/bin"), key=lambda folder: _version_key(folder.parent.name), reverse=True)
    dirs += _npm_global_dirs()
    result: list[Path] = []
    for folder in dirs:
        if folder.is_dir() and folder not in result:
            result.append(folder)
    return result


def find_program(name: str) -> str | None:
    """The program `name` on the PATH, or in the usual folders (with the extensions Windows adds: .exe, .cmd…)."""
    found = shutil.which(name)
    if found:
        return found
    return shutil.which(name, path=os.pathsep.join(str(d) for d in extra_dirs()))
