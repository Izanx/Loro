"""The «Keep awake» setting: the computer does not go to idle sleep while the server runs, on each system."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from asgi_client import request

from loro_api import keep_awake
from loro_api.config import ConfigManager
from loro_api.keep_awake import AwakeHolder
from loro_api.server import create_app


class FakeProcess:
    def __init__(self) -> None:
        self.running = True
        self.terminated = False

    def poll(self) -> int | None:
        return None if self.running else 0

    def terminate(self) -> None:
        self.terminated = True
        self.running = False

    def wait(self, timeout: float | None = None) -> int:
        return 0

    def kill(self) -> None:
        self.running = False


class AwakeHolderTests(unittest.TestCase):
    def test_macos_runs_caffeinate_for_the_idle_only_and_ends_with_the_server(self) -> None:
        fake = FakeProcess()
        with (
            mock.patch.object(sys, "platform", "darwin"),
            mock.patch.object(keep_awake.os.path, "exists", return_value=True),
            mock.patch.object(subprocess, "Popen", return_value=fake) as popen,
        ):
            holder = AwakeHolder()
            self.assertTrue(holder.apply(True))
            command = popen.call_args.args[0]
            self.assertEqual(command[:2], [keep_awake.CAFFEINATE, "-i"])  # no -d: the screens may turn off
            self.assertEqual(command[2], "-w")  # ends with the server
            self.assertTrue(holder.active())
            self.assertFalse(holder.apply(False))
            self.assertTrue(fake.terminated)

    def test_linux_holds_a_sleep_inhibitor_and_watches_the_server(self) -> None:
        fake = FakeProcess()
        with (
            mock.patch.object(sys, "platform", "linux"),
            mock.patch.object(keep_awake.shutil, "which", return_value="/usr/bin/systemd-inhibit"),
            mock.patch.object(subprocess, "Popen", return_value=fake) as popen,
        ):
            holder = AwakeHolder()
            self.assertTrue(AwakeHolder.available())
            self.assertTrue(holder.apply(True))
            command = popen.call_args.args[0]
            self.assertEqual(command[0], "systemd-inhibit")
            self.assertIn("--what=idle:sleep", command)
            self.assertIn("--mode=block", command)
            holder.stop()
            self.assertTrue(fake.terminated)

    def test_linux_without_systemd_inhibit_does_nothing(self) -> None:
        with (
            mock.patch.object(sys, "platform", "linux"),
            mock.patch.object(keep_awake.shutil, "which", return_value=None),
            mock.patch.object(subprocess, "Popen") as popen,
        ):
            self.assertFalse(AwakeHolder.available())
            self.assertFalse(AwakeHolder().apply(True))
            popen.assert_not_called()

    def test_the_hold_starts_again_if_it_died(self) -> None:
        first, second = FakeProcess(), FakeProcess()
        with (
            mock.patch.object(sys, "platform", "darwin"),
            mock.patch.object(keep_awake.os.path, "exists", return_value=True),
            mock.patch.object(subprocess, "Popen", side_effect=[first, second]) as popen,
        ):
            holder = AwakeHolder()
            holder.apply(True)
            first.running = False
            self.assertFalse(holder.active())
            self.assertTrue(holder.apply(True))
            self.assertEqual(popen.call_count, 2)
            holder.apply(True)  # already running: no third process
            self.assertEqual(popen.call_count, 2)

    def test_windows_sets_and_clears_the_execution_state_of_its_own_thread(self) -> None:
        calls: list[int] = []

        class Kernel:
            def SetThreadExecutionState(self, flags: int) -> int:  # noqa: N802
                calls.append(flags)
                return 0

        holder = AwakeHolder()
        windll = mock.Mock(kernel32=Kernel())
        with mock.patch.object(sys, "platform", "win32"), mock.patch("ctypes.windll", windll, create=True):
            self.assertTrue(holder.apply(True))
            holder.stop()
        self.assertEqual(calls, [0x80000000 | 0x00000001, 0x80000000])  # system required, never the display
        self.assertFalse(holder.active())


class KeepAwakeSettingTests(unittest.TestCase):
    def test_a_client_turns_it_on_and_off_and_the_choice_is_kept(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(AwakeHolder, "_start") as start:
            cfg = ConfigManager(Path(tmp))
            app = create_app(cfg_mgr=cfg)
            token = cfg.config.api_token
            data = request(app, "GET", "/config", token=token)[1]
            self.assertFalse(data["keep_awake"])  # off by default
            self.assertIn("keep_awake_available", data)
            self.assertEqual(request(app, "PUT", "/config", token=token, body={"keep_awake": "yes"})[0], 400)
            status, data, _ = request(app, "PUT", "/config", token=token, body={"keep_awake": True})
            self.assertEqual((status, data["keep_awake"]), (200, True))
            self.assertEqual(start.call_count, 1 if AwakeHolder.available() else 0)
            self.assertTrue(ConfigManager(Path(tmp)).config.keep_awake)
            request(app, "POST", "/api/setup/config", token=token, body={"keep_awake": False})  # the settings page
            self.assertFalse(cfg.config.keep_awake)
            self.assertFalse(ConfigManager(Path(tmp)).config.keep_awake)
            setup = request(app, "GET", "/api/setup/state", token=token)[1]
            self.assertIn("keep_awake_available", setup)
            self.assertFalse(setup["config"]["keep_awake"])


if __name__ == "__main__":
    unittest.main()
