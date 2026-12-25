"""21-dic: a client that asks `/status` about its own turn must say whose turn it means.

Two clients on different conversations share one session: `/status` without `conversation_id` (or `workdir`, for a new
chat) describes the session's chat, which may be the other client's. The phone then showed its own running turn as
finished («Worked 41m» while the queue said it was working). Every bare `/status` in the web and in Android must be in
the lists below, with the reason it does not need a conversation; a new one fails here until someone decides."""

import re
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "server" / "loro_api" / "web" / "static"
ANDROID = ROOT / "app" / "src" / "main" / "java"

WEB_BARE = {
    "setup-diagnostics.js": 1,  # the server's health and version, no turn
    "setup-automation.js": 1,  # the session's folder for the case bank, no turn
    "device-alert.js": 1,  # newly paired devices, no turn
    "relay.js": 1,  # whether the project is busy before a relay, no turn
    "05-conversations.js": 1,  # «Follow» a turn in ANOTHER conversation: the newest one elsewhere is the one meant
    "03-run-events.js": 2,  # resumeMyChat and keepMyChat read only the session, to put it back on this page's chat
}
ANDROID_BARE = {
    "MainViewModel.kt": 2,  # the device's scope when pairing; resumeMyChat reads only the session to claim it back
    "MainViewModelDevices.kt": 1,  # newly paired devices, no turn
    "OrchestratorConfigController.kt": 1,  # pending profile proposals, no turn
    "MainViewModelSession.kt": 1,  # pending proposals, no turn
    "TaskMonitorService.kt": 1,  # the ongoing notice: every run of `runs`, each matched by its conversation
}


def call_args(text: str, start: int) -> list[str]:
    """The top-level arguments of the call whose `(` is at `start`."""
    depth, current, args = 0, "", []
    for ch in text[start:]:
        if ch in "([{":
            depth += 1
            if depth == 1:
                continue
        elif ch in ")]}":
            depth -= 1
            if depth == 0:
                args.append(current.strip())
                return [a for a in args if a]
        elif ch == "," and depth == 1:
            args.append(current.strip())
            current = ""
            continue
        current += ch
    return args


class StatusAsksWhoseTurnTests(unittest.TestCase):
    def test_every_bare_status_of_the_web_is_known(self) -> None:
        bare = re.compile(r"""\b(?:apiFetch|json|fetch|authed|api)\(\s*['"`]/status['"`]""")
        found: Counter[str] = Counter()
        for path in sorted(WEB.rglob("*.js")):
            found[path.name] += len(bare.findall(path.read_text(encoding="utf-8")))
        self.assertEqual({k: v for k, v in found.items() if v}, WEB_BARE,
                         "a new bare `/status`: use statusPath() (its conversation, or its folder for a new chat), "
                         "or add it to WEB_BARE with the reason it needs no conversation")

    def test_every_bare_status_of_android_is_known(self) -> None:
        if not ANDROID.is_dir():
            self.skipTest("the Android sources are not in this tree")
        found: Counter[str] = Counter()
        for path in sorted(ANDROID.rglob("*.kt")):
            text = path.read_text(encoding="utf-8")
            for match in re.finditer(r"\bfetchStatus\(", text):
                if text[:match.start()].rstrip().endswith("fun"):
                    continue  # the declaration
                if len(call_args(text, match.end() - 1)) <= 2:  # only the server and the token
                    found[path.name] += 1
        self.assertEqual(dict(found), ANDROID_BARE,
                         "a new bare fetchStatus: pass the conversation on screen (or the folder of a new chat), "
                         "or add it to ANDROID_BARE with the reason it needs no conversation")

    def test_the_lists_would_catch_the_bug_of_the_21st(self) -> None:
        """The two reads that caused it, as they were: both are bare, so neither list would let them through."""
        web = "const [stRes] = await Promise.all([\n          apiFetch('/status'),"
        self.assertTrue(re.search(r"""\bapiFetch\(\s*['"`]/status['"`]""", web))
        kotlin = "catchingNonCancellation { api.fetchStatus(baseUrl, s.apiToken) }"
        self.assertEqual(len(call_args(kotlin, kotlin.index("fetchStatus(") + len("fetchStatus"))), 2)
