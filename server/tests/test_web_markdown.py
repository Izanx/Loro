"""Runs the chat page's own Markdown formatter (with macOS' JavaScriptCore) on awkward agent answers."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from web_page import chat_page_source

WEB = Path(__file__).resolve().parent.parent / "loro_api" / "web"
OSASCRIPT = shutil.which("osascript")


def formatter_source() -> str:
    lines = chat_page_source().split("\n")
    start = next(i for i, line in enumerate(lines) if line.startswith("    function formatSimpleMd("))
    end = next(i for i in range(start + 1, len(lines)) if lines[i] == "    }")
    return "\n".join(lines[start:end + 1])


@unittest.skipUnless(OSASCRIPT, "needs a JavaScript engine (macOS)")
class MarkdownTests(unittest.TestCase):
    def render(self, *texts: str) -> list[str]:
        script = (
            "var window = this;\n" + (WEB / "static" / "safe.js").read_text(encoding="utf-8").split("/** Numbered help")[0]
            + "\nvar esc = window.LoroSafe.esc, jsArg = window.LoroSafe.jsArg;\n" + formatter_source()
            + f"\nJSON.stringify({json.dumps(texts)}.map(function (t) {{ try {{ return formatSimpleMd(t); }}"
            " catch (e) { return 'ERROR ' + e; } }));"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "md.js"
            path.write_text(script, encoding="utf-8")
            out = subprocess.run([OSASCRIPT or "", "-l", "JavaScript", str(path)], capture_output=True, text=True,
                                 timeout=60, stdin=subprocess.DEVNULL, check=True).stdout
        return json.loads(out)

    def test_a_percent_in_a_file_link_does_not_break_the_chat(self) -> None:
        html = self.render("Mira [informe](file:///tmp/100%.txt) y [otro](file:///tmp/a%zz)")[0]
        self.assertNotIn("ERROR", html)
        self.assertIn("100%.txt", html)

    def test_file_paths_with_ampersands_and_spaces_stay_intact(self) -> None:
        html = self.render("[x](file:///tmp/a&b%20c.txt)")[0]
        self.assertIn("/tmp/a&amp;b c.txt", html)
        self.assertNotIn("&amp;amp;", html)

    def test_markdown_symbols_inside_an_address_do_not_break_the_link(self) -> None:
        html = self.render("[doc](https://x.y/a**b**c/*d*`e`)")[0]
        self.assertIn('href="https://x.y/a**b**c/*d*&#96;e&#96;"', html)

    def test_inline_backticks_render_as_code_chips(self) -> None:
        html = self.render("Ejecuta `app-play-debug.apk` y `**literal**`")[0]
        self.assertIn("<code ", html)
        self.assertIn("app-play-debug.apk</code>", html)
        self.assertIn("**literal**</code>", html)
        self.assertNotIn("&#96;", html)

    def test_agent_text_cannot_inject_markup(self) -> None:
        outputs = self.render(
            '<img src=x onerror=alert(1)>', '[a](javascript:alert(1))', '[a"onmouseover="x](https://x.y/"onclick="y)',
            "```\n</code></pre><script>alert(1)</script>\n```", "**<b onload=1>**",
        )
        for html in outputs:
            self.assertNotIn("<script", html)
            self.assertNotIn("<img", html)
            self.assertNotRegex(html, r'href="javascript')
            self.assertNotRegex(html, r'<[^>]*\son(error|mouseover|load)=')


if __name__ == "__main__":
    unittest.main()
