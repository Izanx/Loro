"""Split view (ESC-20b): the second column's pure logic (which events are its own, swapping, remembered state)."""

import json
import re
import shutil
import subprocess
import unittest

from web_page import WEB

NODE = shutil.which("node") or "/opt/homebrew/bin/node"
SCRIPT = (WEB / "static" / "chat-split.js").read_text(encoding="utf-8")


def run(expression: str):
    """Evaluates `expression` with the module's pure core and returns its JSON."""
    code = (
        "const window = {}; const localStorage = { data: {}, getItem(k) { return k in this.data ? this.data[k] : null; },"
        " setItem(k, v) { this.data[k] = String(v); }, removeItem(k) { delete this.data[k]; } };\n"
        + SCRIPT
        + f"\nconst core = window.LoroChatSplit.core;\nconsole.log(JSON.stringify({expression}));"
    )
    return json.loads(subprocess.run([NODE, "-"], input=code, capture_output=True, text=True, encoding="utf-8", check=True).stdout)


@unittest.skipUnless(shutil.which("node") or __import__("os").path.exists(NODE), "node is not installed")
class ChatSplitCoreTest(unittest.TestCase):
    VIEW = "{ conversationId: 'c2', streams: new Set(['mine']), listening: false }"

    def test_only_the_turns_sent_from_the_column_are_its_own(self):
        self.assertTrue(run(f"core.accepts({self.VIEW}, {{ type: 'delta', stream_id: 'mine' }})"))
        self.assertFalse(run(f"core.accepts({self.VIEW}, {{ type: 'delta', stream_id: 'other' }})"))
        self.assertFalse(run(f"core.accepts({self.VIEW}, {{ type: 'delta', stream_id: 'mine', conversation_id: 'c1' }})"))

    def test_events_without_a_stream_belong_to_a_re_attach_only(self):
        waiting = "{ conversationId: 'c2', streams: new Set(), listening: true }"
        self.assertFalse(run(f"core.accepts({self.VIEW}, {{ type: 'delta' }})"))
        self.assertTrue(run(f"core.accepts({waiting}, {{ type: 'delta' }})"))
        self.assertFalse(run(f"core.accepts({waiting}, {{ type: 'delta', conversation_id: 'c1' }})"))

    def test_traffic_that_is_not_a_turn_is_ignored(self):
        waiting = "{ conversationId: 'c2', streams: new Set(['mine']), listening: true }"
        for kind in ("queue", "activity", "team", "pong", "orchestration_live", "owner_notice"):
            self.assertFalse(run(f"core.accepts({waiting}, {{ type: '{kind}', stream_id: 'mine' }})"), kind)

    def test_swapping_trades_the_conversations(self):
        self.assertEqual(run("core.swap({ id: 'a' }, { id: 'b' })"), {"main": {"id": "b"}, "side": {"id": "a"}})

    def test_the_same_conversation_is_never_in_both_columns(self):
        self.assertEqual(run("core.reconcile({ id: 'b' }, { id: 'b' }, { id: 'a' })"), {"id": "a"})
        self.assertIsNone(run("core.reconcile({ id: 'b' }, { id: 'b' }, null) || null"))
        self.assertEqual(run("core.reconcile({ id: 'c' }, { id: 'b' }, { id: 'a' })"), {"id": "b"})
        self.assertIsNone(run("core.reconcile({ id: 'c' }, null, { id: 'a' }) || null"))

    def test_the_column_is_remembered_per_project(self):
        saved = run(
            "(() => { core.write(localStorage, '/p1', { id: 'x', engine: 'claude', title: 'T' });"
            " return [core.read(localStorage, '/p1'), core.read(localStorage, '/p2')]; })()"
        )
        self.assertEqual(saved, [{"id": "x", "engine": "claude", "title": "T"}, None])

    def test_closing_forgets_and_a_broken_value_reads_as_none(self):
        self.assertIsNone(run(
            "(() => { core.write(localStorage, '/p', { id: 'x' }); core.write(localStorage, '/p', null);"
            " return core.read(localStorage, '/p') || null; })()"
        ))
        self.assertIsNone(run("(() => { localStorage.setItem('loro_chat_split@/p', '{oops'); return core.read(localStorage, '/p') || null; })()"))
        self.assertIsNone(run("(() => { localStorage.setItem('loro_chat_split@/p', '{\"id\":5}'); return core.read(localStorage, '/p') || null; })()"))

    def test_a_turn_builds_the_answer_step_by_step(self):
        result = run(
            "(() => { const m = [{ role: 'user', text: 'hi', steps: [] }, { role: 'assistant', text: '', steps: [], streaming: true }];"
            " core.apply(m, { type: 'init' });"
            " core.apply(m, { type: 'status', tool_name: 'read_file', detail: 'a.py', step_index: 0, step_state: 'RUNNING' });"
            " core.apply(m, { type: 'status', tool_name: 'read_file', detail: 'a.py', step_index: 0, step_state: 'DONE' });"
            " core.apply(m, { type: 'delta', text: 'Hel' }); core.apply(m, { type: 'delta', text: 'lo' });"
            " const ended = core.apply(m, { type: 'done', response: 'Hello', duration_seconds: 3.2 });"
            " return { ended, last: m[1] }; })()"
        )
        self.assertEqual(result["ended"], "done")
        self.assertEqual(result["last"]["text"], "Hello")
        self.assertFalse(result["last"]["streaming"])
        self.assertEqual([step["phase"] for step in result["last"]["steps"]], ["DONE"])  # one step, updated in place

    def test_an_error_ends_the_turn_and_keeps_what_was_written(self):
        result = run(
            "(() => { const m = [{ role: 'user', text: 'hi', steps: [] }, { role: 'assistant', text: 'part', steps: [], streaming: true }];"
            " const ended = core.apply(m, { type: 'error', message: 'boom' }); return { ended, text: m[1].text }; })()"
        )
        self.assertEqual(result["ended"], "error")
        self.assertIn("part", result["text"])
        self.assertIn("boom", result["text"])

    def test_permissions_queue_behind_the_open_one(self):
        result = run(
            "(() => { const m = [{ role: 'user', text: 'hi', steps: [] }, { role: 'assistant', text: '', steps: [], streaming: true }];"
            " core.apply(m, { type: 'permission_request', request_id: 'r1', title: 'Run' });"
            " core.apply(m, { type: 'permission_request', request_id: 'r2', title: 'Edit' });"
            " core.apply(m, { type: 'permission_resolved', request_id: 'r1', approved: true });"
            " return m[1].permission.request_id; })()"
        )
        self.assertEqual(result, "r2")

    def test_history_becomes_messages_with_their_steps(self):
        result = run(
            "core.fromHistory([{ role: 'user', text: 'q' }, { role: 'assistant', text: 'a', steps: ["
            "{ kind: 'tool', tool_name: 'run_command', detail: 'ls', step_state: 'DONE' }, { kind: 'thought', text: '...' }, { kind: 'other' }] }])"
        )
        self.assertEqual([m["role"] for m in result], ["user", "assistant"])
        self.assertEqual(len(result[1]["steps"]), 2)
        self.assertFalse(result[1]["streaming"])


