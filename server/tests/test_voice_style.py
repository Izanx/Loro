"""Turns that are heard get short, speakable answers; the style never shows up in the history (VOZ-06)."""

import unittest

from loro_api.adapters.base import (
    SYSTEM_WRAPPER,
    VOICE_STYLE,
    instructions_for_turn,
    set_voice_mode,
    strip_wrapper,
)


class VoiceStyleTests(unittest.TestCase):
    def tearDown(self) -> None:
        set_voice_mode(False)

    def test_written_turns_keep_the_usual_instructions(self) -> None:
        set_voice_mode(False)
        self.assertEqual(instructions_for_turn(), SYSTEM_WRAPPER)

    def test_heard_turns_add_the_short_answer_style(self) -> None:
        set_voice_mode(True)
        self.assertIn(VOICE_STYLE, instructions_for_turn())
        self.assertTrue(instructions_for_turn().startswith(SYSTEM_WRAPPER))

    def test_the_history_never_shows_the_instructions(self) -> None:
        set_voice_mode(True)
        stored = instructions_for_turn() + "¿qué tal el build?"
        self.assertEqual(strip_wrapper(stored), "¿qué tal el build?")
        set_voice_mode(False)
        self.assertEqual(strip_wrapper(SYSTEM_WRAPPER + "hola"), "hola")


if __name__ == "__main__":
    unittest.main()
