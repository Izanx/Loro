"""«Te esperan» (UI-01): what waits for the user, in one list."""

import tempfile
import unittest
from pathlib import Path

from asgi_client import request

from loro_api.abandoned_runs import AbandonedRuns
from loro_api.config import ConfigManager
from loro_api.server import create_app


class InboxTests(unittest.TestCase):
    def test_an_empty_inbox_is_an_empty_list(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        cfg = ConfigManager(data_dir=Path(tmp.name))
        app = create_app(cfg_mgr=cfg)
        status, data, _ = request(app, "GET", "/inbox", token=cfg.config.api_token)
        self.assertEqual(status, 200)
        self.assertIsInstance(data["items"], list)
        self.assertTrue(data["spoken"])

    def test_status_counts_what_waits_and_forgets_it_once_dismissed(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        cfg = ConfigManager(data_dir=Path(tmp.name))
        AbandonedRuns(cfg.data_dir / "abandoned-runs.json").add(detail="fix it", conversation_id="c1", engine="claude")
        app = create_app(cfg_mgr=cfg)
        token = cfg.config.api_token
        _, data, _ = request(app, "GET", "/status", token=token)
        self.assertEqual(data["inbox_count"], 1)
        _, badge, _ = request(app, "GET", "/inbox/count", token=token)
        self.assertEqual(badge["count"], 1)
        self.assertEqual(badge["pending_proposals"]["total"], 0)
        _, inbox, _ = request(app, "GET", "/inbox", token=token)
        run_id = inbox["items"][0]["run_id"]
        request(app, "POST", "/inbox/dismiss", token=token, body={"run_id": run_id})
        _, data, _ = request(app, "GET", "/status", token=token)
        self.assertEqual(data["inbox_count"], 0)

    def test_an_engine_check_note_says_where_it_is_opened(self) -> None:
        """It has no conversation: «Open» has to take to the Automation settings, not to nothing."""
        from loro_api.scheduler import ResultStore
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        cfg = ConfigManager(data_dir=Path(tmp.name))
        store = ResultStore(cfg.data_dir / "schedule-results.json")
        store.add("Codex changed its output", "differences", None, "codex", kind="canary")
        store.add("Nightly", "done", "c1", "claude")
        app = create_app(cfg_mgr=cfg)
        _, inbox, _ = request(app, "GET", "/inbox", token=cfg.config.api_token)
        by_title = {item["title"]: item for item in inbox["items"]}
        self.assertEqual(by_title["Codex changed its output"]["target"], "automation")
        self.assertNotIn("target", by_title["Nightly"])


if __name__ == "__main__":
    unittest.main()
