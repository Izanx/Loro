#!/usr/bin/env python3
"""A scripted stand-in for Claude Code, for the README screenshots.

It speaks the same stream-json as the real CLI, reads and edits the real files of the demo project and writes its
history, so the server, the web client and the Android app show genuine steps, diffs and conversations. It answers
by what the prompt asks (see SCENARIOS); anything else gets a short reply. Nothing here reaches a real engine.

Set LORO_CLAUDE_BIN to a wrapper that runs this file. DEMO_RELEASE (default /tmp/lo-demo/release) holds a slow
turn at its test run until that file exists, so a screenshot can catch it half done.
"""

import json
import os
import pathlib
import re
import sys
import time
import uuid

args = sys.argv[1:]
if args and args[0] in ("--version", "-v", "version"):
    print("2.1.0 (Claude Code)")
    sys.exit(0)

if "--output-format" not in args:  # a probe (model list, status): nothing to say, so no made-up models show up
    sys.exit(0)

sid = args[args.index("--resume") + 1] if "--resume" in args else str(uuid.uuid4())
MODEL = args[args.index("--model") + 1] if "--model" in args else "claude-sonnet-5-5"
MODEL = {"opus": "claude-opus-5-5", "sonnet": "claude-sonnet-5-5", "haiku": "claude-haiku-5-5"}.get(MODEL, MODEL)
raw = sys.stdin.read() if "--input-format" not in args else sys.stdin.readline()
try:
    payload = json.loads(raw)
    content = payload.get("message", {}).get("content")
    prompt = content if isinstance(content, str) else str(payload)
except Exception:
    prompt = raw
last = prompt.split("[[/LORO:contexto]]")[-1]
title_match = re.search(r"\[\[LORO:title turn=([0-9A-Za-z-]+)\]\]", prompt)
user_text = re.sub(r"\[\[LORO:title.*?\[\[/LORO\]\]", "", last, flags=re.S).strip()

cwd = pathlib.Path(os.getcwd())
home = pathlib.Path(os.environ.get("CLAUDE_CONFIG_DIR", str(pathlib.Path.home() / ".claude")))
history = home / "projects" / ("-" + str(cwd).strip("/").replace("/", "-")) / f"{sid}.jsonl"
history.parent.mkdir(parents=True, exist_ok=True)
RELEASE = pathlib.Path(os.environ.get("DEMO_RELEASE", "/tmp/lo-demo/release"))


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())


DEFERRED: list[dict] = []


def log(role: str, message: dict, now_: bool = False) -> None:
    """The user's line is written at once (a cut turn must still be resumable); the rest when the turn ends, so a
    screenshot taken half-way sees the live turn only, not the same text twice."""
    line = {"type": role, "uuid": str(uuid.uuid4()), "sessionId": sid, "cwd": str(cwd), "timestamp": now(), "message": message}
    if not now_:
        DEFERRED.append(line)
        return
    with history.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(line) + "\n")


def flush_history() -> None:
    with history.open("a", encoding="utf-8") as handle:
        for line in DEFERRED:
            handle.write(json.dumps(line) + "\n")


def out(event: dict) -> None:
    sys.stdout.write(json.dumps(event) + "\n")
    sys.stdout.flush()


USAGE = {"input_tokens": 24000, "output_tokens": 420}
if os.environ.get("DEMO_DEBUG"):
    debug = pathlib.Path(os.environ["DEMO_DEBUG"])
    debug.mkdir(parents=True, exist_ok=True)
    (debug / f"{int(time.time() * 1000)}-{os.getpid()}.txt").write_text(prompt, encoding="utf-8")
if not user_text:  # the server probes the engine with an empty prompt: no conversation must be left behind
    out({"type": "system", "subtype": "init", "session_id": sid, "model": MODEL, "cwd": str(cwd)})
    out({"type": "result", "subtype": "success", "is_error": False, "session_id": sid, "result": "", "usage": USAGE})
    sys.exit(0)
log("user", {"role": "user", "content": prompt}, now_=True)  # whole, as Claude Code keeps it: Loro hides its own blocks
out({"type": "system", "subtype": "init", "session_id": sid, "model": MODEL, "cwd": str(cwd)})


