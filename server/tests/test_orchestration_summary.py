"""C-51: the summary of each batch of an orchestration (time, tokens, tasks, retries, parallel work)."""

import tempfile
import unittest
from pathlib import Path
from typing import Any

from loro_api import i18n
from loro_api.orchestration_summary import ChildRunLog, batches, principal_note


def at(minute: int, second: int = 0) -> str:
    return f"2026-12-10T10:{minute:02d}:{second:02d}+00:00"


def msg(role: str, minute: int, meta: dict[str, Any] | None = None, second: int = 0) -> dict[str, Any]:
    return {"role": role, "text": "", "created_at": at(minute, second), "meta": meta or {}}


def run(role: str, start: int, end: int, tokens: int = 0) -> dict[str, Any]:
    usage = {"input_tokens": tokens, "output_tokens": tokens // 10} if tokens else {}
    return {"role": role, "started_at": at(start), "ended_at": at(end), "usage": usage}


BATCH = [
    msg("user", 0),
    msg("principal", 1, {"usage": {"input_tokens": 5}}),
    msg("delegation", 1, {"delegation_id": "a", "parallel": True}),
    msg("delegation", 1, {"delegation_id": "b", "parallel": True}),
    msg("delegation", 1, {"delegation_id": "c", "parallel": True, "continues": "z"}),
    msg("error", 2, {"substitution": True, "role": "executor"}),
    msg("report", 1, {"skipped": True}),
    msg("report", 5, {"delegation_id": "a", "applied": True, "patch": ""}),
    msg("report", 6, {"delegation_id": "b", "applied": False, "patch": "/p/b.patch"}),
    msg("report", 7, {"delegation_id": "c", "failed": True}),
    msg("report", 8, {"delegation_id": "review-x", "review": True}),
    msg("principal", 10),
]


class BatchSummaryTests(unittest.TestCase):
    def test_counts_outcomes_retries_and_parallel_work(self) -> None:
        runs = [run("principal", 0, 1, 1000), run("executor", 1, 5, 2000), run("executor", 1, 6, 3000),
                run("executor", 2, 7, 1000), run("principal", 8, 10, 4000)]
        [b] = batches(BATCH, runs)
        self.assertEqual(b["index"], 1)
        self.assertEqual(b["seconds"], 600)
        self.assertEqual((b["delegations"], b["applied_auto"], b["applied_by_hand"], b["failed"]), (3, 1, 1, 1))
        self.assertEqual((b["not_launched"], b["running"], b["retries"]), (1, 0, 2))
        self.assertEqual(b["input_tokens"], 11000)
        self.assertEqual(b["output_tokens"], 1100)
        self.assertEqual(b["tokens"], 12100)
        self.assertEqual(b["busy_seconds"], (4 + 5 + 5) * 60)
        self.assertEqual(b["parallelism"], 1.4)
        self.assertEqual(b["max_parallel"], 3)

    def test_without_run_log_falls_back_to_the_messages(self) -> None:
        [b] = batches(BATCH)
        self.assertEqual(b["input_tokens"], 5)  # only what the messages kept
        self.assertEqual(b["busy_seconds"], (4 + 5 + 6) * 60)  # delegation → its last report
        self.assertEqual(b["max_parallel"], 3)

    def test_only_batches_that_delegated_and_runs_stay_in_their_batch(self) -> None:
        messages = [msg("user", 0), msg("principal", 1), *[{**m, "created_at": at(20 + i)} for i, m in enumerate(BATCH)]]
        runs = [run("principal", 0, 1, 99999), run("executor", 22, 30, 10)]
        [b] = batches(messages, runs)
        self.assertEqual(b["index"], 1)
        self.assertEqual(b["input_tokens"], 10)
        self.assertEqual(b["max_parallel"], 1)

    def test_a_task_still_working_is_running(self) -> None:
        [b] = batches([msg("user", 0), msg("delegation", 1, {"delegation_id": "a"})])
        self.assertEqual((b["running"], b["applied_auto"]), (1, 0))
        self.assertEqual(principal_note([msg("user", 0), msg("delegation", 1, {"delegation_id": "a"})]), "")

    def test_foreground_report_without_merge_counts_as_applied_alone(self) -> None:
        [b] = batches([msg("user", 0), msg("delegation", 1, {"delegation_id": "a"}),
                       msg("report", 2, {"delegation_id": "a", "files": ["x.py"]})])
        self.assertEqual(b["applied_auto"], 1)

    def test_principal_note_covers_only_the_previous_message(self) -> None:
        i18n.set_language("es")
        note = principal_note(BATCH)
        self.assertTrue(note.startswith("[Loro, tu última tanda: 10 min,"))
        self.assertIn("3 encargos (1 aplicados solos, 1 aplicados a mano, 1 fallidos, 1 sin lanzar)", note)
        self.assertIn("2 repeticiones, paralelo ×1,5 (hasta 3 a la vez)", note)
        self.assertEqual(principal_note([*BATCH, msg("user", 30), msg("principal", 31)]), "")
        i18n.set_language("en")
        self.assertIn("parallelism ×1.5", principal_note(BATCH))
        i18n.set_language("es")

    def test_run_log_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = ChildRunLog(Path(tmp) / "orchestrations.sqlite3")
            log.record("o1", "executor", at(1), {"input_tokens": 10, "output_tokens": 2}, at(3))
            log.record("o2", "principal", at(1), None, at(2))
            [only] = log.runs("o1")
            self.assertEqual(only["role"], "executor")
            self.assertEqual(only["usage"]["new_tokens"], 12)
            self.assertEqual(ChildRunLog(Path(tmp) / "orchestrations.sqlite3").runs("o2")[0]["usage"], {})


if __name__ == "__main__":
    unittest.main()
