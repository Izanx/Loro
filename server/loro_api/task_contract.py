"""Executable task contract (block 10): the owner approves what has to be true, not a plan.

Before a chat task starts, Loro proposes acceptance criteria: a short sentence and a command each, which must exit 0
when the criterion holds (the conversation's engine words them read-only and without tools; without it, the checks the
project declares). The owner edits and approves them; that approval is what lets Loro run those commands.

Every finished turn of a conversation with an active contract ends with Loro running the commands itself, in the folder
the turn worked in (its copy when it had one). All green: the contract is met. Something red and rounds left: Loro puts
a visible message in the queue saying which criterion fails and why, and the same conversation goes on. No rounds left:
the contract is failed and the card says which criterion and why. The commands never change after approval.
"""

from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from . import i18n
from .case_bank import scrub
from .json_store import DictFile, StoreUnreadable
from .knowledge_context import CONTEXT_CLOSE, CONTEXT_OPEN

MAX_CRITERIA = 6
MAX_ROUNDS = 3  # turns checked: the first and up to two fixes asked by Loro
TEXT_LIMIT = 200
COMMAND_LIMIT = 500
CHECK_SECONDS = 300  # each command
OUTPUT_KEEP = 1500  # characters of the end of a command's output kept for the card and the fix request
MAX_KEPT = 200  # contracts kept; the oldest finished ones go first

ACTIVE, MET, FAILED, CANCELLED = "active", "met", "failed", "cancelled"


def _line(value: object, limit: int) -> str:
    text = " ".join(str(value or "").split())
    return text[:limit]


