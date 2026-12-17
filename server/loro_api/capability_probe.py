"""C-55: a capability nobody confirmed is tested before the first task that needs it, instead of blocking.

Only «No» blocks. For a capability that is neither «Yes» nor «No», Loro asks the executor, before the task,
for a minimal test: in an empty temporary folder, without memories or skills, one turn and a one-word answer,
changing nothing. When it passes the task goes on and Loro proposes to the owner to mark it «Yes» (the
aptitude suggestions channel, `/orchestrator/suggestions`); it never changes by itself. Until the owner accepts
it is tested again at most once a day, and again when the engine, model or mode change. Install and publish are
never tested: they always need the owner's «Yes».
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from . import i18n

OWNER_ONLY = ("install_and_deploy", "publish_changes")  # never tested: only the owner says «Yes»
CAPABILITY = "capability"  # owner notice kind (C-54)
RETEST_AFTER = timedelta(days=1)  # decided with the owner: «una vez por día»

# Project files → the tools whose `--version` the build test asks for, in the order the owner listed them.
# Only tools of the system, run in an empty temporary folder: never a script of the project (`./gradlew`),
# which may do anything and runs before the owner trusted the capability. A Gradle wrapper needs Java.
BUILD_TOOLS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("package.json",), "node --version && npm --version"),
    (("pyproject.toml", "requirements.txt"), "python3 --version"),
    (("gradlew",), "java -version"),
    (("Cargo.toml",), "cargo --version"),
    (("go.mod",), "go version"),
    (("Package.swift",), "swift --version"),
    (("*.xcodeproj",), "xcodebuild -version"),
    (("pom.xml",), "mvn --version"),
    (("Gemfile",), "ruby --version"),
    (("composer.json",), "php --version"),
    (("*.csproj",), "dotnet --version"),
    (("CMakeLists.txt",), "cmake --version"),
    (("Makefile",), "make --version"),
)
COMMANDS_TEST = "git --version"


def build_commands(workdir: str | Path) -> list[str]:
    """The `--version` commands of the build tools the project's files point to (empty: none recognised)."""
    folder = Path(workdir)
    found: list[str] = []
    for patterns, command in BUILD_TOOLS:
        if any((folder / p).exists() if "*" not in p else any(folder.glob(p)) for p in patterns) and command not in found:
            found.append(command)
    return found


def probe_command(capability: str, workdir: str | Path) -> str | None:
    """What the executor is asked to run for that capability; None when it cannot be tested this way."""
    if capability == "run_commands":
        return COMMANDS_TEST
    if capability == "build_and_test":
        return " && ".join(build_commands(workdir)) or COMMANDS_TEST
    if capability == "network_access":
        return "curl -sI https://example.com"
    return None


def probe_prompt(capability: str, workdir: str | Path) -> str | None:
    """The whole one-turn request of the test, or None when Loro cannot test that capability."""
    if capability == "use_browser":
        return ("Loro capability test. Open about:blank in a browser without a window, change nothing else, "
                "and answer with exactly one word: OK if it worked, FAIL if it did not.")
    command = probe_command(capability, workdir)
    if command is None:
        return None
    return ("Loro capability test. Run exactly this command and nothing else, changing no file: "
            f"`{command}`. Then answer with exactly one word: OK if it ran, FAIL if it could not.")


def passed(answer: str) -> bool:
    """The test passed only with a clear «OK» and no «FAIL»."""
    words = answer.upper().replace(".", " ").split()
    return "OK" in words and "FAIL" not in words


@dataclass
class ProbeResult:
    status: str  # "passed", "failed" or "untestable"
    reason: str = ""


class ProbeStore:
    """Results of the tests, one per executor, project and capability, in a JSON file of the data folder."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()

    @staticmethod
    def key(executor_id: str, project: str, capability: str) -> str:
        return f"{executor_id}|{project}|{capability}"

    def _read(self) -> dict[str, dict[str, Any]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _write(self, data: dict[str, dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def recent(self, executor_id: str, project: str, capability: str, engine: str, model: str, mode: str,
               now: datetime | None = None, command: str | None = None) -> ProbeResult | None:
        """The last result while it still counts: same engine, model, mode and test, and less than a day old."""
        with self._lock:
            entry = self._read().get(self.key(executor_id, project, capability))
        if not entry or (entry.get("engine"), entry.get("model"), entry.get("mode")) != (engine, model, mode):
            return None
        if command is not None and entry.get("command") != command:
            return None  # the test itself changed (a fix, another tool in the project): run it again
        try:
            at = datetime.fromisoformat(str(entry.get("at")))
        except ValueError:
            return None
        if (now or datetime.now(UTC)) - at >= RETEST_AFTER:
            return None
        return ProbeResult(str(entry.get("status")), str(entry.get("reason") or ""))

    def record(self, executor_id: str, project: str, capability: str, engine: str, model: str, mode: str,
               result: ProbeResult, now: datetime | None = None, command: str | None = None) -> bool:
        """Save a result; True when it is a pass the owner has not been told about yet (a new suggestion)."""
        with self._lock:
            data = self._read()
            key = self.key(executor_id, project, capability)
            old = data.get(key) or {}
            fresh = result.status == "passed" and not (old.get("status") == "passed" and not old.get("dismissed")
                                                        and (old.get("engine"), old.get("model"), old.get("mode"))
                                                        == (engine, model, mode))
            data[key] = {"executor_id": executor_id, "project": project, "capability": capability, "engine": engine,
                         "model": model, "mode": mode, "command": command, "status": result.status, "reason": result.reason[:300],
                         "at": (now or datetime.now(UTC)).isoformat(),
                         "dismissed": bool(old.get("dismissed")) and not fresh}
            self._write(data)
        return fresh

    def suggestions(self, still_unknown: Any) -> list[dict[str, Any]]:
        """Passed tests the owner neither accepted nor dismissed; `still_unknown(entry)` says if it is still open."""
        with self._lock:
            entries = list(self._read().values())
        return [{k: e[k] for k in ("executor_id", "project", "capability", "engine", "model", "at")}
                for e in entries if e.get("status") == "passed" and not e.get("dismissed") and still_unknown(e)]

    def dismiss(self, executor_id: str, project: str, capability: str) -> bool:
        with self._lock:
            data = self._read()
            entry = data.get(self.key(executor_id, project, capability))
            if entry is None:
                return False
            entry["dismissed"] = True
            self._write(data)
        return True

    def forget(self, executor_id: str, project: str, capability: str) -> None:
        with self._lock:
            data = self._read()
            if data.pop(self.key(executor_id, project, capability), None) is not None:
                self._write(data)


def failure_text(capability_label: str, reason: str) -> str:
    return i18n.t("failed the test of «{}»: {}", capability_label, reason or i18n.t("it did not answer OK"))
