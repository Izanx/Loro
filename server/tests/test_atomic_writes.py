"""Tests for B1: atomic writes of config.json and state.json."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from loro_api.config import ConfigManager, atomic_write_text


class AtomicWriteTests(unittest.TestCase):
    def test_interrupted_write_preserves_previous_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "state.json"
            original = json.dumps({"engine": "claude", "turns": 5})
            atomic_write_text(target, original, mode=0o600)

            class Boom(RuntimeError):
                pass

            def failing_replace(_src: Path, _dst: Path) -> None:
                raise Boom("simulated crash before replace")

            with (
                patch("loro_api.config.os.replace", side_effect=failing_replace),
                self.assertRaises(Boom),
            ):
                atomic_write_text(target, '{"corrupt":', mode=0o600)

            self.assertEqual(target.read_text(encoding="utf-8"), original)
            leftovers = list(Path(tmp).glob(".*.tmp"))
            self.assertEqual(leftovers, [])

    def test_config_save_is_atomic_and_0600(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mgr = ConfigManager(Path(tmp))
            cfg = mgr.config
            original_token = cfg.api_token
            self.assertTrue((Path(tmp) / "config.json").is_file())
            if os.name == "posix":
                self.assertEqual((Path(tmp) / "config.json").stat().st_mode & 0o777, 0o600)

            with (
                patch("loro_api.config.os.replace", side_effect=OSError("disk full")),
                self.assertRaises(OSError),
            ):
                mgr.update({"port": 9999})

            reloaded = ConfigManager(Path(tmp)).config
            self.assertEqual(reloaded.api_token, original_token)
            self.assertNotEqual(reloaded.port, 9999)


if __name__ == "__main__":
    unittest.main()
