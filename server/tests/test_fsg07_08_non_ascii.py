"""FSG-07 and FSG-08: names with accents are found, and the diff of a project does not depend on the owner's Git config."""

import subprocess
import tempfile
import unittest
from pathlib import Path

from loro_api import diffstat, workspace


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


class NonAsciiTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "a@b.c")
        git(self.root, "config", "user.name", "t")
        (self.root / "canción.txt").write_text("uno\n", encoding="utf-8")
        (self.root / "plain.txt").write_text("x\n", encoding="utf-8")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "init")

    def test_search_by_name_finds_accented_files(self) -> None:
        found = [m["path"] for m in workspace.search(self.root, "canci", False)["matches"]]
        self.assertEqual(found, ["canción.txt"])

    def test_new_untracked_accented_file_is_found_too(self) -> None:
        (self.root / "Presentación.md").write_text("hola\n", encoding="utf-8")
        found = [m["path"] for m in workspace.search(self.root, "presentaci", False)["matches"]]
        self.assertEqual(found, ["Presentación.md"])

    def test_diffstat_decodes_quoted_names(self) -> None:
        diff = ('diff --git "a/canci\\303\\263n.txt" "b/canci\\303\\263n.txt"\n--- "a/canci\\303\\263n.txt"\n'
                '+++ "b/canci\\303\\263n.txt"\n@@ -1 +1,2 @@\n uno\n+dos\n')
        self.assertEqual(diffstat.parse(diff), {"canción.txt": (1, 0)})

    def test_plain_diff_ignores_user_config(self) -> None:
        (self.root / "canción.txt").write_text("uno\ndos\n", encoding="utf-8")
        git(self.root, "config", "diff.noprefix", "true")
        git(self.root, "config", "color.ui", "always")
        git(self.root, "config", "core.quotepath", "true")
        from loro_api.git_extras import PLAIN_DIFF
        out = subprocess.run(["git", "-C", str(self.root), *PLAIN_DIFF], capture_output=True, text=True, encoding="utf-8", check=True).stdout
        self.assertIn("+++ b/canción.txt", out)
        self.assertNotIn("\x1b[", out)
        self.assertEqual(diffstat.parse(out), {"canción.txt": (1, 0)})


if __name__ == "__main__":
    unittest.main()
