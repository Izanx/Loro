"""How Loro runs a project's recipe (`npm test`, `./gradlew test`…): one launcher per system.

MP84-02: the recipes are written for the system's own shell. A fixed `/bin/sh` does not exist on Windows, so the test, lint
and build of every task never ran there. Windows uses `cmd.exe`, with the names its tools have (`gradlew.bat`, `python`)."""

from __future__ import annotations

import shlex
import subprocess
import sys
from typing import Any

WINDOWS = sys.platform == "win32"
GRADLEW = "gradlew.bat" if WINDOWS else "./gradlew"
PYTHON = "python" if WINDOWS else "python3"


def run_shell(command: str, **kwargs: Any) -> subprocess.CompletedProcess[Any]:
    """`subprocess.run` of `command` as a line for the system's shell (`kwargs` are `subprocess.run`'s).

    On Windows the whole line goes to `cmd.exe` as TEXT (`shell=True`): as a list, Python escapes the quotes with backslashes
    and `cmd.exe` does not understand them («"C:\\Program Files\\x.exe" --a» broke)."""
    if WINDOWS:
        return subprocess.run(command, shell=True, **kwargs)  # noqa: S602 - the line is the project's own recipe, shown to the owner
    return subprocess.run(["/bin/sh", "-c", command], **kwargs)


def venv_python(venv: str) -> str:
    """The Python of a virtual environment inside the project, as a command."""
    return f"{venv}\\Scripts\\python.exe" if WINDOWS else f"{venv}/bin/python"


def in_folder(folder: str, command: str) -> str:
    """`command` run from `folder` (relative to the project) without changing the folder of the caller."""
    if WINDOWS:
        return f'cd /d "{folder}" && {command}'
    return f"(cd {shlex.quote(folder)} && {command})"
