"""The Git buttons of the app, against a real temporary repository."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from urllib.parse import quote

from asgi_client import request
from posix_only import posix_only

from loro_api.config import ConfigManager
from loro_api.git_workspace import commit_rows, status_files
from loro_api.server import create_app


class ParserTests(unittest.TestCase):
    def test_status_with_rename_and_untracked(self) -> None:
        files = status_files("R  nuevo\0viejo\0?? ñandú con espacio.txt\0 M a\0")
        self.assertEqual((files[0]["path"], files[0]["previous_path"], files[0]["staged"]), ("nuevo", "viejo", True))
        self.assertTrue(files[1]["untracked"])
        self.assertEqual((files[2]["staged"], files[2]["unstaged"]), (False, True))

    def test_a_commit_without_message_is_still_listed(self) -> None:
        rows = commit_rows("aaa\0ana\x002026-01-01\0con asunto\0bbb\0ana\x002026-01-01\0\0")
        self.assertEqual([(r["id"], r["subject"]) for r in rows], [("aaa", "con asunto"), ("bbb", "")])
        self.assertEqual(commit_rows(""), [])


class GitEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        data = tempfile.TemporaryDirectory()
        repo = tempfile.TemporaryDirectory()
        self.addCleanup(data.cleanup)
        self.addCleanup(repo.cleanup)
        self.repo = Path(repo.name).resolve()
        self.cfg = ConfigManager(Path(data.name))
        # Git only works in folders the user opened: the repository is a project here.
        self.cfg.update({"projects_dirs": [str(self.repo)]})
        self.app = create_app(cfg_mgr=self.cfg)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.com")
        self.git("config", "user.name", "t")

    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True, text=True).stdout

    def call(self, method: str, url: str, **body: object) -> tuple[int, dict]:
        status, data, _ = request(self.app, method, url, token=self.cfg.config.api_token,
                                  body={"workdir": str(self.repo), **body} if method == "POST" else None)
        return status, data

    def status(self) -> dict:
        return self.call("GET", f"/git/workspace?workdir={quote(str(self.repo))}")[1]

    def write(self, name: str, content: str = "uno\n") -> Path:
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_stage_unstage_and_commit_from_an_empty_repository(self) -> None:
        self.write("a.txt")
        self.assertEqual(self.call("POST", "/git/commit", title="x")[0], 400)  # nothing staged
        self.assertEqual(self.call("POST", "/git/stage", path="a.txt", staged=True)[0], 200)
        self.assertEqual(self.call("POST", "/git/stage", path="a.txt", staged=False)[0], 200)
        self.assertTrue(self.status()["files"][0]["untracked"])
        self.call("POST", "/git/stage", path="a.txt", staged=True)
        self.assertEqual(self.call("POST", "/git/commit", title="  ")[0], 400)
        status, result = self.call("POST", "/git/commit", title="-primero", description="detalle")
        self.assertEqual(status, 200, result)
        after = self.status()
        self.assertEqual((after["files"], after["branch"], after["history"][0]["subject"]), ([], "main", "-primero"))

    def test_commit_only_takes_what_was_staged(self) -> None:
        self.write("si.txt")
        self.write("no.txt")
        self.call("POST", "/git/stage", path="si.txt", staged=True)
        self.call("POST", "/git/commit", title="uno")
        self.assertEqual([f["path"] for f in self.status()["files"]], ["no.txt"])

    @posix_only("file names with * in them")
    def test_stage_treats_the_name_literally(self) -> None:
        self.write("*.txt")
        self.write("otro.txt")
        self.call("POST", "/git/stage", path="*.txt", staged=True)
        self.assertEqual({f["path"]: f["staged"] for f in self.status()["files"]}, {"*.txt": True, "otro.txt": False})

    def test_revert_restores_tracked_and_removes_only_that_untracked_file(self) -> None:
        tracked = self.write("a.txt")
        self.git("add", "a.txt")
        self.git("commit", "-qm", "base")
        tracked.write_text("cambiado\n", encoding="utf-8")
        extra, keep = self.write("sobra.txt"), self.write("queda.txt")
        self.assertEqual(self.call("POST", "/git/revert", path="a.txt")[0], 200)
        self.assertEqual(tracked.read_text(encoding="utf-8"), "uno\n")
        self.assertEqual(self.call("POST", "/git/revert", path="sobra.txt")[0], 200)
        self.assertEqual((extra.exists(), keep.exists()), (False, True))

    def test_revert_and_restore_wait_while_an_agent_works_in_the_project(self) -> None:
        from unittest import mock

        from loro_api.run_slots import RunSlots

        tracked = self.write("a.txt")
        self.git("add", "a.txt")
        self.git("commit", "-qm", "base")
        tracked.write_text("cambiado\n", encoding="utf-8")
        with mock.patch.object(RunSlots, "project_busy", return_value=True):
            self.assertEqual(self.call("POST", "/git/revert", path="a.txt")[0], 409)
            self.assertEqual(self.call("POST", "/turns/restore", conversation_id="c", index=0)[0], 409)
        self.assertEqual(tracked.read_text(encoding="utf-8"), "cambiado\n")

    def test_revert_refuses_dangerous_paths(self) -> None:
        self.write("dir/a.txt")
        for path in (".", "", "../fuera", "/etc/hosts", ".git/config", ".GIT/config", "dir"):
            self.assertGreaterEqual(self.call("POST", "/git/revert", path=path)[0], 400, path)
        self.assertTrue((self.repo / "dir" / "a.txt").exists())
        self.assertTrue((self.repo / ".git" / "config").exists())

    def test_branch_names_and_commit_ids_are_validated(self) -> None:
        self.write("a")
        self.git("add", "a")
        self.git("commit", "-qm", "base")
        for name in ("-f", "--orphan", "mal..nombre", ""):
            self.assertEqual(self.call("POST", "/git/branch", branch=name, create=True)[0], 400, name)
        self.assertEqual(self.call("POST", "/git/branch", branch="nueva", create=True)[0], 200)
        self.assertEqual(self.status()["branch"], "nueva")
        for commit in ("HEAD", "--all", "zzzzzzz"):
            self.assertEqual(self.call("GET", f"/git/commit-files?commit={commit}")[0], 400, commit)


if __name__ == "__main__":
    unittest.main()
