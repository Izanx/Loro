"""C-82 on the web: a file the principal sends again in the same answer replaces the earlier card."""

import json
import subprocess
import unittest

from test_web_orchestrator_reattach import NODE, orch_function


@unittest.skipUnless(NODE, "needs node")
class SentFilesTest(unittest.TestCase):
    def merged(self, known: list[dict], sent: list[dict]) -> list[str]:
        script = orch_function("withSentFiles") + f"\nconsole.log(JSON.stringify(withSentFiles({json.dumps(known)}, {json.dumps(sent)}).map(f => f.id)));"
        out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30)
        return json.loads(out.stdout)

    def test_a_file_sent_again_replaces_the_earlier_card(self) -> None:
        apk = {"filename": "app-play-debug.apk", "name": "app-play-debug.apk"}
        self.assertEqual(self.merged([{**apk, "id": "old"}], [{**apk, "id": "new"}]), ["new"])

    def test_different_files_are_all_kept(self) -> None:
        self.assertEqual(self.merged([{"id": "s", "filename": "captura.png"}], [{"id": "a", "filename": "app.apk"}]), ["s", "a"])

    def test_the_same_file_twice_is_shown_once(self) -> None:
        self.assertEqual(self.merged([{"id": "a", "filename": "x.apk"}], [{"id": "a", "filename": "x.apk"}]), ["a"])

    def test_the_history_uses_it(self) -> None:
        from test_web_orchestrator_reattach import ORCH
        self.assertIn("a.atts = withSentFiles(a.atts, m.meta?.attachments || []);", ORCH)


if __name__ == "__main__":
    unittest.main()
