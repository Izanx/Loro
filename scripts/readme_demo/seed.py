#!/usr/bin/env python3
"""Fills the demo server (demo_server.py) with the conversations and memories of the README screenshots.

    seed.py [PORT]     the slow conversation is left running at its test run; `touch /tmp/lo-demo/release` finishes it
"""

from __future__ import annotations

import json
import sys
import urllib.request
from datetime import datetime, timedelta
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


def team() -> None:
    """The posts of «Bots» (screenshot 13): four templates, switched on, on the demo project."""
    for template in call("/team/templates")["templates"]:
        if template["template"] not in ("secretary", "quality", "translations", "security"):
            continue
        fields = {key: template[key] for key in template if key not in ("id", "template", "description")}
        call("/schedules", {**fields, "template": template["template"], "description": template["description"],
                            "project": PROJECT, "engine": "claude", "enabled": True})
    print("posts added")


DATA = Path("/tmp/lo-demo/data")
# What each post did lately (screenshot 13): hours ago, outcome, files, summary, minutes, tokens. Oldest first, as kept.
STORY = {
    "secretary": ("Yesterday: 6 commits on main. The quality guardian fixed an unused import by itself; the translations "
                  "post waits for you with 3 strings. Claude is at 41 % of its week. Nothing broken.",
                  [(50, "reported", 0, "Quiet day: 2 commits, nothing to do.", 0.8, 9100),
                   (26, "reported", 0, "4 commits; the login test failed once and passed again.", 1.1, 12400),
                   (2, "reported", 0, "6 commits on main, nothing broken.", 1.2, 18400)]),
    "quality": ("Looked at the last commit: the tests of what changed pass and lint is clean. Removed an unused import "
                "in src/api/tasks.ts (applied by itself, inside its zone).",
                [(30, "failed", 0, "The test run did not finish in time.", 15.0, 31000),
                 (20, "reported", 0, "Commit a1c9: all checks pass.", 2.1, 15200),
                 (1, "applied_alone", 1, "Removed an unused import.", 3.4, 52000)]),
    "translations": ("3 texts of the new due-date filter have no Spanish yet. I prepared them: look at the change and apply it.",
                     [(3, "waiting", 2, "3 texts to translate.", 2.0, 21000)]),
    "security": ("", []),
}


def team_story() -> None:
    """Gives the posts a past: their last report and their last runs, written where the server keeps them."""
    tasks = json.loads((DATA / "schedules.json").read_text(encoding="utf-8"))
    now = datetime.now()
    at = lambda hours: (now - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M")  # noqa: E731
    history = {}
    for task in tasks:
        report, runs = STORY.get(task.get("template", ""), ("", []))
        if task.get("template") == "security":
            task["enabled"] = False
        if report:
            task["last_report"] = {"at": at(runs[-1][0]), "text": report}
            task["last_run"], task["last_status"] = at(runs[-1][0]), "reported"
        if runs:
            history[task["id"]] = {"experience": [{"at": at(h), "model": "", "outcome": o, "copy": "", "conversation": "", "files": f,
                                                   "zones": [], "verified": False, "summary": s, "reason": "", "minutes": m, "tokens": t}
                                                  for h, o, f, s, m, t in runs],
                                   "models": {"": {"runs": len(runs), "applied": 0, "discarded": 0, "failed": 0, "verified": 0,
                                                   "minutes": sum(r[4] for r in runs), "tokens": sum(r[5] for r in runs)}},
                                   "autonomy": [], "streaks": {}}
    (DATA / "schedules.json").write_text(json.dumps(tasks, ensure_ascii=False, indent=1), encoding="utf-8")
    (DATA / "team-history.json").write_text(json.dumps(history, ensure_ascii=False), encoding="utf-8")
    print("team story written")


if __name__ == "__main__" and "team" in sys.argv[1:]:
    team()
    team_story()
    sys.exit(0)

if __name__ == "__main__" and "week" in sys.argv[1:]:
    start_week()
    sys.exit(0)

if __name__ == "__main__":
    ids = {"dark": conversation("Add dark mode to the Settings screen"),
           "flaky": conversation("The login test is flaky, can you find out why?")}
    for scope, category, title, text in MEMORIES:
        call("/knowledge/memories", {"text": text, "scope": scope, "category": category, "title": title, "force": True})
    print("memories added")
    team()
    team_story()
    ids["team"] = orchestration("Move the task list to the new /v2 API and cover it with tests")
    Path("/tmp/lo-demo/ids.json").write_text(json.dumps(ids), encoding="utf-8")
    print(ids)
