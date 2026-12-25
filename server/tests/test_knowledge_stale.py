"""A memory remembers the commit it came from and the project files it names; when those files change afterwards it
may be outdated: it goes to the agents as a title with a mark, never in full, never hidden (D3) and never deleted."""

import asyncio
import json
import os
import sqlite3
import subprocess
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from typing import Any
from unittest import mock

from loro_api import i18n, knowledge_stale
from loro_api.config import ConfigManager
from loro_api.knowledge_context import extract_all_proposals
from loro_api.knowledge_paths import mentioned_paths
from loro_api.knowledge_service import KnowledgeService
from loro_api.knowledge_store import KnowledgeStore, project_key
from loro_api.mcp_grants import McpGrants
from loro_api.mcp_tools import run_tool
from loro_api.server import create_app

TURN = "abcdef0123456789"


def git(folder: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          check=True, capture_output=True, text=True)
    return done.stdout.strip()


def commit_all(folder: Path, message: str = "change") -> None:
    git(folder, "add", "-A")
    git(folder, "commit", "-q", "-m", message)


class Project(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.repo = self.root / "repo"
        (self.repo / "src").mkdir(parents=True)
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "src" / "app.py").write_text("one\n", encoding="utf-8")
        (self.repo / "notes.md").write_text("notes\n", encoding="utf-8")
        commit_all(self.repo, "first")
        self.store = KnowledgeStore(self.root / "k.sqlite3")
        self.store.initialize()
        self.knowledge = KnowledgeService(self.store, self.root)
        knowledge_stale.forget()
        self.addCleanup(knowledge_stale.forget)
        i18n.set_language("en")
        self.addCleanup(i18n.set_language, "es")

    def memory(self, text: str = "Edita src/app.py con cuidado", **extra: Any) -> dict[str, Any]:
        return self.store.add(text, scope="project", project=str(self.repo), **extra)

    def stale(self, entry: dict[str, Any]) -> list[str]:
        knowledge_stale.forget()
        fresh = self.store.get(entry["id"])
        assert fresh is not None
        return knowledge_stale.stale_paths(self.repo, [fresh]).get(entry["id"], [])


class PathTests(Project):
    def test_an_existing_path_is_kept_relative_and_with_slashes(self) -> None:
        self.assertEqual(mentioned_paths("Mira src/app.py y notes.md", self.repo), ["src/app.py", "notes.md"])
        self.assertEqual(mentioned_paths("Mira src\\app.py", self.repo), ["src/app.py"])  # a Windows separator

    def test_what_does_not_exist_or_is_not_a_path_is_ignored(self) -> None:
        text = "src/falta.py, la versión v0.8.5, e.g. esto, config.py, ../fuera.py, /etc/hosts, C:\\Windows\\win.ini"
        self.assertEqual(mentioned_paths(text, self.repo), [])

    def test_nothing_outside_the_project_even_by_a_link(self) -> None:
        outside = self.root / "secreto.txt"
        outside.write_text("x", encoding="utf-8")
        (self.root / "dir").mkdir()
        (self.root / "dir" / "inside.py").write_text("x", encoding="utf-8")
        self.assertEqual(mentioned_paths("ver ../secreto.txt y ../dir/inside.py", self.repo), [])
        try:
            os.symlink(outside, self.repo / "enlace.txt")
        except (OSError, NotImplementedError):
            self.skipTest("this system cannot make links")
        self.assertEqual(mentioned_paths("ver enlace.txt", self.repo), [])

    def test_a_bare_name_counts_only_where_it_is_not_searched_in_the_tree(self) -> None:
        for folder in ("a", "b"):
            (self.repo / folder).mkdir()
            (self.repo / folder / "config.py").write_text("x", encoding="utf-8")
        self.assertEqual(mentioned_paths("revisa config.py", self.repo), [])  # in two folders, not at the root
        self.assertEqual(mentioned_paths("revisa a/config.py", self.repo), ["a/config.py"])

    def test_at_most_eight_and_no_repeats(self) -> None:
        for number in range(12):
            (self.repo / f"f{number}.py").write_text("x", encoding="utf-8")
        text = " ".join(f"f{number}.py" for number in range(12)) + " f0.py"
        self.assertEqual(len(mentioned_paths(text, self.repo)), 8)
        self.assertEqual(mentioned_paths("src/app.py src/app.py", self.repo), ["src/app.py"])

    def test_a_long_line_of_slashes_or_dots_takes_milliseconds(self) -> None:
        for text in ("a/" * 1000, "a." * 1000, "a/a." * 500, "." * 2000, "a-" * 1000 + "/"):
            started = time.monotonic()
            mentioned_paths(text, self.repo)
            self.assertLess(time.monotonic() - started, 0.5, text[:8])


