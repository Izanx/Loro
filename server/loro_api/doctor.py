"""`loro doctor`: a report to paste in an issue (or to an agent) that says what this installation looks like.

It never prints keys, tokens, prompts or the contents of the configuration (only whether a setting is on), it replaces the user's
home folder with `~` and it runs the log lines through the same masking as the log export. The only connection it makes is a test
of whether GitHub can be reached (updates need it); `--no-network` leaves it out. The report is in English on purpose: it is
meant to travel to an issue or to a tool.
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import socket
import ssl
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Any

from . import __version__
from .autostart import is_autostart_enabled
from .engine_paths import find_program
from .logging_setup import mask_sensitive_text

AGENTS = (("claude", "Claude Code"), ("codex", "Codex"), ("opencode", "OpenCode"), ("agy", "Antigravity"))
LOG_LINES = 12


_USER_FOLDER = re.compile(r"((?:/Users/|/home/|[A-Za-z]:[\\/]+Users[\\/]+))[^/\\\s\"']+", re.IGNORECASE)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def tidy(text: str) -> str:
    """Nothing personal: the home folder becomes `~`, the user name `<user>`, and tokens or keys are masked."""
    home = str(Path.home())
    user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
    for form in {home, home.replace("\\", "/"), home.replace("/", "\\")}:
        if form:
            text = text.replace(form, "~")
    if len(user) >= 3:
        text = re.sub(re.escape(user), "<user>", text, flags=re.IGNORECASE)
    # Whatever else carries a person: another user's folder in an error message, or an e-mail address in the log.
    text = _USER_FOLDER.sub(lambda m: m.group(1) + "<user>", text)
    text = _EMAIL.sub("<email>", text)
    return mask_sensitive_text(text)


def _data_dir() -> Path:
    from .config import get_default_data_dir

    override = os.environ.get("LORO_DATA_DIR")
    return Path(override).expanduser() if override else Path(get_default_data_dir())


def _config(data_dir: Path) -> dict[str, Any]:
    try:
        data = json.loads((data_dir / "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _first_line(command: list[str], timeout: float = 6.0) -> str:
    try:
        done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return "could not run"
    text = (done.stdout or done.stderr).strip().splitlines()
    return tidy(text[0].strip())[:120] if text else f"exit code {done.returncode}"


def _install_kind() -> str:
    if getattr(sys, "frozen", False):
        return "packaged app"
    if sys.prefix != sys.base_prefix and "site-packages" in Path(__file__).resolve().parts:
        return "installer (own environment)"
    return "source checkout or system Python"


def _answers(port: int, tls: bool) -> str:
    scheme = "https" if tls else "http"
    context = ssl._create_unverified_context() if tls else None  # noqa: S323 - a test of this very computer
    try:
        with urllib.request.urlopen(f"{scheme}://127.0.0.1:{port}/welcome", timeout=3, context=context) as reply:  # noqa: S310
            return f"yes (HTTP {reply.status})"
    except OSError as exc:
        return f"no ({type(exc).__name__})"


def _github_reachable() -> str:
    request = urllib.request.Request("https://github.com", method="HEAD", headers={"User-Agent": "loro-doctor"})
    try:
        with urllib.request.urlopen(request, timeout=6) as reply:  # noqa: S310
            return f"yes (HTTP {reply.status})"
    except OSError as exc:
        return f"no ({type(exc).__name__}: {exc})"[:140]


def _port_in_use(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


def _login_entry() -> str:
    """What starts Loro at login, if anything, without the user's folder."""
    if not is_autostart_enabled():
        return "not set"
    system = platform.system()
    try:
        if system == "Windows":
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:  # type: ignore[attr-defined]
                return str(winreg.QueryValueEx(key, "LoroServer")[0])  # type: ignore[attr-defined]
        if system == "Darwin":
            import plistlib

            from .autostart import _macos_plist_path

            data = plistlib.loads(_macos_plist_path().read_bytes())
            return " ".join(str(part) for part in data.get("ProgramArguments", []))
        from .autostart import _linux_service_path

        return f"systemd user service {_linux_service_path().name}"
    except Exception as exc:  # noqa: BLE001 - a report must not fail because one detail cannot be read
        return f"set (could not read it: {type(exc).__name__})"


