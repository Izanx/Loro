import asyncio
import unittest
from collections.abc import AsyncIterator
from typing import Any

from loro_api.live_run import LiveRun
from loro_api.mcp_server import TOOLS
from loro_api.tool_labels import describe_tool, label_messages

# Names actually found in this computer's transcripts of the four engines.
SEEN = ["Bash", "Read", "Write", "Edit", "ToolSearch", "Glob", "WebSearch", "Skill", "TaskStop", "Monitor", "Grep", "run_command", "read_file", "edit_file", "view_file", "update_focus", "replace_file_content", "write_to_file", "update_steps", "write_file", "manage_task", "search_web", "call_mcp_tool", "grep_search", "send_message", "invoke_subagent", "find_by_name", "schedule", "read_url_content", "ask_question", "manage_subagents", "list_dir", "generate_image", "exit_plan_mode", "search_marketplace", "define_subagent", "exec", "js", "wait", "edit", "read", "bash", "grep", "glob", "task", "todowrite", "skill", "write", "invalid", "webfetch", "question"]


class ToolLabelTests(unittest.TestCase):
    def test_every_tool_seen_has_a_spanish_label(self) -> None:
        # Claude and OpenCode names are normalised by their adapters before reaching the list.
        from loro_api.adapters.claude import TOOL_NAMES as CLAUDE
        from loro_api.adapters.opencode import TOOL_NAMES as OPENCODE

        missing = [n for n in SEEN if describe_tool(CLAUDE.get(n, OPENCODE.get(n, n)))[1] == "bolt"]
        self.assertEqual(missing, [])

    def test_loro_tools_are_named_whatever_the_engine_calls_them(self) -> None:
        for tool in TOOLS:
            name = tool["name"]
            for raw in (name, f"mcp__loro__{name}", f"loro_{name}"):
                self.assertTrue(describe_tool(raw)[0].startswith("Loro: "), raw)

    def test_unknown_tools_stay_visible(self) -> None:
        self.assertEqual(describe_tool("cosa_nueva"), ("cosa nueva", "bolt"))
        self.assertEqual(describe_tool("mcp__github__open_issue")[0], "github: open issue")
        self.assertEqual(describe_tool("")[0], "Procesando")

    def test_history_steps_get_labels_without_touching_the_cache(self) -> None:
        cached = [{"role": "assistant", "steps": [{"tool_name": "invoke_subagent"}, {"kind": "thought"}]}, {"role": "user"}]
        labelled = label_messages(cached)
        self.assertEqual(labelled[0]["steps"][0]["label"], "Lanzando un subagente")
        self.assertNotIn("label", cached[0]["steps"][0])

    def test_live_events_carry_the_label(self) -> None:
        async def agent() -> AsyncIterator[dict[str, Any]]:
            yield {"type": "status", "state": "tool", "tool_name": "manage_subagents"}

        async def collect() -> list[dict[str, Any]]:
            return [e async for e in LiveRun(agent()).follow()]

        self.assertEqual(asyncio.run(collect())[0]["label"], "Gestionando subagentes")


if __name__ == "__main__":
    unittest.main()
