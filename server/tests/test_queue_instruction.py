"""The principal is told that one executor can run several independent tasks at once."""

from __future__ import annotations

import unittest

from loro_api import i18n
from loro_api.orchestrator import Executor, OrchestratorProfile, Participant
from loro_api.orchestrator.prompts import principal_instructions


class QueueInstructionTests(unittest.TestCase):
    def tearDown(self) -> None:
        i18n.set_language("es")

    def _block(self, executors: int, max_parallel: int = 5) -> str:
        team = [Executor("codex", id=f"c{n}", default=n == 0) for n in range(executors)]
        profile = OrchestratorProfile(principal=Participant("claude"), executor=Participant("codex"),
                                      executors=team, max_parallel=max_parallel)
        return principal_instructions(profile, "t" * 16, mcp=True, round_no=0)

    def test_both_languages_with_one_executor_and_with_several(self) -> None:
        for executors in (1, 2):
            i18n.set_language("es")
            self.assertIn("a la vez al mismo ejecutor", self._block(executors))
            self.assertIn("límite de 5 encargos", self._block(executors))
            i18n.set_language("en")
            self.assertIn("give the same executor several independent tasks", self._block(executors))
            self.assertIn("parallel limit of 5 tasks", self._block(executors))

    def test_instruction_is_omitted_when_parallel_is_off(self) -> None:
        i18n.set_language("en")
        self.assertNotIn("give the same executor several independent tasks", self._block(1, max_parallel=1))


if __name__ == "__main__":
    unittest.main()