def _recent_problems(data_dir: Path) -> list[str]:
    log = data_dir / "loro-api.log"
    try:
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    bad = [line for line in lines if " [WARNING] " in line or " [ERROR] " in line or "Traceback" in line]
    return [tidy(line)[:220] for line in bad[-LOG_LINES:]]


def collect(*, network: bool = True) -> list[tuple[str, list[tuple[str, str]]]]:
    """The report as sections of (label, value) pairs, in the order it is printed."""
    data_dir = _data_dir()
    cfg = _config(data_dir)
    try:
        port = int(cfg.get("port") or 8765)
    except (TypeError, ValueError):
        port = 8765  # a hand-edited config.json with a word there must not stop the report that is meant to find such things
    tls = str(cfg.get("tls_mode") or "off").lower() not in ("", "off")
    host = str(cfg.get("host") or "127.0.0.1")
    entry = tidy(_login_entry())

    loro = [
        ("Version", __version__),
        ("Installed as", _install_kind()),
        ("Program", tidy(sys.executable)),
        ("Python", f"{platform.python_version()} ({platform.machine()})"),
        ("System", f"{platform.system()} {platform.release()} · {platform.version()[:60]}"),
        ("Start at login", entry),
    ]
    data = [
        ("Folder", tidy(str(data_dir))),
        ("Exists", "yes" if data_dir.is_dir() else "no (Loro has not run yet)"),
        ("Configuration file", "found" if cfg else "not found or unreadable"),
        ("Free disk space", f"{shutil.disk_usage(data_dir if data_dir.is_dir() else Path.home()).free // (1024 ** 3)} GB"),
    ]
    server = [
        ("Port", f"{port}  ({'in use' if _port_in_use(port) else 'free'})"),
        ("Listens on", f"{host}" + ("" if host in ("127.0.0.1", "localhost", "::1") else "  <- reachable from other computers")),
        ("Encrypted connection (TLS)", "on" if tls else "off"),
        ("Answers on this computer", _answers(port, tls) if _port_in_use(port) else "no (nothing listening)"),
        ("Behind a proxy or tunnel", "on" if cfg.get("behind_proxy") else "off"),
        ("Remote terminal", "on" if cfg.get("allow_remote_terminal") else "off"),
        ("Automatic updates", "on" if cfg.get("auto_update") else "off"),
    ]
    tools = []
    for name in ("git", "node", "npm", "winget") if platform.system() == "Windows" else ("git", "node", "npm"):
        found = find_program(name)
        tools.append((name, f"{tidy(found)} · {_first_line([found, '--version'])}" if found else "not found"))
    agents = []
    for command, label in AGENTS:
        found = find_program(command)
        agents.append((label, f"{tidy(found)} · {_first_line([found, '--version'])}" if found else "not found"))
    sections = [("Loro", loro), ("Data folder", data), ("Server", server), ("Programs", tools), ("Agents", agents)]
    if network:
        sections.append(("Network", [("Can reach github.com (updates)", _github_reachable())]))
    problems = _recent_problems(data_dir)
    sections.append((f"Last warnings and errors in the log ({len(problems)})", [("", line) for line in problems] or [("", "none")]))
    return sections


def render(sections: list[tuple[str, list[tuple[str, str]]]]) -> str:
    out = ["Loro doctor", "=" * 11]
    for title, rows in sections:
        out += ["", f"## {title}"]
        for label, value in rows:
            out.append(f"{label + ':':34} {value}" if label else f"  {value}")
    out += ["", "Paste all of this in your issue (nothing private is in it). / Pégalo entero en tu issue (no lleva nada privado)."]
    return "\n".join(out)


def run(argv: list[str]) -> int:
    """`loro doctor [--json] [--no-network]`"""
    if any(arg in ("-h", "--help") for arg in argv):
        print(__doc__.strip().splitlines()[0] + "\n\nOptions: --json (machine-readable), --no-network (do not test GitHub).")
        return 0
    sections = collect(network="--no-network" not in argv)
    if "--json" in argv:
        print(json.dumps({title: dict(rows) if all(label for label, _ in rows) else [value for _, value in rows]
                          for title, rows in sections}, ensure_ascii=False, indent=2))
    else:
        print(render(sections))
    return 0
