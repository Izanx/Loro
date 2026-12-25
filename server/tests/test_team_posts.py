"""«Bots»: a post is a scheduled task with a name, a mandate and a report; plain tasks stay as they were."""

import json
import os
import subprocess
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from asgi_client import request

from loro_api import i18n, scheduler, team_posts
from loro_api.config import ConfigManager
from loro_api.server import create_app

NOW = datetime(2026, 12, 21, 10, 0)


class PostStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "schedules.json"
        self.store = scheduler.ScheduleStore(self.path)

    def test_a_task_saved_before_posts_existed_still_runs_and_is_not_a_post(self) -> None:
        old = {"id": "abc123", "kind": "daily", "time": "09:00", "prompt": "revisa", "enabled": True,
               "next_run": "2026-12-21T09:00", "last_run": "", "last_status": "", "same_conversation": True}
        self.path.write_text(json.dumps([old]), encoding="utf-8")
        self.assertEqual([t["id"] for t in self.store.due(NOW)], ["abc123"])
        self.assertFalse(team_posts.is_post(self.store.get("abc123")))

    def test_a_named_task_is_a_post_with_a_small_read_only_mandate(self) -> None:
        post = self.store.add({"kind": "daily", "time": "08:30", "prompt": "parte", "name": " Secretario "}, NOW)
        self.assertTrue(team_posts.is_post(post))
        self.assertEqual(post["name"], "Secretario")
        self.assertEqual(post["mandate"], team_posts.default_mandate())
        self.assertEqual(post["mandate"]["write"], "none")
        self.assertEqual(post["report"], {"notify": True, "voice": False})

    def test_a_free_network_is_off_by_default_kept_by_older_clients_and_told_to_the_engine(self) -> None:
        self.assertFalse(team_posts.default_mandate()["free_network"])
        post = self.store.add({"kind": "daily", "time": "08:30", "prompt": "no publiques nada", "name": "Vigía",
                               "mandate": {"free_network": True}}, NOW)
        self.assertTrue(post["mandate"]["free_network"])
        kept = self.store.replace(post["id"], {"kind": "daily", "time": "09:00", "prompt": "x", "name": "Vigía",
                                               "mandate": {"write": "none"}}, NOW)
        self.assertTrue(kept["mandate"]["free_network"])
        told = i18n.t("Your network is not filtered: the owner trusts you to keep to what their instructions forbid, "
                      "to the letter.")
        self.assertIn(told, team_posts.brief(kept))
        self.assertNotIn(told, team_posts.brief({"name": "x", "mandate": {}}))

    def test_a_report_never_keeps_loro_marks_even_written_on_one_line(self) -> None:
        raw = "Sin novedades\n\n[[LORO:title turn=e86a02bf]] Revisión de dos arreglos[[/LORO]]"
        self.assertEqual(team_posts.report_text(raw), "Sin novedades")
        self.assertEqual(team_posts.report_text("Todo bien\n[[LORO:title turn=abc]]\nNombre\n[[/LORO]]\n"), "Todo bien")
        self.assertEqual(team_posts.report_text("  Falla x en [a](b)  "), "Falla x en [a](b)")

    def test_the_seal_says_whether_the_network_is_free(self) -> None:
        folder = tempfile.mkdtemp()
        self.addCleanup(team_posts.unseal, folder)
        team_posts.seal(folder, "Vigía", True)
        self.assertTrue(team_posts.network_free(os.path.join(folder, "sub")))
        self.assertEqual(team_posts.sealed_by(folder), "Vigía")
        team_posts.seal(folder, "Vigía")
        self.assertFalse(team_posts.network_free(folder))

    def test_a_plain_task_gets_no_mandate(self) -> None:
        task = self.store.add({"kind": "daily", "time": "08:30", "prompt": "parte"}, NOW)
        self.assertFalse(team_posts.is_post(task))
        self.assertIsNone(task["mandate"])

    def test_limits_out_of_range_or_upside_down_are_refused(self) -> None:
        for raw in ({"max_minutes": 0}, {"max_runs_hour": 13}, {"max_files": "muchos"},
                    {"max_runs_hour": 5, "max_runs_day": 3}):
            with self.assertRaises(ValueError, msg=raw):
                self.store.add({"kind": "daily", "time": "08:30", "prompt": "x", "name": "P", "mandate": raw}, NOW)
        self.assertEqual(self.store.all(), [])

    def test_unknown_write_modes_and_keys_fall_back_to_reading_only(self) -> None:
        post = self.store.add({"kind": "daily", "time": "08:30", "prompt": "x", "name": "P",
                               "mandate": {"write": "push", "anything": 1, "max_minutes": 45}}, NOW)
        self.assertEqual(post["mandate"]["write"], "none")
        self.assertEqual(post["mandate"]["max_minutes"], 45)
        self.assertNotIn("anything", post["mandate"])

    def test_a_long_name_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            self.store.add({"kind": "daily", "time": "08:30", "prompt": "x", "name": "n" * 61}, NOW)

    def test_an_older_client_editing_a_post_keeps_it_a_post(self) -> None:
        post = self.store.add({"kind": "daily", "time": "08:30", "prompt": "x", "name": "Guardián",
                               "mandate": {"write": "copy", "max_files": 10}, "report": {"voice": True}}, NOW)
        # What an app without posts sends: its own fields, and None for the ones it does not know.
        edited = self.store.replace(post["id"], {"kind": "daily", "time": "09:15", "prompt": "y", "name": None,
                                                 "template": None, "mandate": None, "report": None}, NOW)
        self.assertEqual((edited["name"], edited["time"], edited["prompt"]), ("Guardián", "09:15", "y"))
        self.assertEqual(edited["mandate"]["write"], "copy")
        self.assertEqual(edited["mandate"]["max_files"], 10)
        self.assertTrue(edited["report"]["voice"])

    def test_clearing_the_name_turns_a_post_back_into_a_plain_task(self) -> None:
        post = self.store.add({"kind": "daily", "time": "08:30", "prompt": "x", "name": "P"}, NOW)
        plain = self.store.replace(post["id"], {"kind": "daily", "time": "08:30", "prompt": "x", "name": ""}, NOW)
        self.assertFalse(team_posts.is_post(plain))
        self.assertIsNone(plain["mandate"])


class PostRouteTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        (self.home / "proj").mkdir()
        subprocess.run(["git", "init", "-q", str(self.home / "proj")], check=True, capture_output=True)
        patcher = patch("pathlib.Path.home", return_value=self.home)
        patcher.start()
        self.addCleanup(patcher.stop)
        cfg = ConfigManager(data_dir=self.home / "data")
        cfg.update({"default_workdir": str(self.home / "proj"), "projects_dirs": [str(self.home / "proj")]})
        self.token = cfg.config.api_token
        self.app = create_app(cfg_mgr=cfg)

    def test_a_post_saved_by_the_route_survives_an_edit_from_an_app_that_does_not_know_posts(self) -> None:
        task = {"prompt": "revisa", "project": str(self.home / "proj"), "engine": "agy", "kind": "daily", "time": "09:00"}
        status, post, _ = request(self.app, "POST", "/schedules", token=self.token,
                                  body={**task, "name": "Guardián", "mandate": {"write": "copy"}})
        self.assertEqual(status, 200, post)
        status, edited, _ = request(self.app, "PUT", f"/schedules/{post['id']}", token=self.token,
                                    body={**task, "time": "10:00"})
        self.assertEqual(status, 200, edited)
        self.assertEqual((edited["name"], edited["mandate"]["write"], edited["time"]), ("Guardián", "copy", "10:00"))

    def test_wrong_limits_are_a_clear_400(self) -> None:
        task = {"prompt": "revisa", "project": str(self.home / "proj"), "engine": "agy", "kind": "daily",
                "time": "09:00", "name": "P", "mandate": {"max_minutes": 999}}
        status, body, _ = request(self.app, "POST", "/schedules", token=self.token, body=task)
        self.assertEqual(status, 400)
        self.assertIn(body["detail"], ("Check the limits of the post.", "Revisa los límites del puesto."))


if __name__ == "__main__":
    unittest.main()
