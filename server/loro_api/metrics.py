"""Usage metrics of the relay / knowledge / orchestrator features (design doc §7 and §15 F).

They exist to improve the product (which engines run out of quota, which executors get the work,
whether proposals are useful), not to make decisions on their own. Only counts and short labels
are stored — never prompts, answers or file contents.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from . import i18n

KINDS = {
    "relevo": i18n.mark("Handovers between agents"),
    "rechazo_cuota": i18n.mark("Quota rejections"),
    "sesion_caducada": i18n.mark("Expired sessions"),
    "encargo": i18n.mark("Orchestrator tasks"),
    "encargo_paralelo": i18n.mark("Parallel tasks"),
    "sustitucion": i18n.mark("Quota substitutions"),
    "propuesta_memoria": i18n.mark("Memories proposed by agents"),
    "memoria_aprobada": i18n.mark("Approved memories"),
    "memoria_descartada": i18n.mark("Discarded memories"),
    "propuesta_skill": i18n.mark("Proposed skills"),
    "skill_creada": i18n.mark("Skills created"),
    "turno_interrumpido": i18n.mark("Turns interrupted by restarts"),
    "valoracion_encargo": i18n.mark("Task ratings"),
    "ajuste_aptitud": i18n.mark("Aptitudes adjusted"),
}


class MetricsStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def initialize(self) -> None:
        with self._connection() as conn:
            conn.execute(
                """CREATE TABLE IF NOT EXISTS metric_events (
                    kind TEXT NOT NULL, engine TEXT NOT NULL DEFAULT '', label TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL)"""
            )
            conn.execute("CREATE INDEX IF NOT EXISTS metric_events_time ON metric_events(created_at)")
            conn.execute(
                """CREATE TABLE IF NOT EXISTS turn_usage (
                    engine TEXT NOT NULL, model TEXT NOT NULL DEFAULT '',
                    new_tokens INTEGER NOT NULL DEFAULT 0, processed_tokens INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL)"""
            )
            conn.execute("CREATE INDEX IF NOT EXISTS turn_usage_time ON turn_usage(created_at)")

    def record(self, kind: str, engine: str = "", label: str = "") -> None:
        """Best effort: a metrics failure must never break the feature that reports it."""
        if kind not in KINDS:
            return
        try:
            with self._connection() as conn:
                conn.execute("INSERT INTO metric_events (kind, engine, label, created_at) VALUES (?, ?, ?, ?)",
                             (kind, engine[:40], label[:60], datetime.now(UTC).isoformat()))
        except sqlite3.Error:
            pass

    def record_usage(self, engine: str, model: str, new_tokens: int, processed_tokens: int) -> None:
        """Tokens of one finished turn. Best effort; only numbers and the model label are kept."""
        if new_tokens <= 0 and processed_tokens <= 0:
            return
        try:
            with self._connection() as conn:
                conn.execute(
                    "INSERT INTO turn_usage (engine, model, new_tokens, processed_tokens, created_at) VALUES (?, ?, ?, ?, ?)",
                    (engine[:40], model[:60], max(0, int(new_tokens)), max(0, int(processed_tokens)),
                     datetime.now(UTC).isoformat()),
                )
        except sqlite3.Error:
            pass

    def usage_summary(self, days: int = 30) -> dict[str, Any]:
        since = (datetime.now(UTC) - timedelta(days=days)).isoformat()
        with self._connection() as conn:
            def rows(group: str, limit: int) -> list[dict[str, Any]]:
                return [dict(r) for r in conn.execute(
                    f"""SELECT {group} AS key, COUNT(*) AS turns, SUM(new_tokens) AS new_tokens,
                        SUM(processed_tokens) AS processed_tokens FROM turn_usage WHERE created_at >= ?
                        GROUP BY key ORDER BY new_tokens DESC LIMIT ?""", (since, limit))]
            total = conn.execute(
                """SELECT COUNT(*) AS turns, COALESCE(SUM(new_tokens), 0) AS new_tokens,
                   COALESCE(SUM(processed_tokens), 0) AS processed_tokens FROM turn_usage WHERE created_at >= ?""",
                (since,),
            ).fetchone()
            by_engine = rows("engine", 10)
            by_model = rows("engine || ' · ' || model", 8)
            by_day = [dict(r) for r in conn.execute(
                """SELECT date(created_at, 'localtime') AS key, COUNT(*) AS turns, SUM(new_tokens) AS new_tokens,
                   SUM(processed_tokens) AS processed_tokens FROM turn_usage WHERE created_at >= ?
                   GROUP BY key ORDER BY key DESC LIMIT ?""", (since, max(days, 1)))]
        return {**dict(total), "by_engine": by_engine, "by_model": by_model, "by_day": by_day}

    def summary(self, days: int = 30) -> dict[str, Any]:
        since = (datetime.now(UTC) - timedelta(days=days)).isoformat()
        with self._connection() as conn:
            rows = conn.execute(
                """SELECT kind, engine, label, COUNT(*) AS n FROM metric_events WHERE created_at >= ?
                   GROUP BY kind, engine, label""", (since,),
            ).fetchall()
        out: dict[str, Any] = {}
        for row in rows:
            item = out.setdefault(row["kind"], {"title": i18n.t(KINDS[row["kind"]]), "total": 0, "by_engine": {}, "by_label": {}})
            item["total"] += row["n"]
            if row["engine"]:
                item["by_engine"][row["engine"]] = item["by_engine"].get(row["engine"], 0) + row["n"]
            if row["label"]:
                item["by_label"][row["label"]] = item["by_label"].get(row["label"], 0) + row["n"]
        ordered = [{"kind": k, **out[k]} for k in KINDS if k in out]
        return {"days": days, "metrics": ordered, "tokens": self.usage_summary(days)}
