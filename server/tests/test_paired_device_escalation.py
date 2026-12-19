"""A paired phone must not reach the master token, SSH keys or Loro's own data through the project routes.

Reproduces the steps of interno/sprints/final/competencia/02-conexion-seguridad.md (SEG-01) with a fake home folder.
"""

import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from asgi_client import request

from loro_api import workspace
from loro_api.config import ConfigManager
from loro_api.server import create_app


class PairedDeviceEscalationTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        (self.home / ".ssh").mkdir()
        (self.home / ".ssh" / "id_rsa").write_text("CLAVE-DE-PRUEBA", encoding="utf-8")
        (self.home / "proj").mkdir()
        (self.home / "proj" / "README.md").write_text("hola", encoding="utf-8")
        patcher = patch("pathlib.Path.home", return_value=self.home)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.cfg = ConfigManager(data_dir=self.home / "data")
        self.cfg.update({"default_workdir": str(self.home / "proj"), "projects_dirs": [str(self.home / "proj")]})
        self.master = self.cfg.config.api_token
        self.app = create_app(cfg_mgr=self.cfg)

    def pair(self, scope: str) -> str:
        _, code, _ = request(self.app, "POST", "/pair/code", token=self.master, body={"scope": scope})
        _, exchanged, _ = request(self.app, "POST", "/pair", body={"code": code["code"], "name": scope})
        return exchanged["token"]

    def test_full_device_cannot_read_ssh_keys_or_the_token(self) -> None:
        phone = self.pair("full")
        status, _, _ = request(self.app, "POST", "/projects/add", token=phone, body={"path": str(self.home)})
        self.assertEqual(status, 403)
        status, body, _ = request(
            self.app, "GET", f"/workspace/download?project={self.home / 'proj'}&path=../.ssh/id_rsa", token=phone,
        )
        self.assertNotEqual(status, 200)
        self.assertNotIn(b"CLAVE-DE-PRUEBA", body if isinstance(body, bytes) else str(body).encode())

    def test_readonly_device_cannot_read_the_config_with_the_token(self) -> None:
        reader = self.pair("readonly")
        status, body, _ = request(
            self.app, "GET", f"/workspace/text?project={self.home / 'proj'}&path=../data/config.json", token=reader,
        )
        self.assertNotEqual(status, 200)
        self.assertNotIn(self.master, str(body))

    def test_protected_paths_are_refused_even_when_the_folder_is_a_project(self) -> None:
        with self.assertRaises(workspace.WorkspaceForbidden):
            workspace.workspace_path(self.home, ".ssh/id_rsa")
        with self.assertRaises(workspace.WorkspaceForbidden):
            workspace.workspace_path(self.home, "data/config.json", write=True)

    def test_archiving_a_folder_leaves_credentials_out(self) -> None:
        with tempfile.TemporaryDirectory() as out:
            archive = Path(out) / "a.zip"
            # The folder above the fake home is the root: archiving the home folder would sweep ~/.ssh in.
            workspace.make_archive(self.home.parent, [self.home.name], archive)
            names = zipfile.ZipFile(archive).namelist()
        self.assertFalse(any(".ssh" in name for name in names), names)
        self.assertTrue(any(name.endswith("README.md") for name in names), names)

    def test_a_paired_device_cannot_reach_the_log_through_maintenance(self) -> None:
        reader, phone = self.pair("readonly"), self.pair("full")
        self.assertEqual(request(self.app, "GET", "/maintenance/diagnostics", token=reader)[0], 403)
        clean = {"category": "logs"}
        self.assertEqual(request(self.app, "POST", "/maintenance/clean", token=phone, body=clean)[0], 403)
        self.assertEqual(request(self.app, "POST", "/maintenance/clean", token=self.master, body=clean)[0], 200)

    def test_what_a_revoked_device_programmed_stops(self) -> None:
        phone = self.pair("full")
        subprocess.run(["git", "init", "-q", str(self.home / "proj")], check=True, capture_output=True)
        task = {"prompt": "revisa", "project": str(self.home / "proj"), "engine": "agy", "kind": "daily", "time": "09:00"}
        mine = request(self.app, "POST", "/schedules", token=self.master, body=task)[1]["id"]
        theirs = request(self.app, "POST", "/schedules", token=phone, body=task)[1]["id"]
        device = request(self.app, "GET", "/devices", token=self.master)[1]["devices"][0]["id"]
        self.assertEqual(request(self.app, "DELETE", f"/devices/{device}", token=self.master)[0], 200)
        tasks = request(self.app, "GET", "/schedules", token=self.master)[1]["tasks"]
        self.assertEqual({t["id"]: t["enabled"] for t in tasks}, {mine: True, theirs: False})

    def test_resuming_after_the_quota_is_a_task_that_stops_with_its_device(self) -> None:
        from datetime import datetime, timedelta
        phone = self.pair("full")
        subprocess.run(["git", "init", "-q", str(self.home / "proj")], check=True, capture_output=True)
        reset = (datetime.now().astimezone() + timedelta(hours=3)).isoformat(timespec="seconds")
        body = {"conversation_id": "abc", "engine": "agy", "project": str(self.home / "proj"), "reset_at": reset}
        status, task, _ = request(self.app, "POST", "/schedules/resume", token=phone, body=body)
        self.assertEqual(status, 200, task)
        self.assertEqual((task["resume"], task["conversation_id"], task["kind"]), (True, "abc", "once"))
        device = request(self.app, "GET", "/devices", token=self.master)[1]["devices"][0]["id"]
        request(self.app, "DELETE", f"/devices/{device}", token=self.master)
        tasks = request(self.app, "GET", "/schedules", token=self.master)[1]["tasks"]
        self.assertEqual({t["id"]: t["enabled"] for t in tasks}, {task["id"]: False})
        past = {**body, "reset_at": (datetime.now().astimezone() - timedelta(hours=3)).isoformat(timespec="seconds")}
        self.assertEqual(request(self.app, "POST", "/schedules/resume", token=self.master, body=past)[0], 400)

    def test_ordinary_project_still_works(self) -> None:
        phone = self.pair("full")
        status, _, _ = request(self.app, "POST", "/projects/add", token=phone, body={"path": str(self.home / "proj")})
        self.assertEqual(status, 200)


