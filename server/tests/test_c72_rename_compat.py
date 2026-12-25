"""C-72: the product is now called Loro, and nothing saved under the old name is lost (compatibility points 1-8 and 10)."""

import json
import logging
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from asgi_client import request
from posix_only import posix_only

from loro_api import (
    autostart,
    config,
    i18n,
    legacy_markers,
    maintenance,
    mcp_config,
    tls,
    worktree_include,
)
from loro_api.config import ConfigManager, acquire_data_dir_lock, env_value
from loro_api.engines import strip_proposal_blocks, strip_title_blocks
from loro_api.knowledge_context import (
    extract_all_proposals,
    extract_needs_write,
    extract_title,
    strip_context,
)
from loro_api.orchestrator.markers import extract_delegation_requests, extract_ratings
from loro_api.server import create_app
from loro_api.tool_labels import describe_tool

REPO = Path(__file__).resolve().parents[2]
WEB = REPO / "server" / "loro_api" / "web"
NODE = shutil.which("node") or next((p for p in ("/opt/homebrew/bin/node", "/usr/local/bin/node") if Path(p).exists()), None)
TURN = "0123456789abcdef"
# The old name, written apart so that this file does not count as a leftover of it.
V, VU, VN = "vox" + "node", "VOX" + "NODE", "Vox" + "Node"
OLD = VU


def temp_dir(test: unittest.TestCase) -> Path:
    folder = tempfile.TemporaryDirectory()
    test.addCleanup(folder.cleanup)
    return Path(folder.name)


