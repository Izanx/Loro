"""C-21: counting «Te esperan» remembers what waits in each copy instead of running Git for every copy each time."""

import asyncio
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

import test_conversation_copies as base
from test_conversation_copies import git

from loro_api import conversation_copies, worktrees
from loro_api.activity_service import ActivityService
from loro_api.conversation_copies import CopyStore

COPIES = 5


def git_counter() -> Any:
    """Counts the Git processes Loro starts, letting them run."""
    return mock.patch("loro_api.worktrees._git", side_effect=worktrees._git)


def project_in(root: Path) -> Path:
    project = root / "repo"
    project.mkdir()
    git(project, "init", "-q", "-b", "main")
    (project / "base.txt").write_text("v1", encoding="utf-8")
    git(project, "add", "-A")
    git(project, "commit", "-q", "-m", "init")
    return project


def activity_of(copies: CopyStore) -> ActivityService:
    """«Te esperan» with only copies in it: everything else is empty."""
    slots = mock.MagicMock()
    slots.all.return_value = []
    slots.project_busy.return_value = False
    empty = mock.MagicMock()
    for name in ("items", "interrupted", "pending_reports"):
        getattr(empty, name).return_value = []
    return ActivityService(
        slots=slots, background_jobs={}, board=mock.MagicMock(), prompt_queue=mock.MagicMock(), copies=copies,
        schedule_results=empty, abandoned_runs=empty, run_journal=empty, orchestrations=empty,
        knowledge_store=mock.MagicMock(), orchestrator_profile_path=Path("/nonexistent"),
        orch_suggestions_cache=mock.MagicMock(), capability_probes=mock.MagicMock(),
    )


class CountWithoutGitTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.project = project_in(self.root)
        self.store = self.new_store()
        self.copies = [self.store.create(str(self.project)) for _ in range(COPIES)]
        for n, copy in enumerate(self.copies):
            copy.conversation_id, copy.engine = f"c{n}", "agy"
            self.store.save(copy)

    def new_store(self) -> CopyStore:
        return CopyStore(self.root / "data" / "copies.json", self.root / "data" / "copies")

    def count(self, store: CopyStore | None = None) -> tuple[list[dict[str, Any]], int]:
        """What «Te esperan» shows and how many Git processes it took."""
        with git_counter() as counted:
            items = asyncio.run(activity_of(store or self.store).inbox_items())
        return items, counted.call_count

    def write(self, n: int, name: str) -> None:
        (Path(self.copies[n].workdir) / name).write_text(name, encoding="utf-8")
        self.store.forget_pending(self.copies[n].id)  # what the end of a turn there does

    def test_a_repeated_count_runs_git_only_the_first_time(self) -> None:
        self.write(1, "uno.txt")
        items, first = self.count()
        self.assertEqual(first, 2 * COPIES)  # `git add -A` and `git diff` for each copy
        self.assertEqual([(i["conversation_id"], i["detail"]) for i in items], [("c1", "repo · uno.txt")])
        again, second = self.count()
        self.assertEqual((again, second), (items, 0))

    def test_the_count_matches_what_git_says_after_each_change(self) -> None:
        self.count()
        self.write(2, "dos.txt")
        items, runs = self.count()
        self.assertEqual(([i["conversation_id"] for i in items], runs), (["c2"], 2))  # only that copy is looked at
        self.assertTrue(self.store.apply(self.copies[2])[0])
        self.assertEqual(self.count(), ([], 0))
        self.assertTrue((self.project / "dos.txt").exists())

        self.write(3, "tres.txt")
        self.assertEqual([i["conversation_id"] for i in self.count()[0]], ["c3"])
        self.store.discard(self.copies[3])
        self.assertEqual(self.count(), ([], 0))
        self.assertFalse((Path(self.copies[3].workdir) / "tres.txt").exists())

        self.write(4, "cuatro.txt")
        self.assertTrue(self.store.to_branch(self.copies[4]))
        self.assertEqual(self.count(), ([], 0))

    def test_after_a_restart_each_copy_is_looked_at_once(self) -> None:
        self.write(0, "cero.txt")
        before, _ = self.count()
        restarted = self.new_store()
        self.assertIsNone(restarted.known_pending(self.copies[0].id))
        after, runs = self.count(restarted)
        self.assertEqual((after, runs), (before, 2 * COPIES))
        self.assertEqual(self.count(restarted), (before, 0))

    def test_a_look_started_before_the_files_changed_does_not_stay(self) -> None:
        copy = self.copies[0]
        real = worktrees.collect

        def changed_meanwhile(tree: worktrees.Worktree) -> bytes:
            patch = real(tree)
            (Path(copy.workdir) / "luego.txt").write_text("luego", encoding="utf-8")
            self.store.forget_pending(copy.id)  # a turn there ended while Git was being asked
            return patch

        with mock.patch("loro_api.worktrees.collect", side_effect=changed_meanwhile):
            self.assertEqual(self.store.pending(copy)[1], [])
        self.assertIsNone(self.store.known_pending(copy.id))
        self.assertEqual([i["conversation_id"] for i in self.count()[0]], ["c0"])

    def test_a_look_with_the_copy_read_before_it_was_applied_does_not_stay(self) -> None:
        self.write(3, "tres.txt")
        old = self.store.get(self.copies[3].id)  # read before applying: it still has the old baseline
        assert old is not None
        self.assertTrue(self.store.apply(self.copies[3])[0])
        self.assertEqual(self.store.pending(old)[1], ["tres.txt"])  # what Git says against the old baseline
        self.assertEqual(self.store.known_pending(old.id), [])  # ... is not what is kept

    def test_what_was_seen_is_asked_again_after_a_while(self) -> None:
        self.count()
        (Path(self.copies[4].workdir) / "a-mano.txt").write_text("x", encoding="utf-8")  # edited by hand, no turn
        self.assertEqual(self.count()[0], [])
        later = conversation_copies.PENDING_KEEP_SECONDS + 1
        with mock.patch("loro_api.conversation_copies.time.monotonic", return_value=time.monotonic() + later):
            self.assertEqual([i["conversation_id"] for i in self.count()[0]], ["c4"])

    def test_a_removed_copy_is_forgotten(self) -> None:
        self.write(0, "cero.txt")
        self.count()
        self.store.drop(self.copies[0])
        self.assertIsNone(self.store.known_pending(self.copies[0].id))
        self.assertEqual(self.count(), ([], 0))


