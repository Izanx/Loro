"""The installers: the install scripts, `loro setup` (the wizard they hand over to) and the pip packaging."""

import io
import re
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import psutil
from posix_only import posix_only

from loro_api import __version__, cli, i18n, launch, running_loro, setup_wizard

ROOT = Path(__file__).resolve().parents[2]


def fake_terminal(interactive: bool = True) -> setup_wizard.Terminal:
    term = setup_wizard.Terminal(stream=io.StringIO())
    term.interactive = interactive
    term.color = False
    return term


class InstallerFilesTests(unittest.TestCase):
    def test_the_parrot_is_the_same_in_every_installer(self) -> None:
        lines = (ROOT / "scripts" / "installer" / "logo.txt").read_text(encoding="utf-8").splitlines()
        self.assertGreater(len(lines), 10)
        sh = (ROOT / "install.sh").read_text(encoding="utf-8")
        ps1 = (ROOT / "install.ps1").read_text(encoding="utf-8")
        for name, text, expected in (
            ("install.sh", sh, lines),
            ("install.ps1", ps1, [line.replace("▀", "{T}").replace("▄", "{B}") for line in lines]),
        ):
            block = text.split("# LOGO-BEGIN\n", 1)[1].split("\n# LOGO-END", 1)[0].splitlines()
            self.assertEqual(block, expected, f"{name}: run scripts/gen_installer_logo.py inject")
        self.assertEqual(list(setup_wizard.LOGO), lines, "setup_wizard.py: run scripts/gen_installer_logo.py inject")

    def test_the_windows_script_is_plain_ascii(self) -> None:
        """Windows PowerShell reads a file without a BOM as ANSI: accents are `\\u` escapes instead."""
        (ROOT / "install.ps1").read_bytes().decode("ascii")

    def test_python_snippets_do_not_carry_double_quotes_inside_single_quotes(self) -> None:
        """Windows PowerShell 5.1 drops the double quotes of an argument passed to a program: `-c 'print("%d")'` breaks."""
        text = (ROOT / "install.ps1").read_text(encoding="ascii")
        self.assertEqual(re.findall(r"-c '[^'\n]*\"[^'\n]*'", text), [])

    @posix_only("/bin/sh")
    def test_the_shell_script_parses_and_answers_help(self) -> None:
        script = str(ROOT / "install.sh")
        self.assertEqual(subprocess.run(["sh", "-n", script], capture_output=True).returncode, 0)
        helped = subprocess.run(["sh", script, "--help"], capture_output=True, text=True, env={"LORO_LANG": "en", "HOME": str(Path.home())})
        self.assertEqual(helped.returncode, 0)
        for option in ("--yes", "--no-autostart", "--keep-awake", "--uninstall", "--source"):
            self.assertIn(option, helped.stdout)
        spanish = subprocess.run(["sh", script, "--help"], capture_output=True, text=True, env={"LORO_LANG": "es_ES", "HOME": str(Path.home())})
        self.assertIn("Opciones", spanish.stdout)

    @posix_only("/bin/sh")
    def test_purging_deletes_loros_folder_and_never_a_project(self) -> None:
        """Review 0.9.0, I-1: `--uninstall --purge --yes` from a project with `.env` and `state.json` deleted it."""
        for project in (True, False):
            with self.subTest(project=project), tempfile.TemporaryDirectory() as folder:
                home = Path(folder)
                data = home / "data"
                data.mkdir()
                (data / "state.json").write_text("{}", encoding="utf-8")
                if project:
                    (data / ".git").mkdir()
                (data / "knowledge.sqlite3").write_bytes(b"")
                program = home / "loro" / "venv" / "bin"
                program.mkdir(parents=True)
                for name, said in (("python", f"echo '{data}'"), ("loro", "true")):
                    (program / name).write_text(f"#!/bin/sh\n{said}\n", encoding="utf-8")
                    (program / name).chmod(0o755)
                done = subprocess.run(["sh", str(ROOT / "install.sh"), "--uninstall", "--purge", "--yes", "--home", str(home / "loro")],
                                      capture_output=True, text=True, cwd=data,
                                      env={"LORO_LANG": "en", "HOME": str(home), "PATH": "/usr/bin:/bin"})
                self.assertEqual(data.exists(), project, done.stdout + done.stderr)

    @posix_only("/bin/sh")
    def test_the_shell_script_refuses_an_unknown_option_and_a_missing_source(self) -> None:
        script = str(ROOT / "install.sh")
        wrong = subprocess.run(["sh", script, "--nope"], capture_output=True, text=True, env={"LORO_LANG": "en", "HOME": str(Path.home())})
        self.assertNotEqual(wrong.returncode, 0)
        self.assertIn("Unknown option", wrong.stderr)
        with tempfile.TemporaryDirectory() as home:
            # Piped like `curl | sh` there is no checkout beside the script; with the published address taken out
            # of the text there is nothing to install from, and it must say so instead of trying the network.
            text = re.sub(r'(?m)^DEFAULT_SOURCE=".*"$', 'DEFAULT_SOURCE=""', (ROOT / "install.sh").read_text(encoding="utf-8"))
            text = re.sub(r'(?m)^RELEASES_API=".*"$', 'RELEASES_API=""', text)  # nor the list of releases
            piped = subprocess.run(["sh", "-s", "--", "--yes"], input=text,
                                   capture_output=True, text=True,
                                   env={"LORO_LANG": "en", "HOME": home, "PATH": "/usr/bin:/bin:/opt/homebrew/bin"})
        self.assertIn("no download address", piped.stderr + piped.stdout)

    def test_the_installers_take_the_newest_release_and_not_the_development_branch(self) -> None:
        # SEC84-06: the branch may be half-finished; the branch is only the fallback when the releases cannot be read.
        for name, marker in (("install.sh", "refs/tags/$LATEST_TAG.zip"), ("install.ps1", "refs/tags/' + $tag")):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn(marker, text, name)
            self.assertIn("api.github.com/repos/Izanx/Loro/releases", text, name)

    def test_the_package_installs_the_loro_command_and_its_data_files(self) -> None:
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('loro = "loro_api.cli:main"', text)
        for data in ("web/static/**/*", "builtin_skills/**/*", '"*.txt"'):
            self.assertIn(data, text)


