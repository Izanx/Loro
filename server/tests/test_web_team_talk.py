"""CAP-13 on the web: team lines in the «Live view» and in the chat, the owner's card in «Waiting for you»."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_web_orchestration_live import LIVE, fold_helpers, live_function, text_helpers
from web_page import WEB

OSASCRIPT = shutil.which("osascript")
ORCH = (WEB / "static" / "orchestrator.js").read_text(encoding="utf-8")
CONVERSATIONS = (WEB / "static" / "chat" / "05-conversations.js").read_text(encoding="utf-8")
I18N = (WEB / "static" / "i18n.js").read_text(encoding="utf-8")
HOSTILE = '<img src=x onerror=alert(1)>'


def run(script: str) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "team.js"
        path.write_text(script, encoding="utf-8")
        return subprocess.run([OSASCRIPT or "", "-l", "JavaScript", str(path)], capture_output=True, text=True,
                              timeout=60, stdin=subprocess.DEVNULL, check=True).stdout.strip()


def team_helpers() -> str:
    start = LIVE.index("  const TEAM_NOTICES = {")
    end = LIVE.index("  /** The team conversation, or only what")
    return text_helpers() + fold_helpers() + LIVE[start:end]


STUBS = """
var t = function (x) { return x; };
var esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) {
  return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]; }); };
var icon = function (name) { return '[' + name + ']'; };
var clock = function () { return '10:00'; };
var stamp = function () { return '10:00'; };
var LoroDialog = {ui: {primary: 'btn'}};
"""


@unittest.skipUnless(OSASCRIPT, "needs a JavaScript engine (macOS)")
class WebTeamRenderTests(unittest.TestCase):
    def test_team_lines_escape_the_agents_text_and_word_the_codes(self) -> None:
        script = STUBS + team_helpers() + f"""
var h = {json.dumps(HOSTILE)};
JSON.stringify([
  sayText({{kind: 'board_note', text: h}}),
  sayText({{kind: 'team_notice', detail: 'board_closed', text: ''}}),
  sayText({{kind: 'decision', question: h, text: '', files: [h]}}),
  sayTags({{kind: 'owner_card', to_owner: true}}),
  sayTags({{kind: 'team_answer', delivered: 'injected'}}),
  sayTags({{kind: 'decision', status: 'closed'}})]);"""
        note, closed, decision, card, heard, reviewed = json.loads(run(script))
        for html in (note, decision):
            self.assertNotIn("<img", html)
            self.assertIn("&lt;img", html)
        self.assertIn("The team board closed for this round", closed)
        self.assertIn("(not stated)", decision)
        self.assertIn("Card for you", card)
        self.assertIn("Heard while working", heard)
        self.assertIn("Reviewed", reviewed)

    def test_the_team_block_lists_cards_and_decisions_pending_review(self) -> None:
        script = STUBS + team_helpers() + live_function("decisionRow") + "\n" + live_function("ownerCard") + "\n" \
            + live_function("teamBlock") + f"""
var h = {json.dumps(HOSTILE)};
var data = {{tasks: [{{id: 'd1'}}], team: {{pending_review: 1,
  owner_questions: [{{id: 'qaaaaaaaaaa', question: h, options: ['Yes', h], executor_id: 'codex-1', stopped: true}}],
  decisions: [{{id: 'dbbbbbbbbbb', task_id: 'd1', question: h, chosen: 'Keep', files: ['a.py:1'], status: 'pending_review',
               executor_id: 'codex-1'}}]}}}};
teamBlock(data);"""
        html = run(script)
        self.assertNotIn("<img", html)
        self.assertIn('data-team-answer="qaaaaaaaaaa"', html)
        self.assertIn("That part stopped until you answer", html)
        self.assertIn("Pending review", html)
        self.assertIn("1 pending review", html)
        self.assertIn('data-task="d1"', html)
        self.assertEqual(run(STUBS + team_helpers() + live_function("decisionRow") + "\n" + live_function("ownerCard")
                             + "\n" + live_function("teamBlock") + "\nteamBlock({team: {}});"), "")


class WebTeamSourceTests(unittest.TestCase):
    def test_the_chat_shows_team_lines_live_and_when_reopened(self) -> None:
        self.assertIn("case 'team_message':", ORCH)
        self.assertIn("if (m.role === 'team') return [teamLine({ ...meta, text: m.text })];", ORCH)
        for kind in ("note", "question", "answer", "message", "owner_question", "timeout", "owner_timeout",
                     "owner_dismissed", "decision", "decision_closed", "board_closed"):
            self.assertIn(f"case '{kind}':", live_function_of(ORCH, "teamLine"))

    def test_waiting_for_you_answers_the_card_or_leaves_it_for_later(self) -> None:
        self.assertIn("team_question: LoroI18n.t('Reply')", CONVERSATIONS)
        self.assertIn("LoroOrchLive.answerTeamQuestion(item.conversation_id", CONVERSATIONS)
        self.assertIn("LoroI18n.t('Leave for later')", CONVERSATIONS)
        answer = live_function("answerTeamQuestion")
        self.assertIn("/team/questions/", answer)
        self.assertIn("LoroDialog.choose", answer)
        self.assertIn("LoroDialog.ask", answer)

    def test_every_template_of_the_team_lines_has_its_spanish(self) -> None:
        for text in ("Board note from {}", "{} asks the principal", "The principal answers {}", "You answered {}",
                     "The principal writes to {}", "{} decided without an answer", "Questions: {}/{}",
                     "{} pending review", "No answer from you: that part of {} stopped"):
            self.assertIn(f"'{text}':", I18N)


def live_function_of(source: str, name: str) -> str:
    lines = source.split("\n")
    start = next(i for i, line in enumerate(lines) if line.startswith(f"  function {name}("))
    end = next(i for i in range(start + 1, len(lines)) if lines[i] == "  }")
    return "\n".join(lines[start:end + 1])


if __name__ == "__main__":
    unittest.main()
