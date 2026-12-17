"""ORQ-VISTA: the web's «Live view» tab and the team window over the chat (CAP-12)."""

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from web_page import WEB, chat_page_source

OSASCRIPT = shutil.which("osascript")
LIVE = (WEB / "static" / "orchestrator-live.js").read_text(encoding="utf-8")


def live_function(name: str) -> str:
    lines = LIVE.split("\n")
    start = next(i for i, line in enumerate(lines) if re.match(rf"  (async )?function {name}\(", line))
    end = next(i for i in range(start + 1, len(lines)) if lines[i] == "  }")
    return "\n".join(lines[start:end + 1])


class WebLiveSourceTests(unittest.TestCase):
    def test_the_tab_sits_next_to_the_settings_and_follows_the_socket(self) -> None:
        page = chat_page_source()
        self.assertLess(page.index('id="rp-tab-live"'), page.index('id="rp-tab-orchestration"'))
        self.assertIn('id="rp-live-pane"', page)
        self.assertIn('id="orch-team-float"', page)
        self.assertIn('/static/orchestrator-live.js', page)
        self.assertIn("if (ev.type === 'orchestration_live') { LoroOrchLive.onSocket(ev); return; }", page)
        self.assertIn("live: { pane: 'rp-live-pane'", page)

    def test_it_reads_the_live_endpoint_and_never_polls_the_server(self) -> None:
        self.assertIn("/live`", LIVE)
        self.assertNotIn("setInterval", LIVE)

    def test_the_report_and_the_diagram_download_from_the_export_endpoint(self) -> None:  # 58
        self.assertIn('data-export="html"', LIVE)
        self.assertIn('data-export="svg"', LIVE)
        export = live_function("exportFile")
        self.assertIn("/export?format=", export)
        self.assertIn("Content-Disposition", export)
        self.assertIn("link.download = name", export)

    def test_chat_cards_open_the_task_in_the_tab_and_running_tasks_can_be_stopped(self) -> None:
        """C-62: «View task» of the chat opens its card in Worktree; C-64: «Stop» with a reason; C-65: no more
        «View conversation» in the card, an «Activity» section instead."""
        orch = (WEB / "static" / "orchestrator.js").read_text(encoding="utf-8")
        queue = (WEB / "static" / "chat" / "07-queue-images.js").read_text(encoding="utf-8")
        self.assertIn("LoroOrchLive.openTask(task.dataset.chatDelegation)", queue)
        self.assertIn('onclick="LoroOrchLive.openTask(${id})"', orch)
        self.assertIn('onclick="LoroOrch.stopTask(${id})"', orch)
        self.assertNotIn("View conversation", live_function("taskCard"))
        self.assertIn("section(t('Activity'), taskActivity(task), 'card-activity')", live_function("taskCard"))
        stop = live_function("stopTask")
        self.assertIn("/stop`", stop)
        self.assertIn("allowEmpty: true", stop)
        # The clocks of running tasks move on their own, without asking the server again.
        self.assertNotIn("apiFetch", live_function("tick"))

    def test_the_detail_has_a_draggable_divider(self) -> None:
        self.assertIn("LoroSplit.attach(body, { name: 'orch-live-detail'", LIVE)


def fold_helpers() -> str:
    """The folding helpers of the tab, with a localStorage that keeps nothing, to run them on their own."""
    start = LIVE.index("  const FOLDS_KEY = ")
    end = LIVE.index("  // ---------- the graph")
    return "var localStorage = {getItem: function () { return null; }, setItem: function () {}};\n" + LIVE[start:end]


def text_helpers() -> str:
    """C-67: newest first, Markdown and «Show more», with an empty `view` (no text opened yet)."""
    start = LIVE.index("  const newestFirst = ")
    end = LIVE.index("  // ---------- folding sections")
    return "var view = {expanded: new Set(), full: {}};\n" + LIVE[start:end]


def run_js(script: str) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "live.js"
        path.write_text(script, encoding="utf-8")
        return subprocess.run([OSASCRIPT or "", "-l", "JavaScript", str(path)], capture_output=True, text=True,
                              timeout=60, stdin=subprocess.DEVNULL, check=True).stdout


