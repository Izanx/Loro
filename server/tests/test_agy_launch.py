"""ORC-12 y ORC-14: agy no revienta si no arranca, y valores que empiezan por «-» no llegan como opciones."""

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

from fakes import python_program
from test_executor_permissions import RECORDER, context

from loro_api.adapters.agy import AgyAdapter
from loro_api.config import ConfigManager


class AgyLaunchTest(unittest.IsolatedAsyncioTestCase):
    async def run_agy(self, binary: str | None, **kwargs: Any) -> tuple[list[dict[str, Any]], list[str]]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            seen = root / "argv.json"
            script = python_program(root, "agy", RECORDER.format(str(seen)))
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

    async def test_a_limit_after_some_words_still_ends_the_turn_as_an_error(self) -> None:
        limit = "Your AI credits balance is too low to continue."
        lines = [{"event": "init", "conversation_id": "c1"},
                 {"event": "step_update", "step_update": {"step_type": "agent_response", "text_delta": "Empiezo…"}},
                 {"event": "result", "result": {"status": "ERROR", "error": limit, "response": "Empiezo…"}}]
        with tempfile.TemporaryDirectory() as tmp:
            body = "".join(f"print({json.dumps(json.dumps(line))}, flush=True)\n" for line in lines)
            script = python_program(Path(tmp).resolve(), "agy", body)
            events, _ = await asyncio.wait_for(self.run_agy(str(script)), 20)
        self.assertEqual((events[-1]["type"], events[-1]["message"]), ("error", limit))
        self.assertFalse(any(e["type"] == "done" for e in events))

    async def test_a_stopped_turn_is_cancelled_whatever_agy_says_on_its_way_out(self) -> None:
        """agy tells its own Stop as an error («interrupted»), or as an answer when it had already written something."""
        for said in ("", "Empiezo…"):
            lines = [{"event": "init", "conversation_id": "c1"},
                     {"event": "result", "result": {"status": "ERROR", "error": "interrupted", "response": said}}]
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp).resolve()
                body = "import time\n" + "time.sleep(0.5)\n".join(f"print({json.dumps(json.dumps(line))}, flush=True)\n" for line in lines)
                cfg = ConfigManager(root / "data")
                cfg.config.engine("agy").bin = str(python_program(root, "agy", body))
                events = []
                ctx = context(cfg, {"engine": "agy", "workdir": str(root), "safe_mode": False}, {})
                async for event in AgyAdapter().stream_prompt(ctx=ctx, prompt="hola", mode="auto"):
                    events.append(event["type"])
                    ctx.runtime["cancel_requested"] = True
            self.assertEqual(events, ["init", "cancelled"])

    async def test_a_line_that_is_json_but_not_an_event_does_not_break_the_turn(self) -> None:
        """REV10-B4: a number or a list on its own line raised an error inside the reader."""
        lines = ["42", "[1, 2]", "null", json.dumps({"event": "init", "conversation_id": "c1"}),
                 json.dumps({"event": "result", "result": {"status": "DONE", "response": "hecho"}})]
        with tempfile.TemporaryDirectory() as tmp:
            body = "".join(f"print({json.dumps(line)}, flush=True)\n" for line in lines)
            script = python_program(Path(tmp).resolve(), "agy", body)
            events, _ = await asyncio.wait_for(self.run_agy(str(script)), 20)
        self.assertEqual(events[-1]["type"], "done", events)

    async def test_a_line_over_64_kib_does_not_end_the_turn(self) -> None:
        big = {"event": "step_update", "step_update": {"step_type": "tool", "tool_name": "view_file", "tool_info": {"output": "x" * 200_000}}}
        lines = [{"event": "init", "conversation_id": "c1"}, big, {"event": "result", "result": {"status": "DONE", "response": "hecho"}}]
        with tempfile.TemporaryDirectory() as tmp:
            body = "import json\n" + "".join(f"print(json.dumps({line!r}), flush=True)\n" for line in lines)
            script = python_program(Path(tmp).resolve(), "agy", body)
            events, _ = await asyncio.wait_for(self.run_agy(str(script)), 20)
        self.assertEqual(events[-1]["type"], "done", events)


if __name__ == "__main__":
    unittest.main()
