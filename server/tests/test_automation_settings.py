"""The «Automation» section of the settings: one `automation` object, tolerant to what an older or hand-edited file
holds, changed from a client with a partial patch that is checked and written to the security log."""

import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from fastapi import HTTPException
from starlette.requests import Request

from loro_api.config import AutomationSettings, ConfigManager, _load_automation
from loro_api.server import create_app

DAY_AFTER_OFF = {"day_after": False, "day_after_engine": "", "day_after_model": "", "cross_review": False, "learn_corrections": False,
                 "engine_canary": False, "helper_engine": "", "helper_model": "", "compare_new_models": False,
                 "big_change_files": 5, "big_change_lines": 150, "quota_floor": 20, "night_from": 2, "night_to": 6}  # what spends quota, off by default


class NumbersAndNightTests(unittest.TestCase):
    """«What is a large change», «how much quota is left for me» and «which hours are the night»."""

    def test_the_defaults_are_what_was_fixed_before(self) -> None:
        settings = AutomationSettings()
        self.assertEqual((settings.big_change_files, settings.big_change_lines, settings.quota_floor,
                          settings.night_from, settings.night_to), (5, 150, 20, 2, 6))

    def test_a_number_outside_its_range_refuses_the_whole_patch(self) -> None:
        for patch in ({"quota_floor": 51}, {"quota_floor": -1}, {"big_change_files": 0}, {"big_change_lines": 9},
                      {"night_from": 24}, {"night_to": True}, {"quota_floor": "20"}):
            self.assertFalse(AutomationSettings.valid(patch), patch)
        self.assertTrue(AutomationSettings.valid({"quota_floor": 0, "night_from": 23, "big_change_lines": 5000}))

    def test_apply_keeps_the_old_value_when_the_new_one_is_out_of_range(self) -> None:
        settings = AutomationSettings()
        settings.apply({"quota_floor": 35, "big_change_files": 500})
        self.assertEqual((settings.quota_floor, settings.big_change_files), (35, 5))

    def test_the_night_window_can_cross_midnight(self) -> None:
        settings = AutomationSettings()
        self.assertTrue(settings.is_night(2) and settings.is_night(5))
        self.assertFalse(settings.is_night(6) or settings.is_night(1))
        settings.apply({"night_from": 23, "night_to": 5})
        self.assertTrue(settings.is_night(23) and settings.is_night(0) and settings.is_night(4))
        self.assertFalse(settings.is_night(5) or settings.is_night(12))
        settings.apply({"night_from": 3, "night_to": 3})
        self.assertFalse(any(settings.is_night(hour) for hour in range(24)))  # the same hour twice: no night at all


class AutomationSettingsTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)

    def reload(self) -> ConfigManager:
        return ConfigManager(self.data)

    def test_the_case_bank_is_on_by_default(self) -> None:
        self.assertTrue(AutomationSettings().case_bank)
        self.assertTrue(self.reload().config.automation.case_bank)

    def test_a_file_with_nothing_wrong_in_it_is_read_and_wrong_values_fall_back_to_the_default(self) -> None:
        self.assertFalse(_load_automation({"case_bank": False}).case_bank)
        for bad in ({"case_bank": "no"}, {"case_bank": 0}, {"case_bank": None}, {"unknown": True}, [], "x", None, 7):
            self.assertTrue(_load_automation(bad).case_bank, bad)
        self.assertEqual(_load_automation({"case_bank": False, "future_switch": True}).case_bank, False)  # unknown ignored

    def test_an_older_config_file_without_the_object_starts_with_the_defaults(self) -> None:
        manager = self.reload()
        raw = json.loads(manager.config_file.read_text(encoding="utf-8"))
        raw.pop("automation", None)
        manager.config_file.write_text(json.dumps(raw), encoding="utf-8")
        self.assertEqual(self.reload().config.automation, AutomationSettings())

    def test_a_hand_edited_file_never_stops_the_server(self) -> None:
        manager = self.reload()
        raw = json.loads(manager.config_file.read_text(encoding="utf-8"))
        raw["automation"] = "garbage"
        manager.config_file.write_text(json.dumps(raw), encoding="utf-8")
        self.assertTrue(self.reload().config.automation.case_bank)

    def test_the_memory_switch_is_on_by_default_and_follows_the_same_rules(self) -> None:
        self.assertTrue(AutomationSettings().stale_memories)
        self.assertFalse(_load_automation({"stale_memories": False}).stale_memories)
        for bad in ({"stale_memories": "no"}, {"stale_memories": 0}, {"stale_memories": None}):
            self.assertTrue(_load_automation(bad).stale_memories, bad)
        manager = self.reload()
        manager.update({"automation": {"stale_memories": False}})
        self.assertFalse(self.reload().config.automation.stale_memories)
        self.assertTrue(self.reload().config.automation.case_bank)  # the other switch is left as it was

    def test_the_loop_watch_is_on_by_default_and_the_number_of_failures_keeps_to_its_range(self) -> None:
        self.assertEqual((AutomationSettings().loop_watch, AutomationSettings().loop_attempts), (True, 3))
        self.assertEqual(_load_automation({"loop_attempts": 2}).loop_attempts, 2)
        self.assertEqual(_load_automation({"loop_attempts": 10}).loop_attempts, 10)
        for bad in (1, 11, 0, -3, 2.5, "4", None, True, [3]):  # out of range or not a whole number: the default
            self.assertEqual(_load_automation({"loop_attempts": bad}).loop_attempts, 3, bad)
        self.assertFalse(_load_automation({"loop_watch": False}).loop_watch)
        self.assertTrue(_load_automation({"loop_watch": "no"}).loop_watch)
        manager = self.reload()
        manager.update({"automation": {"loop_attempts": 5}})
        manager.update({"automation": {"loop_attempts": 99}})  # refused: it stays
        manager.update({"automation": {"loop_watch": False}})
        again = self.reload().config.automation
        self.assertEqual((again.loop_attempts, again.loop_watch), (5, False))

    def test_a_partial_patch_changes_only_what_it_names_and_is_kept(self) -> None:
        manager = self.reload()
        manager.update({"automation": {"case_bank": False}})
        self.assertFalse(manager.config.automation.case_bank)
        self.assertFalse(self.reload().config.automation.case_bank)  # it was written
        manager.update({"automation": {}})
        manager.update({"automation": {"case_bank": "yes"}})  # not a switch value: nothing changes
        self.assertFalse(manager.config.automation.case_bank)
        manager.update({"keep_awake": True})  # another setting does not touch it
        self.assertFalse(self.reload().config.automation.case_bank)


class AutomationRouteTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.manager = ConfigManager(Path(folder.name))
        app = create_app(cfg_mgr=self.manager)
        self.read = next(r.endpoint for r in app.routes if getattr(r, "path", "") == "/config" and "GET" in r.methods)
        self.write = next(r.endpoint for r in app.routes if getattr(r, "path", "") == "/config" and "PUT" in r.methods)
        self.request = Request({"type": "http", "method": "PUT", "path": "/config", "headers": [], "query_string": b""})

    async def put(self, body: dict[str, Any]) -> dict[str, Any]:
        result: dict[str, Any] = await self.write(body, self.request)
        return result

    async def test_get_config_returns_the_automation_object(self) -> None:
        self.assertEqual((await self.read())["automation"], {"case_bank": True, "stale_memories": True, "loop_watch": True, "loop_attempts": 3, "task_state": True, **DAY_AFTER_OFF})

    async def test_put_applies_a_partial_patch_and_tells_the_security_log(self) -> None:
        with mock.patch("loro_api.routes.setup.audit.record") as record:
            result = await self.put({"automation": {"case_bank": False}})
        self.assertEqual(result["automation"], {"case_bank": False, "stale_memories": True, "loop_watch": True, "loop_attempts": 3, "task_state": True, **DAY_AFTER_OFF})  # only what was named changed
        self.assertFalse(self.manager.config.automation.case_bank)
        record.assert_called_once_with("settings_changed", "automation")

    async def test_put_accepts_the_memory_switch_alone_and_refuses_it_when_it_is_not_a_boolean(self) -> None:
        result = await self.put({"automation": {"stale_memories": False}})
        self.assertEqual(result["automation"], {"case_bank": True, "stale_memories": False, "loop_watch": True, "loop_attempts": 3, "task_state": True, **DAY_AFTER_OFF})
        self.assertFalse(self.manager.config.automation.stale_memories)
        with self.assertRaises(HTTPException) as caught:
            await self.put({"automation": {"stale_memories": "off"}})
        self.assertEqual(caught.exception.status_code, 400)

    async def test_put_applies_the_loop_settings_and_refuses_a_number_out_of_range(self) -> None:
        result = await self.put({"automation": {"loop_watch": False, "loop_attempts": 4}})
        self.assertEqual((result["automation"]["loop_watch"], result["automation"]["loop_attempts"]), (False, 4))
        for bad in (1, 11, True, "3", 2.5, None):
            with self.subTest(bad=bad), self.assertRaises(HTTPException) as caught:
                await self.put({"automation": {"loop_attempts": bad}})
            self.assertEqual(caught.exception.status_code, 400)
        with self.assertRaises(HTTPException):
            await self.put({"automation": {"loop_watch": "yes"}})
        self.assertEqual(self.manager.config.automation.loop_attempts, 4)  # nothing was half applied

    async def test_put_refuses_what_it_does_not_understand_and_changes_nothing(self) -> None:
        for bad in ({"case_bank": "no"}, {"case_bank": 1}, {"unknown_switch": True}, {}, [], "x", None):
            with self.subTest(bad=bad), mock.patch("loro_api.routes.setup.audit.record") as record:
                with self.assertRaises(HTTPException) as caught:
                    await self.put({"automation": bad})
                self.assertEqual(caught.exception.status_code, 400)
                record.assert_not_called()
        self.assertTrue(self.manager.config.automation.case_bank)

    async def test_put_without_the_object_leaves_the_switch_alone(self) -> None:
        self.manager.update({"automation": {"case_bank": False}})
        await self.put({"language": "en"})
        self.assertFalse(self.manager.config.automation.case_bank)

    async def test_turning_it_on_freezes_the_baseline_once(self) -> None:
        self.manager.update({"automation": {"case_bank": False}})
        baseline = self.manager.data_dir / "baseline" / "baseline.json"
        self.assertFalse(baseline.exists())
        await self.put({"automation": {"case_bank": True}})
        self.assertTrue(baseline.is_file())
        first = baseline.read_text(encoding="utf-8")
        await self.put({"automation": {"case_bank": False}})
        await self.put({"automation": {"case_bank": True}})
        self.assertEqual(baseline.read_text(encoding="utf-8"), first)
        self.assertNotIn(str(self.manager.data_dir), first)  # no absolute path of this computer


if __name__ == "__main__":
    unittest.main()