@unittest.skipUnless(OSASCRIPT, "needs a JavaScript engine (macOS)")
class WebLiveGraphTests(unittest.TestCase):
    def test_tasks_leave_the_principal_and_come_back_in_parallel_lanes(self) -> None:
        script = live_function("graphRows") + """
var tasks = [
  {id: 'a', executor_id: 'codex-1', state: 'done', created_at: '2026-12-10T10:00:00Z', ended_at: '2026-12-10T10:05:00Z'},
  {id: 'b', executor_id: 'claude-1', state: 'running', created_at: '2026-12-10T10:01:00Z', ended_at: null},
  {id: 'c', executor_id: 'codex-1', state: 'failed', created_at: '2026-12-10T10:06:00Z', ended_at: '2026-12-10T10:07:00Z'}];
var lanes = {'codex-1': 1, 'claude-1': 2};
var rows = graphRows(tasks, function (id) { return lanes[id]; });
JSON.stringify(rows.map(function (r) {
  return [r.kind, r.task ? r.task.id : r.tasks.map(function (t) { return t.id; }).join(','),
          r.through.map(function (o) { return o.lane; }).join(',')];
}));"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "live.js"
            path.write_text(script, encoding="utf-8")
            out = subprocess.run([OSASCRIPT or "", "-l", "JavaScript", str(path)], capture_output=True, text=True,
                                 timeout=60, stdin=subprocess.DEVNULL, check=True).stdout
        self.assertEqual(json.loads(out), [  # C-63: newest first, like `git log`
            ["now", "b", ""],          # what is still open
            ["merge", "c", "2"],
            ["fork", "c", "2"],
            ["merge", "a", "2"],       # b's lane passes through while a comes back
            ["fork", "b", "1"],        # a still runs beside it
            ["fork", "a", ""],
        ])

    def test_each_task_still_open_has_its_own_row(self) -> None:
        """C-63: several tasks at work: one row each, on its lane, with the others' lanes passing through."""
        script = live_function("graphRows") + """
var tasks = [
  {id: 'a', executor_id: 'codex-1', state: 'running', created_at: '2026-12-10T10:00:00Z', ended_at: null},
  {id: 'b', executor_id: 'claude-1', state: 'running', created_at: '2026-12-10T10:01:00Z', ended_at: null}];
var lanes = {'codex-1': 1, 'claude-1': 2};
JSON.stringify(graphRows(tasks, function (id) { return lanes[id]; }).map(function (r) {
  return [r.kind, r.task.id, r.lane, r.through.map(function (o) { return o.lane; }).join(',')];
}));"""
        # Only the lines of the rows above cross a row: a's line ends at its own dot, under b's row.
        self.assertEqual(json.loads(run_js(script)), [
            ["now", "b", 2, ""], ["now", "a", 1, "2"], ["fork", "b", 2, "1"], ["fork", "a", 1, ""]])

    def test_tasks_of_one_executor_open_together_get_their_own_columns(self) -> None:
        """C-95: same colour (lane), different columns; non-overlapping ones reuse the lane; no growth without overlap."""
        script = live_function("graphRows") + "\n" + live_function("graphColumns") + """
var lanes = {'w1': 1, 'w2': 2};
var lane = function (id) { return lanes[id]; };
var together = [
  {id: 'a', executor_id: 'w1', state: 'running', created_at: '2026-12-10T10:00:00Z'},
  {id: 'b', executor_id: 'w1', state: 'running', created_at: '2026-12-10T10:01:00Z'},
  {id: 'c', executor_id: 'w1', state: 'running', created_at: '2026-12-10T10:02:00Z'}];
var seq = [
  {id: 'a', executor_id: 'w1', state: 'done', created_at: '2026-12-10T10:00:00Z', ended_at: '2026-12-10T10:05:00Z'},
  {id: 'b', executor_id: 'w1', state: 'done', created_at: '2026-12-10T10:06:00Z', ended_at: '2026-12-10T10:08:00Z'},
  {id: 'c', executor_id: 'w2', state: 'running', created_at: '2026-12-10T10:01:00Z'}];
var many = []; for (var i = 0; i < 12; i++) many.push({id: 't' + i, executor_id: 'w1', state: 'running', created_at: '2026-12-10T10:' + (i < 10 ? '0' : '') + i + ':00Z'});
var r1 = graphRows(together, lane, 3), r2 = graphRows(seq, lane, 3), r3 = graphRows(many, lane, 3);
JSON.stringify({
  now: r1.filter(function (r) { return r.kind === 'now'; }).map(function (r) { return [r.task.id, r.lane, r.col]; }),
  cols1: graphColumns(r1, 3), cols2: graphColumns(r2, 3), cols3: graphColumns(r3, 3),
  seq: r2.map(function (r) { return r.col; })});"""
        out = json.loads(run_js(script))
        self.assertEqual({r[0]: r[2] for r in out["now"]}, {"a": 1, "b": 3, "c": 4})
        self.assertTrue(all(r[1] == 1 for r in out["now"]))
        self.assertEqual((out["cols1"], out["cols2"], out["cols3"]), (5, 3, 9))
        self.assertEqual(set(out["seq"]), {1, 2})

    def test_extra_columns_are_shared_by_all_executors_and_reused_when_free(self) -> None:
        """C-95: six past overlaps of other executors must not use up the columns of three new simultaneous tasks."""
        script = live_function("graphRows") + "\n" + live_function("graphColumns") + """
var lanes = {'o1': 1, 'o2': 2, 'o3': 3, 'o4': 4, 'o5': 5, 'o6': 6, 'w': 7};
var lane = function (id) { return lanes[id]; };
var iso = function (m) { return '2026-12-10T' + (10 + Math.floor(m / 60)) + ':' + (m % 60 < 10 ? '0' : '') + (m % 60) + ':00Z'; };
var tasks = [];
['o1', 'o2', 'o3', 'o4', 'o5', 'o6'].forEach(function (e, i) {  // each pair overlaps once, then closes
  tasks.push({id: e + 'a', executor_id: e, state: 'done', created_at: iso(i * 10), ended_at: iso(i * 10 + 5)});
  tasks.push({id: e + 'b', executor_id: e, state: 'done', created_at: iso(i * 10 + 1), ended_at: iso(i * 10 + 4)});
});
['x', 'y', 'z'].forEach(function (id, i) { tasks.push({id: id, executor_id: 'w', state: 'running', created_at: iso(100 + i)}); });
var rows = graphRows(tasks, lane, 8);
var now = {}; rows.filter(function (r) { return r.kind === 'now'; }).forEach(function (r) { now[r.task.id] = r.col; });
var past = rows.filter(function (r) { return r.kind === 'fork' && r.task.id === 'o6b'; })[0].col;
// reuse: b overlaps a, closes; c starts after b closed while a still runs
var reuse = graphRows([
  {id: 'a', executor_id: 'w', state: 'running', created_at: iso(0)},
  {id: 'b', executor_id: 'w', state: 'done', created_at: iso(1), ended_at: iso(2)},
  {id: 'c', executor_id: 'w', state: 'running', created_at: iso(3)}], lane, 8);
var forks = {}; reuse.filter(function (r) { return r.kind === 'fork'; }).forEach(function (r) { forks[r.task.id] = r.col; });
var open6 = []; for (var i = 0; i < 9; i++) open6.push({id: 't' + i, executor_id: 'w', state: 'running', created_at: iso(i)});
JSON.stringify({now: now, past: past, forks: forks, max: Math.max.apply(null, graphRows(open6, lane, 8).map(function (r) { return r.col; }))});"""
        out = json.loads(run_js(script))
        self.assertEqual(out["now"], {"x": 7, "y": 8, "z": 9})  # three distinct columns
        self.assertEqual(out["past"], 8)                        # the history only used the first extra column
        self.assertEqual(out["forks"], {"a": 7, "b": 8, "c": 8})  # c reuses b's freed column
        self.assertEqual(out["max"], 13)                         # 8 + 6 - 1: the last is shared past six at once

    def test_rows_of_another_day_carry_the_short_date(self) -> None:
        """C-63: «11/12 14:05» when it is not today, only the time when it is."""
        script = ("var LoroI18n = { locale: function () { return 'es-ES'; } };\n" + live_function("stamp") + """
var now = new Date(2026, 11, 12, 18, 0);
JSON.stringify([stamp(new Date(2026, 11, 12, 9, 5).toISOString(), now),
                stamp(new Date(2026, 11, 11, 14, 5).toISOString(), now), stamp('', now)]);""")
        self.assertEqual(json.loads(run_js(script)), ["09:05", "11/12 14:05", ""])

    def test_a_stopped_task_without_an_end_is_not_open_now(self) -> None:
        script = live_function("graphRows") + """
var tasks = [{id: 'a', executor_id: 'codex-1', state: 'stopped', created_at: '2026-12-10T10:00:00Z', ended_at: null}];
JSON.stringify(graphRows(tasks, function () { return 1; }).map(function (r) { return r.kind; }));"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "live.js"
            path.write_text(script, encoding="utf-8")
            out = subprocess.run([OSASCRIPT or "", "-l", "JavaScript", str(path)], capture_output=True, text=True,
                                 timeout=60, stdin=subprocess.DEVNULL, check=True).stdout
        self.assertEqual(json.loads(out), ["merge", "fork"])  # closed at its last known time

    def test_a_stopped_task_without_an_end_does_not_cross_the_later_rows(self) -> None:
        script = live_function("graphRows") + """
