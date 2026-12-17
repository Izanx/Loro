"""C-51: a summary of each batch of an orchestration, so the principal can recommend with data when the
orchestrator pays off and when the direct chat with subagents is enough.

A batch is one message of the user and everything the principal and its executors did until the next one,
background reports included. Only batches that delegated something are summarized.

The messages already say what was delegated and how each task ended. What they do not keep is every agent
turn: the principal's intermediate rounds leave no usage behind, and a task's time from the messages includes
waiting for a busy executor. So each agent turn of an orchestration is also logged here (`ChildRunLog`), in a
table of its own in the orchestrations database; batches recorded before it existed fall back to the messages.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import i18n
from .orchestrator.usage import usage_meta

TOKEN_KEYS = ("new_tokens", "input_tokens", "output_tokens", "processed_tokens")


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


class ChildRunLog:
    """When each agent turn of an orchestration ran and what it used. Its table is created on first use, so
    the orchestrations schema (and its version) stays as it is.

    71: each turn also keeps its task (`delegation_id`), engine and model, and the quota reading of its
    engine before and after it (`quota_before`, `quota_after`: `{"percent", "group", "window", "reset_at"}`,
    see `orchestration_cost.reading`). Rows written before that have them empty."""

    # Columns added after the table first shipped: added to an existing table on first use.
    _LATER_COLUMNS = (
        ("delegation_id", "TEXT NOT NULL DEFAULT ''"), ("engine", "TEXT NOT NULL DEFAULT ''"),
        ("model", "TEXT NOT NULL DEFAULT ''"), ("quota_before_json", "TEXT NOT NULL DEFAULT ''"),
        ("quota_after_json", "TEXT NOT NULL DEFAULT ''"),
    )

    def __init__(self, path: Path) -> None:
        self.path = path
        self._ready = False

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            if not self._ready:
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS orchestration_child_runs (
                        orchestration_id TEXT NOT NULL, role TEXT NOT NULL,
                        started_at TEXT NOT NULL, ended_at TEXT NOT NULL,
                        usage_json TEXT NOT NULL DEFAULT '{}')"""
                )
                conn.execute("CREATE INDEX IF NOT EXISTS orchestration_child_runs_id "
                             "ON orchestration_child_runs(orchestration_id)")
                present = {row["name"] for row in conn.execute("PRAGMA table_info(orchestration_child_runs)")}
                for name, kind in self._LATER_COLUMNS:
                    if name not in present:
                        try:
                            conn.execute(f"ALTER TABLE orchestration_child_runs ADD COLUMN {name} {kind}")
                        except sqlite3.OperationalError:  # another log of the same file added it first
                            pass
                conn.commit()
                self._ready = True
            yield conn
            conn.commit()
        finally:
            conn.close()

    def record(self, oid: str, role: str, started_at: str, usage: Any, ended_at: str = "", *,
               delegation_id: str = "", engine: str = "", model: str = "",
               quota_before: dict[str, Any] | None = None, quota_after: dict[str, Any] | None = None) -> int:
        """Log one turn; returns its row id, for `set_quota_after` when the reading after it comes later."""
        with self._connection() as conn:
            cursor = conn.execute(
                "INSERT INTO orchestration_child_runs (orchestration_id, role, started_at, ended_at, usage_json, "
                "delegation_id, engine, model, quota_before_json, quota_after_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (oid, role, started_at, ended_at or _now(), json.dumps(usage_meta(usage)), delegation_id, engine,
                 model, json.dumps(quota_before) if quota_before else "",
                 json.dumps(quota_after) if quota_after else ""),
            )
            return int(cursor.lastrowid or 0)

    def set_quota_after(self, row_id: int, reading: dict[str, Any] | None) -> None:
        if not reading:
            return
        with self._connection() as conn:
            conn.execute("UPDATE orchestration_child_runs SET quota_after_json = ? WHERE rowid = ?",
                         (json.dumps(reading), row_id))

    def runs(self, oid: str) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                "SELECT role, started_at, ended_at, usage_json, delegation_id, engine, model, quota_before_json, "
                "quota_after_json FROM orchestration_child_runs WHERE orchestration_id = ? ORDER BY started_at",
                (oid,),
            )
            return [{"role": r["role"], "started_at": r["started_at"], "ended_at": r["ended_at"],
                     "usage": json.loads(r["usage_json"] or "{}"), "delegation_id": r["delegation_id"] or "",
                     "engine": r["engine"] or "", "model": r["model"] or "",
                     "quota_before": json.loads(r["quota_before_json"]) if r["quota_before_json"] else None,
                     "quota_after": json.loads(r["quota_after_json"]) if r["quota_after_json"] else None}
                    for r in rows]


def _add_usage(totals: dict[str, int], usage: Any) -> None:
    norm = usage_meta(usage)
    for key in TOKEN_KEYS:
        totals[key] += int(norm.get(key, 0))


def _max_simultaneous(intervals: list[tuple[datetime, datetime]]) -> int:
    # An end and a start at the same instant do not overlap: ends go first.
    points = sorted([(start, 1) for start, _ in intervals] + [(end, -1) for _, end in intervals],
                    key=lambda point: (point[0], point[1]))
    best = current = 0
    for _, step in points:
        current += step
        best = max(best, current)
    return best


