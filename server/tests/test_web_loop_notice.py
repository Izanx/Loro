"""The web side of the loop detective: the card under the steps of the answer at work, painted from the event and from the
snapshot of the turn, the three answers and the settings of Automation. Texts are translated; nothing here stops a turn."""

import re
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "loro_api/web/static"
TEXTS = (
    "Looks like it is repeating itself",
    "The command `{}` has failed {} times the same way.",
    "Keep going",
    "Change approach",
    "Stop",
    "Tell it what to try instead",
    "Send",
    "Sent to the agent",
    "The turn was restarted with your note",
    "Watch for loops",
    "Failures before telling you",
    "Choose a number from 2 to 10.",
)


def read(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


class WebLoopNoticeTests(unittest.TestCase):
    def test_every_text_is_in_the_code_and_has_its_spanish(self) -> None:
        code = read("loop-notice.js") + read("setup-automation.js") + read("../setup.html")
        dictionary = read("i18n.js")
        for text in TEXTS:
            self.assertIn(text.replace("'", "\\'"), code, text)
            self.assertRegex(dictionary, rf"'{re.escape(text)}': '[^']+'", text)

    def test_the_event_and_the_snapshot_paint_the_card_and_other_events_are_untouched(self) -> None:
        events = read("chat/03-run-events.js")
        self.assertIn("ev.type === 'loop_suspected'", events)
        self.assertIn("LoroLoop.onEvent(last, ev)", events)
        # The card is one more branch of the chain of events: an event of a kind it does not know falls through as before.
        self.assertLess(events.index("ev.type === 'retrying'"), events.index("ev.type === 'loop_suspected'"))
        snapshot = read("chat/05-conversations.js")
        self.assertEqual(snapshot.count("LoroLoop.fromSnapshot(last, run)"), 2)  # a new message and one already on screen
        loop = read("loop-notice.js")
        self.assertIn("run.loop_notice", loop)

    def test_the_card_sits_under_the_steps_and_goes_with_the_turn(self) -> None:
        messages = read("chat/08-messages.js")
        self.assertLess(messages.index("${stepsHtml}"), messages.index("${LoroLoop.cardHtml(m, idx)}"))
        loop = read("loop-notice.js")
        self.assertIn("m.role === 'assistant' && m.streaming && m.loopNotice", loop)  # not streaming any more: no card
        self.assertIn('<script src="/static/loop-notice.js"></script>', read("../chat.html"))
        self.assertNotIn("<dialog", loop)  # a card inside the message, not a dialog over the chat

    def test_the_answers_call_the_route_and_say_what_was_done(self) -> None:
        loop = read("loop-notice.js")
        self.assertIn("'/runs/current/loop'", loop)
        self.assertIn("JSON.stringify({ conversation_id: activeConversationId, action, text })", loop)
        for action in ("'continue'", "'stop'", "'redirect'"):
            self.assertIn(action, loop)
        self.assertIn("body.delivered === 'live'", loop)
        self.assertIn("LoroLoop.answer(${idx}, 'continue')", loop)
        self.assertIn("LoroLoop.edit(${idx})", loop)
        self.assertIn("m.loopNotice = null", loop)  # answered: the card goes

    def test_what_is_being_typed_survives_the_redraws_of_a_turn_at_work(self) -> None:
        messages = read("chat/08-messages.js")
        self.assertIn("LoroLoop.keepTyping()", messages)
        self.assertIn("data-loop-text", read("loop-notice.js"))

    def test_the_settings_send_only_their_patch_and_hide_when_the_server_does_not_send_them(self) -> None:
        code = read("setup-automation.js")
        self.assertIn("patchAutomation({ loop_watch: wanted }", code)
        self.assertIn("patchAutomation({ loop_attempts: value }", code)
        self.assertIn("JSON.stringify({ automation: patch })", code)
        self.assertIn("typeof found.loop_watch === 'boolean' ? found.loop_watch : null", code)
        self.assertIn("Number.isInteger(attempts) && attempts >= 2 && attempts <= 10", code)
        self.assertIn("classList.toggle('hidden', automation.loop_watch === null)", code)
        self.assertIn("classList.toggle('hidden', automation.loop_attempts === null)", code)
        html = read("../setup.html")
        self.assertRegex(html, r'id="cfg-loop-attempts"[^>]*min="2"[^>]*max="10"')
        self.assertIn('type="number"', html)


if __name__ == "__main__":
    unittest.main()
