"""Open conversation tabs can be reordered (CAP-19): the pure move keeps every tab and ignores unknown ones."""

import json
import shutil
import subprocess
import unittest

from web_page import WEB

NODE = shutil.which("node") or "/opt/homebrew/bin/node"
SCRIPT = (WEB / "static" / "chat-tabs.js").read_text(encoding="utf-8")


def reorder(tabs, tab_id, before):
    code = (
        "const window = {}; const LoroSafe = { esc: (s) => s }; const localStorage = {};\n"
        + SCRIPT
        + f"\nconsole.log(JSON.stringify(window.LoroTabs.reorder({json.dumps(tabs)}, {json.dumps(tab_id)}, {json.dumps(before)}).map(t => t.id)));"
    )
    return json.loads(subprocess.run([NODE, "-e", code], capture_output=True, text=True, check=True).stdout)


@unittest.skipUnless(shutil.which("node") or __import__("os").path.exists(NODE), "node is not installed")
class ChatTabsOrderTest(unittest.TestCase):
    TABS = [{"id": "a"}, {"id": "b"}, {"id": "c"}]

    def test_moves_before_another_tab(self):
        self.assertEqual(reorder(self.TABS, "c", "a"), ["c", "a", "b"])
        self.assertEqual(reorder(self.TABS, "a", "c"), ["b", "a", "c"])

    def test_empty_target_moves_to_the_end(self):
        self.assertEqual(reorder(self.TABS, "a", ""), ["b", "c", "a"])

    def test_unknown_tabs_and_same_tab_change_nothing(self):
        self.assertEqual(reorder(self.TABS, "zzz", "a"), ["a", "b", "c"])
        self.assertEqual(reorder(self.TABS, "a", "zzz"), ["a", "b", "c"])
        self.assertEqual(reorder(self.TABS, "b", "b"), ["a", "b", "c"])


if __name__ == "__main__":
    unittest.main()
