"""Suggesting to compact a conversation that fills the model's memory."""

import json
import tempfile
import unittest
from pathlib import Path

from loro_api.adapters.claude import _context_tokens
from loro_api.adapters.codex import _rollout_context
from loro_api.context_hints import ContextHints


class ContextHintTests(unittest.TestCase):
    def test_it_is_suggested_once_and_again_only_if_it_keeps_growing(self) -> None:
        hints = ContextHints()
        def check(tokens: int, window: int = 200_000, engine: str = "claude"):
            return hints.check(engine, "c", "", {"context_tokens": tokens, "context_window": window})

        self.assertIsNone(check(50_000))
        first = check(150_000)
        self.assertEqual((first["percent"], first["can_compact"]), (75, True))
        self.assertIsNone(check(160_000))
        self.assertEqual(check(190_000)["percent"], 95)
        self.assertIsNone(check(40_000))  # compacted
        self.assertIsNotNone(check(150_000))

    def test_a_huge_window_still_warns_when_each_turn_gets_expensive(self) -> None:
        hint = ContextHints().check("codex", "c", "gemini-3-pro", {"context_tokens": 250_000})
        self.assertEqual((hint["percent"], hint["can_compact"]), (25, True))
        self.assertIsNone(ContextHints().check("agy", "c", "gemini-3-pro", {"context_tokens": 150_000}))
        self.assertIsNone(ContextHints().check("agy", "c", "", {}))

    def test_what_each_engine_carries(self) -> None:
        self.assertEqual(_context_tokens({"input_tokens": 3, "cache_read_input_tokens": 100, "output_tokens": 7}), 110)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "sessions" / "2026" / "12" / "09"
            folder.mkdir(parents=True)
            info = {"last_token_usage": {"input_tokens": 90, "output_tokens": 10}, "model_context_window": 1000}
            (folder / "rollout-x-abc.jsonl").write_text(
                json.dumps({"payload": {"type": "token_count", "info": info}}) + "\n"
                + json.dumps({"payload": {"type": "token_count", "info": None}}) + "\n", encoding="utf-8")
            self.assertEqual(_rollout_context("abc", Path(tmp)), {"context_tokens": 100, "context_window": 1000})


if __name__ == "__main__":
    unittest.main()