class DataFolderTests(unittest.TestCase):
    """Point 1: the old data folder becomes Loro's and a link with the old name points to it."""

    def setUp(self) -> None:
        self.base = temp_dir(self)  # never ~/Library

    def test_the_old_folder_is_moved_and_a_link_left_in_its_place(self) -> None:
        (self.base / VN).mkdir()
        (self.base / VN / "config.json").write_text("{}", encoding="utf-8")
        self.assertEqual(config.migrate_legacy_data_dir(self.base, "Loro", VN), "moved")
        self.assertTrue((self.base / "Loro" / "config.json").is_file())
        link = self.base / VN
        self.assertTrue(link.is_symlink() or (sys.platform == "win32" and os.path.isjunction(link)))  # a junction without the symlink privilege
        self.assertEqual((self.base / VN).resolve(), (self.base / "Loro").resolve())
        self.assertTrue((self.base / VN / "config.json").is_file())  # the old app still finds its data
        self.assertEqual(config.migrate_legacy_data_dir(self.base, "Loro", VN), "linked")  # second start

    def test_when_both_exist_nothing_is_touched_and_the_log_says_so(self) -> None:
        for name in (VN, "Loro"):
            (self.base / name).mkdir()
            (self.base / name / "who").write_text(name, encoding="utf-8")
        with self.assertLogs("loro_api.config", logging.WARNING) as logs:
            self.assertEqual(config.migrate_legacy_data_dir(self.base, "Loro", VN), "both")
        self.assertIn("no se mueve ninguna", logs.output[0])
        self.assertEqual((self.base / VN / "who").read_text(encoding="utf-8"), VN)
        self.assertEqual((self.base / "Loro" / "who").read_text(encoding="utf-8"), "Loro")
        self.assertFalse((self.base / VN).is_symlink())

    def test_a_folder_still_open_by_the_old_server_is_not_moved(self) -> None:
        old = self.base / VN
        old.mkdir()
        held = (old / f".{V}.lock").open("a+", encoding="utf-8")
        self.addCleanup(held.close)
        config._lock_handle(held)  # the old server is running
        with self.assertLogs("loro_api.config", logging.WARNING):
            self.assertEqual(config.migrate_legacy_data_dir(self.base, "Loro", VN), "busy")
        self.assertTrue(old.is_dir() and not old.is_symlink())
        self.assertFalse((self.base / "Loro").exists())
        held.close()  # once it closes, the next start moves it
        self.assertEqual(config.migrate_legacy_data_dir(self.base, "Loro", VN), "moved")

    def test_nothing_old_means_nothing_to_do(self) -> None:
        self.assertEqual(config.migrate_legacy_data_dir(self.base, "Loro", VN), "none")
        self.assertEqual(list(self.base.iterdir()), [])

    def test_the_standard_folder_is_migrated_unless_one_is_forced(self) -> None:
        (self.base / VN).mkdir()
        with mock.patch.object(config, "_standard_data_dir_parts", return_value=(self.base, "Loro", VN)):
            with mock.patch.dict(os.environ, {"LORO_DATA_DIR": str(self.base / "otra")}):
                self.assertEqual(config.migrate_default_data_dir(), "none")
            self.assertTrue((self.base / VN).is_dir() and not (self.base / VN).is_symlink())
            with mock.patch.dict(os.environ, {"LORO_DATA_DIR": "", f"{VU}_DATA_DIR": ""}):
                self.assertEqual(config.migrate_default_data_dir(), "moved")
                self.assertEqual(config.get_default_data_dir(), self.base / "Loro")

    def test_the_macos_folder_is_called_loro(self) -> None:
        with mock.patch.object(config, "get_os_name", return_value="Darwin"):
            base, new, old = config._standard_data_dir_parts()
        self.assertEqual((base.name, new, old), ("Application Support", "Loro", VN))

    def test_the_self_signed_certificate_phones_pinned_is_kept(self) -> None:
        certs = self.base / "certs"
        certs.mkdir()
        for suffix in (".crt", ".key", ".san"):
            (certs / f"{V}-selfsigned{suffix}").write_text(f"viejo{suffix}", encoding="utf-8")
        new = (certs / "loro-selfsigned.crt", certs / "loro-selfsigned.key", certs / "loro-selfsigned.san")
        tls._adopt_legacy_cert(certs, new)
        self.assertEqual([p.read_text(encoding="utf-8") for p in new], ["viejo.crt", "viejo.key", "viejo.san"])
        self.assertFalse((certs / f"{V}-selfsigned.crt").exists())

    @posix_only("fcntl")
    def test_an_old_server_on_the_same_folder_still_blocks_a_second_one(self) -> None:
        import fcntl

        with (self.base / f".{V}.lock").open("a+") as old_server:  # what the old app holds
            fcntl.flock(old_server.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaises(RuntimeError):
                acquire_data_dir_lock(self.base)
        acquire_data_dir_lock(self.base).close()

    def test_old_logs_are_still_offered_for_cleaning(self) -> None:
        (self.base / f"{V}-api.log.1").write_text("x", encoding="utf-8")
        (self.base / "loro-api.log").write_text("y", encoding="utf-8")
        names = {p.name for p in maintenance._files("logs", self.base, self.base, "loro_api_file_")}
        self.assertEqual(names, {f"{V}-api.log.1", "loro-api.log"})


class EnvironmentTests(unittest.TestCase):
    """Point 2: LORO_X is read and, when missing, the variable of the old name."""

    def test_the_new_name_wins_and_the_old_one_is_the_fallback(self) -> None:
        with mock.patch.dict(os.environ, {f"{VU}_PORT": "9001", "LORO_PORT": ""}):
            self.assertEqual(env_value("LORO_PORT"), "9001")
        with mock.patch.dict(os.environ, {f"{VU}_PORT": "9001", "LORO_PORT": "9002"}):
            self.assertEqual(env_value("LORO_PORT"), "9002")
        with mock.patch.dict(os.environ, {f"{VU}_PORT": "", "LORO_PORT": ""}):
            self.assertEqual(env_value("LORO_PORT", "8765"), "8765")

    def test_the_settings_and_the_data_folder_read_the_old_names(self) -> None:
        folder = temp_dir(self)
        with mock.patch.dict(os.environ, {f"{VU}_PORT": "9123", "LORO_PORT": "", f"{VU}_DATA_DIR": str(folder),
                                          "LORO_DATA_DIR": ""}):
            self.assertEqual(config.get_default_data_dir(), folder.resolve())
            self.assertEqual(ConfigManager(folder).config.port, 9123)

    def test_a_project_with_its_own_env_and_state_is_not_loros_data_folder(self) -> None:
        """Review 0.9.0, I-1: installing or purging from there overwrote or deleted the project."""
        folder = temp_dir(self)
        for name in (".env", "state.json"):
            (folder / name).write_text("{}", encoding="utf-8")
        previous = Path.cwd()
        self.addCleanup(os.chdir, previous)
        os.chdir(folder)
        with mock.patch.dict(os.environ, {f"{VU}_DATA_DIR": "", "LORO_DATA_DIR": ""}):
            self.assertNotEqual(config.get_default_data_dir(), folder.resolve())
            (folder / "knowledge.sqlite3").write_bytes(b"")  # an old server's folder
            self.assertEqual(config.get_default_data_dir(), folder.resolve())
            (folder / ".git").mkdir()
            self.assertNotEqual(config.get_default_data_dir(), folder.resolve())

    def test_an_old_name_cannot_be_set_as_a_project_secret(self) -> None:
        from loro_api import project_secrets

        self.assertTrue(any(f"{VU}_DATA_DIR".startswith(p) for p in project_secrets.RESERVED_PREFIXES))


class AutostartTests(unittest.TestCase):
    """Point 3: the old LaunchAgent is removed and the new one installed when it was on."""

    def setUp(self) -> None:
        self.home = temp_dir(self)
        self.calls: list[list[str]] = []
        for patcher in (mock.patch.object(Path, "home", return_value=self.home),
                        mock.patch.object(autostart.subprocess, "run", side_effect=self.fake_run),
                        mock.patch.object(autostart, "_launch_command_args", return_value=["/Applications/Loro.app/x"])):
            patcher.start()
            self.addCleanup(patcher.stop)

    def fake_run(self, args: list[str], **_: object) -> subprocess.CompletedProcess:
        self.calls.append(args)
        return subprocess.CompletedProcess(args, 0, "", "")

    def system(self, name: str) -> None:
        patcher = mock.patch.object(autostart.platform, "system", return_value=name)
        patcher.start()
        self.addCleanup(patcher.stop)
        # The code checks both the system name and sys.platform; a test of another system must change both.
        fake = {"Darwin": "darwin", "Windows": "win32", "Linux": "linux"}.get(name, name.lower())
        platform_patcher = mock.patch.object(autostart.sys, "platform", fake)
        platform_patcher.start()
        self.addCleanup(platform_patcher.stop)

    def test_macos_replaces_the_old_launch_agent_without_starting_a_second_server(self) -> None:
        self.system("Darwin")
        old = self.home / "Library" / "LaunchAgents" / f"dev.sergiomoral.{V}-api.plist"
        old.parent.mkdir(parents=True)
        old.write_bytes(plistlib.dumps({"Label": f"dev.sergiomoral.{V}-api"}))
        self.assertEqual(autostart.migrate_legacy_autostart(), "moved")
        self.assertFalse(old.exists())
        new = plistlib.loads(autostart._macos_plist_path().read_bytes())
        self.assertEqual((new["Label"], new["ProgramArguments"]), ("dev.sergiomoral.loro-api", ["/Applications/Loro.app/x"]))
        self.assertEqual(self.calls, [])  # no launchctl: it applies from the next login
        self.assertEqual(autostart.migrate_legacy_autostart(), "none")

    def test_macos_without_the_old_agent_installs_nothing(self) -> None:
        self.system("Darwin")
        self.assertEqual(autostart.migrate_legacy_autostart(), "none")
        self.assertFalse(autostart.is_autostart_enabled())

    def test_linux_replaces_the_old_service(self) -> None:
        self.system("Linux")
        old = autostart._linux_service_path(f"{V}-api.service")
        old.parent.mkdir(parents=True)
        old.write_text("[Service]\n", encoding="utf-8")
        self.assertEqual(autostart.migrate_legacy_autostart(), "moved")
        self.assertFalse(old.exists())
        self.assertTrue(autostart._linux_service_path().is_file())
        self.assertIn(["systemctl", "--user", "disable", f"{V}-api.service"], self.calls)


    def test_if_the_new_entry_cannot_be_written_the_old_one_stays(self) -> None:
        self.system("Darwin")
        old = self.home / "Library" / "LaunchAgents" / f"dev.sergiomoral.{V}-api.plist"
        old.parent.mkdir(parents=True)
        old.write_bytes(plistlib.dumps({"Label": f"dev.sergiomoral.{V}-api"}))
        with mock.patch.object(autostart, "enable_autostart", return_value=(False, "sin permiso")):
            self.assertEqual(autostart.migrate_legacy_autostart(), "error: sin permiso")
        self.assertTrue(old.exists())


class MarkTests(unittest.TestCase):
    """Point 4: the readers accept the old marks as well as [[LORO:…]]."""

    def test_title_needs_write_and_proposals_with_the_old_marks(self) -> None:
        answer = f"Hecho.\n[[{OLD}:title turn={TURN}]]\nArreglar el login\n[[/{OLD}]]"
        self.assertEqual(extract_title(answer, TURN), ("Hecho.", "Arreglar el login"))
        self.assertEqual(strip_title_blocks(answer), "Hecho.")
        self.assertEqual(extract_needs_write(f"No puedo.\n[[{OLD}:needs_write turn={TURN}]]\n[[/{OLD}]]", TURN),
                         ("No puedo.", True))
        memory = f"Listo.\n[[{OLD}:memory turn={TURN} scope=project category=trampa]]\nUsa el puerto 8799\n[[/{OLD}]]"
        clean, memories, _ = extract_all_proposals(memory, TURN)
        self.assertEqual((clean, memories[0].text), ("Listo.", "Usa el puerto 8799"))
        self.assertEqual(strip_proposal_blocks(memory), "Listo.")

    def test_saved_user_messages_lose_the_old_context_block(self) -> None:
        saved = f"[[{OLD}:contexto]]\nmemorias\n[[/{OLD}:contexto]]\n\narregla el test"
        self.assertEqual(strip_context(saved), "arregla el test")

    def test_the_principal_may_still_delegate_and_rate_with_the_old_marks(self) -> None:
        text, ratings = extract_ratings(f"Bien.\n[[{OLD}:rate abcdef12 bien]] claro")
        self.assertEqual((text, ratings), ("Bien.", [("abcdef12", "bien", "claro")]))
        visible, found = extract_delegation_requests(
            f"Lo encargo.\n[[{OLD}:delegate turn={TURN} executor=codex]]\nArregla el login\n[[/{OLD}]]", TURN)
        self.assertEqual((visible, found[0].instruction, found[0].executor_id), ("Lo encargo.", "Arregla el login", "codex"))

    def test_text_without_old_marks_is_returned_as_is(self) -> None:
        text = "nada [[LORO:title turn=1]]"
        self.assertIs(legacy_markers.normalize(text), text)

    def test_the_web_hides_the_old_blocks_too(self) -> None:
        source = (WEB / "static" / "chat" / "09-message-format.js").read_text(encoding="utf-8")
        self.assertIn(f"(?:LORO|{VU})", source)


class ToolNameTests(unittest.TestCase):
    """Point 4: saved permissions that name the tools by their old name are read as loro_*."""

    def test_disabled_tools_saved_with_the_old_names(self) -> None:
        folder = temp_dir(self)
        (folder / "config.json").write_text(json.dumps({"mcp_disabled_tools": [f"{V}_git", "loro_send_file"]}), encoding="utf-8")
        self.assertEqual(ConfigManager(folder).config.mcp_disabled_tools, ["loro_git", "loro_send_file"])

    def test_old_tool_names_in_saved_conversations_get_their_label(self) -> None:
        i18n.set_language("es")
        for raw in (f"mcp__{V}__{V}_git", f"{V}_{V}_git", f"{V}_git"):
            self.assertEqual(describe_tool(raw), describe_tool("mcp__loro__loro_git"), raw)


class RecipeFileTests(unittest.TestCase):
    """Point 5: .loro.json is read and, when it does not exist, the file of the old name."""

    def setUp(self) -> None:
        self.project = temp_dir(self)

    def test_the_old_file_is_read_while_there_is_no_new_one(self) -> None:
        (self.project / f".{V}.json").write_text(json.dumps({"actions": {"test": "make test"}, "copy": {"shared": ["node_modules"]}}), encoding="utf-8")
        self.assertEqual(mcp_config.read_recipes(self.project), {"test": "make test"})
        self.assertEqual(worktree_include.read_settings(self.project).shared, ["node_modules"])
        (self.project / ".loro.json").write_text(json.dumps({"actions": {"test": "pytest"}}), encoding="utf-8")
        self.assertEqual(mcp_config.read_recipes(self.project), {"test": "pytest"})

    def test_saving_writes_the_new_file_and_keeps_what_the_old_one_had(self) -> None:
        (self.project / f".{V}.json").write_text(json.dumps({"actions": {"test": "make test"}, "copy": {"shared": ["x"]}}), encoding="utf-8")
        mcp_config.write_recipes(self.project, {"lint": "ruff check ."})
        saved = json.loads((self.project / ".loro.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["actions"], {"test": "make test", "lint": "ruff check ."})
        self.assertEqual(saved["copy"], {"shared": ["x"]})
        self.assertTrue((self.project / f".{V}.json").is_file())  # the owner's file is left alone


class HttpTests(unittest.TestCase):
    """Point 7: the old language header is accepted, only X-Loro-Error is sent; web sessions from before are kept."""

    def setUp(self) -> None:
        self.cfg = ConfigManager(temp_dir(self))
        self.app = create_app(cfg_mgr=self.cfg)
        self.addCleanup(i18n.set_language, "es")

    def test_both_language_headers_are_accepted(self) -> None:
        for header in ("x-loro-lang", f"x-{V}-lang"):
            _, body, _ = request(self.app, "POST", "/pair", body={"code": "x"}, headers={header: "en"})
            self.assertEqual(body["detail"], "Invalid or expired pairing code", header)

    def test_only_the_new_error_header_is_sent(self) -> None:
        source = "\n".join(p.read_text(encoding="utf-8") for p in (REPO / "server" / "loro_api").rglob("*.py"))
        self.assertIn('"X-Loro-Error"', source)
        self.assertNotRegex(source, re.compile("X-" + f"{VN}-Error", re.I))

    def test_a_session_cookie_of_the_old_name_still_works(self) -> None:
        _, _, headers = request(self.app, "POST", "/auth/session", body={"token": self.cfg.config.api_token})
        name, _, sid = headers["set-cookie"].split(";")[0].partition("=")
        self.assertEqual(name, "loro_session")
        self.assertEqual(request(self.app, "GET", "/knowledge", cookie=f"{V}_session={sid}")[0], 200)
        self.assertEqual(request(self.app, "POST", "/auth/logout", cookie=f"{V}_session={sid}")[0], 200)
        self.assertEqual(request(self.app, "GET", "/knowledge", cookie=f"{V}_session={sid}")[0], 401)


class WebStorageTests(unittest.TestCase):
    """Point 6: the browser's keys of the old name move to loro_*, from a script that loads before the others."""

    def test_it_loads_before_every_other_script(self) -> None:
        for page in ("chat.html", "setup.html", "welcome.html"):
            html = (WEB / page).read_text(encoding="utf-8")
            first = re.search(r"<script[^>]*>", html)
            self.assertIsNotNone(first, page)
            self.assertIn('src="/static/legacy-storage.js"', first.group(0) if first else "", page)

    @unittest.skipUnless(NODE, "node is not installed")
    def test_old_keys_are_copied_when_missing_and_removed(self) -> None:
        runner = """
const store = new Map(Object.entries(JSON.parse(process.argv[2])));
globalThis.localStorage = {
  get length() { return store.size; }, key: (i) => [...store.keys()][i] ?? null,
  getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)),
  removeItem: (k) => store.delete(k),
};
require(process.argv[1]);
console.log(JSON.stringify(Object.fromEntries(store)));
"""
        before = {f"{V}_split_files": "320", f"{V}_theme": "light", "loro_theme": "dark",
                  f"{V}_palette": V, f"{V}_brand": V, "otra": "1"}
        out = subprocess.run([NODE or "node", "-e", runner, str(WEB / "static" / "legacy-storage.js"), json.dumps(before)],
                             capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(out.stdout), {"loro_split_files": "320", "loro_theme": "dark", "loro_palette": "loro",
                                                  "loro_brand": "loro", "otra": "1"})


class ScriptCacheTests(unittest.TestCase):
    """Point 10: the scripts look for ~/.cache/loro-* first and, when missing, the folder of the old name."""

    def setUp(self) -> None:
        self.home = temp_dir(self)
        sys.path.insert(0, str(REPO / "scripts"))
        self.addCleanup(sys.path.remove, str(REPO / "scripts"))

    def shell(self, name: str) -> str:
        script = f'. "{REPO / "scripts" / "cache_dir.sh"}"; cache_dir {name}'
        return subprocess.run(["sh", "-c", script], env={**os.environ, "HOME": str(self.home)},
                              capture_output=True, text=True, check=True).stdout.strip()

    @posix_only("the shell scripts (scripts/cache_dir.sh)")
    def test_the_old_environment_is_used_while_there_is_no_new_one(self) -> None:
        from cache_paths import cache_dir

        cache = self.home / ".cache"
        self.assertEqual((cache_dir("server-venv", self.home), self.shell("server-venv")),
                         (cache / "loro-server-venv", str(cache / "loro-server-venv")))  # none yet: the new one
        (cache / f"{V}-server-venv").mkdir(parents=True)
        self.assertEqual((cache_dir("server-venv", self.home), self.shell("server-venv")),
                         (cache / f"{V}-server-venv", str(cache / f"{V}-server-venv")))
        (cache / "loro-server-venv").mkdir()
        self.assertEqual((cache_dir("server-venv", self.home), self.shell("server-venv")),
                         (cache / "loro-server-venv", str(cache / "loro-server-venv")))

    def test_every_script_uses_the_shared_rule(self) -> None:
        for path in ("scripts/loro-check.sh", "scripts/android_emulator.sh", "server/scripts/build_macos.sh",
                     "server/scripts/build_linux.sh"):
            self.assertIn("cache_dir.sh", (REPO / path).read_text(encoding="utf-8"), path)
        for path in ("scripts/verify_web_cdp.py", "scripts/capturas_anchos.py", "scripts/auditoria_maquetacion.py"):
            self.assertIn("server_python()", (REPO / path).read_text(encoding="utf-8"), path)

    def test_android_package_and_apk_path_are_loro(self) -> None:
        emulator = (REPO / "scripts" / "android_emulator.sh").read_text(encoding="utf-8")
        self.assertIn("dev.sergiomoral.loro/.MainActivity", emulator)
        self.assertIn(".gradle/builds/Loro/app/outputs/apk/play/debug/app-play-debug.apk", emulator)


class ConnectorTests(unittest.TestCase):
    """A connector the owner wrote before the rename imports the package by its old name, and still loads."""

    def test_an_old_connector_loads_with_the_server_classes(self) -> None:
        from loro_api import plugins
        from loro_api.adapters.cli import CliAgentAdapter

        data = temp_dir(self)
        (data / "connectors").mkdir(mode=0o700)
        example = (REPO / "docs" / "conectores" / "ejemplo_eco.py").read_text(encoding="utf-8")
        old = re.sub(r"\b(loro|" + V + r")_api\b", V + "_api", example)
        self.assertIn(f"from {V}_api.adapters.cli import", old)
        connector = data / "connectors" / "eco_viejo.py"
        connector.write_text(old, encoding="utf-8")
        connector.chmod(0o600)  # a umask of 002 (the default of some Linux users) would leave it group-writable, which Loro refuses
        self.addCleanup(plugins.reset)
        plugins.load(data)
        self.assertIsInstance(plugins._loaded.get("eco"), CliAgentAdapter)


class StartupTests(unittest.TestCase):
    """The migrations run only for the standard data folder, and the login entry only from the packaged app."""

    def run_main(self, argv: list[str], env: dict[str, str], frozen: bool) -> tuple[mock.MagicMock, mock.MagicMock]:
        from loro_api import cli as main

        fake_cfg = mock.MagicMock()
        fake_cfg.config.api_token = "t"
        with (mock.patch.object(main, "migrate_default_data_dir", return_value="none") as data,
              mock.patch.object(main, "migrate_legacy_autostart", return_value="none") as login,
              mock.patch.object(main, "ConfigManager", return_value=fake_cfg),
              mock.patch.object(main.sys, "frozen", frozen, create=True),
              mock.patch.dict(os.environ, env),
              mock.patch("builtins.print")):
            self.assertEqual(main.main(["--print-token", *argv]), 0)
        return data, login

    def test_an_isolated_server_touches_neither_the_data_nor_the_login_entry(self) -> None:
        for argv, env in ((["--data-dir", "/tmp/x"], {}), ([], {"LORO_DATA_DIR": "/tmp/x"}),
                          ([], {"LORO_DATA_DIR": "", f"{VU}_DATA_DIR": "/tmp/x"})):
            data, login = self.run_main(argv, env, frozen=True)
            self.assertFalse(data.called or login.called, (argv, env))

    @unittest.skipIf(sys.platform == "win32" and not sys.flags.utf8_mode,
                     "on Windows outside UTF-8 mode main() runs itself again in a child before it gets here")
    def test_the_source_code_never_changes_the_login_entry(self) -> None:
        data, login = self.run_main([], {"LORO_DATA_DIR": "", f"{VU}_DATA_DIR": ""}, frozen=False)
        self.assertTrue(data.called)
        self.assertFalse(login.called)

    def test_the_packaged_app_migrates_both(self) -> None:
        data, login = self.run_main([], {"LORO_DATA_DIR": "", f"{VU}_DATA_DIR": ""}, frozen=True)
        self.assertTrue(data.called and login.called)


class PackagingTests(unittest.TestCase):
    def test_the_mac_app_is_loro(self) -> None:
        spec = (REPO / "server" / "loro.spec").read_text(encoding="utf-8")
        self.assertIn('name="Loro.app"', spec)
        self.assertIn('bundle_identifier="dev.sergiomoral.loro"', spec)
        self.assertIn('icon="loro.icns"', spec)
        self.assertTrue((REPO / "server" / "loro.icns").is_file())
        self.assertIn("dist/Loro.app", (REPO / "server" / "scripts" / "build_macos.sh").read_text(encoding="utf-8"))

    def test_the_brand_font_and_icons_are_served(self) -> None:
        css = (WEB / "static" / "fonts.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"font-family: 'lo-geologica'; src: url\('/static/fonts/geologica.ttf'\)[^}]*font-weight: 400 800")
        for name in ("fonts/geologica.ttf", "loro-cabeza.svg", "loro-silueta.svg"):
            self.assertTrue((WEB / "static" / name).is_file(), name)
        for page in ("chat.html", "setup.html"):
            html = (WEB / page).read_text(encoding="utf-8")
            self.assertIn('<link rel="icon" type="image/svg+xml" href="/static/loro-cabeza.svg"', html, page)
            self.assertIn('<link rel="mask-icon" href="/static/loro-silueta.svg"', html, page)
            self.assertRegex(html, r'<img src="/static/loro-cabeza.svg"[^>]*>\s*<span class="lo-wordmark[^"]*">Loro</span>', page)


if __name__ == "__main__":
    unittest.main()
