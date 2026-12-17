"""The web chat keeps the reader at the end when the room around the list changes (pill, queue panel, keyboard)."""

import re
import shutil
import subprocess
import unittest

from web_page import WEB

NODE = shutil.which("node") or "/opt/homebrew/bin/node"
SOURCE = (WEB / "static" / "chat" / "08-messages.js").read_text(encoding="utf-8")


class StickToEndTest(unittest.TestCase):
    def test_the_list_observes_its_own_size_and_its_content(self):
        self.assertIn("new ResizeObserver(follow)", SOURCE)
        self.assertIn("observer.observe(scroller)", SOURCE)
        self.assertIn("observer.observe(box)", SOURCE)

    @unittest.skipUnless(shutil.which("node") or __import__("os").path.exists(NODE), "node is not installed")
    def test_only_a_reader_near_the_end_is_kept_there(self):
        match = re.search(r"function chatShouldStick\(.*?\n    \}\n", SOURCE, re.S)
        self.assertIsNotNone(match)
        script = match.group(0) + """
const ok = (a, b) => { if (a !== b) { console.error('expected', b, 'got', a); process.exit(1); } };
ok(chatShouldStick(1000, 600, 400), true);     // exactly at the end
ok(chatShouldStick(1000, 500, 400), true);     // 100 px away: still near
ok(chatShouldStick(1000, 300, 400), false);    // went up reading
"""
        result = subprocess.run([NODE, "-e", script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
