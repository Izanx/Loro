"""Update of the packaged app: asset names, checksum, unpacking, the swap by renaming and the way back."""
from __future__ import annotations

import contextlib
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
        self.assertEqual(app_update.asset_name("0.8.3", "Windows", "ARM64"), "Loro-0.8.3-windows-x64.zip")  # it runs the x64 one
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

    def _run(self, fetch, **options) -> Path:
        with mock.patch.object(app_update, "packaged_target", return_value=self.target), \
                mock.patch.object(app_update, "asset_name", return_value=self.name), \
                mock.patch.object(app_update.platform, "system", return_value="Linux"):
            return app_update.stage_and_swap("https://github.com/Izanx/Loro.git", "v0.9.0", "0.9.0", self.root / "updates", fetch=fetch, **options)

    def test_download_check_unpack_and_swap(self) -> None:
        self.assertEqual(self._run(self._fetch()), self.target)
        self.assertEqual(self.target.read_text(encoding="utf-8"), "new")
        self.assertEqual((self.root / "loro-api.previous").read_text(encoding="utf-8"), "old")
        self.assertFalse((self.root / "updates" / "0.9.0").exists())  # the work folder is gone

    def test_when_what_goes_before_the_swap_fails_nothing_changes(self) -> None:
        with self.assertRaises(app_update.UpdateError):
            self._run(self._fetch(), before_swap=mock.Mock(side_effect=app_update.UpdateError("no space")))
        self.assertEqual(self.target.read_text(), "old")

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


