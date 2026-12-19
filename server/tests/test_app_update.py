"""Update of the packaged app: asset names, checksum, unpacking, the swap by renaming and the way back."""
from __future__ import annotations

import hashlib
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path, PurePosixPath
from unittest import mock

from loro_api import app_update
from loro_api.app_update import UpdateError


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class NamesTests(unittest.TestCase):
    def test_one_asset_per_system_and_architecture(self) -> None:
        self.assertEqual(app_update.asset_name("0.8.3", "Darwin", "arm64"), "Loro-0.8.3-macos-arm64.zip")
        self.assertEqual(app_update.asset_name("0.8.3", "Darwin", "x86_64"), "Loro-0.8.3-macos-x64.zip")
        self.assertEqual(app_update.asset_name("0.8.3", "Windows", "AMD64"), "Loro-0.8.3-windows-x64.zip")
        self.assertEqual(app_update.asset_name("0.8.3", "Linux", "aarch64"), "Loro-0.8.3-linux-arm64.zip")
        self.assertEqual(app_update.asset_name("0.8.3", "FreeBSD", "x86_64"), "")
        self.assertEqual(app_update.asset_name("0.8.3", "Linux", "riscv64"), "")

    def test_only_github_releases_are_downloaded_from(self) -> None:
        url = app_update.asset_url("https://github.com/Izanx/Loro.git", "v0.8.3", "Loro-0.8.3-linux-x64.zip")
        self.assertEqual(url, "https://github.com/Izanx/Loro/releases/download/v0.8.3/Loro-0.8.3-linux-x64.zip")
        self.assertEqual(app_update.asset_url("https://gitlab.com/a/b.git", "v1", "x.zip"), "")
        self.assertEqual(app_update.asset_url("https://github.com/a/b.git", "v1/../x", "x.zip"), "")
        self.assertEqual(app_update.asset_url("https://github.com/a/b.git", "v1", "../x.zip"), "")

    def test_the_target_is_the_app_folder_on_macos_and_the_file_elsewhere(self) -> None:
        self.assertEqual(app_update.packaged_target("Darwin", "/Applications/Loro.app/Contents/MacOS/Loro"), Path("/Applications/Loro.app"))
        self.assertIsNone(app_update.packaged_target("Darwin", "/usr/bin/python3"))
        self.assertEqual(app_update.packaged_target("Windows", "C:/Loro/Loro.exe"), Path("C:/Loro/Loro.exe"))

    def test_checksum_files_in_both_common_shapes(self) -> None:
        digest = "a" * 64
        self.assertEqual(app_update.parse_checksum(f"{digest}  Loro-1-linux-x64.zip\n", "Loro-1-linux-x64.zip"), digest)
        self.assertEqual(app_update.parse_checksum(f"{digest.upper()}\n"), digest)
        self.assertEqual(app_update.parse_checksum(f"{digest}  other.zip\n", "Loro-1-linux-x64.zip"), "")
        self.assertEqual(app_update.parse_checksum("not a sum"), "")


class ExtractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def _zip(self, members: dict[str, bytes], mode: int = 0o755) -> Path:
        archive = self.root / "a.zip"
        with zipfile.ZipFile(archive, "w") as bundle:
            for name, data in members.items():
                info = zipfile.ZipInfo(name)
                info.external_attr = (stat.S_IFREG | mode) << 16
                bundle.writestr(info, data)
        return archive

    def test_the_program_comes_out_with_its_executable_bit(self) -> None:
        new = app_update.extract(self._zip({"loro-api": b"#!/bin/sh\n"}), self.root / "out", "Linux")
        self.assertEqual(new.name, "loro-api")
        self.assertTrue(os.access(new, os.X_OK))

    def test_a_file_outside_the_folder_is_refused(self) -> None:
        with self.assertRaises(UpdateError):
            app_update.extract(self._zip({"../evil": b"x"}), self.root / "out", "Linux")
        self.assertFalse((self.root / "evil").exists())

    def test_two_files_are_not_a_program(self) -> None:
        with self.assertRaises(UpdateError):
            app_update.extract(self._zip({"a": b"1", "b": b"2"}), self.root / "out", "Linux")

    def test_a_broken_zip_says_so(self) -> None:
        bad = self.root / "bad.zip"
        bad.write_bytes(b"not a zip")
        with self.assertRaises(UpdateError):
            app_update.extract(bad, self.root / "out", "Windows")


class SwapTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_the_new_program_takes_the_place_and_the_old_one_is_kept(self) -> None:
        target, new = self.root / "Loro", self.root / "new"
        target.write_text("old", encoding="utf-8")
        new.write_text("new", encoding="utf-8")
        backup = app_update.swap(new, target)
        self.assertEqual(target.read_text(encoding="utf-8"), "new")
        self.assertEqual(backup.read_text(encoding="utf-8"), "old")
        self.assertFalse(new.exists())

    def test_a_folder_bundle_is_swapped_too(self) -> None:
        target, new = self.root / "Loro.app", self.root / "next.app"
        (target / "Contents").mkdir(parents=True)
        (target / "Contents" / "v").write_text("old", encoding="utf-8")
        (new / "Contents").mkdir(parents=True)
        (new / "Contents" / "v").write_text("new", encoding="utf-8")
        app_update.swap(new, target)
        self.assertEqual((target / "Contents" / "v").read_text(encoding="utf-8"), "new")
        self.assertEqual((self.root / "Loro.app.previous" / "Contents" / "v").read_text(encoding="utf-8"), "old")

    def test_when_the_move_fails_the_old_program_comes_back(self) -> None:
        target, new = self.root / "Loro", self.root / "missing"
        target.write_text("old", encoding="utf-8")
        with self.assertRaises(UpdateError):
            app_update.swap(new, target)  # there is nothing to move into place
        self.assertEqual(target.read_text(encoding="utf-8"), "old")
        self.assertFalse((self.root / "Loro.previous").exists())

    def test_a_program_that_is_running_can_be_swapped(self) -> None:
        """What the update relies on: a running program can be renamed and a new file put in its place."""
        windows = sys.platform == "win32"
        target = self.root / ("loro-fake.exe" if windows else "loro-fake")
        new = self.root / "new"
        if windows:  # a real program that stays running: ping with a count (no shell scripts on Windows)
            ping = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "PING.EXE"
            shutil.copy(ping, target)
            command = [str(target), "-n", "30", "127.0.0.1"]
            new.write_bytes(b"nuevo")
        else:
            target.write_text("#!/bin/sh\nsleep 30\n", encoding="utf-8")
            target.chmod(0o755)
            command = [str(target)]
            new.write_text("#!/bin/sh\necho new\n", encoding="utf-8")
            new.chmod(0o755)
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        time.sleep(0.3)
        app_update.swap(new, target)
        self.assertIsNone(process.poll())  # still running
        self.assertIn("nuevo" if windows else "echo new", target.read_bytes().decode("utf-8", "replace"))


class StageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.target = self.root / "loro-api"
        self.target.write_text("old", encoding="utf-8")
        self.name = "Loro-0.9.0-linux-x64.zip"
        with zipfile.ZipFile(self.root / "served.zip", "w") as bundle:
            info = zipfile.ZipInfo("loro-api")
            info.external_attr = (stat.S_IFREG | 0o755) << 16
            bundle.writestr(info, "new")
        self.served = {self.name: self.root / "served.zip"}

    def _fetch(self, sum_ok: bool = True):
        def fetch(url: str, destination: Path) -> str:
            name = url.rsplit("/", 1)[1]
            if name.endswith(".sha256"):
                digest = _sha(self.root / "served.zip") if sum_ok else "0" * 64
                destination.write_text(f"{digest}  {self.name}\n", encoding="utf-8")
                return ""
            destination.write_bytes(self.served[name].read_bytes())
            return _sha(destination)
        return fetch

    def _run(self, fetch) -> Path:
        with mock.patch.object(app_update, "packaged_target", return_value=self.target), \
                mock.patch.object(app_update, "asset_name", return_value=self.name), \
                mock.patch.object(app_update.platform, "system", return_value="Linux"):
            return app_update.stage_and_swap("https://github.com/Izanx/Loro.git", "v0.9.0", "0.9.0", self.root / "updates", fetch=fetch)

    def test_download_check_unpack_and_swap(self) -> None:
        self.assertEqual(self._run(self._fetch()), self.target)
        self.assertEqual(self.target.read_text(encoding="utf-8"), "new")
        self.assertEqual((self.root / "loro-api.previous").read_text(encoding="utf-8"), "old")
        self.assertFalse((self.root / "updates" / "0.9.0").exists())  # the work folder is gone

    def test_a_wrong_checksum_changes_nothing(self) -> None:
        with self.assertRaises(UpdateError):
            self._run(self._fetch(sum_ok=False))
        self.assertEqual(self.target.read_text(encoding="utf-8"), "old")
        self.assertFalse((self.root / "loro-api.previous").exists())

    def test_a_system_without_a_build_says_so(self) -> None:
        with mock.patch.object(app_update, "packaged_target", return_value=self.target), \
                mock.patch.object(app_update, "asset_name", return_value=""), \
                self.assertRaises(UpdateError):
            app_update.stage_and_swap("https://github.com/Izanx/Loro.git", "v0.9.0", "0.9.0", self.root / "u")

    def test_a_folder_that_cannot_be_written_asks_for_a_manual_update(self) -> None:
        with mock.patch.object(app_update, "packaged_target", return_value=self.target), \
                mock.patch.object(app_update, "asset_name", return_value=self.name), \
                mock.patch.object(app_update.os, "access", return_value=False), \
                self.assertRaises(UpdateError):
            app_update.stage_and_swap("https://github.com/Izanx/Loro.git", "v0.9.0", "0.9.0", self.root / "u")

    def test_other_hosts_are_not_downloaded_from(self) -> None:
        with mock.patch.object(app_update, "packaged_target", return_value=self.target), \
                mock.patch.object(app_update, "asset_name", return_value=self.name), \
                self.assertRaises(UpdateError):
            app_update.stage_and_swap("https://gitlab.com/a/b.git", "v0.9.0", "0.9.0", self.root / "u")


