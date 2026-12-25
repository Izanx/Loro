"""Manage named interactive terminal processes independently of client connections.

A console is a real terminal: a pseudo-terminal on macOS and Linux, and ConPTY (through pywinpty) on Windows, so
both get tabs, Ctrl+C, resizing and full-screen programs.
"""

from __future__ import annotations

import base64
import codecs
import functools
import os
import shutil
import signal
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any
from uuid import uuid4

from . import i18n

MAX_SCROLLBACK = 300_000
MAX_PER_PROJECT = 8  # consoles open at once in one project (each one is a pty, a thread and its scrollback)
MAX_TOTAL = 24
FINISHED_KEEP_SECONDS = 600  # a console whose shell ended is kept this long so its last output can be read
HANGUP_GRACE_SECONDS = 3.0
# A command that ran at least this long is worth a notice when it ends.
LONG_COMMAND_SECONDS = 10


@functools.cache
def supported() -> bool:
    if os.name == "posix":
        return hasattr(os, "posix_spawn")
    if os.name == "nt":
        try:
            import winpty  # noqa: F401 - pywinpty: ConPTY, Windows 10 1809 and later
        except ImportError:
            return False
        return True
    return False


def open_session(project: Path, name: str) -> TerminalSession:
    return WindowsTerminal(project, name) if os.name == "nt" else PosixTerminal(project, name)


class TerminalSession:
    """What every console has, whatever the system: its output kept for clients and its activity."""

    pid: int

    def __init__(self, project: Path, name: str) -> None:
        self.id = uuid4().hex
        self.project = project
        self.name = name
        self._lock = threading.Lock()
        self._chunks: deque[str] = deque()
        self._offset = 0
        self._size = 0
        self.returncode: int | None = None
        self.ended_at = 0.0
        self.finished = 0  # long commands that have ended, so clients can tell a new one
        self._busy_since: float | None = None

    def _append(self, text: str) -> None:
        if not text:
            return
        with self._lock:
            self._chunks.append(text)
            self._size += len(text)
            while self._size > MAX_SCROLLBACK:
                discarded = len(self._chunks.popleft())
                self._size -= discarded
                self._offset += discarded

    def describe(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "running": self.returncode is None,
            "returncode": self.returncode,
            "busy": self.busy(),
            "finished": self.finished,
        }

    def busy(self) -> bool:
        """Whether a command is in the foreground, rather than the shell waiting at its prompt."""
        raise NotImplementedError

    def write(self, text: str) -> bool:
        """Sends input; true if it went to the shell's prompt (so it is a command, not an answer to one)."""
        raise NotImplementedError

    def resize(self, rows: int, columns: int) -> None:
        raise NotImplementedError

    def stop(self) -> None:
        raise NotImplementedError

    def tick(self, now: float) -> bool:
        """Follows the foreground command; true once when a long one has just ended."""
        if self.busy():
            if self._busy_since is None:
                self._busy_since = now
            return False
        since, self._busy_since = self._busy_since, None
        if since is None or now - since < LONG_COMMAND_SECONDS:
            return False
        self.finished += 1
        return True

    def read(self, cursor: int) -> dict[str, Any]:
        with self._lock:
            end = self._offset + self._size
            start = max(0, cursor - self._offset)
            output = "".join(self._chunks)[start:] if cursor < end else ""
            return {
                **self.describe(),
                "text": output,
                "cursor": end,
                "reset": cursor < self._offset,
            }


