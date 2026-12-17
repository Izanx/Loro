#!/usr/bin/env python3
"""Fills the demo server (demo_server.py) with the conversations and memories of the README screenshots.

    seed.py [PORT]     the slow conversation is left running at its test run; `touch /tmp/lo-demo/release` finishes it
"""

from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

PORT = 8799
BASE = f"http://127.0.0.1:{PORT}"
TOKEN = "demo-token-0123456789abcdef"
PROJECT = "/Users/Shared/projects/taskly"


def call(path: str, body: dict | None = None, method: str | None = None) -> dict:
    request = urllib.request.Request(
        BASE + path, data=json.dumps(body).encode() if body is not None else None, method=method,
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=300) as response:
        return json.loads(response.read() or b"{}")


def conversation(prompt: str, wait: bool = True) -> str:
    """Starts a new conversation with the scripted Claude and, if asked, reads its turn to the end."""
    call("/session", {"engine": "claude", "new_session": True, "workdir": PROJECT})
    request = urllib.request.Request(
        BASE + "/chat/stream", data=json.dumps({"prompt": prompt, "engine": "claude", "workdir": PROJECT}).encode(),
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"})
    response = urllib.request.urlopen(request, timeout=300)
    conversation_id = ""
    for raw in response:
        line = raw.decode().strip()
        if line.startswith("data:"):
            event = json.loads(line[5:])
            conversation_id = event.get("conversation_id") or conversation_id
            if not wait and event.get("type") == "status":  # the turn is under way: leave it running
                return conversation_id
    return conversation_id


TEAM = {
    "name": "Demo team", "activate": True,
    "profile": {
        "principal": {"engine": "claude", "model": "opus"},
        "executors": [{"id": "sonnet-1", "engine": "claude", "model": "sonnet", "role": "all"},
                      {"id": "haiku-1", "engine": "claude", "model": "haiku", "role": "simple"}],
        "max_parallel": 2, "background": False, "route_by_skill": False,
    },
}


def orchestration(prompt: str) -> str:
    """One orchestrated request: the principal splits it in two and two executors work at once."""
    call("/orchestrator/profiles", TEAM)
    request = urllib.request.Request(
        BASE + "/orchestrations/stream", data=json.dumps({"prompt": prompt, "workdir": PROJECT}).encode(),
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"})
    orchestration_id = ""
    for raw in urllib.request.urlopen(request, timeout=300):
        line = raw.decode().strip()
        if line.startswith("data:"):
            orchestration_id = json.loads(line[5:]).get("orchestration_id") or orchestration_id
    return orchestration_id


MEMORIES = [
    ("project", "preferencia", "Tests", "Run the tests with `npm test` (vitest). The whole suite takes about two seconds."),
    ("project", "entorno", "Dates", "Dates are shown in English, weekday first. Use `formatDue` in src/utils/dates.ts, never `toLocaleString` directly."),
    ("project", "decision", "No new dependencies", "Taskly has only React as a runtime dependency on purpose: do not add UI libraries."),
    ("general", "preferencia", "Commit style", "Commit messages in the imperative: «Add dark mode», not «Added dark mode»."),
]

def start_week() -> None:
    """The slow conversation, left running at its test run (screenshot 03)."""
    ids = json.loads(Path("/tmp/lo-demo/ids.json").read_text())
    ids["week"] = conversation("Show only the tasks due this week", wait=False)
    Path("/tmp/lo-demo/ids.json").write_text(json.dumps(ids), encoding="utf-8")
    print(ids)


if __name__ == "__main__" and "week" in sys.argv[1:]:
    start_week()
    sys.exit(0)

if __name__ == "__main__":
    ids = {"dark": conversation("Add dark mode to the Settings screen"),
           "flaky": conversation("The login test is flaky, can you find out why?")}
    for scope, category, title, text in MEMORIES:
        call("/knowledge/memories", {"text": text, "scope": scope, "category": category, "title": title, "force": True})
    print("memories added")
    ids["team"] = orchestration("Move the task list to the new /v2 API and cover it with tests")
    Path("/tmp/lo-demo/ids.json").write_text(json.dumps(ids), encoding="utf-8")
    print(ids)
