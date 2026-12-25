"""The web side of the task state: the chip under the owner's message, its read-only sheet with «Forget this state», the line of
the interrupted-turn card and the switch of Settings → Automation. Texts are translated; the pure formatting runs under node."""

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "loro_api/web/static"
TEXTS = (
    "Resumed from the saved state",
    "Saved state of the task",
    "Forget this state",
    "State forgotten.",
    "There is no saved state any more.",
    "It saved where it was:",
    "Save where long tasks stand",
    "Agents write down their progress so a task can go on after a quota cut, a restart or a change of model.",
    "Task state on.",
    "Task state off.",
    "Done so far",
)


def read(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


class WebTaskStateTests(unittest.TestCase):
    def test_every_text_is_in_the_code_and_has_its_spanish(self) -> None:
        code = read("task-state.js") + read("setup-automation.js") + read("../setup.html")
        dictionary = read("i18n.js")
        for text in TEXTS:
            self.assertIn(text.replace("'", "\\'"), code, text)
            self.assertRegex(dictionary, rf"'{re.escape(text)}': '[^']+'", text)
        self.assertNotIn("checkpoint", read("task-state.js").lower())

    def test_the_turn_marks_come_from_the_event_and_from_the_snapshot(self) -> None:
        self.assertIn("if (ev.task_state_resumed) LoroTaskState.mark(messages)", read("chat/03-run-events.js"))
        self.assertIn("if (run.task_state_resumed) LoroTaskState.mark(messages)", read("chat/05-conversations.js"))

    def test_the_chip_sits_under_the_owner_message_and_the_interrupted_card_has_its_line(self) -> None:
        messages = read("chat/08-messages.js")
        self.assertLess(messages.index("${userTextHtml(m.text)}"), messages.index("${LoroTaskState.chipHtml(m, idx)}"))
        self.assertIn("LoroTaskState.savedLine(run)", read("relay.js"))
        self.assertIn('<script src="/static/task-state.js"></script>', read("../chat.html"))

    def test_the_sheet_reads_and_forgets_through_the_route_and_a_404_is_said_short(self) -> None:
        code = read("task-state.js")
        self.assertIn("/task-state?engine=", code)
        self.assertIn("method: 'DELETE'", code)
        self.assertIn("res.status !== 404", code)

    def test_the_switch_is_hidden_when_the_server_does_not_send_it_and_sends_a_partial_patch(self) -> None:
        code = read("setup-automation.js")
        self.assertIn("typeof found.task_state === 'boolean' ? found.task_state : null", code)
        self.assertIn("classList.toggle('hidden', automation.task_state === null)", code)
        self.assertIn("patchAutomation({ task_state: wanted }", code)
        html = read("../setup.html")
        self.assertRegex(html, r'id="task-state-row" class="hidden')
        self.assertIn('id="cfg-task-state"', html)

    @unittest.skipUnless(shutil.which("node") or Path("/opt/homebrew/bin/node").exists(), "node is not installed")
    def test_the_pure_formatting_under_node(self) -> None:
        node = shutil.which("node") or "/opt/homebrew/bin/node"
        script = """
        global.window = {};
        global.LoroSafe = { esc: (s) => String(s) };
        global.LoroI18n = { t: (s) => s };
        require(process.argv[1]);
        const S = window.LoroTaskState;
        const state = { goal: ' Ship it ', done: ['a', ' ', 'b'], failed: [], next: 'fix the grid', notes: 'x' };
        const list = [{ role: 'user' }, { role: 'assistant' }, { role: 'user' }, { role: 'assistant' }];
        console.log(JSON.stringify({
          sections: S.sections(state),
          none: S.sections({}),
          saved: S.savedLine({ saved_next: ' go on ' }),
          nothing: S.savedLine({}),
          marked: S.mark(list), second: list[2].resumedState === true, first: list[0].resumedState === undefined,
          chip: S.chipHtml(list[2], 2).includes('Resumed from the saved state'),
          noChip: S.chipHtml(list[0], 0) === '' && S.chipHtml({ role: 'assistant', resumedState: true }, 1) === '',
        }));
        """
        out = subprocess.run([node, "-e", script, str(STATIC / "task-state.js")], capture_output=True, text=True, check=True).stdout
        got = json.loads(out)
        self.assertEqual([s["title"] for s in got["sections"]], ["Goal", "Done so far", "Next"])  # nothing empty is listed
        self.assertEqual(got["sections"][1]["lines"], ["a", "b"])
        self.assertEqual(got["none"], [])
        self.assertEqual((got["saved"], got["nothing"]), ("It saved where it was: go on", ""))
        self.assertTrue(all(got[key] for key in ("marked", "second", "first", "chip", "noChip")))


if __name__ == "__main__":
    unittest.main()