def _summarize(window: list[dict[str, Any]], runs: list[dict[str, Any]], start: datetime,
               until: datetime | None) -> dict[str, Any] | None:
    delegations = [m for m in window if m.get("role") == "delegation"]
    if not delegations:
        return None
    meta_of = [(m, m.get("meta") or {}) for m in window]
    # The last report of each task decides how it ended (a failed attempt can be followed by a replacement's).
    final: dict[str, dict[str, Any]] = {}
    for m, meta in meta_of:
        if m.get("role") == "report" and meta.get("delegation_id") and not meta.get("review"):
            final[str(meta["delegation_id"])] = m
    auto = by_hand = failed = running = 0
    fallback_busy: list[tuple[datetime, datetime]] = []
    for delegation in delegations:
        did = str((delegation.get("meta") or {}).get("delegation_id") or "")
        report = final.get(did)
        if report is None:
            running += 1
            continue
        meta = report.get("meta") or {}
        began, ended = _time(delegation.get("created_at")), _time(report.get("created_at"))
        if began and ended and ended >= began:
            fallback_busy.append((began, ended))
        if meta.get("failed"):
            failed += 1
        elif meta.get("applied") is False or meta.get("patch") or meta.get("conflicts") or meta.get("outside_kept"):
            by_hand += 1  # its changes, or part of them, were left in a patch for someone to apply
        else:
            auto += 1  # merged by Loro, or written straight in the folder (one executor in the foreground)
    not_launched = sum(1 for m, meta in meta_of if m.get("role") == "report" and meta.get("skipped"))
    retries = (sum(1 for d in delegations if (d.get("meta") or {}).get("continues"))
               + sum(1 for m, meta in meta_of
                     if m.get("role") == "error" and meta.get("substitution") and meta.get("role") == "executor"))

    in_window = []
    for run in runs:
        began = _time(run.get("started_at"))
        if began and began >= start and (until is None or began < until):
            in_window.append(run)
    tokens = dict.fromkeys(TOKEN_KEYS, 0)
    for run in in_window:
        _add_usage(tokens, run.get("usage"))
    if not in_window:  # recorded before the run log existed: what the messages kept
        for _, meta in meta_of:
            _add_usage(tokens, meta.get("usage"))
    busy = [(b, e) for run in in_window if run.get("role") == "executor"
            for b, e in [(_time(run.get("started_at")), _time(run.get("ended_at")))] if b and e and e >= b]
    if not busy:
        busy = fallback_busy

    times = [t for t in (_time(m.get("created_at")) for m in window) if t]
    times += [t for t in (_time(run.get("ended_at")) for run in in_window) if t]
    end = max([start, *times])
    wall = (end - start).total_seconds()
    busy_seconds = sum((e - b).total_seconds() for b, e in busy)
    return {
        "started_at": start.isoformat(),
        "ended_at": end.isoformat(),
        "seconds": int(round(wall)),
        "tokens": tokens["new_tokens"],
        "input_tokens": tokens["input_tokens"],
        "output_tokens": tokens["output_tokens"],
        "processed_tokens": tokens["processed_tokens"],
        "delegations": len(delegations),
        "applied_auto": auto,
        "applied_by_hand": by_hand,
        "failed": failed,
        "not_launched": not_launched,
        "running": running,
        "retries": retries,
        "busy_seconds": int(round(busy_seconds)),
        "parallelism": round(busy_seconds / wall, 1) if wall > 0 else 0.0,
        "max_parallel": _max_simultaneous(busy),
    }


def batches(messages: list[dict[str, Any]], runs: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """One summary per batch that delegated something, oldest first, numbered from 1."""
    windows: list[tuple[datetime, list[dict[str, Any]]]] = []
    for message in messages:
        if message.get("role") == "user":
            when = _time(message.get("created_at"))
            if when is not None:
                windows.append((when, []))
                continue
        if windows:
            windows[-1][1].append(message)
    out: list[dict[str, Any]] = []
    for index, (start, window) in enumerate(windows):
        until = windows[index + 1][0] if index + 1 < len(windows) else None
        summary = _summarize(window, runs or [], start, until)
        if summary is not None:
            out.append({"index": len(out) + 1, **summary})
    return out


def _duration(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds} s"
    minutes = round(seconds / 60)
    return f"{minutes} min" if minutes < 60 else f"{minutes // 60} h {minutes % 60} min"


def _decimal(value: float) -> str:
    text = f"{value:.1f}"
    return text.replace(".", ",") if i18n.language() == "es" else text


def principal_note(messages: list[dict[str, Any]], runs: list[dict[str, Any]] | None = None) -> str:
    """One line for the principal's next turn about the batch the user's previous message started; empty
    when that message delegated nothing or its tasks are still working. `messages` ends before the new
    message of the user."""
    last_user = max((i for i, m in enumerate(messages) if m.get("role") == "user"), default=-1)
    if last_user < 0:
        return ""
    found = batches(messages[last_user:], runs)
    if not found or found[-1]["running"]:
        return ""
    b = found[-1]
    return i18n.t(
        "[Loro, your last batch: {}, {} tokens, {} tasks ({} applied alone, {} applied by hand, {} failed, "
        "{} not launched), {} retries, parallelism ×{} (up to {} at once).]\n\n",
        _duration(b["seconds"]), b["tokens"], b["delegations"], b["applied_auto"], b["applied_by_hand"],
        b["failed"], b["not_launched"], b["retries"], _decimal(b["parallelism"]), b["max_parallel"],
    )
