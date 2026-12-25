"""Settings of Loro's MCP tools: which are offered, and what a project's lint/test/build/deploy run."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from . import i18n
from .config import atomic_write_text
from .shell_run import GRADLEW, PYTHON, in_folder

ACTIONS = ("lint", "test", "build", "deploy")
RECIPE_FILE = ".loro.json"
LEGACY_RECIPE_FILE = ".voxnode.json"  # compat: read when the project has no .loro.json
MIN_TIMEOUT, MAX_TIMEOUT, DEFAULT_TIMEOUT = 30, 900, 240

TOOL_TITLES = {
    "loro_list_knowledge": "Buscar en memoria y skills",
    "loro_read_memory": "Leer una memoria",
    "loro_read_skill": "Leer una skill",
    "loro_read_report": "Leer el informe de un ejecutor",
    "loro_team_status": "Ver qué hace cada ejecutor",
    "loro_previous_conversation": "Leer la conversación anterior (relevo)",
    "loro_propose_memory": "Proponer memorias",
    "loro_propose_skill": "Proponer skills",
    "loro_delegate": "Delegar encargos (orquestador)",
    "loro_rate_delegation": "Valorar encargos",
    "loro_ask_user": "Preguntar al usuario con tarjeta",
    "loro_propose_orchestrator_profile": "Proponer equipo del orquestador",
    "loro_git": "Git seguro",
    "loro_project_action": "Lint, test, build y deploy",
    "loro_server_status": "Estado de motores y cuotas",
    "loro_search_conversations": "Buscar conversaciones del proyecto",
    "loro_send_file": "Enviar archivos al móvil",
    "loro_report_progress": "Avisos de progreso por voz",
    "loro_save_state": "Guardar el estado de la tarea",
    "loro_team_message": "Escribir a un ejecutor en marcha",
    "loro_close_decision": "Cerrar decisiones del equipo",
    "loro_ask_principal": "Preguntar al principal",
    "loro_team_note": "Dejar notas en el tablón del equipo",
    "loro_team_inbox": "Leer lo que llega del equipo",
    "loro_team_decision": "Apuntar decisiones sin respuesta",
}
TOOL_TITLES_EN = {
    "loro_list_knowledge": "Search memory and skills",
    "loro_read_memory": "Read a memory",
    "loro_read_skill": "Read a skill",
    "loro_read_report": "Read an executor report",
    "loro_team_status": "See what each executor is doing",
    "loro_previous_conversation": "Read the previous conversation (relay)",
    "loro_propose_memory": "Propose memories",
    "loro_propose_skill": "Propose skills",
    "loro_delegate": "Delegate tasks (orchestrator)",
    "loro_rate_delegation": "Rate tasks",
    "loro_ask_user": "Ask the user with a card",
    "loro_propose_orchestrator_profile": "Propose orchestrator team",
    "loro_git": "Safe Git",
    "loro_project_action": "Lint, test, build and deploy",
    "loro_server_status": "Engine and quota status",
    "loro_search_conversations": "Search project conversations",
    "loro_send_file": "Send files to the phone",
    "loro_report_progress": "Report progress",
    "loro_save_state": "Save the task state",
    "loro_team_message": "Write to a running executor",
    "loro_close_decision": "Close team decisions",
    "loro_ask_principal": "Ask the principal",
    "loro_team_note": "Leave notes on the team board",
    "loro_team_inbox": "Read what the team sends",
    "loro_team_decision": "Record decisions without an answer",
}


def clamp_timeout(value: Any) -> int:
    try:
        return max(MIN_TIMEOUT, min(MAX_TIMEOUT, int(value)))
    except (TypeError, ValueError):
        return DEFAULT_TIMEOUT


def project_root(workdir: Path) -> Path:
    """The Git repository that contains `workdir`, or `workdir` itself. Never searches above the repository."""
    home = Path.home()
    for folder in (workdir, *workdir.parents):
        if folder == home or folder == folder.parent:
            break
        if (folder / ".git").exists():
            return folder
    return workdir


# Names accepted for the four standard actions (a list-style file used free names such as "Tests").
_ALIASES = {"tests": "test", "compilar": "build", "desplegar": "deploy"}


def action_key(name: str) -> str:
    key = name.strip().lower()
    return _ALIASES.get(key, key)


def _entry(value: Any) -> dict[str, Any] | None:
    if isinstance(value, str):
        return {"command": value.strip()} if value.strip() else None
    if isinstance(value, dict) and str(value.get("command") or "").strip():
        entry: dict[str, Any] = {"command": str(value["command"]).strip()}
        if "confirm" in value:
            entry["confirm"] = bool(value["confirm"])
        return entry
    return None


def recipe_entries(data: Any) -> dict[str, dict[str, Any]]:
    """The `actions` of a recipe file: {name: command or {command, confirm}}; a list of {name, ...} also works."""
    actions = data.get("actions") if isinstance(data, dict) else None
    if isinstance(actions, list):
        pairs = [(str(i.get("name") or ""), i) for i in actions if isinstance(i, dict)]
    elif isinstance(actions, dict):
        pairs = list(actions.items())
    else:
        return {}
    entries: dict[str, dict[str, Any]] = {}
    for name, value in pairs:
        entry = _entry(value)
        if entry and name.strip():
            key = action_key(name)
            entries[key if key in ACTIONS else name.strip()] = entry
    return entries


def recipe_path(folder: Path) -> Path:
    """The project's recipe file: `.loro.json`, or the one of the old name while there is no new one."""
    path = folder / RECIPE_FILE
    legacy = folder / LEGACY_RECIPE_FILE
    return legacy if not path.exists() and legacy.is_file() else path