var tasks = [
  {id: 'a', executor_id: 'codex-1', state: 'stopped', created_at: '2026-12-10T10:00:00Z', ended_at: null},
  {id: 'b', executor_id: 'claude-1', state: 'done', created_at: '2026-12-10T10:01:00Z', ended_at: '2026-12-10T10:02:00Z'}];
var lanes = {'codex-1': 1, 'claude-1': 2};
JSON.stringify(graphRows(tasks, function (id) { return lanes[id]; }).map(function (r) {
  return [r.kind, r.task.id, r.through.map(function (o) { return o.lane; }).join(',')];
}));"""
        self.assertEqual(json.loads(run_js(script)), [
            ["merge", "b", ""], ["fork", "b", ""], ["merge", "a", ""], ["fork", "a", ""]])

    def test_the_cost_line_has_tokens_executors_and_approximate_quota(self) -> None:  # 71
        script = ("var t = function (x) { return x; }; var enginesList = [{id: 'claude', name: 'Claude Code'}];"
                  "var LoroI18n = {locale: function () { return 'en'; }};"
                  "var engineName = function (id) { return (enginesList.find(function (e) { return e.id === id; }) || {}).name || id; };"
                  "var tokens = function (n) { return String(n); };\n"
                  + live_function("quotaWords") + "\n" + live_function("costLine") + """
