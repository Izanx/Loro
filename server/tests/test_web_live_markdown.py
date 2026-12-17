"""C-67 on the web: the Worktree tab lists newest first, shows what agents write as Markdown (escaped like the chat)
and cuts long texts with «Show more»."""

import json
import shutil
import unittest

from test_web_orchestration_live import LIVE, fold_helpers, live_function, run_js, text_helpers
from web_page import WEB

OSASCRIPT = shutil.which("osascript")
FORMAT = (WEB / "static" / "chat" / "09-message-format.js").read_text(encoding="utf-8")
HOSTILE = '<img src=x onerror=alert(1)>'


def chat_markdown() -> str:
    """The chat's `formatSimpleMd`, with the page's escaping (LoroSafe) and translations stubbed."""
    start = FORMAT.index("    function formatSimpleMd(str) {")
    end = FORMAT.index("\n    }\n", start) + len("\n    }\n")
    safe_js = (WEB / "static" / "safe.js").read_text(encoding="utf-8")
    safe = safe_js[:safe_js.index("})();") + len("})();")]  # only LoroSafe
    return ("var window = this;\n" + safe + "\nvar esc = LoroSafe.esc, jsArg = LoroSafe.jsArg;\n"
            "var LoroI18n = {t: function (x) { return x; }};\n" + FORMAT[start:end])


STUBS = """
var t = function (x) { return x; };
var icon = function (name) { return '[' + name + ']'; };
var stamp = function () { return '10:00'; };
var clock = stamp;
var LoroDialog = {ui: {primary: 'btn'}};
"""


class WebLiveOrderSourceTests(unittest.TestCase):
    def test_every_list_goes_newest_first(self) -> None:
        self.assertIn("newestFirst((data.messages || [])", LIVE)  # team conversation and «What it says and hears»
        self.assertIn("limited(key, list, (shown) => talk(shown, data), { newestFirst: true })", live_function("messages"))
        card = live_function("participantCard")
        self.assertIn("newestFirst(data.questions)", card)  # «Questions and answers»
        self.assertIn("newestFirst(mine, 'created_at')", card)  # «Its tasks»
        self.assertIn("(task.timeline || []).slice().reverse()", live_function("timeline"))
        self.assertIn(".reverse()", live_function("taskActivity"))  # «Activity», live and finished
        self.assertIn("newestFirst(task.notes)", live_function("taskCard"))
        home = live_function("home")
        self.assertIn(".sort((a, b) => place.get(b.id) - place.get(a.id))", home)
        self.assertIn("{ newestFirst: true, tasks: true }", home)
        self.assertIn("newestFirst(team.owner_questions)", live_function("teamBlock"))

    def test_agents_texts_are_markdown_and_long_ones_open_whole(self) -> None:
        card = live_function("taskCard")
        self.assertIn("longText(`report:${task.id}`, report.text, Boolean(report.truncated))", card)
        self.assertIn("longText(`instr:${task.id}`, task.instruction)", card)
        self.assertNotIn("report.truncated ? '…'", LIVE)  # the server already ends a clipped text with «…»
        self.assertNotIn("m.truncated ? '…'", LIVE)
        self.assertIn("/messages/", live_function("loadFull"))
        self.assertIn("/delegations/", live_function("loadFull"))
        self.assertIn("if (open) markClips(body);", live_function("onClick"))
        # «Changes applied to the project.» only when files changed (its text may say «No file changes»).
        self.assertIn("report.applied && report.files?.length ? t('Changes applied to the project.')", card)

    def test_the_new_texts_have_their_spanish(self) -> None:
        i18n = (WEB / "static" / "i18n.js").read_text(encoding="utf-8")
        for text in ("Show more", "Show less"):
            self.assertIn(f"'{text}':", i18n)


@unittest.skipUnless(OSASCRIPT, "needs a JavaScript engine (macOS)")
class WebLiveTextTests(unittest.TestCase):
    def test_newest_first_by_time(self) -> None:
        script = text_helpers() + """
JSON.stringify(newestFirst([{id: 1, at: '2026-12-11T09:00:00Z'}, {id: 2, at: '2026-12-11T10:00:00Z'},
  {id: 3, at: '2026-12-10T23:00:00Z'}, {id: 4, at: '2026-12-11T10:00:00Z'}]).map(function (m) { return m.id; }));"""
        self.assertEqual(json.loads(run_js(script)), [4, 2, 1, 3])  # same second: the later one first

    def test_a_message_shows_its_markdown_and_never_the_agents_html(self) -> None:
        team_start = LIVE.index("  const TEAM_NOTICES = {")
        team_end = LIVE.index("  /** The team conversation, or only what")
        text = f"**Cómo quedará:**\n- uno\n- `app.py`\n{HOSTILE}\n[x](javascript:alert(1))"
        script = chat_markdown() + STUBS + text_helpers() + fold_helpers() + LIVE[team_start:team_end] + f"""
JSON.stringify([
  sayText({{kind: 'report', seq: 7, text: {json.dumps(text)}, truncated: true}}),
  sayText({{kind: 'note', text: 'corto', at: '2026-12-11T10:00:00Z'}})]);"""
        clipped, note = json.loads(run_js(script))
        self.assertIn("<strong", clipped)
        self.assertIn("Cómo quedará:", clipped)
        self.assertNotIn("**", clipped)
        self.assertIn("<li>", clipped)
        self.assertIn("<code", clipped)
        self.assertNotIn("<img", clipped)
        self.assertIn("&lt;img", clipped)
        self.assertNotIn('href="javascript', clipped)
        self.assertIn('data-clip="msg:7" data-clipped', clipped)  # the server sent only its start
        self.assertIn('data-clip-toggle="msg:7"', clipped)
        self.assertIn("Show more", clipped)
        self.assertIn('data-no-i18n', clipped)
        self.assertNotIn("data-clipped", note)

    def test_an_opened_text_shows_whole_and_offers_show_less(self) -> None:
        script = text_helpers() + STUBS.replace("var t =", "var t2 =") + """
var t = function (x) { return x; }; var esc = function (s) { return String(s); };
view.expanded.add('report:d1'); view.full['report:d1'] = 'ENTERO';
JSON.stringify([longText('report:d1', 'principio…', true), longText('report:d2', 'otro', true)]);"""
        opened, closed = json.loads(run_js(script))
        self.assertIn("ENTERO", opened)
        self.assertNotIn("principio", opened)
        self.assertIn("is-open", opened)
        self.assertIn('aria-expanded="true"', opened)
        self.assertIn("Show less", opened)
        self.assertNotIn("data-clipped", opened)
        self.assertIn("data-clipped", closed)
        self.assertIn('aria-expanded="false"', closed)


if __name__ == "__main__":
    unittest.main()