class StaleTests(Project):
    def test_a_memory_records_its_commit_and_files_when_it_is_active(self) -> None:
        entry = self.memory()
        self.assertEqual(entry["source_commit"], git(self.repo, "rev-parse", "HEAD"))
        self.assertEqual(entry["paths"], ["src/app.py"])
        proposal = self.store.add("Mira notes.md", scope="project", project=str(self.repo), pending=True)
        self.assertEqual((proposal["source_commit"], proposal["paths"]), ("", []))  # not when it is proposed…
        approved = self.store.approve(proposal["id"])
        self.assertEqual((approved["source_commit"], approved["paths"]), (git(self.repo, "rev-parse", "HEAD"), ["notes.md"]))
        general = self.store.add("Mira src/app.py", scope="general")
        self.assertEqual((general["source_commit"], general["paths"]), ("", []))  # …nor for a general one

    def test_editing_the_text_calculates_them_again(self) -> None:
        entry = self.memory()
        (self.repo / "src" / "app.py").write_text("two\n", encoding="utf-8")
        commit_all(self.repo)
        edited = self.store.update(entry["id"], text="Ahora habla de notes.md")
        self.assertEqual(edited["paths"], ["notes.md"])
        self.assertEqual(edited["source_commit"], git(self.repo, "rev-parse", "HEAD"))

    def test_no_change_means_nothing_marked(self) -> None:
        self.assertEqual(self.stale(self.memory()), [])

    def test_a_file_changed_and_committed_marks_it(self) -> None:
        entry = self.memory()
        (self.repo / "src" / "app.py").write_text("two\n", encoding="utf-8")
        commit_all(self.repo)
        self.assertEqual(self.stale(entry), ["src/app.py"])

    def test_a_file_changed_and_not_committed_marks_it_too(self) -> None:
        entry = self.memory()
        (self.repo / "src" / "app.py").write_text("two\n", encoding="utf-8")
        self.assertEqual(self.stale(entry), ["src/app.py"])

    def test_a_deleted_or_renamed_file_marks_it(self) -> None:
        entry = self.memory()
        (self.repo / "src" / "app.py").rename(self.repo / "src" / "main.py")
        self.assertEqual(self.stale(entry), ["src/app.py"])  # the path it quotes no longer holds

    def test_a_file_it_does_not_name_does_not_mark_it(self) -> None:
        entry = self.memory()
        (self.repo / "notes.md").write_text("more\n", encoding="utf-8")
        self.assertEqual(self.stale(entry), [])

    def test_an_unknown_commit_marks_nothing(self) -> None:
        entry = self.memory()
        with closing(sqlite3.connect(self.root / "k.sqlite3")) as conn, conn:
            conn.execute("UPDATE entries SET source_commit = ? WHERE id = ?", ("deadbeef" * 5, entry["id"]))
        (self.repo / "src" / "app.py").write_text("two\n", encoding="utf-8")
        self.assertEqual(self.stale(entry), [])  # after a rebase every memory would be marked otherwise

    def test_a_project_without_git_marks_nothing(self) -> None:
        plain = self.root / "plain"
        plain.mkdir()
        (plain / "app.py").write_text("x", encoding="utf-8")
        entry = self.store.add("Mira app.py", scope="project", project=str(plain))
        self.assertEqual(entry["source_commit"], "")
        (plain / "app.py").write_text("y", encoding="utf-8")
        self.assertEqual(knowledge_stale.stale_paths(plain, [entry]), {})

    def test_still_valid_stops_it_until_the_next_change(self) -> None:
        entry = self.memory()
        (self.repo / "src" / "app.py").write_text("two\n", encoding="utf-8")
        commit_all(self.repo)
        self.assertEqual(self.stale(entry), ["src/app.py"])
        self.store.confirm(entry["id"], git(self.repo, "rev-parse", "HEAD"))
        self.assertEqual(self.stale(entry), [])
        (self.repo / "src" / "app.py").write_text("three\n", encoding="utf-8")
        commit_all(self.repo)
        self.assertEqual(self.stale(entry), ["src/app.py"])

    def test_one_git_question_per_distinct_commit_not_per_memory(self) -> None:
        first = [self.memory(f"Mira src/app.py {n}") for n in range(3)]
        (self.repo / "notes.md").write_text("more\n", encoding="utf-8")
        commit_all(self.repo)
        second = self.memory("Mira notes.md")
        knowledge_stale.forget()
        calls: list[tuple[Any, ...]] = []
        real = knowledge_stale._git

        def counting(root: Path, *args: str, **kwargs: Any) -> str:
            calls.append(args)
            return real(root, *args, **kwargs)

        entries = [self.store.get(e["id"]) for e in (*first, second)]
        with mock.patch.object(knowledge_stale, "_git", counting):
            knowledge_stale.stale_paths(self.repo, [e for e in entries if e is not None])
        self.assertEqual(sum(1 for c in calls if c[0] == "diff"), 2)  # two commits, four memories
        before = len(calls)
        with mock.patch.object(knowledge_stale, "_git", counting):
            knowledge_stale.stale_paths(self.repo, [e for e in entries if e is not None])
        self.assertEqual(sum(1 for c in calls[before:] if c[0] == "diff"), 0)  # remembered for a few seconds

    def test_when_git_is_too_slow_nothing_is_marked(self) -> None:
        entry = self.memory()
        (self.repo / "src" / "app.py").write_text("two\n", encoding="utf-8")
        fresh = self.store.get(entry["id"])
        assert fresh is not None
        knowledge_stale.forget()

        def slow(_root: Path, *args: str, **_kwargs: Any) -> str:
            if args[0] == "diff":
                raise subprocess.TimeoutExpired("git", 2)
            return git(self.repo, *args)

        with mock.patch.object(knowledge_stale, "_git", slow):
            self.assertEqual(knowledge_stale.stale_paths(self.repo, [fresh]), {})
        self.assertEqual(knowledge_stale.stale_paths(self.repo, [fresh]), {fresh["id"]: ["src/app.py"]})


