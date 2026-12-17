"""The web client's own queue rules, run with macOS' JavaScriptCore: restore and when it may go out."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from web_page import chat_page_source

PAGE = Path(__file__).resolve().parent.parent / "loro_api" / "web" / "chat.html"
OSASCRIPT = shutil.which("osascript")


def function_source(name: str) -> str:
    lines = chat_page_source().split("\n")
    start = next(i for i, line in enumerate(lines) if line.startswith(f"    function {name}("))
    end = next(i for i in range(start + 1, len(lines)) if lines[i] == "    }")
    return "\n".join(lines[start:end + 1])


@unittest.skipUnless(OSASCRIPT, "needs a JavaScript engine (macOS)")
class WebQueueTests(unittest.TestCase):
    def run_js(self, script: str) -> object:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "queue.js"
            path.write_text(script, encoding="utf-8")
            out = subprocess.run([OSASCRIPT or "", "-l", "JavaScript", str(path)], capture_output=True, text=True,
                                 timeout=60, stdin=subprocess.DEVNULL, check=True).stdout
        return json.loads(out)

    def test_a_stored_queue_comes_back_and_garbage_does_not_break_the_page(self) -> None:
        script = (
            "var QUEUE_KEY = 'q'; var stored; var localStorage = { getItem: function () { return stored; } };\n"
            + function_source("storedQueue")
            + "\nJSON.stringify(['[{\\\"prompt\\\":\\\"a\\\"}]', 'roto', '{}', null]"
              ".map(function (v) { stored = v; return storedQueue().length; }));"
        )
        self.assertEqual(self.run_js(script), [1, 0, 0, 0])

    def test_the_orchestrator_queue_only_goes_out_when_free_and_not_paused(self) -> None:
        script = (
            "var sent = []; var executePrompt = function (p) { sent.push(p); }; var renderQueue = function () {};\n"
            "var setTimeout = function (f) { f(); };\n"
            "var queuePaused, isStreaming, isSwitchingEngine, active, queuedPrompts;\n"
            "var LoroOrch = { isActive: function () { return active; } };\n"
            "var belongsToActiveChat = function (i) { return i.mine; };\n"
            + function_source("flushQueue")
            + "\nJSON.stringify([[false,false,true,true,true],[true,false,true,true,true],[false,true,true,true,true],"
              "[false,false,false,true,true],[false,false,true,false,true],[false,false,true,true,false]].map(function (c) {"
              " sent = []; queuePaused = c[0]; isStreaming = c[1]; active = c[2]; isSwitchingEngine = false;"
              " queuedPrompts = [{ prompt: 'a', atts: [], mine: c[3], orch: c[4] }]; flushQueue(); return sent.length; }));"
        )
        self.assertEqual(self.run_js(script), [1, 0, 0, 0, 0, 0])  # a direct chat's message is the server's to send

    def test_after_a_reconnect_an_unacknowledged_send_goes_again_and_otherwise_the_reply_is_replayed(self) -> None:
        script = (
            "var log = []; var socket = { send: function () { log.push('send'); } };\n"
            "var replayActiveRun = function () { log.push('replay'); };\n"
            "var orchestrating = false, activeConversationId = 'o1';\n"
            "var LoroOrch = { isActive: function () { return orchestrating; },"
            " resumeOnReconnect: function (id) { log.push('orch:' + id); } };\n"
            "var socketOwnsTurn, unackedSend, isStreaming = true;\n"
            + function_source("resumeAfterReconnect")
            + "\n[{ payload: 'x', at: Date.now() }, null, { payload: 'x', at: Date.now() - 600000 }]"
              ".forEach(function (u) { unackedSend = u; resumeAfterReconnect(socket); });\n"
              "orchestrating = true; unackedSend = null; resumeAfterReconnect(socket);\nJSON.stringify(log);"
        )
        # C-81: with the orchestrator, its own turn is re-attached instead of the direct chat's replay.
        self.assertEqual(self.run_js(script), ["send", "replay", "replay", "orch:o1"])


if __name__ == "__main__":
    unittest.main()