costLine({tokens: 1200, principal_tokens: 200, executors: [{id: 'codex-1', engine: 'codex', tokens: 1000}],
          quota: [{engine: 'claude', group: 'Claude', window: '5h', percent: 7}]});""")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "live.js"
            path.write_text(script, encoding="utf-8")
            out = subprocess.run([OSASCRIPT or "", "-l", "JavaScript", str(path)], capture_output=True, text=True,
                                 timeout=60, stdin=subprocess.DEVNULL, check=True).stdout.strip()
        self.assertEqual(out, "1200 tokens · Principal: 200 tokens · codex-1: 1000 tokens · "
                              "≈7% of Claude Code quota (Claude · 5h)")


class WebCostSourceTests(unittest.TestCase):
    def test_the_tab_the_cards_and_activity_show_the_cost(self) -> None:  # 71
        self.assertIn("${costBlock(data)}", LIVE)
        self.assertIn("${section(t('Cost'), taskCost(task))}", LIVE)
        self.assertIn("${section(t('Cost'), participantCost(p, data))}", LIVE)
        cards = (WEB / "static" / "activity-cards.js").read_text(encoding="utf-8")  # the cost is in the card's «Details»
        self.assertIn("breakdown(cost)", cards)
        self.assertIn("cost?.quota", cards)
        settings = (WEB / "static" / "orchestrator.js").read_text(encoding="utf-8")
        self.assertIn("number('max_task_quota_percent'", settings)
        self.assertIn("max_orchestration_quota_percent: sp.max_orchestration_quota_percent ?? 0", settings)


if __name__ == "__main__":
    unittest.main()


FOLD_STUBS = """
var t = function (x) { return x; };
var esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) {
  return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]; }); };