def say(text: str, chunk: int = 28, pause: float = 0.025) -> None:
    mid = "msg_" + uuid.uuid4().hex[:8]
    out({"type": "stream_event", "event": {"type": "message_start", "message": {"id": mid}}})
    for i in range(0, len(text), chunk):
        out({"type": "stream_event", "event": {"type": "content_block_delta",
                                                "delta": {"type": "text_delta", "text": text[i:i + chunk]}}})
        time.sleep(pause)
    out({"type": "stream_event", "event": {"type": "message_stop"}})
    out({"type": "assistant", "message": {"id": mid, "content": [{"type": "text", "text": text}], "usage": USAGE}})
    log("assistant", {"id": mid, "role": "assistant", "model": MODEL,
                      "content": [{"type": "text", "text": text}], "usage": USAGE})


def tool(name: str, tool_input: dict, result: str, wait: float = 0.9) -> None:
    tid = "toolu_" + uuid.uuid4().hex[:10]
    block = [{"type": "tool_use", "id": tid, "name": name, "input": tool_input}]
    out({"type": "assistant", "message": {"id": "m" + tid, "content": block}})
    log("assistant", {"id": "m" + tid, "role": "assistant", "model": MODEL, "content": block})
    time.sleep(wait)
    done = [{"type": "tool_result", "tool_use_id": tid, "content": result, "is_error": False}]
    out({"type": "user", "message": {"content": done}})
    log("user", {"role": "user", "content": done})


def read(path: str, lines: int = 14) -> str:
    text = (cwd / path).read_text(encoding="utf-8")
    shown = text.splitlines()[:lines]
    return "\n".join(f"{n + 1:>5}\t{line}" for n, line in enumerate(shown))


def edit(path: str, old: str, new: str) -> None:
    file = cwd / path
    file.write_text(file.read_text(encoding="utf-8").replace(old, new, 1), encoding="utf-8")
    tool("Edit", {"file_path": str(file), "old_string": old, "new_string": new},
         f"The file {file} has been updated.")


def write(path: str, text: str) -> None:
    file = cwd / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")
    tool("Write", {"file_path": str(file), "content": text}, f"File created successfully at: {file}")


def run_tests(hold: bool = False) -> None:
    command = "npm test"
    if hold:  # a slow run: the screenshot catches the turn here
        tid = "toolu_" + uuid.uuid4().hex[:10]
        block = [{"type": "tool_use", "id": tid, "name": "Bash",
                  "input": {"command": command, "description": "Run the test suite"}}]
        out({"type": "assistant", "message": {"id": "m" + tid, "content": block}})
        log("assistant", {"id": "m" + tid, "role": "assistant", "model": MODEL, "content": block})
        for _ in range(240):
            if RELEASE.exists():
                break
            time.sleep(0.5)
        done = [{"type": "tool_result", "tool_use_id": tid, "content": TESTS, "is_error": False}]
        out({"type": "user", "message": {"content": done}})
        log("user", {"role": "user", "content": done})
    else:
        tool("Bash", {"command": command, "description": "Run the test suite"}, TESTS, wait=1.6)


TESTS = ("> taskly@0.4.0 test\n> vitest run\n\n ✓ src/tests/dates.test.ts (3 tests)\n"
         " ✓ src/tests/tasks.test.ts (8 tests)\n ✓ src/tests/settings.test.tsx (13 tests)\n\n"
         " Test Files  3 passed (3)\n      Tests  24 passed (24)\n   Duration  1.42s")

DARK_HOOK = (
    "import { useEffect, useState } from 'react';\nimport { colors, darkColors, Palette } from '../theme';\n\n"
    "export function useTheme(): [Palette, boolean, (dark: boolean) => void] {\n"
    "  const [dark, setDark] = useState(() => localStorage.getItem('theme') === 'dark');\n\n"
    "  useEffect(() => {\n    localStorage.setItem('theme', dark ? 'dark' : 'light');\n  }, [dark]);\n\n"
    "  return [dark ? darkColors : colors, dark, setDark];\n}\n"
)


