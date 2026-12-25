"""Review of the MCP git / project-action tools (sprint E1-E2)."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from loro_api.mcp_grants import McpGrants, asks_first, mode_permissions
from loro_api.mcp_tools import ToolError, _run_git_tool_sync, _run_project_action_sync


def git(repo: Path, *args: str) -> str:
    out = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=repo, check=True,
                         capture_output=True, text=True)
    return out.stdout


class Env:
    def __init__(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.repo = self.root / "proyecto"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        for key, value in (("user.name", "Test"), ("user.email", "test@example.com")):  # a clean machine has no identity
            subprocess.run(["git", "-C", str(self.repo), "config", key, value], check=True)
        (self.repo / "a.txt").write_text("uno\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "inicio")
        self.grants = McpGrants(self.root / "mcp")

    def grant(self, *, read_only: bool = False, allow_publish: bool = False):  # type: ignore[no-untyped-def]
        return self.grants.open(engine="claude", workdir=str(self.repo), turn_id="t" * 16, api_url="http://127.0.0.1:1",
                                read_only=read_only, allow_publish=allow_publish)


class CommitTests(unittest.TestCase):
    def test_a_commit_only_takes_the_files_that_were_checked(self) -> None:
        env = Env()
        with env.tmp:
            (env.repo / ".env").write_text("TOKEN=secreto\n", encoding="utf-8")
            git(env.repo, "add", "-f", ".env")  # staged earlier by someone else
            (env.repo / "a.txt").write_text("dos\n", encoding="utf-8")
            result = _run_git_tool_sync(env.grant(), {"action": "commit", "message": "cambio", "files": ["a.txt"]})
            self.assertIn("cambio", result)
            committed = git(env.repo, "show", "--name-only", "--format=", "HEAD").split()
            self.assertEqual(committed, ["a.txt"])  # before: ['.env', 'a.txt']
            self.assertIn(".env", git(env.repo, "diff", "--cached", "--name-only"))  # still staged, never committed

    def test_a_commit_without_a_list_skips_secrets_and_leftovers(self) -> None:
        env = Env()
        with env.tmp:
            (env.repo / ".env").write_text("TOKEN=secreto\n", encoding="utf-8")
            (env.repo / "b.txt").write_text("nuevo\n", encoding="utf-8")
            git(env.repo, "add", "-f", ".env")
            _run_git_tool_sync(env.grant(), {"action": "commit", "message": "todo"})
            self.assertEqual(git(env.repo, "show", "--name-only", "--format=", "HEAD").split(), ["b.txt"])


class ProjectActionTests(unittest.TestCase):
    def write_recipe(self, env: Env, action: str, command: str) -> None:
        (env.repo / ".loro.json").write_text(json.dumps({"actions": {action: command}}), encoding="utf-8")

    def test_a_read_only_turn_does_not_run_custom_commands_or_build(self) -> None:
        env = Env()
        with env.tmp:
            self.write_recipe(env, "test", "touch ejecutado")
            for action in ("lint", "test"):  # ORC-10: not even the standard commands, they run repo code
                with self.assertRaises(ToolError):
                    _run_project_action_sync(env.grant(read_only=True), {"action": action})
            self.assertFalse((env.repo / "ejecutado").exists())  # before: the file appeared in a "read-only" turn
            self.write_recipe(env, "build", "touch compilado")
            with self.assertRaises(ToolError):
                _run_project_action_sync(env.grant(read_only=True), {"action": "build"})
            self.assertFalse((env.repo / "compilado").exists())

    def test_a_normal_turn_still_runs_the_recipe(self) -> None:
        env = Env()
        with env.tmp:
            self.write_recipe(env, "test", "echo todo bien")
            self.assertIn("OK", _run_project_action_sync(env.grant(), {"action": "test"}))

    def test_a_slow_action_is_reported_not_raised(self) -> None:
        env = Env()
        with env.tmp:
            self.write_recipe(env, "test", "sleep 1")
            with (mock.patch("loro_api.mcp_tools.subprocess.run", side_effect=subprocess.TimeoutExpired("sh", 90)),
                  self.assertRaises(ToolError) as caught):
                _run_project_action_sync(env.grant(), {"action": "test"})
            self.assertIn("240 s", str(caught.exception))


class PermissionTests(unittest.TestCase):
    def test_only_full_permission_turns_may_publish(self) -> None:
        self.assertEqual(mode_permissions("auto"), (False, True))
        self.assertEqual(mode_permissions("plan"), (True, False))
        # The user asked to be asked before commands: no publishing, and Loro's tools ask for themselves (a card).
        self.assertEqual(mode_permissions("accept-edits"), (False, False))
        self.assertEqual(mode_permissions("auto", safe_mode=True), (False, False))
        self.assertTrue(asks_first("accept-edits"))
        self.assertTrue(asks_first("auto", safe_mode=True))
        self.assertFalse(asks_first("auto"))
        self.assertFalse(asks_first("plan", safe_mode=True))  # plan only reads
        self.assertEqual(mode_permissions("edits"), (False, False))
        self.assertEqual(mode_permissions(None), (False, False))

    def test_push_is_refused_without_permission_even_when_the_agent_confirms(self) -> None:
        env = Env()
        with env.tmp, self.assertRaises(ToolError):
            _run_git_tool_sync(env.grant(allow_publish=False), {"action": "push", "confirm_risky": True})

    def test_a_posts_copy_never_pushes_or_deploys_through_loro(self) -> None:
        """REV10-A1: the seal lived only in the engine's environment; Loro's own push ran outside it."""
        from loro_api import team_posts

        env = Env()
        remote = env.root / "remoto.git"
        subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
        git(env.repo, "remote", "add", "origin", str(remote))
        team_posts.seal(env.repo)
        self.addCleanup(team_posts.unseal, env.repo)
        with env.tmp:
            with self.assertRaises(ToolError):
                _run_git_tool_sync(env.grant(allow_publish=True), {"action": "push", "confirm_risky": True})
            with self.assertRaises(ToolError):
                _run_project_action_sync(env.grant(allow_publish=True), {"action": "deploy", "confirm_risky": True})
            self.assertEqual(git(remote, "branch", "--list"), "")


if __name__ == "__main__":
    unittest.main()


class SearchConversationsTests(unittest.TestCase):
    def test_other_projects_chats_are_never_returned_as_a_fallback(self) -> None:
        from loro_api.mcp_tools import conversations_for_project

        with tempfile.TemporaryDirectory() as tmp:
            mine, other = Path(tmp).resolve() / "mio", Path(tmp).resolve() / "otro"
            mine.mkdir()
            other.mkdir()
            convs = [{"id": "1", "workdir": str(other), "title": "secreto del otro proyecto"},
                     {"id": "2", "workdir": str(mine / ".." / "mio"), "title": "mío"}]  # same folder, written differently
            self.assertEqual([c["id"] for c in conversations_for_project(convs, str(mine), 5)], ["2"])
            # before: with no match the whole list came back, the other project's chats included
            self.assertEqual(conversations_for_project(convs[:1], str(mine), 5), [])
            self.assertEqual(len(conversations_for_project(convs, "", 5)), 2)  # no project known: no filter
