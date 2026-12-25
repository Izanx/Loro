"""Engine catalog, health checks and smoke tests shown by the setup page and the welcome wizard.

Everything a user needs to understand an engine (what it is, how to install it, how to sign in,
what each permission level does) lives here, so the web pages render it from data instead of
hard-coding texts per engine.
"""

from __future__ import annotations

import asyncio
import json
import platform
import re
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

from . import engine_manifests, i18n
from .adapters.claude import detect_claude_bin, resolve_claude_bin
from .adapters.codex import detect_codex_bin, resolve_codex_bin
from .adapters.opencode import detect_opencode_bin, resolve_opencode_bin
from .config import REASONING_EFFORTS, ServerConfig, detect_agy_bin
from .engines import agy_env, process_group_kwargs, terminate_process_tree
from .stale_cache import StaleCache

TEST_PROMPT = "Answer with just this word: OK"
CHECK_TIMEOUT = 12
# Asking Antigravity whether it is signed in takes seconds: the setup page must not wait for it every time.
login_cache = StaleCache(fresh_seconds=120)
TEST_TIMEOUT = 120

CATALOG: dict[str, dict[str, Any]] = {
    "agy": {
        "name": "Antigravity",
        "vendor": "Google",
        "icon": "rocket_launch",
        "summary": "Google's agent, with Gemini models and also Claude and GPT depending on your plan. It has the most features in Loro: task lists, subagents, questions and approving each action from your phone.",
        "install": {
            "explain": "Install the Antigravity command line (agy) with Google's installer: you do not need the Antigravity app. On Windows use: irm https://antigravity.google/cli/install.ps1 | iex. If you already have the app, it brings the agy command too; if Loro cannot find it, open the app once and run: agy install.",
            "command": "curl -fsSL https://antigravity.google/cli/install.sh | bash",
            "command_windows": "irm https://antigravity.google/cli/install.ps1 | iex",
            "url": "https://antigravity.google/docs/cli/install",
        },
        "login": {
            "explain": "Run agy once in a terminal and sign in with your Google account (signing in from the Antigravity app also works).",
            "command": "",
        },
        "permissions": [
            {
                "value": "auto",
                "label": "Automatic",
                "risk": "medium",
                "explain": "The agent runs commands and edits files without asking. Turn on safe mode in the chat when you want to review each step.",
            },
            {
                "value": "ask",
                "label": "Always ask",
                "risk": "safe",
                "explain": "Each sensitive action shows up on your phone or the web for you to approve or reject.",
            },
        ],
        "sandbox": {
            "label": "Sandboxed terminal",
            "explain": "Terminal commands run with restrictions (nothing outside the project).",
        },
        "models_hint": i18n.mark("Example: gemini-4-hydrogen-medium. Leave it empty to use the default."),
    },
    "codex": {
        "name": "Codex CLI",
        "vendor": "OpenAI",
        "icon": "terminal",
        "summary": "OpenAI's coding agent. It uses your ChatGPT account (Plus, Pro or Team) or an API key. It works inside a sandbox that limits what it can touch.",
        "install": {
            "explain": "Install it with Homebrew or npm (needs Node.js).",
            "explain_windows": "It needs Node.js. If you do not have it, first run «winget install -e --id OpenJS.NodeJS.LTS», open a new terminal window and then run the command below.",
            "explain_linux": "Install it with npm (needs Node.js, from your package manager or nodejs.org).",
            "command": "brew install --cask codex",
            "command_windows": "npm install -g @openai/codex",
            "command_linux": "npm install -g @openai/codex",
            "url": "https://github.com/openai/codex",
        },
        "login": {
            "explain": "Open a terminal on this computer and run the command; the browser opens to sign in.",
            "command": "codex login",
        },
        "permissions": [
            {
                "value": "workspace-write",
                "label": "Edit the project",
                "risk": "medium",
                "explain": "It can read everything and change files only inside the project folder. Recommended.",
            },
            {
                "value": "read-only",
                "label": "Read only",
                "risk": "safe",
                "explain": "It can read and analyse but changes no file. Handy for code review.",
            },
            {
                "value": "danger-full-access",
                "label": "Full access",
                "risk": "danger",
                "explain": "No sandbox: it can change any file and use the network. Only if you know why you need it.",
            },
        ],
        "sandbox": None,
        "models_hint": i18n.mark("Example: gpt-5-codex. Leave it empty to use the Codex default."),
    },
    "claude": {
        "name": "Claude Code",
        "vendor": "Anthropic",
        "icon": "neurology",
        "summary": "Anthropic's coding agent. It uses your Claude subscription (Pro or Max) or an API key. From Loro you can see and discard the changes it makes to your files.",
        "install": {
            "explain": "Install it with the official installer (no Node.js needed).",
            "command": "curl -fsSL https://claude.ai/install.sh | bash",
            "command_windows": "irm https://claude.ai/install.ps1 | iex",
            "url": "https://code.claude.com/docs",
        },
        "login": {
            "explain": "Open a terminal on this computer, run the command and follow the steps to sign in.",
            "command": "claude",
        },
        "permissions": [
            {
                "value": "acceptEdits",
                "label": "Edit files",
                "risk": "safe",
                "explain": "It can edit project files. Terminal commands you have not approved before in Claude Code are rejected.",
            },
            {
                "value": "auto",
                "label": "Automatic",
                "risk": "medium",
                "explain": "Claude decides which actions are safe and asks permission for the rest. A good balance for working from your phone.",
            },
            {
                "value": "bypassPermissions",
                "label": "No restrictions",
                "risk": "danger",
                "explain": "Runs any command without asking. Only for isolated or test computers.",
            },
        ],
        "sandbox": None,
        "models_hint": i18n.mark("Alias: opus, sonnet, haiku or fable. Leave it empty to use your account default."),
    },
    "opencode": {
        "name": "OpenCode",
        "vendor": "OpenCode",
        "icon": "terminal",
        "summary": "OpenCode's coding agent. It uses your own OpenCode account and settings (free models included) and works inside the project folder.",
        "install": {
            "explain": "Install it with the official installer. Loro reuses your existing OpenCode and its settings.",
            "explain_windows": "It needs Node.js. If you do not have it, first run «winget install -e --id OpenJS.NodeJS.LTS», open a new terminal window and then run the command below.",
            "command": "curl -fsSL https://opencode.ai/install | bash",
            "command_windows": "npm install -g opencode-ai",
            "url": "https://opencode.ai/docs",
        },
        "login": {
            "explain": "Open a terminal on this computer and run the command to connect your providers.",
            "command": "opencode auth login",
        },
        "permissions": [
            {
                "value": "auto",
                "label": "Automatic",
                "risk": "medium",
                "explain": "OpenCode runs commands and edits files without asking. Turn on safe mode in the chat to review changes before it touches anything.",
            },
            {
                "value": "plan",
                "label": "Read only",
                "risk": "safe",
                "explain": "OpenCode analyses the project and answers, but changes no files.",
            },
        ],
        "sandbox": None,
        "models_hint": i18n.mark("Example: opencode/big-pickle or groq/openai/gpt-oss-120b. Leave it empty to use the default."),
    },
}


