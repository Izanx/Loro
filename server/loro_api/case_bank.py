"""The case bank: every finished task leaves a record (what was asked, the project before and after, what it cost
and what the owner did with the result) so that later it can be measured what works.

It only saves. It uses no AI, stays on this computer (`<data dir>/cases.sqlite3`) and costs the turn nothing: the
work happens after the turn's last event, in a thread, and a failure of Git or of the disk is only logged.

- A turn that ends well and changed files in a Git repository is a *case*. The two trees (before, after) are wrapped
  in commits and kept alive by ONE ref per case (`refs/loro/cases/<id>`: `after` has `before` as its parent), because
  Git deletes trees nobody points to. Those refs are not pushed by a normal `git push` (a `--mirror` would).
- Every other turn (error, cancelled, out of quota, no files changed, not a Git project) leaves a light row in
  `attempts`, so the measures are not made only of what went well.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import sqlite3
import subprocess
import time
import uuid
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from . import project_secrets
from .config import atomic_write_text
from .db_backup import backup_before_migration
from .engine_messages import WRAPPER_STARTS
from .handoff import redact_secrets
from .knowledge_context import CONTEXT_CLOSE, CONTEXT_OPEN
from .knowledge_store import project_key
from .quota_errors import classify_error
from .turn_changes import _git, changed, numstat, snapshot

logger = logging.getLogger("loro-api")

SCHEMA_VERSION = 1
REF_PREFIX = "refs/loro/cases/"
MAX_PROMPT = 20_000
MAX_FILES = 200
MAX_COMMANDS = 40
MAX_COMMAND = 300
ATTEMPT_PROMPT = 300
MAX_CASES = 300  # per project
CASE_DAYS = 180
ATTEMPT_DAYS = 90
MAX_ATTEMPTS = 2000  # per project
# What the owner did with the result. A weaker signal never overwrites a stronger one (`rejected` never goes back
# to `unknown`); two of the same strength: the later one wins (applied, then thrown away).
OUTCOME_RANK = {"unknown": 0, "redone": 1, "reverted": 2, "accepted": 3, "rejected": 3}
ENDED = ("done", "error", "cancelled")
# A commit made by Loro: the owner's Git settings (name, signing, hooks) play no part.
_IDENTITY = ["-c", "user.name=Loro", "-c", "user.email=loro@localhost", "-c", "commit.gpgsign=false"]
_ABSOLUTE_PATH = re.compile(r"(?<![\w:.])(?:[A-Za-z]:[\\/]|/)[^\s\"'<>|*?]*[\\/][^\s\"'<>|*?]+")
_CHECK_KINDS = ("lint", "test", "build")

_SCHEMA = (
    """CREATE TABLE cases (
        id TEXT PRIMARY KEY,
        project TEXT NOT NULL,
        kind TEXT NOT NULL,
        engine TEXT NOT NULL,
        model TEXT NOT NULL DEFAULT '',
        conversation_id TEXT,
        prompt TEXT NOT NULL,
        prompt_cut INTEGER NOT NULL DEFAULT 0,
        head_commit TEXT NOT NULL DEFAULT '',
        before_commit TEXT NOT NULL,
        after_commit TEXT NOT NULL,
        files TEXT NOT NULL,
        lines_added INTEGER NOT NULL DEFAULT 0,
        lines_removed INTEGER NOT NULL DEFAULT 0,
        commands TEXT NOT NULL DEFAULT '[]',
        checks_declared TEXT NOT NULL DEFAULT '[]',
        new_tokens INTEGER NOT NULL DEFAULT 0,
        processed_tokens INTEGER NOT NULL DEFAULT 0,
        seconds INTEGER NOT NULL DEFAULT 0,
        steps INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        outcome TEXT NOT NULL DEFAULT 'unknown',
        outcome_at TEXT NOT NULL DEFAULT ''
    )""",
    "CREATE INDEX cases_project ON cases(project, created_at)",
    "CREATE INDEX cases_conversation ON cases(conversation_id, created_at)",
    """CREATE TABLE attempts (
        id TEXT PRIMARY KEY,
        project TEXT NOT NULL,
        kind TEXT NOT NULL,
        engine TEXT NOT NULL,
        model TEXT NOT NULL DEFAULT '',
        conversation_id TEXT,
        result TEXT NOT NULL,
        error_kind TEXT NOT NULL DEFAULT '',
        prompt TEXT NOT NULL DEFAULT '',
        new_tokens INTEGER NOT NULL DEFAULT 0,
        seconds INTEGER NOT NULL DEFAULT 0,
        steps INTEGER NOT NULL DEFAULT 0,
        loop_suspected INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL
    )""",
    "CREATE INDEX attempts_project ON attempts(project, created_at)",
)


class CaseBankError(RuntimeError):
    """The database cannot be used (a newer version wrote it)."""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def scrub(text: str) -> str:
    """The text with the access key, the project's secrets and anything that looks like a secret hidden."""
    return redact_secrets(text, known_secrets=project_secrets.known_with(""))[0]


