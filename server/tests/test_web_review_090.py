"""Fixes of the 0.9.0 review in the web: nothing written is lost, and nothing goes to the wrong conversation."""

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "loro_api" / "web" / "static"


def function(part: str, name: str) -> str:
    """One function of a chat script, as it is written there."""
    lines = (STATIC / "chat" / part).read_text(encoding="utf-8").split("\n")
    start = next(i for i, line in enumerate(lines) if re.match(rf"^    (async )?function {name}\(", line))
    end = next(i for i in range(start, len(lines)) if lines[i] == "    }")
    return "\n".join(lines[start : end + 1])


@unittest.skipUnless(shutil.which("node"), "needs node")
class WebReviewTests(unittest.TestCase):
    def run_js(self, program: str) -> object:
        done = subprocess.run(["node", "-e", f"(async () => {{ const out = [];\n{program}\nconsole.log(JSON.stringify(out)); }})()"],
                              capture_output=True, text=True, check=True)
        return json.loads(done.stdout)

    def test_a_message_sent_before_the_context_waits_for_it(self) -> None:
        out = self.run_js(f"""
          const input = {{ value: 'fix the test' }}; const document = {{ getElementById: () => input }};
          const window = {{}}; const LoroI18n = {{ t: s => s }}; const LoroOrch = {{ isActive: () => false }};
          let contextEverLoaded = false, isSwitchingEngine = false, isDictating = false, recognition = null, pendingAttachments = [],
            quotedMessage = '', isStreaming = false, activeConversationId = null, activeEngine = 'agy', activeWorkdir = '', sendWhenLoaded = null;
          const activeReplyTo = () => null, clearReplyTo = () => {{}}, clearQuote = () => {{}}, clearDraftForConversation = () => {{}},
            renderAttachments = () => {{}}, transportReady = () => true;
          const executePrompt = (prompt) => out.push([prompt, activeEngine, activeConversationId]);
          {function("06-composer.js", "sendOrQueue")}
          {function("06-composer.js", "sendHeldPrompt")}
          sendOrQueue(); out.push(input.value);
          contextEverLoaded = true; activeEngine = 'claude'; activeConversationId = 'c1';
          sendHeldPrompt(); sendHeldPrompt();
        """)
        self.assertEqual(out, ["fix the test", ["fix the test", "claude", "c1"]])

    def test_a_contract_is_dropped_when_the_conversation_changed(self) -> None:
        source = (STATIC / "task-contract.js").read_text(encoding="utf-8")
        source = source.replace("async function edit(", "async function edit(request, draft) { return draft.criteria; }\n  async function unusedEdit(")
        out = self.run_js(f"""
          let hold; const posts = [], input = {{ value: 'task of A' }};
          const document = {{ getElementById: () => input }}, window = {{}}, LoroSafe = {{ esc: s => s }}, LoroI18n = {{ t: s => s }};
          const LoroOrch = {{ isActive: () => false }}, LoroDialog = {{ alert() {{}} }}; let isStreaming = false;
          let activeWorkdir = '/a', activeEngine = 'claude', activeConversationId = 'A';
          const apiFetch = async (path) => {{ posts.push(path);
            if (path.endsWith('draft')) {{ await new Promise(r => hold = r); return {{ ok: true, json: async () => ({{ criteria: [{{}}] }}) }}; }}
            return {{ ok: true, json: async () => ({{ contract: {{ id: 'K' }} }}) }}; }};
          const sendOrQueue = () => out.push('sent');
          {source}
          const asked = window.LoroContract.open(); await new Promise(r => setTimeout(r, 5));
          activeConversationId = 'B'; activeWorkdir = '/b'; hold(); await asked;
          out.push(posts, window.LoroContract.take('/b', 'B'));
        """)
        self.assertEqual(out, [["/contracts/draft"], ""])

    def test_stop_confirmed_late_does_not_cancel_the_next_turn(self) -> None:
        out = self.run_js(f"""
          let answer; let isStreaming = true, liveTurnEpoch = 1, activeConversationId = 'A', activeWorkdir = '/p';
          const LoroOrch = {{ isActive: () => false }}, LoroI18n = {{ t: s => s }}, window = {{}}, WebSocket = {{ OPEN: 1 }};
          const messages = [{{ steps: [{{ toolName: 'wait_background_subagents' }}] }}];
          const LoroDialog = {{ confirm: () => new Promise(r => answer = r) }}; const ws = {{ readyState: 1, send: p => out.push(JSON.parse(p).type) }};
          {function("07-queue-images.js", "waitingForBackgroundWork")}
          {function("07-queue-images.js", "cancelChat")}
          let asked = cancelChat(); liveTurnEpoch = 2; answer(true); out.push(await asked);
          asked = cancelChat(); answer(true); out.push(await asked);
          ws.readyState = 3; asked = cancelChat(); answer(true); out.push(await asked);
        """)
        self.assertEqual(out, [False, "cancel", True, False])

    def test_enter_accepts_and_a_refused_save_keeps_the_dialog(self) -> None:
        dialog = (STATIC / "dialog.js").read_text(encoding="utf-8")
        self.assertIn("enterAccepts(dialog);", dialog)
        self.assertIn("saveBeforeClosing(node", dialog)
        schedules = (STATIC / "schedules.js").read_text(encoding="utf-8")
        self.assertIn("save: (values) => save(bodyOf({ ...values }))", schedules)

    def test_offline_always_shows_the_offline_page(self) -> None:
        worker = (STATIC.parent / "sw.js").read_text(encoding="utf-8")
        shell = re.search(r"SHELL_URLS = \[(.*?)\]", worker)
        assert shell
        self.assertNotIn("'/',", shell.group(1))


if __name__ == "__main__":
    unittest.main()
