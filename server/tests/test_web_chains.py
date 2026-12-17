"""74: the web shows «Waits for: …» for tasks that wait for others of their turn (chat, team rows and Live)."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_web_team import orch_function
from web_page import WEB

OSASCRIPT = shutil.which("osascript")


class WebChainSourceTests(unittest.TestCase):
    def test_the_events_and_the_saved_message_have_their_line(self) -> None:
        source = (WEB / "static" / "orchestrator.js").read_text(encoding="utf-8")
        self.assertIn("case 'delegation_waiting':", source)
        self.assertIn("case 'delegation_not_started':", source)
        self.assertIn("if (m.role === 'waiting') return [waitingLine(", source)
        live = (WEB / "static" / "orchestrator-live.js").read_text(encoding="utf-8")
        self.assertIn("Waits for: ${task.after.join(', ')}", live)
        self.assertIn("not_started:", live)
        i18n = (WEB / "static" / "i18n.js").read_text(encoding="utf-8")
        self.assertIn("'Waits for: {}': 'Espera a: {}'", i18n)


@unittest.skipUnless(OSASCRIPT, "needs a JavaScript engine (macOS)")
class WebChainLineTests(unittest.TestCase):
    def test_lines_say_what_each_task_waits_for(self) -> None:
        script = (
            "var LoroI18n = { t: function (s) { return s; } };\n"
            "var engineName = function (e) { return e === 'codex' ? 'Codex' : e; };\n"
            "var eventLine = function (icon, label) { return icon + '|' + label; };\n"
            + orch_function("runningFor") + "\n" + orch_function("quietMinutes") + "\n" + orch_function("teamRow") + "\n"
            + orch_function("shortTask") + "\n" + orch_function("waitsFor") + "\n" + orch_function("waitingLine") + "\n"
            + orch_function("delegationLine") + "\n"
            "JSON.stringify([\n"
            " waitingLine({ instruction: 'Run the tests\\nmore', after_titles: ['Change the API', 'Fix the UI'] }),\n"
            " delegationLine({ engine: 'codex', instruction: 'Run the tests', after_titles: ['Change the API'] }),\n"
            " delegationLine({ engine: 'codex', instruction: 'Change the API' }),\n"
            " teamRow({ pending: true, title: 'Run the tests', after: ['Change the API'], started_at: '2026-12-10T10:00:00Z',"
            " stall_seconds: 1, last_signal_at: '2026-01-01T00:00:00Z' })]);"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "chains.js"
            path.write_text(script, encoding="utf-8")
            out = subprocess.run([OSASCRIPT or "", "-l", "JavaScript", str(path)], capture_output=True, text=True,
                                 timeout=60, stdin=subprocess.DEVNULL, check=True).stdout
        self.assertEqual(json.loads(out), [
            "hourglass_top|Waits for: Change the API, Fix the UI · Run the tests",
            "assignment|Delegated to Codex · Run the tests · Waits for: Change the API",
            "assignment|Delegated to Codex · Change the API",
            "Run the tests · Waits for: Change the API",  # no executor, no clock and never «no sign»
        ])


if __name__ == "__main__":
    unittest.main()