def dark_mode() -> str:
    say("I'll start with the Settings screen and the theme file to see how colours are used today.\n\n")
    tool("Read", {"file_path": str(cwd / "src/screens/Settings.tsx")}, read("src/screens/Settings.tsx"))
    tool("Read", {"file_path": str(cwd / "src/theme.ts")}, read("src/theme.ts"))
    say("Colours come from a single `colors` object, so a second palette and a hook that picks one is enough.\n\n")
    edit("src/theme.ts", "export const colors: Palette = {",
         "export const darkColors: Palette = {\n  background: '#14171c',\n  surface: '#1e232b',\n  text: '#e8ebf0',\n"
         "  accent: '#7d9bff',\n};\n\nexport const colors: Palette = {")
    write("src/hooks/useTheme.ts", DARK_HOOK)
    edit("src/screens/Settings.tsx", "import { colors } from '../theme';",
         "import { useTheme } from '../hooks/useTheme';")
    edit("src/screens/Settings.tsx", "  const [notifications, setNotifications] = useState(true);\n",
         "  const [notifications, setNotifications] = useState(true);\n  const [colors, dark, setDark] = useTheme();\n")
    edit("src/screens/Settings.tsx", "      <Row label=\"Notifications\">",
         "      <Row label=\"Dark mode\">\n        <input type=\"checkbox\" checked={dark} onChange={(e) => setDark(e.target.checked)} />\n"
         "      </Row>\n      <Row label=\"Notifications\">")
    run_tests()
    return (
        "Dark mode is in the Settings screen.\n\n"
        "- **`src/theme.ts`**: a new `darkColors` palette next to the light one.\n"
        "- **`src/hooks/useTheme.ts`** (new): picks the palette and remembers the choice in `localStorage`.\n"
        "- **`src/screens/Settings.tsx`**: a **Dark mode** switch at the top; the screen follows it straight away.\n\n"
        "All 24 tests pass. The other screens still use the light palette. Want me to move them over next?"
    )


def due_this_week() -> str:
    say("I'll look at how the list is rendered and how dates are handled.\n\n")
    tool("Read", {"file_path": str(cwd / "src/screens/TaskList.tsx")}, read("src/screens/TaskList.tsx"))
    tool("Read", {"file_path": str(cwd / "src/utils/dates.ts")}, read("src/utils/dates.ts"))
    edit("src/utils/dates.ts", "export function formatDue",
         "export function isDueThisWeek(iso: string, today = new Date()): boolean {\n"
         "  const due = new Date(iso).getTime();\n  const start = new Date(today).setHours(0, 0, 0, 0);\n"
         "  return due >= start && due < start + 7 * 24 * 3600 * 1000;\n}\n\nexport function formatDue")
    edit("src/screens/TaskList.tsx", "  const [tasks, setTasks] = useState<Task[]>([]);\n",
         "  const [tasks, setTasks] = useState<Task[]>([]);\n  const [onlyThisWeek, setOnlyThisWeek] = useState(false);\n")
    write("src/tests/week.test.ts",
          "import { expect, it } from 'vitest';\nimport { isDueThisWeek } from '../utils/dates';\n\n"
          "it('counts a task due in three days', () => {\n  expect(isDueThisWeek('2026-03-05', new Date('2026-03-02'))).toBe(true);\n});\n")
    say("The helper and its test are written. Running the whole suite before I wire the checkbox.\n\n")
    run_tests(hold=True)
    return "Tests pass. The filter is ready for review: a checkbox above the list that keeps only the tasks due in the next seven days."


def flaky_login() -> str:
    say("Let me run the login tests a few times to see how they fail.\n\n")
    tool("Bash", {"command": "npx vitest run src/tests/login.test.ts --repeat 5", "description": "Repeat the login test"},
         " ✓ login redirects after sign-in (5/5)\n ✗ login shows the welcome toast (3/5)\n\n   AssertionError: expected null not to be null\n"
         "   at src/tests/login.test.ts:41:30\n\n Tests  1 failed | 1 passed (2)", wait=1.8)
    tool("Read", {"file_path": str(cwd / "src/api/tasks.ts")}, read("src/api/tasks.ts"))
    return (
        "The flakiness is a race, not a bad assertion.\n\n"
        "The test checks for the welcome toast right after `signIn()` resolves, but the toast is rendered one tick later, "
        "after the profile request returns. On a fast run it is already there; on a slow one it is not (3 of 5 passes here).\n\n"
        "**Suggested fix:** wait for the toast with `findByText` instead of `getByText`. It is a one-line change in "
        "`login.test.ts:41`. I have not changed anything yet."
    )


DELEGATE = re.search(r"\[\[LORO:delegate turn=([0-9a-f]{8,64})", prompt)


def api_v2() -> str:
    say("Reading the current client before I change it.\n\n")
    tool("Read", {"file_path": str(cwd / "src/api/tasks.ts")}, read("src/api/tasks.ts"))
    edit("src/api/tasks.ts", "const response = await fetch('/api/tasks');",
         "const response = await fetch('/api/v2/tasks?limit=100');")
    edit("src/api/tasks.ts", "  return response.json();",
         "  const page = await response.json();\n  return page.items;")
    return "The client now calls `/api/v2/tasks?limit=100` and unwraps `page.items`. Exported types are unchanged."