var icon = function (name, cls) { return '[' + name + ']'; };
"""


class WebLiveFoldSourceTests(unittest.TestCase):
    """Long sections of the Worktree tab fold with the repository's pattern and remember it (localStorage)."""

    def test_folds_are_buttons_with_aria_expanded_remembered_in_local_storage(self) -> None:
        fold = live_function("fold")
        self.assertIn('aria-expanded="${open}"', fold)
        self.assertIn("aria-controls=", fold)
        self.assertIn("<button type=\"button\"", fold)
        self.assertIn("' hidden'", fold)
        self.assertIn("const FOLDS_KEY = 'loro_live_folds';", LIVE)
        click = live_function("onClick")
        self.assertIn("folds[key] = open;", click)
        self.assertIn("saveFolds();", click)
        self.assertIn("body.hidden = !open;", click)  # in place: focus and scroll stay
        self.assertNotIn("<details", LIVE)  # one way of folding in the tab

    def test_every_long_section_folds(self) -> None:
        self.assertIn("fold('graph', t('Diagram')", live_function("graph"))
        home = live_function("home")
        for key in ("running", "planned", "closed"):
            self.assertIn(f"group('{key}'", home)
        self.assertIn("fold('decisions'", live_function("teamBlock"))
        self.assertIn("fold(key, title, list.length, body, cls)", live_function("messages"))
        card = live_function("participantCard")
        self.assertIn("'p-qa'", card)
        self.assertIn("'p-says'", card)
        self.assertIn("'p-tasks'", card)
        task = live_function("taskCard")
        for key in ("card-now", "card-activity", "card-report", "card-timeline", "card-instruction"):
            self.assertIn(f"'{key}'", task)

    def test_the_new_texts_have_their_spanish(self) -> None:
        i18n = (WEB / "static" / "i18n.js").read_text(encoding="utf-8")
        for text in ("Diagram", "Show fewer", "Show all ({})", "Show all tasks ({})"):
            self.assertIn(f"'{text}':", i18n)


@unittest.skipUnless(OSASCRIPT, "needs a JavaScript engine (macOS)")
class WebLiveFoldTests(unittest.TestCase):
    def test_closed_folds_past_five_and_the_owners_choice_wins(self) -> None:
        script = fold_helpers() + """
JSON.stringify([foldOpen({}, 'closed', 5), foldOpen({}, 'closed', 6), foldOpen({}, 'running', 40),
  foldOpen({}, 'graph', 0), foldOpen({}, 'card-instruction', 0), foldOpen({closed: true}, 'closed', 29),
  foldOpen({running: false}, 'running', 1)]);"""
        self.assertEqual(json.loads(run_js(script)), [True, False, True, True, False, True, False])

    def test_long_lists_keep_their_five_newest(self) -> None:
        script = fold_helpers() + """
var list = [1, 2, 3, 4, 5, 6, 7];
JSON.stringify([recent(list, false), recent(list, false, true), recent(list, true), recent([1, 2], false)]);"""
        self.assertEqual(json.loads(run_js(script)), [[3, 4, 5, 6, 7], [1, 2, 3, 4, 5], [1, 2, 3, 4, 5, 6, 7], [1, 2]])

    def test_a_folded_section_says_how_many_and_hides_its_body(self) -> None:
        script = FOLD_STUBS + fold_helpers() + """
var html = fold('closed', 'Closed', 29, '<p>rows</p>', 'orch-live-group');
var open = fold('running', 'In progress', 2, '<p>rows</p>');
var more = limited('talk', [1, 2, 3, 4, 5, 6, 7, 8], function (shown) { return shown.join(','); });
JSON.stringify([html, open, more]);"""
        closed, running, more = json.loads(run_js(script))
        self.assertIn('aria-expanded="false"', closed)
        self.assertIn("· 29", closed)
        self.assertIn(" hidden>", closed)
        self.assertIn('aria-expanded="true"', running)
        self.assertNotIn(" hidden>", running)
        self.assertIn("Show all (8)", more)
        self.assertTrue(more.endswith("4,5,6,7,8"))
