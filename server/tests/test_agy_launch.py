"""ORC-12 y ORC-14: agy no revienta si no arranca, y valores que empiezan por «-» no llegan como opciones."""

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

from test_executor_permissions import RECORDER, context

from loro_api.adapters.agy import AgyAdapter
from loro_api.config import ConfigManager


class AgyLaunchTest(unittest.IsolatedAsyncioTestCase):
    async def run_agy(self, binary: str | None, **kwargs: Any) -> tuple[list[dict[str, Any]], list[str]]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            seen = root / "argv.json"
            script = root / "agy"
            script.write_text(f"#!{sys.executable}\n" + RECORDER.format(str(seen)), encoding="utf-8")
            script.chmod(0o755)
            cfg = ConfigManager(root / "data")
            cfg.config.engine("agy").bin = binary if binary is not None else str(script)
            state: dict[str, Any] = {"engine": "agy", "workdir": str(root), "safe_mode": False}
            adapter = AgyAdapter()
            events = [e async for e in adapter.stream_prompt(ctx=context(cfg, state, {}), prompt="hola", mode="auto", **kwargs)]
            argv = json.loads(seen.read_text(encoding="utf-8")) if seen.exists() else []
            return events, argv

    async def test_a_program_that_cannot_start_is_an_error_event_not_an_exception(self) -> None:
        events, _ = await asyncio.wait_for(self.run_agy("/no/existe/agy"), 20)
        self.assertEqual(events[-1]["type"], "error")

    async def test_values_that_look_like_options_are_not_passed_on(self) -> None:
        _, argv = await asyncio.wait_for(self.run_agy(None, model="--evil", conversation_id="--also"), 20)
        self.assertIn("-p", argv)  # it did start
        self.assertNotIn("--evil", argv)
        self.assertNotIn("--also", argv)
        self.assertNotIn("--conversation", argv)


if __name__ == "__main__":
    unittest.main()