def load_recipe_file(folder: Path) -> dict[str, dict[str, Any]]:
    try:
        return recipe_entries(json.loads(recipe_path(folder).read_text(encoding="utf-8-sig")))
    except (OSError, ValueError):
        return {}


def read_recipes(folder: Path) -> dict[str, str]:
    entries = load_recipe_file(folder)
    return {a: entries[a]["command"] for a in ACTIONS if a in entries}


def write_recipes(folder: Path, changes: dict[str, str]) -> None:
    """Update the actions of the project's recipe file, keeping everything else. An empty command removes it.

    It always writes `.loro.json`; when only the old file existed, its content is carried over (and left in place)."""
    path = folder / RECIPE_FILE
    source = recipe_path(folder)
    data: dict[str, Any] = {}
    if source.exists():
        try:
            loaded = json.loads(source.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise ValueError(i18n.t("{} is not valid JSON; fix it by hand before saving.", RECIPE_FILE)) from exc
        if isinstance(loaded, dict):
            data = loaded
    entries = recipe_entries(data)
    for action, command in changes.items():
        if action not in ACTIONS:
            continue
        if command.strip():
            entries[action] = {**entries.get(action, {}), "command": command.strip()}
        else:
            entries.pop(action, None)
    # Plain strings unless an entry also says whether to ask for confirmation.
    data["actions"] = {name: e if "confirm" in e else e["command"] for name, e in entries.items()}
    atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n", mode=0o644)


def autodetect(folder: Path, action: str) -> str | None:
    if (folder / "gradlew").is_file():
        if action == "test":
            return f"{GRADLEW} --console=plain -q testPlayDebugUnitTest"
        if action == "build":
            return f"{GRADLEW} --console=plain -q assemblePlayDebug"
    if (folder / "pyproject.toml").is_file() or (folder / "tests").is_dir():
        if action == "lint":
            return "ruff check ."
        if action == "test":
            return f"{PYTHON} -m unittest discover -s tests"
    if (folder / "package.json").is_file() and action in {"lint", "test", "build"}:
        return {"lint": "npm run lint", "test": "npm test", "build": "npm run build"}[action]
    if (folder / "Makefile").is_file() and action in {"lint", "test", "build"}:
        return f"make {action}"
    return None


SUITES = {"android": "android", "servidor": "server", "server": "server", "backend": "server",
          "web": "web", "frontend": "web"}
_SUITE_FOLDERS = {"android": (".", "app"), "server": ("server", "backend", "."), "web": ("web", "frontend", ".")}


def suite_names(text: str) -> list[str] | None:
    """C-103: the suites named in the text after `test` («servidor y android», «server, web»), in order and without
    repeats. None when any word is not a suite: then Loro runs nothing."""
    words = [w for w in re.split(r"[\s,+;/&:]+|\by\b|\band\b", text.strip().lower()) if w]
    names = [SUITES.get(w) for w in words]
    if not names or any(n is None for n in names):
        return None
    return list(dict.fromkeys(n for n in names if n))


def autodetect_suite(root: Path, action: str, suite: str) -> str | None:
    """The command of one suite of the project (`android`, `server`, `web`), run from `root`; None when it has none.

    Each suite looks in its own folders: `server` in `server/`, `backend/` or the root; `web` in `web/`, `frontend/` or the root.
    """
    for rel in _SUITE_FOLDERS.get(suite, ()):
        folder = root if rel == "." else root / rel
        if not folder.is_dir():
            continue
        has = {
            "android": (folder / "gradlew").is_file(),
            "server": (folder / "pyproject.toml").is_file() or (folder / "tests").is_dir(),
            "web": (folder / "package.json").is_file(),
        }[suite]
        if not has:
            continue
        # Reuse the one-project detection but only for this kind of project.
        command = None
        if suite == "android" and action in ("test", "build"):
            command = autodetect(folder, action) if (folder / "gradlew").is_file() else None
        elif suite == "server" and action in ("test", "lint"):
            command = {"lint": "ruff check .", "test": f"{PYTHON} -m unittest discover -s tests"}[action]
        elif suite == "web" and action in ("test", "lint", "build"):
            command = {"lint": "npm run lint", "test": "npm test", "build": "npm run build"}[action]
        if command:
            return command if rel == "." else in_folder(rel, command)
    return None


def resolve_action(workdir: Path, action: str, *, allow_custom: bool = True) -> tuple[str, Path, str] | None:
    """(command, folder to run it in, "receta" | "autodetectado"). The active folder wins over the repo root."""
    folders = [workdir]
    root = project_root(workdir)
    if root != workdir:
        folders.append(root)
    if allow_custom:
        for folder in folders:
            command = read_recipes(folder).get(action)
            if command:
                return command, folder, "receta"
    for folder in folders:
        command = autodetect(folder, action)
        if command:
            return command, folder, "autodetectado"
    return None


def describe_project(workdir: Path) -> dict[str, Any]:
    root = project_root(workdir)
    saved = read_recipes(root)
    actions = []
    for action in ACTIONS:
        found = resolve_action(workdir, action)
        actions.append({
            "action": action,
            "command": saved.get(action, ""),
            "effective": found[0] if found else "",
            "source": found[2] if found else "",
        })
    return {"workdir": str(workdir), "root": str(root), "file": str(root / RECIPE_FILE), "actions": actions}
