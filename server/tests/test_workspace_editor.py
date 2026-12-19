"""What the editor needs from the server: revisions, Git marks and opening on the computer (COD-05, 12, 13)."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from loro_api import workspace


class WorkspaceEditorTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = Path(folder.name).resolve()
        self.root = self.repo / "app"
        (self.root / "src").mkdir(parents=True)
        (self.root / "src" / "a.py").write_text("uno\n", encoding="utf-8")
        (self.repo / "fuera.txt").write_text("x\n", encoding="utf-8")

    def git(self, *args: str) -> None:
        subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                       check=True, capture_output=True)

    def test_the_revision_changes_with_the_file_and_says_when_it_is_gone(self) -> None:
        path = self.root / "src" / "a.py"
        first = workspace.revision_of(path)
        self.assertEqual(first["revision"], workspace.read_text(path)["revision"])
        path.write_text("dos\n", encoding="utf-8")
        self.assertNotEqual(workspace.revision_of(path)["revision"], first["revision"])
        path.unlink()
        self.assertTrue(workspace.revision_of(path)["missing"])

    def test_git_marks_are_relative_to_a_project_inside_the_repository(self) -> None:
        self.assertEqual(workspace.git_marks(self.root), {})
        self.git("init", "-q")
        self.git("add", ".")
        self.git("commit", "-qm", "x")
        (self.root / "src" / "a.py").write_text("dos\n", encoding="utf-8")
        (self.root / "nuevo.txt").write_text("n\n", encoding="utf-8")
        (self.repo / "fuera.txt").write_text("y\n", encoding="utf-8")
        self.assertEqual(workspace.git_marks(self.root),
                         {"src": "modified", "src/a.py": "modified", "nuevo.txt": "new"})

    def test_opening_on_the_computer_never_runs_the_file(self) -> None:
        script = self.root / "malo.command"
        script.write_text("echo\n", encoding="utf-8")
        with mock.patch("loro_api.workspace.sys.platform", "darwin"), \
                mock.patch("loro_api.workspace.subprocess.Popen") as launched:
            workspace.open_on_computer(script, "edit")
            workspace.open_on_computer(script, "reveal")
        self.assertEqual([call.args[0][1] for call in launched.call_args_list], ["-t", "-R"])


if __name__ == "__main__":
    unittest.main()
