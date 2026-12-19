"""Running Git for the routes: one command with a time limit, and the repository root of a folder."""

from __future__ import annotations

import asyncio
from pathlib import Path

from . import i18n
from .engines import process_group_kwargs, terminate_process_tree
from .git_safe import NO_FSMONITOR, hardened, safe_args

# Exit codes for what Git itself never returns, as the shell uses them: it could not start, or ran out of time.
GIT_NOT_STARTED = 127
GIT_TIMED_OUT = 124


async def run_git(target_dir: Path, *git_args: str, timeout: int = 15) -> tuple[int, str, str]:
    """(exit code, stdout, stderr). Git's own failures keep its code; if it could not start the code is
    GIT_NOT_STARTED, and if it ran out of time it is stopped (with whatever it started) and the code is
    GIT_TIMED_OUT. Either way the reason is in stderr."""
    try:
        # Reading the repository's config is Git too: off the event loop and with a short limit of its own. If it does not
        # answer, the command goes on with the options that need no reading; the command itself then times out as usual.
        options = await asyncio.wait_for(asyncio.to_thread(hardened, target_dir, git_args), timeout=min(3.0, timeout / 2))
    except TimeoutError:
        options = [*NO_FSMONITOR, *safe_args(git_args)]
    try:
        proc = await asyncio.create_subprocess_exec(
            "git",
            "-C",
            str(target_dir),
            *options,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            **process_group_kwargs(),  # its own group: ssh or a credential helper go with it on a timeout
        )
    except (OSError, ValueError) as exc:  # not installed, not executable, or arguments the system refuses
        return GIT_NOT_STARTED, "", i18n.t("Could not start Git: {}", exc)
    try:
        out_b, err_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except TimeoutError:
        await terminate_process_tree(proc, grace_seconds=1.0)
        return GIT_TIMED_OUT, "", i18n.t("Git took too long ({}s)", timeout)
    return (
        proc.returncode or 0,
        out_b.decode("utf-8", errors="replace"),
        err_b.decode("utf-8", errors="replace"),
    )


async def git_toplevel(directory: Path) -> Path:
    """Repository root of `directory`; `git status` paths are always relative to it."""
    rc, out, _ = await run_git(directory, "rev-parse", "--show-toplevel", timeout=10)
    return Path(out.strip()) if rc == 0 and out.strip() else directory
