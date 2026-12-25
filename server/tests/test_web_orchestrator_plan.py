"""Task 73 on the web: the profile option, the plan card with its three buttons and the planned tasks in «Live»."""

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from web_page import WEB, chat_page_source

OSASCRIPT = shutil.which("osascript")
ORCH = (WEB / "static" / "orchestrator.js").read_text(encoding="utf-8")
LIVE = (WEB / "static" / "orchestrator-live.js").read_text(encoding="utf-8")


def orch_function(name: str) -> str:
    lines = ORCH.split("\n")
    start = next(i for i, line in enumerate(lines) if re.match(rf"  (async )?function {name}\(", line))
    end = next(i for i in range(start + 1, len(lines)) if lines[i] == "  }")
    return "\n".join(lines[start:end + 1])


class PlanSourceTests(unittest.TestCase):
    def test_the_profile_option_is_saved_with_the_other_switches(self) -> None:
        self.assertIn("plan_first: Boolean(sp.plan_first)", ORCH)  # CAP-29: fromProfile(sp)
        self.assertIn("else if (toggle === 'plan_first') state.plan_first = on;", ORCH)
        self.assertIn("LoroI18n.t('Show the plan before delegating')", ORCH)

    def test_go_ahead_sends_the_plan_id_and_change_writes_without_a_prefix(self) -> None:
        self.assertIn("execute('', { plan_action: 'approve', plan_id: m.plan.id })", ORCH)
        self.assertIn("/plans/${encodeURIComponent(m.plan.id)}/cancel", ORCH)
        page = chat_page_source()
        self.assertIn("${LoroOrch.planCard(m, idx)}", page)
        self.assertIn("if (reply && text && !reply.plan) prompt = questionReplyText(reply.question, text);", page)

    def test_the_live_home_lists_the_planned_tasks(self) -> None:
        self.assertIn("h.plan?.items", LIVE)
        self.assertIn("group('planned', t('Planned'), h.planned, t('Nothing waiting.'), planned)", LIVE)


@unittest.skipUnless(OSASCRIPT, "needs a JavaScript engine (macOS)")
class PlanCardTests(unittest.TestCase):
    def card(self, status: str, streaming: bool = False) -> str:
        script = """
var esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return '&#' + c.charCodeAt(0) + ';'; }); };
var LoroI18n = { t: function (s) { return s; } };
var LoroModels = { current: function (id) { return id; } };
var isActive = function () { return true; };
var engineName = function (id) { return id === 'codex' ? 'Codex' : id; };
var isStreaming = __STREAMING__;
var plan = {id: 'p1', status: '__STATUS__', rounds: 2, max_rounds: 3, items: [
  {n: 1, step: 1, title: 'Arregla A', instruction: 'Arregla A', executor_id: 'c1', engine: 'codex', model: 'gpt'},
  {n: 2, step: 1, title: 'Arregla B', instruction: 'Arregla B', executor_id: 'c2', engine: 'codex', model: ''},
  {n: 3, step: 2, title: 'Prueba', instruction: 'Prueba', executor_id: '', engine: '', model: '', unavailable: 'Sin cuota'}]};
var messages = [{role: 'user'}, {role: 'assistant', streaming: false, plan: plan}];
""".replace("__STREAMING__", "true" if streaming else "false").replace("__STATUS__", status) + orch_function("pendingPlanMessage") + "\n" + orch_function("planCard") + """
JSON.stringify(planCard(messages[1], 1));"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan.js"
            path.write_text(script, encoding="utf-8")
            out = subprocess.run([OSASCRIPT or "", "-l", "JavaScript", str(path)], capture_output=True, text=True,
                                 timeout=60, stdin=subprocess.DEVNULL, check=True).stdout
        return str(json.loads(out))

    def test_a_waiting_plan_shows_its_steps_engines_rounds_and_three_buttons(self) -> None:
        html = self.card("pending")
        for text in ("Step 1", "at the same time", "Step 2", "c1 · Codex · gpt", "No executor available now", "Sin cuota",
                     "Estimated rounds: 2 of 3", "LoroOrch.approvePlan()", "LoroOrch.changePlan()", "LoroOrch.cancelPlan()"):
            self.assertIn(text, html)

    def test_an_answered_plan_or_a_running_turn_has_no_buttons(self) -> None:
        for status, streaming, label in (("approved", False, "Plan approved"), ("cancelled", False, "Plan cancelled"),
                                         ("replaced", False, "Plan changed"), ("pending", True, "Waiting for your answer")):
            html = self.card(status, streaming)
            self.assertIn(label, html)
            self.assertNotIn("approvePlan", html)


if __name__ == "__main__":
    unittest.main()
