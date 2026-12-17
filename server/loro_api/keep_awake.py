"""The Mac must not go to idle sleep while an agent is working (AUT-13): the run would freeze."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager

CAFFEINATE = "/usr/bin/caffeinate"


@contextmanager
def keep_awake() -> Iterator[None]:
    """Hold off idle sleep until the block ends. Does nothing outside macOS; the display may still sleep."""
    holder: subprocess.Popen[bytes] | None = None
    if sys.platform == "darwin" and os.path.exists(CAFFEINATE):
        try:  # `-w`: if the server dies, caffeinate ends with it
            holder = subprocess.Popen([CAFFEINATE, "-i", "-w", str(os.getpid())])
        except OSError:
            holder = None
    try:
        yield
    finally:
        if holder is not None:
            holder.terminate()
            holder.wait()


_LINUX_HOLD = (
    "import os, sys, time\n"
    "parent = int(sys.argv[1])\n"
    "while True:\n"
    "    try:\n"
    "        os.kill(parent, 0)\n"
    "    except OSError:\n"
    "        break\n"
    "    time.sleep(5)\n"
)
_ES_CONTINUOUS = 0x80000000
_ES_SYSTEM_REQUIRED = 0x00000001


class AwakeHolder:
    """Keeps the computer from going to idle sleep for as long as the server runs (the «Keep awake» setting).

    The screens may still turn off: only the system (network, disk, this server) stays up. Each system has its own way:
    macOS `caffeinate -i`, Windows `SetThreadExecutionState` without the display flag, Linux `systemd-inhibit`.
    Closing the lid or choosing «Sleep» by hand still suspends the computer.
    """

    def __init__(self) -> None:
        self._process: subprocess.Popen[bytes] | None = None
        self._thread: threading.Thread | None = None
        self._release = threading.Event()
        self._lock = threading.Lock()

    @staticmethod
    def available() -> bool:
        """Whether this computer has a way to hold off sleep."""
        if sys.platform == "darwin":
            return os.path.exists(CAFFEINATE)
        if sys.platform == "win32":
            return True
        return sys.platform.startswith("linux") and shutil.which("systemd-inhibit") is not None

    def active(self) -> bool:
        with self._lock:
            if self._process is not None:
                return self._process.poll() is None
            return self._thread is not None and self._thread.is_alive()

    def apply(self, enabled: bool) -> bool:
        """Start or stop holding according to the setting (it also revives a holder that died). Returns `active()`."""
        with self._lock:
            if not enabled:
                self._stop()
            elif not self._running():
                self._stop()
                self._start()
            return self._running()

    def stop(self) -> None:
        with self._lock:
            self._stop()

    def _running(self) -> bool:
        if self._process is not None:
            return self._process.poll() is None
        return self._thread is not None and self._thread.is_alive()

    def _start(self) -> None:
        if not self.available():
            return
        if sys.platform == "win32":
            self._release.clear()
            self._thread = threading.Thread(target=self._hold_windows, name="loro-keep-awake", daemon=True)
            self._thread.start()
            return
        if sys.platform == "darwin":
            command = [CAFFEINATE, "-i", "-w", str(os.getpid())]
        else:
            command = ["systemd-inhibit", "--what=idle:sleep", "--who=Loro", "--why=Loro server is running",
                       "--mode=block", sys.executable, "-c", _LINUX_HOLD, str(os.getpid())]
        try:  # the holder ends on its own if the server dies
            self._process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                             stderr=subprocess.DEVNULL)
        except OSError:
            self._process = None

    def _stop(self) -> None:
        process, self._process = self._process, None
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        thread, self._thread = self._thread, None
        if thread is not None:
            self._release.set()
            thread.join(timeout=3)

    def _hold_windows(self) -> None:
        """The state belongs to the thread that sets it, so this one lives until it is told to let go."""
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        kernel32.SetThreadExecutionState(_ES_CONTINUOUS | _ES_SYSTEM_REQUIRED)
        try:
            self._release.wait()
        finally:
            kernel32.SetThreadExecutionState(_ES_CONTINUOUS)