def _connector_bin(engine_id: str, cfg: ServerConfig | None) -> str | None:
    settings = cfg.engines.get(engine_id) if cfg else None
    wanted = (settings.bin if settings else "") or engine_manifests.get(engine_id).default_bin
    return shutil.which(str(Path(wanted).expanduser())) if wanted else None


def catalog_entry(engine_id: str) -> dict[str, Any]:
    """The texts of an engine; a connector gets them from its manifest."""
    if engine_id in CATALOG:
        entry = dict(i18n.localize(CATALOG[engine_id]))
        install = dict(entry.get("install") or {})
        system = {"Windows": "command_windows", "Linux": "command_linux"}.get(platform.system(), "")
        if system and install.get(system):
            install["command"] = install[system]  # the command of this computer's system, not the macOS one
        if system and install.get(system.replace("command", "explain")):
            install["explain"] = install[system.replace("command", "explain")]  # and its text (Node.js is not on a clean Windows)
        for key in ("command_windows", "command_linux", "explain_windows", "explain_linux"):
            install.pop(key, None)
        entry["install"] = install
        return entry
    manifest = engine_manifests.get(engine_id)
    return {
        "name": manifest.name, "vendor": manifest.vendor, "icon": manifest.icon, "summary": manifest.summary,
        "install": {"explain": i18n.t("Install the program this connector uses."), "command": "", "url": ""},
        "login": {"explain": i18n.t("Sign in as the program itself explains."), "command": ""},
        "permissions": [{"value": v, "label": v, "risk": "medium", "explain": i18n.t("Defined by the connector.")}
                        for v in manifest.permissions],
    }