class StartTests(unittest.TestCase):
    def test_a_waiter_starts_the_program_after_this_process_ends(self) -> None:
        mac = app_update.start_command(PurePosixPath("/Applications/Loro.app"), "Darwin", [])  # type: ignore[arg-type]
        self.assertEqual(mac[0], "/bin/sh")
        self.assertIn("kill -0", mac[2])
        self.assertEqual(mac[-1], "/Applications/Loro.app")
        self.assertIn('open "$t" --args', mac[2])
        linux = app_update.start_command(PurePosixPath("/opt/loro/loro-api"), "Linux", [])  # type: ignore[arg-type]
        self.assertIn("nohup", linux[2])
        windows = app_update.start_command(Path("C:/Loro's/Loro.exe"), "Windows", [])
        self.assertEqual(windows[0], "powershell")
        self.assertIn("Wait-Process", windows[-1])
        self.assertIn("Loro''s", windows[-1])  # an apostrophe cannot break out of the quotes

    def test_it_comes_back_with_the_same_arguments(self) -> None:
        linux = app_update.start_command(Path("/opt/loro/loro-api"), "Linux", ["--data-dir", "/srv/my data", "--port", "9000"])
        self.assertEqual(linux[4:], [str(Path("/opt/loro/loro-api")), "--data-dir", "/srv/my data", "--port", "9000"])  # one argument each
        windows = app_update.start_command(Path("C:/Loro/Loro.exe"), "Windows", ["--data-dir", "C:/o'neil"])
        self.assertIn("-ArgumentList @('--data-dir','C:/o''neil')", windows[-1])
        self.assertNotIn("-ArgumentList", app_update.start_command(Path("C:/Loro/Loro.exe"), "Windows", [])[-1])

    def test_the_new_program_does_not_inherit_the_pyinstaller_environment(self) -> None:
        with mock.patch.dict(os.environ, {"_MEIPASS2": "/tmp/_MEI123"}):
            self.assertEqual(app_update.clean_environment()["PYINSTALLER_RESET_ENVIRONMENT"], "1")

    def test_under_a_supervisor_it_exits_with_the_restart_code(self) -> None:
        with mock.patch("loro_api.self_restart.supervised", return_value=True), \
                mock.patch.object(app_update.os, "_exit") as leave, \
                mock.patch.object(app_update.subprocess, "Popen") as popen:
            app_update.relaunch_and_exit(Path("/x"))
        leave.assert_called_once_with(75)
        popen.assert_not_called()

    def test_without_a_supervisor_the_waiter_is_started_and_the_process_ends(self) -> None:
        with mock.patch("loro_api.self_restart.supervised", return_value=False), \
                mock.patch.object(app_update.os, "_exit") as leave, \
                mock.patch.object(app_update.subprocess, "Popen") as popen:
            app_update.relaunch_and_exit(Path("/x"))
        popen.assert_called_once()
        leave.assert_called_once_with(0)

    def test_the_old_program_waits_to_be_deleted_until_the_new_one_has_run_a_while(self) -> None:
        with mock.patch.object(app_update, "is_packaged", return_value=True), \
                mock.patch.object(app_update.threading, "Timer") as timer:
            app_update.schedule_cleanup_previous()
        delay, action = timer.call_args.args
        self.assertGreaterEqual(delay, 60)
        self.assertIs(action, app_update.cleanup_previous)
        timer.return_value.start.assert_called_once()
        with mock.patch.object(app_update, "is_packaged", return_value=False), \
                mock.patch.object(app_update.threading, "Timer") as timer:
            app_update.schedule_cleanup_previous()
        timer.assert_not_called()

    def test_the_old_program_is_cleaned_up_at_start(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "Loro.exe"
            target.write_text("new", encoding="utf-8")
            (Path(tmp) / "Loro.exe.previous").write_text("old", encoding="utf-8")
            with mock.patch.object(sys, "frozen", True, create=True), mock.patch.object(app_update, "packaged_target", return_value=target):
                app_update.cleanup_previous()
            self.assertFalse((Path(tmp) / "Loro.exe.previous").exists())
            self.assertTrue(target.exists())


if __name__ == "__main__":
    unittest.main()
