"""When the maker's safety checks stop an answer, Loro says so plainly: Claude's `stop_reason: refusal` ends the turn
as an error instead of a finished answer, and a «flagged for possible cybersecurity risk» error of any engine comes
with the explanation first."""

import textwrap
import unittest
from typing import Any

import test_claude_background_turn as background

from loro_api import i18n
from loro_api.quota_errors import SAFETY_CUT, safety_explained

FLAGGED = ("This content was flagged for possible cybersecurity risk. If this seems wrong, try rephrasing your "
           "request.")

STREAM = '''
    def event(e): send({"type": "stream_event", "parent_tool_use_id": None, "event": e})
    def message(mid, text, stop):
        event({"type": "message_start", "message": {"id": mid}})
        event({"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}})
        event({"type": "message_delta", "delta": {"stop_reason": stop}})
        event({"type": "message_stop"})
        say(mid, text)
'''


def turn(body: str) -> str:
    return background.script(textwrap.dedent(STREAM) + textwrap.dedent(body))


class ClaudeRefusalTests(unittest.IsolatedAsyncioTestCase):
    run_turn = background.ClaudeBackgroundTurnTests.run_turn

    @staticmethod
    def last(events: list[dict[str, Any]]) -> dict[str, Any]:
        return [e for e in events if e["type"] in ("done", "error")][-1]

    async def test_a_refused_answer_ends_as_a_safety_error(self) -> None:
        events = await self.run_turn(turn('''
            message("m1", "Para revisar ese binario primero", "refusal")
            result()
        '''))
        end = self.last(events)
        self.assertEqual("error", end["type"])
        self.assertEqual(i18n.t(SAFETY_CUT), end["message"])

    async def test_a_message_after_the_refusal_means_the_turn_went_on(self) -> None:
        events = await self.run_turn(turn('''
            message("m1", "Primero", "refusal")
            message("m2", "Hecho.", "end_turn")
            result()
        '''))
        self.assertEqual("done", self.last(events)["type"])

    async def test_a_normal_answer_is_untouched(self) -> None:
        events = await self.run_turn(turn('''
            message("m1", "Hecho.", "end_turn")
            result()
        '''))
        self.assertEqual("done", self.last(events)["type"])


class SafetyExplainedTests(unittest.TestCase):
    def test_a_flagged_error_says_what_happened_first(self) -> None:
        explained = safety_explained(FLAGGED)
        self.assertTrue(explained.startswith(i18n.t(SAFETY_CUT)))
        self.assertTrue(explained.endswith(FLAGGED))
        self.assertEqual(explained, safety_explained(explained))  # never twice

    def test_other_errors_are_left_alone(self) -> None:
        for message in ("You've hit your 5-hour limit", "Invalid model", ""):
            self.assertEqual(message, safety_explained(message))


if __name__ == "__main__":
    unittest.main()
