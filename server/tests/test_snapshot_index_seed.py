"""FSG-11: la foto de un turno parte del índice real, y da el mismo árbol que partiendo de HEAD."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from loro_api import turn_changes


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout


class SnapshotTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "config", "user.email", "t@example.com")
        git(self.root, "config", "user.name", "t")
        for name in ("a.txt", "b.txt", "c.txt"):
            (self.root / name).write_text(name, encoding="utf-8")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "base")

    def messy(self) -> None:
        (self.root / "a.txt").write_text("cambiado", encoding="utf-8")           # modified
        (self.root / "b.txt").unlink()                          # deleted
        (self.root / "nuevo.txt").write_text("nuevo", encoding="utf-8")           # untracked
        (self.root / "c.txt").write_text("staged", encoding="utf-8")
        git(self.root, "add", "c.txt")                          # staged
        (self.root / "c.txt").write_text("staged y luego otro", encoding="utf-8")  # and changed again

    def test_both_ways_give_the_same_tree(self) -> None:
        self.messy()
        seeded = turn_changes.snapshot(self.root)
        with mock.patch.object(turn_changes, "_seed_from_real_index", return_value=False):
            from_head = turn_changes.snapshot(self.root)
        self.assertIsNotNone(seeded)
        self.assertEqual(seeded, from_head)

    def test_the_real_index_is_not_touched(self) -> None:
        self.messy()
        before = git(self.root, "status", "--porcelain")
        turn_changes.snapshot(self.root)
        self.assertEqual(git(self.root, "status", "--porcelain"), before)

    def test_a_repository_without_commits_still_works(self) -> None:
        empty = self.root / "vacio"
        empty.mkdir()
        git(empty, "init", "-q")
        (empty / "x.txt").write_text("x", encoding="utf-8")
        self.assertIsNotNone(turn_changes.snapshot(empty))


if __name__ == "__main__":
    unittest.main()
