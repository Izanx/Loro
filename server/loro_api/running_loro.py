"""The Loro that was already running when the installer finished: repeating the install command is how one updates, and the
old process would go on with its old code while it serves the new web files (review 0.9.0, I-2)."""

from __future__ import annotations

import json
import os
import ssl
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

import psutil

from . import __version__
from .autostart import APP_ID

STOP_SECONDS = 20.0
SERVICE = "loro-api.service"


def read_status(port: int, token: str) -> dict[str, Any]:
    """`/status` of the server on this computer, or {} when it does not answer to this configuration's key."""
    context = ssl._create_unverified_context()  # noqa: S323 - this very computer
    for scheme in ("http", "https"):
        request = urllib.request.Request(f"{scheme}://127.0.0.1:{port}/status", headers={"Authorization": f"Bearer {token}"})  # noqa: S310
        try:
            with urllib.request.urlopen(request, timeout=10, context=context) as reply:  # noqa: S310
                data = json.loads(reply.read())
                return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            continue
    return {}


def _server_pid(data_dir: Path, port: int) -> int:
    """The process number in the lock file; Windows lets nobody read it while the server holds it: whoever has the port."""
    try:
        return int((data_dir / ".loro.lock").read_text(encoding="utf-8").strip())
    except PermissionError:
        for link in psutil.net_connections(kind="tcp"):
            if link.status == psutil.CONN_LISTEN and link.laddr and link.laddr.port == port and link.pid:
                return int(link.pid)
        raise


def own_process(data_dir: Path, port: int) -> psutil.Process | None:
    """The server of this data folder, only when it runs from this same installation (not the packaged app, nor a checkout)."""
    try:
        process = psutil.Process(_server_pid(data_dir, port))
        command = process.cmdline()
    except (OSError, ValueError, psutil.Error):
        return None
    # Homebrew's Python shows its own path instead of the environment's: `-m loro_api` is what tells it.
    ours = any(part.startswith(sys.prefix) for part in command) or ("-m" in command and "loro_api" in command)
    return process if ours else None


def _supervisor_restart(process: psutil.Process) -> list[str]:
    """The command that restarts it when the system keeps it running, or [] when nobody does."""
    if sys.platform == "darwin":
        try:
            managed = process.environ().get("XPC_SERVICE_NAME") == APP_ID
        except psutil.Error:
            return []
        return ["launchctl", "kickstart", "-k", f"gui/{os.getuid()}/{APP_ID}"] if managed else []
    if sys.platform.startswith("linux"):
        try:
            shown = subprocess.run(["systemctl", "--user", "show", "-p", "MainPID", "--value", SERVICE],
                                   capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10)
        except (OSError, subprocess.SubprocessError):
            return []
        main = shown.stdout.strip()
        try:
            family = {process.pid, process.ppid()}  # the packaged program is a child of its own launcher
        except psutil.Error:
            return []
        return ["systemctl", "--user", "restart", SERVICE] if main.isdigit() and int(main) in family else []
    return []


def refresh(port: int, token: str, data_dir: Path, wait: float = 90.0) -> str:
    """What to do about the server that already answers:
    "current" (same version), "busy" and "other" (an older one that must not be touched: the owner restarts it),
    "restarted" (the system started the new one) or "stopped" (it is gone: start the new one)."""
    status = read_status(port, token)
    if str(status.get("server_version") or "") == __version__:
        return "current"
    process = own_process(data_dir, port)
    if process is None or not status:
        return "other"
    if status.get("runs") or status.get("busy"):
        return "busy"
    command = _supervisor_restart(process)
    if command:
        try:
            done = subprocess.run(command, capture_output=True, timeout=60)
        except (OSError, subprocess.SubprocessError):
            return "other"
        deadline = time.monotonic() + wait
        while done.returncode == 0 and time.monotonic() < deadline:
            if str(read_status(port, token).get("server_version") or "") == __version__:
                return "restarted"
            time.sleep(0.5)
        return "other"
    try:
        process.terminate()
        process.wait(STOP_SECONDS)
    except psutil.NoSuchProcess:
        pass
    except psutil.Error:
        return "other"
    return "stopped"
