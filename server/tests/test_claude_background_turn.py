"""After its answer, Claude Code stays alive while subagents it left in the background work, and each end it hears
of starts a short turn of its own. Loro must show that wait, see a plan limit hit in one of those turns (it comes as
an assistant message, not as the turn's result) and follow the subagents a `SendMessage` woke up."""

import json
import textwrap
import unittest
from typing import Any

import test_claude_task_notification as base

from loro_api.quota_errors import classify_error

LIMIT = "You've hit your 5-hour limit · resets 10:30am (Europe/Madrid)"
HANDBACK_TEXT = (
    'Another Claude session sent a message:\n<agent-message from="a7">\n[Subagent hand-back] The text below is the '
    "final report of a subagent this session delegated to. The report follows:\n  Informe de la web\n  "
    "segunda línea\n</agent-message>"
)


def notice(tool_use_id: str, status: str, result: str) -> str:
    return (f"<task-notification>\n<task-id>x-{tool_use_id}</task-id>\n<tool-use-id>{tool_use_id}</tool-use-id>\n"
            f"<status>{status}</status>\n<summary>Agente {status}</summary>\n<result>{result}</result>\n"
            "</task-notification>")


HEADER = textwrap.dedent('''
    def send(m): print(json.dumps(m), flush=True)
    def tool(id, name, **args): return {"type": "tool_use", "id": id, "name": name, "input": args}
    def say(mid, text, **wrapper):
        send({"type": "assistant", "parent_tool_use_id": None, **wrapper,
              "message": {"id": mid, "content": [{"type": "text", "text": text}]}})
    def launch(mid, *ids):
        send({"type": "assistant", "parent_tool_use_id": None, "message": {"id": mid, "content": [
            tool(i, "Agent", description="Revisar " + i, subagent_type="general-purpose", prompt="p") for i in ids]}})
        for i in ids:
            send({"type": "user", "parent_tool_use_id": None,
                  "tool_use_result": {"status": "async_launched", "agentId": "agent-" + i},
                  "message": {"content": [{"type": "tool_result", "tool_use_id": i, "content": "Lanzado"}]}})
    def user(text, **extra):
        send({"type": "user", "parent_tool_use_id": None, **extra, "message": {"role": "user", "content": text}})
    def result(error=False):
        send({"type": "result", "subtype": "success", "is_error": error, "result": "", "usage": {}})
    send({"type": "system", "subtype": "init", "session_id": "SESSION_ID", "model": "claude-test"})
''')


def script(body: str, **values: str) -> str:
    consts = "".join(f"{name} = {value!r}\n" for name, value in values.items())
    return base.fake_script(consts + HEADER + textwrap.dedent(body))


