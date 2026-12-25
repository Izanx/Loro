"""Tests for automatic SQLite pre-migration backups (CAL-07)."""

from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from cryptography.exceptions import InvalidTag

from loro_api.db_backup import backup_all, backup_before_migration, backup_if_due, decrypt_backup
from loro_api.knowledge_store import SCHEMA_VERSION, KnowledgeStore
from loro_api.orchestrator import OrchestrationStore
from loro_api.task_store import TaskStore


class DbBackupTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_fresh_database_does_not_create_backup(self) -> None:
        db = self.root / "knowledge.sqlite3"
        KnowledgeStore(db).initialize()
        backup_dir = self.root / "db_backups"
        self.assertFalse(backup_dir.exists())

    def test_a_folder_with_a_question_mark_or_hash_is_still_backed_up(self) -> None:
        """FAB84-21: the path went unescaped into a SQLite URI, so `?` or `#` in it opened another file."""
        folder = self.root / ("mi carpeta #1" if os.name == "nt" else "mi carpeta #1?")  # Windows has no `?` in names
        folder.mkdir()
        db = folder / "x.sqlite3"
        with closing(sqlite3.connect(db)) as setup:  # closed, not just committed: Windows cannot delete an open file
            setup.execute("CREATE TABLE t (v INTEGER)")
            setup.execute("INSERT INTO t VALUES (7)")
            setup.commit()
        conn = sqlite3.connect(db)
        try:
            made = backup_before_migration(conn, db, current_version=1, target_version=2)
        finally:
            conn.close()
        assert made is not None
        with closing(sqlite3.connect(made)) as copy:
            self.assertEqual(copy.execute("SELECT v FROM t").fetchone(), (7,))

    def test_up_to_date_database_does_not_create_backup(self) -> None:
        db = self.root / "knowledge.sqlite3"
        store = KnowledgeStore(db)
        store.initialize()
        store.initialize()
        backup_dir = self.root / "db_backups"
        self.assertFalse(backup_dir.exists())

    def test_knowledge_migration_from_v1_creates_backup_with_old_data(self) -> None:
        db = self.root / "knowledge.sqlite3"
        conn = sqlite3.connect(db)
        conn.executescript(
            """
            CREATE TABLE entries (
                id TEXT PRIMARY KEY,
                scope TEXT NOT NULL,
                project TEXT,
                category TEXT NOT NULL,
                title TEXT NOT NULL,
                text TEXT NOT NULL,
                status TEXT NOT NULL,
                origin TEXT NOT NULL,
                source_engine TEXT,
                source_conversation_id TEXT,
                replaces_id TEXT,
                version INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE skill_settings (skill_id TEXT PRIMARY KEY, enabled INTEGER NOT NULL, updated_at TEXT NOT NULL);
            CREATE TABLE skill_sources (path TEXT PRIMARY KEY, created_at TEXT NOT NULL);
            INSERT INTO entries (id, scope, project, category, title, text, status, origin, created_at, updated_at)
            VALUES ('m1', 'general', NULL, 'entorno', 'Mi nota', 'Dato antiguo', 'active', 'user', '2026-01-01', '2026-01-01');
            PRAGMA user_version = 1;
            """
        )
        conn.close()

        store = KnowledgeStore(db)
        store.initialize()

        backups = list((self.root / "db_backups").glob(f"knowledge.sqlite3.v1-to-v{SCHEMA_VERSION}.*.sqlite3"))
        self.assertEqual(len(backups), 1)
        b_conn = sqlite3.connect(backups[0])
        try:
            b_ver = b_conn.execute("PRAGMA user_version").fetchone()[0]
            b_row = b_conn.execute("SELECT text FROM entries WHERE id = 'm1'").fetchone()
            self.assertEqual(b_ver, 1)
            self.assertEqual(b_row[0], "Dato antiguo")
        finally:
            b_conn.close()
        if os.name == "posix":
            self.assertEqual(backups[0].stat().st_mode & 0o777, 0o600)

        # Migrated DB still has the entry and updated schema
        entries = store.entries(status="active")
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["text"], "Dato antiguo")

    def test_task_store_migration_v2_to_v3_creates_backup(self) -> None:
        db = self.root / "tasks.sqlite3"
        conn = sqlite3.connect(db)
        conn.executescript(
            """
            CREATE TABLE tasks (id TEXT PRIMARY KEY, title TEXT NOT NULL, goal TEXT NOT NULL, scope TEXT NOT NULL, project TEXT, status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
            CREATE TABLE task_conversations (task_id TEXT NOT NULL, engine TEXT NOT NULL, conversation_id TEXT NOT NULL, role TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY(engine, conversation_id));
            CREATE TABLE task_events (event_id TEXT PRIMARY KEY, task_id TEXT NOT NULL, seq INTEGER NOT NULL, idempotency_key TEXT, type TEXT NOT NULL, payload_json TEXT NOT NULL, created_at TEXT NOT NULL);
            CREATE TABLE relay_requests (request_id TEXT PRIMARY KEY, task_id TEXT NOT NULL, source_engine TEXT NOT NULL, source_conversation_id TEXT NOT NULL, target_engine TEXT NOT NULL, state TEXT NOT NULL, target_conversation_id TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, approved_packet TEXT, packet_sha256 TEXT, target_model TEXT, target_effort TEXT, target_workdir TEXT);
            INSERT INTO tasks VALUES ('t1', 'Tarea', 'Objetivo', 'general', NULL, 'active', '2026-01-01', '2026-01-01');
            PRAGMA user_version = 2;
            """
        )
        conn.close()

        TaskStore(db).initialize()
        backups = list((self.root / "db_backups").glob("tasks.sqlite3.v2-to-v3.*.sqlite3"))
        self.assertEqual(len(backups), 1)

    def test_orchestrator_migration_v1_to_current_creates_backup(self) -> None:
        db = self.root / "orchestrator.sqlite3"
        conn = sqlite3.connect(db)
        conn.executescript(
            """
            CREATE TABLE orchestrations (id TEXT PRIMARY KEY, title TEXT NOT NULL, workdir TEXT NOT NULL, profile_json TEXT NOT NULL, principal_engine TEXT NOT NULL, principal_conversation_id TEXT, executor_engine TEXT, executor_conversation_id TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
            CREATE TABLE orchestration_messages (orchestration_id TEXT NOT NULL, seq INTEGER NOT NULL, role TEXT NOT NULL, text TEXT NOT NULL, meta_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL, PRIMARY KEY (orchestration_id, seq));
            PRAGMA user_version = 1;
            """
        )
        conn.close()

        OrchestrationStore(db).initialize()
        backups = list((self.root / "db_backups").glob("orchestrator.sqlite3.v1-to-v5.*.sqlite3"))
        self.assertEqual(len(backups), 1)

    def test_rotation_keeps_only_latest_backups(self) -> None:
        db = self.root / "sample.sqlite3"
        conn = sqlite3.connect(db)
        conn.execute("CREATE TABLE t (x INT)")
        conn.execute("PRAGMA user_version = 1")
        for _ in range(7):
            backup_before_migration(conn, db, current_version=1, target_version=2, keep=3)
        conn.close()
        backups = list((self.root / "db_backups").glob("sample.sqlite3.v1-to-v2.*.sqlite3"))
        self.assertEqual(len(backups), 3)

    def _database(self) -> Path:
        db = self.root / "notas.sqlite3"
        conn = sqlite3.connect(db)
        conn.execute("CREATE TABLE t (x TEXT)")
        conn.execute("INSERT INTO t VALUES ('texto-secreto')")
        conn.commit()
        conn.close()
        return db

    def test_a_scheduled_copy_is_encrypted_and_can_be_restored(self) -> None:
        self._database()
        [copy] = backup_all(self.root)
        self.assertNotIn(b"texto-secreto", copy.read_bytes())
        self.assertIn(b"texto-secreto", decrypt_backup(copy, self.root))
        self.assertEqual(list(copy.parent.iterdir()), [copy])  # no clear copy left behind
        (self.root / "backup.key").write_bytes(bytes(32))
        with self.assertRaises(InvalidTag):
            decrypt_backup(copy, self.root)

    def test_the_schedule_waits_keeps_only_the_last_ones_and_can_be_off(self) -> None:
        self._database()
        self.assertEqual(backup_if_due(self.root, 0), [])
        self.assertEqual(len(backup_if_due(self.root, 24)), 1)
        self.assertEqual(backup_if_due(self.root, 24), [])
        for _ in range(4):
            backup_all(self.root, keep=2)
        self.assertEqual(len(list((self.root / "db_backups/programadas").glob("*.enc"))), 2)


if __name__ == "__main__":
    unittest.main()
