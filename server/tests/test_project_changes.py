import subprocess
import tempfile
import unittest
from pathlib import Path

from loro_api import diffstat, project_changes


class ProjectChangesTests(unittest.TestCase):
    def test_numstat_counts_files_lines_and_binaries(self) -> None:
        self.assertEqual(project_changes.parse_numstat("3\t1\ta.py\n-\t-\timg.png\n10\t0\tb.py\n"), (3, 13, 1))
        self.assertEqual(project_changes.parse_numstat(""), (0, 0, 0))

    def test_a_folder_that_is_not_a_repository_has_no_summary(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            self.assertIsNone(project_changes.compute(folder))

    def test_branch_changes_and_new_files_are_counted(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            def git(*args: str) -> None:
                subprocess.run(["git", "-C", folder, "-c", "user.name=t", "-c", "user.email=t@t", *args],
                               check=True, capture_output=True)
            git("init", "-b", "work")
            Path(folder, "a.txt").write_text("one\ntwo\n", encoding="utf-8")
            git("add", "a.txt")
            git("commit", "-m", "first")
            Path(folder, "a.txt").write_text("one\nthree\nfour\n", encoding="utf-8")
            Path(folder, "new.txt").write_text("x\n", encoding="utf-8")
            found = project_changes.compute(folder)
            self.assertEqual(found, {"branch": "work", "files": 2, "additions": 3, "deletions": 1})

    def test_chip_and_panel_count_the_same_for_modified_and_untracked_files(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            def git(*args: str) -> str:
                return subprocess.run(["git", "-C", folder, "-c", "user.name=t", "-c", "user.email=t@t", *args],
                                      check=True, capture_output=True, text=True).stdout
            git("init", "-b", "main")
            Path(folder, "a.txt").write_text("one\ntwo\n", encoding="utf-8")
            git("add", "a.txt")
            git("commit", "-m", "first")
            Path(folder, "a.txt").write_text("one\nthree\nfour\n", encoding="utf-8")       # modified: +2 -1
            Path(folder, "new.txt").write_text("x\ny\n", encoding="utf-8")                  # untracked text: +2
            Path(folder, "img.bin").write_bytes(b"\0\1\2")                # untracked binary: a file, no lines
            chip = project_changes.compute(folder)
            # The Repository panel: `git diff HEAD` lines plus the untracked files measured by diffstat.
            numstat = git("diff", "HEAD", "--numstat")
            tracked_files, tracked_added, tracked_removed = project_changes.parse_numstat(numstat)
            status = git("status", "--porcelain=v1", "-z", "--untracked-files=all")
            untracked = [{"path": entry[3:], "untracked": True} for entry in status.split("\0") if entry.startswith("?? ")]
            measured = diffstat.count_untracked(untracked, folder)
            panel_added = tracked_added + sum(item.get("additions", 0) for item in measured)
            self.assertEqual(chip, {"branch": "main", "files": 3, "additions": 4, "deletions": 1})
            assert chip is not None
            self.assertEqual((chip["files"], chip["additions"], chip["deletions"]),
                             (tracked_files + len(untracked), panel_added, tracked_removed))


if __name__ == "__main__":
    unittest.main()

    def test_forget_makes_the_next_read_fresh(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            def git(*args: str) -> None:
                subprocess.run(["git", "-C", folder, "-c", "user.name=t", "-c", "user.email=t@t", *args],
                               check=True, capture_output=True)
            git("init", "-b", "work")
            Path(folder, "a.txt").write_text("one\n", encoding="utf-8")
            git("add", "a.txt")
            git("commit", "-m", "first")
            project_changes.forget()
            self.assertEqual(project_changes.of(folder)["files"], 0)  # nothing changed yet
            Path(folder, "b.txt").write_text("x\n", encoding="utf-8")
            self.assertEqual(project_changes.of(folder)["files"], 0)  # still the cached figure
            project_changes.forget()  # a turn ended
            self.assertEqual(project_changes.of(folder)["files"], 1)
