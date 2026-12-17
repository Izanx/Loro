import unittest

from loro_api.context_hints import measure


class ContextGaugeTest(unittest.TestCase):
    def test_percent_of_the_window(self) -> None:
        self.assertEqual(measure("claude-x", {"context_tokens": 50_000, "context_window": 200_000}),
                         {"tokens": 50_000, "window": 200_000, "percent": 25})

    def test_guesses_the_window_when_the_engine_does_not_say(self) -> None:
        self.assertEqual(measure("gemini-pro", {"context_tokens": 100_000})["window"], 1_000_000)

    def test_nothing_without_usage(self) -> None:
        self.assertIsNone(measure("x", None))
        self.assertIsNone(measure("x", {"context_tokens": 0}))


if __name__ == "__main__":
    unittest.main()
