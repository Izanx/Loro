"""64: the web's row for each executor working in the background, and the socket event that refreshes it."""

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from web_page import WEB, chat_page_source

OSASCRIPT = shutil.which("osascript")


def orch_function(name: str) -> str:
    lines = (WEB / "static" / "orchestrator.js").read_text(encoding="utf-8").split("\n")
    start = next(i for i, line in enumerate(lines) if re.match(rf"  (async )?function {name}\(", line))
    end = next(i for i in range(start + 1, len(lines)) if lines[i] == "  }")
    return "\n".join(lines[start:end + 1])


class WebTeamSourceTests(unittest.TestCase):
    def test_the_team_event_reaches_the_orchestrator_view(self) -> None:
        self.assertIn("if (ev.type === 'team') { LoroOrch.teamUpdated(ev); teamChanged(ev); return; }", chat_page_source())
        self.assertIn('id="orch-running"', chat_page_source())  # CAP-27: under the last answer


@unittest.skipUnless(OSASCRIPT, "needs a JavaScript engine (macOS)")
class WebTeamRowTests(unittest.TestCase):
    def test_a_row_says_who_what_how_long_and_what_now(self) -> None:
        script = (
            "var LoroI18n = { t: function (s) { return s; } };\n"
            "var engineName = function (e) { return e === 'codex' ? 'Codex' : e; };\n"
            + orch_function("runningFor") + "\n" + orch_function("quietMinutes") + "\n" + orch_function("teamRow")
            + "\nvar start = Date.parse('2026-12-10T10:00:00Z'); var now = start + 4 * 60000 + 5000;"
              "var base = { executor_id: 'codex-1', engine: 'codex', title: 'Fix login', started_at: '2026-12-10T10:00:00+00:00' };\n"
              "JSON.stringify([\n"
              " teamRow(Object.assign({}, base, { step: 'Running' }), now),\n"
              " teamRow(Object.assign({}, base, { step: 'Running', progress: 'tests half way' }), now),\n"
              " teamRow(Object.assign({}, base, { step: 'Running', progress: 'x', waiting: true }), now),\n"
              " teamRow(Object.assign({}, base, { executor_id: '' }), now),\n"
              # CAP-27: past the server's threshold without a sign, it says so (not while it waits for you).
              " teamRow(Object.assign({}, base, { step: 'Running', stall_seconds: 120, last_signal_at: '2026-12-10T10:01:00+00:00' }), now),\n"
              " teamRow(Object.assign({}, base, { step: 'Running', stall_seconds: 300, last_signal_at: '2026-12-10T10:01:00+00:00' }), now),\n"
              " teamRow(Object.assign({}, base, { waiting: true, stall_seconds: 60, last_signal_at: '2026-12-10T10:00:00+00:00' }), now),\n"
              " teamRow(Object.assign({}, base, { started_at: '2026-12-10T08:55:00+00:00' }), now)]);"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "team.js"
            path.write_text(script, encoding="utf-8")
            out = subprocess.run([OSASCRIPT or "", "-l", "JavaScript", str(path)], capture_output=True, text=True,
                                 timeout=60, stdin=subprocess.DEVNULL, check=True).stdout
        self.assertEqual(json.loads(out), [
            # C-61: how long it has been working, in words
            "codex-1 · Fix login · In progress · 4 min · Running",
            "codex-1 · Fix login · In progress · 4 min · tests half way",
            "codex-1 · Fix login · In progress · 4 min · Waiting for your permission",
            "Codex · Fix login · In progress · 4 min",
            "codex-1 · Fix login · In progress · 4 min · No sign for 3 min",
            "codex-1 · Fix login · In progress · 4 min · Running",
            "codex-1 · Fix login · In progress · 4 min · Waiting for your permission",
            "codex-1 · Fix login · In progress · 1 h 9 min",
        ])


if __name__ == "__main__":
    unittest.main()