def criteria(raw: object) -> list[dict[str, str]]:
    """The criteria as sent by a client or a model, checked: 1 to MAX_CRITERIA, each with a text and a command."""
    if not isinstance(raw, list):
        raise ValueError("The contract needs a list of criteria.")
    found: list[dict[str, str]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        text, command = _line(item.get("text"), TEXT_LIMIT), str(item.get("command") or "").strip()
        if not text or not command:
            continue
        if "\n" in command or len(command) > COMMAND_LIMIT:
            raise ValueError("Each command is one line of at most 500 characters.")
        found.append({"id": uuid.uuid4().hex[:8], "text": text, "command": command})
    if not found:
        raise ValueError("The contract needs at least one criterion with a text and a command.")
    if len(found) > MAX_CRITERIA:
        raise ValueError("A contract has at most 6 criteria.")
    return found


def from_project(declared: list[dict[str, str]]) -> list[dict[str, str]]:
    """Without a model: the checks the project declares (tests, lint, build), one criterion each."""
    out = []
    for check in declared[:MAX_CRITERIA]:
        if check.get("command"):
            out.append({"text": i18n.t("«{}» passes", check.get("name") or check["command"]), "command": check["command"]})
    return out


def draft_prompt(request: str, declared: list[dict[str, str]], data: str) -> str:
    """What the engine is asked: criteria for the request, as JSON; `data` is the request between data markers."""
    known = "\n".join(f"- {c.get('name')}: {c.get('command')}" for c in declared) or i18n.t("(none)")
    return (
        i18n.t(
            "Turn the user's request below into at most {} acceptance criteria that a program can check. Each one is "
            "a short sentence and ONE shell command, run from the project folder, that exits 0 only when the "
            "criterion holds (a test, a build, a grep). Prefer the project's own checks; a test the task must add "
            "may be named by its file. Answer ONLY with a JSON list of objects with the keys \"text\" and \"command\", "
            "with the texts in {}. The project's own checks:",
            MAX_CRITERIA, i18n.tr("Spanish", "English"),
        )
        + f"\n{known}\n\n{data}"
    )


def parse_draft(reply: str) -> list[dict[str, str]]:
    """The criteria in the engine's answer, or [] when it did not answer with a usable JSON list."""
    start, end = reply.find("["), reply.rfind("]")
    if start < 0 or end <= start:
        return []
    try:
        found = criteria(json.loads(reply[start:end + 1]))
    except (ValueError, TypeError):
        return []
    return [{"text": c["text"], "command": c["command"]} for c in found]


def brief(contract: dict[str, Any]) -> str:
    """What the agent is told on every turn of a conversation with an active contract (hidden from the owner, like Loro's
    other context: the conversation's title and the message shown are still the owner's words)."""
    lines = "\n".join(f"- {c['text']}: `{c['command']}`" for c in contract["criteria"])
    return f"{CONTEXT_OPEN}\n" + i18n.t(
        "ACCEPTANCE CONTRACT approved by the user. The task is done when every one of these commands exits 0; Loro "
        "runs them itself after your answer, in this folder:\n{}\nDo not change these commands, and do not weaken, "
        "skip or delete tests so they pass. If one of them cannot pass, say which one and why.",
        lines,
    ) + f"\n{CONTEXT_CLOSE}\n\n"


def fix_request(contract: dict[str, Any], results: list[dict[str, Any]]) -> str:
    """The message Loro queues when something is red and rounds are left (the owner sees it as it is)."""
    failing = [r for r in results if not r["ok"]]
    parts = [i18n.t("Loro · contract, round {} of {}: these criteria do not hold yet.",
                    int(contract["round"]) + 1, MAX_ROUNDS)]
    for result in failing:
        parts.append(i18n.t("- {} (`{}` ended with code {}):", result["text"], result["command"], result["code"]))
        if result["output"].strip():  # a command that says nothing (`test -f`) gets no empty block
            parts.append("```\n" + result["output"][-600:] + "\n```")
    parts.append(i18n.t("Fix the cause without changing the criteria or weakening the tests."))
    return "\n".join(parts)


def labelled(entry: dict[str, Any]) -> dict[str, Any]:
    """The contract result of one turn as clients show it, in the language of the request."""
    results = list(entry.get("results") or [])
    passed = sum(1 for r in results if r.get("ok"))
    status = str(entry.get("status") or ACTIVE)
    rounds = int(entry.get("round") or 0)
    if status == MET:
        line = i18n.t("Met: every criterion passes.")
    elif status == FAILED:
        first: dict[str, Any] = next((r for r in results if not r.get("ok")), {})
        line = i18n.t("Not met after {} rounds: «{}» still fails.", rounds, first.get("text") or "")
    elif status == CANCELLED:
        line = i18n.t("You removed the contract.")
    else:
        line = i18n.t("Loro asked for a fix (round {} of {}).", rounds + 1, MAX_ROUNDS)
    return {
        "status": status, "round": rounds, "max_rounds": MAX_ROUNDS, "passed": passed, "total": len(results),
        "heading": i18n.t("Contract · {} of {} met", passed, len(results)), "line": line,
        "results": [{"text": r.get("text", ""), "command": r.get("command", ""), "ok": bool(r.get("ok")),
                     "code": int(r.get("code") or 0), "output": "" if r.get("ok") else str(r.get("output") or "")}
                    for r in results],
    }


async def check(contract: dict[str, Any], folder: str) -> list[dict[str, Any]]:
    """Run every command of the contract, one after another, in `folder`."""
    from .commands import _run_shell_action  # heavy imports: only when a contract is checked

    results = []
    for item in contract["criteria"]:
        code, output = await _run_shell_action(folder, item["command"], CHECK_SECONDS,
                                           held_as=str(contract.get("engine") or "claude"))
        results.append({"id": item["id"], "text": item["text"], "command": item["command"], "ok": code == 0,
                        "code": code, "output": scrub(output)[-OUTPUT_KEEP:]})
    return results


def _same_folder(first: str, second: str) -> bool:
    try:
        return Path(first).expanduser().resolve() == Path(second).expanduser().resolve()
    except OSError:
        return first == second


class ContractStore:
    """`<data_dir>/contracts.json`: every contract by id."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._file = DictFile(path)
        self._lock = threading.Lock()

    def _load(self) -> dict[str, dict[str, Any]]:
        return self._file.load()

    def _save(self, data: dict[str, dict[str, Any]]) -> None:
        if len(data) > MAX_KEPT:
            finished = sorted((c for c in data.values() if c.get("status") != ACTIVE), key=lambda c: c.get("created_at", ""))
            for old in finished[: len(data) - MAX_KEPT]:
                data.pop(str(old.get("id")), None)
        if not self._file.save(data, indent=1):
            raise StoreUnreadable(f"{self.path.name} could not be read; nothing was saved so as not to lose the contracts")

    def create(self, raw_criteria: object, engine: str, workdir: str, conversation_id: str) -> dict[str, Any]:
        contract: dict[str, Any] = {
            "id": uuid.uuid4().hex, "criteria": criteria(raw_criteria), "engine": engine, "workdir": workdir,
            "conversation_id": conversation_id, "status": ACTIVE, "round": 0, "results": [],
            "created_at": datetime.now().isoformat(timespec="seconds"),
        }
        with self._lock:
            data = self._load()
            if conversation_id:  # one active contract per conversation: a new one replaces the old
                for other in data.values():
                    if other.get("conversation_id") == conversation_id and other.get("status") == ACTIVE:
                        other["status"] = CANCELLED
            data[str(contract["id"])] = contract
            self._save(data)
        return contract

    def get(self, contract_id: str) -> dict[str, Any] | None:
        with self._lock:
            return self._load().get(contract_id)

    def of_conversation(self, conversation_id: str) -> dict[str, Any] | None:
        """The newest contract of the conversation, whatever its state."""
        if not conversation_id:
            return None
        with self._lock:
            found = [c for c in self._load().values() if c.get("conversation_id") == conversation_id]
        return max(found, key=lambda c: c.get("created_at", ""), default=None)

    def for_turn(self, contract_id: str, conversation_id: str | None, workdir: str = "") -> dict[str, Any] | None:
        """The active contract a turn works under: the one it was sent with, or its conversation's. One sent with
        the message must be of this folder and, when both are known, of this conversation: a contract left
        pending by a client never follows a message to another project (REV10-M1)."""
        if not contract_id:
            contract = self.of_conversation(conversation_id or "")
            return contract if contract and contract.get("status") == ACTIVE else None
        contract = self.get(contract_id)
        if not contract or contract.get("status") != ACTIVE:
            return None
        bound = str(contract.get("conversation_id") or "")
        if bound and conversation_id and bound != conversation_id:
            return None
        if workdir and contract.get("workdir") and not _same_folder(str(contract["workdir"]), workdir):
            return None
        return contract

    def bind(self, contract_id: str, conversation_id: str) -> None:
        """A contract sent with the first message of a new conversation learns the conversation's id."""
        with self._lock:
            data = self._load()
            if contract_id in data and not data[contract_id].get("conversation_id"):
                data[contract_id]["conversation_id"] = conversation_id
                self._save(data)

    def record(self, contract_id: str, results: list[dict[str, Any]]) -> dict[str, Any] | None:
        """One checked turn: met when all pass, failed when no rounds are left, else still active."""
        with self._lock:
            data = self._load()
            contract = data.get(contract_id)
            if contract is None or contract.get("status") != ACTIVE:
                return None
            contract["round"] = int(contract.get("round") or 0) + 1
            contract["results"] = results
            if all(r["ok"] for r in results):
                contract["status"] = MET
            elif contract["round"] >= MAX_ROUNDS:
                contract["status"] = FAILED
            self._save(data)
            return dict(contract)

    def cancel(self, contract_id: str) -> dict[str, Any] | None:
        with self._lock:
            data = self._load()
            contract = data.get(contract_id)
            if contract is None:
                return None
            if contract.get("status") == ACTIVE:
                contract["status"] = CANCELLED
                self._save(data)
            return dict(contract)
