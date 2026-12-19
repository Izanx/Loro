"""CAP-23: the artifacts of a project are kept as references and listed from any conversation."""

import json
import stat
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from asgi_client import request
from posix_only import posix_only

from loro_api.artifact_gallery import ArtifactGallery
from loro_api.config import ConfigManager
from loro_api.run_service import RunService
from loro_api.server import create_app


class StoreTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.file = self.dir / "plan.md"
        self.file.write_text("hola", encoding="utf-8")
        self.store = ArtifactGallery(self.dir / "gallery.json", limit=3)

    @posix_only("0600 permission bits")
    def test_newest_first_without_duplicates_and_private(self) -> None:
        self.store.record("/p", str(self.file), "plan.md", "c1", "agy", at=100)
        other = self.dir / "b.md"
        other.write_text("x", encoding="utf-8")
        self.store.record("/p", str(other), "b.md", "c2", "agy", at=200)
        self.assertEqual([r["name"] for r in self.store.listing("/p")], ["b.md", "plan.md"])
        self.store.record("/p", str(self.file), "plan.md", "c3", "agy", at=300)  # same path: moves up
        rows = self.store.listing("/p")
        self.assertEqual([r["name"] for r in rows], ["plan.md", "b.md"])
        self.assertEqual((rows[0]["conversation_id"], rows[0]["updated_at"], rows[0]["size"]), ("c3", 300, 4))
        self.assertEqual(stat.S_IMODE((self.dir / "gallery.json").stat().st_mode), 0o600)
        self.assertEqual(self.store.listing("/other"), [])
        self.assertNotIn("hola", (self.dir / "gallery.json").read_text(encoding="utf-8"))  # the reference only

    def test_limit_keeps_the_most_recent_of_each_project(self) -> None:
        for n in range(5):
            self.store.record("/p", f"/x/{n}.md", at=n + 1)
        self.store.record("/q", "/x/q.md", at=1)
        self.assertEqual([r["name"] for r in self.store.listing("/p")], ["4.md", "3.md", "2.md"])
        self.assertEqual(len(self.store.listing("/q")), 1)

    def test_a_missing_file_is_marked_and_removal_keeps_the_file(self) -> None:
        self.store.record("/p", str(self.file), "plan.md")
        self.store.record("/p", str(self.dir / "gone.md"), "gone.md", at=1)
        rows = {r["name"]: r for r in self.store.listing("/p")}
        self.assertEqual((rows["plan.md"]["exists"], rows["gone.md"]["exists"], rows["gone.md"]["size"]), (True, False, 0))
        self.assertTrue(self.store.remove(rows["plan.md"]["id"]))
        self.assertFalse(self.store.remove(rows["plan.md"]["id"]))
        self.assertTrue(self.file.exists())
        self.assertEqual([r["name"] for r in self.store.listing("/p")], ["gone.md"])

    def test_a_corrupt_file_starts_empty(self) -> None:
        (self.dir / "gallery.json").write_text("{nope", encoding="utf-8")
        self.assertEqual(self.store.listing("/p"), [])
        self.store.record("/p", "/x/a.md")
        self.assertEqual(len(self.store.listing("/p")), 1)

    def test_the_run_keeps_artifact_events_of_its_project_and_conversation(self) -> None:
        service = SimpleNamespace(artifacts=self.store)
        slot = SimpleNamespace(origin="/p", conversation_id="c9", engine="agy")
        RunService._keep_artifact(service, slot, {"type": "artifact", "path": str(self.file), "name": "plan.md"})  # type: ignore[arg-type]
        RunService._keep_artifact(service, slot, {"type": "artifact", "path": ""})  # type: ignore[arg-type]
        rows = self.store.listing("/p")
        self.assertEqual([(r["name"], r["conversation_id"], r["engine"]) for r in rows], [("plan.md", "c9", "agy")])


class RouteTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        patcher = patch("pathlib.Path.home", return_value=self.home)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.project = self.home / "projects" / "demo"
        self.project.mkdir(parents=True)
        self.cfg = ConfigManager(data_dir=self.home / "data")
        self.cfg.config.projects_dirs = [str(self.home / "projects")]
        self.master = self.cfg.config.api_token
        self.app = create_app(cfg_mgr=self.cfg)
        self.file = self.home / "doc.md"
        self.file.write_text("contenido", encoding="utf-8")
        self.gallery = ArtifactGallery(self.cfg.data_dir / "artifact_gallery.json")

    def call(self, method: str, url: str, token: str = "", body: Any = None) -> tuple[int, Any]:
        status, payload, _ = request(self.app, method, url, token=token or self.master, body=body)
        return status, payload

    def test_list_delete_and_the_file_stays(self) -> None:
        self.gallery.record(str(self.project), str(self.file), "doc.md", "c1", "agy", at=10)
        status, out = self.call("GET", f"/artifacts?workdir={self.project}")
        self.assertEqual(status, 200)
        (row,) = out["artifacts"]
        self.assertEqual((row["name"], row["conversation_id"], row["exists"], row["size"]), ("doc.md", "c1", True, 9))
        self.assertEqual(self.call("DELETE", f"/artifacts/{row['id']}")[0], 200)
        self.assertEqual(self.call("GET", f"/artifacts?workdir={self.project}")[1]["artifacts"], [])
        self.assertTrue(self.file.exists())
        self.assertEqual(self.call("DELETE", f"/artifacts/{row['id']}")[0], 404)

    def test_an_unregistered_project_is_refused(self) -> None:
        stranger = self.home / "elsewhere"
        stranger.mkdir()
        self.gallery.record(str(stranger), str(self.file), "doc.md")
        self.assertEqual(self.call("GET", f"/artifacts?workdir={stranger}")[0], 403)
        (entry,) = self.gallery.listing(str(stranger))
        self.assertEqual(self.call("DELETE", f"/artifacts/{entry['id']}")[0], 403)
        self.assertEqual(len(self.gallery.listing(str(stranger))), 1)

    def test_a_read_only_device_reads_but_cannot_remove(self) -> None:
        self.gallery.record(str(self.project), str(self.file), "doc.md")
        _, code = self.call("POST", "/pair/code", body={"scope": "readonly"})
        _, issued, _ = request(self.app, "POST", "/pair", body={"code": code["code"], "name": "tablet"})
        token = issued["token"]
        status, out = self.call("GET", f"/artifacts?workdir={self.project}", token=token)
        self.assertEqual(status, 200)
        self.assertEqual(self.call("DELETE", f"/artifacts/{out['artifacts'][0]['id']}", token=token)[0], 403)
        self.assertEqual(len(self.gallery.listing(str(self.project))), 1)
        self.assertEqual(json.loads((self.cfg.data_dir / "artifact_gallery.json").read_text(encoding="utf-8"))[0]["path"], str(self.file))

    def test_it_needs_a_key(self) -> None:
        status, _, _ = request(self.app, "GET", f"/artifacts?workdir={self.project}")
        self.assertEqual(status, 401)


if __name__ == "__main__":
    unittest.main()
