"""ORQ-VISTA-2: the web's «Worktree» tab: «Current run», the runs in progress, the badge and the task rows."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_web_orchestration_live import LIVE, OSASCRIPT, live_function
from web_page import chat_page_source


def run_js(script: str) -> object:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "worktree.js"
        path.write_text(script, encoding="utf-8")
        out = subprocess.run([OSASCRIPT or "", "-l", "JavaScript", str(path)], capture_output=True, text=True,
                             timeout=60, stdin=subprocess.DEVNULL, check=True).stdout
    return json.loads(out)


class WorktreeSourceTests(unittest.TestCase):
    def test_the_tab_is_called_worktree_and_opens_on_the_current_run(self) -> None:
        page = chat_page_source()
        self.assertIn('aria-label="Worktree"', page)
        self.assertIn('<span class="rp-tab-label">Worktree</span>', page)
        self.assertIn("view.mode = 'run';  // ORQ-VISTA-2: the tab always opens on the current run", LIVE)
        self.assertIn("[['run', 'Current run'], ['history', 'History']]", LIVE)

    def test_the_badge_mirrors_the_orchestrator_icon(self) -> None:
        badge = live_function("setBadge")
        self.assertIn("getElementById('rp-tab-live')", badge)
        self.assertIn("suggestions()", badge)
        self.assertIn("getElementById('orch-pending-badge')", live_function("watchSuggestions"))


@unittest.skipUnless(OSASCRIPT, "needs a JavaScript engine (macOS)")
class WorktreeRunTests(unittest.TestCase):
    RUNS = """
var runs = [{id: 1, title: 'old', state: 'done', tasks: ['a'], participants: ['principal', 'codex-1']},
            {id: 2, title: 'mid', state: 'running', tasks: ['b'], participants: ['principal', 'claude-1']},
            {id: 3, title: 'new', state: 'running', tasks: [], participants: ['principal']}];
"""

    def test_the_newest_running_run_by_default_and_the_chosen_one_while_it_runs(self) -> None:
        script = live_function("pickRun") + self.RUNS + """
JSON.stringify([pickRun(runs, [2, 3], null).id, pickRun(runs, [2, 3], 2).id, pickRun(runs, [3], 2).id,
                pickRun(runs, [], null).id, pickRun([], [], null)]);"""
        self.assertEqual(run_js(script), [3, 2, 3, 3, None])

    def test_the_view_of_one_run_keeps_only_its_tasks_people_and_messages(self) -> None:
        script = live_function("runView") + self.RUNS + """
var data = {tasks: [{id: 'a', state: 'done', executor_id: 'codex-1'}, {id: 'b', state: 'running', executor_id: 'claude-1', round: 2}],
  participants: [{id: 'principal'}, {id: 'codex-1'}, {id: 'claude-1'}],
  messages: [{run: 1, text: 'x'}, {run: 2, text: 'y'}, {run: 2, text: 'z'}],
  team: {decisions: [{task_id: 'a', status: 'pending_review'}], owner_questions: [{task_id: 'b'}]},
  home: {plan: {id: 'p'}}};
var v = runView(data, Object.assign({}, runs[1], {seconds: 60, cost: {tokens: 5}}));
JSON.stringify([v.tasks.map(function (t) { return t.id; }), v.participants.map(function (p) { return p.id; }),
  v.messages.length, v.summary.running, v.summary.rounds, v.summary.tokens, v.home.running, v.team.decisions.length,
  v.team.owner_questions.length, v.home.plan.id, v.tasks_total]);"""
        self.assertEqual(run_js(script), [["b"], ["principal", "claude-1"], 2, 1, 2, 5, ["b"], 0, 1, "p", 1])

    def test_attention_counts_what_waits_for_the_owner(self) -> None:
        script = live_function("attention") + """
JSON.stringify([attention(null), attention({state: 'idle'}),
  attention({state: 'waiting_answer', team: {owner_questions: [{}, {}]}, home: {plan: {}},
             tasks: [{now: {waiting: true}}, {now: null}]})]);"""
        self.assertEqual(run_js(script), [0, 0, 5])


if __name__ == "__main__":
    unittest.main()