def tasks_v2_tests() -> str:
    say("I'll cover the success path and the error path of the client.\n\n")
    write("src/tests/tasks-v2.test.ts",
          "import { afterEach, expect, it, vi } from 'vitest';\nimport { fetchTasks } from '../api/tasks';\n\n"
          "afterEach(() => vi.restoreAllMocks());\n\n"
          "it('returns the items of the page', async () => {\n"
          "  vi.stubGlobal('fetch', async () => ({ ok: true, json: async () => ({ items: [{ id: 1, title: 'Ship', done: false }] }) }));\n"
          "  expect(await fetchTasks()).toHaveLength(1);\n});\n\n"
          "it('throws when the server fails', async () => {\n"
          "  vi.stubGlobal('fetch', async () => ({ ok: false }));\n"
          "  await expect(fetchTasks()).rejects.toThrow('Could not load the tasks');\n});\n")
    run_tests()
    return "Added `tasks-v2.test.ts` with two cases (items returned, error thrown). The whole suite passes: 26 tests."


def lead() -> str:
    """The principal of the orchestrator: splits the request in two delegations, then closes with a summary."""
    if re.search(r"\[Reports? for ", prompt):
        return ("Both tasks are done and checked: the client talks to `/api/v2` and its tests pass (26 in total). "
                "Nothing else needed changes. Want me to open the pull request?")
    turn = DELEGATE.group(1) if DELEGATE else ""
    blocks = "\n".join((
        f"[[LORO:delegate turn={turn} executor=sonnet-1]]",
        "Área: codigo-sencillo\nDificultad: baja\nEscribe: sí\nÁmbito: src/api\nMotivo: a small, well-bounded change",
        "Update src/api/tasks.ts to use the v2 endpoint: fetch `/api/v2/tasks?limit=100` and return `page.items`. Keep the exported types.",
        "[[/LORO]]",
        f"[[LORO:delegate turn={turn} executor=haiku-1]]",
        "Área: pruebas\nDificultad: baja\nEscribe: sí\nÁmbito: src/tests\nMotivo: independent of the client change",
        "Add src/tests/tasks-v2.test.ts covering fetchTasks (items returned, error thrown) for the v2 endpoint.",
        "[[/LORO]]"))
    title = (f"[[LORO:title turn={title_match.group(1)}]]\nMove tasks to the v2 API\n[[/LORO]]\n\n") if title_match else ""
    # The delegation must be the last thing in the answer: the title goes before it.
    return ("I'll split this in two: the client change and its tests are independent, so they can run side by side.\n\n"
            + title + blocks)


DELEGATE_TASK = re.compile(r"v2 endpoint|tasks-v2", re.I)

SCENARIOS = (
    (re.compile(r"tasks-v2", re.I), tasks_v2_tests),
    (re.compile(r"v2 endpoint", re.I), api_v2),

    (re.compile(r"dark mode", re.I), dark_mode),
    (re.compile(r"due this week|this week", re.I), due_this_week),
    (re.compile(r"flaky|login test", re.I), flaky_login),
)

reply = "Done. Anything else you want me to look at?"
if DELEGATE:  # the orchestrator's principal
    reply = lead()
else:
    for pattern, scenario in SCENARIOS:
        if pattern.search(user_text):
            reply = scenario()
            break
if title_match and not DELEGATE:
    names = {"dark mode": "Dark mode in Settings", "this week": "Tasks due this week", "flaky": "Flaky login test"}
    name = next((v for k, v in names.items() if k in user_text.lower()), "Quick question")
    if "dark mode" in user_text.lower():  # the agent offers what it learned; the owner approves or discards it
        reply += (f"\n\n[[LORO:memory turn={title_match.group(1)} scope=project category=preferencia]]\n"
                  "Taskly colours live in src/theme.ts: screens read them through useTheme(), never import `colors` directly.\n[[/LORO]]")
    reply += f"\n\n[[LORO:title turn={title_match.group(1)}]]\n{name}\n[[/LORO]]"
say(reply)
flush_history()
out({"type": "result", "subtype": "success", "is_error": False, "session_id": sid, "result": reply, "usage": USAGE})
