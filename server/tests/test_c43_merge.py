"""Sprint 7, C-43: the work of several executors comes together even when they touch the same file."""

from __future__ import annotations

import asyncio
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

from test_c34_c38_orchestrator import CLAUDE, CLAUDE2, team

from loro_api import worktrees
from loro_api.orchestrator import (
    ChildTurn,
    MergeOutcome,
    OrchestrationStore,
    ParallelTools,
    run_orchestration,
)

LINES = "".join(f"línea {n}\n" for n in range(1, 21))
TEXTS = "# English => Spanish\nYes=>Sí\nNo=>No\n"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()


class MergeCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.repo = base / "repo"
        (self.repo / "server" / "loro_api").mkdir(parents=True)
        (self.repo / "app.py").write_text(LINES, encoding="utf-8")
        (self.repo / "server" / "loro_api" / "server_es.txt").write_text(TEXTS, encoding="utf-8")
        # The repository's own attributes: the lists of texts are joined line by line.
        (self.repo / ".gitattributes").write_text(
            (Path(__file__).resolve().parents[2] / ".gitattributes").read_text(encoding="utf-8"), encoding="utf-8")
        _git(base, "init", "-q", "-b", "main", str(self.repo))
        _git(self.repo, "config", "user.email", "test@example.com")
        _git(self.repo, "config", "user.name", "Test")
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", "init")
        self.trees = base / "trees"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def copy(self, name: str) -> worktrees.Worktree:
        tree = worktrees.create(self.repo, self.trees, name, branch=f"loro/encargo-{name}")
        self.addCleanup(worktrees.remove, tree)
        return tree

    def edit(self, root: Path, rel: str, old: str, new: str) -> None:
        path = root / rel
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new, 1), encoding="utf-8")

    def assert_no_markers(self) -> None:
        for path in self.repo.rglob("*"):
            if path.is_file() and ".git" not in path.parts:
                self.assertNotIn("<<<<<<<", path.read_text(errors="replace"), path)
                self.assertNotIn(">>>>>>>", path.read_text(errors="replace"), path)


