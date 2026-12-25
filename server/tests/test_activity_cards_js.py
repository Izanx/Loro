"""«Activity» cards (web): token abbreviation, quota cap, grouping, and the card with its folded «Details»."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
NODE = shutil.which("node") or "/opt/homebrew/bin/node"
SOURCE = REPO / "server/loro_api/web/static/activity-cards.js"

PRELUDE = """
const store = {};
global.localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
global.window = global;
global.LoroI18n = { t: (x) => x };
global.LoroSafe = { esc: (x) => String(x ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;') };
require(process.argv[1]);
const C = window.LoroActivityCards;
"""


def run(script: str):
    out = subprocess.run([NODE, "-e", PRELUDE + script, str(SOURCE)], capture_output=True, text=True, encoding="utf-8", check=True).stdout
    return json.loads(out)


@unittest.skipUnless(shutil.which(NODE) or __import__("os").path.exists(NODE), "needs Node.js")
class ActivityCardsTests(unittest.TestCase):
    def test_tokens_are_abbreviated(self) -> None:
        self.assertEqual(run("console.log(JSON.stringify([15200000, 1300, 999, 2000000000, 1000, 0].map(C.tokens)))"),
                         ["15.2M", "1.3K", "999", "2B", "1K", "0"])

    def test_quota_above_100_is_capped(self) -> None:
        self.assertEqual(run("console.log(JSON.stringify([139, 107, 100, 42.4].map(C.quotaPercent)))"),
                         [">100 %", ">100 %", "≈100 %", "≈42 %"])

    def test_duration(self) -> None:
        self.assertEqual(run("""console.log(JSON.stringify([
          C.duration('2026-12-15T10:00:00Z', '2026-12-15T10:00:45Z'), C.duration('2026-12-15T10:00:00Z', '2026-12-15T10:12:10Z'),
          C.duration('2026-12-15T10:00:00Z', '2026-12-15T12:05:00Z'), C.duration('', '')]))"""),
                         ["45 s", "12 min", "2 h 05 min", ""])

    def test_many_tasks_show_three_and_the_rest_fold(self) -> None:
        self.assertEqual(run("""const rows = [1,2,3,4,5];
          console.log(JSON.stringify([C.split(rows, false), C.split(rows, true), C.split([1,2], false)]))"""),
                         [{"shown": [1, 2, 3], "hidden": 2}, {"shown": [1, 2, 3, 4, 5], "hidden": 0}, {"shown": [1, 2], "hidden": 0}])

    def test_the_breakdown_is_a_list_with_proportional_bars(self) -> None:
        rows = run("""console.log(JSON.stringify(C.breakdown({principal_tokens: 3600000,
          executors: [{id: 'sonnet', tokens: 9200000}, {id: 'haiku-2', tokens: 1300000}]})))""")
        self.assertEqual([row["name"] for row in rows], ["sonnet", "Principal", "haiku-2"])
        self.assertEqual(rows[0]["share"], 100)
        self.assertGreater(rows[1]["share"], rows[2]["share"])

    def test_a_card_has_a_short_title_pills_and_a_folded_details_that_remembers(self) -> None:
        script = """
          const entry = {id: 'r1', title: 'Analiza la documentación', label: 'Orquestador', project: 'Loro', engine: 'claude',
            state: 'finished', state_label: 'Terminado', at: '2026-12-15T10:00:00Z', ended_at: '2026-12-15T10:12:00Z',
            cost: {tokens: 15200000, principal_tokens: 3600000, task_count: 2, engines: ['claude'],
                   executors: [{id: 'sonnet', engine: 'claude', tokens: 9200000}], quota: [{engine: 'codex', percent: 139}]}};
          const opts = {engineName: (id) => id, age: '5m', fullDate: '', openable: true};
          const closed = C.historyCard(entry, 0, opts);
          C.toggle('card:r1');
          const open = C.historyCard(entry, 0, opts);
          console.log(JSON.stringify({closed, open, remembered: C.isOpen('card:r1')}));"""
        out = run(script)
        card = out["closed"]
        self.assertIn("Analiza la documentación", card)
        self.assertIn("15.2M", card)
        self.assertIn("12 min", card)
        self.assertIn("2 task(s)", card)
        self.assertIn(">100 %", card)
        self.assertRegex(card, r'aria-expanded="false"[^>]*>\s*<span class="material-symbols-outlined act-fold__chev"')
        self.assertIn("<div class=\"act-fold__body\" hidden>", card)
        self.assertNotIn(" hidden>", out["open"].split("act-fold__body")[1][:20])
        self.assertTrue(out["remembered"])

    def test_background_rows_name_the_executor_and_fold_the_extra_ones(self) -> None:
        script = """
          const team = [1,2,3,4].map((n) => ({executor_id: 'sonnet-' + n, engine: 'claude', title: 'Tarea ' + n, started_at: '2026-12-15T10:00:00Z'}));
          const html = C.teamRows({conversation_id: 'o1', team}, (id) => id, Date.parse('2026-12-15T10:12:00Z'));
          console.log(JSON.stringify(html));"""
        html = run(script)
        self.assertEqual(html.count('class="act-task"'), 3)
        self.assertIn("sonnet-1", html)
        self.assertIn("12 min", html)
        self.assertIn("+1 more", html)
        self.assertNotIn("sonnet-4", html)


if __name__ == "__main__":
    unittest.main()
