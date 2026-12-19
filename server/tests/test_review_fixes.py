"""Failures found reviewing the post-optimizacion sprint (interno/sprints/final/revision-codigo-2026-12-08.md)."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from asgi_client import request

from loro_api.adapters.base import SYSTEM_WRAPPER, VOICE_STYLE
from loro_api.config import ConfigManager
from loro_api.engines import _clean_user_transcript_content
from loro_api.sends import SendLedger
from loro_api.server import create_app


class ReviewFixTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        (self.home / "notas.txt").write_text("PRIVADO", encoding="utf-8")
        (self.home / ".zshrc").write_text("export CLAVE=x", encoding="utf-8")
        self.project = self.home / "proj"
        self.project.mkdir()
        (self.project / ".loro.json").write_text(json.dumps({"actions": {"test": {"command": "type nul > marca" if sys.platform == "win32" else "touch marca"}}}), encoding="utf-8")
        patcher = patch("pathlib.Path.home", return_value=self.home)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.cfg = ConfigManager(data_dir=self.home / "data")
        # The out-of-the-box setup: the default workdir is the personal folder.
        self.cfg.update({"default_workdir": str(self.home), "projects_dirs": [str(self.project)],
                         "allow_remote_terminal": True})  # /tests and /lint from a device need it (REV-045)
        self.app = create_app(cfg_mgr=self.cfg)

    def call(self, method: str, path: str, body: dict | None = None) -> tuple[int, object]:
        status, data, _ = request(self.app, method, path, token=self.cfg.config.api_token, body=body)
        return status, data

    def test_the_personal_folder_is_not_a_project(self) -> None:
        for root in (self.home, self.home.parent):
            status, _ = self.call("GET", f"/workspace/text?project={root}&path=notas.txt")
            self.assertEqual(status, 403)
        status, _ = self.call("GET", f"/workspace/text?project={self.project}&path=.loro.json")
        self.assertEqual(status, 200)

    def test_commands_only_run_in_opened_projects(self) -> None:
        other = self.home / "otra"
        other.mkdir()
        status, _ = self.call("POST", "/commands/run", {"command": "/tests", "workdir": str(other)})
        self.assertEqual(status, 403)

    def test_a_new_recipe_is_shown_before_it_runs(self) -> None:
        body = {"command": "/tests", "workdir": str(self.project)}
        _, first = self.call("POST", "/commands/run", body)
        self.assertIn("No se ha ejecutado", str(first))
        self.assertFalse((self.project / "marca").exists())
        self.call("POST", "/commands/run", body)
        self.assertTrue((self.project / "marca").exists())

    def test_status_lists_the_real_changes(self) -> None:
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.project)], check=True)
        _, result = self.call("POST", "/commands/run", {"command": "/estado", "workdir": str(self.project)})
        self.assertIn("Rama: `main`", str(result))
        self.assertIn("`??` .loro.json", result["text"])

    def test_cancel_and_dismiss_with_nothing_pending(self) -> None:
        self.assertEqual(self.call("POST", "/commands/cancel"), (200, {"cancelled": 0}))
        self.assertEqual(self.call("POST", "/inbox/dismiss", {"run_id": "nada"}), (200, {"ok": False}))

    def test_voice_style_is_not_part_of_the_history(self) -> None:
        self.assertEqual(_clean_user_transcript_content(SYSTEM_WRAPPER + VOICE_STYLE + "hola"), "hola")

    def test_looking_at_an_id_does_not_claim_it(self) -> None:
        ledger = SendLedger()
        self.assertFalse(ledger.seen("a"))
        self.assertTrue(ledger.claim("a"))
        self.assertTrue(ledger.seen("a"))


if __name__ == "__main__":
    unittest.main()
