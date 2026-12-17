"""C-80: the model pill of the composer takes all the width left between «+» and the voice buttons.

Android always (phone widths); the web on phone widths only (a chat column under 540 px), since on a
desktop a pill from side to side would be out of proportion.
"""

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CHAT_HTML = REPO / "server/loro_api/web/chat.html"
MAIN_SCREEN = REPO / "app/src/main/java/dev/sergiomoral/loro/ui/ChatComposerBar.kt"


class ComposerModelPillTest(unittest.TestCase):
    def test_the_web_pill_grows_on_phone_widths_only(self) -> None:
        html = CHAT_HTML.read_text(encoding="utf-8")
        block = re.search(r"@container chat \(max-width: 539px\) \{(.*?)\n    \}", html, re.S)
        self.assertIsNotNone(block, "no phone-width rule for the composer")
        rules = block.group(1)
        self.assertRegex(rules, r"\.composer-primary \{ flex: 1 1 auto; \}")
        self.assertRegex(rules, r"#composer-model-btn \{ flex: 1 1 auto;")
        # Nothing outside that rule stretches the pill, so wide screens keep it as long as its text.
        outside = html.replace(block.group(0), "")
        self.assertNotRegex(outside, r"#composer-model-btn \{[^}]*flex: 1")

    def test_the_android_pill_takes_the_free_width(self) -> None:
        source = MAIN_SCREEN.read_text(encoding="utf-8")
        start = source.index("border = if (quotaRemaining == null)")  # the pill carries the quota as its outline
        pill = source[start:source.index("Choose model and mode", start)]
        self.assertIn(".weight(1f)", pill)
        content = source[source.index("Choose model and mode", start):]
        self.assertIn("Modifier.fillMaxWidth().padding(horizontal = 11.dp", content[:2500])


if __name__ == "__main__":
    unittest.main()