class Server(unittest.IsolatedAsyncioTestCase):
    """A real server and an engine that writes a file named like the message (from test_conversation_copies)."""

    asyncSetUp = base.CopyOverTheServerTests.asyncSetUp
    asyncTearDown = base.CopyOverTheServerTests.asyncTearDown
    chat = base.CopyOverTheServerTests.chat
    post = base.CopyOverTheServerTests.post
    inbox = base.CopyOverTheServerTests.inbox
    last = base.CopyOverTheServerTests.last
    copies = base.CopyOverTheServerTests.copies


class InboxOverTheServerTests(Server):
    async def waiting(self) -> tuple[list[tuple[str, str]], int]:
        """The changes «Te esperan» shows and how many Git processes the count took."""
        with git_counter() as counted:
            status, items = await self.inbox()
        self.assertEqual(status, 200)
        return [(i["conversation_id"], i["detail"]) for i in items if i["kind"] == "changes"], counted.call_count

    async def test_a_turn_with_changes_shows_them_and_applying_or_discarding_takes_them_away(self) -> None:
        self.engine.hold["primera"] = asyncio.Event()
        await self.chat("primera")
        await self.chat("segunda")  # the project is busy: it works in a copy
        self.assertEqual(await self.waiting(), ([("c-segunda", "repo · segunda.txt")], 2))
        self.assertEqual(await self.waiting(), ([("c-segunda", "repo · segunda.txt")], 0))

        copy = self.copies().of_conversation("c-segunda")
        self.assertEqual(await self.post(f"/sandbox/{copy.id}/apply"), 200)
        self.assertEqual(await self.waiting(), ([], 0))

        await self.chat("tercera", "c-segunda")  # back in its copy: the end of the turn looks again
        self.assertEqual(self.last("tercera")["sandbox"]["files"], ["tercera.txt"])
        self.assertEqual(await self.waiting(), ([("c-segunda", "repo · tercera.txt")], 2))
        self.assertEqual(await self.post(f"/sandbox/{copy.id}/discard"), 200)
        self.assertEqual(await self.waiting(), ([], 0))
        self.assertFalse((Path(copy.workdir) / "tercera.txt").exists())


if __name__ == "__main__":
    unittest.main()
