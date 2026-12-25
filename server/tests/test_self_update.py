"""Loro updating itself: where the new version comes from, who may ask for it and when it goes ahead."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from asgi_client import request

from loro_api import updates
from loro_api.config import ConfigManager
from loro_api.server import create_app

REPOSITORY = "https://github.com/Izanx/Loro.git"


class VersionsAndAddressesTests(unittest.TestCase):
    def test_plain_and_prefixed_tags_are_server_releases(self) -> None:
        listing = "a\trefs/tags/v0.8.0\nb\trefs/tags/server-v0.8.1\nc\trefs/tags/v0.9.0\nd\trefs/tags/app-v0.3.0\n"
        self.assertEqual(updates.releases_from_tags(listing),
                         {"server": "0.9.0", "app": "0.3.0", "server_tag": "v0.9.0"})

    def test_only_a_github_repository_gives_a_download_address(self) -> None:
        self.assertEqual(updates.github_archive_url(REPOSITORY, "v0.8.1"),
                         "https://github.com/Izanx/Loro/archive/refs/tags/v0.8.1.zip")
        self.assertEqual(updates.github_archive_url("https://github.com/Izanx/Loro", "server-v1.0.0"),
                         "https://github.com/Izanx/Loro/archive/refs/tags/server-v1.0.0.zip")
        self.assertEqual(updates.github_archive_url("https://git.example.net/Izanx/Loro.git", "v1.0.0"), "")
        self.assertEqual(updates.github_archive_url("git@github.com:Izanx/Loro.git", "v1.0.0"), "")
        self.assertEqual(updates.github_archive_url(REPOSITORY, "v1.0.0/../x"), "")  # a tag cannot change the address

    def test_a_source_checkout_does_not_update_itself(self) -> None:
        self.assertFalse(updates.can_self_update())

    def test_the_update_runs_pip_with_the_servers_own_python(self) -> None:
        done = mock.Mock(returncode=0, stdout="Successfully installed loro-server-0.8.1\n", stderr="")
        with mock.patch.object(updates.subprocess, "run", return_value=done) as run:
            ok, output = updates.run_server_update("https://github.com/Izanx/Loro/archive/refs/tags/v0.8.1.zip")
        self.assertTrue(ok)
        self.assertIn("installed", output)
        command = run.call_args.args[0]
        self.assertEqual(command[1:4], ["-m", "pip", "install"])
        self.assertEqual(command[-1], "https://github.com/Izanx/Loro/archive/refs/tags/v0.8.1.zip")


class RouteTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.cfg = ConfigManager(Path(folder.name))
        self.app = create_app(cfg_mgr=self.cfg)
        self.token = self.cfg.config.api_token

    def post(self) -> tuple[int, object]:
        status, body, _ = request(self.app, "POST", "/updates/server", token=self.token)
        return status, body

    def patches(self, *, newer: bool = True, itself: bool = True):  # type: ignore[no-untyped-def]
        latest = "99.0.0" if newer else "0.0.1"
        releases = ({"server": latest, "server_tag": f"v{latest}"}, "", "")
        return (mock.patch("loro_api.routes.tools.read_releases", return_value=releases),
                mock.patch("loro_api.routes.tools.can_self_update", return_value=itself))

    def test_the_view_says_whether_it_can_update_and_defaults_to_the_public_repository(self) -> None:
        read, itself = self.patches()
        with read, itself:
            _, view, _ = request(self.app, "GET", "/updates", token=self.token)
        self.assertEqual(view["repository"], REPOSITORY)
        self.assertTrue(view["server"]["update_available"])
        self.assertTrue(view["server"]["can_self_update"])
        self.assertFalse(view["server"]["auto_update"])

    def test_an_installation_that_cannot_update_itself_is_told_so(self) -> None:
        read, itself = self.patches(itself=False)
        with read, itself:
            status, body = self.post()
        self.assertEqual(status, 409)
        self.assertTrue("cannot update itself" in str(body) or "no puede actualizarse sola" in str(body), body)

    def test_nothing_happens_when_loro_is_up_to_date(self) -> None:
        read, itself = self.patches(newer=False)
        with read, itself, mock.patch("loro_api.routes.tools.run_server_update") as run:
            status, _ = self.post()
        self.assertEqual(status, 409)
        run.assert_not_called()

    def test_the_new_version_is_installed_from_the_tag_and_the_restart_is_scheduled(self) -> None:
        read, itself = self.patches()
        with read, itself, mock.patch("loro_api.routes.tools.run_server_update", return_value=(True, "done")) as run, \
                mock.patch("loro_api.routes.tools.self_restart.restart_process") as restart:
            status, body = self.post()
        self.assertEqual((status, body["ok"], body["restarting"]), (200, True, True))
        run.assert_called_once_with("https://github.com/Izanx/Loro/archive/refs/tags/v99.0.0.zip")
        restart.assert_not_called()  # it runs a moment later, after the answer has gone

    def test_a_failed_install_does_not_restart(self) -> None:
        read, itself = self.patches()
        with read, itself, mock.patch("loro_api.routes.tools.run_server_update", return_value=(False, "no network")):
            status, body = self.post()
        self.assertEqual((status, body["ok"], body["restarting"]), (200, False, False))

    def test_a_paired_phone_cannot_ask_for_the_update(self) -> None:
        code = request(self.app, "POST", "/pair/code", token=self.token, body={"scope": "full"}, ip="127.0.0.1")[1]["code"]
        paired = request(self.app, "POST", "/pair", body={"code": code, "name": "phone"})[1]
        read, itself = self.patches()
        with read, itself:
            status, _, _ = request(self.app, "POST", "/updates/server", token=paired["token"], ip="203.0.113.9")
        self.assertEqual(status, 403)

    def test_the_automatic_update_is_off_until_the_owner_turns_it_on(self) -> None:
        read, itself = self.patches()
        with read, itself, mock.patch("loro_api.routes.tools.run_server_update", return_value=(True, "ok")) as run:
            import asyncio
            self.assertFalse(asyncio.run(self.app.state.auto_update_once()))
            run.assert_not_called()
            self.cfg.update({"auto_update": True})
            self.assertTrue(asyncio.run(self.app.state.auto_update_once()))
            run.assert_called_once()


class RestartTests(unittest.TestCase):
    def test_a_supervised_server_leaves_with_a_failure_code_so_that_the_supervisor_starts_it(self) -> None:
        from loro_api import self_restart
        with mock.patch.dict("os.environ", {"INVOCATION_ID": "x", "SYSTEMD_EXEC_PID": ""}), \
                mock.patch.object(self_restart.os, "_exit") as leave:
            self_restart.restart_process()
        leave.assert_called_once_with(self_restart.RESTART_EXIT_CODE)

    def test_a_terminal_of_a_linux_desktop_is_not_a_supervisor(self) -> None:
        """Its shell inherits INVOCATION_ID from the terminal's own service: Loro would leave and nobody would start it."""
        from loro_api import self_restart
        for started, expected in (("1", False), (str(os.getpid()), True), (str(os.getppid()), True), ("", True)):
            with self.subTest(started=started), mock.patch.dict(
                    "os.environ", {"INVOCATION_ID": "x", "SYSTEMD_EXEC_PID": started, "XPC_SERVICE_NAME": ""}):
                self.assertEqual(self_restart.supervised(), expected)

    def test_an_unsupervised_server_starts_a_helper_and_leaves_cleanly(self) -> None:
        from loro_api import self_restart
        with mock.patch.dict("os.environ", {}, clear=False) as env:
            env.pop("INVOCATION_ID", None)
            env.pop("XPC_SERVICE_NAME", None)
            with mock.patch.object(self_restart, "spawn_helper") as helper, mock.patch.object(self_restart.os, "_exit") as leave:
                self_restart.restart_process()
        helper.assert_called_once()
        leave.assert_called_once_with(0)


if __name__ == "__main__":
    unittest.main()