class C43ThreeWayTests(MergeCase):
    def test_different_zones_of_the_same_file_merge_on_their_own(self) -> None:
        a, b = self.copy("a"), self.copy("b")
        self.edit(a.root, "app.py", "línea 5\n", "línea 5 de A\n")
        self.edit(b.root, "app.py", "línea 8\n", "línea 8 de B\n")  # close enough that a plain apply fails
        first = worktrees.merge(a, ["app.py"])
        self.assertTrue(first.applied)
        second = worktrees.merge(b, ["app.py"])
        self.assertTrue(second.applied, second.message)
        self.assertEqual(second.conflicts, [])
        self.assertEqual(second.kept_patch, b"")
        text = (self.repo / "app.py").read_text(encoding="utf-8")
        self.assertIn("línea 5 de A\n", text)
        self.assertIn("línea 8 de B\n", text)
        # The user's index is not touched: the merged result is an uncommitted change, not a staged one.
        self.assertEqual(_git(self.repo, "diff", "--cached", "--name-only"), "")

    def test_lines_added_at_the_end_of_the_texts_list_are_all_kept(self) -> None:
        rel = "server/loro_api/server_es.txt"
        a, b = self.copy("a"), self.copy("b")
        (a.root / rel).write_text(TEXTS + "Open=>Abrir\n", encoding="utf-8")
        (b.root / rel).write_text(TEXTS + "Close=>Cerrar\n", encoding="utf-8")
        self.assertTrue(worktrees.merge(a, ["server"]).applied)
        second = worktrees.merge(b, ["server"])
        self.assertTrue(second.applied, second.message)
        self.assertEqual(second.conflicts, [])
        text = (self.repo / rel).read_text(encoding="utf-8")
        self.assertIn("Open=>Abrir\n", text)
        self.assertIn("Close=>Cerrar\n", text)
        self.assert_no_markers()

    def test_the_same_line_changed_two_ways_reaches_the_principal_with_three_versions(self) -> None:
        a, b = self.copy("a"), self.copy("b")
        self.edit(a.root, "app.py", "línea 7\n", "línea 7 de A\n")
        self.edit(b.root, "app.py", "línea 7\n", "línea 7 de B\n")
        (b.root / "nuevo.py").write_text("sin choque\n", encoding="utf-8")
        self.assertTrue(worktrees.merge(a, []).applied)
        before = (self.repo / "app.py").read_text(encoding="utf-8")
        second = worktrees.merge(b, [])
        self.assertEqual([c.path for c in second.conflicts], ["app.py"])
        self.assertEqual((self.repo / "app.py").read_text(encoding="utf-8"), before)  # left exactly as it was
        self.assert_no_markers()
        # What did not clash went in; what clashed is in the kept patch.
        self.assertTrue(second.applied)
        self.assertEqual((self.repo / "nuevo.py").read_text(encoding="utf-8"), "sin choque\n")
        self.assertEqual(worktrees.changed_files(second.kept_patch), ["app.py"])
        conflict = second.conflicts[0]
        # FAB84-17: the three versions have the same line endings (CRLF with core.autocrlf on Windows); compared as text.
        def lf(data: bytes | None) -> bytes:
            return (data or b"").replace(b"\r\n", b"\n")

        self.assertEqual(lf(conflict.base), LINES.encode())
        self.assertIn(b"l\xc3\xadnea 7 de B\n", lf(conflict.executor))
        self.assertIn(b"l\xc3\xadnea 7 de A\n", lf(conflict.current))
        folder = Path(self.tmp.name) / "parches" / "d2-conflictos"
        worktrees.save_conflicts(second.conflicts, folder)
        self.assertEqual((folder / "base" / "app.py").read_text(encoding="utf-8"), LINES)
        self.assertIn("línea 7 de B", (folder / "executor" / "app.py").read_text(encoding="utf-8"))
        self.assertIn("línea 7 de A", (folder / "current" / "app.py").read_text(encoding="utf-8"))

    def test_a_clash_in_every_file_touches_nothing(self) -> None:
        a, b = self.copy("a"), self.copy("b")
        self.edit(a.root, "app.py", "línea 7\n", "línea 7 de A\n")
        self.edit(b.root, "app.py", "línea 7\n", "línea 7 de B\n")
        self.assertTrue(worktrees.merge(a, []).applied)
        second = worktrees.merge(b, [])
        self.assertFalse(second.applied)
        self.assertEqual([c.path for c in second.conflicts], ["app.py"])
        self.assertIn("línea 7 de A", (self.repo / "app.py").read_text(encoding="utf-8"))
        self.assert_no_markers()

    def test_the_users_uncommitted_work_in_the_same_file_is_merged_not_lost(self) -> None:
        tree = self.copy("a")
        self.edit(tree.root, "app.py", "línea 12\n", "línea 12 del ejecutor\n")
        self.edit(self.repo, "app.py", "línea 9\n", "línea 9 del usuario\n")
        result = worktrees.merge(tree, ["app.py"])
        self.assertTrue(result.applied, result.message)
        text = (self.repo / "app.py").read_text(encoding="utf-8")
        self.assertIn("línea 9 del usuario\n", text)
        self.assertIn("línea 12 del ejecutor\n", text)

    def test_commits_on_the_same_file_still_come_together(self) -> None:
        a, b = self.copy("a"), self.copy("b")
        self.edit(a.root, "app.py", "línea 5\n", "línea 5 de A\n")
        _git(a.root, "commit", "-qam", "A")
        self.edit(b.root, "app.py", "línea 8\n", "línea 8 de B\n")
        _git(b.root, "commit", "-qam", "B")
        self.assertEqual(worktrees.merge(a, []).commits, 1)
        second = worktrees.merge(b, [])
        self.assertTrue(second.applied, second.message)
        text = (self.repo / "app.py").read_text(encoding="utf-8")
        self.assertIn("línea 5 de A\n", text)
        self.assertIn("línea 8 de B\n", text)
        self.assert_no_markers()