def resolve_engine_bin(engine_id: str, cfg: ServerConfig) -> str | None:
    if not engine_manifests.is_built_in(engine_id):
        return _connector_bin(engine_id, cfg)
    if engine_id == "codex":
        return resolve_codex_bin(cfg)
    if engine_id == "claude":
        return resolve_claude_bin(cfg)
    if engine_id == "opencode":
        return resolve_opencode_bin(cfg)
    configured = cfg.engine("agy").bin
    found = shutil.which(configured) or (configured if Path(configured).expanduser().is_file() else None)
    return str(Path(found).expanduser()) if found else None


def detect_engine_bin(engine_id: str) -> str | None:
    """Search the usual install locations, ignoring whatever path is configured."""
    if not engine_manifests.is_built_in(engine_id):
        return _connector_bin(engine_id, None)
    if engine_id == "codex":
        return detect_codex_bin()
    if engine_id == "claude":
        return detect_claude_bin()
    if engine_id == "opencode":
        return detect_opencode_bin()
    detected = detect_agy_bin()
    return detected if shutil.which(detected) or Path(detected).is_file() else None


async def _run(cmd: list[str], timeout: float, cwd: str | None = None, env: dict[str, str] | None = None) -> tuple[int, str]:
    """Run a short CLI command; returns (exit code, combined output). Code -1 means it could not run."""
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=cwd,
            env=env,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            **process_group_kwargs(),  # so a hung CLI can be stopped together with what it started
        )
    except OSError as exc:
        return -1, str(exc)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
    except TimeoutError:
        await terminate_process_tree(proc, grace_seconds=1.0)
        return -1, i18n.t("It did not answer in time.")
    return proc.returncode or 0, out.decode("utf-8", errors="replace").strip()


async def _login_status(engine_id: str, binary: str) -> tuple[bool | None, str]:
    if engine_id == "claude":
        code, out = await _run([binary, "auth", "status"], CHECK_TIMEOUT)
        try:
            info = json.loads(out)
        except ValueError:
            info = None
        if not isinstance(info, dict):
            return (None, "") if code == -1 else (False, "")
        method = {"claude.ai": i18n.t("Claude account"), "api_key": i18n.t("API key")}.get(str(info.get("authMethod")), "")
        return bool(info.get("loggedIn")), method
    if engine_id == "codex":
        code, out = await _run([binary, "login", "status"], CHECK_TIMEOUT)
        if code == -1:
            return None, ""
        account = i18n.t("ChatGPT account") if "chatgpt" in out.casefold() else i18n.t("API key") if "api key" in out.casefold() else ""
        return code == 0, account
    if engine_id == "opencode":
        code, out = await _run([binary, "auth", "list"], CHECK_TIMEOUT)
        if code == -1:
            return None, ""
        account = "proveedores conectados" if "●" in out else ""
        return code == 0, account
    code, _ = await _run([binary, "usage"], CHECK_TIMEOUT, env=agy_env())
    return (None if code == -1 else code == 0), ""


