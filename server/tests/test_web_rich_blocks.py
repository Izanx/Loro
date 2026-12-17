"""CAP-22: `loro-chart` and `loro-actions` blocks of an answer, drawn by Loro (static/rich-blocks.js, run in node)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from web_page import chat_page_source

WEB = Path(__file__).resolve().parents[1] / "loro_api" / "web"
NODE = shutil.which("node") or "/opt/homebrew/bin/node"

RUNNER = r"""
const fs = require('fs');
const vm = require('vm');
const ctx = { window: {}, document: { addEventListener() {} } };
vm.createContext(ctx);
for (const f of process.argv.slice(1)) vm.runInContext(fs.readFileSync(f, 'utf8'), ctx);
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = input.map(([lang, code]) => ctx.window.LoroRich.render(lang, code, (s) => s));
process.stdout.write(JSON.stringify(out));
"""

CHART = {"type": "bar", "title": "Tests", "labels": ["a", "b"], "series": [{"name": "ok", "values": [1, 2]}]}
EVIL = "\"><img src=x onerror=alert(1)></svg><script>alert(1)</script>"


ALLOWED_TAGS = {"figure", "figcaption", "svg", "line", "text", "title", "rect", "polyline", "circle", "path", "div", "span",
                "table", "tr", "th", "td", "button"}


def tags(html: str) -> set[str]:
    return set(re.findall(r"</?([a-zA-Z][a-zA-Z0-9]*)", html))


def render(*blocks: tuple[str, object]) -> list[str | None]:
    payload = [[lang, code if isinstance(code, str) else json.dumps(code)] for lang, code in blocks]
    safe, rich = WEB / "static" / "safe.js", WEB / "static" / "rich-blocks.js"
    out = subprocess.run([NODE, "-e", RUNNER, str(safe), str(rich)], input=json.dumps(payload), capture_output=True,
                         text=True, timeout=60, check=True).stdout
    return json.loads(out)


def actions(*items: dict) -> list[str | None]:
    return render(("loro-actions", {"actions": list(items)}))


@unittest.skipUnless(shutil.which("node") or Path(NODE).exists(), "needs node")
class ChartTests(unittest.TestCase):
    def test_valid_charts_of_each_type_are_drawn_accessibly(self) -> None:
        for kind in ("bar", "line", "pie"):
            html = render(("loro-chart", {**CHART, "type": kind}))[0]
            self.assertIsNotNone(html, kind)
            self.assertIn('role="img"', html)
            self.assertIn("aria-label=", html)
            self.assertIn("<table", html)  # data table for screen readers
            self.assertNotIn("<script", html)

    def test_invalid_data_is_not_drawn(self) -> None:
        bad = [
            "{not json", "[]", "null", {"type": "radar", "labels": ["a"], "series": [{"values": [1]}]},
            {**CHART, "labels": []}, {**CHART, "series": []},
            {**CHART, "series": [{"name": "x", "values": [1]}]},  # length differs from labels
            {**CHART, "series": [{"name": "x", "values": [1, "2"]}]},
            {**CHART, "series": [{"name": "x", "values": [1, None]}]},
            '{"type":"bar","labels":["a"],"series":[{"values":[1e999]}]}',  # Infinity
            {**CHART, "type": "pie", "series": [{"values": [-1, 2]}]},
            {**CHART, "type": "pie", "series": [{"values": [0, 0]}]},
        ]
        for block in bad:
            self.assertEqual(render(("loro-chart", block)), [None], block)

    def test_hard_limits(self) -> None:
        many = [str(i) for i in range(13)]
        self.assertIsNone(render(("loro-chart", {**CHART, "labels": many, "series": [{"values": [1] * 13}]}))[0])
        twelve = many[:12]
        self.assertIsNotNone(render(("loro-chart", {**CHART, "labels": twelve, "series": [{"values": [1] * 12}]}))[0])
        five = [{"name": str(i), "values": [1, 2]} for i in range(5)]
        self.assertIsNone(render(("loro-chart", {**CHART, "series": five}))[0])

    def test_long_texts_are_clipped(self) -> None:
        html = render(("loro-chart", {**CHART, "title": "T" * 500}))[0]
        self.assertNotIn("T" * 61, html)

    def test_malicious_texts_are_escaped(self) -> None:
        spec = {"type": "line", "title": EVIL, "labels": [EVIL, "b"], "series": [{"name": EVIL, "values": [1, 2]}, {"name": "y", "values": [2, 3]}]}
        html = render(("loro-chart", spec))[0]
        self.assertNotIn("<img", html)
        self.assertNotIn("<script", html)
        self.assertEqual(tags(html) - ALLOWED_TAGS, set())
        pie = render(("loro-chart", {**spec, "type": "pie"}))[0]
        self.assertNotIn("<img", pie)

    def test_only_its_own_languages_are_handled(self) -> None:
        self.assertEqual(render(("python", "{}"), ("mermaid", "graph TD"), ("", "x")), [None, None, None])


@unittest.skipUnless(shutil.which("node") or Path(NODE).exists(), "needs node")
class ActionTests(unittest.TestCase):
    def test_closed_list_of_commands(self) -> None:
        for cmd in ("/estado", "/tests", "/lint", "/run", "/diffs"):
            html = actions({"label": "Go", "do": "command", "value": cmd})[0]
            self.assertIn(f'data-rich-command="{cmd}"', html)
        for cmd in ("/ayuda", "/prompts", "rm -rf /", "/tests && ls", "/tests extra", "/TESTS", ""):
            self.assertIsNone(actions({"label": "Go", "do": "command", "value": cmd})[0], cmd)

    def test_open_file_only_inside_the_project(self) -> None:
        html = actions({"label": "Open", "do": "open_file", "value": "src/a.py"})[0]
        self.assertIn('data-chat-file="src/a.py"', html)
        for path in ("/etc/passwd", "../x", "a/../../x", "~/x", "C:\\x", "file:///etc/passwd", "a\\b", "http://x.y", "a\nb", ""):
            self.assertIsNone(actions({"label": "Open", "do": "open_file", "value": path})[0], path)

    def test_prompt_only_fills_the_box(self) -> None:
        html = actions({"label": "Ask", "do": "prompt", "value": "explain this"})[0]
        self.assertIn('data-rich-prompt="explain this"', html)
        self.assertNotIn("onclick", html)

    def test_unknown_actions_are_dropped_and_the_rest_stays(self) -> None:
        html = actions({"label": "x", "do": "shell", "value": "ls"}, {"label": "ok", "do": "command", "value": "/tests"},
                       {"label": 3, "do": "command", "value": "/lint"}, "junk")[0]
        self.assertIn("data-rich-command=\"/tests\"", html)
        self.assertNotIn("/lint", html)
        self.assertNotIn("shell", html)
        self.assertIsNone(actions({"label": "x", "do": "shell", "value": "ls"})[0])
        self.assertEqual(render(("loro-actions", {"actions": "no"})), [None])
        self.assertEqual(render(("loro-actions", "{bad")), [None])

    def test_limits(self) -> None:
        eight = [{"label": f"b{i}", "do": "command", "value": "/tests"} for i in range(8)]
        self.assertEqual(actions(*eight)[0].count("<button"), 6)
        html = actions({"label": "L" * 100, "do": "command", "value": "/tests"})[0]
        self.assertNotIn("L" * 41, html)

    def test_malicious_text_is_escaped(self) -> None:
        html = actions({"label": EVIL, "do": "prompt", "value": EVIL}, {"label": "f", "do": "open_file", "value": "a\" onclick=\"x()"})[0]
        self.assertNotIn("<img", html)
        self.assertNotIn("<script", html)
        self.assertNotIn('" onclick="', html)
        self.assertEqual(tags(html) - ALLOWED_TAGS, set())
        self.assertNotIn('" onclick="', html)


class WiringTests(unittest.TestCase):
    def test_page_loads_the_module_and_the_formatter_uses_it(self) -> None:
        page = chat_page_source()
        self.assertIn('<script src="/static/rich-blocks.js"></script>', page)
        self.assertIn("LoroRich.render(lang, code, LoroI18n.t)", page)
        self.assertIn("data-rich-command", page)


if __name__ == "__main__":
    unittest.main()
