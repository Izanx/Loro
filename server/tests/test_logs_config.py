from __future__ import annotations

import logging
import os
import tempfile
import time
import unittest
from pathlib import Path

from asgi_client import request

from loro_api.config import ConfigManager, LogSettings
from loro_api.logging_setup import (
    PrivacyAndCategoryFilter,
    RingBufferHandler,
    apply_log_settings,
    clear_logs,
    mask_sensitive_text,
    prune_expired_logs,
)
from loro_api.server import create_app


class LoggingUnitTests(unittest.TestCase):
    def test_mask_sensitive_text_redacts_tokens_and_prompts(self) -> None:
        raw = "Authorization: Bearer super_secret_token_12345 token=abcdef123456 prompt='this is a very long secret user prompt text'"
        masked = mask_sensitive_text(raw)
        self.assertNotIn("super_secret_token_12345", masked)
        self.assertNotIn("abcdef123456", masked)
        self.assertNotIn("very long secret user prompt", masked)
        self.assertIn("Bearer ***", masked)

    def test_category_filter_respects_toggles(self) -> None:
        settings = LogSettings(categories={"http": False, "agents": True, "orchestrator": False, "client": False})
        flt = PrivacyAndCategoryFilter(settings)

        http_rec = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, "GET /health 200", None, None)
        client_rec = logging.LogRecord("loro-api", logging.WARNING, "", 0, "Cliente web [chat]: boom", None, None)
        orch_rec = logging.LogRecord("loro_api.orchestrator", logging.INFO, "", 0, "step", None, None)
        agent_rec = logging.LogRecord("loro-api", logging.INFO, "", 0, "Agente listo", None, None)

        self.assertFalse(flt.filter(http_rec))
        self.assertFalse(flt.filter(client_rec))
        self.assertFalse(flt.filter(orch_rec))
        self.assertTrue(flt.filter(agent_rec))

    def test_prune_expired_and_clear_logs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            log_file = Path(td) / "loro-api.log"
            old_backup = Path(td) / "loro-api.log.2"
            fresh_backup = Path(td) / "loro-api.log.1"
            log_file.write_text("active line\n", encoding="utf-8")
            old_backup.write_text("old line\n", encoding="utf-8")
            fresh_backup.write_text("fresh line\n", encoding="utf-8")
            old_ts = time.time() - 20 * 86400
            os.utime(old_backup, (old_ts, old_ts))

            removed = prune_expired_logs(log_file, retention_days=7)
            self.assertEqual(removed, 1)
            self.assertFalse(old_backup.exists())
            self.assertTrue(fresh_backup.exists())

            ring = RingBufferHandler()
            ring.lines.append("buffered")
            apply_log_settings(log_file, LogSettings(), ring)
            clear_logs(log_file, ring)
            self.assertEqual(len(ring.lines), 0)
            self.assertFalse(fresh_backup.exists())
            self.assertEqual(log_file.read_text(encoding="utf-8"), "")


class LogsApiTests(unittest.TestCase):
    def test_logs_config_download_and_clear_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg_mgr = ConfigManager(data_dir=Path(td))
            tok = cfg_mgr.config.api_token
            app = create_app(cfg_mgr=cfg_mgr)

            status, data, _ = request(app, "GET", "/api/setup/logs", token=tok)
            self.assertEqual(status, 200)
            self.assertIn("settings", data)
            self.assertIn("stats", data)
            self.assertEqual(data["settings"]["level"], "INFO")

            status, updated, _ = request(
                app,
                "PUT",
                "/api/setup/logs/config",
                token=tok,
                body={
                    "level": "WARNING",
                    "categories": {"http": False, "client": True},
                    "privacy_mask": False,
                    "max_file_mb": 5,
                    "backup_count": 7,
                    "retention_days": 30,
                },
            )
            self.assertEqual(status, 200)
            self.assertTrue(updated["ok"])
            self.assertEqual(updated["settings"]["level"], "WARNING")
            self.assertFalse(updated["settings"]["categories"]["http"])
            self.assertFalse(updated["settings"]["privacy_mask"])
            self.assertEqual(updated["settings"]["max_file_mb"], 5)
            self.assertEqual(updated["settings"]["backup_count"], 7)
            self.assertEqual(updated["settings"]["retention_days"], 30)

            reloaded = ConfigManager(data_dir=Path(td)).config.logs
            self.assertEqual(reloaded.level, "WARNING")
            self.assertEqual(reloaded.max_file_mb, 5)

            status, dl_text, headers = request(app, "GET", "/api/setup/logs/download", token=tok)
            self.assertEqual(status, 200)
            self.assertIn("loro-logs.txt", headers.get("content-disposition", ""))
            self.assertIsInstance(dl_text, (bytes, str))

            status, cleared, _ = request(app, "POST", "/api/setup/logs/clear", token=tok)
            self.assertEqual(status, 200)
            self.assertTrue(cleared["ok"])
            self.assertEqual(cleared["stats"]["ring_count"], 0)

    def test_paired_device_reads_logs_but_does_not_manage_them(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg_mgr = ConfigManager(data_dir=Path(td))
            master_tok = cfg_mgr.config.api_token
            app = create_app(cfg_mgr=cfg_mgr)

            def pair(scope: str) -> str:
                _, code, _ = request(app, "POST", "/pair/code", token=master_tok, body={"scope": scope})
                status, exchanged, _ = request(app, "POST", "/pair", body={"code": code["code"], "name": scope})
                self.assertEqual(status, 200)
                return exchanged["token"]

            phone = pair("full")
            status, data, _ = request(app, "GET", "/logs", token=phone)
            self.assertEqual(status, 200)
            self.assertFalse(data["can_manage"])
            self.assertEqual(request(app, "GET", "/logs/download", token=phone)[0], 200)
            for method, path in (("PUT", "/logs/config"), ("POST", "/logs/config"), ("POST", "/logs/clear")):
                status, _, _ = request(app, method, path, token=phone, body={"privacy_mask": False})
                self.assertEqual(status, 403, path)
            self.assertTrue(cfg_mgr.config.logs.privacy_mask)

            reader = pair("readonly")
            for path in ("/logs", "/logs/download"):
                self.assertEqual(request(app, "GET", path, token=reader)[0], 403, path)

            status, owner, _ = request(app, "GET", "/logs", token=master_tok)
            self.assertTrue(owner["can_manage"])


class CategoryNeverHidesProblemsTests(unittest.TestCase):
    def test_warnings_pass_with_their_category_off(self) -> None:
        settings = LogSettings()
        settings.categories["agents"] = False
        log_filter = PrivacyAndCategoryFilter(settings)

        def record(level: int) -> logging.LogRecord:
            return logging.LogRecord("loro-api", level, __file__, 1, "algo", (), None)

        self.assertFalse(log_filter.filter(record(logging.INFO)))
        self.assertTrue(log_filter.filter(record(logging.WARNING)))
        self.assertTrue(log_filter.filter(record(logging.ERROR)))


class QuotedSecretMaskingTests(unittest.TestCase):
    def test_json_and_dict_forms_are_masked(self) -> None:
        for sample in (
            '{"token": "abc123456789"}',
            "{'api_token': 'abc123456789'}",
            '{"password":"abc123456789"}',
            '"Authorization": "Bearer abc123456789"',
        ):
            self.assertNotIn("abc123456789", mask_sensitive_text(sample), sample)


if __name__ == "__main__":
    unittest.main()
