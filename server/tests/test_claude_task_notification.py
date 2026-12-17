"""C-98: a `<task-notification>` that Claude Code writes when a subagent ends is internal metadata. It never reaches the
answer, the history or the voice; what it says about the subagent (`result`, `status`) goes to its own card."""

import asyncio
import json
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from loro_api.adapters import AgentRunContext
from loro_api.adapters.claude import ClaudeAdapter, _read_transcript
from loro_api.adapters.claude_notices import NoticeStream, split_notices
from loro_api.config import ConfigManager

SESSION = "01234567-89ab-cdef-0123-456789abcdef"

NOTICE_WEB = (
    "<task-notification>\n<task-id>a1</task-id>\n<tool-use-id>T1</tool-use-id>\n"
    "<output-file>/private/tmp/claude-501/-Users-x/tasks/a1.output</output-file>\n"
    "<status>completed</status>\n<summary>Agente «web» completado</summary>\n"
    "<result>Informe final de la web</result>\n</task-notification>"
)
NOTICE_ANDROID = (
    "<task-notification>\n<task-id>a2</task-id>\n<tool-use-id>T2</tool-use-id>\n"
    "<output-file>/private/tmp/claude-501/-Users-x/tasks/a2.output</output-file>\n"
    "<status>failed</status>\n<summary>Android falló</summary>\n"
    "<result>Error de compilación</result>\n</task-notification>"
)
NOTICE_UNKNOWN = (
    "<task-notification>\n<task-id>a9</task-id>\n<tool-use-id>T9</tool-use-id>\n"
    "<output-file>/private/tmp/claude-501/-Users-x/tasks/a9.output</output-file>\n"
    "<status>completed</status>\n<summary>Nadie lo lanzó</summary>\n"
    "<result>Informe huérfano</result>\n</task-notification>"
)

# The fake Claude Code: two subagents launched in the background; one ends inside the stream of a message, the
# other with a user message (as Claude Code delivers it); an unknown one is ignored. The notices are passed in as
# Python literals so the script's own quoting stays simple.
FAKE_BODY = textwrap.dedent('''
    def send(m): print(json.dumps(m), flush=True)
    def tool(id, name, **args): return {"type": "tool_use", "id": id, "name": name, "input": args}
    def delta(text):
        send({"type": "stream_event", "event": {"type": "content_block_delta",
              "delta": {"type": "text_delta", "text": text}}})
    send({"type": "system", "subtype": "init", "session_id": "SESSION_ID", "model": "claude-test"})
    send({"type": "stream_event", "event": {"type": "message_start", "message": {"id": "m1"}}})
    delta("Lanzo dos.")
    send({"type": "stream_event", "event": {"type": "message_stop"}})
    send({"type": "assistant", "parent_tool_use_id": None, "message": {"id": "m1", "content": [
        {"type": "text", "text": "Lanzo dos."},
        tool("T1", "Agent", description="Revisar la web", subagent_type="Explore", prompt="p"),
        tool("T2", "Task", description="Revisar Android", subagent_type="general-purpose", prompt="p")]}})
    for tid in ("T1", "T2"):
        send({"type": "user", "parent_tool_use_id": None, "tool_use_result": {"status": "async_launched"},
              "message": {"content": [{"type": "tool_result", "tool_use_id": tid,
                                       "content": "Lanzado en segundo plano"}]}})
    send({"type": "stream_event", "event": {"type": "message_start", "message": {"id": "m2"}}})
    delta("Esperando.\\n\\n" + NOTICE_WEB[:8])
    delta(NOTICE_WEB[8:] + "\\n\\nRevisando Android.")
    send({"type": "stream_event", "event": {"type": "message_stop"}})
    send({"type": "user", "parent_tool_use_id": None, "message": {"role": "user", "content": NOTICE_ANDROID}})
    send({"type": "assistant", "parent_tool_use_id": None, "message": {"id": "m3", "content": [
        {"type": "text", "text": "Resumen parcial.\\n" + NOTICE_UNKNOWN + "\\nFin del resumen."}]}})
    send({"type": "result", "subtype": "success", "is_error": False, "result": "Resumen", "usage": {}})
''')


