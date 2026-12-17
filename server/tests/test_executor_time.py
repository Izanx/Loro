"""An executor knows how time works and ends with a partial report if it cannot finish (ORQ-05)."""

import unittest

from loro_api.orchestrator import executor_prompt, executor_time_note


class ExecutorTimeTests(unittest.TestCase):
    def test_the_executor_is_told_its_time_is_limited(self) -> None:
        prompt = executor_prompt("cambia el título", 1)
        self.assertIn("informe parcial", prompt)
        self.assertIn("## Informe", prompt)
        self.assertIn("cambia el título", prompt)

    def test_the_exact_limit_is_stated_in_minutes_and_seconds(self) -> None:
        self.assertIn("15 minutos (900 s)", executor_time_note(900))
        self.assertIn("1 minuto (30 s)", executor_time_note(30))


if __name__ == "__main__":
    unittest.main()
