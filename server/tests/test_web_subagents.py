"""SUB-WEB: subagents of an ordinary conversation in the web (chip, card, Team tab) and the tools in parallel."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

from web_page import WEB, chat_page_source

NODE = shutil.which("node") or ("/opt/homebrew/bin/node" if Path("/opt/homebrew/bin/node").exists() else None)
STATIC = WEB / "static"

RUNNER = r"""
const fs = require('fs');
const vm = require('vm');
const ctx = { window: {}, document: { addEventListener() {}, getElementById() { return null; } },
  localStorage: { getItem() { return null; }, setItem() {} } };
ctx.window = ctx;
vm.createContext(ctx);
const load = (name) => vm.runInContext(fs.readFileSync(process.argv[1] + '/' + name, 'utf8'), ctx);
vm.runInContext(`var LoroI18n = { t: (s) => s, locale: () => 'en-US' }; var enginesList = [{ id: 'claude', name: 'Claude' }];
  var activeEngine = 'claude'; var activeConversationId = 'c1';`, ctx);
load('safe.js');
load('subagents.js');
load('orchestrator-live.js');
const out = vm.runInContext(fs.readFileSync(0, 'utf8'), ctx);
console.log(JSON.stringify(out));
"""


def run(script: str):
    result = subprocess.run([NODE or "node", "-e", RUNNER, str(STATIC)], input=script, capture_output=True, text=True,
                            timeout=60)
    if result.returncode:
        raise AssertionError(result.stderr[-1500:])
    return json.loads(result.stdout)


@unittest.skipUnless(NODE, "needs node")
class SubagentLogicTests(unittest.TestCase):
    def test_events_merge_by_id_and_keep_what_they_do_not_carry(self) -> None:
        out = run("""
          const list = [];
          LoroSubagents.merge(list, { id: 'a', role: 'Explore the API', type_name: 'Explore', done: false, state: 'running',
            started_at: '2026-12-12T10:00:00Z', ended_at: null, last_action: { label: 'Reading', detail: 'x.py', tool_name: 'read_file' },
            tool_count: 1, tokens: 10, detail: 'x.py', step_count: 1 });
          LoroSubagents.merge(list, { id: 'b', role: 'Write tests', done: false, state: 'running' });
          list[0].reportOpen = true;                         // something only the page knows
          LoroSubagents.merge(list, { id: 'a', role: 'Explore the API', done: true, state: 'done', ended_at: '2026-12-12T10:00:30Z',
            tool_count: 4, tokens: 90, report: 'All found', report_truncated: false });
          LoroSubagents.merge(list, { id: 'a', done: true, state: 'done', tokens: 95 });  // a later event without report
          [list.length, list[0], list[1].state];
        """)
        self.assertEqual(out[0], 2)
        first = out[1]
        self.assertEqual((first["state"], first["done"], first["tokens"], first["tool_count"]), ("done", True, 95, 4))
        self.assertEqual(first["report"], "All found")
        self.assertTrue(first["reportOpen"])
        self.assertEqual(first["type_name"], "Explore")
        self.assertEqual(first["last_action"]["label"], "Reading")
        self.assertEqual(out[2], "running")

    def test_an_old_event_with_only_done_still_works_and_failed_stays_failed(self) -> None:
        out = run("""
          const list = [];
          LoroSubagents.merge(list, { role: 'Old one', done: false });
          LoroSubagents.merge(list, { role: 'Old one', done: true, detail: 'ready', step_count: '3' });
          LoroSubagents.merge(list, { id: 'f', role: 'F', state: 'failed', done: true });
          LoroSubagents.merge(list, { id: 'f', done: true });
          [list.length, list[0].state, list[0].step_count, list[0].detail, list[1].state, LoroSubagents.stateOf({ done: true }),
           LoroSubagents.stateOf({})];
        """)
        self.assertEqual(out, [2, "done", 3, "ready", "failed", "done", "running"])

    def test_the_history_and_the_status_snapshot_merge_into_what_is_on_screen(self) -> None:
        out = run("""
          const live = [{ id: 'a', role: 'A', state: 'running', done: false, reportOpen: true }];
          LoroSubagents.mergeAll(live, [{ id: 'a', role: 'A', state: 'done', done: true, report: 'ok' }, { id: 'b', role: 'B', state: 'running' }]);
          const fresh = LoroSubagents.mergeAll([], [{ id: 'z', role: 'Z', done: true }]);
          [live.map((s) => [s.id, s.state, !!s.reportOpen]), fresh[0].state, LoroSubagents.mergeAll(undefined, undefined)];
        """)
        self.assertEqual(out, [[["a", "done", True], ["b", "running", False]], "done", []])

    def test_times_and_the_summary(self) -> None:
        out = run("""
          const now = Date.parse('2026-12-12T10:02:00Z');
          const a = { id: 'a', state: 'done', started_at: '2026-12-12T10:00:00Z', ended_at: '2026-12-12T10:00:30Z', tokens: 100 };
          const b = { id: 'b', state: 'running', started_at: '2026-12-12T10:01:00Z', ended_at: null, tokens: 50 };
          const c = { id: 'c', state: 'failed', started_at: '2026-12-12T10:00:10Z', ended_at: '2026-12-12T10:00:20Z' };
          [LoroSubagents.duration(0), LoroSubagents.duration(59.4), LoroSubagents.duration(65), LoroSubagents.duration(3720),
           LoroSubagents.seconds(a, now), LoroSubagents.seconds(b, now), LoroSubagents.seconds({ state: 'running' }, now),
           LoroSubagents.summary([a, b, c], now), LoroSubagents.summary([a, c], now).seconds, LoroSubagents.summary([], now).count];
        """)
        self.assertEqual(out[:7], ["0s", "59s", "1m 5s", "1h 2m", 30, 60, 0])
        self.assertEqual((out[7]["count"], out[7]["running"], out[7]["failed"], out[7]["tokens"], out[7]["seconds"]), (3, 1, 1, 150, 120))
        self.assertEqual(out[8], 30)
        self.assertEqual(out[9], 0)

    def test_steps_that_overlap_in_time_are_grouped_and_the_others_are_not(self) -> None:
        out = run("""
          const tool = (startedMs, endedMs) => ({ kind: 'tool', startedMs, endedMs });
          const steps = [
            tool(1000, 5000),                   // 0  overlaps 1 and 3
            { kind: 'thought', startedMs: 1100, endedMs: 1200 },  // 1 never grouped
            tool(1200, 3000),                   // 2
            tool(4000, 6000),                   // 3  overlaps 0 (ends 5000)
            tool(7000, 8000),                   // 4  alone
            tool(7500, 0),                      // 5  still running: no end, never grouped
            tool(9000, 9500), tool(9500, 9800), // 6, 7  one starts when the other ends: not parallel
            tool(0, 0),                         // 8  no times
          ];
          LoroSubagents.parallelGroups(steps).map((g) => [g.key, g.first, g.indexes, g.start, g.end]);
        """)
        self.assertEqual(out, [["parallel-0", 0, [0, 2, 3], 1000, 6000]])

    def test_two_separate_groups_and_no_group_with_an_unfinished_step(self) -> None:
        out = run("""
          const tool = (a, b) => ({ kind: 'tool', startedMs: a, endedMs: b });
          [LoroSubagents.parallelGroups([tool(0, 0), tool(1, 2)]).length,
           LoroSubagents.parallelGroups([tool(100, 300), tool(200, 400), tool(1000, 1500), tool(1100, 1200)]).map((g) => g.indexes),
           LoroSubagents.parallelGroups(undefined), LoroSubagents.parallelGroups([tool(5, 50), tool(10, 20)])[0].bars.map((b) => [b.index, b.a, b.b])];
        """)
        self.assertEqual(out, [0, [[0, 1], [2, 3]], [], [[0, 5, 50], [1, 10, 20]]])

    def test_the_list_of_steps_draws_each_step_once_with_its_own_index(self) -> None:
        out = run("""
          const m = { steps: [
            { kind: 'tool', label: 'Read a', startedMs: 1000, endedMs: 3000 }, { kind: 'thought', label: 'x' },
            { kind: 'tool', label: 'Read b', startedMs: 1500, endedMs: 2500 }, { kind: 'tool', label: 'Edit', startedMs: 5000, endedMs: 6000 },
          ], openGroups: [] };
          const seen = [];
          const row = (s, i) => { seen.push(i); return `<row ${i}>`; };
          const closed = LoroSubagents.stepRows(m, 3, row);
          const seenClosed = seen.slice();
          m.openGroups = ['parallel-0'];
          seen.length = 0;
          const open = LoroSubagents.stepRows(m, 3, row);
          [seenClosed, closed, open];
        """)
        seen_closed, closed, opened = out
        self.assertEqual(seen_closed, [0, 2, 1, 3])  # the pair first (where its first step was), then the rest in order
        self.assertIn("2 in parallel", closed)
        self.assertIn("<row 0><row 2>", closed.replace('\n', '').replace('  ', ''))
        self.assertIn('toggleGroup(3, &quot;parallel-0&quot;)', closed)
        self.assertIn('aria-expanded="false"', closed)
        self.assertNotIn("sa-gantt__bar", closed)
        self.assertIn("sa-gantt__bar", opened)
        self.assertIn('aria-expanded="true"', opened)
        # the gantt has one bar per step with positions inside the group
        self.assertIn("left:0.0%;width:100.0%", opened)
        self.assertIn("left:25.0%;width:50.0%", opened)

    def test_a_step_without_an_end_leaves_the_list_as_it_was(self) -> None:
        out = run("""
          const m = { steps: [{ kind: 'tool', startedMs: 1000, endedMs: 0 }, { kind: 'tool', startedMs: 1100, endedMs: 2000 }] };
          LoroSubagents.stepRows(m, 0, (s, i) => `[${i}]`);
        """)
        self.assertEqual(out, "[0][1]")

    def test_the_card_is_open_while_it_works_folded_when_done_and_escapes_the_agent_text(self) -> None:
        out = run("""
          const base = { id: 'a</b>', role: '<img src=x onerror=alert(1)>', type_name: 'Explore', started_at: '2026-12-12T10:00:00Z',
            ended_at: '2026-12-12T10:00:30Z', tokens: 1200, tool_count: 3, report: '<script>alert(1)</script> done', reportOpen: true,
            last_action: { label: 'Reading', detail: 'a.py', tool_name: 'read_file' } };
          const now = Date.parse('2026-12-12T10:01:00Z');
          const done = LoroSubagents.cardHtml({ subagents: [{ ...base, state: 'done', done: true }] }, 2, now);
          const running = LoroSubagents.cardHtml({ subagents: [{ ...base, state: 'running', done: false, ended_at: null }] }, 2, now);
          const chosen = LoroSubagents.cardHtml({ subagents: [{ ...base, state: 'done', done: true }], teamOpen: true }, 2, now);
          [done, running, chosen, LoroSubagents.cardHtml({ subagents: [] }, 0, now), LoroSubagents.cardHtml({}, 0, now)];
        """)
        done, running, chosen, none1, none2 = out
        self.assertIn('aria-expanded="false"', done)
        self.assertIn("1 subagent", done)
        self.assertIn('aria-expanded="true"', running)
        self.assertIn("data-elapsed-from", running)
        self.assertIn("progress_activity", running)
        self.assertIn('aria-expanded="true"', chosen)
        self.assertNotIn("<img src=x", running)
        self.assertNotIn("<script>", chosen)
        self.assertIn("&lt;img src=x", chosen)
        self.assertEqual((none1, none2), ("", ""))

    def test_only_the_last_answer_with_subagents_gets_the_chip(self) -> None:
        out = run("""
          const team = { role: 'assistant', subagents: [{ id: 'a' }] };
          [LoroSubagents.lastTeam([team, { role: 'user' }]) === team, LoroSubagents.lastTeam([team, { role: 'assistant', subagents: [] }]),
           LoroSubagents.lastTeam([]), LoroSubagents.lastTeam(undefined)];
        """)
        self.assertEqual(out, [True, None, None, None])


@unittest.skipUnless(NODE, "needs node")
class ConversationTeamAdapterTests(unittest.TestCase):
    TEAM = """{
      source: 'conversation', conversation_id: 'c1', state: 'running',
      participants: [{ id: 'principal', role: 'principal', lane: 0 },
                     { id: 'toolu_1', name: 'Explore the API', kind: 'subagent', role: 'executor', lane: 1, task_ids: ['toolu_1'] }],
      tasks: [{ id: 'toolu_1', executor_id: 'toolu_1', title: 'Explore the API', state: 'running', batch: 2, tokens: 40,
                report: { text: 'ok', truncated: true } }, { id: 'toolu_2', executor_id: 'toolu_2', title: 'Old', state: 'done', batch: 1 }],
      runs: [{ id: 2, state: 'running', tasks: ['toolu_1'] }, { id: 1, state: 'done', tasks: ['toolu_2'] }], current_runs: [2], cost: { tokens: 40, executors: [{ id: 'toolu_1', tokens: 40, tasks: 1 }] }
    }"""

    def test_the_conversation_view_fills_what_has_no_meaning_and_puts_the_runs_oldest_first(self) -> None:
        out = run(f"""
          const v = LoroOrchLive.conversationView({self.TEAM});
          [v.runs.map((r) => r.id), v.names, v.team, v.messages, v.cost.quota, v.tasks[0].instruction, v.tasks[0].stopped_by_owner,
           v.tasks[0].report.files, v.tasks[1].after, v.home.running, v.source, v.tasks_total];
        """)
        runs, names, team, messages, quota, instruction, stopped, files, after, running, source, total = out
        self.assertEqual(runs, [1, 2])
        self.assertEqual(names, {"toolu_1": "Explore the API"})
        self.assertEqual(team, {"decisions": [], "owner_questions": [], "pending_review": 0})
        self.assertEqual((messages, quota, instruction, stopped, files, after, running), ([], [], "", False, [], [], []))
        self.assertEqual((source, total), ("conversation", 2))

    def test_the_pane_picks_the_newest_run_from_the_adapted_list(self) -> None:
        out = run(f"""
          const v = LoroOrchLive.conversationView({self.TEAM});
          const finished = LoroOrchLive.conversationView({{ ...{self.TEAM}, current_runs: [] }});
          [LoroOrchLive.pickRun(v.runs, v.current_runs, null).id, LoroOrchLive.pickRun(finished.runs, finished.current_runs, null).id,
           LoroOrchLive.runView(v, v.runs[1]).tasks.map((t) => t.id)];
        """)
        self.assertEqual(out, [2, 2, ["toolu_1"]])

    def test_an_empty_or_partial_answer_does_not_break_it(self) -> None:
        out = run("""
          const v = LoroOrchLive.conversationView({});
          const w = LoroOrchLive.conversationView(null);
          [v.participants, v.tasks, v.runs, v.cost, v.home.plan, w.names];
        """)
        self.assertEqual(out, [[], [], [], None, None, {}])


class SubagentWiringTests(unittest.TestCase):
    def test_the_page_loads_the_module_the_chip_and_the_tab(self) -> None:
        page = chat_page_source()
        self.assertLess(page.index("/static/safe.js"), page.index("/static/subagents.js"))
        self.assertIn('id="subagents-chip"', page)
        self.assertIn('id="rp-tab-team"', page)
        self.assertIn('id="rp-team-pane"', page)
        self.assertIn("A.bind('tab-team'", page)
        self.assertIn("team: { pane: 'rp-team-pane', open: () => LoroOrchLive.open(document.getElementById('rp-team-pane'), 'conversation') }", page)
        self.assertIn("LoroSubagents.sync(messages);", page)
        self.assertIn("LoroSubagents.merge(last.subagents, ev);", page)
        self.assertIn("LoroSubagents.stepRows(m, idx,", page)
        self.assertIn("const subagentsHtml = LoroSubagents.cardHtml(m, idx);", page)

    def test_the_history_and_the_attached_run_merge_the_contract(self) -> None:
        source = (STATIC / "chat" / "05-conversations.js").read_text(encoding="utf-8")
        self.assertIn("subagents: LoroSubagents.mergeAll([], m.subagents),", source)
        self.assertIn("last.subagents = LoroSubagents.mergeAll(last.subagents, run.subagents)", source)
        self.assertIn("teamOpen: typeof view?.team === 'boolean' ? view.team : undefined,", source)

    def test_status_events_carry_the_servers_times_so_parallel_tools_can_be_told(self) -> None:
        source = (STATIC / "chat" / "03-run-events.js").read_text(encoding="utf-8")
        self.assertIn("Date.parse(ev.started_at || '')", source)
        self.assertIn("(ev.step_state === 'RUNNING' ? 0 :", source)

    def test_the_team_tab_reads_the_conversation_endpoints_and_never_polls(self) -> None:
        live = (STATIC / "orchestrator-live.js").read_text(encoding="utf-8")
        self.assertIn("/conversations/${encodeURIComponent(id)}/team?engine=", live)
        self.assertIn("/team/tasks/${encodeURIComponent(taskId)}/activity?engine=", live)
        self.assertNotIn("setInterval", live)
        self.assertNotIn("setInterval", (STATIC / "subagents.js").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
