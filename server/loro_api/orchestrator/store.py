"""SQLite storage of orchestrations: messages, executor sessions, pending reports, ratings and
profile proposals."""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .. import i18n
from ..db_backup import backup_before_migration
from ..protected_paths import is_protected
from .markers import RATINGS
from .models import OrchestratorProfile, Participant, strip_proposed_capabilities

SCHEMA_VERSION = 5


def _now() -> str:
    return datetime.now(UTC).isoformat()


class OrchestrationStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def patch_folder(self, orchestration_id: str) -> Path:
        return self.path.parent / "orchestrations" / orchestration_id / "parches"

    @contextmanager
    def _connection(self, write: bool = False) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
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

    def initialize(self) -> None:
        with self._connection(write=True) as conn:
            version = int(conn.execute("PRAGMA user_version").fetchone()[0])
            if version > SCHEMA_VERSION:
                raise RuntimeError(f"Orchestration schema {version} is newer than {SCHEMA_VERSION}")
            backup_before_migration(conn, self.path, current_version=version, target_version=SCHEMA_VERSION)
            if version == 0:
                conn.execute(
                    """CREATE TABLE orchestrations (
                        id TEXT PRIMARY KEY,
                        title TEXT NOT NULL,
                        workdir TEXT NOT NULL,
                        profile_json TEXT NOT NULL,
                        principal_engine TEXT NOT NULL,
                        principal_conversation_id TEXT,
                        executor_engine TEXT,
                        executor_conversation_id TEXT,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )"""
                )
                conn.execute(
                    """CREATE TABLE orchestration_messages (
                        orchestration_id TEXT NOT NULL REFERENCES orchestrations(id) ON DELETE CASCADE,
                        seq INTEGER NOT NULL,
                        role TEXT NOT NULL,
                        text TEXT NOT NULL,
                        meta_json TEXT NOT NULL DEFAULT '{}',
                        created_at TEXT NOT NULL,
                        PRIMARY KEY (orchestration_id, seq)
                    )"""
                )
            if version < 2:
                conn.execute(
                    """CREATE TABLE orchestration_workers (
                        orchestration_id TEXT NOT NULL REFERENCES orchestrations(id) ON DELETE CASCADE,
                        executor_id TEXT NOT NULL,
                        engine TEXT NOT NULL,
                        model TEXT NOT NULL DEFAULT '',
                        conversation_id TEXT,
                        created_at TEXT NOT NULL,
                        PRIMARY KEY (orchestration_id, executor_id)
                    )"""
                )
                for row in conn.execute(
                    "SELECT id, profile_json, executor_engine, executor_conversation_id, created_at FROM orchestrations"
                ):
                    if not row["executor_engine"]:
                        continue
                    old_profile = OrchestratorProfile.from_dict(json.loads(row["profile_json"]))
                    old_model = old_profile.executor.model if old_profile.executor else ""
                    conn.execute(
                        """INSERT INTO orchestration_workers
                           (orchestration_id, executor_id, engine, model, conversation_id, created_at)
                           VALUES (?, ?, ?, ?, ?, ?)""",
                        (row["id"], f"{row['executor_engine']}-1", row["executor_engine"], old_model,
                         row["executor_conversation_id"], row["created_at"]),
                    )
            if version < 3:
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS aptitude_dismissals (
                        executor_id TEXT NOT NULL, model TEXT NOT NULL, area TEXT NOT NULL,
                        evidence_count INTEGER NOT NULL, dismissed_at TEXT NOT NULL,
                        PRIMARY KEY (executor_id, model, area))"""
                )
            if version < 4:
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS profile_proposals (
                        id TEXT PRIMARY KEY, name TEXT NOT NULL, profile_json TEXT NOT NULL,
                        source TEXT NOT NULL, summary TEXT NOT NULL DEFAULT '',
                        status TEXT NOT NULL DEFAULT 'pending', created_at TEXT NOT NULL)"""
                )
            if version < 5:
                # A background report the principal has not received yet (REV-066): it survives a restart.
                conn.execute("ALTER TABLE orchestrations ADD COLUMN pending_report_json TEXT")
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def create(self, title: str, workdir: str, profile: OrchestratorProfile) -> dict[str, Any]:
        profile = profile.copy()
        oid = uuid.uuid4().hex[:16]
        now = _now()
        with self._connection(write=True) as conn:
            conn.execute(
                """INSERT INTO orchestrations (id, title, workdir, profile_json, principal_engine, executor_engine,
                   created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (oid, title[:120] or i18n.t("Orchestration"), workdir, json.dumps(profile.as_dict()), profile.principal.engine,
                 profile.executor.engine if profile.executor else None, now, now),
            )
            for worker in profile.executors:
                conn.execute(
                    """INSERT INTO orchestration_workers
                       (orchestration_id, executor_id, engine, model, created_at) VALUES (?, ?, ?, ?, ?)""",
                    (oid, worker.id, worker.engine, worker.model, now),
                )
        got = self.get(oid)
        assert got is not None
        return got

    def get(self, oid: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute("SELECT * FROM orchestrations WHERE id = ?", (oid,)).fetchone()
            return dict(row) if row else None

    def recent(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._connection() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM orchestrations ORDER BY updated_at DESC LIMIT ?", (limit,))]

    def set_conversation(self, oid: str, role: str, conversation_id: str) -> None:
        column = "principal_conversation_id" if role == "principal" else "executor_conversation_id"
        with self._connection(write=True) as conn:
            conn.execute(f"UPDATE orchestrations SET {column} = ?, updated_at = ? WHERE id = ?", (conversation_id, _now(), oid))
            if role == "executor":
                row = conn.execute("SELECT profile_json FROM orchestrations WHERE id = ?", (oid,)).fetchone()
                if row:
                    profile = OrchestratorProfile.from_dict(json.loads(row["profile_json"]))
                    worker = next((w for w in profile.executors if w.default), profile.executors[0] if profile.executors else None)
                    if worker and profile.executor and worker.engine == profile.executor.engine:
                        conn.execute(
                            """UPDATE orchestration_workers SET conversation_id = ?
                               WHERE orchestration_id = ? AND executor_id = ?""",
                            (conversation_id, oid, worker.id),
                        )

    def forget_principal_conversation(self, oid: str) -> None:
        """C-48: the principal's next turn starts a new conversation of its engine (with a summary)."""
        with self._connection(write=True) as conn:
            conn.execute("UPDATE orchestrations SET principal_conversation_id = NULL, updated_at = ? WHERE id = ?",
                         (_now(), oid))

    def replace_participant(self, oid: str, role: str, profile: OrchestratorProfile) -> None:
        """After a substitution: the orchestration keeps going with the new engine and a new conversation."""
        engine = profile.principal.engine if role == "principal" else (profile.executor.engine if profile.executor else None)
        engine_col, conv_col = (("principal_engine", "principal_conversation_id") if role == "principal"
                                else ("executor_engine", "executor_conversation_id"))
        with self._connection(write=True) as conn:
            conn.execute(
                f"UPDATE orchestrations SET profile_json = ?, {engine_col} = ?, {conv_col} = NULL, updated_at = ? WHERE id = ?",
                (json.dumps(profile.as_dict()), engine, _now(), oid),
            )

    def refresh_profile(self, oid: str, profile: OrchestratorProfile, *, reset_principal: bool) -> None:
        """Move an existing orchestration to the current profile. Executors that keep their id keep their
        conversation; a new one gets a row; one whose engine changed starts over. The principal keeps its
        conversation unless `reset_principal` (its engine changed)."""
        with self._connection(write=True) as conn:
            now = _now()
            conn.execute(
                "UPDATE orchestrations SET profile_json = ?, principal_engine = ?, executor_engine = ?, updated_at = ? WHERE id = ?",
                (json.dumps(profile.as_dict()), profile.principal.engine,
                 profile.executor.engine if profile.executor else None, now, oid),
            )
            if reset_principal:
                conn.execute("UPDATE orchestrations SET principal_conversation_id = NULL WHERE id = ?", (oid,))
            for worker in profile.executors:
                row = conn.execute(
                    "SELECT engine FROM orchestration_workers WHERE orchestration_id = ? AND executor_id = ?",
                    (oid, worker.id),
                ).fetchone()
                if row is None:
                    conn.execute(
                        """INSERT INTO orchestration_workers
                           (orchestration_id, executor_id, engine, model, created_at) VALUES (?, ?, ?, ?, ?)""",
                        (oid, worker.id, worker.engine, worker.model, now),
                    )
                else:
                    conn.execute(
                        """UPDATE orchestration_workers SET model = ?, engine = ?,
                           conversation_id = CASE WHEN engine = ? THEN conversation_id ELSE NULL END
                           WHERE orchestration_id = ? AND executor_id = ?""",
                        (worker.model, worker.engine, worker.engine, oid, worker.id),
                    )

    def rate_delegation(self, oid: str, delegation_id: str, rating: str, by: str, reason: str = "") -> bool:
        """Store a rating on the delegation's report. The user's rating is never overwritten by
        the principal's."""
        if rating not in RATINGS:
            return False
        changed = False
        with self._connection(write=True) as conn:
            for row in conn.execute(
                "SELECT seq, meta_json FROM orchestration_messages WHERE orchestration_id = ? AND role = 'report'", (oid,)
            ).fetchall():
                meta = json.loads(row["meta_json"])
                if meta.get("delegation_id") != delegation_id or (by == "principal" and meta.get("rating_by") == "usuario"):
                    continue
                meta.update(rating=rating, rating_by=by, rating_reason=reason[:200])
                conn.execute("UPDATE orchestration_messages SET meta_json = ? WHERE orchestration_id = ? AND seq = ?",
                             (json.dumps(meta, ensure_ascii=False), oid, row["seq"]))
                changed = True
        return changed

    def set_plan_status(self, oid: str, plan_id: str, status: str, *, only_from: str = "") -> bool:
        """Task 73: change the status of the plan `plan_id` (kept in the meta of the principal's answer).

        With `only_from`, only a plan in that status changes (a plan approved twice runs once). True if it changed.
        """
        with self._connection(write=True) as conn:
            for row in conn.execute(
                "SELECT seq, meta_json FROM orchestration_messages WHERE orchestration_id = ? AND role = 'principal' "
                "ORDER BY seq DESC", (oid,)
            ).fetchall():
                meta = json.loads(row["meta_json"])
                plan = meta.get("plan")
                if not isinstance(plan, dict) or plan.get("id") != plan_id:
                    continue
                if only_from and plan.get("status") != only_from:
                    return False
                plan["status"] = status
                conn.execute("UPDATE orchestration_messages SET meta_json = ? WHERE orchestration_id = ? AND seq = ?",
                             (json.dumps(meta, ensure_ascii=False), oid, row["seq"]))
                conn.execute("UPDATE orchestrations SET updated_at = ? WHERE id = ?", (_now(), oid))
                return True
        return False

    def set_versions(self, oid: str, versions: dict[str, Any]) -> bool:
        """Task 67: replace the set of versions with the same id (kept in the meta of the answer). True if found."""
        with self._connection(write=True) as conn:
            for row in conn.execute(
                "SELECT seq, meta_json FROM orchestration_messages WHERE orchestration_id = ? AND role = 'principal' "
                "ORDER BY seq DESC", (oid,)
            ).fetchall():
                meta = json.loads(row["meta_json"])
                found = meta.get("versions")
                if not isinstance(found, dict) or found.get("id") != versions.get("id"):
                    continue
                meta["versions"] = versions
                conn.execute("UPDATE orchestration_messages SET meta_json = ? WHERE orchestration_id = ? AND seq = ?",
                             (json.dumps(meta, ensure_ascii=False), oid, row["seq"]))
                conn.execute("UPDATE orchestrations SET updated_at = ? WHERE id = ?", (_now(), oid))
                return True
        return False

    def rate_last_request(self, oid: str, positive: bool) -> int:
        """The user's thumbs on the final answer: applies to every delegation of the last request."""
        with self._connection() as conn:
            rows = conn.execute(
                "SELECT seq, role, meta_json FROM orchestration_messages WHERE orchestration_id = ? ORDER BY seq", (oid,)
            ).fetchall()
        start = max((row["seq"] for row in rows if row["role"] == "user"), default=0)
        ids = {json.loads(row["meta_json"]).get("delegation_id") for row in rows
               if row["seq"] > start and row["role"] == "report"}
        return sum(self.rate_delegation(oid, d, "bien" if positive else "mal", "usuario") for d in ids if d)

    def all_messages_since(self, since: str) -> list[dict[str, Any]]:
        """Messages of every orchestration updated since `since` (ISO), for aptitude statistics."""
        with self._connection() as conn:
            rows = conn.execute(
                """SELECT m.orchestration_id, m.seq, m.role, m.text, m.meta_json, m.created_at
                   FROM orchestration_messages m JOIN orchestrations o ON o.id = m.orchestration_id
                   WHERE o.updated_at >= ? ORDER BY m.orchestration_id, m.seq""", (since,),
            ).fetchall()
        return [{"orchestration_id": r["orchestration_id"], "seq": r["seq"], "role": r["role"], "text": r["text"],
                 "meta": json.loads(r["meta_json"]), "created_at": r["created_at"]} for r in rows]

    def project_delegations(self, workdir: str) -> list[dict[str, Any]]:
        """Delegations and reports of every orchestration in `workdir`, oldest first, for the principal's team
        history (task 70). Each message carries `workdir`, like the aptitude statistics expect."""
        with self._connection() as conn:
            rows = conn.execute(
                """SELECT m.orchestration_id, m.role, m.meta_json, m.created_at
                   FROM orchestration_messages m JOIN orchestrations o ON o.id = m.orchestration_id
                   WHERE o.workdir = ? AND m.role IN ('delegation', 'report')
                   ORDER BY m.created_at, m.orchestration_id, m.seq""", (workdir,),
            ).fetchall()
        return [{"orchestration_id": r["orchestration_id"], "role": r["role"], "meta": json.loads(r["meta_json"]),
                 "created_at": r["created_at"], "workdir": workdir} for r in rows]

    def delegation_messages(self, oids: list[str]) -> dict[str, list[dict[str, Any]]]:
        """Delegations and reports of these orchestrations in order, for their children in the conversation
        list (CAP-2). The text is kept only for delegations (their title); reports can be long."""
        found: dict[str, list[dict[str, Any]]] = {oid: [] for oid in oids}
        if not oids:
            return found
        with self._connection() as conn:
            rows = conn.execute(
                f"""SELECT orchestration_id, role, CASE WHEN role = 'delegation' THEN substr(text, 1, 400) ELSE '' END
                          AS text, meta_json, created_at
                   FROM orchestration_messages
                   WHERE orchestration_id IN ({",".join("?" * len(oids))}) AND role IN ('delegation', 'report')
                   ORDER BY orchestration_id, seq""", oids,
            ).fetchall()
        for r in rows:
            found[r["orchestration_id"]].append({"role": r["role"], "text": r["text"], "meta": json.loads(r["meta_json"]),
                                                 "created_at": r["created_at"]})
        return found

    def dismissals(self) -> dict[tuple[str, str, str], int]:
        with self._connection() as conn:
            return {(r["executor_id"], r["model"], r["area"]): int(r["evidence_count"])
                    for r in conn.execute("SELECT * FROM aptitude_dismissals")}

    def dismiss(self, executor_id: str, model: str, area: str, evidence_count: int) -> None:
        with self._connection(write=True) as conn:
            conn.execute(
                """INSERT INTO aptitude_dismissals (executor_id, model, area, evidence_count, dismissed_at)
                   VALUES (?, ?, ?, ?, ?) ON CONFLICT(executor_id, model, area)
                   DO UPDATE SET evidence_count = excluded.evidence_count, dismissed_at = excluded.dismissed_at""",
                (executor_id, model, area, evidence_count, _now()),
            )

    def add_message(self, oid: str, role: str, text: str, meta: dict[str, Any] | None = None) -> None:
        with self._connection(write=True) as conn:
            seq = int(conn.execute(
                "SELECT COALESCE(MAX(seq), 0) + 1 FROM orchestration_messages WHERE orchestration_id = ?", (oid,)
            ).fetchone()[0])
            conn.execute(
                "INSERT INTO orchestration_messages (orchestration_id, seq, role, text, meta_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (oid, seq, role, text, json.dumps(meta or {}, ensure_ascii=False), _now()),
            )
            conn.execute("UPDATE orchestrations SET updated_at = ? WHERE id = ?", (_now(), oid))

    def pending_version_roots(self) -> list[str]:
        """Folders of the executor copies of every set of versions still waiting for the owner's choice."""
        roots: list[str] = []
        with self._connection() as conn:
            for row in conn.execute("SELECT meta_json FROM orchestration_messages WHERE role = 'principal' "
                                    "AND meta_json LIKE '%\"versions\"%'"):
                versions = json.loads(row["meta_json"]).get("versions")
                if not isinstance(versions, dict) or versions.get("status") != "pending":
                    continue
                roots += [str(item["copy"]["root"]) for item in versions.get("items") or []
                          if isinstance(item, dict) and isinstance(item.get("copy"), dict) and item["copy"].get("root")]
        return roots

    def messages(self, oid: str, role: str | None = None) -> list[dict[str, Any]]:
        """All the messages of an orchestration, or only those of one `role` (full reports are big: do not load them all
        to look at the team's talk)."""
        with self._connection() as conn:
            rows = conn.execute(
                "SELECT seq, role, text, meta_json, created_at FROM orchestration_messages "
                "WHERE orchestration_id = ?" + (" AND role = ?" if role else "") + " ORDER BY seq",
                (oid, role) if role else (oid,),
            )
            return [{**{k: r[k] for k in ("seq", "role", "text", "created_at")}, "meta": json.loads(r["meta_json"])} for r in rows]

    def team_owner_entries(self) -> list[dict[str, Any]]:
        """CAP-13: the team messages of every orchestration that ever sent a question to the owner, to find the
        cards still waiting («Waiting for you»): `{"orchestration_id", "title", "messages"}`."""
        with self._connection() as conn:
            oids = [r[0] for r in conn.execute(
                """SELECT DISTINCT orchestration_id FROM orchestration_messages
                   WHERE role = 'team' AND json_extract(meta_json, '$.kind') = 'owner_question'""")]
            found = []
            for oid in oids:
                title = conn.execute("SELECT title FROM orchestrations WHERE id = ?", (oid,)).fetchone()
                rows = conn.execute(
                    """SELECT seq, role, text, meta_json, created_at FROM orchestration_messages
                       WHERE orchestration_id = ? AND role = 'team' ORDER BY seq""", (oid,)).fetchall()
                found.append({"orchestration_id": oid, "title": title[0] if title else "",
                              "messages": [{**{k: r[k] for k in ("seq", "role", "text", "created_at")},
                                            "meta": json.loads(r["meta_json"])} for r in rows]})
        return found

    def _change_pending_reports(self, oid: str, change: Callable[[list[dict[str, Any]]], list[dict[str, Any]]]) -> bool:
        """Apply `change` to the orchestration's pending reports in one transaction; False if it does not exist."""
        with self._connection(write=True) as conn:
            row = conn.execute("SELECT pending_report_json FROM orchestrations WHERE id = ?", (oid,)).fetchone()
            if row is None:
                return False
            reports = change(json.loads(row[0]) if row[0] else [])
            conn.execute("UPDATE orchestrations SET pending_report_json = ? WHERE id = ?",
                         (json.dumps(reports, ensure_ascii=False) if reports else None, oid))
            return True

    def add_pending_report(self, oid: str, report: dict[str, Any]) -> bool:
        """Keep a background report that still has to reach the principal (REV-066): it survives a restart."""
        return self._change_pending_reports(oid, lambda reports: [*reports, report])

    def update_pending_report(self, oid: str, report_id: str, **fields: Any) -> None:
        self._change_pending_reports(oid, lambda reports: [
            {**r, **fields} if r.get("id") == report_id else r for r in reports])

    def remove_pending_report(self, oid: str, report_id: str) -> bool:
        """Forget a pending report (delivered or discarded); False if it was not there."""
        found = False

        def drop(reports: list[dict[str, Any]]) -> list[dict[str, Any]]:
            nonlocal found
            kept = [r for r in reports if r.get("id") != report_id]
            found = len(kept) < len(reports)
            return kept

        return self._change_pending_reports(oid, drop) and found

    def pending_report(self, oid: str, report_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute("SELECT pending_report_json FROM orchestrations WHERE id = ?", (oid,)).fetchone()
        return next((r for r in json.loads(row[0]) if r.get("id") == report_id), None) if row and row[0] else None

    def pending_reports(self) -> list[dict[str, Any]]:
        """Every undelivered report, with its orchestration: `{"orchestration_id", "title", "engine", "report"}`."""
        with self._connection() as conn:
            rows = conn.execute(
                """SELECT id, title, principal_engine, pending_report_json FROM orchestrations
                   WHERE pending_report_json IS NOT NULL ORDER BY updated_at DESC"""
            ).fetchall()
        return [{"orchestration_id": r["id"], "title": r["title"], "engine": r["principal_engine"], "report": report}
                for r in rows for report in json.loads(r["pending_report_json"])]

    def delete(self, oid: str) -> bool:
        with self._connection(write=True) as conn:
            conn.execute("DELETE FROM orchestration_messages WHERE orchestration_id = ?", (oid,))
            conn.execute("DELETE FROM orchestration_workers WHERE orchestration_id = ?", (oid,))
            return conn.execute("DELETE FROM orchestrations WHERE id = ?", (oid,)).rowcount > 0

    def internal_conversations(self) -> set[str]:
        """Conversation ids used inside orchestrations (hidden from the normal lists)."""
        with self._connection() as conn:
            rows = conn.execute("SELECT principal_conversation_id, executor_conversation_id FROM orchestrations")
            ids = {cid for row in rows for cid in row if cid}
            ids.update(row[0] for row in conn.execute(
                "SELECT conversation_id FROM orchestration_workers WHERE conversation_id IS NOT NULL"
            ))
            return ids

    def workers(self, oid: str) -> list[dict[str, Any]]:
        with self._connection() as conn:
            return [dict(row) for row in conn.execute(
                """SELECT executor_id, engine, model, conversation_id FROM orchestration_workers
                   WHERE orchestration_id = ? ORDER BY created_at, executor_id""", (oid,)
            )]

    def set_worker_conversation(self, oid: str, executor_id: str, conversation_id: str) -> None:
        with self._connection(write=True) as conn:
            conn.execute(
                "UPDATE orchestration_workers SET conversation_id = ? WHERE orchestration_id = ? AND executor_id = ?",
                (conversation_id, oid, executor_id),
            )
            row = conn.execute(
                "SELECT engine FROM orchestration_workers WHERE orchestration_id = ? AND executor_id = ?",
                (oid, executor_id),
            ).fetchone()
            if row:
                conn.execute(
                    """UPDATE orchestrations SET executor_engine = ?, executor_conversation_id = ?, updated_at = ?
                       WHERE id = ?""", (row["engine"], conversation_id, _now(), oid),
                )

    def activate_worker(self, oid: str, executor_id: str) -> None:
        """Mirror the active worker in legacy columns for older clients and list labels."""
        with self._connection(write=True) as conn:
            row = conn.execute(
                "SELECT engine, conversation_id FROM orchestration_workers WHERE orchestration_id = ? AND executor_id = ?",
                (oid, executor_id),
            ).fetchone()
            if row:
                conn.execute(
                    """UPDATE orchestrations SET executor_engine = ?, executor_conversation_id = ?, updated_at = ?
                       WHERE id = ?""", (row["engine"], row["conversation_id"], _now(), oid),
                )

    def register_worker(self, oid: str, executor_id: str, participant: Participant) -> None:
        """Keep fallback child conversations hidden even when they are not in the saved team."""
        with self._connection(write=True) as conn:
            conn.execute(
                """INSERT INTO orchestration_workers
                   (orchestration_id, executor_id, engine, model, created_at) VALUES (?, ?, ?, ?, ?)""",
                (oid, executor_id, participant.engine, participant.model, _now()),
            )

    def create_profile_proposal(self, name: str, profile: OrchestratorProfile, *, source: str, summary: str = "") -> dict[str, Any]:
        safe = strip_proposed_capabilities(profile)
        clean_name = name.strip()[:60] or i18n.t("Proposal")
        safe.name = clean_name
        pid = uuid.uuid4().hex[:10]
        now = _now()
        with self._connection(write=True) as conn:
            conn.execute(
                "INSERT INTO profile_proposals (id, name, profile_json, source, summary, status, created_at) "
                "VALUES (?, ?, ?, ?, ?, 'pending', ?)",
                (pid, clean_name, json.dumps(safe.as_dict(), ensure_ascii=False), source, summary[:400], now),
            )
        return {"id": pid, "name": clean_name, "profile": safe.as_dict(), "source": source,
                "summary": summary[:400], "status": "pending", "created_at": now}

    def list_profile_proposals(self, status: str = "pending") -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                "SELECT * FROM profile_proposals WHERE status = ? ORDER BY created_at DESC",
                (status,),
            ).fetchall()
        return [{
            "id": r["id"], "name": r["name"], "profile": json.loads(r["profile_json"]),
            "source": r["source"], "summary": r["summary"], "status": r["status"], "created_at": r["created_at"],
        } for r in rows]

    def get_profile_proposal(self, proposal_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            r = conn.execute("SELECT * FROM profile_proposals WHERE id = ?", (proposal_id,)).fetchone()
        if r is None:
            return None
        return {
            "id": r["id"], "name": r["name"], "profile": json.loads(r["profile_json"]),
            "source": r["source"], "summary": r["summary"], "status": r["status"], "created_at": r["created_at"],
        }

    def resolve_profile_proposal(self, proposal_id: str, status: str) -> bool:
        with self._connection(write=True) as conn:
            cur = conn.execute("UPDATE profile_proposals SET status = ? WHERE id = ? AND status = 'pending'",
                               (status, proposal_id))
            return cur.rowcount > 0


def offer_sent_files(messages: list[dict[str, Any]], download_registry: dict[str, Path]) -> list[dict[str, Any]]:
    """Files the principal sent (C-47) download again after a restart; their path stays on the server."""
    for message in messages:
        meta = message.get("meta") or {}
        if not meta.get("attachments"):
            continue
        offered = []
        for saved in meta["attachments"]:
            att = dict(saved)
            path = Path(str(att.pop("path", "") or ""))
            if att.get("id") and att["id"] not in download_registry and path.is_absolute() and path.is_file() \
                    and not is_protected(path):
                download_registry[str(att["id"])] = path
            offered.append(att)
        message["meta"] = {**meta, "attachments": offered}
    return messages
