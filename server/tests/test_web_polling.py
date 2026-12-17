"""REV-069: the chat page asks the server again when the socket says something changed, not on short timers."""

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from web_page import chat_page_source

OSASCRIPT = shutil.which("osascript")
NODE = shutil.which("node") or shutil.which("/opt/homebrew/bin/node")


def function_source(name: str) -> str:
    lines = chat_page_source().split("\n")
    start = next(i for i, line in enumerate(lines) if re.match(rf"    (async )?function {name}\(", line))
    end = next(i for i in range(start + 1, len(lines)) if lines[i] == "    }")
    return "\n".join(lines[start:end + 1])


class WebPollingSourceTests(unittest.TestCase):
    def test_no_short_timer_asks_the_list_the_chat_or_the_inbox(self) -> None:
        page = chat_page_source()
        self.assertIn("const FALLBACK_REFRESH_MS = 60000;", page)
        self.assertIn("setInterval(syncActiveChat, FALLBACK_REFRESH_MS);", page)
        self.assertIn("setInterval(refreshInboxBadge, 60000);", page)
        self.assertNotRegex(page, r"loadConversations\(\)[^\n]*\n\s*\}, \d{1,4}\);")

    def test_a_reconnect_triggers_a_look(self) -> None:
        self.assertIn("refreshAfterActivity();  // what changed while the socket", chat_page_source())

    @unittest.skipUnless(NODE, "needs Node")
    def test_chat_sync_keeps_live_errors_until_a_new_turn(self) -> None:
        script = """
const assert = require('node:assert/strict');
const sessionReady = true, activeConversationId = 'c1', activeEngine = 'claude';
const document = { hidden: false }, LoroOrch = { ID: 'orchestrator' };
const isStreaming = false, isSwitchingEngine = false, chatLoading = false;
let syncingChat = false, syncedChat = { cid: 'c1', sig: 'previous history' };
const statusPath = () => '/status', myEngine = () => activeEngine;
const prompt = { role: 'user', text: 'Question', created_at: '2026-12-15T12:00:00Z' };
const last = { role: 'assistant', text: '⚠️ Engine failed', turnOutcome: 'error',
               createdMs: Date.parse('2026-12-15T12:00:10Z') };
const messages = [{ ...prompt, createdMs: Date.parse(prompt.created_at) }, last];
let remote, opened = 0;
const apiFetch = async path => ({ ok: true, json: async () => path === '/status' ? {} : { messages: remote } });
const openConversation = async (id, activate) => {
  assert.equal(id, 'c1');
  assert.equal(activate, false);
  opened++;
};
""" + function_source("keepLiveTurnError") + "\n" + function_source("syncActiveChat") + """
(async () => {
  remote = [prompt];
  await syncActiveChat();
  assert.equal(opened, 0);
  last.turnOutcome = 'quota';
  remote = [prompt, { role: 'assistant', text: 'Engine failed' }];
  await syncActiveChat();
  assert.equal(opened, 0);
  assert.equal(keepLiveTurnError([{ role: 'assistant', text: 'Earlier answer' }]), true);
  assert.equal(keepLiveTurnError([prompt, { ...prompt, text: 'Different question' }]), false);
  remote = [...remote, { ...prompt, created_at: '2026-12-15T12:01:00Z' }];
  await syncActiveChat();
  assert.equal(opened, 1);
  last.turnOutcome = 'done';
  remote = [...remote, { role: 'assistant', text: 'Another device replied' }];
  await syncActiveChat();
  assert.equal(opened, 2);
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        result = subprocess.run([NODE or "", "-"], input=script, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)


@unittest.skipUnless(OSASCRIPT, "needs a JavaScript engine (macOS)")
class WebPollingTests(unittest.TestCase):
    def run_js(self, script: str) -> object:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "polling.js"
            path.write_text(script, encoding="utf-8")
            out = subprocess.run([OSASCRIPT or "", "-l", "JavaScript", str(path)], capture_output=True, text=True,
                                 timeout=60, stdin=subprocess.DEVNULL, check=True).stdout
        return json.loads(out)

    def test_a_burst_of_activity_asks_once_and_a_hidden_tab_waits(self) -> None:
        script = (
            "var calls = []; var pending = null; var activityRefreshTimer = null;\n"
            "var setTimeout = function (f) { pending = f; return 1; }; var clearTimeout = function () { pending = null; };\n"
            "var sessionReady = true; var document = { hidden: false }; var activeRunPollTimer = null;\n"
            "var loadConversations = function () { calls.push('list'); return { catch: function () {} }; };\n"
            "var syncActiveChat = function () { calls.push('chat'); };\n"
            "var refreshInboxBadge = function () { calls.push('inbox'); };\n"
            "var pollActiveRun = function (force) { calls.push('run:' + force); };\n"
            + function_source("refreshAfterActivity")
            + "\nrefreshAfterActivity(); refreshAfterActivity(); refreshAfterActivity(); pending();\n"
            "var burst = calls.slice(); calls = [];\n"
            "activeRunPollTimer = 7; refreshAfterActivity(); pending(); var running = calls.slice(); calls = [];\n"
            "document.hidden = true; refreshAfterActivity(); pending();\n"
            "JSON.stringify([burst, running, calls]);"
        )
        self.assertEqual(self.run_js(script), [["list", "chat", "inbox"], ["list", "chat", "inbox", "run:true"], []])

    def test_only_an_activity_that_changed_asks_again(self) -> None:
        """A chat read announces the same board again: reacting to it would loop between open pages."""
        script = (
            "var looks = 0; var activity = []; var renderEngineSwitcher = function () {};\n"
            "var renderSidebarLists = function () {}; var refreshAfterActivity = function () { looks++; };\n"
            "var orchestrationTurnMoved = function () {};\n"
            + function_source("handleWsEvent")
            + "\nvar running = {type: 'activity', items: [{conversation_id: 'c1', engine: 'claude', state: 'running'}]};\n"
            "var out = []; handleWsEvent(running); out.push(looks);\n"
            "handleWsEvent(JSON.parse(JSON.stringify(running))); out.push(looks);\n"  # the same board, announced again
            "handleWsEvent({type: 'activity', items: [{conversation_id: 'c1', engine: 'claude', state: 'done'}]});\n"
            "out.push(looks); JSON.stringify(out);"
        )
        self.assertEqual(self.run_js(script), [1, 1, 2])

    def test_a_turn_fed_by_the_socket_is_not_polled_every_second_and_a_half(self) -> None:
        script = (
            "var asked = 0; var now = 100000; var Date = { now: function () { return now; } };\n"
            "var sessionReady = true; var activeConversationId = 'c1'; var activeRunPollTimer = 3;\n"
            "var socketOwnsTurn, open, replayAbort = null; var wsIsOpen = function () { return open; };\n"
            "var statusPath = function () { return '/status'; };\n"
            "var apiFetch = function () { asked++; return new Promise(function () {}); };\n"
            "var FED_RUN_CHECK_MS = 15000; var lastRunCheck = 0;\n"
            + function_source("pollActiveRun")
            + "\nvar out = [];\n"
            "socketOwnsTurn = true; open = true;\n"
            "pollActiveRun(); now += 1500; pollActiveRun(); now += 1500; pollActiveRun(); out.push(asked);\n"
            "pollActiveRun(true); out.push(asked);\n"  # the turn ended (activity): look now
            "now += 15000; pollActiveRun(); out.push(asked);\n"  # a fed turn is still checked now and then
            "open = false; pollActiveRun(); now += 1500; pollActiveRun(); out.push(asked);\n"  # nothing feeds it
            "JSON.stringify(out);"
        )
        self.assertEqual(self.run_js(script), [1, 2, 3, 5])

    def test_the_open_orchestration_is_read_again_when_a_turn_starts_or_ends_elsewhere(self) -> None:
        """C-60: answered on another device or started by a report, the turn reaches the open chat without a reload."""
        script = (
            "var opened = []; var pending = null; var activity = []; var isStreaming = false; var runSeqShown = 5;\n"
            "var orchestrationTurnTimer = null;\n"
            "var activeConversationId = 'o1'; var orchActive = true; var rewound = 0;\n"
            "var LoroOrch = { isActive: function () { return orchActive; }, rewind: function () { rewound++; } };\n"
            "var setTimeout = function (f) { pending = f; return 1; }; var clearTimeout = function () { pending = null; };\n"
            "var openOrchestration = function (cid) { opened.push(cid); return { catch: function () {} }; };\n"
            "var renderEngineSwitcher = function () {}; var renderSidebarLists = function () {};\n"
            "var refreshAfterActivity = function () {};\n"
            "var mark = function (state) { return {type: 'activity', items: state ? [{conversation_id: 'o1', engine: 'orchestrator', state: state}] : []}; };\n"
            "var fire = function () { if (pending) { var f = pending; pending = null; f(); } };\n"
            + function_source("handleWsEvent") + "\n" + function_source("orchestrationTurnMoved")
            + "\nvar out = [];\n"
            "handleWsEvent(mark('done')); fire(); out.push(opened.length);\n"  # nothing was working: no look
            "handleWsEvent(mark('running')); fire(); out.push(opened.length);\n"  # the answer started a turn
            "handleWsEvent(mark('done')); handleWsEvent(mark('running')); fire(); out.push(opened.length);\n"  # a report: one look
            "handleWsEvent(mark('waiting')); fire(); out.push(opened.length);\n"  # still needs the owner: no look
            "isStreaming = true; handleWsEvent(mark('done')); fire(); out.push(opened.length);\n"  # this page streams it
            "isStreaming = false; handleWsEvent(mark('running')); handleWsEvent(mark('done')); fire();\n"
            "handleWsEvent(mark('')); fire(); out.push(opened.length);\n"  # opening it clears «Finished»: no new look
            "orchActive = false; handleWsEvent(mark('running')); fire(); out.push(opened.length);\n"  # a normal chat
            "JSON.stringify([out, rewound, runSeqShown]);"
        )
        self.assertEqual(self.run_js(script), [[0, 1, 2, 2, 2, 3, 3], 3, 0])


if __name__ == "__main__":
    unittest.main()