async def engine_status(engine_id: str, cfg: ServerConfig) -> dict[str, Any]:
    binary = resolve_engine_bin(engine_id, cfg)
    status: dict[str, Any] = {"installed": bool(binary), "path": binary or "", "version": "", "logged_in": None, "account": ""}
    if not binary:
        return status
    env = agy_env() if engine_id == "agy" else None
    version_code, version = await _run([binary, "--version"], CHECK_TIMEOUT, env=env)
    if version_code == 0 and version:
        status["version"] = version.splitlines()[0][:80]
    if not engine_manifests.is_built_in(engine_id):
        return status  # Loro does not know how to ask a connector whether it is signed in
    status["logged_in"], status["account"] = await login_cache.get(
        f"{engine_id}:{binary}", lambda: _login_status(engine_id, binary)
    )
    return status


def _localized(value: Any) -> Any:
    """The catalog in the language of the request: written in English, Spanish from the list."""
    if isinstance(value, dict):
        return {k: _localized(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_localized(v) for v in value]
    return i18n.translate_error(value) if isinstance(value, str) else value


async def describe_engines(cfg: ServerConfig) -> list[dict[str, Any]]:
    engine_ids = engine_manifests.ids()
    for engine_id in engine_ids:
        cfg.engine(engine_id)  # an ACP agent added while running has no settings yet
    statuses = await asyncio.gather(*(engine_status(engine_id, cfg) for engine_id in engine_ids))
    return [
        {
            "id": engine_id,
            **_localized(catalog_entry(engine_id)),
            "efforts": list(REASONING_EFFORTS),
            "settings": cfg.to_public_dict()["engines"][engine_id],
            "status": status,
        }
        for engine_id, status in zip(engine_ids, statuses, strict=True)
    ]


async def test_engine(engine_id: str, cfg: ServerConfig) -> dict[str, Any]:
    """Send a tiny read-only prompt and report whether the engine answers, and how fast."""
    login_cache.forget(f"{engine_id}:")  # the user is checking: ask for the sign-in state again too
    binary = resolve_engine_bin(engine_id, cfg)
    if not binary:
        return {"ok": False, "seconds": 0, "output": "", "error": i18n.t("This engine's program cannot be found.")}
    settings = cfg.engine(engine_id)
    if not engine_manifests.is_built_in(engine_id):
        return {"ok": True, "seconds": 0, "output": i18n.t("Program found. Connectors are tested from the chat."), "error": ""}
    if engine_id == "claude":
        cmd = [binary, "-p", TEST_PROMPT, "--permission-mode", "plan"]
    elif engine_id == "codex":
        cmd = [binary, "exec", "--skip-git-repo-check", "-c", 'sandbox_mode="read-only"', TEST_PROMPT]
    elif engine_id == "opencode":
        cmd = [binary, "run", "--format", "json", "--agent", "plan"]
    else:
        cmd = [binary, "-p", TEST_PROMPT, "--print-timeout", f"{TEST_TIMEOUT - 10}s"]
    if settings.default_model and settings.default_model != "default":
        cmd.extend(["--model", settings.default_model])
    if engine_id == "opencode":
        cmd.append(TEST_PROMPT)
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="loro-test-") as workdir:
        code, out = await _run(cmd, TEST_TIMEOUT, cwd=workdir, env=agy_env() if engine_id == "agy" else None)
        if engine_id == "opencode":
            match = re.search(r'"sessionID"\s*:\s*"(ses_[^"]+)"', out)
            if match:
                await _run(
                    [binary, "session", "delete", match.group(1)],
                    CHECK_TIMEOUT,
                    cwd=workdir,
                )
    seconds = round(time.monotonic() - started, 1)
    # The word itself, after removing the question (some CLIs repeat it): "token expired" is not an answer.
    reply = out.replace(TEST_PROMPT, "")
    answered = code == 0 and re.search(r"\bok\b", reply, re.IGNORECASE) is not None
    return {
        "ok": answered,
        "seconds": seconds,
        "output": out[-400:],
        "error": "" if answered else (out[-400:] or i18n.t("The engine did not answer properly.")),
    }
