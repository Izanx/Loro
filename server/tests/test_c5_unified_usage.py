"""Tests for C5: unified new_tokens and processed_tokens across adapters and orchestrator."""

from __future__ import annotations

import unittest

from loro_api.orchestrator import usage_meta
from loro_api.orchestrator.usage import _accumulate_usage


class UnifiedUsageTests(unittest.TestCase):
    def test_usage_meta_normalizes_claude_agy_and_plain_engines(self) -> None:
        # Claude-style with cache read and write
        c = usage_meta({
            "input_tokens": 500,
            "output_tokens": 200,
            "cache_read_input_tokens": 10_000,
            "cache_creation_input_tokens": 400,
            "new_tokens": 700,
            "processed_tokens": 10_700,
        })
        self.assertEqual(c["new_tokens"], 700)
        self.assertEqual(c["processed_tokens"], 10_700)

        # Agy-style with cache_read_input_tokens and subagents
        a = usage_meta({
            "input_tokens": 1000,
            "output_tokens": 300,
            "cache_read_input_tokens": 8000,
            "subagents": 3,
        })
        self.assertEqual(a["new_tokens"], 1300)
        self.assertEqual(a["processed_tokens"], 9300)
        self.assertEqual(a["subagents"], 3)

        # Codex/OpenCode without explicit new_tokens
        plain = usage_meta({"input_tokens": 400, "output_tokens": 100, "total_tokens": 500})
        self.assertEqual(plain["new_tokens"], 500)
        self.assertEqual(plain["processed_tokens"], 500)

    def test_accumulate_usage_sums_new_and_processed(self) -> None:
        totals = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
        _accumulate_usage(totals, {"input_tokens": 100, "output_tokens": 50, "cache_read_input_tokens": 1000})
        _accumulate_usage(totals, {"input_tokens": 200, "output_tokens": 80, "total_tokens": 280})
        self.assertEqual(totals["new_tokens"], 430)
        self.assertEqual(totals["processed_tokens"], 1430)
        self.assertEqual(totals["total_tokens"], 430)


if __name__ == "__main__":
    unittest.main()
