"""68: the web marks each executor report with how its task ended, from the server's fixed code."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_web_polling import function_source

OSASCRIPT = shutil.which("osascript")


@unittest.skipUnless(OSASCRIPT, "needs a JavaScript engine (macOS)")
class WebTaskStatusTests(unittest.TestCase):
    def test_each_code_gets_its_colour_and_old_reports_get_none(self) -> None:
        script = (
            "var LoroI18n = { t: function (s) { return s; } };\n"
            "var esc = function (s) { return String(s); };\n"
            + function_source("taskStatusChip")
            + "\nJSON.stringify(['done', 'done_with_problems', 'not_done', '', undefined].map(function (c) {"
              " var html = taskStatusChip({ taskStatus: c }); var tone = (html.match(/badge-(success|warning|error|outline)/) || [])[1];"
              " return [tone || null, (html.match(/>([^<]+)<\\/span>/) || [])[1] || null]; }));"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "status.js"
            path.write_text(script, encoding="utf-8")
            out = subprocess.run([OSASCRIPT or "", "-l", "JavaScript", str(path)], capture_output=True, text=True,
                                 timeout=60, stdin=subprocess.DEVNULL, check=True).stdout
        self.assertEqual(json.loads(out), [["success", "Task done"], ["warning", "Task done with problems"],
                                           ["error", "Task not done"], ["outline", "Status not reported"],
                                           [None, None]])


if __name__ == "__main__":
    unittest.main()
