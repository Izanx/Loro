"""The web tells the owner a turn that already answered only waits for commands it left in the background: the notice of
another conversation, the confirmation of Stop and the reason of a queued message. Every text is in the code and translated."""

import re
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "loro_api/web/static"
TEXTS = (
    "Waiting for background commands in another conversation",
    "Stop the commands",
    "Keep waiting",
    "The agent already answered. Stopping now ends its background commands.",
    "Waits for background commands to finish",
)


def read(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


class WebBackgroundWorkTests(unittest.TestCase):
    def test_each_text_is_in_the_code_and_has_its_spanish(self) -> None:
        code = "".join(read(name) for name in ("chat/03-run-events.js", "chat/05-conversations.js", "chat/07-queue-images.js"))
        dictionary = read("i18n.js")
        for text in TEXTS:
            self.assertIn(text, code, text)
            self.assertRegex(dictionary, rf"'{re.escape(text)}': '[^']+'", text)

    def test_the_queue_knows_the_reason_the_server_sends(self) -> None:
        self.assertIn("background_work: 'Waits for background commands to finish'", read("chat/07-queue-images.js"))

    def test_the_notice_of_another_conversation_reads_the_field_and_can_stop_the_commands(self) -> None:
        events = read("chat/03-run-events.js")
        self.assertIn("st.active_run.waiting_background", events)  # an older server has none: 0, the notice as before
        follow = read("chat/05-conversations.js")
        self.assertIn("secondary: stopConversation", follow)
        self.assertIn("/chat/cancel?conversation_id=", follow)

    def test_stop_asks_first_only_while_the_waiting_step_is_open(self) -> None:
        queue = read("chat/07-queue-images.js")
        self.assertIn("step.toolName === 'wait_background_subagents' && !step.endedMs", queue)
        self.assertIn("LoroDialog.confirm", queue)


if __name__ == "__main__":
    unittest.main()