class PosixTerminal(TerminalSession):
    def __init__(self, project: Path, name: str) -> None:
        import fcntl
        import pty
        import struct
        import termios

        super().__init__(project, name)
        self._master, slave = pty.openpty()
        shell = os.environ.get("SHELL") or "/bin/sh"
        slave_path = os.ttyname(slave)
        # Reopen the slave after setsid, so the shell gets a controlling terminal.
        actions = [
            (os.POSIX_SPAWN_OPEN, 0, slave_path, os.O_RDWR, 0),
            (os.POSIX_SPAWN_DUP2, 0, 1),
            (os.POSIX_SPAWN_DUP2, 0, 2),
        ]
        try:
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
            self.pid = os.posix_spawn(
                "/bin/sh",
                [
                    "/bin/sh",
                    "-c",
                    'cd -- "$1" && exec "$2" -i',
                    "loro-terminal",
                    str(project),
                    shell,
                ],
                {**os.environ, "TERM": "xterm-256color", "COLORTERM": "truecolor"},
                file_actions=actions,
                setsid=True,
            )
        except BaseException:
            os.close(self._master)
            raise
        finally:
            os.close(slave)
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self) -> None:
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        try:
            while True:
                data = os.read(self._master, 16_384)
                if not data:
                    break
                self._append(decoder.decode(data))
        except OSError:
            pass  # The PTY reports EIO on some hosts when its last slave closes.
        finally:
            self._append(decoder.decode(b"", final=True))
            _, status = os.waitpid(self.pid, 0)
            with self._lock:
                os.close(self._master)
                self._master = -1
                self.returncode = os.waitstatus_to_exitcode(status)
                self.ended_at = time.monotonic()

    def busy(self) -> bool:
        """Whether a command is in the foreground, rather than the shell waiting at its prompt."""
        try:
            return self._master >= 0 and self.returncode is None and os.tcgetpgrp(self._master) != self.pid
        except OSError:
            return False

    def write(self, text: str) -> bool:
        """Sends input; true if it went to the shell's prompt (so it is a command, not an answer to one)."""
        data = text.encode("utf-8")
        at_prompt = not self.busy()
        with self._lock:
            if self._master < 0:
                raise ValueError(i18n.t("The terminal has already ended."))
            while data:
                data = data[os.write(self._master, data) :]
        return at_prompt

    def resize(self, rows: int, columns: int) -> None:
        import fcntl
        import struct
        import termios

        with self._lock:
            if self._master >= 0:
                fcntl.ioctl(
                    self._master, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0)
                )

    def stop(self) -> None:
        with self._lock:
            if self.returncode is not None:
                return
            groups = {self.pid}
            if self._master >= 0:
                try:
                    group = os.tcgetpgrp(self._master)
                    if group > 0:
                        groups.add(group)
                except OSError:
                    pass
            for group in groups:
                try:
                    os.killpg(group, signal.SIGHUP)
                except ProcessLookupError:
                    pass
        # A shell with `trap '' HUP` ignores it: after the grace period the groups get SIGKILL (FSG-16).
        timer = threading.Timer(HANGUP_GRACE_SECONDS, self._kill_groups, args=(groups,))
        timer.daemon = True
        timer.start()

    def _kill_groups(self, groups: set[int]) -> None:
        if self.returncode is not None:
            return
        for group in groups:
            try:
                os.killpg(group, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass


def windows_shell() -> list[str]:
    """PowerShell 7 when it is installed, Windows PowerShell otherwise, both told to speak UTF-8 so accents and the
    output of older programs (which follow the console's code page) arrive intact. The setup goes encoded: given as
    plain -Command, the console prints it above the first prompt."""
    shell = shutil.which("pwsh") or shutil.which("powershell") or "powershell.exe"
    setup = ("chcp 65001 > $null; [Console]::OutputEncoding = [Text.Encoding]::UTF8; "
             "[Console]::InputEncoding = [Text.Encoding]::UTF8; $OutputEncoding = [Text.Encoding]::UTF8")
    return [shell, "-NoLogo", "-NoExit", "-EncodedCommand", base64.b64encode(setup.encode("utf-16-le")).decode("ascii")]


class WindowsTerminal(TerminalSession):
    """A console on Windows: the shell in a ConPTY, so Ctrl+C, colours and resizing work as in a real terminal."""

    def __init__(self, project: Path, name: str) -> None:
        from winpty import PtyProcess

        super().__init__(project, name)
        self._open = True
        env = {**os.environ, "TERM": "xterm-256color", "COLORTERM": "truecolor"}
        # A list, not a command line: pywinpty splits a string keeping the quotes, so «C:\Program Files\…\pwsh.exe»
        # (where PowerShell 7 installs by default) was not found (REV10-A8).
        self._proc = PtyProcess.spawn(windows_shell(), cwd=str(project), env=env, dimensions=(24, 80))
        self.pid = int(self._proc.pid)
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self) -> None:
        try:
            while True:
                try:
                    self._append(self._proc.read(16_384))
                except EOFError:
                    break
        except OSError:
            pass
        finally:
            for _ in range(50):  # the output ends a moment before the process does
                if not self._proc.isalive():
                    break
                time.sleep(0.1)
            status = self._proc.exitstatus
            with self._lock:
                self._open = False
                self.returncode = int(status) if status is not None else -1
                self.ended_at = time.monotonic()
            try:
                self._proc.close(force=True)  # its pipes to ConPTY, or they are left open until collected
            except Exception:  # noqa: BLE001 - already closed
                pass

    def _children(self) -> list[Any]:
        import psutil

        try:
            return [child for child in psutil.Process(self.pid).children(recursive=True)
                    if child.name().lower() != "conhost.exe"]
        except psutil.Error:
            return []

    def busy(self) -> bool:
        # Windows has no foreground process group: a program the shell started is the command in the foreground.
        return self._open and self.returncode is None and bool(self._children())

    def write(self, text: str) -> bool:
        at_prompt = not self.busy()
        with self._lock:
            if not self._open:
                raise ValueError(i18n.t("The terminal has already ended."))
            self._proc.write(text)
        return at_prompt

    def resize(self, rows: int, columns: int) -> None:
        with self._lock:
            if self._open:
                self._proc.setwinsize(rows, columns)

    def stop(self) -> None:
        if self.returncode is not None:
            return
        for child in self._children():  # what the shell started goes too, not only the shell
            try:
                child.kill()
            except Exception:  # noqa: BLE001 - it may have ended on its own meanwhile
                pass
        try:
            self._proc.terminate(force=True)
        except Exception:  # noqa: BLE001 - already gone
            pass


