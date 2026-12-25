"""Start and stop the headless Chrome (and the servers) of the test scripts without leaving processes behind.

Chrome is a tree: a browser process and helpers (GPU, network, one per page). Stopping only the main process, or
killing it with SIGKILL, leaves the helpers running forever; a script cut off before its `finally` leaves all of it.
So: each one starts in its own process group, `stop` ends the whole group (SIGTERM, a wait, SIGKILL), an `atexit`
hook does it again if the script ends in another way, and `sweep` clears what an earlier cut-off run left behind.
"""

from __future__ import annotations

import atexit
import os
import signal
import subprocess
import tempfile
import time
from typing import Any

PROFILE_PREFIX = "loro-chrome-"
# Profile folders the scripts used before this helper (so what they left is still swept).
LEGACY_PREFIXES = ("lo_chrome_", "nocturna_chrome_")


def profile_dir() -> str:
    """A profile folder whose name tells `sweep` it is ours."""
    return tempfile.mkdtemp(prefix=PROFILE_PREFIX)


def start(args: list[str], **kwargs: Any) -> subprocess.Popen[bytes]:
    """Run `args` as the leader of its own process group, stopped for sure when this script ends."""
    kwargs.setdefault("stdout", subprocess.DEVNULL)
    kwargs.setdefault("stderr", subprocess.DEVNULL)
    proc = subprocess.Popen(args, start_new_session=True, **kwargs)  # noqa: S603
    atexit.register(stop, proc)
    return proc


def stop(proc: subprocess.Popen[bytes] | None, grace: float = 5.0) -> None:
    """End the process and everything it started. Safe to call twice."""
    if proc is None:
        return
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)  # the group: its helpers too (the leader's pid is the group id)
        except (ProcessLookupError, PermissionError):
            break
        deadline = time.monotonic() + (grace if sig == signal.SIGTERM else 2.0)
        while time.monotonic() < deadline and _group_alive(proc.pid):
            time.sleep(0.05)
        if not _group_alive(proc.pid):
            break
    try:
        proc.wait(timeout=2)
    except subprocess.TimeoutExpired:
        pass


def _group_alive(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def orphans(ps_output: str, own_pid: int | None = None) -> list[int]:
    """The processes of `ps -axo pid=,ppid=,command=` that an earlier run left: the parent is gone (init, pid 1) and the
    command line holds one of our profile folders; and the helpers of those, whose parent is one of them."""
    marks = (PROFILE_PREFIX, *LEGACY_PREFIXES)
    ours: dict[int, int] = {}
    for line in ps_output.splitlines():
        parts = line.split(None, 2)
        if len(parts) < 3 or not parts[0].isdigit() or not parts[1].isdigit():
            continue
        pid, ppid, command = int(parts[0]), int(parts[1]), parts[2]
        if pid != own_pid and "--user-data-dir=" in command and any(mark in command for mark in marks):
            ours[pid] = ppid
    found = {pid for pid, ppid in ours.items() if ppid == 1}
    grew = True
    while grew:  # a helper of an orphan is an orphan too
        grew = False
        for pid, ppid in ours.items():
            if pid not in found and ppid in found:
                found.add(pid)
                grew = True
    return sorted(found)


def sweep() -> int:
    """End the Chrome left running by a run that was cut off. Returns how many processes it found."""
    try:
        listing = subprocess.run(["ps", "-axo", "pid=,ppid=,command="], capture_output=True, text=True,
                                 timeout=10, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return 0
    pids = orphans(listing, os.getpid())
    for sig in (signal.SIGTERM, signal.SIGKILL):
        alive = []
        for pid in pids:
            try:
                os.kill(pid, sig)
                alive.append(pid)
            except OSError:
                pass
        if not alive:
            break
        time.sleep(1.0)
        pids = alive
    return len(pids)