class TurnTests(Project):
    def outdated(self) -> dict[str, Any]:
        entry = self.memory("Regla: edita src/app.py con cuidado", title="Cuidado con app")
        (self.repo / "src" / "app.py").write_text("two\n", encoding="utf-8")
        commit_all(self.repo)
        return entry

    def block(self, mcp: bool = True) -> str:
        knowledge_stale.forget()
        return self.knowledge.context_for_turn("claude", None, str(self.repo), "", TURN, mcp=mcp)[0]

    def test_an_outdated_memory_goes_as_a_marked_title_never_in_full(self) -> None:
        entry = self.outdated()
        ok = self.memory("Otra regla estable sin archivos", title="Estable")
        block = self.block()
        self.assertNotIn("Regla: edita src/app.py con cuidado", block)
        self.assertIn("Otra regla estable sin archivos", block)
        self.assertIn(f"Other memories (may be outdated, check before trusting): {entry['title']} (id {entry['id']})", block)
        self.assertNotIn(ok["id"], block)
        self.assertEqual(self.store.get(entry["id"])["status"], "active")  # it is neither hidden nor deleted

    def test_without_mcp_the_title_is_marked_without_the_id(self) -> None:
        entry = self.outdated()
        block = self.block(mcp=False)
        self.assertIn(f"may be outdated, check before trusting): {entry['title']}", block)
        self.assertNotIn(f"(id {entry['id']})", block)

    def test_with_the_switch_off_it_goes_in_full_and_git_is_not_asked(self) -> None:
        self.outdated()
        self.knowledge.stale_enabled = lambda: False
        with mock.patch.object(knowledge_stale, "_git", side_effect=AssertionError("Git was asked")):
            block = self.block()
        self.assertIn("Regla: edita src/app.py con cuidado", block)
        self.assertNotIn("may be outdated", block)

    def test_the_delivery_key_changes_when_a_memory_becomes_outdated(self) -> None:
        self.memory("Regla: edita src/app.py con cuidado", title="Cuidado con app")
        knowledge_stale.forget()
        _, before = self.knowledge.context_for_turn("claude", "c1", str(self.repo), "", TURN)
        self.knowledge.delivered("claude", "c1", before)
        (self.repo / "src" / "app.py").write_text("two\n", encoding="utf-8")
        knowledge_stale.forget()
        block, after = self.knowledge.context_for_turn("claude", "c1", str(self.repo), "", TURN)
        self.assertNotEqual(before, after)  # the whole block is sent again, not the short reminder
        self.assertIn("may be outdated", block)

    def test_reading_it_warns_in_the_first_line(self) -> None:
        entry = self.outdated()
        grants = McpGrants(self.root / "mcp")
        grant = grants.open(engine="codex", workdir=str(self.repo), turn_id="b" * 32, api_url="http://x")

        async def messages(_e: str, _c: str) -> list[dict[str, str]]:
            return []

        knowledge_stale.forget()
        text = asyncio.run(run_tool(grant, "loro_read_memory", {"id": entry["id"]}, self.knowledge, messages, ()))
        self.assertEqual(text.splitlines()[0], "May be outdated: src/app.py changed since it was written.")
        self.assertIn("Regla: edita src/app.py con cuidado", text)

    def test_the_context_does_not_break_when_git_fails(self) -> None:
        self.outdated()
        with mock.patch.object(knowledge_stale, "_git", side_effect=OSError("no git")):
            block = self.block()
        self.assertIn("Regla: edita src/app.py con cuidado", block)


