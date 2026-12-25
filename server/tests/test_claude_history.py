"""Reading Claude Code transcripts back: what the user sees when a conversation is reopened."""

import json
import tempfile
import unittest
from pathlib import Path

from loro_api.adapters.claude import _read_transcript, _session_file_changes
from loro_api.engines import extract_send_files, strip_title_blocks


def user(content: object, **extra: object) -> dict:
    return {"type": "user", "message": {"content": content}, "timestamp": "2026-12-07T10:00:00Z", "cwd": "/p", **extra}


def assistant(parts: list, response: str, usage: dict | None = None, **extra: object) -> dict:
    return {"type": "assistant", "message": {"id": response, "content": parts, "usage": usage or {}},
            "timestamp": "2026-12-07T10:00:05Z", "cwd": "/p", **extra}


def text(value: str) -> dict:
    return {"type": "text", "text": value}


class TranscriptTests(unittest.TestCase):
    def read(self, entries: list, raw: str = "") -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "00000000-0000-0000-0000-000000000001.jsonl"
            path.write_text("\n".join(json.dumps(e) for e in entries) + raw, encoding="utf-8")
            return _read_transcript(path)

    def test_an_error_of_the_api_is_not_shown_as_an_answer(self) -> None:
        """REV10-B13: «You've hit your limit» came back as Claude's reply when the conversation was reopened."""
        session = self.read([
            user("haz algo"),
            assistant([text("You've hit your limit · resets 5pm")], "e1", isApiErrorMessage=True, error="rate_limit"),
            user("sigue"),
            assistant([text("Hecho.")], "r2"),
        ])
        self.assertEqual([(m["role"], m["text"]) for m in session["messages"]],
                         [("user", "haz algo"), ("user", "sigue"), ("assistant", "Hecho.")])

    def test_turn_tokens_add_up_every_response_once(self) -> None:
        first = {"input_tokens": 2, "cache_creation_input_tokens": 100, "output_tokens": 50, "cache_read_input_tokens": 1000}
        second = {"input_tokens": 3, "output_tokens": 7, "cache_read_input_tokens": 2000}
        session = self.read([
            user("haz algo"),
            assistant([text("Voy.")], "r1", first),
            assistant([{"type": "tool_use", "name": "Bash", "input": {"command": "ls"}}], "r1", first),
            user([{"type": "tool_result", "content": "x"}]),
            assistant([text("Hecho.")], "r2", second),
            user("otra"),
            assistant([text("Ok.")], "r3", {"output_tokens": 4}),
        ])
        answer, last = session["messages"][1], session["messages"][3]
        self.assertEqual((answer["tokens"], answer["processed_tokens"]), (162, 3162))
        self.assertEqual((last["tokens"], last["processed_tokens"]), (4, 4))
        self.assertEqual(answer["text"], "Voy.\n\nHecho.")
        self.assertEqual([s["detail"] for s in answer["steps"]], ["ls"])

    def test_the_name_proposed_for_a_new_conversation_is_not_shown(self) -> None:
        block = "\n\n[[LORO:title turn=79beb1ece448495091560a2052936547]]\nSeis comandos en paralelo\n[[/LORO]]"
        self.assertEqual(extract_send_files(strip_title_blocks("OK" + block), {})[0], "OK")
        middle = extract_send_files(strip_title_blocks("Antes" + block + "\n\nDespués"), {})[0]
        self.assertNotIn("LORO", middle)
        self.assertTrue(middle.startswith("Antes") and middle.endswith("Después"))

    def test_internal_entries_are_not_shown_as_user_messages(self) -> None:
        session = self.read([
            user("pregunta real"),
            user("<system-reminder>interno</system-reminder>"),
            user("[Request interrupted by user]"),
            user([{"type": "tool_result", "content": "salida"}]),
            user("de un subagente", isSidechain=True),
            user("meta", isMeta=True),
            user("This session is being continued from a previous conversation…", isCompactSummary=True),
            assistant([text("respuesta")], "r1"),
        ], raw="\nesto no es json\n")
        self.assertEqual([(m["role"], m["text"]) for m in session["messages"]],
                         [("user", "pregunta real"), ("assistant", "respuesta")])
        self.assertEqual(session["workdir"], "/p")

    def test_the_first_message_after_a_compaction_is_marked(self) -> None:
        """CAP-18: the clients draw «context compacted here» above it."""
        session = self.read([
            user("antes"),
            assistant([text("respuesta")], "r1"),
            user("Resumen de la conversación…", isCompactSummary=True),
            user("después"),
            assistant([text("otra")], "r2"),
        ])
        self.assertEqual([(m["text"], m.get("compacted", False)) for m in session["messages"]],
                         [("antes", False), ("respuesta", False), ("después", True), ("otra", False)])

    def test_empty_transcript_is_not_a_conversation(self) -> None:
        self.assertEqual(self.read([]), {})

    def test_only_successful_edits_are_offered_for_review(self) -> None:
        def result(payload: dict, tool: str) -> dict:
            return user([{"type": "tool_result", "tool_use_id": tool}], toolUseResult=payload)

        entries = [
            result({"filePath": "/p/n.txt", "type": "create", "content": "hola\n"}, "t1"),
            result({"filePath": "/p/m.txt", "structuredPatch": [
                {"oldStart": 1, "oldLines": 1, "newStart": 1, "newLines": 1, "lines": ["-a", "+b"]}]}, "t2"),
            result({"filePath": "/p/fallo.txt", "structuredPatch": []}, "t3"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "s.jsonl"
            path.write_text("\n".join(json.dumps(e) for e in entries), encoding="utf-8")
            items = _session_file_changes(path)
        self.assertEqual([(i["id"], i["changes"][0]["kind"]["type"]) for i in items], [("t1", "add"), ("t2", "update")])
        self.assertEqual(items[1]["changes"][0]["diff"], "@@ -1,1 +1,1 @@\n-a\n+b")


class ApiErrorCodeTest(unittest.TestCase):
    def test_the_error_code_joins_a_text_that_does_not_say_it(self) -> None:
        from loro_api.adapters.claude import _with_error_code
        from loro_api.quota_errors import classify_error

        text = _with_error_code("Server is temporarily limiting requests", "rate_limit")
        self.assertEqual(classify_error(text), "quota")
        self.assertEqual(_with_error_code("You've hit your limit", "rate_limit"), "You've hit your limit (rate limit)")
        self.assertEqual(_with_error_code("", "rate_limit"), "rate limit")
        self.assertEqual(_with_error_code("Plain", None), "Plain")


if __name__ == "__main__":
    unittest.main()
