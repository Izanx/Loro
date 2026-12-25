"""The full-screen viewer reads images of opened projects and uploads, and nothing else."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import quote

from asgi_client import request
from posix_only import needs_symlinks

from loro_api.config import ConfigManager
from loro_api.server import UPLOAD_PREFIX, create_app, get_temp_dir

PNG = b"\x89PNG\r\n\x1a\n"


class FsImageTests(unittest.TestCase):
    @needs_symlinks()
    def test_only_images_of_opened_projects_and_uploads(self) -> None:
        folders = [tempfile.TemporaryDirectory() for _ in range(2)]
        for folder in folders:
            self.addCleanup(folder.cleanup)
        data, home = (Path(f.name).resolve() for f in folders)
        patcher = mock.patch.dict("os.environ", {"HOME": str(home), "USERPROFILE": str(home)})
        patcher.start()
        self.addCleanup(patcher.stop)
        project = home / "proj"
        (project / "docs").mkdir(parents=True)
        for file in (project / "docs/shot.png", project / "notes.txt", home / "private.png"):
            file.write_bytes(PNG)
        (project / "link.png").symlink_to(home / "private.png")
        upload = get_temp_dir() / f"{UPLOAD_PREFIX}test_fs_image.png"
        upload.write_bytes(PNG)
        self.addCleanup(upload.unlink)
        cfg = ConfigManager(data)
        cfg.config.projects_dirs = [str(project)]
        cfg.config.default_workdir = str(home)  # the home folder as default workdir opens nothing
        app = create_app(cfg_mgr=cfg)

        def status(path: object, extra: str = "") -> int:
            url = f"/fs/image?path={quote(str(path))}{extra}"
            return request(app, "GET", url, token=cfg.config.api_token)[0]

        self.assertEqual(status(project / "docs/shot.png"), 200)
        self.assertEqual(status("docs/shot.png", f"&project={quote(str(project))}"), 200)
        self.assertEqual(status(upload), 200)
        self.assertEqual(status(project / "notes.txt"), 403)
        if not str(home).startswith("/tmp/"):  # images under /tmp are allowed on purpose (agents write there)
            self.assertEqual(status(home / "private.png"), 403)
        if not str(home).startswith("/tmp/"):  # the link points into /tmp, where images are allowed
            self.assertEqual(status(project / "link.png"), 403)
        self.assertEqual(status(project / "missing.png"), 404)
        if os.name == "posix":  # what an agent saved in /tmp and then looked at
            with tempfile.TemporaryDirectory(dir="/tmp") as scratch:
                (Path(scratch) / "capture.png").write_bytes(PNG)
                (Path(scratch) / "capture.txt").write_bytes(PNG)
                self.assertEqual(status(Path(scratch) / "capture.png"), 200)
                self.assertEqual(status(Path(scratch) / "capture.txt"), 403)


if __name__ == "__main__":
    unittest.main()
