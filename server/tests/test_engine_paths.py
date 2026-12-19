"""An agent installed where the server's own PATH does not look is still found."""

from __future__ import annotations

import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from loro_api import engine_paths


class FindProgramTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def make(self, folder: Path, name: str) -> Path:
        folder.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":  # what makes a file a program there is its extension (PATHEXT)
            program = folder / f"{name}.CMD"  # the spelling PATHEXT gives back
            program.write_text("@exit /b 0\r\n", encoding="utf-8")
            return program
        program = folder / name
        program.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        program.chmod(program.stat().st_mode | stat.S_IEXEC)
        return program

    def test_a_program_outside_the_path_is_found_in_the_usual_folders(self) -> None:
        program = self.make(self.root / "npm-global", "codex-x")
        with mock.patch.dict(os.environ, {"PATH": "/usr/bin:/bin"}), \
                mock.patch.object(engine_paths, "extra_dirs", return_value=[program.parent]):
            self.assertEqual(engine_paths.find_program("codex-x"), str(program))

    def test_a_program_on_the_path_wins(self) -> None:
        on_path = self.make(self.root / "bin", "agy-x")
        elsewhere = self.make(self.root / "other", "agy-x")
        with mock.patch.dict(os.environ, {"PATH": str(on_path.parent)}), \
                mock.patch.object(engine_paths, "extra_dirs", return_value=[elsewhere.parent]):
            self.assertEqual(engine_paths.find_program("agy-x"), str(on_path))

    def test_a_missing_program_is_none(self) -> None:
        with mock.patch.dict(os.environ, {"PATH": "/usr/bin:/bin"}), mock.patch.object(engine_paths, "extra_dirs", return_value=[]):
            self.assertIsNone(engine_paths.find_program("no-such-agent-xyz"))

    def test_the_windows_folders_of_npm_and_winget_are_looked_at(self) -> None:
        appdata, local = self.root / "AppData" / "Roaming", self.root / "AppData" / "Local"
        (appdata / "npm").mkdir(parents=True)
        (local / "Microsoft" / "WinGet" / "Links").mkdir(parents=True)
        with mock.patch.object(engine_paths.platform, "system", return_value="Windows"), \
                mock.patch.dict(os.environ, {"APPDATA": str(appdata), "LOCALAPPDATA": str(local)}), \
                mock.patch.object(engine_paths, "_npm_global_dirs", return_value=[]), \
                mock.patch.object(Path, "home", return_value=self.root):
            folders = engine_paths.extra_dirs()
        self.assertIn(appdata / "npm", folders)
        self.assertIn(local / "Microsoft" / "WinGet" / "Links", folders)


class InstallCommandTests(unittest.TestCase):
    def test_each_system_gets_its_own_install_command(self) -> None:
        from loro_api.engine_setup import catalog_entry
        for system, codex, claude in (("Darwin", "brew install --cask codex", "curl -fsSL https://claude.ai/install.sh | bash"),
                                      ("Windows", "npm install -g @openai/codex", "irm https://claude.ai/install.ps1 | iex"),
                                      ("Linux", "npm install -g @openai/codex", "curl -fsSL https://claude.ai/install.sh | bash")):
            with mock.patch("loro_api.engine_setup.platform.system", return_value=system):
                self.assertEqual(catalog_entry("codex")["install"]["command"], codex, system)
                self.assertEqual(catalog_entry("claude")["install"]["command"], claude, system)
                self.assertNotIn("command_windows", catalog_entry("claude")["install"])

    def test_a_clean_windows_is_told_it_needs_node_for_codex_and_opencode(self) -> None:
        """A new Windows has no Node.js: the text says how to get it before the `npm` command (and says nothing of Homebrew)."""
        from loro_api.engine_setup import catalog_entry
        with mock.patch("loro_api.engine_setup.platform.system", return_value="Windows"):
            for engine_id in ("codex", "opencode"):
                explain = catalog_entry(engine_id)["install"]["explain"]
                self.assertIn("winget install -e --id OpenJS.NodeJS.LTS", explain, engine_id)
                self.assertNotIn("Homebrew", explain, engine_id)
                self.assertNotIn("explain_windows", catalog_entry(engine_id)["install"])
        with mock.patch("loro_api.engine_setup.platform.system", return_value="Linux"):
            self.assertNotIn("Homebrew", catalog_entry("codex")["install"]["explain"])
        with mock.patch("loro_api.engine_setup.platform.system", return_value="Darwin"):
            self.assertIn("Homebrew", catalog_entry("codex")["install"]["explain"])

    def test_windows_never_gets_a_shell_script_for_any_agent(self) -> None:
        """A Windows server shows PowerShell or npm commands for every agent, never `curl … | bash`."""
        from loro_api.engine_setup import CATALOG, catalog_entry
        expected = {"claude": "irm https://claude.ai/install.ps1 | iex", "agy": "irm https://antigravity.google/cli/install.ps1 | iex",
                    "codex": "npm install -g @openai/codex", "opencode": "npm install -g opencode-ai"}
        with mock.patch("loro_api.engine_setup.platform.system", return_value="Windows"):
            for engine_id in CATALOG:
                command = catalog_entry(engine_id)["install"]["command"]
                if engine_id in expected:
                    self.assertEqual(command, expected[engine_id], engine_id)
                self.assertNotIn("curl", command, engine_id)
                self.assertNotIn("| bash", command, engine_id)


if __name__ == "__main__":
    unittest.main()


class WidenPathTests(unittest.TestCase):
    """FAB84-05: a server started by launchd/systemd launches programs with the folders where their `node` lives."""

    def test_extra_dirs_are_appended_and_the_system_ones_keep_priority(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            brew = Path(tmp) / "brew-bin"
            brew.mkdir()
            with mock.patch.object(engine_paths, "extra_dirs", return_value=[brew]), \
                    mock.patch.dict(os.environ, {"PATH": "/usr/bin"}):
                engine_paths.widen_path()
                self.assertEqual(os.environ["PATH"], os.pathsep.join(["/usr/bin", str(brew)]))
                engine_paths.widen_path()  # twice changes nothing
                self.assertEqual(os.environ["PATH"].count(str(brew)), 1)

    def test_nvm_versions_sort_by_number(self) -> None:
        self.assertGreater(engine_paths._version_key("v22.11.0"), engine_paths._version_key("v9.11.2"))
