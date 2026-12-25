"""Searching a whole project, and creating a folder for a new one (COD-04)."""

import subprocess
import tempfile
import unittest
from pathlib import Path

from asgi_client import request
from posix_only import needs_symlinks

from loro_api import workspace
from loro_api.config import ConfigManager
from loro_api.server import create_app


def paths(result: dict) -> list[str]:
    return sorted(f"{m['path']}:{m['line']}" for m in result["matches"])


@needs_symlinks()
class SearchTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        (self.root / "src").mkdir()
        (self.root / "src" / "cola.py").write_text("uno\nLa Cola persistente\n", encoding="utf-8")
        (self.root / "nota.md").write_text("sin nada\n", encoding="utf-8")
        (self.root / "binario.bin").write_bytes(b"cola\0cola")
        (self.root / "node_modules").mkdir()
        (self.root / "node_modules" / "cola.js").write_text("cola\n", encoding="utf-8")
        outside = folder.name + "-fuera"
        self.addCleanup(lambda: Path(outside).unlink(missing_ok=True))
        Path(outside).write_text("cola secreta\n", encoding="utf-8")
        (self.root / "enlace").symlink_to(outside)

    def test_names_and_text_with_and_without_git(self) -> None:
        self.assertEqual(paths(workspace.search(self.root, "cola", False)), ["src/cola.py:0"])
        self.assertEqual(paths(workspace.search(self.root, "cola", True)), ["src/cola.py:2"])
        subprocess.run(["git", "-C", str(self.root), "init", "-q"], check=True)
        (self.root / ".gitignore").write_text("node_modules/\n", encoding="utf-8")
        self.assertEqual(paths(workspace.search(self.root, "cola", True)), ["src/cola.py:2"])
        self.assertEqual(workspace.search(self.root, "c", True)["matches"], [])

    def test_the_list_is_bounded_and_says_so(self) -> None:
        (self.root / "muchas.txt").write_text("repetida\n" * 5, encoding="utf-8")
        for index in range(workspace.SEARCH_LIMIT + 5):
            (self.root / f"repetida-{index}.txt").write_text("x", encoding="utf-8")
        result = workspace.search(self.root, "repetida", False)
        self.assertEqual((len(result["matches"]), result["truncated"]), (workspace.SEARCH_LIMIT, True))

    def test_a_new_folder_with_git_and_the_names_that_are_refused(self) -> None:
        made = Path(workspace.create_folder(self.root, "proyecto nuevo", True))
        self.assertTrue((made / ".git").is_dir())
        for name in ("", ".oculto", "a/b", "..", "x" * 100):
            with self.assertRaises(ValueError, msg=name):
                workspace.create_folder(self.root, name, False)
        with self.assertRaises(FileExistsError):
            workspace.create_folder(self.root, "proyecto nuevo", False)

    def test_only_opened_projects_can_be_searched(self) -> None:
        with tempfile.TemporaryDirectory() as data:
            cfg = ConfigManager(Path(data))
            cfg.config.projects_dirs = []  # the temp folder can sit inside the real home (Windows), a projects folder by default
            cfg.config.default_workdir = data
            app = create_app(cfg_mgr=cfg)
            url = f"/workspace/search?project={self.root}&q=cola"
            self.assertEqual(request(app, "GET", url, token=cfg.config.api_token)[0], 403)


if __name__ == "__main__":
    unittest.main()
