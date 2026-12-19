import unittest

from loro_api import diffstat

GIT = """diff --git a/src/a.py b/src/a.py
index 111..222 100644
--- a/src/a.py
+++ b/src/a.py
@@ -1,3 +1,4 @@
 keep
-old
+new
+extra
 end
diff --git a/b.txt b/b.txt
new file mode 100644
--- /dev/null
+++ b/b.txt
@@ -0,0 +1,2 @@
+one
+two
"""

DIFFLIB = """--- a/x.py
+++ b/x.py
@@ -1,2 +1,2 @@
-a
+b
 c
--- /dev/null
+++ b/y.py
@@ -0,0 +1 @@
+z"""


class DiffStatTests(unittest.TestCase):
    def test_git_diff_counts_per_file(self):
        self.assertEqual(diffstat.parse(GIT), {"src/a.py": (2, 1), "b.txt": (2, 0)})

    def test_difflib_output_without_git_headers(self):
        self.assertEqual(diffstat.parse(DIFFLIB), {"x.py": (1, 1), "y.py": (1, 0)})

    def test_lines_starting_with_dashes_inside_a_hunk_are_counted(self):
        diff = "--- a/f\n+++ b/f\n@@ -1,2 +1,1 @@\n--- not a header\n+kept\n"
        self.assertEqual(diffstat.parse(diff), {"f": (1, 1)})

    def test_annotate_matches_by_display_path_and_absolute_path(self):
        files = [{"path": "/root/src/a.py", "display_path": "src/a.py"}, {"path": "/root/b.txt"}, {"path": "/root/none.md"}]
        out = diffstat.annotate(files, GIT)
        self.assertEqual((out[0]["additions"], out[0]["deletions"]), (2, 1))
        self.assertEqual((out[1]["additions"], out[1]["deletions"]), (2, 0))
        self.assertNotIn("additions", out[2])

    def test_empty_inputs_change_nothing(self):
        self.assertEqual(diffstat.annotate([], GIT), [])
        files = [{"path": "/x"}]
        self.assertEqual(diffstat.annotate(files, ""), files)

    def test_untracked_files_count_their_lines_as_added(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "new.py").write_text("a\nb\nc", encoding="utf-8")
            (Path(folder) / "bin.dat").write_bytes(b"\0\1\2")
            files = [{"path": "new.py", "untracked": True}, {"path": "bin.dat", "untracked": True},
                     {"path": "missing.py", "untracked": True}, {"path": "tracked.py"}]
            out = diffstat.count_untracked(files, folder)
        self.assertEqual((out[0]["additions"], out[0]["deletions"]), (3, 0))
        self.assertNotIn("additions", out[1])
        self.assertNotIn("additions", out[2])
        self.assertNotIn("additions", out[3])


if __name__ == "__main__":
    unittest.main()
