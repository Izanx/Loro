"""Slash command catalog per engine and local zero-token Loro commands."""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
import signal
from pathlib import Path
from typing import Any

from . import git_workspace, i18n, spoken, system_limits
from .config import ServerConfig
from .engine_processes import read_limited
from .engines import process_group_kwargs, terminate_process_tree
from .git_safe import hardened
from .project_actions import actions_of_kind

ENGINE_SLASH_COMMANDS: dict[str, list[dict[str, str]]] = {
    "agy": [
        {"cmd": "/plan", "desc": i18n.mark("Plan step by step before running"), "kind": "engine"},
        {"cmd": "/compact", "desc": i18n.mark("Summarise the conversation in Antigravity"), "kind": "engine"},
        {"cmd": "/grill-me", "desc": i18n.mark("Quick interview to refine decisions"), "kind": "engine"},
        {"cmd": "/boost", "desc": i18n.mark("Maximum depth and rigorous checking"), "kind": "engine"},
        {"cmd": "/learn", "desc": i18n.mark("Keep a lesson for future sessions"), "kind": "engine"},
        {"cmd": "/goal", "desc": i18n.mark("Autonomous mode until the goal is met"), "kind": "engine"},
        {"cmd": "/teamwork", "desc": i18n.mark("Coordinate a team of agents on the project"), "kind": "engine"},
        {"cmd": "/browser", "desc": i18n.mark("Use Antigravity's built-in browser"), "kind": "engine"},
    ],
    "claude": [
        {"cmd": "/compact", "desc": i18n.mark("Compact the history in Claude Code"), "kind": "engine"},
        {"cmd": "/context", "desc": i18n.mark("See what fills the context of the conversation"), "kind": "engine"},
        {"cmd": "/cost", "desc": i18n.mark("See the usage and quota of the Claude account"), "kind": "engine"},
        {"cmd": "/mcp", "desc": i18n.mark("See and manage the MCP servers"), "kind": "engine"},
        {"cmd": "/review", "desc": i18n.mark("Review the changes or a pull request"), "kind": "engine"},
        {"cmd": "/security-review", "desc": i18n.mark("Review the pending changes for security problems"), "kind": "engine"},
        {"cmd": "/init", "desc": i18n.mark("Create the project's CLAUDE.md"), "kind": "engine"},
    ],
    "opencode": [{"cmd": "/compact", "desc": i18n.mark("Summarise the conversation in OpenCode"), "kind": "engine"}],
    "codex": [{"cmd": "/compact", "desc": i18n.mark("Summarise the conversation in Codex"), "kind": "engine"}],
}

GENERIC_SLASH_COMMANDS: list[dict[str, str]] = [
    {"cmd": "/estado", "desc": i18n.mark("See the project branch and Git changes (no turn used)"), "kind": "local"},
    {"cmd": "/tests", "desc": i18n.mark("Run project tests (no turn used)"), "kind": "local"},
    {"cmd": "/lint", "desc": i18n.mark("Run the style/lint check (no turn used)"), "kind": "local"},
    {"cmd": "/run", "desc": i18n.mark("Run the project (no turn used)"), "kind": "local"},
    {"cmd": "/diffs", "desc": i18n.mark("Open pending project changes"), "kind": "ui"},
    {"cmd": "/prompts", "desc": i18n.mark("Open the saved prompt library"), "kind": "ui"},
    {"cmd": "/ayuda", "desc": i18n.mark("List the commands for this engine"), "kind": "local"},
]


def is_engine_command(engine: str, prompt: str) -> bool:
    """A command of the engine itself: it only works when nothing is written in front of it."""
    first = prompt.split(maxsplit=1)[0].lower() if prompt.strip() else ""
    return any(item["cmd"] == first for item in ENGINE_SLASH_COMMANDS.get(engine, []))


def _prompt_command(title: str, taken: set[str]) -> str:
    """`/slug` of a saved prompt: letters, digits and dashes, never one that already means something."""
    slug = re.sub(r"[^\w]+", "-", title.lower()).strip("-_")[:28].rstrip("-") or "prompt"
    name, number = f"/{slug}", 2
    if name in taken:
        name = f"/{slug}-prompt"
    while name in taken:
        name, number = f"/{slug}-{number}", number + 1
    taken.add(name)
    return name


