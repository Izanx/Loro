"""Codex's plan reaches the clients as a checklist."""

import unittest

from loro_api.adapters.codex import _plan_steps


class CodexPlanTests(unittest.TestCase):
    def test_items_become_steps(self) -> None:
        item = {"type": "todo_list", "items": [{"text": "mirar", "completed": True}, {"text": "arreglar"}, {}]}
        self.assertEqual(_plan_steps(item),
                         [{"title": "mirar", "status": "done"}, {"title": "arreglar", "status": "pending"}])
        self.assertEqual(_plan_steps({"type": "web_search"}), [])


if __name__ == "__main__":
    unittest.main()


class CodexToolCallTests(unittest.TestCase):
    def test_a_built_in_tool_of_codex_0_180_is_a_step(self) -> None:
        from loro_api.adapters.codex import _status_event
        from loro_api.adapters.codex_app import exec_item

        started = _status_event("item.started", {"id": "item_1", "type": "tool_call", "tool": "read_file"})
        done = _status_event("item.completed", {"id": "item_1", "type": "tool_call", "tool": "read_file"})
        self.assertEqual(("tool", "read_file", "RUNNING"), (started["state"], started["tool_name"], started["step_state"]))
        self.assertEqual("DONE", done["step_state"])
        self.assertEqual("tool", _status_event("item.completed", {"type": "tool_call"})["tool_name"])
        # `exec` comes with its `command_execution`: no second step for the same command.
        self.assertIsNone(_status_event("item.started", {"type": "tool_call", "tool": "exec"}))
        self.assertEqual("tool_call", exec_item({"id": "i", "type": "toolCall", "tool": "read_file"})["type"])


class CodexMcpProgressTests(unittest.IsolatedAsyncioTestCase):
    def test_a_long_mcp_task_shows_how_it_goes(self) -> None:
        from loro_api.adapters.codex import _status_event

        call = {"id": "m", "type": "mcp_tool_call", "server": "build", "tool": "deploy", "status": "in_progress"}
        self.assertEqual("build / deploy", _status_event("item.started", call)["detail"])
        self.assertEqual("build / deploy · 3/5 uploaded", _status_event("item.updated", {**call, "progress": "3/5 uploaded"})["detail"])
        self.assertEqual("build / deploy", _status_event("item.completed", {**call, "progress": "5/5", "status": "completed"})["detail"])

    async def test_the_app_server_progress_becomes_an_update_of_the_same_step(self) -> None:
        import asyncio
        import sys
        import tempfile
        import textwrap

        from loro_api.adapters.approvals import Approvals
        from loro_api.adapters.codex_app import turn_events

        fake = textwrap.dedent('''
            import json, sys
            def send(m): print(json.dumps(m), flush=True)
            def read(): return json.loads(sys.stdin.readline())
            read(); send({"id": 1, "result": {}}); read()
            read(); send({"id": 2, "result": {"thread": {"id": "t-1"}}})
            read(); send({"id": 3, "result": {}})
            item = {"type": "mcpToolCall", "id": "m", "server": "build", "tool": "deploy", "status": "inProgress"}
            send({"method": "item/started", "params": {"item": item}})
            send({"method": "item/mcpToolCall/progress", "params": {"itemId": "m", "message": "3/5 uploaded"}})
            send({"method": "item/mcpToolCall/progress", "params": {"itemId": "other", "message": "nobody's"}})
            send({"method": "turn/completed", "params": {"turn": {"status": "completed"}}})
        ''')
        with tempfile.TemporaryDirectory() as tmp:
            proc = await asyncio.create_subprocess_exec(sys.executable, "-c", fake, stdin=asyncio.subprocess.PIPE,
                                                        stdout=asyncio.subprocess.PIPE)
            events = [event async for tag, event in turn_events(proc, Approvals({"active_stdin": proc.stdin}), 20,
                                                                 thread={"cwd": tmp}, turn={"input": []}) if tag == "event"]
            await asyncio.wait_for(proc.wait(), 10)
        updates = [e for e in events if e["type"] == "item.updated"]
        self.assertEqual(1, len(updates))
        self.assertEqual(("m", "mcp_tool_call", "3/5 uploaded"),
                         (updates[0]["item"]["id"], updates[0]["item"]["type"], updates[0]["item"]["progress"]))
