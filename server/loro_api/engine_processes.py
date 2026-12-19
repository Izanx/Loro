"""Subprocess helpers for agent runs and Docker status."""

from __future__ import annotations

import asyncio
import json
import os
import platform
import shutil
import signal
import subprocess
from pathlib import Path
from typing import Any


def subprocess_kwargs() -> dict[str, Any]:
    if platform.system() == "Windows":
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)}
    return {}


_CMD_UNSAFE = frozenset('\n\r"%&|<>^')


def cmd_script_unsafe(args: list[str]) -> bool:
    """Windows: a `.cmd`/`.bat` program is run by `cmd.exe`, which reads `&`, `|`, `%VAR%`, quotes and line ends in the
    arguments as commands. A text that may come from an agent must never travel that way (MP84-05)."""
    if platform.system() != "Windows" or not args or not str(args[0]).lower().endswith((".cmd", ".bat")):
        return False
    return any(_CMD_UNSAFE & set(str(arg)) for arg in args[1:])


_NEW_CONSOLE, _DETACHED = 0x00000010, 0x00000008
_hidden_consoles = False


def hide_console_windows() -> None:
    """Windows: every process this server starts (git, gh, npm…) runs without a console window of its own.

    A server started without a console (autostart, `Loro.exe`) otherwise flashes a window for each one (MP84-04).
    Done once, for the whole process, because there are dozens of call sites; asking for a console or for a
    detached process on purpose is respected.
    """
    global _hidden_consoles
    if platform.system() != "Windows" or _hidden_consoles:
        return
    _hidden_consoles = True
    original = subprocess.Popen.__init__
    no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

    def init(self: Any, *args: Any, **kwargs: Any) -> None:
        flags = kwargs.get("creationflags", 0) or 0
        if not flags & (_NEW_CONSOLE | _DETACHED):
            kwargs["creationflags"] = flags | no_window
        original(self, *args, **kwargs)

    subprocess.Popen.__init__ = init  # type: ignore[method-assign]


def process_group_kwargs() -> dict[str, Any]:
    """Subprocess kwargs that isolate long-running agent runs in their own process group."""
    if platform.system() == "Windows":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200
        )
        return {"creationflags": flags}
    return {"start_new_session": True}


async def read_run_lines(stream: Any, silence_seconds: float) -> Any:
    """Lines of an agent's output until it ends. A turn has no total time limit: it is only cut when the agent
    goes `silence_seconds` without writing anything, which means it is stuck."""
    while True:
        line = await asyncio.wait_for(stream.readline(), silence_seconds)
        if not line:
            return
        yield line


def option_value(value: str | None) -> str:
    """A value that goes after an option of an engine's command line: one that starts with `-` would be read as another
    option, so it is dropped (an empty string stands for «not given») (ORC-14)."""
    text = (value or "").strip()
    return "" if text.startswith("-") or "\x00" in text else text


async def read_limited(stream: Any, limit: int, *, tail: bool = False) -> bytes:
    """Everything a process writes is read (so it never blocks on a full pipe) but only `limit` bytes are kept:
    the beginning, or with `tail` the end. A command that prints gigabytes must not fill the server's memory."""
    kept = bytearray()

    def trim() -> None:
        if tail:
            del kept[: len(kept) - limit]
        else:
            del kept[limit:]

    while chunk := await stream.read(65536):
        kept += chunk
        if len(kept) > limit * 2:  # trim now and then, not at every chunk
            trim()
    if len(kept) > limit:
        trim()
    return bytes(kept)


def _group_alive(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


async def _kill_tree_windows(pid: int) -> None:
    """`taskkill /T /F`: the process and everything it started (Windows has no process groups to signal)."""
    try:
        killer = await asyncio.create_subprocess_exec(
            "taskkill", "/PID", str(pid), "/T", "/F",
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            **subprocess_kwargs(),
        )
        await asyncio.wait_for(killer.wait(), timeout=10)
    except (OSError, TimeoutError):
        pass  # the caller falls back to killing the leader


async def terminate_process_tree(proc: asyncio.subprocess.Process, grace_seconds: float = 3.0) -> None:
    """Terminate an agent process and its child process group cleanly across OSes.

    On POSIX the whole group is the target, not only the leader: servers and tools the agent started keep
    running after the leader exits, and one that ignores SIGTERM gets SIGKILL after the grace period (ORC-15)."""
    if os.name != "posix":
        if proc.returncode is None:
            await _kill_tree_windows(proc.pid)  # the agent's children too: terminate() would leave them running
            try:
                await asyncio.wait_for(proc.wait(), timeout=grace_seconds)
            except TimeoutError:
                proc.kill()
                await proc.wait()
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        if proc.returncode is None:
            await proc.wait()
        return
    except Exception:
        if proc.returncode is None:
            proc.terminate()
    deadline = asyncio.get_running_loop().time() + grace_seconds
    while _group_alive(proc.pid) and asyncio.get_running_loop().time() < deadline:
        await asyncio.sleep(0.05)
    if _group_alive(proc.pid):
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except Exception:
            if proc.returncode is None:
                proc.kill()
    if proc.returncode is None:
        await proc.wait()


def agy_env() -> dict[str, str]:
    env = os.environ.copy()
    for var in ("_MEIPASS2", "DYLD_LIBRARY_PATH", "DYLD_FRAMEWORK_PATH", "LD_LIBRARY_PATH", "PYTHONHOME", "PYTHONPATH"):
        env.pop(var, None)
    home = str(Path.home())
    env.setdefault("HOME", home)
    if os.name == "posix":
        env["SSH_CONNECTION"] = "1"
    return env


async def get_docker_containers() -> list[dict[str, str]]:
    docker_bin = shutil.which("docker")
    if not docker_bin:
        return []
    try:
        proc = await asyncio.create_subprocess_exec(
            docker_bin,
            "ps",
            "--format",
            "{{json .}}",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            **subprocess_kwargs(),
        )
        out_b, _ = await asyncio.wait_for(proc.communicate(), timeout=4.0)
        if proc.returncode != 0:
            return []
        containers = []
        for line in out_b.decode("utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
                containers.append({
                    "name": item.get("Names", ""),
                    "image": item.get("Image", ""),
                    "status": item.get("Status", ""),
                    "ports": item.get("Ports", ""),
                })
            except json.JSONDecodeError:
                continue
        return containers
    except Exception:
        return []
