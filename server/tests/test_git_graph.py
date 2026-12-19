"""«Repository» tab (REPO-2): the lane graph, a commit in detail and the side list, on a real repository."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from urllib.parse import quote

from asgi_client import request

from loro_api import git_graph
from loro_api.config import ConfigManager
from loro_api.server import create_app


class LaneTests(unittest.TestCase):
    def test_a_branch_that_leaves_and_comes_back_uses_a_second_lane(self) -> None:
        # merge ← (main: m2) and (feature: f1), both from base
        commits = [
            {"id": "merge", "parents": ["m2", "f1"]},
            {"id": "f1", "parents": ["base"]},
            {"id": "m2", "parents": ["base"]},
            {"id": "base", "parents": []},
        ]
        width = git_graph.lanes(commits)
        self.assertEqual(width, 2)
        merge, f1, m2, base = commits
        self.assertEqual((merge["lane"], f1["lane"], m2["lane"], base["lane"]), (0, 1, 0, 0))
        self.assertEqual(merge["down"], [[0, 0, merge["color"]], [0, 1, f1["color"]]])
        self.assertEqual(f1["up"], [[0, 0, merge["color"]], [1, 1, f1["color"]]])
        # Both lanes wait for «base» and meet on its dot.
        self.assertEqual(sorted(segment[:2] for segment in base["up"]), [[0, 0], [1, 0]])
        self.assertEqual(base["down"], [])

    def test_labels_of_the_decoration(self) -> None:
        refs = git_graph.parse_refs("HEAD -> main, origin/main, origin/HEAD, tag: v1, feature")
        self.assertEqual(refs, [{"name": "main", "kind": "head"}, {"name": "origin/main", "kind": "remote"},
                                {"name": "v1", "kind": "tag"}, {"name": "feature", "kind": "branch"}])


class RepositoryEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        data = tempfile.TemporaryDirectory()
        repo = tempfile.TemporaryDirectory()
        self.addCleanup(data.cleanup)
        self.addCleanup(repo.cleanup)
        self.repo = Path(repo.name).resolve()
        self.cfg = ConfigManager(Path(data.name))
        self.cfg.update({"projects_dirs": [str(self.repo)]})
        self.app = create_app(cfg_mgr=self.cfg)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.com")
        self.git("config", "user.name", "Ana")
        self.commit("a.txt", "uno\n", "primero")
        self.git("switch", "-q", "-c", "feature")
        self.commit("b.txt", "dos\n", "en la rama")
        self.git("switch", "-q", "main")
        self.commit("a.txt", "uno\ntres\n", "en main")
        self.git("merge", "-q", "--no-ff", "-m", "junta", "feature")
        self.git("tag", "v1")

    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True, text=True).stdout

    def commit(self, name: str, text: str, message: str) -> None:
        (self.repo / name).write_text(text, encoding="utf-8")
        self.git("add", name)
        self.git("commit", "-q", "-m", message)

    def get(self, url: str, **query: str) -> tuple[int, dict]:
        args = "&".join(f"{key}={quote(value)}" for key, value in {"workdir": str(self.repo), **query}.items())
        status, data, _ = request(self.app, "GET", f"{url}?{args}", token=self.cfg.config.api_token)
        return status, data

    def post(self, path: str, **body: object) -> tuple[int, dict]:
        status, data, _ = request(self.app, "POST", path, token=self.cfg.config.api_token,
                                  body={"workdir": str(self.repo), **body})
        return status, data

    def test_history_with_graph_detail_and_diff(self) -> None:
        status, history = self.get("/git/history")
        self.assertEqual(status, 200)
        subjects = [c["subject"] for c in history["commits"]]
        self.assertEqual(subjects[0], "junta")
        self.assertEqual(history["width"], 2)
        top = history["commits"][0]
        self.assertIn({"name": "main", "kind": "head"}, top["refs"])
        self.assertIn({"name": "v1", "kind": "tag"}, top["refs"])
        branch = next(c for c in history["commits"] if c["subject"] == "en la rama")
        status, detail = self.get("/git/commit", commit=branch["id"])
        self.assertEqual(status, 200)
        self.assertEqual((detail["author"], detail["subject"]), ("Ana", "en la rama"))
        self.assertEqual(detail["files"], [{"status": "A", "previous_path": "", "path": "b.txt",
                                            "additions": 1, "deletions": 0}])
        status, diff = self.get("/git/commit-diff", commit=branch["id"], path="b.txt")
        self.assertIn("+dos", diff["diff"])
        first = history["commits"][-1]
        self.assertEqual(self.get("/git/commit", commit=first["id"])[1]["files"][0]["path"], "a.txt")
        self.assertEqual(self.get("/git/commit", commit="nope")[0], 400)

    def test_side_list_and_branch_actions(self) -> None:
        status, repo = self.get("/git/repository")
        self.assertEqual(status, 200)
        self.assertEqual(repo["branch"], "main")
        self.assertEqual({b["name"] for b in repo["branches"]}, {"main", "feature"})
        self.assertEqual(repo["tags"][0]["name"], "v1")
        main = next(b for b in repo["branches"] if b["name"] == "main")
        self.assertEqual((main["subject"], main["author"]), ("junta", "Ana"))
        self.assertEqual((repo["remotes"], repo["fetched_at"]), ([], ""))
        first = self.get("/git/history")[1]["commits"][-1]["id"]
        self.assertEqual(self.post("/git/branch/at", name="viejo", commit=first)[0], 200)
        self.assertIn("viejo", self.git("branch"))
        self.assertEqual(self.post("/git/branch/delete", name="feature")[0], 200)  # already merged
        self.assertEqual(self.post("/git/branch/delete", name="main")[0], 400)  # the current one
        self.assertEqual(self.post("/git/branch/at", name="-x", commit=first)[0], 400)


if __name__ == "__main__":
    unittest.main()
