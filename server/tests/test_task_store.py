"""Task persistence contract, including compatibility with the existing activity table."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from loro_api.task_store import TaskStore


class TaskStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "turn-activity.sqlite3"
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("CREATE TABLE activity (id INTEGER PRIMARY KEY, reply TEXT NOT NULL)")
            conn.execute("INSERT INTO activity(reply) VALUES ('old turn')")
        self.store = TaskStore(self.path)
        self.store.initialize()

    def test_migration_preserves_activity_and_is_repeatable(self) -> None:
        self.store.initialize()
        with closing(sqlite3.connect(self.path)) as conn, conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 3)
            self.assertEqual(conn.execute("SELECT reply FROM activity").fetchone()[0], "old turn")

    def test_link_does_not_move_a_conversation_between_tasks(self) -> None:
        first = self.store.create_task("Primera", "Objetivo A")
        second = self.store.create_task("Segunda", "Objetivo B")
        self.store.link_conversation(first["id"], "codex", "thread-1", "origin")
        self.store.link_conversation(first["id"], "codex", "thread-1", "origin")
        self.assertEqual(
            self.store.task_for_conversation("codex", "thread-1")["id"], first["id"]
        )
        with self.assertRaises(ValueError):
            self.store.link_conversation(second["id"], "codex", "thread-1", "origin")

    def test_ensure_task_reuses_source_conversation(self) -> None:
        first = self.store.ensure_task_for_conversation(
            "agy", "conversation-1", "Título", "Objetivo"
        )
        retried = self.store.ensure_task_for_conversation(
            "agy", "conversation-1", "Otro título", "Otro objetivo"
        )
        self.assertEqual(first["id"], retried["id"])
        self.assertEqual(retried["goal"], "Objetivo")

    def test_event_and_relay_request_retries_are_idempotent(self) -> None:
        task = self.store.create_task("Título", "Objetivo", scope="project", project="/repo")
        first = self.store.append_event(
            task["id"], "relay_started", {"engine": "agy"}, idempotency_key="request-1"
        )
        retried = self.store.append_event(
            task["id"], "relay_started", {"engine": "agy"}, idempotency_key="request-1"
        )
        self.assertEqual((first["event_id"], first["seq"]), (retried["event_id"], retried["seq"]))
        with self.assertRaises(ValueError):
            self.store.append_event(
                task["id"], "relay_started", {"engine": "claude"},
                idempotency_key="request-1",
            )
        relay = self.store.begin_relay(
            "request-1", task["id"], "codex", "thread-1", "agy",
            approved_packet="Continuar el trabajo", target_model="hydrogen",
        )
        retry = self.store.begin_relay(
            "request-1", task["id"], "codex", "thread-1", "agy",
            approved_packet="Continuar el trabajo", target_model="hydrogen",
        )
        self.assertEqual(relay, retry)
        with self.assertRaises(ValueError):
            self.store.begin_relay(
                "request-1", task["id"], "codex", "thread-1", "claude",
                approved_packet="Continuar el trabajo", target_model="hydrogen",
            )
        with self.assertRaises(ValueError):
            self.store.begin_relay(
                "request-1", task["id"], "codex", "thread-1", "agy",
                approved_packet="Texto distinto", target_model="hydrogen",
            )

    def test_relay_claim_is_atomic_and_completion_links_target(self) -> None:
        task = self.store.create_task("Título", "Objetivo")
        self.store.begin_relay(
            "request-2", task["id"], "codex", "thread-1", "claude",
            approved_packet="Paquete aprobado",
        )
        self.assertTrue(self.store.claim_relay("request-2"))
        self.assertFalse(self.store.claim_relay("request-2"))
        completed = self.store.complete_relay("request-2", "thread-2")
        self.assertEqual(completed["state"], "completed")
        self.assertEqual(self.store.task_for_conversation("claude", "thread-2")["id"], task["id"])
        self.assertEqual(self.store.complete_relay("request-2", "thread-2"), completed)
        with self.assertRaises(ValueError):
            self.store.complete_relay("request-2", "another-thread")
        with closing(sqlite3.connect(self.path)) as conn, conn:
            events = conn.execute(
                "SELECT type FROM task_events WHERE task_id = ? ORDER BY seq", (task["id"],)
            ).fetchall()
        self.assertEqual([row[0] for row in events],
                         ["relay_pending", "relay_running", "relay_completed"])

    def test_concurrent_claim_has_exactly_one_winner(self) -> None:
        task = self.store.create_task("Título", "Objetivo")
        self.store.begin_relay(
            "request-5", task["id"], "codex", "thread-1", "claude",
            approved_packet="Paquete aprobado",
        )
        with ThreadPoolExecutor(max_workers=8) as pool:
            claimed = list(pool.map(self.store.claim_relay, ["request-5"] * 8))
        self.assertEqual(claimed.count(True), 1)
        self.assertEqual(claimed.count(False), 7)

    def test_interrupted_relay_is_not_replayed(self) -> None:
        task = self.store.create_task("Título", "Objetivo")
        self.store.begin_relay(
            "request-3", task["id"], "codex", "thread-1", "agy",
            approved_packet="Paquete aprobado",
        )
        self.assertTrue(self.store.claim_relay("request-3"))
        self.assertEqual(self.store.interrupt_running_relays(), 1)
        self.assertEqual(self.store.get_relay("request-3")["state"], "interrupted")
        self.assertFalse(self.store.claim_relay("request-3"))
        with closing(sqlite3.connect(self.path)) as conn, conn:
            events = conn.execute(
                "SELECT type FROM task_events WHERE task_id = ? ORDER BY seq", (task["id"],)
            ).fetchall()
        self.assertEqual([row[0] for row in events][-1], "relay_interrupted")

    def test_failed_relay_is_not_replayed(self) -> None:
        task = self.store.create_task("Título", "Objetivo")
        self.store.begin_relay(
            "request-4", task["id"], "codex", "thread-1", "agy",
            approved_packet="Paquete aprobado",
        )
        self.assertTrue(self.store.claim_relay("request-4"))
        self.assertEqual(self.store.fail_relay("request-4")["state"], "failed")
        self.assertFalse(self.store.claim_relay("request-4"))

    def test_migrates_existing_v1_database(self) -> None:
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("PRAGMA user_version = 1")
            conn.execute("CREATE TABLE IF NOT EXISTS old_marker (value TEXT)")
        # A v1 database has the relay table without the new columns.
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("DROP TABLE relay_requests")
            conn.execute(
                """CREATE TABLE relay_requests (
                    request_id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks(id),
                    source_engine TEXT NOT NULL, source_conversation_id TEXT NOT NULL,
                    target_engine TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending',
                    target_conversation_id TEXT, created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL)"""
            )
            task = self.store.create_task("Antigua", "Objetivo")
            conn.execute(
                """INSERT INTO relay_requests
                   (request_id, task_id, source_engine, source_conversation_id,
                    target_engine, created_at, updated_at)
                   VALUES ('legacy-1', ?, 'codex', 'thread-1', 'agy', 'now', 'now')""",
                (task["id"],),
            )
        self.store.initialize()
        with closing(sqlite3.connect(self.path)) as conn, conn:
            columns = {row[1] for row in conn.execute("PRAGMA table_info(relay_requests)")}
            self.assertIn("approved_packet", columns)
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 3)
            state = conn.execute(
                "SELECT state FROM relay_requests WHERE request_id = 'legacy-1'"
            ).fetchone()[0]
            self.assertEqual(state, "interrupted")

    def test_migrates_existing_v2_relay_without_metadata(self) -> None:
        task = self.store.create_task("Antigua", "Objetivo")
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("DROP TABLE relay_requests")
            conn.execute(
                """CREATE TABLE relay_requests (
                    request_id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks(id),
                    source_engine TEXT NOT NULL, source_conversation_id TEXT NOT NULL,
                    target_engine TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending',
                    target_conversation_id TEXT, created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL, approved_packet TEXT, packet_sha256 TEXT,
                    target_model TEXT, target_effort TEXT, target_workdir TEXT)"""
            )
            conn.execute(
                """INSERT INTO relay_requests
                   (request_id, task_id, source_engine, source_conversation_id,
                    target_engine, approved_packet, created_at, updated_at)
                   VALUES ('v2-relay', ?, 'codex', 'thread-1', 'agy', 'Paquete', 'now', 'now')""",
                (task["id"],),
            )
            conn.execute("PRAGMA user_version = 2")
        self.store.initialize()
        with closing(sqlite3.connect(self.path)) as conn, conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 3)
            state = conn.execute(
                "SELECT state FROM relay_requests WHERE request_id = 'v2-relay'"
            ).fetchone()[0]
            self.assertEqual(state, "interrupted")


if __name__ == "__main__":
    unittest.main()
