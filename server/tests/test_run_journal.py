import asyncio
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from posix_only import posix_only

from loro_api.run_journal import RunJournal, TrackedRun, terminate_if_same


def psutil_start(pid: int) -> float:
    import psutil

    return psutil.Process(pid).create_time()


class RunJournalTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.journal = RunJournal(Path(self.tmp.name) / "runs.sqlite3")
        self.journal.initialize()
        self.journal.initialize()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def start(self) -> str:
        return self.journal.start(engine="codex", conversation_id=None, workdir="/tmp", prompt="Arregla el test")

    def test_recover_marks_open_runs_interrupted_once(self) -> None:
        open_run, done_run = self.start(), self.start()
        self.journal.finish(done_run, "finished")
        recovered = self.journal.recover()
        self.assertEqual([r["id"] for r in recovered], [open_run])
        self.assertEqual([r["id"] for r in self.journal.interrupted()], [open_run])
        self.assertEqual(self.journal.recover(), [])
        self.assertTrue(self.journal.acknowledge(open_run))
        self.assertEqual(self.journal.interrupted(), [])
        self.assertFalse(self.journal.acknowledge("nope"))

    def test_old_finished_runs_are_dropped_at_start(self) -> None:
        old, recent, open_run = self.start(), self.start(), self.start()
        self.journal.finish(old, "finished")
        self.journal.finish(recent, "finished")
        with self.journal._connection(write=True) as conn:
            conn.execute("UPDATE runs SET ended_at = '2020-01-01T00:00:00+00:00' WHERE id = ?", (old,))
        self.journal.recover()
        with self.journal._connection() as conn:
            ids = {row[0] for row in conn.execute("SELECT id FROM runs")}
        self.assertEqual(ids, {recent, open_run})

    @posix_only("sh and SIGTERM")
    def test_an_orphan_that_ignores_sigterm_gets_sigkill(self) -> None:
        from unittest import mock

        from loro_api import run_journal

        proc = subprocess.Popen(["sh", "-c", "trap '' TERM; sleep 30"], start_new_session=True)
        try:
            time.sleep(0.3)  # the trap is in place
            with mock.patch.object(run_journal, "KILL_GRACE_SECONDS", 0.3):
                self.assertTrue(terminate_if_same(proc.pid, psutil_start(proc.pid)))
            proc.wait(timeout=5)
            self.assertIsNotNone(proc.returncode)
        finally:
            if proc.poll() is None:
                proc.kill()

    def test_recover_kills_only_the_same_orphan(self) -> None:
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], start_new_session=True)
        try:
            run = self.start()
            self.journal.attach_process(run, proc.pid)
            self.journal.recover()
            proc.wait(timeout=5)
            self.assertIsNotNone(proc.returncode)
        finally:
            if proc.poll() is None:
                proc.kill()

    def test_reused_pid_is_left_alone(self) -> None:
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], start_new_session=True)
        try:
            self.assertFalse(terminate_if_same(proc.pid, time.time() - 3600))
            self.assertIsNone(proc.poll())
        finally:
            proc.kill()
            proc.wait()

    def test_tracked_run_states(self) -> None:
        async def drive(events: list[dict]) -> dict:
            run_id = self.start()
            tracked = TrackedRun(self.journal, {"active_proc": None}, run_id)
            for ev in events:
                await tracked.observe(ev)
            tracked.close()
            return self.journal.get(run_id)

        done = asyncio.run(drive([{"type": "init", "conversation_id": "c1"},
                                  {"type": "status", "state": "tool", "tool_name": "edit_file"},
                                  {"type": "done", "conversation_id": "c1"}]))
        self.assertEqual((done["state"], done["conversation_id"], done["had_effects"]), ("finished", "c1", 1))
        cut = asyncio.run(drive([{"type": "delta", "text": "…"}]))
        self.assertEqual(cut["state"], "interrupted")
        self.assertEqual(asyncio.run(drive([{"type": "error", "message": "x"}]))["state"], "failed")


if __name__ == "__main__":
    unittest.main()
