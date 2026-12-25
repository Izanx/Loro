"""Subprocess helpers for agent runs and Docker status."""

from __future__ import annotations

import asyncio
import json
import os
import platform
import shutil
import signal
import struct
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

from .stream_lines import read_line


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
        line = await asyncio.wait_for(read_line(stream), silence_seconds)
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


def _process_table() -> list[tuple[int, int, int]]:
    """(pid, parent, group) of every process, from `ps` (the same call on macOS and Linux)."""
    try:
        listing = subprocess.run(["ps", "-axo", "pid=,ppid=,pgid="], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10,
                                 check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    table = []
    for row in listing.splitlines():
        fields = row.split()
        if len(fields) == 3 and all(field.isdigit() for field in fields):
            table.append((int(fields[0]), int(fields[1]), int(fields[2])))
    return table


def _descendants(root: int) -> list[tuple[int, int]]:
    """(pid, group) of everything the process started, however deep, while it is alive."""
    table = _process_table()
    children: dict[int, list[tuple[int, int]]] = {}
    for pid, parent, group in table:
        children.setdefault(parent, []).append((pid, group))
    found: list[tuple[int, int]] = []
    pending = [root]
    while pending:
        for pid, group in children.get(pending.pop(), []):
            found.append((pid, group))
            pending.append(pid)
    return found


RUN_MARK_VARIABLE = "LORO_RUN_MARK"


def marked_environment(env: dict[str, str]) -> tuple[dict[str, str], str]:
    """`env` plus a token that only this run has. Whatever the agent starts inherits it, even a command that left the
    session and the group of its CLI and lost its parent (`setsid`, `nohup … &`), so it can be found again to be stopped.
    POSIX only: Windows has nothing to look the token up with (and `taskkill /T` already walks the tree)."""
    if os.name != "posix":
        return env, ""
    mark = uuid.uuid4().hex
    return {**env, RUN_MARK_VARIABLE: mark}, mark


def _has_mark(pid: int, mark: str) -> bool:
    """Whether the environment of the process carries the token. Linux reads `/proc`; macOS asks the kernel
    (KERN_PROCARGS2). The kernel does not tell the environment of the programs Apple protects (`/bin/sleep`, `sh`…):
    a command the agent starts through one of those is not found by this, but what it starts is."""
    needle = f"{RUN_MARK_VARIABLE}={mark}".encode()
    try:
        if sys.platform.startswith("linux"):
            with open(f"/proc/{pid}/environ", "rb") as environ:
                return needle in environ.read()
        if sys.platform == "darwin":
            import ctypes
            import ctypes.util
            libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
            names = (ctypes.c_int * 3)(1, 49, pid)  # CTL_KERN, KERN_PROCARGS2
            size = ctypes.c_size_t(0)
            if libc.sysctl(names, 3, None, ctypes.byref(size), None, 0) != 0 or size.value <= struct.calcsize("i"):
                return False
            buffer = ctypes.create_string_buffer(size.value)
            if libc.sysctl(names, 3, buffer, ctypes.byref(size), None, 0) != 0:
                return False
            return needle in buffer.raw[: size.value]
    except (OSError, ValueError, AttributeError):
        pass
    return False


def _leftovers(session_id: int, known: list[tuple[int, int]], mark: str = "") -> list[int]:
    """What the agent left behind, other than this server: what carries the token of the run, whatever still belongs to
    the session of its CLI (a command moved to a group of its own, or that lost its parent, keeps it unless it calls
    `setsid`), and the descendants seen before the CLI was stopped with whatever is still in their groups (Claude Code
    runs each command under a shell of a session of its own, so only looking at its parent tells)."""
    mine, my_group = os.getpid(), os.getpgrp()
    groups = {group for _, group in known if group > 1 and group != my_group}
    wanted = {pid for pid, _ in known}
    found = []
    for pid, _, group in _process_table():
        if pid == mine or pid <= 1:
            continue
        try:
            if pid in wanted or group in groups or os.getsid(pid) == session_id or (mark and _has_mark(pid, mark)):
                found.append(pid)
        except OSError:
            continue  # it ended meanwhile, or is not ours to look at
    return found


async def snapshot_descendants(pid: int) -> list[tuple[int, int]]:
    """What the process has started so far, to be stopped with `kill_session_leftovers` after it is. Taken before the
    process is stopped: afterwards its children have lost their parent and nothing links them to it any more."""
    if os.name != "posix":
        return []
    return await asyncio.to_thread(_descendants, pid)


def _signal_all(pids: list[int], sig: int) -> list[int]:
    """Send `sig` to each; the pids that were still there."""
    alive = []
    for pid in pids:
        try:
            os.kill(pid, sig)
            alive.append(pid)
        except OSError:
            pass
    return alive


async def kill_session_leftovers(session_id: int, known: list[tuple[int, int]] | None = None, mark: str = "",
                                 grace_seconds: float = 1.5) -> int:
    """Stop what the agent left running after its CLI (SIGTERM, a short grace, then SIGKILL). Only for a turn the user
    stopped or that was cut: after a normal end an agent may leave a dev server on purpose.
    `session_id` is the CLI's own pid (it runs as the leader of a session); `known` the `snapshot_descendants` of it;
    `mark` the token of `marked_environment`.
    Windows has no sessions to look through (and `taskkill /T` already walks the tree), so nothing is done there.
    Returns how many processes were found."""
    if os.name != "posix" or session_id <= 1 or session_id == os.getsid(0):
        return 0  # never the server's own session
    found = await asyncio.to_thread(_leftovers, session_id, known or [], mark)
    if not found:
        return 0
    alive = _signal_all(found, signal.SIGTERM)
    deadline = asyncio.get_running_loop().time() + grace_seconds
    while alive and asyncio.get_running_loop().time() < deadline:
        await asyncio.sleep(0.1)
        alive = _signal_all(alive, 0)
    _signal_all(alive, signal.SIGKILL)
    return len(found)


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
