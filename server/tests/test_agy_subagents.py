"""Tests for Antigravity live subagent discovery and synchronization."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any

from loro_api.adapters.agy import _read_agy_subagents, _sync_subagents


def _create_summaries_db(agy_dir: Path, rows: list[tuple[Any, ...]]) -> None:
    db_path = agy_dir / "conversation_summaries.db"
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE conversation_summaries (
            conversation_id TEXT PRIMARY KEY,
            title TEXT NOT NULL DEFAULT '',
            agent_name TEXT NOT NULL DEFAULT '',
            parent_conversation_id TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT '',
            step_count INTEGER NOT NULL DEFAULT 0,
            not_fully_idle NUMERIC NOT NULL DEFAULT 0,
            killed NUMERIC NOT NULL DEFAULT 0,
            last_modified_time TEXT NOT NULL DEFAULT ''
        )
        """
    )
    conn.executemany(
        "INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    conn.close()


class AgySubagentLiveTests(unittest.TestCase):
    def test_reads_parallel_active_subagents_and_skips_old_turns(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            agy_dir = Path(tmp)
            root_id = "root-1"
            now_iso = "2026-12-06T16:00:00Z"
            old_iso = "2026-12-05T10:00:00Z"
            _create_summaries_db(
                agy_dir,
                [
                    ("old-child", "", "research", root_id, "CASCADE_RUN_STATUS_IDLE", 12, 0, 0, old_iso),
                    ("c1", "", "self", root_id, "CASCADE_RUN_STATUS_RUNNING", 4, 1, 0, now_iso),
                    ("c2", "", "self", root_id, "CASCADE_RUN_STATUS_RUNNING", 7, 1, 0, now_iso),
                    ("c3", "Revisor", "research", root_id, "CASCADE_RUN_STATUS_IDLE", 9, 0, 0, now_iso),
                ],
            )
            t1 = agy_dir / "brain" / "c1" / ".system_generated" / "logs" / "transcript.jsonl"
            t1.parent.mkdir(parents=True, exist_ok=True)
            t1.write_text(
                json.dumps({"tool_calls": [{"name": "read_file", "args": {"Path": "/repo/server/agy.py"}}]}) + "\n",
                encoding="utf-8",
            )
            t2 = agy_dir / "brain" / "c2" / ".system_generated" / "logs" / "transcript.jsonl"
            t2.parent.mkdir(parents=True, exist_ok=True)
            t2.write_text(
                json.dumps({"tool_calls": [{"name": "run_command", "args": {"CommandLine": "pytest -q"}}]}) + "\n",
                encoding="utf-8",
            )

            turn_epoch = time.mktime(time.strptime("2026-12-06T15:59:50", "%Y-%m-%dT%H:%M:%S"))
            found = _read_agy_subagents(root_id, agy_dir=agy_dir, turn_started_epoch=turn_epoch)
            by_id = {s["id"]: s for s in found}

            self.assertNotIn("old-child", by_id)
            self.assertEqual(set(by_id.keys()), {"c1", "c2", "c3"})
            self.assertFalse(by_id["c1"]["done"])
            self.assertEqual(by_id["c1"]["detail"], "Leyendo agy.py")
            self.assertEqual(by_id["c2"]["detail"], "Ejecutando pytest -q")
            self.assertTrue(by_id["c3"]["done"])
            self.assertEqual(by_id["c3"]["detail"], "Completado")

    def test_sync_binds_placeholders_and_disambiguates_duplicate_roles(self) -> None:
        runtime: dict[str, object] = {
            "subagents": [
                {"id": "step:10", "role": "Subagente", "base_role": "Subagente", "type_name": "self", "done": False, "detail": "Iniciando…", "step_count": 0},
                {"id": "step:11", "role": "Subagente", "base_role": "Subagente", "type_name": "self", "done": False, "detail": "Iniciando…", "step_count": 0},
            ]
        }
        discovered = [
            {"id": "cid-1", "role": "self", "type_name": "self", "done": False, "detail": "Leyendo a.py", "step_count": 2},
            {"id": "cid-2", "role": "self", "type_name": "self", "done": True, "detail": "Completado", "step_count": 5},
        ]
        changed, summary = _sync_subagents(runtime, discovered)
        self.assertEqual(len(changed), 2)
        subs = runtime["subagents"]
        assert isinstance(subs, list)
        self.assertEqual([s["id"] for s in subs], ["cid-1", "cid-2"])
        self.assertEqual([s["role"] for s in subs], ["self 1", "self 2"])
        self.assertEqual(summary, "1 subagente activo · Leyendo a.py")


if __name__ == "__main__":
    unittest.main()
