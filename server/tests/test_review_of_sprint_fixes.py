"""Fixes found while reviewing the first half of the sprint (token semantics and scope noise)."""

from __future__ import annotations

import unittest

from loro_api.adapters.codex import codex_usage_totals
from loro_api.adapters.opencode import opencode_step_usage
from loro_api.worktrees import files_outside_scope


class CodexUsageTests(unittest.TestCase):
    def test_cached_input_is_not_new_and_is_not_counted_twice(self) -> None:
        # Real numbers of one Codex turn: input_tokens already includes the cached part.
        usage = {"input_tokens": 386_185, "cached_input_tokens": 344_320, "output_tokens": 5_554}
        new, processed = codex_usage_totals(usage)
        self.assertEqual(new, 386_185 - 344_320 + 5_554)
        self.assertEqual(processed, 386_185 + 5_554)  # before: new + cached = 736.059 (cache counted twice)

    def test_without_cache_data_everything_is_new(self) -> None:
        self.assertEqual(codex_usage_totals({"input_tokens": 400, "output_tokens": 100}), (500, 500))

    def test_cached_larger_than_input_does_not_go_negative(self) -> None:
        self.assertEqual(codex_usage_totals({"input_tokens": 100, "cached_input_tokens": 500, "output_tokens": 10}), (10, 110))


class OpenCodeUsageTests(unittest.TestCase):
    def test_cache_reads_are_kept_apart_from_new_input(self) -> None:
        fresh, cache_read, out = opencode_step_usage(
            {"input": 1_000, "output": 200, "reasoning": 50, "cache": {"read": 30_000, "write": 400}})
        self.assertEqual((fresh, cache_read, out), (1_400, 30_000, 250))  # before: 31.400 "new" (cache included)

    def test_missing_fields_are_zero(self) -> None:
        self.assertEqual(opencode_step_usage({}), (0, 0, 0))


class ScopeNoiseTests(unittest.TestCase):
    def test_test_run_leftovers_do_not_make_a_patch_out_of_scope(self) -> None:
        files = ["test_tareas.py", "__pycache__/test_tareas.cpython-312.pyc", ".pytest_cache/README.md", "pkg/__pycache__/a.pyc"]
        self.assertEqual(files_outside_scope(files, ["test_tareas.py"]), [])

    def test_a_real_file_outside_the_scope_is_still_caught(self) -> None:
        self.assertEqual(files_outside_scope(["web/a.html", "server/b.py", "__pycache__/x.pyc"], ["web"]), ["server/b.py"])

    def test_scope_written_with_dot_slash_or_trailing_slash_still_matches(self) -> None:
        self.assertEqual(files_outside_scope(["web/a.html", "web/sub/b.css"], ["./web/"]), [])
        self.assertEqual(files_outside_scope(["web/a.html"], ["web/../server"]), ["web/a.html"])


if __name__ == "__main__":
    unittest.main()


class PatchExcludesNoiseTests(unittest.TestCase):
    """Reproduces Codex's finding: noise was ignored by the scope check but still applied to the project."""

    def test_node_modules_and_pycache_never_reach_the_real_project(self) -> None:
        import subprocess
        import tempfile
        from pathlib import Path

        from loro_api import worktrees

        def git(*args: str, cwd: Path) -> None:
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True, capture_output=True)

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp).resolve() / "proyecto"
            (project / "src").mkdir(parents=True)
            (project / "node_modules" / "lib").mkdir(parents=True)
            (project / "src" / "a.txt").write_text("viejo\n", encoding="utf-8")
            (project / "node_modules" / "lib" / "x.js").write_text("original\n", encoding="utf-8")
            subprocess.run(["git", "init", "-q", str(project)], check=True)
            git("add", "-f", "-A", cwd=project)
            git("commit", "-qm", "i", cwd=project)
            tree = worktrees.create(project, Path(tmp) / "trees", "w1")
            (tree.root / "src" / "a.txt").write_text("nuevo\n", encoding="utf-8")                      # the real work
            (tree.root / "node_modules" / "lib" / "x.js").write_text("manipulado\n", encoding="utf-8")  # a tracked noise file
            (tree.root / "src" / "__pycache__").mkdir()
            (tree.root / "src" / "__pycache__" / "a.cpython-312.pyc").write_bytes(b"\0\1")
            (tree.root / ".DS_Store").write_bytes(b"\0")
            patch = worktrees.collect(tree)
            self.assertEqual(worktrees.changed_files(patch), ["src/a.txt"])
            self.assertEqual(files_outside_scope(worktrees.changed_files(patch), ["src"]), [])
            ok, _ = worktrees.apply(project, patch)
            self.assertTrue(ok)
            self.assertEqual((project / "src" / "a.txt").read_text(encoding="utf-8"), "nuevo\n")
            self.assertEqual((project / "node_modules" / "lib" / "x.js").read_text(encoding="utf-8"), "original\n")  # before: overwritten
            self.assertFalse((project / "src" / "__pycache__").exists())
            worktrees.remove(tree)