class LaunchCommandTests(unittest.TestCase):
    def test_a_checkout_runs_main_py_and_an_install_runs_the_module(self) -> None:
        self.assertEqual(launch.server_command()[-1], str(ROOT / "server" / "main.py"))
        with mock.patch.object(Path, "is_file", return_value=False):
            utf8 = ["-X", "utf8"] if sys.platform == "win32" else []  # MP84-03: Windows runs the server in UTF-8 mode
            self.assertEqual(launch.server_command(), [sys.executable, *utf8, "-m", "loro_api"])
        self.assertEqual(launch.working_directory([sys.executable, "-m", "loro_api"]), str(Path.home()))
        self.assertEqual(launch.working_directory([sys.executable, str(Path("/x/server/main.py"))]), str(Path("/x/server")))

    def test_the_packaged_app_runs_itself(self) -> None:
        with mock.patch.object(sys, "frozen", True, create=True):
            self.assertEqual(launch.server_command(), [sys.executable])


class ChecklistTests(unittest.TestCase):
    def choices(self) -> list[setup_wizard.Choice]:
        return [setup_wizard.Choice("a", checked=True), setup_wizard.Choice("b"), setup_wizard.Choice("c", checked=True)]

    def keys(self, *presses: str):
        queue = iter(presses)
        return lambda: next(queue)

    def test_arrows_move_space_ticks_and_enter_accepts(self) -> None:
        picked = setup_wizard.checklist(fake_terminal(), "?", self.choices(),
                                        self.keys("down", "space", "down", "space", "enter"))
        self.assertEqual(picked, [True, True, False])

    def test_the_cursor_wraps_around(self) -> None:
        picked = setup_wizard.checklist(fake_terminal(), "?", self.choices(), self.keys("up", "space", "enter"))
        self.assertEqual(picked, [True, False, False])

    def test_escape_cancels(self) -> None:
        with self.assertRaises(KeyboardInterrupt):
            setup_wizard.checklist(fake_terminal(), "?", self.choices(), self.keys("esc"))

    def test_a_row_never_wraps_on_a_narrow_terminal(self) -> None:
        """A wrapped row would make the redraw climb one line too few and repeat rows on the screen."""
        term = fake_terminal()
        term.columns = 50
        long = [setup_wizard.Choice("Keep this computer awake while Loro runs", "for servers and laptops left alone", True)]
        setup_wizard.checklist(term, "?", long, self.keys("enter"))
        rows = [row for row in term.stream.getvalue().splitlines() if "Keep this" in row]
        self.assertTrue(rows)
        self.assertTrue(all(len(row) <= 49 for row in rows), rows)

    def test_without_a_terminal_the_defaults_stand(self) -> None:
        picked = setup_wizard.checklist(fake_terminal(False), "?", self.choices(), self.keys())
        self.assertEqual(picked, [True, False, True])


class WizardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.addCleanup(i18n.set_language, "es")
        i18n.set_language("en")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def run_setup(self, *args: str, lang: str = "en") -> tuple[int, str]:
        term = fake_terminal(False)
        with mock.patch.dict("os.environ", {"LORO_LANG": lang}):  # whatever language the developer's system has
            code = setup_wizard.run(["--data-dir", self.tmp.name, "--no-start", *args], term)
        return code, term.stream.getvalue()

    def test_the_checks_say_what_is_missing_and_what_it_costs(self) -> None:
        with mock.patch.object(setup_wizard.shutil, "which", return_value=None):
            checks = setup_wizard.run_checks(65000)
        by_label = {check.label: check for check in checks}
        self.assertTrue(by_label["git"].detail)
        self.assertFalse(by_label["git"].ok)
        self.assertFalse(by_label["git"].blocking)
        self.assertTrue(by_label["No agent found"].detail)
        self.assertTrue(next(c for c in checks if c.blocking).ok)  # Python itself is new enough here

    def test_an_open_port_is_reported(self) -> None:
        with socket.socket() as server:
            server.bind(("127.0.0.1", 0))
            server.listen()
            port = server.getsockname()[1]
            self.assertTrue(setup_wizard.port_is_open(port))
            # Something that is not Loro on the port blocks the install and says so, instead of passing for Loro.
            taken = next(c for c in setup_wizard.run_checks(port) if str(port) in c.label)
            self.assertEqual((taken.ok, taken.blocking), (False, True))
            self.assertIn("another program", taken.label)
            not_starting = next(c for c in setup_wizard.run_checks(port, starting=False) if str(port) in c.label)
            self.assertEqual((not_starting.ok, not_starting.blocking), (False, False))  # --no-start has nothing to block
            with mock.patch.object(setup_wizard, "loro_answers", return_value=True):
                running = next(c for c in setup_wizard.run_checks(port) if str(port) in c.label)
            self.assertEqual((running.ok, running.blocking), (True, False))
            self.assertIn("Loro may already be running", running.label)
        self.assertFalse(setup_wizard.port_is_open(port))

    def test_only_loro_answering_counts_as_loro_running(self) -> None:
        import http.server
        import threading

        def serve(body: bytes) -> tuple[http.server.HTTPServer, int]:
            class Handler(http.server.BaseHTTPRequestHandler):
                def do_GET(self) -> None:  # noqa: N802
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(body)

                def log_message(self, *args: object) -> None:
                    pass

            server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            return server, server.server_address[1]

        _, loro_port = serve(b"<html><head><title>Welcome to Loro</title></head></html>")
        _, other_port = serve(b'{"app": "something else"}')
        self.assertTrue(setup_wizard.loro_answers(loro_port))
        self.assertFalse(setup_wizard.loro_answers(other_port))
        self.assertFalse(setup_wizard.loro_answers(1))

    def test_yes_takes_the_defaults_and_writes_the_login_entry(self) -> None:
        with mock.patch.object(setup_wizard, "enable_autostart", return_value=(True, "ok")) as autostart:
            code, out = self.run_setup("--yes", "--keep-awake")
        self.assertEqual(code, 0)
        autostart.assert_called_once_with(load=False)  # the wizard starts the server itself: no double start
        self.assertIn("Keep awake: on", out)
        self.assertIn("Start at login", out)
        self.assertIn("Done. Start it with: loro", out)

    def test_no_autostart_leaves_the_login_entry_alone(self) -> None:
        with mock.patch.object(setup_wizard, "enable_autostart") as autostart:
            code, _ = self.run_setup("--yes", "--no-autostart")
        self.assertEqual(code, 0)
        autostart.assert_not_called()

    def test_the_wizard_speaks_spanish_on_a_spanish_system(self) -> None:
        with mock.patch.object(setup_wizard, "enable_autostart", return_value=(True, "ok")):
            _, out = self.run_setup("--yes", lang="es_ES.UTF-8")
        self.assertIn("Lo que Loro necesita", out)
        self.assertIn("Hecho. Para arrancarlo, escribe: loro", out)

    def test_an_old_python_stops_the_installation(self) -> None:
        old = setup_wizard.Check(False, "Python 3.9.0", "Loro needs Python 3.11 or newer.", blocking=True)
        with mock.patch.object(setup_wizard, "run_checks", return_value=[old]):
            code, out = self.run_setup("--yes")
        self.assertEqual(code, 1)
        self.assertIn("run the installer again", out)

    def test_the_setup_address_comes_from_what_the_server_printed(self) -> None:
        log = Path(self.tmp.name) / "start.log"
        log.write_text("Loro Data Dir : /x\nLoro Setup UI : http://127.0.0.1:8799/setup#ticket=abc\n", encoding="utf-8")
        process = mock.Mock()
        process.poll.return_value = None
        with mock.patch.object(setup_wizard, "port_is_open", return_value=True):
            self.assertEqual(setup_wizard.wait_for_setup_url(process, log, 8799, timeout=2),
                             "http://127.0.0.1:8799/setup#ticket=abc")
        process.poll.return_value = 1  # the server died before it listened
        self.assertEqual(setup_wizard.wait_for_setup_url(process, log, 8799, timeout=2), "")

    def test_loro_setup_is_a_subcommand_of_the_server_program(self) -> None:
        with mock.patch.dict("os.environ", {"LORO_LANG": "en"}), \
                mock.patch.object(setup_wizard, "enable_autostart", return_value=(True, "ok")), \
                redirect_stdout(io.StringIO()) as out:
            code = cli.main(["setup", "--yes", "--no-start", "--data-dir", self.tmp.name])
        self.assertEqual(code, 0)
        self.assertIn("What Loro needs", out.getvalue())