@unittest.skipIf(sys.platform == "win32", "the waiter is a POSIX shell script here")
class RollbackTests(unittest.TestCase):
    """The waiter for real: a new program that never says it started is replaced by the old one."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.target = self.dir / "loro-test-prog"
        self.ran = self.dir / "ran.txt"

    def program(self, path: Path, name: str, confirm: bool) -> None:
        line = f'rm -f "{self.target}.pending"\n' if confirm else ""
        path.write_text(f'#!/bin/sh\n{line}echo {name} >> "{self.ran}"\n', encoding="utf-8")
        path.chmod(0o755)

    def wait(self, command: list[str]) -> None:
        dead = subprocess.Popen(["true"])
        dead.wait()
        with mock.patch.object(app_update.os, "getpid", return_value=dead.pid):
            command = app_update.start_command(self.target, "Linux", [], wait_seconds=2)
        subprocess.run(command, timeout=30, check=False)

    def test_a_new_program_that_never_starts_gives_way_to_the_old_one(self) -> None:
        self.program(self.target, "new", confirm=False)
        self.program(self.dir / "loro-test-prog.previous", "old", confirm=True)
        (self.dir / "loro-test-prog.pending").write_text("0.9.1", encoding="utf-8")
        self.wait([])
        time.sleep(0.5)
        self.assertIn("old", self.ran.read_text(encoding="utf-8"))
        self.assertIn("echo old", self.target.read_text(encoding="utf-8"), "the old program is back in its place")
        self.assertFalse((self.dir / "loro-test-prog.pending").exists())
        self.assertFalse((self.dir / "loro-test-prog.previous").exists())

    def test_a_new_program_that_starts_stays(self) -> None:
        self.program(self.target, "new", confirm=True)
        self.program(self.dir / "loro-test-prog.previous", "old", confirm=True)
        (self.dir / "loro-test-prog.pending").write_text("0.9.1", encoding="utf-8")
        self.wait([])
        time.sleep(0.5)
        self.assertEqual(self.ran.read_text(encoding="utf-8").split(), ["new"])
        self.assertIn("echo new", self.target.read_text(encoding="utf-8"))

    def test_the_old_program_is_kept_until_the_new_one_says_it_started(self) -> None:
        self.target.write_text("new", encoding="utf-8")
        previous = self.dir / "loro-test-prog.previous"
        previous.write_text("old", encoding="utf-8")
        (self.dir / "loro-test-prog.pending").write_text("0.9.1", encoding="utf-8")
        with mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(app_update, "packaged_target", return_value=self.target):
            app_update.cleanup_previous()
            self.assertTrue(previous.exists(), "the waiter may still need it")
            app_update.confirm_started()
            app_update.cleanup_previous()
        self.assertFalse(previous.exists())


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
        self.assertIn("-ArgumentList '--data-dir C:/o''neil'", windows[-1])
        typographic = app_update.start_command(Path("C:/Users/O’Neil/Loro.exe"), "Windows", [])[-1]
        self.assertIn("O’’Neil", typographic)  # a ’ closes a PowerShell string too (REV10-B12)
        # REV10-M13: one string, with a path that has spaces quoted for the program that reads it.
        spaced = app_update.start_command(Path("C:/Loro/Loro.exe"), "Windows", ["--data-dir", "D:\\Mis datos"])[-1]
        self.assertIn("-ArgumentList '--data-dir \"D:\\Mis datos\"'", spaced)
        self.assertNotIn("-ArgumentList", app_update.start_command(Path("C:/Loro/Loro.exe"), "Windows", [])[-1])

    @unittest.skipIf(sys.platform == "win32", "runs the shell waiter")
    def test_a_rollback_puts_the_databases_back_as_they_were_before_the_new_program_migrated_them(self) -> None:
        """REV10-M4: the old program refuses a schema newer than its own, so going back alone left Loro down."""
        import sqlite3
        import subprocess
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            data = root / "data"
            data.mkdir()
            target = root / "loro-rollback-test"
            target.write_text("new")
            Path(f"{target}{app_update.PENDING_SUFFIX}").write_text("")  # it never said it started
            Path(f"{target}{app_update.PREVIOUS_SUFFIX}").write_text("old")
            db = data / "queue.sqlite3"
            with sqlite3.connect(db) as conn:
                conn.execute("CREATE TABLE t (v INTEGER)")
                conn.execute("INSERT INTO t VALUES (3)")
            kept = app_update.snapshot_databases(data)
            assert kept is not None
            with sqlite3.connect(db) as conn:  # the new program migrates
                conn.execute("UPDATE t SET v = 4")
            with mock.patch.object(app_update.os, "getpid", return_value=2 ** 22 + 12345):
                command = app_update.start_command(target, "Linux", [], start=False, wait_seconds=1, restore=(kept, data))
            subprocess.run(command, check=True, timeout=30)
            self.assertEqual(target.read_text(), "old")
            with sqlite3.connect(db) as conn:
                self.assertEqual(conn.execute("SELECT v FROM t").fetchone(), (3,))

    def test_a_database_that_cannot_be_copied_whole_stops_the_update(self) -> None:
        """Review 0.9.0: half a copy stayed in the folder, and a rollback put it over the good database."""
        import sqlite3
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            with contextlib.closing(sqlite3.connect(data / "a.sqlite3")) as conn:
                conn.execute("CREATE TABLE t (v INTEGER)")
            (data / "b.sqlite3").write_bytes(b"not a database at all" * 100)
            with self.assertRaises(app_update.UpdateError):
                app_update.snapshot_databases(data)
            self.assertFalse((data / "updates" / app_update.SNAPSHOT_DIR).exists())

    def test_a_rolled_back_version_is_remembered_and_not_tried_again_by_itself(self) -> None:
        """REV10-B12: the daily automatic update installed the same failing version every 6 hours."""
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            app_update.record_attempt(data, "1.0.1")
            self.assertEqual(app_update.settle_attempt(data, "1.0.1"), "")  # it started: nothing to remember
            self.assertEqual(app_update.failed_update(data), "")
            app_update.record_attempt(data, "1.0.1")
            self.assertEqual(app_update.settle_attempt(data, "1.0.0"), "1.0.1")  # the old one came back
            self.assertEqual(app_update.failed_update(data), "1.0.1")
            self.assertEqual(app_update.settle_attempt(data, "1.0.0"), "")  # a later start says nothing new
            self.assertEqual(app_update.failed_update(data), "1.0.1")
            app_update.record_attempt(data, "1.0.1")  # tried by hand again
            self.assertEqual(app_update.failed_update(data), "")

    def test_the_new_program_does_not_inherit_the_pyinstaller_environment(self) -> None:
        with mock.patch.dict(os.environ, {"_MEIPASS2": "/tmp/_MEI123"}):
            self.assertEqual(app_update.clean_environment()["PYINSTALLER_RESET_ENVIRONMENT"], "1")

    def test_under_a_supervisor_it_exits_with_the_restart_code_and_only_watches(self) -> None:
        with mock.patch("loro_api.self_restart.supervised", return_value=True), \
                mock.patch.dict(os.environ, {"INVOCATION_ID": ""}), \
                mock.patch.object(app_update.os, "_exit") as leave, \
                mock.patch.object(app_update.subprocess, "Popen") as popen:
            app_update.relaunch_and_exit(Path("/x"))
        leave.assert_called_once_with(75)
        script = popen.call_args.args[0][2] if sys.platform != "win32" else popen.call_args.args[0][-1]
        self.assertNotIn("nohup", script)  # the supervisor starts it; the waiter puts the old one back if it fails
        self.assertNotIn('open "$t"', script)

    def test_under_a_systemd_service_the_waiter_lives_in_a_unit_of_its_own(self) -> None:
        """REV10-M5: the service's control group dies with it, the waiter too, and nobody put the old program back."""
        ran = mock.Mock(returncode=0)
        with mock.patch("loro_api.self_restart.supervised", return_value=True), \
                mock.patch.dict(os.environ, {"INVOCATION_ID": "abc"}), \
                mock.patch.object(app_update.sys, "platform", "linux"), \
                mock.patch.object(app_update.platform, "system", return_value="Linux"), \
                mock.patch.object(app_update.shutil, "which", return_value="/usr/bin/systemd-run"), \
                mock.patch.object(app_update.os, "_exit") as leave, \
                mock.patch.object(app_update.subprocess, "run", return_value=ran) as run, \
                mock.patch.object(app_update.subprocess, "Popen") as popen:
            app_update.relaunch_and_exit(Path("/x"))
        leave.assert_called_once_with(75)
        popen.assert_not_called()
        self.assertEqual(run.call_args.args[0][:3], ["/usr/bin/systemd-run", "--user", "--collect"])
        self.assertEqual(run.call_args.args[0][5], "/bin/sh")
        ran.returncode = 1  # no user manager: the waiter is started as before
        with mock.patch("loro_api.self_restart.supervised", return_value=True), \
                mock.patch.dict(os.environ, {"INVOCATION_ID": "abc"}), \
                mock.patch.object(app_update.sys, "platform", "linux"), \
                mock.patch.object(app_update.shutil, "which", return_value="/usr/bin/systemd-run"), \
                mock.patch.object(app_update.os, "_exit"), \
                mock.patch.object(app_update.subprocess, "run", return_value=ran), \
                mock.patch.object(app_update.subprocess, "Popen") as popen:
            app_update.relaunch_and_exit(Path("/x"))
        popen.assert_called_once()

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


class AnswersAsLoroTests(unittest.TestCase):
    def serve(self, body: bytes) -> int:
        import http.server
        import threading

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                self.send_response(200)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args: object) -> None:
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
        return int(server.server_address[1])

    def test_only_a_loro_counts_as_started(self) -> None:
        self.assertTrue(app_update.answers_as_loro(self.serve(b'{"status": "ok", "service": "loro-api"}')))
        self.assertFalse(app_update.answers_as_loro(self.serve(b'{"status": "ok", "service": "other"}')))
        self.assertFalse(app_update.answers_as_loro(self.serve(b"<html>not json</html>")))

    def test_nothing_listening_is_not_started(self) -> None:
        import socket

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        self.assertFalse(app_update.answers_as_loro(port))


if __name__ == "__main__":
    unittest.main()