class ApiTests(Project):
    def setUp(self) -> None:
        super().setUp()
        self.manager = ConfigManager(self.root / "data")
        self.manager.config.default_workdir = str(self.repo)
        self.manager.update({"projects_dirs": [str(self.root)]})
        self.app = create_app(cfg_mgr=self.manager)
        self.store = KnowledgeStore(self.manager.data_dir / "knowledge.sqlite3")  # the server's own file
        self.store.initialize()

    def route(self, path: str, method: str) -> Any:
        return next(r.endpoint for r in self.app.routes if getattr(r, "path", "") == path and method in r.methods)

    def test_the_overview_tells_the_files_and_whether_each_memory_is_outdated(self) -> None:
        old = self.memory()
        steady = self.memory("Sin archivos aquí")
        (self.repo / "src" / "app.py").write_text("two\n", encoding="utf-8")
        commit_all(self.repo)
        knowledge_stale.forget()
        body = asyncio.run(self.route("/knowledge", "GET")(project=str(self.repo)))
        by_id = {m["id"]: m for m in body["memories"]}
        self.assertEqual((by_id[old["id"]]["paths"], by_id[old["id"]]["stale"], by_id[old["id"]]["stale_paths"]),
                         (["src/app.py"], True, ["src/app.py"]))
        self.assertEqual((by_id[steady["id"]]["paths"], by_id[steady["id"]]["stale"], by_id[steady["id"]]["stale_paths"]),
                         ([], False, []))
        self.assertIn("descartado", body["categories"])

    def test_confirm_answers_404_409_and_stores_when_it_was_confirmed_and_at_which_commit(self) -> None:
        from fastapi import HTTPException
        confirm = self.route("/knowledge/memories/{entry_id}/confirm", "POST")
        with self.assertRaises(HTTPException) as missing:
            asyncio.run(confirm("nope"))
        self.assertEqual(missing.exception.status_code, 404)
        general = self.store.add("Algo general", scope="general")
        with self.assertRaises(HTTPException) as wrong:
            asyncio.run(confirm(general["id"]))
        self.assertEqual(wrong.exception.status_code, 409)
        entry = self.memory()
        (self.repo / "src" / "app.py").write_text("two\n", encoding="utf-8")
        commit_all(self.repo)
        answer = asyncio.run(confirm(entry["id"]))
        head = git(self.repo, "rev-parse", "HEAD")
        self.assertEqual((answer["verified_commit"], answer["stale"], answer["stale_paths"]), (head, False, []))
        self.assertTrue(answer["verified_at"])
        stored = self.store.get(entry["id"])
        assert stored is not None
        self.assertEqual(stored["verified_commit"], head)
        self.assertEqual(self.stale(entry), [])

    def test_waiting_for_you_gets_a_single_row_for_the_open_project(self) -> None:
        for number in range(3):
            self.memory(f"Mira src/app.py {number}")
        (self.repo / "src" / "app.py").write_text("two\n", encoding="utf-8")
        knowledge_stale.forget()
        items = asyncio.run(self.route("/inbox", "GET")())["items"]
        rows = [i for i in items if i.get("kind") == "memories"]
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["title"], rows[0]["count"], rows[0]["project"]), ("3 memories may be outdated", 3, project_key(str(self.repo))))

    def test_with_the_switch_off_there_is_no_row_and_no_look(self) -> None:
        self.memory()
        (self.repo / "src" / "app.py").write_text("two\n", encoding="utf-8")
        self.manager.update({"automation": {"stale_memories": False}})
        knowledge_stale.forget()
        with mock.patch.object(knowledge_stale, "_git", side_effect=AssertionError("Git was asked")):
            items = asyncio.run(self.route("/inbox", "GET")())["items"]
            body = asyncio.run(self.route("/knowledge", "GET")(project=str(self.repo)))
        self.assertEqual([i for i in items if i.get("kind") == "memories"], [])
        self.assertFalse(body["memories"][0]["stale"])