def list_commands_for_engine(engine: str, prompts: list[dict[str, Any]] | None = None) -> list[dict[str, str]]:
    """Return engine + Loro commands sorted alphabetically, followed by prompts/skills sorted alphabetically."""
    eng = (engine or "agy").strip().lower()
    out: list[dict[str, str]] = []
    for item in i18n.localize(ENGINE_SLASH_COMMANDS.get(eng, [])):
        out.append({**item, "group": "motor"})
    for item in i18n.localize(GENERIC_SLASH_COMMANDS):
        out.append({**item, "group": "loro"})
    taken = {item["cmd"] for item in out}
    for p in prompts or []:
        title = str(p.get("title") or "").strip()
        content = str(p.get("content") or "").strip()
        if not title or not content:
            continue
        out.append({
            "cmd": _prompt_command(title, taken),
            "desc": f"Prompt: {title}",
            "kind": "prompt",
            "group": "prompt",
            "content": content,
            "prompt_id": str(p.get("id") or ""),
        })
    out.sort(key=lambda item: (
        1 if item.get("kind") in ("prompt", "skill") or item.get("group") in ("prompt", "skill") else 0,
        item["cmd"].lower(),
    ))
    return out


LOCAL_TIMEOUT_SECONDS = 600.0
_OUTPUT_LIMIT = 8000


def _tail(raw: bytes) -> str:
    """The end of the output: that is where a test run says what failed."""
    text = raw.decode("utf-8", errors="replace").strip()
    return text if len(text) <= _OUTPUT_LIMIT else i18n.t("[output trimmed]") + "…\n" + text[-_OUTPUT_LIMIT:]


async def _kill_group(proc: asyncio.subprocess.Process) -> None:
    await terminate_process_tree(proc, grace_seconds=2.0)
    if os.name == "posix":  # the shell may be gone while something it started is still running
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(proc.pid, signal.SIGKILL)


async def _run_shell_action(workdir: str, command: str, timeout: float = LOCAL_TIMEOUT_SECONDS,
                            held_as: str = "") -> tuple[int, str]:
    """Runs `command` in a shell. `held_as` (an engine) runs it inside the same limits that engine works under: what
    a held engine could have changed in the folder (a `package.json`, a script) must not run with the owner's rights
    (REV10-M9)."""
    if held_as and system_limits.applies(workdir) and os.name != "nt":
        launch, environment = system_limits.wrap(["/bin/sh", "-c", command], workdir, held_as, dict(os.environ))
        proc = await asyncio.create_subprocess_exec(
            *launch, cwd=workdir, env=environment, stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, **process_group_kwargs())
    else:
        proc = await asyncio.create_subprocess_shell(
            command,
            cwd=workdir,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            **process_group_kwargs(),
        )
    try:
        assert proc.stdout is not None
        # Only the end is kept, as it is read: a very verbose run must not fill the memory before being trimmed.
        stdout_b, _ = await asyncio.wait_for(
            asyncio.gather(read_limited(proc.stdout, 4 * _OUTPUT_LIMIT, tail=True), proc.wait()), timeout=timeout)
    except TimeoutError:
        await _kill_group(proc)
        return 124, i18n.t("Timed out ({} s) running `{}`.", int(timeout), command)
    except asyncio.CancelledError:
        await _kill_group(proc)
        raise
    return int(proc.returncode or 0), _tail(stdout_b or b"")


async def _git(workdir: Path, *args: str) -> tuple[int, str]:
    """Git's output untouched: the porcelain format cannot be trimmed or merged with error messages."""
    proc = await asyncio.create_subprocess_exec(
        "git", *await asyncio.to_thread(hardened, workdir, args), cwd=workdir, stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=10.0)
    except TimeoutError:
        proc.kill()
        await proc.wait()  # no zombie
        return 124, ""
    return int(proc.returncode or 0), out.decode("utf-8", errors="replace")