if __name__ == "__main__":
    unittest.main()


class ReadOnlyDeviceHidesSecretsTests(PairedDeviceEscalationTests):
    """SEC84-03/04/05/07 and FAB84-10: a device that only looks gets no secrets and changes nothing of the owner's."""

    def setUp(self) -> None:
        super().setUp()
        proj = self.home / "proj"
        (proj / ".env").write_text("TOKEN=secreto-env", encoding="utf-8")
        (proj / "tls.pem").write_text("secreto-pem", encoding="utf-8")
        subprocess.run(["git", "init", "-q", str(proj)], check=True)
        (proj / ".git" / "config").write_text("[remote]\n url = https://u:secreto-git@h/r\n", encoding="utf-8")

    def test_readonly_cannot_read_env_or_keys_but_full_and_owner_can(self) -> None:
        reader, phone = self.pair("readonly"), self.pair("full")
        proj = self.home / "proj"
        for name in (".env", "tls.pem"):
            self.assertEqual(request(self.app, "GET", f"/workspace/text?project={proj}&path={name}", token=reader)[0], 403)
            self.assertEqual(request(self.app, "GET", f"/workspace/download?project={proj}&path={name}", token=reader)[0], 403)
            self.assertEqual(request(self.app, "GET", f"/workspace/text?project={proj}&path={name}", token=phone)[0], 200)
        status, body, _ = request(self.app, "GET", f"/workspace/search?project={proj}&q=secreto&text=true", token=reader)
        self.assertEqual(status, 200)
        self.assertNotIn("secreto", str(body))

    def test_readonly_zip_leaves_secrets_out(self) -> None:
        with tempfile.TemporaryDirectory() as out:
            archive = Path(out) / "a.zip"
            workspace.make_archive(self.home, ["proj"], archive, hide_secrets=True)
            names = zipfile.ZipFile(archive).namelist()
        self.assertFalse(any(name.endswith((".env", ".pem")) for name in names), names)
        self.assertTrue(any(name.endswith("README.md") for name in names), names)

    def test_artifact_never_serves_git_config(self) -> None:
        reader = self.pair("readonly")
        path = self.home / "proj" / ".git" / "config"
        for token in (reader, self.master):
            status, body, _ = request(self.app, "GET", f"/fs/artifact?path={path}", token=token)
            self.assertEqual(status, 403)
            self.assertNotIn("secreto-git", str(body))

    def test_unknown_pairing_scope_is_read_only_and_says_so(self) -> None:
        _, code, _ = request(self.app, "POST", "/pair/code", token=self.master, body={"scope": "read-only"})
        self.assertEqual(code["scope"], "readonly")

    def test_a_full_device_cannot_silence_the_new_device_alert(self) -> None:
        phone = self.pair("full")
        _, listing, _ = request(self.app, "GET", "/devices", token=self.master)
        device_id = listing["devices"][-1]["id"]
        self.assertEqual(request(self.app, "POST", f"/notices/new-device/{device_id}/ack", token=phone)[0], 403)
        self.assertEqual(request(self.app, "POST", f"/notices/new-device/{device_id}/ack", token=self.master)[0], 200)
