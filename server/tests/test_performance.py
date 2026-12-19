"""Authenticated performance diagnostics and safe termination of owned idle engines."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from asgi_client import request

from loro_api.config import ConfigManager
from loro_api.performance import EngineProcesses
from loro_api.server import create_app


class PerformanceTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        cfg = ConfigManager(data_dir=Path(temporary.name))
        cfg.config.api_token = "owner-token"
        self.owner = cfg.config.api_token
        self.processes = EngineProcesses()
        with patch("loro_api.server.EngineProcesses", return_value=self.processes):
            self.app = create_app(cfg_mgr=cfg)

    def paired(self, scope: str) -> str:
        with patch("loro_api.routes.auth.pairing_address", return_value=("http://loro.local:8831", False, "")):
            status, code, _ = request(self.app, "POST", "/pair/code", token=self.owner, body={"scope": scope})
        self.assertEqual(status, 200)
        status, device, _ = request(self.app, "POST", "/pair", body={"code": code["code"], "name": "Test device"})
        self.assertEqual(status, 200)
        return device["token"]

    def engine(self) -> subprocess.Popen:
        process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(20)", "secret-argument"])
        def cleanup() -> None:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=5)
        self.addCleanup(cleanup)
        return process

    def test_only_authenticated_devices_read_metrics_and_scope_controls_actions(self) -> None:
        self.assertEqual(request(self.app, "GET", "/performance")[0], 401)
        child = self.engine()
        self.processes.record(child, "claude", {"conversation_id": "c-test"})
        for scope in ("readonly", "full"):
            with self.subTest(scope=scope):
                token = self.paired(scope)
                status, result, _ = request(self.app, "GET", "/performance", token=token)
                self.assertEqual(status, 200)
                self.assertGreater(result["server"]["rss_bytes"], 0)
                self.assertGreaterEqual(result["server"]["cpu_percent"], 0)
                self.assertEqual(result["memory_warning_bytes"], 2 * 1024**3)
                row, = result["engines"]
                self.assertEqual(set(row), {
                    "pid", "engine", "conversation_id", "rss_bytes", "cpu_percent",
                    "uptime_seconds", "started_at", "in_turn", "can_restart",
                })
                self.assertEqual((row["pid"], row["engine"], row["conversation_id"]), (child.pid, "claude", "c-test"))
                self.assertNotIn("secret-argument", str(result))
                self.assertFalse(row["can_restart"])
                self.assertEqual(request(self.app, "POST", f"/performance/restart-engine/{child.pid}", token=token)[0], 403)
                self.assertIsNone(child.poll())

    def test_owner_can_stop_an_owned_idle_process_only(self) -> None:
        child = self.engine()
        other = self.engine()
        runtime = {"active_proc": child, "conversation_id": None}
        self.processes.record(child, "claude", runtime)
        runtime["conversation_id"] = "turn-conversation"
        path = f"/performance/restart-engine/{child.pid}"
        def post(url: str) -> int:
            return request(self.app, "POST", url, token=self.owner)[0]
        self.assertEqual(post(f"/performance/restart-engine/{other.pid}"), 404)
        self.assertIsNone(other.poll())

        _, view, _ = request(self.app, "GET", "/performance", token=self.owner)
        row = next(r for r in view["engines"] if r["pid"] == child.pid)  # (the venv launcher on Windows adds a child process)
        self.assertEqual(row["conversation_id"], "turn-conversation")
        self.assertTrue(row["in_turn"])
        self.assertFalse(row["can_restart"])
        self.assertEqual(post(path), 409)
        self.assertIsNone(child.poll())

        runtime["active_proc"] = None
        _, view, _ = request(self.app, "GET", "/performance", token=self.owner)
        row = next(r for r in view["engines"] if r["pid"] == child.pid)
        self.assertFalse(row["in_turn"])
        self.assertTrue(row["can_restart"])
        self.assertEqual(post(f"{path}?started_at={row['started_at'] - 1}"), 404)
        self.assertIsNone(child.poll())
        self.assertEqual(post(f"{path}?started_at={row['started_at']}"), 200)
        self.assertNotEqual(child.wait(timeout=5), 0)
        self.assertEqual(post(path), 404)