_CONTEXT_BLOCK = re.compile(re.escape(CONTEXT_OPEN) + r".*?" + re.escape(CONTEXT_CLOSE), re.DOTALL)


def owner_request(text: str) -> str:
    """What the owner asked: Loro's reply instruction and its context blocks are not part of the request."""
    text = _CONTEXT_BLOCK.sub("", text or "").strip()
    first, _, rest = text.partition("\n")
    if first.startswith(WRAPPER_STARTS):
        text = rest.strip()
    return text


def _scrub_path(text: str) -> str:
    return _ABSOLUTE_PATH.sub("<path>", scrub(text))


def _scrubbed(value: Any) -> Any:
    """A structure of the baseline with no secrets and no absolute paths in any of its texts."""
    if isinstance(value, str):
        return _scrub_path(value)
    if isinstance(value, dict):
        return {str(k): _scrubbed(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_scrubbed(v) for v in value]
    return value


def pin(root: Path, case_id: str, before_tree: str, after_tree: str, head: str) -> tuple[str, str]:
    """Wraps both trees in commits and keeps them alive under a ref that never leaves this computer.

    `commit-tree` runs no hooks and makes no signature; the author is fixed. ONE ref per case: `after` has `before`
    as its parent, so it keeps both."""
    parent = ["-p", head] if head else []
    before = _git(root, *_IDENTITY, "commit-tree", before_tree, *parent, "-m", f"loro case {case_id}: before").strip()
    after = _git(root, *_IDENTITY, "commit-tree", after_tree, "-p", before, "-m", f"loro case {case_id}: after").strip()
    _git(root, "update-ref", f"{REF_PREFIX}{case_id}", after)
    return before, after


def _unpin(root: Path, case_id: str) -> None:
    with suppress(OSError, subprocess.SubprocessError):  # the folder is gone, or Git says no: nothing to keep clean
        _git(root, "update-ref", "-d", f"{REF_PREFIX}{case_id}")


def _head(root: Path) -> str:
    try:
        return _git(root, "rev-parse", "-q", "--verify", "HEAD").strip()
    except (OSError, subprocess.SubprocessError):
        return ""  # a repository without commits yet


def _numstat(root: Path, before: str, after: str) -> tuple[int, int]:
    return numstat(root, before, after)


def _same_command(shown: str, declared: str) -> bool:
    shown, declared = " ".join(shown.split()), " ".join(declared.split())
    return bool(declared) and (declared in shown or shown in declared)


def declared_checks(project: Path) -> list[dict[str, str]]:
    """The checks the project itself declares (lint, tests, build): what to recognise among the commands of a turn."""
    from .project_actions import merged_project_actions  # heavy imports: only when a case is saved

    found = []
    for action in merged_project_actions(project, None):
        name = str(action.get("name") or "")
        if str(action.get("kind") or "") in _CHECK_KINDS or name.lower() in ("lint", "test", "tests", "build", "compilar"):
            found.append({"name": name, "command": str(action.get("command") or "")})
    return found


def command_records(commands: list[dict[str, Any]], checks: list[dict[str, str]]) -> list[dict[str, Any]]:
    """`{command, ok, declared}` of what the agent ran, never its output."""
    records = []
    for item in commands[:MAX_COMMANDS]:
        shown = str(item.get("command") or "")
        records.append({
            "command": scrub(shown)[:MAX_COMMAND], "ok": bool(item.get("ok")),
            "declared": any(_same_command(shown, check["command"]) for check in checks),
        })
    return records


class CaseBank:
    def __init__(self, data_dir: Path, enabled: Callable[[], bool],
                 baseline_source: Callable[[], dict[str, Any]] | None = None) -> None:
        self.path = data_dir / "cases.sqlite3"
        self.data_dir = data_dir
        self._enabled = enabled
        self._baseline_source = baseline_source
        self._tasks: set[asyncio.Task[None]] = set()
        self._baseline_checked = False

    # ----- the database -----

    @contextmanager
    def _connection(self, write: bool = False) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            if write:
                conn.execute("BEGIN IMMEDIATE")
            yield conn
            if write:
                conn.commit()
        except BaseException:
            if write:
                conn.rollback()
            raise
        finally:
            conn.close()

    def _ready(self) -> None:
        """Creates or migrates the database. Only called when something is to be written."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fresh = not self.path.exists()
        with self._connection(write=True) as conn:
            version = int(conn.execute("PRAGMA user_version").fetchone()[0])
            if version > SCHEMA_VERSION:
                raise CaseBankError(f"Case bank schema {version} is newer than {SCHEMA_VERSION}: update Loro")
            backup_before_migration(conn, self.path, current_version=version, target_version=SCHEMA_VERSION)
            if version == 0:
                for statement in _SCHEMA:
                    conn.execute(statement)
                conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        if fresh:
            with suppress(OSError):
                os.chmod(self.path, 0o600)

    def enabled(self) -> bool:
        return bool(self._enabled())

    # ----- saving -----

    def save_case(self, *, project: str, pin_root: str, kind: str, engine: str, model: str, conversation_id: str,
                  prompt: str, before_tree: str, after_tree: str, commands: list[dict[str, Any]],
                  usage: dict[str, Any], seconds: float, steps: int) -> str | None:
        """The case of a turn that changed files; its id, or None when Git could not keep the trees (no case)."""
        root = Path(pin_root)
        files = [name for _, name in changed(pin_root, before_tree, after_tree)]
        added, removed = _numstat(root, before_tree, after_tree)
        checks = declared_checks(root)
        case_id = uuid.uuid4().hex
        try:
            before_commit, after_commit = pin(root, case_id, before_tree, after_tree, _head(root))
        except (OSError, subprocess.SubprocessError):
            logger.warning("The case bank could not keep the state of a project: no case was saved", exc_info=True)
            self._unpin_quietly(root, case_id)
            return None
        text = scrub(prompt)
        cut = len(text) > MAX_PROMPT
        try:
            self._ready()
            with self._connection(write=True) as conn:
                conn.execute(
                    """INSERT INTO cases (id, project, kind, engine, model, conversation_id, prompt, prompt_cut, head_commit,
                       before_commit, after_commit, files, lines_added, lines_removed, commands, checks_declared,
                       new_tokens, processed_tokens, seconds, steps, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (case_id, project, kind, engine, model, conversation_id or None, text[:MAX_PROMPT], int(cut),
                     _head(root), before_commit, after_commit, json.dumps(files[:MAX_FILES]), added, removed,
                     json.dumps(command_records(commands, checks)), json.dumps([c["name"] for c in checks]),
                     int(usage.get("new_tokens") or 0), int(usage.get("processed_tokens") or 0), int(seconds), steps,
                     _now()),
                )
        except Exception:
            self._unpin_quietly(root, case_id)  # no row, no reason to keep the trees
            raise
        self.prune_project(project)
        return case_id

    @staticmethod
    def _unpin_quietly(root: Path, case_id: str) -> None:
        _unpin(root, case_id)

    def save_attempt(self, *, project: str, kind: str, engine: str, model: str, conversation_id: str, result: str,
                     error_kind: str, prompt: str, new_tokens: int, seconds: float, steps: int,
                     loop_suspected: bool = False) -> None:
        self._ready()
        with self._connection(write=True) as conn:
            conn.execute(
                """INSERT INTO attempts (id, project, kind, engine, model, conversation_id, result, error_kind, prompt,
                   new_tokens, seconds, steps, loop_suspected, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (uuid.uuid4().hex, project, kind, engine, model, conversation_id or None, result, error_kind,
                 scrub(prompt)[:ATTEMPT_PROMPT], new_tokens, int(seconds), steps, int(loop_suspected), _now()),
            )
        self.prune_project(project)

    def mark_outcome(self, conversation_id: str, outcome: str) -> bool:
        """What the owner did with the most recent case of a conversation. A weaker signal does not overwrite a stronger
        one. Without a bank (nothing was ever saved) there is nothing to mark."""
        if outcome not in OUTCOME_RANK or not conversation_id or not self.path.exists():
            return False
        with self._connection(write=True) as conn:
            row = conn.execute("SELECT id, outcome FROM cases WHERE conversation_id = ? ORDER BY created_at DESC LIMIT 1",
                               (conversation_id,)).fetchone()
            if row is None or OUTCOME_RANK.get(row["outcome"], 0) > OUTCOME_RANK[outcome]:
                return False
            conn.execute("UPDATE cases SET outcome = ?, outcome_at = ? WHERE id = ?", (outcome, _now(), row["id"]))
        return True

    # ----- keeping it small -----

    def prune_project(self, project: str) -> int:
        """Beyond 300 cases or 180 days, the oldest go with their refs; attempts: 90 days and 2000 rows."""
        if not self.path.exists():
            return 0
        now = datetime.now(UTC)
        gone: list[str] = []
        with self._connection(write=True) as conn:
            old = (now - timedelta(days=CASE_DAYS)).isoformat()
            rows = conn.execute("SELECT id, created_at FROM cases WHERE project = ? ORDER BY created_at DESC", (project,)).fetchall()
            for index, row in enumerate(rows):
                if index >= MAX_CASES or row["created_at"] < old:
                    gone.append(row["id"])
            conn.executemany("DELETE FROM cases WHERE id = ?", [(i,) for i in gone])
            cut = (now - timedelta(days=ATTEMPT_DAYS)).isoformat()
            conn.execute("DELETE FROM attempts WHERE project = ? AND created_at < ?", (project, cut))
            conn.execute(
                """DELETE FROM attempts WHERE project = ? AND id NOT IN
                   (SELECT id FROM attempts WHERE project = ? ORDER BY created_at DESC LIMIT ?)""",
                (project, project, MAX_ATTEMPTS))
        if gone and Path(project).is_dir():  # a folder that no longer exists: only the rows go
            for case_id in gone:
                _unpin(Path(project), case_id)
        return len(gone)

    def prune(self) -> int:
        """The periodic cleaning (maintenance): every project that has anything."""
        if not self.path.exists():
            return 0
        with self._connection() as conn:
            projects = [r[0] for r in conn.execute("SELECT project FROM cases UNION SELECT project FROM attempts")]
        return sum(self.prune_project(project) for project in projects)

    def summary(self, project: str) -> dict[str, Any]:
        empty: dict[str, Any] = {"count": 0, "oldest": "", "by_outcome": {}, "disk_refs": 0}
        if not self.path.exists():
            return empty
        with self._connection() as conn:
            rows = conn.execute("SELECT outcome, created_at FROM cases WHERE project = ?", (project,)).fetchall()
        if not rows:
            return empty
        by_outcome: dict[str, int] = {}
        for row in rows:
            by_outcome[row["outcome"]] = by_outcome.get(row["outcome"], 0) + 1
        refs = 0
        if Path(project).is_dir():
            with suppress(OSError, subprocess.SubprocessError):
                refs = len(_git(Path(project), "for-each-ref", "--format=%(refname)", REF_PREFIX.rstrip("/")).split())
        return {"count": len(rows), "oldest": min(r["created_at"] for r in rows), "by_outcome": by_outcome,
                "disk_refs": refs}

    def delete(self, project: str) -> int:
        """Every case and attempt of a project, with its refs. The owner asks for it: it works with the switch off too."""
        if not self.path.exists():
            return 0
        with self._connection(write=True) as conn:
            ids = [r[0] for r in conn.execute("SELECT id FROM cases WHERE project = ?", (project,))]
            conn.execute("DELETE FROM cases WHERE project = ?", (project,))
            conn.execute("DELETE FROM attempts WHERE project = ?", (project,))
        if Path(project).is_dir():
            for case_id in ids:
                _unpin(Path(project), case_id)
        return len(ids)

    def projects(self) -> list[str]:
        """The projects that have at least one case."""
        if not self.path.exists():
            return []
        with self._connection() as conn:
            return [str(r[0]) for r in conn.execute("SELECT DISTINCT project FROM cases ORDER BY project")]

    def rows(self, table: str, project: str) -> list[dict[str, Any]]:
        """Read back (tests, and the later measures). `table` is `cases` or `attempts`."""
        if table not in ("cases", "attempts") or not self.path.exists():
            return []
        with self._connection() as conn:
            return [dict(r) for r in conn.execute(f"SELECT * FROM {table} WHERE project = ? ORDER BY created_at", (project,))]

    # ----- the frozen baseline (2d) -----

    def ensure_baseline(self) -> bool:
        """The configuration of work of the first moment the bank was on, saved once, never updated. True if written now."""
        target = self.data_dir / "baseline" / "baseline.json"
        if self._baseline_source is None or target.exists():
            return False
        data = _scrubbed({"created_at": _now(), **self._baseline_source()})
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        atomic_write_text(target, json.dumps(data, indent=2, ensure_ascii=False), mode=0o600)
        return True

    # ----- watching a turn -----

    async def observed(
        self, events: AsyncIterator[dict[str, Any]], *, kind: str, engine: str, model: str, prompt: str,
        conversation_id: str, workdir: str | Path, project: str | Path | None = None,
        runtime: dict[str, Any] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """The events of a turn of the owner's (chat or the orchestrator's principal), unchanged. When the turn ends it
        is saved as a case or an attempt, after its last event went out and in a thread. With the switch off this is
        a plain pass-through: nothing is read from the project and nothing is written."""
        if not self.enabled():
            async for event in events:
                yield event
            return
        started = time.monotonic()
        # The loop watch speaks after this generator (in the run service), so it leaves its mark on the run's state.
        if runtime is not None:
            runtime.pop("loop_suspected", None)
        before = await asyncio.to_thread(self._look, workdir)
        commands: list[dict[str, Any]] = []
        steps: set[Any] = set()
        end: dict[str, Any] | None = None
        after: tuple[str, str] | None = None
        try:
            async for event in events:
                if event.get("type") == "status" and event.get("state") == "tool":
                    steps.add(event.get("step_index", len(steps)))
                    if event.get("command") and event.get("step_state") in ("DONE", "FAILED"):
                        failed = event.get("step_state") == "FAILED" or bool(event.get("exit_code"))
                        commands.append({"command": str(event["command"]), "ok": not failed})
                if event.get("type") in ENDED and end is None:
                    end = event
                    if before is not None and event["type"] == "done":
                        after = await asyncio.to_thread(self._look, before[0])  # before the owner can touch anything
                yield event
        finally:
            close = getattr(events, "aclose", None)
            if close is not None:
                await close()
            job = dict(kind=kind, engine=engine, model=model, prompt=prompt, conversation_id=conversation_id,
                       project=str(project or workdir), before=before, after=after, end=end, commands=commands,
                       steps=len(steps), seconds=time.monotonic() - started,
                       loop=bool(runtime and runtime.get("loop_suspected")))
            task = asyncio.create_task(asyncio.to_thread(self._finish, job))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    @staticmethod
    def _look(workdir: str | Path) -> tuple[str, str] | None:
        try:
            return snapshot(workdir)
        except Exception:  # noqa: BLE001 - a project that cannot be looked at is just not a case
            return None

    def _finish(self, job: dict[str, Any]) -> None:
        """Saves what a turn left. Whatever goes wrong stays here: the turn is over and must not feel it."""
        try:
            if not self.enabled():
                return
            self._save_turn(job)
            if not self._baseline_checked:
                self._baseline_checked = True
                self.ensure_baseline()
        except Exception:  # noqa: BLE001
            logger.warning("The case bank could not save a turn", exc_info=True)

    def _save_turn(self, job: dict[str, Any]) -> None:
        end, before, after = job["end"], job["before"], job["after"]
        project = project_key(job["project"]) or job["project"]
        common: dict[str, Any] = dict(project=project, kind=job["kind"], engine=job["engine"], model=job["model"],
                      prompt=owner_request(job["prompt"]), steps=job["steps"], seconds=job["seconds"])
        conversation = str((end or {}).get("conversation_id") or job["conversation_id"] or "")
        usage = (end or {}).get("usage") if isinstance((end or {}).get("usage"), dict) else {}
        seconds = float((end or {}).get("duration_seconds") or job["seconds"])
        if before is None:
            result = "not_git"
        elif end is None or end.get("type") == "cancelled":
            result = "cancelled"
        elif end.get("type") == "error":
            result = "quota" if classify_error(str(end.get("message") or "")) == "quota" else "failed"
        elif after is None:
            result = "failed"  # the closing look failed: there is nothing to compare
        elif after[1] == before[1]:
            result = "no_changes"
        else:
            result = ""
        if result:
            kept = str((end or {}).get("error_kind") or "") if result in ("failed", "quota") else ""
            self.save_attempt(**{**common, "seconds": seconds}, conversation_id=conversation, result=result,
                              error_kind=kept, new_tokens=int((usage or {}).get("new_tokens") or 0),
                              loop_suspected=bool(job.get("loop")))
            return
        assert before is not None and after is not None
        self.save_case(**{**common, "seconds": seconds}, pin_root=before[0], conversation_id=conversation,
                       before_tree=before[1], after_tree=after[1], commands=job["commands"], usage=usage or {})


def build_baseline(cfg: Any, *, version: str, engines: list[str], profile: Any, entries: list[dict[str, Any]],
                   skills: list[dict[str, Any]]) -> dict[str, Any]:
    """What Loro was working with when the bank was first on: titles and fingerprints, never the texts."""
    return {
        "loro_version": version,
        "engines": {engine_id: {"available": engine_id in engines, "default_model": s.default_model,
                                "default_effort": s.default_effort, "permission": s.permission,
                                "timeout_seconds": s.timeout_seconds, "knowledge_mcp": s.knowledge_mcp}
                    for engine_id, s in cfg.engines.items()},
        "orchestrator": profile.as_dict() if profile is not None else None,
        "automation": asdict(cfg.automation),
        "memories": [{"title": str(e.get("title") or ""), "scope": str(e.get("scope") or ""),
                      "fingerprint": hashlib.sha256(str(e.get("text") or "").encode()).hexdigest()[:12]} for e in entries],
        "skills": [{"name": str(s.get("name") or ""), "scope": str(s.get("scope") or ""), "enabled": bool(s.get("enabled", True))}
                   for s in skills],
    }
