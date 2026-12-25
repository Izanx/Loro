"""Escaping of data placed in inline handlers of the web client (sprint «optimización», A1)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest
from html.parser import HTMLParser
from pathlib import Path

from web_page import chat_page_source

WEB = Path(__file__).resolve().parents[1] / "loro_api" / "web"
NODE = shutil.which("node")

PAYLOADS = [
    "');alert(1);//",
    "\"><img src=x onerror=alert(1)>",
    "a\\'b\\",
    "línea1\nlínea2\r\n",
    "`${alert(1)}`",
    "</script><script>alert(1)</script>",
    "&#39;);alert(1);//",
    "/Users/usuario/proyecto con espacios/ñandú.py",
    "  ",
    "",
]

RUNNER = r"""
const fs = require('fs');
const vm = require('vm');
const ctx = { window: {}, document: { addEventListener() {} } };  // safe.js also wires the copy buttons
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), ctx);
const { esc, jsArg } = ctx.window.LoroSafe;
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = [];
for (const [mode, payload] of input) {
  out.push({ mode, payload, html: `<button onclick="f(${mode === 'jsArg' ? jsArg(payload) : `'${esc(payload)}'`})">x</button>` });
}
console.log(JSON.stringify(out));
"""


class _Attr(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.onclick = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if name == "onclick":
                self.onclick = value or ""


def build(mode: str) -> list[dict[str, str]]:
    result = subprocess.run([NODE or "node", "-e", RUNNER, str(WEB / "static" / "safe.js")],
                            input=json.dumps([[mode, p] for p in PAYLOADS]), capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(result.stdout)


def evaluate(onclick: str) -> dict[str, object]:
    """What the browser does: decode the attribute (done by the parser) and run it."""
    script = ("let calls = []; globalThis.pwned = false; function f(...a) { calls.push(a); }; function alert() { globalThis.pwned = true; }"
              "try { eval(process.argv[1]); } catch (e) { calls.push('error'); }"
              "console.log(JSON.stringify({ calls, pwned: globalThis.pwned }));")
    out = subprocess.run([NODE or "node", "-e", script, onclick], capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(out.stdout)


@unittest.skipUnless(NODE, "node is not installed")
class InlineHandlerEscapeTests(unittest.TestCase):
    def test_js_arg_delivers_the_exact_string_and_runs_nothing_else(self) -> None:
        for item in build("jsArg"):
            parser = _Attr()
            parser.feed(item["html"])
            outcome = evaluate(parser.onclick)
            self.assertFalse(outcome["pwned"], item["payload"])
            self.assertEqual(outcome["calls"], [[item["payload"]]], item["payload"])

    def test_the_old_quote_only_escape_was_exploitable(self) -> None:
        """Control: shows the check above would have caught the bug (`esc` + manual quotes)."""
        pwned = []
        for item in build("quoted"):
            parser = _Attr()
            parser.feed(item["html"])
            pwned.append(bool(evaluate(parser.onclick)["pwned"]) or evaluate(parser.onclick)["calls"] != [[item["payload"]]])
        self.assertTrue(any(pwned))


class ChatPageTests(unittest.TestCase):
    def test_no_inline_handler_interpolates_data_between_manual_quotes(self) -> None:
        html = chat_page_source()
        offenders = re.findall(r"onclick=\"[^\"]*'\$\{(?:esc\([^}]*\)|[^}]*\.(?:path|name|filename|url|id|cmd))\}'", html)
        self.assertEqual(offenders, [], "use ${jsArg(...)} instead of '${esc(...)}' inside onclick")

    def test_safe_module_is_loaded_before_the_page_script(self) -> None:
        html = chat_page_source()
        self.assertIn('<script src="/static/safe.js"></script>', html)
        self.assertLess(html.index("/static/safe.js"), html.index("const esc = LoroSafe.esc;"))


if __name__ == "__main__":
    unittest.main()
