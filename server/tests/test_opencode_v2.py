"""OpenCode 2: `run` without --dir/--variant, history in the flat export format."""
import unittest
from unittest import mock

from loro_api.adapters import opencode


class OpenCodeV2Test(unittest.TestCase):
    def test_flags_are_read_from_the_help(self) -> None:
        opencode._RUN_FLAGS.clear()
        out = mock.Mock(stdout="FLAGS\n  --session, -s string\n  --model, -m string\n  --format choice\n")
        with mock.patch("subprocess.run", return_value=out):
            flags = opencode.run_flags("/x/opencode-v2")
        self.assertNotIn("--dir", flags)
        self.assertNotIn("--variant", flags)
        self.assertIn("--model", flags)

    def test_unreadable_help_keeps_the_old_flags(self) -> None:
        opencode._RUN_FLAGS.clear()
        with mock.patch("subprocess.run", side_effect=OSError):
            self.assertEqual(opencode.run_flags("/x/opencode-old"), frozenset({"--dir", "--variant"}))

    def test_flat_export_becomes_history(self) -> None:
        export = {"info": {}, "messages": [
            {"type": "user", "text": "hola", "time": {"created": 1797239143669}},
            {"type": "user", "outcome": "succeeded", "time": {"created": 1797239143670}},
            {"type": "assistant", "time": {"created": 1797239143700}, "content": [
                {"type": "tool", "name": "read", "state": {"status": "completed", "input": {"path": "a.txt"},
                                                           "content": [{"type": "text", "text": "uno"}]}},
                {"type": "text", "text": "listo"},
            ]},
        ]}
        messages = opencode._export_messages(export, 50)
        self.assertEqual([m["role"] for m in messages], ["user", "assistant"])
        step = messages[1]["steps"][0]
        self.assertEqual((step["detail"], step["output"], step["step_state"]), ("a.txt", "uno", "DONE"))
        self.assertEqual(messages[1]["text"], "listo")

    def test_api_sessions_get_the_old_shape(self) -> None:
        payload = {"data": [{"id": "ses_1", "title": "t", "time": {"created": 1, "updated": 2},
                             "location": {"directory": "/work/a"}}]}
        item = opencode._session_items(payload)[0]
        self.assertEqual((item["directory"], item["created"], item["updated"]), ("/work/a", 1, 2))


if __name__ == "__main__":
    unittest.main()