class ChatSplitPageTest(unittest.TestCase):
    def test_the_page_wires_the_column_in_once_and_only_on_wide_screens(self):
        page = (WEB / "chat.html").read_text(encoding="utf-8")
        self.assertEqual(page.count('src="/static/chat-split.js"'), 1)
        self.assertIn('id="chat-columns"', page)
        self.assertIn('id="split-btn"', page)
        css = (WEB / "static" / "presentation.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"@media \(min-width: 1024px\) \{\s*#chat-columns\[data-split-open\]")
        self.assertIn("(min-width: 1024px)", SCRIPT)

    def test_every_text_of_the_column_is_translated(self):
        i18n = (WEB / "static" / "i18n.js").read_text(encoding="utf-8")
        keys = {m.replace("\\'", "'") for m in re.findall(r"'((?:[^'\\\n]|\\.)*)':", i18n)}
        keys |= set(re.findall(r'"((?:[^"\\\n]|\\.)*)":', i18n))
        used = set(re.findall(r"\btr\('((?:[^'\\\n]|\\.)*)'\)", SCRIPT)) | set(re.findall(r"LoroI18n\.t\('((?:[^'\\\n]|\\.)*)'\)", SCRIPT))
        used |= set(re.findall(r'\btr\("((?:[^"\\\n]|\\.)*)"\)', SCRIPT)) | set(re.findall(r"\bt\('((?:[^'\\\n]|\\.)*)'\)", SCRIPT))
        used = {text.replace("\\'", "'") for text in used}
        self.assertEqual(sorted(used - keys), [])
        self.assertTrue(used)

    def test_i18n_has_no_duplicate_keys_for_the_new_texts(self):
        i18n = (WEB / "static" / "i18n.js").read_text(encoding="utf-8")
        for key in ("Split view", "Second conversation", "Open in a second column", "Width of the second column"):
            self.assertEqual(len(re.findall(rf"^    '{key}':", i18n, re.M)), 1, key)


if __name__ == "__main__":
    unittest.main()