async def execute_local_command(
    raw_command: str,
    engine: str,
    workdir: str,
    cfg: ServerConfig,
    saved_actions: dict[str, Any] | None = None,
    trusted: dict[str, str] | None = None,
) -> dict[str, Any]:
    """`trusted` maps kind -> the `.loro.json` command already shown to the user; None skips that check."""
    cmd = raw_command.strip().split()[0].lower() if raw_command.strip() else ""
    if cmd == "/ayuda":
        cmds = list_commands_for_engine(engine)
        lines = [f"- `{c['cmd']}`: {c['desc']}" for c in cmds]
        return {
            "handled": True,
            "kind": "local",
            "title": i18n.t("Available commands ({})", engine),
            "text": "\n".join(lines),
        }

    if cmd == "/estado":
        target = Path(workdir).expanduser()
        if not target.is_dir():
            return {"handled": True, "kind": "local", "title": i18n.t("Status"), "text": i18n.t("Folder not found: {}", workdir)}
        status_rc, status_raw = await _git(target, "status", "--porcelain=v1", "-z", "--untracked-files=all")
        if status_rc != 0:
            return {"handled": True, "kind": "local", "title": i18n.t("Status"), "text": i18n.t("`{}` is not a Git repository.", target.name)}
        rows = git_workspace.status_files(status_raw)
        branch_rc, branch_out = await _git(target, "branch", "--show-current")
        branch = branch_out.strip() if branch_rc == 0 and branch_out.strip() else i18n.t("no branch")
        if not rows:
            summary = i18n.t("Project: `{}` · Branch: `{}`\nWorking tree clean (no pending changes).", target.name, branch)
        else:
            preview = "\n".join(f"- `{r['status']}` {r['path']}" for r in rows[:20])
            extra = i18n.t("\n…and {} more file(s).", len(rows) - 20) if len(rows) > 20 else ""
            summary = i18n.t("Project: `{}` · Branch: `{}` · {} change(s):", target.name, branch, len(rows)) + f"\n{preview}{extra}"
        return {"handled": True, "kind": "local", "title": i18n.t("Project status"), "text": summary, "changes": len(rows)}

    if cmd in ("/tests", "/lint", "/run"):
        target = Path(workdir).expanduser()
        kind = {"/tests": "test", "/lint": "lint"}.get(cmd, "run")
        actions = await asyncio.to_thread(actions_of_kind, target, saved_actions, kind)
        if not actions:
            return {
                "handled": True,
                "kind": "local",
                "title": i18n.t("No {} action", cmd[1:]),
                "text": i18n.t("There is no {} command for `{}`. Save it in the project terminal or in MCP tools.", cmd[1:], target.name),
            }
        # An agent can edit `.loro.json`: a new or changed command is shown first and runs on the next order.
        # The same goes for an npm script found in `package.json`: what it runs is what the agent wrote there (SVR-20).
        recipe = next((a for a in actions if not a["confirm"] and (a["source"] == "config" or a.get("body"))), None)
        shown = recipe and (f"{recipe['command']}  # {recipe['body']}" if recipe.get("body") else recipe["command"])
        if trusted is not None and recipe and trusted.get(kind) != shown:
            return {
                "handled": True,
                "kind": "local",
                "title": i18n.t("Check the {} command", cmd[1:]),
                "text": i18n.t("The project defines a new or changed command:\n```\n{}\n```\nIt was not run. If it is right, repeat `{}`.", shown, cmd),
                "trust": {kind: shown},
            }
        reports: list[str] = []
        outputs: list[str] = []
        exit_code = 0
        for action in actions:
            if action["confirm"]:
                reports.append(i18n.t("**{}** — not run without confirmation: `{}`", action['name'], action['command']))
                continue
            rc, out = await _run_shell_action(str(target), action["command"])
            exit_code = exit_code or rc
            outputs.append(out)
            label = i18n.t("Success") if rc == 0 else i18n.t("Failed (code {})", rc)
            reports.append(f"**{action['name']}** — {label}\n```\n{out or i18n.t('(no output)')}\n```")
        result = {"handled": True, "kind": "local", "title": cmd[1:], "text": "\n\n".join(reports), "exit_code": exit_code}
        if outputs:
            result["spoken_summary"] = spoken.check_summary(cmd[1:], "\n".join(outputs), exit_code)
        return result

    if cmd in ("/diffs", "/prompts"):
        ui_action = "open_diffs" if cmd == "/diffs" else "open_prompts"
        return {"handled": True, "kind": "ui", "action": ui_action, "text": ""}

    return {"handled": False}
