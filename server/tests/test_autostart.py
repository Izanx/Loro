import os
import plistlib
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from posix_only import macos_only

from loro_api import autostart


class AutostartTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.calls: list[list[str]] = []
        self.failing = ""
        for patcher in (mock.patch.object(Path, "home", return_value=self.home),
                        mock.patch.object(autostart.subprocess, "run", side_effect=self.fake_run),
                        mock.patch.object(autostart, "_launch_command_args", return_value=["/Apps/Mi Loro/Loro"])):
            patcher.start()
            self.addCleanup(patcher.stop)

    def fake_run(self, args: list[str], **_: object) -> subprocess.CompletedProcess:
        self.calls.append(args)
        code = 1 if self.failing and self.failing in args else 0
        return subprocess.CompletedProcess(args, code, "", "sin sesión de systemd" if code else "")

    def system(self, name: str) -> None:
        patcher = mock.patch.object(autostart.platform, "system", return_value=name)
        patcher.start()
        self.addCleanup(patcher.stop)
        # The code checks both the system name and sys.platform; a test of another system must change both.
        fake = {"Darwin": "darwin", "Windows": "win32", "Linux": "linux"}.get(name, name.lower())
        platform_patcher = mock.patch.object(autostart.sys, "platform", fake)
        platform_patcher.start()
        self.addCleanup(platform_patcher.stop)

    @macos_only("launchd")
    def test_macos_writes_and_removes_the_launch_agent(self) -> None:
        self.system("Darwin")
        ok, _ = autostart.enable_autostart()
        plist = plistlib.loads(autostart._macos_plist_path().read_bytes())
        self.assertTrue(ok and autostart.is_autostart_enabled())
        self.assertEqual(plist["ProgramArguments"], ["/Apps/Mi Loro/Loro"])
        self.assertEqual(plist["KeepAlive"], {"SuccessfulExit": False})
        self.assertTrue(autostart.disable_autostart()[0])
        self.assertFalse(autostart.is_autostart_enabled())

    @macos_only("launchd")
    def test_macos_never_boots_out_the_job_this_server_is_running_as(self) -> None:
        # FSG-23: launchd would end this very process before it could answer the request.
        self.system("Darwin")
        with mock.patch.dict("os.environ", {"XPC_SERVICE_NAME": autostart.APP_ID}):
            self.assertTrue(autostart.enable_autostart()[0])
            self.assertTrue(autostart.disable_autostart()[0])
        self.assertEqual([c for c in self.calls if c and c[0] == "launchctl"], [])
        self.assertFalse(autostart.is_autostart_enabled())  # the file is gone, so it does not start at the next login

    def test_linux_runs_headless_and_quotes_paths_with_spaces(self) -> None:
        self.system("Linux")
        self.assertTrue(autostart.enable_autostart()[0])
        unit = autostart._linux_service_path().read_text(encoding="utf-8")
        self.assertIn('ExecStart="/Apps/Mi Loro/Loro" "--headless"', unit)
        self.assertTrue(autostart.disable_autostart()[0])
        self.assertFalse(autostart._linux_service_path().exists())

    def test_linux_never_stops_the_unit_this_server_is_running_as(self) -> None:
        # MP84-06: `disable --now` from the unit's own process would end the server the phone is talking to.
        self.system("Linux")
        with mock.patch.dict("os.environ", {"INVOCATION_ID": "abc"}):
            self.assertTrue(autostart.disable_autostart()[0])
        disable = next(c for c in self.calls if "disable" in c)
        self.assertNotIn("--now", disable)
        self.calls.clear()
        with mock.patch.dict("os.environ", clear=False) as env:
            env.pop("INVOCATION_ID", None)
            autostart.disable_autostart()
        self.assertIn("--now", next(c for c in self.calls if "disable" in c))

    def test_linux_does_not_claim_success_when_systemd_refuses(self) -> None:
        self.system("Linux")
        self.failing = "enable"
        ok, message = autostart.enable_autostart()
        self.assertFalse(ok)
        self.assertIn("sin sesión de systemd", message)


if __name__ == "__main__":
    unittest.main()


class WindowsRunCommandTests(unittest.TestCase):
    def test_the_packaged_program_starts_with_no_console_window(self) -> None:
        from loro_api.autostart import windows_run_command

        with mock.patch.dict(os.environ, {"SYSTEMROOT": r"C:\Windows"}):
            command = windows_run_command([r"C:\Loro\Loro.exe", "--data-dir", r"D:\Mis datos"], frozen=True)
        self.assertEqual(command, r'"C:\Windows\System32\conhost.exe" --headless "C:\Loro\Loro.exe" "--data-dir" "D:\Mis datos"')

    def test_only_the_entry_an_older_version_wrote_for_this_program_is_rewritten(self) -> None:
        from loro_api import autostart

        args = [r"C:\Loro\Loro.exe"]
        with mock.patch.object(autostart.sys, "frozen", True, create=True):
            self.assertTrue(autostart.old_windows_entry(r'"C:\Loro\Loro.exe"', args))
            self.assertFalse(autostart.old_windows_entry(autostart.windows_run_command(args), args))
            self.assertFalse(autostart.old_windows_entry(r'"D:\Otro\Loro.exe"', args))

    def test_from_source_it_is_just_the_command(self) -> None:
        from loro_api.autostart import windows_run_command

        self.assertEqual(windows_run_command(["pythonw.exe", "main.py"], frozen=False), '"pythonw.exe" "main.py"')
