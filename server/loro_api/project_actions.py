"""Per-project quick actions (lint, tests, build, deploy) with stack auto-detection."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .mcp_config import ACTIONS, load_recipe_file, project_root
from .shell_run import GRADLEW, PYTHON, WINDOWS, venv_python

_SENSITIVE = re.compile(r"(?<![a-z])(deploy|desplegar|publish|publicar|release|push|swap|prod)(?![a-z])")
_TITLES = {"lint": "Lint", "test": "Tests", "build": "Compilar", "deploy": "Desplegar", "run": "Ejecutar"}


def _is_sensitive(name: str, command: str) -> bool:
    return bool(_SENSITIVE.search(f"{name} {command}".lower()))


def _action(name: str, command: str, source: str, confirm: bool | None = None) -> dict[str, Any]:
    ask = _is_sensitive(name, command) if confirm is None else confirm
    return {"name": name, "command": command, "confirm": ask, "source": source}


def normalize_saved_profiles(raw: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Commands saved from the app (plain string in older versions, {command, confirm} now)."""
    items: list[dict[str, Any]] = []
    for name, value in (raw or {}).items():
        command = value if isinstance(value, str) else str((value or {}).get("command") or "")
        confirm = value.get("confirm") if isinstance(value, dict) else None
        if command.strip():
            items.append(_action(name, command.strip(), "saved", None if confirm is None else bool(confirm)))
    return items


def read_project_config_actions(root: Path) -> list[dict[str, Any]]:
    """The project's `.loro.json`: the same file "Herramientas MCP" edits."""
    return [
        _action(
            _TITLES.get(name, name), entry["command"], "config",
            entry.get("confirm", True if name == "deploy" else None),
        )
        for name, entry in load_recipe_file(root).items()
    ]


def _python(folder: Path) -> str:
    for venv in (".venv", "venv"):
        if (folder / venv / ("Scripts" if WINDOWS else "bin") / ("python.exe" if WINDOWS else "python")).is_file():
            return venv_python(venv)
    return PYTHON


def detect_project_actions(root: Path, covered: frozenset[str] = frozenset()) -> list[dict[str, Any]]:
    """Suggestions from the repository's files, skipping the kinds (`lint`, `test`…) already configured."""
    if not root.is_dir():
        return []
    detected: list[dict[str, Any]] = []

    def add(kind: str, name: str, command: str, *, confirm: bool | None = None, body: str = "") -> None:
        if kind not in covered and name.lower() not in {d["name"].lower() for d in detected}:
            # `body` is what the command really runs when the command is only a name (an npm script).
            extra = {"body": body} if body else {}
            detected.append({**_action(name, command, "detected", confirm), "kind": kind, **extra})

    gradle_file = root / "app" / "build.gradle.kts"
    if (root / "gradlew").is_file():
        if gradle_file.is_file() and 'create("play")' in gradle_file.read_text(encoding="utf-8", errors="ignore"):
            add("test", "Tests Android", f"{GRADLEW} --console=plain -q testPlayDebugUnitTest")
            add("build", "APK Play", f"{GRADLEW} --console=plain -q assemblePlayDebug")
        else:
            add("test", "Tests Gradle", f"{GRADLEW} --console=plain -q test")
            add("build", "Compilar", f"{GRADLEW} --console=plain -q assembleDebug")
        if (root / "detekt.yml").is_file():
            add("lint", "Detekt", f"{GRADLEW} --console=plain -q detekt")

    markers = ("pyproject.toml", "requirements.txt")
    folder = root if any((root / m).is_file() for m in markers) or (root / "tests").is_dir() else root / "server"
    if any((folder / m).is_file() for m in markers):
        prefix = "" if folder == root else f"cd {folder.name} && "
        if (folder / "tests").is_dir():
            add("test", "Tests Python", f"{prefix}{_python(folder)} -m unittest discover -s tests -q")
        if (root / "pyproject.toml").is_file():
            add("lint", "Lint", "ruff check .")

    if (root / "server" / "scripts" / "build_macos.sh").is_file():
        add("mac", "Build Mac", "cd server && ./scripts/build_macos.sh", confirm=True)

    if (root / "package.json").is_file():
        try:
            scripts = json.loads((root / "package.json").read_text(encoding="utf-8-sig")).get("scripts") or {}
        except (OSError, ValueError):
            scripts = {}
        if isinstance(scripts, dict):
            for kind, label in (("lint", "Lint"), ("test", "Tests"), ("build", "Build"), ("deploy", "Deploy")):
                if kind in scripts:
                    add(kind, label, f"npm run {kind}", confirm=kind == "deploy", body=str(scripts[kind]))
            # CAP-20: «Run» is the dev server or the start script.
            script = next((name for name in ("dev", "start") if name in scripts), "")
            if script:
                add("run", "Run", f"npm run {script}", body=str(scripts[script]))

    return detected


def merged_project_actions(root: Path, saved_raw: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Saved commands, then the project's recipes, then suggestions for what neither covers."""
    recipes_root = root if load_recipe_file(root) else project_root(root)
    config = read_project_config_actions(recipes_root)
    covered = frozenset(k for k in load_recipe_file(recipes_root) if k in ACTIONS)
    merged: list[dict[str, Any]] = []
    names: set[str] = set()
    commands: set[str] = set()
    for item in [*normalize_saved_profiles(saved_raw), *config, *detect_project_actions(root, covered)]:
        if item["name"].lower() not in names and item["command"] not in commands:
            names.add(item["name"].lower())
            commands.add(item["command"])
            merged.append(item)
    return merged


def actions_of_kind(root: Path, saved_raw: dict[str, Any] | None, kind: str) -> list[dict[str, Any]]:
    """What `/tests` or `/lint` should run: the saved command, else the recipe, else everything detected."""
    names = {"test": ("test", "tests"), "lint": ("lint",)}.get(kind, (kind,))
    saved = [a for a in normalize_saved_profiles(saved_raw) if a["name"].strip().lower() in names]
    if saved:
        return saved[:1]
    recipes_root = root if load_recipe_file(root) else project_root(root)
    entry = load_recipe_file(recipes_root).get(kind)
    if entry:
        return [_action(_TITLES.get(kind, kind), entry["command"], "config", entry.get("confirm"))]
    return [a for a in detect_project_actions(root) if a.get("kind") == kind]