class ClaudeBackgroundTurnTests(base.unittest.IsolatedAsyncioTestCase):
    run_turn = base.ClaudeNoticeLiveTests.run_turn

    @staticmethod
    def waits(events: list[dict[str, Any]]) -> list[tuple[str, str]]:
        return [(e["step_state"], e["detail"]) for e in events
                if e["type"] == "status" and e.get("tool_name") == "wait_background_subagents"]

    @staticmethod
    def cards(events: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        last: dict[str, dict[str, Any]] = {}
        for e in events:
            if e["type"] == "subagent":
                last[e["id"]] = e
        return last

    async def test_a_limit_hit_in_a_background_turn_ends_the_turn_as_a_quota_error(self) -> None:
        events = await self.run_turn(script('''
            say("m1", "Lanzo uno.")
            launch("m2", "T1")
            result()
            user(N1)  # the subagent died for the limit, and the turn its end started hit it too
            say("m3", LIMIT, error="rate_limit", is_api_error_message=True)
            result()
        ''', N1=notice("T1", "failed", "Agent terminated early due to an API error"), LIMIT=LIMIT))
        self.assertEqual(events[-1]["type"], "error")
        self.assertEqual(events[-1]["message"], LIMIT)
        self.assertEqual(classify_error(events[-1]["message"]), "quota")  # the card with the options, not words
        self.assertNotIn("5-hour", "".join(e.get("text", "") for e in events if e["type"] == "delta"))
        self.assertEqual(self.cards(events)["T1"]["state"], "failed")
        self.assertEqual([state for state, _ in self.waits(events)], ["RUNNING", "DONE"])

    async def test_an_answer_after_the_error_means_it_was_overcome(self) -> None:
        events = await self.run_turn(script('''
            say("m1", LIMIT, error="rate_limit", is_api_error_message=True)
            say("m2", "Ya puedo seguir.")
            result()
        ''', LIMIT=LIMIT))
        self.assertEqual(events[-1]["type"], "done")
        self.assertEqual(events[-1]["response"], "Ya puedo seguir.")
        self.assertNotIn(LIMIT, json.dumps(events, ensure_ascii=False))

    async def test_the_wait_for_background_subagents_is_a_step_that_counts_down_and_ends(self) -> None:
        events = await self.run_turn(script('''
            launch("m1", "T1", "T2")
            say("m2", "Los dejo trabajando.")
            result()
            user(N1)
            say("m3", "Uno acabó.")
            result()
            user(N2)
            say("m4", "Los dos acabaron.")
            result()
        ''', N1=notice("T1", "completed", "Informe 1"), N2=notice("T2", "completed", "Informe 2")))
        waits = self.waits(events)
        self.assertEqual([state for state, _ in waits], ["RUNNING", "RUNNING", "DONE"])
        self.assertNotEqual(waits[0][1], waits[1][1])  # two still working, then one
        self.assertEqual(events[-1]["type"], "done")
        self.assertEqual({c["state"] for c in self.cards(events).values()}, {"done"})

    async def test_the_wait_starts_when_the_answer_ends_even_if_the_cli_holds_its_result_until_the_end(self) -> None:
        # Claude Code 2.1.35x: no `result` after «launched»; one comes at the very end, after the subagent's report.
        events = await self.run_turn(script('''
            launch("m1", "T1")
            send({"type": "stream_event", "parent_tool_use_id": None, "event": {"type": "message_delta",
                  "delta": {"stop_reason": "end_turn"}}})
            say("m2", "LANZADO")
            user(N1)
            say("m3", "Acabó.")
            result()
        ''', N1=notice("T1", "completed", "Informe 1")))
        self.assertEqual([state for state, _ in self.waits(events)], ["RUNNING", "DONE"])
        running = next(i for i, e in enumerate(events) if e.get("tool_name") == "wait_background_subagents")
        self.assertLess(running, next(i for i, e in enumerate(events) if e["type"] == "subagent" and e["done"]))
        self.assertEqual(events[-1]["type"], "done")

    async def test_no_wait_step_when_nothing_is_left_in_the_background(self) -> None:
        events = await self.run_turn(script('''
            say("m1", "Hecho.")
            result()
        '''))
        self.assertEqual(self.waits(events), [])
        self.assertEqual(events[-1]["type"], "done")

    async def test_a_subagent_woken_by_send_message_has_its_card_and_its_handed_back_report(self) -> None:
        events = await self.run_turn(script('''
            send({"type": "assistant", "parent_tool_use_id": None, "message": {"id": "m1", "content": [
                tool("S1", "SendMessage", to="a7", summary="Reanudar la web", message="sigue")]}})
            send({"type": "user", "parent_tool_use_id": None,
                  "tool_use_result": {"success": True, "message": "Resuming agent a7", "resumedAgentId": "a7"},
                  "message": {"content": [{"type": "tool_result", "tool_use_id": "S1", "content": "Resuming"}]}})
            say("m2", "Reanudado.")
            result()
            user(HANDBACK, isMeta=True, origin={"kind": "peer", "from": "a7", "handback": True,
                                                 "handbackReportText": "Informe de la web"})
            user(N1)
            say("m3", "Listo.")
            result()
        ''', HANDBACK=HANDBACK_TEXT, N1=notice("S1", "completed", "Its report was delivered to you as a message")))
        card = self.cards(events)["S1"]
        self.assertEqual((card["role"], card["state"], card["report"]), ("Reanudar la web", "done", "Informe de la web"))
        self.assertEqual([state for state, _ in self.waits(events)], ["RUNNING", "DONE"])
        self.assertEqual(events[-1]["response"], "Reanudado.\n\nListo.")

    async def test_a_handed_back_report_without_its_origin_is_read_from_the_message(self) -> None:
        events = await self.run_turn(script('''
            launch("m1", "T1")
            result()
            user(HANDBACK.replace("a7", "agent-T1"))
            user(N1)
            result()
        ''', HANDBACK=HANDBACK_TEXT, N1=notice("T1", "completed", "Its report was delivered to you as a message")))
        self.assertEqual(self.cards(events)["T1"]["report"], "Informe de la web\nsegunda línea")


if __name__ == "__main__":
    unittest.main()
