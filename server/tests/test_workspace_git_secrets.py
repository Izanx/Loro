"""FSG-09: el explorador no entrega .git/config ni las credenciales de git, ni a un dispositivo de solo lectura."""

import tempfile
import unittest
from pathlib import Path

from loro_api import workspace
from loro_api.workspace import WorkspaceForbidden, workspace_path


class GitSecretsTest(unittest.TestCase):
    def test_git_config_credentials_and_hooks_are_not_readable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / ".git" / "hooks").mkdir(parents=True)
            (root / ".git" / "config").write_text("[remote]\n url = https://u:tok@github.com/x/y\n", encoding="utf-8")
            (root / ".git" / "hooks" / "pre-commit").write_text("#!/bin/sh\n", encoding="utf-8")
            for rel in (".git/config", ".GIT/CONFIG", ".git/credentials", ".git/hooks/pre-commit", "sub/.git/config"):
                with self.assertRaises((WorkspaceForbidden, ValueError), msg=rel):
                    workspace_path(root, rel)

    def test_ordinary_files_and_the_git_folder_listing_still_work(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / ".git").mkdir()
            (root / "config").write_text("x", encoding="utf-8")
            (root / "src.config").write_text("x", encoding="utf-8")
            self.assertEqual(workspace_path(root, "config"), root / "config")
            self.assertEqual(workspace_path(root, ".git"), root / ".git")
            self.assertTrue(hasattr(workspace, "list_entries"))


if __name__ == "__main__":
    unittest.main()
