"""Reopening OpenCode and Codex conversations."""

import tempfile
import unittest
from pathlib import Path

from loro_api.adapters.claude import _is_noise
from loro_api.adapters.codex import _turn_messages, codex_usage_totals
from loro_api.adapters.opencode import _export_messages
from loro_api.engines import extract_send_files


def entry(role: str, parts: list, **info: object) -> dict:
    return {"info": {"role": role, "time": {"created": 1_700_000_000_000}, **info}, "parts": parts}


class OpenCodeHistoryTests(unittest.TestCase):
    def test_tokens_separate_new_from_cache_rereads(self) -> None:
        tokens = {"total": 9000, "input": 100, "output": 40, "reasoning": 10, "cache": {"read": 8800, "write": 50}}
        message = _export_messages({"messages": [entry("assistant", [{"type": "text", "text": "ok"}], tokens=tokens)]}, 10)[0]
        self.assertEqual((message["tokens"], message["processed_tokens"]), (200, 9000))

    def test_only_a_total_is_still_shown(self) -> None:
        message = _export_messages(
            {"messages": [entry("assistant", [{"type": "text", "text": "ok"}], tokens={"total": 12})]}, 10)[0]
        self.assertEqual(message["tokens"], 12)

    def test_synthetic_text_is_hidden_and_files_become_attachments(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "informe.txt"
            report.write_text("x", encoding="utf-8")
            export = {"messages": [
                entry("user", [{"type": "text", "text": '"hola"'}, {"type": "text", "text": "interno", "synthetic": True}]),
                entry("system", [{"type": "text", "text": "no"}]),
                entry("assistant", [{"type": "text", "text": f"Toma.\n[[SEND_FILE:{report}]]"}]),
                entry("assistant", []),
                "basura",
            ]}
            messages = _export_messages(export, 10, {})
        self.assertEqual([(m["role"], m["text"]) for m in messages], [("user", "hola"), ("assistant", "Toma.")])
        self.assertEqual(messages[1]["attachments"][0]["filename"], "informe.txt")

    def test_images_sent_by_an_agent_are_marked_as_images(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            picture = Path(tmp) / "captura.PNG"
            picture.write_bytes(b"x")
            _, files = extract_send_files(f"[[SEND_FILE:{picture}]]", {})
        self.assertEqual((files[0]["filename"], files[0]["name"], files[0]["is_image"]), ("captura.PNG",) * 2 + (True,))

    def test_the_limit_keeps_the_newest(self) -> None:
        export = {"messages": [entry("user", [{"type": "text", "text": str(i)}]) for i in range(5)]}
        self.assertEqual([m["text"] for m in _export_messages(export, 2)], ["3", "4"])


class ClaudeNoiseTests(unittest.TestCase):
    def test_background_task_notifications_are_not_user_messages(self) -> None:
        self.assertTrue(_is_noise("<task-notification>\n<task-id>a1</task-id>"))
        self.assertFalse(_is_noise("revisa la tarea"))


class CodexHistoryTests(unittest.TestCase):
    def test_turn_becomes_two_messages_and_ignores_other_items(self) -> None:
        turn = {"startedAt": 1_700_000_000, "completedAt": 1_700_000_060, "items": [
            {"type": "userMessage", "content": [{"type": "text", "text": "haz"}, {"type": "image", "url": "x"}]},
            {"type": "reasoning", "text": "pienso"},
            {"type": "agentMessage", "text": "hecho"},
            {"type": "agentMessage", "text": ""},
        ]}
        user, answer = _turn_messages(turn)
        self.assertEqual((user["text"], answer["text"]), ("haz", "hecho"))
        self.assertLess(answer["started_at"], answer["created_at"])

    def test_consecutive_agent_messages_of_a_turn_are_one_answer(self) -> None:
        turn = {"startedAt": 1_700_000_000, "completedAt": 1_700_000_060, "items": [
            {"type": "userMessage", "content": [{"type": "text", "text": "haz"}]},
            {"type": "agentMessage", "text": "primero"},
            {"type": "commandExecution"},
            {"type": "agentMessage", "text": "segundo"},
        ]}
        user, answer = _turn_messages(turn)
        self.assertEqual((user["text"], answer["text"]), ("haz", "primero\n\nsegundo"))
        self.assertEqual(len(_turn_messages(turn)), 2)

    def test_cached_input_is_not_counted_as_new(self) -> None:
        self.assertEqual(codex_usage_totals({"input_tokens": 1000, "cached_input_tokens": 900, "output_tokens": 50}), (150, 1050))
        self.assertEqual(codex_usage_totals({"input_tokens": 10, "cached_input_tokens": 99}), (0, 10))


if __name__ == "__main__":
    unittest.main()
