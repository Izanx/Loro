"""Tests for OpenCodeAdapter OpenRouter usage reporting."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from loro_api.adapters.opencode import (
    OpenCodeAdapter,
    _parse_openrouter_usage,
    _read_openrouter_key,
)
from loro_api.config import ServerConfig


class OpenCodeUsageTests(unittest.TestCase):
    def test_parses_budgeted_openrouter_key(self) -> None:
        payload = {
            "data": {
                "limit": 50,
                "limit_remaining": 40.0,
                "limit_reset": "daily",
                "usage": 10.0,
                "effective_budget": {"resets_at": "2026-12-09T00:00:00.000Z"},
            }
        }
        items = _parse_openrouter_usage(payload)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["window"], "1d")
        self.assertEqual(items[0]["remaining_percent"], 80)
        self.assertEqual(items[0]["reset_at"], "2026-12-09T00:00:00.000Z")
        self.assertIn("$40.00", items[0]["group"])

    def test_parses_unlimited_openrouter_key(self) -> None:
        payload = {"data": {"limit": None, "limit_remaining": None, "usage": 1.25}}
        items = _parse_openrouter_usage(payload)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["remaining_percent"], 100)
        self.assertIn("$1.25", items[0]["group"])

    def test_reads_auth_json_or_returns_empty(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            auth = Path(td) / "opencode" / "auth.json"
            auth.parent.mkdir(parents=True)
            auth.write_text(json.dumps({"openrouter": {"type": "api", "key": "sk-or-test"}}), encoding="utf-8")
            with patch.dict("os.environ", {"XDG_DATA_HOME": td}, clear=False):
                self.assertEqual(_read_openrouter_key(), "sk-or-test")
                with patch("loro_api.adapters.opencode._fetch_openrouter_usage", return_value=[{"group": "OpenRouter", "window": "1d", "remaining_percent": 99, "reset_at": ""}]):
                    res = asyncio.run(OpenCodeAdapter().get_usage(ServerConfig()))
                    self.assertEqual(res[0]["remaining_percent"], 99)


if __name__ == "__main__":
    unittest.main()
