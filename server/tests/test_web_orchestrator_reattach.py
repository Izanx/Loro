"""C-81 on the web: a dropped orchestrator stream follows the same turn again instead of failing at once."""

import json
import os
import re
import shutil
import subprocess
import unittest

from web_page import WEB, chat_page_source

NODE = shutil.which("node") or next((p for p in ("/opt/homebrew/bin/node", "/usr/local/bin/node") if os.path.exists(p)), None)
ORCH = (WEB / "static" / "orchestrator.js").read_text(encoding="utf-8")
I18N = (WEB / "static" / "i18n.js").read_text(encoding="utf-8")


def orch_function(name: str) -> str:
    lines = ORCH.split("\n")
    start = next(i for i, line in enumerate(lines) if re.match(rf"  (async )?function {name}\(", line))
    end = next(i for i in range(start + 1, len(lines)) if lines[i] == "  }")
    return "\n".join(lines[start:end + 1])


def orch_const(name: str) -> str:
    return next(line for line in ORCH.split("\n") if line.startswith(f"  const {name} ="))


PURE = "\n".join([orch_const("REATTACH_DELAYS_MS"), orch_const("REATTACH_STEADY_MS"), orch_const("REATTACH_GIVE_UP_MS"),
                  orch_function("reattachDelay"), orch_function("reattachStep"), orch_function("reopenOnReconnect")])

# The recovery itself, with doubles for the page: timers run by hand, the server's answers are scripted, and every
# request (and every `stream` started) is recorded.
HARNESS = r"""
const LoroI18n = { t: (s) => s };
let messages = [{ role: 'user', text: 'hola' }, { role: 'assistant', text: 'parcial', steps: [], streaming: true }];
let activeConversationId = 'o1';
let isStreaming = true;
let runSeqShown = 5;
let lastSeq = 0;
let following = null;
let aborter = null;
const isActive = () => true;
const lastAssistant = () => messages[messages.length - 1];
const renderMessages = () => {};
const updateButtons = () => {};
const log = { fetches: [], streams: [], errors: [], reopened: [], timers: [], flushed: 0, rewound: 0 };
const flushQueue = () => { log.flushed += 1; };
const rewind = () => { log.rewound += 1; };
const handleWsEvent = (ev) => { log.errors.push(ev.message); isStreaming = false; const l = lastAssistant(); l.streaming = false; };
let answers = [];  // what GET /orchestrations/{id} answers, in order: true | false | 'down'
const apiFetch = async (path) => {
  log.fetches.push(path);
  const next = answers.shift();
  if (next === 'down') throw new TypeError('Failed to fetch');
  return { ok: true, status: 200, json: async () => ({ running: next }) };
};
async function openOrchestration(id) {
  log.reopened.push(id);
  messages = [{ role: 'user', text: 'hola' }, { role: 'assistant', text: 'final', steps: [], streaming: false }];
}
let pending = null;
const setTimeout = (fn, ms) => { log.timers.push(ms); pending = fn; return log.timers.length; };
const clearTimeout = () => {};
const stream = (path, options, confirmed, resuming) => { log.streams.push({ path, options, resuming: Boolean(resuming) }); };
const tick = async () => { const fn = pending; pending = null; if (fn) { await fn(); } await new Promise((r) => global.setTimeout(r, 0)); };
let now = 1000000;
Date.now = () => now;
"""

RECOVERY = "\n".join([
    "let recovery = null;", "let brokenByDrop = null;",
    orch_function("stopRecovery"), "const dropNotice = () => LoroI18n.t('The connection dropped. Open the conversation to reattach.');",
    orch_function("showReconnecting"), orch_function("afterDrop"), orch_function("scheduleRetry"), orch_function("retryOnce"),
    orch_function("reloadAfterDrop"),
])