def fake_script(body: str) -> str:
    header = f"import json\nNOTICE_WEB = {NOTICE_WEB!r}\nNOTICE_ANDROID = {NOTICE_ANDROID!r}\n"
    header += f"NOTICE_UNKNOWN = {NOTICE_UNKNOWN!r}\n"
    return header + body.replace("SESSION_ID", SESSION)


class NoticeTextTests(unittest.TestCase):
    def test_a_block_is_cut_out_with_its_line_and_its_fields_are_kept(self) -> None:
        text = "Lanzo dos.\n\n" + NOTICE_WEB + "\n\nRevisando."
        visible, notices = split_notices(text)
        self.assertEqual(visible, "Lanzo dos.\n\n\nRevisando.")
        self.assertEqual(notices, [{"task_id": "a1", "tool_use_id": "T1", "status": "completed",
                                    "summary": "Agente «web» completado", "result": "Informe final de la web"}])
        self.assertNotIn("output", json.dumps(notices))  # the output file path is never kept

    def test_parallel_notices_are_all_cut_and_the_ordinary_text_stays(self) -> None:
        text = "Antes\n" + NOTICE_WEB + "\nEn medio\n" + NOTICE_ANDROID + "\nDespués"
        visible, notices = split_notices(text)
        self.assertEqual(visible, "Antes\nEn medio\nDespués")
        self.assertEqual([(n["tool_use_id"], n["status"]) for n in notices], [("T1", "completed"), ("T2", "failed")])

    def test_text_without_a_block_is_untouched(self) -> None:
        text = "Hola,\n\n  esto es   normal.  "
        self.assertEqual(split_notices(text), (text, []))

    def test_streamed_in_any_piece_it_reads_the_same_as_whole(self) -> None:
        text = "Antes\n" + NOTICE_WEB + "\nEn medio\n" + NOTICE_ANDROID + "\nDespués"
        whole = split_notices(text)
        for cut in range(len(text) + 1):
            stream = NoticeStream()
            pieces = [stream.feed(text[:cut]), stream.feed(text[cut:]), stream.flush()]
            visible = "".join(shown for shown, _ in pieces)
            notices = [notice for _, found in pieces for notice in found]
            self.assertEqual((visible, notices), whole, f"cut at {cut}")

    def test_a_block_that_never_closes_is_dropped_and_its_words_are_kept(self) -> None:
        stream = NoticeStream()
        shown, notices = stream.feed("Hola <task-notification><task-id>x")
        self.assertEqual((shown, notices), ("Hola ", []))
        self.assertEqual(stream.flush(), ("", []))

    def test_a_partial_opening_that_turns_out_to_be_text_is_released(self) -> None:
        stream = NoticeStream()
        self.assertEqual(stream.feed("a <task-no"), ("a ", []))  # held: it might be the start of a block
        self.assertEqual(stream.feed("ta bien"), ("<task-nota bien", []))


class ClaudeNoticeLiveTests(unittest.IsolatedAsyncioTestCase):
    async def run_turn(self, script: str) -> list[dict[str, Any]]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            binary = root / "claude"
            binary.write_text(f"#!{sys.executable}\n{script}", encoding="utf-8")
            binary.chmod(0o755)
            cfg = ConfigManager(root / "data")
            state: dict[str, Any] = {"engine": "claude", "workdir": str(root)}
            runtime: dict[str, Any] = {"unread_cids": set()}
            ctx = AgentRunContext(
                cfg=cfg.config, runtime=runtime, download_registry={},
                load_state=lambda: dict(state), save_state=state.update, add_recent_workdir=lambda *_: None,
                exec_lock=asyncio.Lock(), state_lock=asyncio.Lock())
            with mock.patch("loro_api.adapters.claude.resolve_claude_bin", return_value=str(binary)):
                return [e async for e in ClaudeAdapter(root / "data").stream_prompt(ctx=ctx, prompt="hola")]

    async def test_the_notices_never_reach_the_answer_and_end_their_subagents(self) -> None:
        events = await self.run_turn(fake_script(FAKE_BODY))
        dumped = json.dumps(events, ensure_ascii=False)
        for leaked in ("task-notification", "task-id", "/private/tmp", "Nadie lo lanzó", "Informe huérfano"):
            self.assertNotIn(leaked, dumped)
        response = events[-1]["response"]
        self.assertEqual(
            response, "Lanzo dos.\n\nEsperando.\n\n\nRevisando Android.\n\nResumen parcial.\nFin del resumen.")
        self.assertEqual("".join(e["text"] for e in events if e["type"] == "delta"), response)
        last: dict[str, dict[str, Any]] = {}
        for e in events:
            if e["type"] == "subagent":
                last[e["id"]] = e
        self.assertEqual(set(last), {"T1", "T2"})  # the unknown T9 has no card
        web, android = last["T1"], last["T2"]
        self.assertEqual((web["state"], web["done"], web["report"]), ("done", True, "Informe final de la web"))
        self.assertEqual((android["state"], android["done"], android["report"]),
                         ("failed", True, "Error de compilación"))

    async def test_a_turn_whose_only_words_sit_in_the_result_keeps_them_clean(self) -> None:
        body = ("def send(m): print(json.dumps(m), flush=True)\n"
                "send({'type': 'system', 'subtype': 'init', 'session_id': 'SESSION_ID', 'model': 'm'})\n"
                "send({'type': 'result', 'subtype': 'success', 'is_error': False, "
                "'result': NOTICE_WEB + '\\nHecho.', 'usage': {}})\n")
        events = await self.run_turn(fake_script(body))
        self.assertEqual(events[-1]["response"], "Hecho.")
        self.assertNotIn("task-notification", json.dumps(events, ensure_ascii=False))


