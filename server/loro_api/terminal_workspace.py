"""Manage named interactive terminal processes independently of client connections."""

from __future__ import annotations

import codecs
import os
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


def supported() -> bool:
    return os.name == "posix" and hasattr(os, "posix_spawn")


class TerminalSession:
    def __init__(self, project: Path, name: str) -> None:
        import fcntl
        import pty
        import struct
        import termios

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
        try:
            return self._master >= 0 and self.returncode is None and os.tcgetpgrp(self._master) != self.pid
        except OSError:
            return False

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
            terminal = TerminalSession(project, name)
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