if __name__ == "__main__":
    unittest.main()


class AlreadyRunningTests(unittest.TestCase):
    """Review 0.9.0, I-2: repeating the install command left the old server running and serving the new web files."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)

    def refresh(self, status: dict, process: object) -> str:
        with mock.patch.object(running_loro, "read_status", return_value=status), \
                mock.patch.object(running_loro, "own_process", return_value=process), \
                mock.patch.object(running_loro, "_supervisor_restart", return_value=[]):
            return running_loro.refresh(1, "key", self.data)

    def test_only_an_older_idle_server_of_this_installation_is_stopped(self) -> None:
        old = {"server_version": "0.8.5", "runs": [], "busy": False}
        for status, process, expected in (
            ({"server_version": __version__}, mock.Mock(), "current"),
            ({**old, "runs": [{}]}, mock.Mock(), "busy"),
            (old, None, "other"),
            ({}, mock.Mock(), "other"),  # another key: it is not this configuration's server
            (old, mock.Mock(), "stopped"),
        ):
            with self.subTest(expected=expected, status=status):
                self.assertEqual(self.refresh(status, process), expected)
                if process is not None:
                    self.assertEqual(process.terminate.called, expected == "stopped")

    def test_the_process_is_the_one_of_the_lock_and_runs_loro(self) -> None:
        self.assertIsNone(running_loro.own_process(self.data, 1))

    def test_windows_does_not_let_read_the_lock_so_the_port_says_who_it_is(self) -> None:
        # 25-dic, real Windows: the byte the server locks made the file unreadable, and the update left the old Loro running.
        def link(port: int, pid: int, status: str = psutil.CONN_LISTEN) -> mock.Mock:
            return mock.Mock(status=status, laddr=mock.Mock(port=port), pid=pid)
        links = [link(9, 1), link(8765, 2, psutil.CONN_ESTABLISHED), link(8765, 42)]
        with mock.patch.object(Path, "read_text", side_effect=PermissionError), \
                mock.patch.object(running_loro.psutil, "net_connections", return_value=links):
            self.assertEqual(running_loro._server_pid(self.data, 8765), 42)
            self.assertIsNone(running_loro.own_process(self.data, 1))
        for code, found in ((["-m", "loro_api"], True), (["notes.txt"], False)):
            with self.subTest(code=code), mock.patch.object(sys, "prefix", str(self.data / "venv")):  # CI has no venv
                child = subprocess.Popen(["/bin/sh", "-c", "sleep 30; :", *code] if sys.platform != "win32"
                                         else [sys.base_prefix + r"\python.exe", "-c", "import time; time.sleep(30)", *code])
                self.addCleanup(child.wait)
                self.addCleanup(child.kill)
                (self.data / ".loro.lock").write_text(str(child.pid), encoding="utf-8")
                self.assertEqual(running_loro.own_process(self.data, 1) is not None, found)

    @posix_only("/bin/sh")
    def test_uninstalling_stops_a_server_run_by_homebrews_python(self) -> None:
        """I-3: it shows as `/opt/homebrew/…/Python -m loro_api`, without the path of the environment."""
        home = self.data
        data = home / "data"
        data.mkdir()
        server = subprocess.Popen(["/bin/sh", "-c", "sleep 30; :", "-m", "loro_api"])
        threading.Thread(target=server.wait, daemon=True).start()
        self.addCleanup(server.kill)
        (data / ".loro.lock").write_text(str(server.pid), encoding="utf-8")
        program = home / "loro" / "venv" / "bin"
        program.mkdir(parents=True)
        for name, said in (("python", f"echo '{data}'"), ("loro", "true")):
            (program / name).write_text(f"#!/bin/sh\n{said}\n", encoding="utf-8")
            (program / name).chmod(0o755)
        done = subprocess.run(["sh", str(ROOT / "install.sh"), "--uninstall", "--yes", "--home", "loro"], cwd=home,  # relative, too
                              capture_output=True, text=True, env={"LORO_LANG": "en", "HOME": str(home), "PATH": "/usr/bin:/bin"})
        self.assertIn("Loro stopped", done.stdout, done.stderr)
        self.assertFalse((home / "loro").exists())


class NoTrayTests(unittest.TestCase):
    """A server without a screen (SSH, a container, a Linux server) must start without the tray icon, not crash."""

    @unittest.skipIf(sys.platform == "win32" and not sys.flags.utf8_mode,
                     "on Windows outside UTF-8 mode main() runs itself again in a child: it started a real server that never ended")
    def test_the_server_runs_headless_when_the_tray_cannot_load(self) -> None:
        with tempfile.TemporaryDirectory() as data, \
                mock.patch.dict(sys.modules, {"loro_api.tray": None}), \
                mock.patch.object(cli.uvicorn, "run") as served:
            code = cli.main(["--data-dir", data, "--port", "8794", "--foreground"])  # without it Windows starts a detached copy
        self.assertEqual(code, 0)
        served.assert_called_once()