class ClaudeNoticeTranscriptTests(unittest.TestCase):
    def test_reopening_the_conversation_rebuilds_the_cards_without_the_notices(self) -> None:
        def user(content: Any, **extra: Any) -> dict[str, Any]:
            return {"type": "user", "timestamp": "2026-12-12T10:00:09Z", "cwd": "/tmp/p",
                    "message": {"role": "user", "content": content}, **extra}

        def assistant(stamp: str, parts: list[dict[str, Any]], msg: str) -> dict[str, Any]:
            return {"type": "assistant", "timestamp": stamp, "message": {"id": msg, "role": "assistant",
                                                                          "content": parts, "usage": {}}}

        def launched(tid: str) -> dict[str, Any]:
            return user([{"type": "tool_result", "tool_use_id": tid, "content": "Lanzado en segundo plano"}],
                        toolUseResult={"status": "async_launched"})

        lines = [
            {"type": "user", "timestamp": "2026-12-12T10:00:00Z", "cwd": "/tmp/p",
             "message": {"role": "user", "content": "Revisa la web y Android"}},
            assistant("2026-12-12T10:00:05Z", [
                {"type": "text", "text": "Lanzo dos."},
                {"type": "tool_use", "id": "T1", "name": "Agent",
                 "input": {"description": "Revisar la web", "subagent_type": "Explore", "prompt": "p"}},
                {"type": "tool_use", "id": "T2", "name": "Task",
                 "input": {"description": "Revisar Android", "subagent_type": "general-purpose", "prompt": "p"}},
            ], "m1"),
            launched("T1"),
            launched("T2"),
            assistant("2026-12-12T10:02:00Z", [{"type": "text", "text": "Esperando.\n\n" + NOTICE_WEB
                                                 + "\n\nRevisando Android."}], "m2"),
            user(NOTICE_ANDROID),  # a notice as a plain user message: it is not a new turn
            user([{"type": "text", "text": NOTICE_UNKNOWN}]),
            assistant("2026-12-12T10:03:00Z", [{"type": "text", "text": "Resumen parcial."}], "m3"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / f"{SESSION}.jsonl"
            path.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
            session = _read_transcript(path, with_subagents=True)
        self.assertEqual([m["role"] for m in session["messages"]], ["user", "assistant"])
        answer = session["messages"][1]
        self.assertEqual(answer["text"], "Lanzo dos.\n\nEsperando.\n\n\nRevisando Android.\n\nResumen parcial.")
        self.assertNotIn("task-notification", json.dumps(session, ensure_ascii=False))
        self.assertNotIn("/private/tmp", json.dumps(session, ensure_ascii=False))
        cards = {sub["id"]: sub for sub in answer["subagents"]}
        self.assertEqual(set(cards), {"T1", "T2"})
        self.assertEqual((cards["T1"]["state"], cards["T1"]["report"]), ("done", "Informe final de la web"))
        self.assertEqual((cards["T2"]["state"], cards["T2"]["report"]), ("failed", "Error de compilación"))


if __name__ == "__main__":
    unittest.main()
