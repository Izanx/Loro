"""Starts Loro again as a new process (a restart inside the same process would keep running the old code in memory).

Two cases:
- Under a supervisor that restarts a failed job (the macOS login agent, the systemd user service) the server leaves with
  a failure code and the supervisor starts it again. A child started by hand would be killed with the service.
- Otherwise (a terminal, the Windows login entry, the tray) a small helper waits for this process to end and then starts
  the server again, detached from it.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

from .autostart import APP_ID
from .launch import server_command

RESTART_EXIT_CODE = 75  # EX_TEMPFAIL: "try again", and any non-zero code makes the supervisors restart the job

_HELPER = """
import json, subprocess, sys, time
pid, command, cwd = int(sys.argv[1]), json.loads(sys.argv[2]), sys.argv[3]
import psutil
deadline = time.time() + 90
while psutil.pid_exists(pid) and time.time() < deadline:
    time.sleep(0.3)
time.sleep(0.5)
kwargs = {"cwd": cwd, "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
if sys.platform == "win32":
    kwargs["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000  # detached, new group, no window
else:
    kwargs["start_new_session"] = True
subprocess.Popen(command, **kwargs)
"""


def supervised() -> bool:
    """Is a supervisor going to restart this process if it exits with a failure?"""
    if os.environ.get("XPC_SERVICE_NAME") == APP_ID:
        return True
    if not os.environ.get("INVOCATION_ID"):
        return False
    # A desktop's terminal is a systemd service too, and what is started in it inherits its INVOCATION_ID: systemd also
    # says which process it started itself (the packaged program is a child of that one).
    started = os.environ.get("SYSTEMD_EXEC_PID", "")
    return not started or started in (str(os.getpid()), str(os.getppid()))


def restart_command() -> list[str]:
    return [*server_command(windowless=True), *sys.argv[1:]]


def spawn_helper() -> None:
    """The helper that starts the server again once this process has gone."""
    kwargs: dict[str, object] = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if sys.platform == "win32":
        kwargs["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen(
        [sys.executable, "-c", _HELPER, str(os.getpid()), json.dumps(restart_command()), os.getcwd()], **kwargs)  # type: ignore[call-overload]


def restart_process() -> None:
    """Ends this process so that a new one starts: call it after the answer has been sent."""
    if supervised():
        os._exit(RESTART_EXIT_CODE)
        return  # never reached; keeps a test that replaces `_exit` from starting a helper
    spawn_helper()
    os._exit(0)