class TerminalWorkspace:
    def __init__(self) -> None:
        self.sessions: dict[str, TerminalSession] = {}
        self.lock = threading.Lock()

    def _reap_finished(self) -> None:
        """Forget consoles whose shell ended a while ago (call with the lock held)."""
        now = time.monotonic()
        for session_id, session in list(self.sessions.items()):
            if session.returncode is not None and now - session.ended_at > FINISHED_KEEP_SECONDS:
                del self.sessions[session_id]

    def start(self, project: Path, name: str) -> dict[str, Any]:
        with self.lock:
            self._reap_finished()
            if sum(1 for s in self.sessions.values() if s.project == project) >= MAX_PER_PROJECT or len(self.sessions) >= MAX_TOTAL:
                raise ValueError(i18n.t("Too many consoles are open. Close one first."))
            terminal = open_session(project, name)
            self.sessions[terminal.id] = terminal
        return terminal.describe()

    def list(self, project: Path) -> list[dict[str, Any]]:
        with self.lock:
            return [
                session.describe()
                for session in self.sessions.values()
                if session.project == project
            ]

    def get(self, project: Path, session_id: str) -> TerminalSession:
        with self.lock:
            session = self.sessions.get(session_id)
            if session is None or session.project != project:
                raise FileNotFoundError("Terminal not found.")
            return session

    def tick(self, now: float) -> int:
        """How many long commands have ended since the last call."""
        with self.lock:
            sessions = list(self.sessions.values())
        return sum(session.tick(now) for session in sessions)

    def close(self, project: Path, session_id: str) -> None:
        session = self.get(project, session_id)
        with self.lock:
            self.sessions.pop(session_id, None)
        session.stop()

    def shutdown(self) -> None:
        with self.lock:
            sessions = list(self.sessions.values())
            self.sessions.clear()
        for session in sessions:
            session.stop()
