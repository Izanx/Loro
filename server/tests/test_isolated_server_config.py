"""C-50: the isolated test servers start with every engine on the fake one, never a real engine."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from posix_only import posix_only

from loro_api import engine_manifests
from loro_api.config import ConfigManager
from loro_api.engine_setup import resolve_engine_bin

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from isolated_server_config import FAKE_ENGINE, isolated_config  # noqa: E402

OWN_FAKES = {f"LORO_{engine_id.upper()}_BIN" for engine_id in engine_manifests.ids()}


class IsolatedServerConfigTest(unittest.TestCase):
    def _load(self, env: dict[str, str]) -> ConfigManager:
        clean = {k: v for k, v in os.environ.items() if k not in OWN_FAKES and k != "AGY_BIN"}
        with mock.patch.dict(os.environ, {**clean, **env}, clear=True):
            cfg = isolated_config("token", "/tmp/work")
        data = Path(tempfile.mkdtemp())
        (data / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
        return ConfigManager(data)

    @posix_only("scripts/fake_engine.sh (a shell script)")
    def test_every_engine_resolves_to_the_fake(self) -> None:
        manager = self._load({})
        for engine_id in engine_manifests.ids():
            self.assertEqual(resolve_engine_bin(engine_id, manager.config), str(FAKE_ENGINE.resolve()), engine_id)
        self.assertTrue(manager.config.onboarding_completed)

    def test_a_test_can_bring_its_own_fake(self) -> None:
        manager = self._load({"LORO_CLAUDE_BIN": "/tmp/my-fake-claude"})
        self.assertEqual(manager.config.engine("claude").bin, "/tmp/my-fake-claude")
        self.assertEqual(manager.config.engine("agy").bin, str(FAKE_ENGINE))

    @posix_only("scripts/fake_engine.sh (a shell script)")
    def test_fake_engine_answers_version_and_fails_turns(self) -> None:
        version = subprocess.run([str(FAKE_ENGINE), "--version"], capture_output=True, text=True, check=False)
        self.assertEqual(version.returncode, 0)
        turn = subprocess.run([str(FAKE_ENGINE), "-p", "hola"], capture_output=True, text=True, check=False)
        self.assertNotEqual(turn.returncode, 0)
        self.assertIn("no real engines", turn.stderr)


if __name__ == "__main__":
    unittest.main()
