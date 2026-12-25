"""«Actividad»: what happened, from the turn journal and the security alerts."""

import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from asgi_client import request

from loro_api import audit
from loro_api.config import ConfigManager
from loro_api.run_journal import RunJournal
from loro_api.server import create_app


class ActivityHistoryTests(unittest.TestCase):
    def setUp(self) -> None:
        folders = [tempfile.TemporaryDirectory() for _ in range(3)]
        for folder in folders:
            self.addCleanup(folder.cleanup)
        data, home, self.project = (Path(f.name).resolve() for f in folders)
        patcher = mock.patch.dict("os.environ", {"HOME": str(home), "USERPROFILE": str(home), "CLAUDE_CONFIG_DIR": str(home / ".claude")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.cfg = ConfigManager(data)
        self.app = create_app(cfg_mgr=self.cfg)
        self.journal = RunJournal(data / "runs.sqlite3")
        start = self.journal.start

        def start_apart(*args, **kwargs):  # the order is by time: Windows clocks tick every ~15 ms, so two starts could tie
            run = start(*args, **kwargs)
            time.sleep(0.03)
            return run

        self.journal.start = start_apart  # type: ignore[method-assign]

    def get(self, path: str) -> dict:
        status, body, _ = request(self.app, "GET", path, token=self.cfg.config.api_token)
        self.assertEqual(status, 200, body)
        return body

    def test_turns_come_newest_first_with_where_to_open_them(self) -> None:
        chat = self.journal.start(engine="claude", conversation_id="c1", workdir=str(self.project),
                                  prompt="**Fix** the login\nmore")
        self.journal.finish(chat, "finished")
        scheduled = self.journal.start(engine="codex", conversation_id="c2", workdir=str(self.project),
                                       prompt="Nightly check", kind="scheduled", task_id="t1")
        self.journal.finish(scheduled, "failed")
        self.journal.start(engine="codex", conversation_id="w1", workdir=str(self.project),
                           prompt="Do part A", kind="orchestrator-executor", task_id="orch1")
        items = self.get("/activity")["items"]
        self.assertEqual([item["source"] for item in items], ["orchestrator-executor", "scheduled", "chat"])
        executor, nightly, login = items
        self.assertEqual((executor["state"], executor["open_engine"], executor["open_conversation"]),
                         ("running", "orchestrator", "orch1"))
        self.assertEqual((nightly["state"], nightly["open_engine"], nightly["open_conversation"]), ("failed", "codex", "c2"))
        self.assertEqual((login["title"], login["project"]), ("Fix the login", self.project.name))

    def test_an_automatic_review_is_named_as_such_not_by_its_request(self) -> None:
        review = self.journal.start(engine="codex", conversation_id="r1", workdir=str(self.project),
                                    prompt="A change was just made in this project. Review ONLY these files…", kind="review")
        self.journal.finish(review, "finished")
        (item,) = self.get("/activity")["items"]
        self.assertEqual((item["source"], item["label"], item["title"]), ("review", "Revisión automática", "Revisión automática"))
        self.assertEqual((item["open_engine"], item["open_conversation"]), ("codex", "r1"))

    def test_an_internal_prompt_never_becomes_the_title(self) -> None:
        self.journal.start(engine="claude", conversation_id="c1", workdir=None,
                           prompt="[Informes de 1 encargos en paralelo — ronda 1 de 3]\nlargo texto interno")
        self.journal.start(engine="claude", conversation_id="c2", workdir=None, prompt="[Revisión final del cambio, por otro agente]")
        titles = [item["title"] for item in self.get("/activity")["items"]]
        self.assertEqual(titles, ["Revisión final", "largo texto interno"])

    def test_pages_and_security_alerts_carry_no_detail(self) -> None:
        for n in range(3):
            self.journal.start(engine="claude", conversation_id=f"c{n}", workdir=None, prompt=f"turn {n}")
        audit.record("device_paired", detail="secret-device-name", ip="203.0.113.9")
        audit.record("login", detail="not an alert")
        first = self.get("/activity?limit=2")
        self.assertEqual([item["title"] for item in first["items"] if item["kind"] == "turn"], ["turn 2", "turn 1"])
        self.assertTrue(first["next"])
        rest = self.get(f"/activity?limit=2&before={first['next']}")
        self.assertIsNone(rest["next"])
        self.assertEqual([item["title"] for item in rest["items"] if item["kind"] == "turn"], ["turn 0"])
        alerts = [item for page in (first, rest) for item in page["items"] if item["kind"] == "alert"]
        self.assertEqual(len(alerts), 1)
        self.assertNotIn("secret-device-name", str(alerts))
        self.assertNotIn("203.0.113.9", str(alerts))


if __name__ == "__main__":
    unittest.main()