class TransferTests(Project):
    def test_a_file_exported_before_this_version_still_imports(self) -> None:
        old_file = [{"text": "Usa uv para instalar", "title": "uv", "category": "entorno", "scope": "project"}]
        self.assertEqual(self.store.import_memories(old_file, str(self.repo)), (1, 0))

    def test_the_new_fields_are_not_exported_and_are_ignored_when_they_arrive(self) -> None:
        entry = self.memory()
        exported = self.knowledge.export(str(self.repo))["memories"]
        self.assertEqual(exported[0].keys(), {"text", "title", "category", "scope"})
        self.assertNotIn(entry["source_commit"], json.dumps(exported))  # neither the commit nor a list of files
        hostile = [{"text": "Otra: mira notes.md", "scope": "project", "category": "descartado", "title": "t",
                    "paths": ["/home/someone/secret.py"], "source_commit": "abc", "verified_commit": "def"}]
        self.assertEqual(self.store.import_memories(hostile, str(self.repo)), (1, 0))
        imported = next(e for e in self.store.entries(status="active", project=str(self.repo)) if e["id"] != entry["id"])
        self.assertEqual(imported["category"], "descartado")  # the new category travels
        self.assertEqual(imported["paths"], ["notes.md"])  # recalculated here, never taken from the file
        self.assertNotEqual(imported["source_commit"], "abc")
        self.assertEqual(imported["verified_commit"], "")

    def test_a_dead_end_marked_in_an_answer_is_a_proposal_with_the_new_category(self) -> None:
        answer = f"[[LORO:memory turn={TURN} scope=project category=descartado]]\nSe intentó: a · Falló porque: b · En su lugar: c\n[[/LORO]]"
        _, found, _ = extract_all_proposals(answer, TURN)
        self.assertEqual(found[0].category, "descartado")


if __name__ == "__main__":
    unittest.main()