def run_node(body: str) -> dict:
    script = HARNESS + PURE + "\n" + RECOVERY + "\n(async () => {\n" + body + "\n})().catch((e) => { console.error(e); process.exit(1); });"
    out = subprocess.run([NODE or "node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60,
                         stdin=subprocess.DEVNULL, check=True).stdout
    return json.loads(out)


class ReattachSourceTests(unittest.TestCase):
    def test_a_drop_no_longer_paints_the_error_at_once(self) -> None:
        body = orch_function("stream")
        self.assertIn("afterDrop({", body)
        self.assertNotIn("handleWsEvent({ type: 'error', message: LoroI18n.t('The connection dropped", body)
        # A request the server never took still fails as before: its message is never sent again.
        self.assertIn("if (accepted || reattaching) dropped = true;", body)

    def test_the_retry_follows_the_turn_by_its_events_never_by_the_send_path(self) -> None:
        retry = orch_function("retryOnce")
        self.assertIn("/events?after_seq=${lastSeq}", retry)
        self.assertNotIn("/orchestrations/stream", retry)
        self.assertNotIn("execute(", retry)
        self.assertNotIn("method: 'POST'", retry)

    def test_a_new_stream_or_leaving_stops_the_recovery(self) -> None:
        self.assertIn("if (!resuming) stopRecovery();", orch_function("stream"))
        self.assertIn("stopRecovery(); aborter?.abort();", ORCH)
        self.assertIn("r.aborter?.abort();", orch_function("stopRecovery"))

    def test_reconnecting_and_coming_back_re_attach_even_with_messages(self) -> None:
        page = chat_page_source()
        self.assertIn("if (LoroOrch.isActive()) { LoroOrch.resumeOnReconnect(activeConversationId); return; }", page)
        self.assertIn("} else if (orchestrating && activeConversationId) {\n"
                      "          // C-81: with messages on screen too, a running orchestration nothing follows is re-attached.\n"
                      "          await LoroOrch.resumeOnReconnect(activeConversationId);", page)
        self.assertIn("resumeOnReconnect(activeConversationId);\n  });", ORCH)  # visibilitychange
        self.assertIn("resumeOnReconnect, review,", ORCH)

    def test_the_texts_have_their_spanish(self) -> None:
        for text in ("Reconnecting…", "The connection dropped. Open the conversation to reattach."):
            self.assertIn(f"'{text}':", I18N)


@unittest.skipUnless(NODE, "node is not installed")
class ReattachDecisionTests(unittest.TestCase):
    def test_waits_grow_then_settle_every_thirty_seconds(self) -> None:
        out = run_node("console.log(JSON.stringify([0, 1, 2, 3, 4, 5, 6, 9].map(reattachDelay)));")
        self.assertEqual(out, [1000, 2000, 4000, 8000, 15000, 30000, 30000, 30000])

    def test_running_reattaches_ended_reloads_and_unreachable_waits_two_minutes(self) -> None:
        out = run_node("""console.log(JSON.stringify([
          reattachStep(true, 0), reattachStep(true, 600000), reattachStep(false, 0),
          reattachStep(null, 0), reattachStep(null, 119999), reattachStep(null, 120000)]));""")
        self.assertEqual(out, ["reattach", "reattach", "reload", "wait", "wait", "give_up"])

    def test_on_reconnect_only_an_unfollowed_running_turn_or_a_broken_answer_reopens(self) -> None:
        out = run_node("""console.log(JSON.stringify([
          reopenOnReconnect(true, false, true, false), reopenOnReconnect(false, false, true, true),
          reopenOnReconnect(false, false, false, false), reopenOnReconnect(true, true, true, true),
          reopenOnReconnect(false, false, true, false)]));""")
        self.assertEqual(out, [True, True, True, False, False])


@unittest.skipUnless(NODE, "node is not installed")
class ReattachFlowTests(unittest.TestCase):
    def test_a_drop_says_reconnecting_and_re_attaches_by_events_after_the_last_seen(self) -> None:
        out = run_node("""
          lastSeq = 7;
          afterDrop({ dropped: true, reattaching: false, resuming: null, progressed: false });
          const hint = lastAssistant().status;
          answers = [true];
          await tick();
          console.log(JSON.stringify({ hint, errors: log.errors, timers: log.timers, streams: log.streams,
            fetches: log.fetches, following, streaming: isStreaming }));""")
        self.assertEqual(out["hint"], "Reconnecting…")
        self.assertEqual(out["errors"], [])
        self.assertEqual(out["timers"], [1000])
        self.assertEqual(out["fetches"], ["/orchestrations/o1"])
        self.assertEqual(out["streams"], [{"path": "/orchestrations/o1/events?after_seq=7", "options": {}, "resuming": True}])
        self.assertEqual(out["following"], "o1")
        self.assertTrue(out["streaming"])

    def test_a_turn_that_ended_meanwhile_is_reloaded_once_without_a_second_bubble(self) -> None:
        out = run_node("""
          lastSeq = 3;
          afterDrop({ dropped: true, reattaching: false, resuming: null, progressed: false });
          answers = [false];
          await tick();
          console.log(JSON.stringify({ reopened: log.reopened, streams: log.streams, errors: log.errors,
            assistants: messages.filter((m) => m.role === 'assistant').length, text: lastAssistant().text,
            flushed: log.flushed, streaming: isStreaming, runSeqShown }));""")
        self.assertEqual(out["reopened"], ["o1"])
        self.assertEqual(out["streams"], [])
        self.assertEqual(out["errors"], [])
        self.assertEqual(out["assistants"], 1)
        self.assertEqual(out["text"], "final")
        self.assertEqual(out["flushed"], 1)  # what the user queued meanwhile goes now
        self.assertFalse(out["streaming"])
        self.assertEqual(out["runSeqShown"], 0)

    def test_an_unreachable_server_keeps_retrying_and_only_then_shows_the_notice(self) -> None:
        out = run_node("""
          lastSeq = 3;
          afterDrop({ dropped: true, reattaching: false, resuming: null, progressed: false });
          const seen = [];
          for (let i = 0; i < 8 && !log.errors.length; i++) {
            answers = ['down'];
            await tick();
            seen.push(log.errors.length);
            now += 30000;
          }
          console.log(JSON.stringify({ timers: log.timers, errors: log.errors, seen, broken: brokenByDrop, streams: log.streams }));""")
        self.assertEqual(out["timers"][:5], [1000, 2000, 4000, 8000, 15000])
        self.assertEqual(out["errors"], ["The connection dropped. Open the conversation to reattach."])
        self.assertGreaterEqual(out["seen"].count(0), 4)  # four looks (two minutes) before the notice
        self.assertEqual(out["broken"], "o1")
        self.assertEqual(out["streams"], [])

    def test_a_new_turn_that_got_no_events_fails_as_before(self) -> None:
        out = run_node("""
          lastSeq = 0;
          afterDrop({ dropped: true, reattaching: false, resuming: null, progressed: false });
          console.log(JSON.stringify({ errors: log.errors, timers: log.timers, recovering: Boolean(recovery) }));""")
        self.assertEqual(out["errors"], ["The connection dropped. Open the conversation to reattach."])
        self.assertEqual(out["timers"], [])
        self.assertFalse(out["recovering"])

    def test_a_stream_that_replaced_the_recovery_ends_it(self) -> None:
        out = run_node("""
          lastSeq = 4;
          afterDrop({ dropped: true, reattaching: false, resuming: null, progressed: false });
          const r = recovery;
          stopRecovery();  // what a new turn (or leaving the conversation) does first
          answers = [true];
          await tick();
          afterDrop({ dropped: true, reattaching: true, resuming: r, progressed: false });
          console.log(JSON.stringify({ streams: log.streams, fetches: log.fetches, timers: log.timers.length }));""")
        self.assertEqual(out["streams"], [])
        self.assertEqual(out["fetches"], [])
        self.assertEqual(out["timers"], 1)


if __name__ == "__main__":
    unittest.main()