class C43ReportTests(MergeCase):
    def test_the_principal_hears_which_files_clashed_and_where_the_versions_are(self) -> None:
        patches = Path(self.tmp.name) / "parches"
        principal_prompts: list[str] = []

        async def run_child(turn: ChildTurn):  # type: ignore[no-untyped-def]
            if turn.role == "executor":
                workdir = Path(turn.workdir or self.repo)
                self.assertNotEqual(workdir, self.repo)
                if "línea 7" in turn.prompt:
                    # The executor and, meanwhile, someone in the real folder change the same line.
                    self.edit(workdir, "app.py", "línea 7\n", "línea 7 del ejecutor\n")
                    self.edit(self.repo, "app.py", "línea 7\n", "línea 7 de la carpeta\n")
                else:
                    (workdir / "docs").mkdir()
                    (workdir / "docs" / "d.txt").write_text("docs\n", encoding="utf-8")
                text = "## Informe\nCambios: hecho\nComandos: —\nPendiente: —\nRiesgos: —"
            else:
                principal_prompts.append(turn.prompt)
                text = "Terminado." if len(principal_prompts) > 1 else (
                    f"Encargo.\n[[LORO:delegate turn={turn.turn_id} executor=claude-1]]\nÁrea: interfaz\n"
                    "Ámbito: app.py\nCambia la línea 7\n[[/LORO]]\n"
                    f"[[LORO:delegate turn={turn.turn_id} executor=claude-2]]\nÁrea: interfaz\n"
                    "Ámbito: docs\nEscribe la documentación\n[[/LORO]]")
            yield {"type": "delta", "text": text}
            yield {"type": "done", "conversation_id": "c", "response": text}

        async def create(name: str) -> Any:
            return worktrees.create(self.repo, self.trees, name, branch=f"loro/encargo-{name}")

        async def finish(tree: Any, delegation_id: str, apply: bool = True, scope: Any = (), busy: Any = ()) -> MergeOutcome:
            result = worktrees.merge(tree, scope, busy, apply=apply)
            patches.mkdir(parents=True, exist_ok=True)
            kept = patches / f"{delegation_id}.patch"
            kept.write_bytes(result.kept_patch)
            folder = patches / f"{delegation_id}-conflictos"
            worktrees.save_conflicts(result.conflicts, folder)
            return MergeOutcome(result.applied, result.message, result.files, str(kept), result.outside_applied,
                                result.outside_kept, result.commits, result.commits_note,
                                [c.path for c in result.conflicts], str(folder))

        async def remove(tree: Any) -> None:
            worktrees.remove(tree)

        store = OrchestrationStore(Path(self.tmp.name) / "o.sqlite3")
        store.initialize()
        profile = team(CLAUDE, CLAUDE2)
        orch = store.create("t", str(self.repo), profile)

        async def save(fn: Any, *args: Any) -> Any:
            return fn(*args)

        async def go() -> list[dict[str, Any]]:
            return [ev async for ev in run_orchestration(
                orchestration=orch, profile=profile, prompt="Hazlo", store=store, run_child=run_child,
                files_changed=lambda _e: [], save=save, available=lambda: {"agy", "claude"},
                parallel=ParallelTools(create, finish, remove),
            )]

        events = asyncio.run(go())
        report = next(e for e in events if e["type"] == "report" and e["executor_id"] == "claude-1")
        folders = list(patches.glob("*-conflictos"))
        self.assertEqual(len(folders), 1)
        self.assertIn("chocan con la versión actual de la carpeta", report["text"])
        self.assertIn("app.py", report["text"])
        self.assertIn(str(folders[0]), report["text"])
        self.assertIn(str(folders[0]), principal_prompts[-1])
        self.assertTrue((self.repo / "docs" / "d.txt").is_file())
        for kind in ("base", "executor", "current"):
            self.assertTrue((folders[0] / kind / "app.py").is_file(), kind)
        self.assertIn("línea 7 de la carpeta", (self.repo / "app.py").read_text(encoding="utf-8"))
        self.assert_no_markers()


if __name__ == "__main__":
    unittest.main()
