"""CAP-13: the team talks, but only for what matters.

While its executors work, an orchestration has a team board and a way to ask:

- **Board notes**: short notes that affect the others («I changed this signature», «do not touch this file»).
  Read when wanted (`loro_team_inbox`), nobody stops for them.
- **Questions to the principal**: an executor asks only for a blocking decision (leaving its scope, choosing
  between two designs that matter, something destructive or hard to undo, an ambiguous task or one that
  contradicts the code) and keeps working on another part. Loro asks the principal's engine in a short,
  separate, read-only consultation (its quota is logged apart, role «consult»). The principal answers briefly or,
  only when it cannot decide (irreversible, much more quota than planned, a product decision), hands the
  question to the owner as a card in «Waiting for you».
- **Messages from the principal** to a running executor: written into its engine when the engine hears while it
  works (Claude Code); otherwise they wait in its inbox.
- **Decisions taken without an answer**: after `ANSWER_WAIT_SECONDS` without one, the executor picks the most
  prudent option, the easiest to undo, and records it (question, choice, files and lines). They go at the top of
  its report for the principal, who reviews them against the code and closes them; until then the live view shows
  them as «pending review».

Everything is kept as orchestration messages with the role `team` (append only; states are folded from them),
so it survives a restart and shows in the delegation's conversation, the live view and the exported report.
The limits below were agreed with the owner on 2026-12-10 (they can be tuned with use).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from . import i18n

logger = logging.getLogger("loro-api")

TEAM_ROLE = "team"

# ----- limits agreed with the owner (2026-12-10) -----
MAX_QUESTIONS_PER_TASK = 5  # an executor asks the principal at most this often per task
MAX_PRINCIPAL_WRITES_PER_TASK = 5  # answers plus messages from the principal to one task (raised from 2 by the owner)
MAX_NOTES_PER_TASK = 5  # board notes of one executor per task
QUESTION_CHARS = 500
ANSWER_CHARS = 300  # answers, messages and notes
NOTE_CHARS = 300
ANSWER_WAIT_SECONDS = 180  # without an answer by then, the executor picks the most prudent option
OWNER_WAIT_SECONDS = 600  # an owner card unanswered by then: that part stops and stays in «Waiting for you»
MAX_OWNER_CARDS_PER_TASK = 1
MAX_MESSAGES_PER_ROUND = 20  # then the board closes for that round and each decides alone

# ----- kept as they were (decided by the owner on 2026-12-11) -----
MAX_OPTIONS = 4  # options an executor may give with a question
OPTION_CHARS = 120
BOARD_NOTES_IN_PROMPT = 10  # earlier board notes of the request an executor gets when it starts
MAX_DECISION_FILES = 10  # «file:lines» entries a recorded decision keeps

WHY_CODES = ("scope", "design", "destructive", "ambiguous")
COUNTED = {"note", "question", "answer", "message", "owner_question"}  # what spends the round's messages
_TASK_ID = re.compile(r"[0-9a-f]{6,32}")
_ENTRY_ID = re.compile(r"[qd][0-9a-f]{10}")
_FILE_REF = re.compile(r"[^\s:]{1,300}(?::\d{1,7}(?:-\d{1,7})?)?")

Inject = Callable[[str], Awaitable[bool]]
Consult = Callable[[str, str, str], Awaitable[str]]  # (orchestration id, task id, prompt) -> the principal's text


class TalkError(Exception):
    """Shown to the agent as a failed tool call."""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _new_id(prefix: str) -> str:
    return prefix + uuid.uuid4().hex[:10]


def _one_line(text: Any) -> str:
    return " ".join(str(text or "").split())


def valid_task_id(value: str) -> bool:
    return bool(_TASK_ID.fullmatch(value))


def valid_entry_id(value: str) -> bool:
    return bool(_ENTRY_ID.fullmatch(value))


def _limited(text: Any, limit: int, empty: str) -> str:
    """The text on one line; a too long one is refused, so the agent writes it shorter instead of being cut."""
    clean = _one_line(text)
    if not clean:
        raise TalkError(empty)
    if len(clean) > limit:
        raise TalkError(i18n.t("Too long ({} characters): keep it under {}.", len(clean), limit))
    return clean


def _clip(text: Any, limit: int) -> str:
    clean = _one_line(text)
    return clean if len(clean) <= limit else clean[:limit - 1].rstrip() + "…"


# ----- folding the stored entries -----


@dataclass
class TeamState:
    """What the `team` messages of one orchestration add up to."""

    entries: list[dict[str, Any]] = field(default_factory=list)  # {id, kind, text, at, meta}
    questions: dict[str, dict[str, Any]] = field(default_factory=dict)
    decisions: dict[str, dict[str, Any]] = field(default_factory=dict)
    per_task: dict[str, dict[str, int]] = field(default_factory=dict)
    per_round: dict[int, int] = field(default_factory=dict)
    closed_rounds: set[int] = field(default_factory=set)

    def task(self, did: str) -> dict[str, int]:
        return self.per_task.setdefault(did, {"questions": 0, "writes": 0, "notes": 0, "owner_cards": 0})


def fold(messages: list[dict[str, Any]]) -> TeamState:
    """The questions (with their state), decisions, counters per task and per round of these messages."""
    state = TeamState()
    for m in messages:
        if m.get("role") != TEAM_ROLE:
            continue
        meta = dict(m.get("meta") or {})
        kind = str(meta.get("kind") or "")
        text = str(m.get("text") or "")
        entry: dict[str, Any] = {"id": str(meta.get("id") or ""), "kind": kind, "text": text, "at": m.get("created_at"),
                 "seq": m.get("seq"), "meta": meta}
        state.entries.append(entry)
        did = str(meta.get("delegation_id") or "")
        round_no = int(meta.get("round") or 0)
        if kind in COUNTED:
            state.per_round[round_no] = state.per_round.get(round_no, 0) + 1
        qid = str(meta.get("question_id") or "")
        question = state.questions.get(qid)
        if kind == "note":
            state.task(did)["notes"] += 1
        elif kind == "question":
            state.task(did)["questions"] += 1
            state.questions[entry["id"]] = {
                "id": entry["id"], "delegation_id": did, "executor_id": str(meta.get("executor_id") or ""),
                "round": round_no, "text": text, "options": list(meta.get("options") or []),
                "why": str(meta.get("why") or ""), "at": entry["at"], "status": "open", "answer": "",
                "answered_by": "", "owner_question": "", "owner_options": [], "stopped": False, "decision_id": "",
            }
        elif kind == "message":
            state.task(did)["writes"] += 1
        elif kind == "answer" and question is not None:
            by = str(meta.get("by") or "principal")
            if by == "principal":
                state.task(question["delegation_id"])["writes"] += 1
            question.update(status="answered", answer=text, answered_by=by, answered_at=entry["at"])
        elif kind == "owner_question" and question is not None:
            state.task(question["delegation_id"])["owner_cards"] += 1
            question.update(status="with_owner", owner_question=text, owner_options=list(meta.get("options") or []),
                            asked_owner_at=entry["at"])
        elif kind == "owner_timeout" and question is not None:
            question["stopped"] = True
        elif kind == "owner_dismissed" and question is not None:
            question.update(status="dismissed")
        elif kind == "timeout" and question is not None and question["status"] == "open":
            question["status"] = "timed_out"
        elif kind == "decision":
            state.decisions[entry["id"]] = {
                "id": entry["id"], "question_id": qid, "delegation_id": did,
                "executor_id": str(meta.get("executor_id") or ""), "question": str(meta.get("question") or ""),
                "chosen": text, "files": list(meta.get("files") or []), "at": entry["at"], "status": "pending_review",
                "note": "", "stated": bool(meta.get("stated", True)),
            }
            if question is not None:
                question["decision_id"] = entry["id"]
        elif kind == "decision_closed":
            decision = state.decisions.get(str(meta.get("decision_id") or ""))
            if decision is not None:
                decision.update(status="closed", note=text, closed_at=entry["at"])
        elif kind == "board_closed":
            state.closed_rounds.add(round_no)
    return state


# ----- what the principal reads and writes in a consultation -----

ANSWER_MARK = "ANSWER:"
OWNER_MARK = "OWNER:"
_ANSWER_RE = re.compile(r"^\s*(?:ANSWER|RESPUESTA)\s*:\s*(.+)$", re.IGNORECASE | re.MULTILINE)
_OWNER_RE = re.compile(r"^\s*(?:OWNER|DUEÑO|DUENO)\s*:\s*(.+)$", re.IGNORECASE | re.MULTILINE)


def parse_consult(text: str) -> tuple[str, str, list[str]]:
    """What the principal said: ("answer", text, []), ("owner", question, options) or ("none", "", [])."""
    owner = _OWNER_RE.search(text or "")
    if owner:
        question, _, rest = owner.group(1).partition("||")
        options = [_clip(o, OPTION_CHARS) for o in rest.split("|") if _one_line(o)][:MAX_OPTIONS]
        if _one_line(question):
            return "owner", _clip(question, QUESTION_CHARS), options
    answer = _ANSWER_RE.search(text or "")
    if answer and _one_line(answer.group(1)):
        return "answer", _clip(answer.group(1), ANSWER_CHARS), []
    return "none", "", []


def consult_prompt(*, request: str, instruction: str, executor: str, question: dict[str, Any],
                   history: list[str], notes: list[str], owner_card_left: bool) -> str:
    """The principal's consultation: self-contained, it does not see the principal's conversation."""
    options = "\n".join(f"- {o}" for o in question.get("options") or []) or "—"
    owner = (i18n.t("Only if you cannot decide it yourself (something irreversible, much more quota than planned, or a "
                    "product decision for the owner), write instead one line «{} question || option 1 | option 2» and "
                    "the owner gets it as a card.", OWNER_MARK) if owner_card_left else
             i18n.t("This task already used its card for the owner: decide yourself."))
    return i18n.t(
        "You are the principal agent of a Loro team. While it works, the executor {} asks you a question it needs "
        "to go on (it keeps working on another part meanwhile). Answer briefly; you may read files, but change "
        "nothing.\n\nThe user asked:\n{}\n\nThe task you gave it:\n{}\n\nEarlier questions and answers of this "
        "task:\n{}\n\nTeam board:\n{}\n\nIts question ({}):\n{}\nOptions it sees:\n{}\n\nReply with one line «{} "
        "your answer» (under {} characters). {}",
        executor or "—", request[:1500] or "—", instruction[:3000] or "—", "\n".join(history) or "—",
        "\n".join(notes) or "—", question.get("why") or "—", question.get("text") or "", options, ANSWER_MARK,
        ANSWER_CHARS, owner)


# ----- the service -----


@dataclass
class _Member:
    """A task of the orchestration that is working now and can hear the team."""

    oid: str
    did: str
    executor_id: str
    round_no: int
    inject: Inject | None = None
    seen: set[str] = field(default_factory=set)


class TeamTalk:
    """The team's board and questions of every orchestration (see the module docstring).

    `store` is the OrchestrationStore. `announce` tells the clients (the live view reads again); `push` puts an
    event into the orchestration's turn in the foreground (a short line in its chat), if there is one;
    `owner_changed` refreshes «Waiting for you». `consult` runs the principal's consultation; the waits can be
    shortened for tests."""

    def __init__(self, store: Any, *, announce: Callable[[dict[str, Any]], None] | None = None,
                 answer_wait: float = ANSWER_WAIT_SECONDS, owner_wait: float = OWNER_WAIT_SECONDS) -> None:
        self.store = store
        self.announce = announce
        self.push: Callable[[str, dict[str, Any]], Awaitable[None]] | None = None
        self.owner_changed: Callable[[], None] | None = None
        self.consult: Consult | None = None
        self.answer_wait = answer_wait
        self.owner_wait = owner_wait
        self._members: dict[tuple[str, str], _Member] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}  # question id -> its handling
        self._locks: dict[str, asyncio.Lock] = {}  # one consultation at a time per orchestration
        self._write = asyncio.Lock()  # counting and writing an entry is one step

    # ----- reading -----

    async def _messages(self, oid: str) -> list[dict[str, Any]]:
        return list(await asyncio.to_thread(self.store.messages, oid))

    async def state(self, oid: str) -> TeamState:
        # `fold` only reads the team's own lines: the reports and the answers are not loaded for it (ORC-17).
        return fold(list(await asyncio.to_thread(self.store.messages, oid, TEAM_ROLE)))

    def member(self, oid: str, did: str) -> _Member | None:
        return self._members.get((oid, did))

    def running(self, oid: str) -> list[str]:
        return [did for (o, did) in self._members if o == oid]

    # ----- joining and leaving -----

    async def join(self, oid: str, did: str, executor_id: str, round_no: int, inject: Inject | None = None) -> str:
        """A task starts: it can hear the team. Returns what it must know (rules and the earlier board notes)."""
        member = _Member(oid, did, executor_id, round_no, inject)
        state = await self.state(oid)
        member.seen.update(e["id"] for e in state.entries)
        self._members[(oid, did)] = member
        notes = [f"- {e['meta'].get('executor_id') or '?'}: {e['text']}" for e in state.entries
                 if e["kind"] == "note" and e["meta"].get("delegation_id") != did][-BOARD_NOTES_IN_PROMPT:]
        return executor_rules(notes, hears=inject is not None)

    async def leave(self, oid: str, did: str) -> str:
        """The task ended (or failed): it hears nothing more. Questions it never resolved are recorded as decisions
        taken without an answer. Returns the block that goes at the top of its report for the principal ("" if
        there is nothing to review). An owner card stays in «Waiting for you»."""
        if self._members.pop((oid, did), None) is None:
            return ""
        state = await self.state(oid)
        for qid, task in list(self._tasks.items()):
            asked = state.questions.get(qid)
            if asked is not None and asked["delegation_id"] == did and asked["status"] != "with_owner":
                task.cancel()
                self._tasks.pop(qid, None)
        for question in state.questions.values():
            if question["delegation_id"] != did or question["decision_id"]:
                continue
            if question["status"] in ("open", "timed_out"):
                await self._add(oid, "decision", "", delegation_id=did, executor_id=question["executor_id"],
                                round=question["round"], question_id=question["id"], question=question["text"],
                                files=[], stated=False, quiet=True)
        return report_header(await self.state(oid), did)

    # ----- writing -----

    async def _add(self, oid: str, kind: str, text: str, *, quiet: bool = False, **meta: Any) -> dict[str, Any]:
        entry_id = str(meta.pop("id", "") or _new_id("d" if kind == "decision" else "q" if kind == "question" else "e"))
        full = {"kind": kind, "id": entry_id, **meta}
        await asyncio.to_thread(self.store.add_message, oid, TEAM_ROLE, text, full)
        event = {"type": "team_message", "orchestration_id": oid, "kind": kind, "text": text,
                 **{k: v for k, v in full.items() if k in ("id", "delegation_id", "executor_id", "question_id",
                                                             "decision_id", "by", "options", "to_owner", "files",
                                                             "question", "delivered")}}
        if self.push is not None and not quiet:
            try:
                await self.push(oid, event)
            except Exception:  # a chat line never breaks the team
                logger.exception("Could not show a team message in the chat")
        if self.announce is not None:
            self.announce({"type": "orchestration_live", "orchestration_id": oid})
        return full

    async def _spend(self, oid: str, round_no: int, state: TeamState) -> None:
        """One more message of the round, or the board closes (TalkError) when the round used them all."""
        if round_no in state.closed_rounds:
            raise TalkError(board_closed_text())
        if state.per_round.get(round_no, 0) >= MAX_MESSAGES_PER_ROUND:
            await self._add(oid, "board_closed", "", round=round_no)
            for question in list(state.questions.values()):  # nobody will answer now: each decides alone
                if question["round"] != round_no or question["status"] != "open" or question["decision_id"]:
                    continue
                task = self._tasks.pop(question["id"], None)
                if task is not None and task is not asyncio.current_task():
                    task.cancel()
                await self._timed_out(oid, question, closed=True)
            raise TalkError(board_closed_text())

    def _member_of(self, oid: str, did: str) -> _Member:
        member = self._members.get((oid, did))
        if member is None:
            raise TalkError(i18n.t("That task is not working now."))
        return member

    async def note(self, oid: str, did: str, text: str) -> str:
        """A board note from the executor working on `did`."""
        member = self._member_of(oid, did)
        clean = _limited(text, NOTE_CHARS, i18n.t("Write the note."))
        async with self._write:
            state = await self.state(oid)
            if state.task(did)["notes"] >= MAX_NOTES_PER_TASK:
                raise TalkError(i18n.t("You already left {} notes on the board for this task: put the rest in your "
                                       "report.", MAX_NOTES_PER_TASK))
            await self._spend(oid, member.round_no, state)
            await self._add(oid, "note", clean, delegation_id=did, executor_id=member.executor_id, round=member.round_no)
        return i18n.t("Note left on the team board.")

    async def ask(self, oid: str, did: str, question: str, options: Any = None, why: str = "") -> str:
        """A question to the principal; it is answered in the background while the executor goes on."""
        member = self._member_of(oid, did)
        if why not in WHY_CODES:
            raise TalkError(i18n.t("Ask only for a blocking decision: say why with one of {}. Decide the rest yourself "
                                   "and note it in your report.", ", ".join(WHY_CODES)))
        clean = _limited(question, QUESTION_CHARS, i18n.t("Write the question."))
        given = [_clip(o, OPTION_CHARS) for o in (options if isinstance(options, list) else []) if _one_line(o)]
        if len(given) > MAX_OPTIONS:
            raise TalkError(i18n.t("Give at most {} options.", MAX_OPTIONS))
        async with self._write:
            state = await self.state(oid)
            if state.task(did)["questions"] >= MAX_QUESTIONS_PER_TASK:
                raise TalkError(i18n.t("You already asked {} questions in this task: decide yourself, choosing the most "
                                       "prudent option, and note it in your report.", MAX_QUESTIONS_PER_TASK))
            await self._spend(oid, member.round_no, state)
            entry = await self._add(oid, "question", clean, delegation_id=did, executor_id=member.executor_id,
                                    round=member.round_no, options=given, why=why)
        qid = entry["id"]
        self._tasks[qid] = asyncio.create_task(self._handle(oid, qid))
        minutes = max(1, round(self.answer_wait / 60))
        return i18n.t("Question {} sent to the principal. Do not wait: go on with another part. Read the answer with "
                      "loro_team_inbox in a while. If none comes in {} min, choose the most prudent option, the "
                      "easiest to undo, and record it with loro_team_decision (question_id {}).", qid, minutes, qid)

    async def inbox(self, oid: str, did: str) -> str:
        """What reached this executor since it last looked: answers, messages, board notes of the others."""
        member = self._member_of(oid, did)
        state = await self.state(oid)
        lines = []
        for e in state.entries:
            if e["id"] in member.seen:
                continue
            member.seen.add(e["id"])
            line = _inbox_line(e, did, state)
            if line:
                lines.append(line)
        open_q = [q for q in state.questions.values() if q["delegation_id"] == did and q["status"] in ("open", "with_owner")]
        if open_q:
            lines.append(i18n.t("Still waiting for: {}", ", ".join(q["id"] for q in open_q)))
        return "\n".join(lines) if lines else i18n.t("Nothing new for you.")

    async def decide(self, oid: str, did: str, question_id: str, chosen: str, files: Any = None) -> str:
        """The executor records what it chose for a question nobody answered in time."""
        member = self._member_of(oid, did)
        if not valid_entry_id(question_id):
            raise TalkError(i18n.t("Give the question id you got when you asked."))
        clean = _limited(chosen, ANSWER_CHARS, i18n.t("Write the option you chose."))
        refs: list[str] = []
        for item in files if isinstance(files, list) else []:
            ref = _one_line(item)
            if ref and _FILE_REF.fullmatch(ref):
                refs.append(ref)
        refs = refs[:MAX_DECISION_FILES]
        async with self._write:
            state = await self.state(oid)
            question = state.questions.get(question_id)
            if question is None or question["delegation_id"] != did:
                raise TalkError(i18n.t("That question is not one of this task."))
            if question["decision_id"]:
                raise TalkError(i18n.t("That decision is already recorded."))
            if question["status"] not in ("open", "timed_out"):
                # Somebody answered (or the owner has it): that answer stands, a decision would contradict it (SGF-06).
                if question["status"] == "answered":
                    raise TalkError(i18n.t("That question was already answered: {}", question["answer"]))
                raise TalkError(i18n.t("That question is not waiting for a decision from you."))
            await self._add(oid, "decision", clean, delegation_id=did, executor_id=member.executor_id,
                            round=member.round_no, question_id=question_id, question=question["text"], files=refs)
        task = self._tasks.pop(question_id, None)
        if task is not None and question["status"] == "open":
            task.cancel()  # it decided: the principal is not asked any more
        return i18n.t("Decision recorded. The principal will review it with your report.")

    async def principal_message(self, oid: str, did: str, text: str) -> str:
        """The principal writes to a running executor (into its engine if it hears, else to its inbox)."""
        member = self._member_of(oid, did)
        clean = _limited(text, ANSWER_CHARS, i18n.t("Write the message."))
        async with self._write:
            state = await self.state(oid)
            if state.task(did)["writes"] >= MAX_PRINCIPAL_WRITES_PER_TASK:
                raise TalkError(i18n.t("You already wrote {} times to this task: let the executor decide.",
                                       MAX_PRINCIPAL_WRITES_PER_TASK))
            await self._spend(oid, member.round_no, state)
            delivered = await self._deliver(member, i18n.t("[Loro · message from the principal] {}", clean))
            await self._add(oid, "message", clean, delegation_id=did, executor_id=member.executor_id,
                            round=member.round_no, delivered=delivered)
        return (i18n.t("Message given to the executor while it works.") if delivered == "injected"
                else i18n.t("Message left in the executor's inbox; it reads it when it looks."))

    async def close_decision(self, oid: str, decision_id: str, note: str) -> str:
        """The principal reviewed a decision taken without an answer."""
        if not valid_entry_id(decision_id):
            raise TalkError(i18n.t("Give the id of the decision."))
        clean = _clip(note, ANSWER_CHARS)
        async with self._write:
            decision = (await self.state(oid)).decisions.get(decision_id)
            if decision is None:
                raise TalkError(i18n.t("There is no such decision in this orchestration."))
            if decision["status"] == "closed":
                return i18n.t("That decision was already closed.")
            await self._add(oid, "decision_closed", clean, decision_id=decision_id,
                            delegation_id=decision["delegation_id"], executor_id=decision["executor_id"])
        return i18n.t("Decision closed.")

    async def owner_answer(self, oid: str, question_id: str, text: str) -> bool:
        """The owner answers a card; False when it is not waiting for the owner."""
        clean = _clip(text, ANSWER_CHARS)
        if not clean or not valid_entry_id(question_id):
            return False
        async with self._write:
            question = (await self.state(oid)).questions.get(question_id)
            if question is None or question["status"] != "with_owner":
                return False
            member = self._members.get((oid, question["delegation_id"]))
            delivered = ""
            if member is not None:
                delivered = await self._deliver(member, i18n.t("[Loro · the owner answers your question {}] {}",
                                                               question_id, clean))
            await self._add(oid, "answer", clean, by="owner", question_id=question_id,
                            delegation_id=question["delegation_id"], executor_id=question["executor_id"],
                            round=question["round"], delivered=delivered)
        self._finish(question_id)
        self._owner_changed()
        return True

    async def owner_dismiss(self, oid: str, question_id: str) -> bool:
        """The owner leaves a card unanswered: the part stays undone and the principal decides next round."""
        if not valid_entry_id(question_id):
            return False
        async with self._write:
            question = (await self.state(oid)).questions.get(question_id)
            if question is None or question["status"] != "with_owner":
                return False
            await self._add(oid, "owner_dismissed", "", question_id=question_id,
                            delegation_id=question["delegation_id"], executor_id=question["executor_id"])
        self._finish(question_id)
        self._owner_changed()
        return True

    # ----- answering a question in the background -----

    def _lock(self, oid: str) -> asyncio.Lock:
        return self._locks.setdefault(oid, asyncio.Lock())

    def _finish(self, qid: str) -> None:
        task = self._tasks.pop(qid, None)
        if task is not None and task is not asyncio.current_task():
            task.cancel()

    def _owner_changed(self) -> None:
        if self.owner_changed is not None:
            self.owner_changed()

    async def _deliver(self, member: _Member, text: str) -> str:
        """"injected" when the executor's engine got it while working; "inbox" when it waits there."""
        if member.inject is not None:
            try:
                if await member.inject(text):
                    return "injected"
            except Exception:
                logger.exception("Could not write to a running executor")
        return "inbox"

    async def _handle(self, oid: str, qid: str) -> None:
        try:
            await self._answer_question(oid, qid)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Team question %s of %s failed", qid, oid)
        finally:
            if self._tasks.get(qid) is asyncio.current_task():
                self._tasks.pop(qid, None)

    async def _answer_question(self, oid: str, qid: str) -> None:
        reply: tuple[str, str, list[str]] = ("none", "", [])
        try:
            async with asyncio.timeout(self.answer_wait):
                async with self._lock(oid):
                    state = await self.state(oid)
                    question = state.questions.get(qid)
                    if question is None or question["status"] != "open" or question["decision_id"]:
                        return
                    if self.consult is not None:
                        prompt = await self._consult_prompt(oid, question, state)
                        reply = parse_consult(await self.consult(oid, question["delegation_id"], prompt))
        except TimeoutError:
            reply = ("none", "", [])
        state = await self.state(oid)
        question = state.questions.get(qid)
        if question is None or question["status"] != "open" or question["decision_id"]:
            return
        kind, text, options = reply
        if kind == "owner" and state.task(question["delegation_id"])["owner_cards"] >= MAX_OWNER_CARDS_PER_TASK:
            kind = "none"
        if kind == "answer":
            await self._principal_answer(oid, question, text)
        elif kind == "owner":
            await self._to_owner(oid, question, text, options)
        else:
            await self._timed_out(oid, question)

    async def _consult_prompt(self, oid: str, question: dict[str, Any], state: TeamState) -> str:
        messages = await self._messages(oid)
        did = question["delegation_id"]
        request = next((str(m.get("text") or "") for m in reversed(messages) if m.get("role") == "user"), "")
        instruction = next((str(m.get("text") or "") for m in reversed(messages) if m.get("role") == "delegation"
                            and (m.get("meta") or {}).get("delegation_id") == did), "")
        history = []
        for q in state.questions.values():
            if q["delegation_id"] == did and q["id"] != question["id"]:
                history.append(f"- {q['text']} → {q['answer'] or q['status']}")
        notes = [f"- {e['meta'].get('executor_id') or '?'}: {e['text']}" for e in state.entries
                 if e["kind"] == "note"][-BOARD_NOTES_IN_PROMPT:]
        return consult_prompt(request=request, instruction=instruction, executor=question["executor_id"],
                              question=question, history=history, notes=notes,
                              owner_card_left=state.task(did)["owner_cards"] < MAX_OWNER_CARDS_PER_TASK)

    async def _principal_answer(self, oid: str, question: dict[str, Any], text: str) -> None:
        did = question["delegation_id"]
        async with self._write:
            state = await self.state(oid)
            if state.task(did)["writes"] >= MAX_PRINCIPAL_WRITES_PER_TASK:
                await self._timed_out(oid, question)
                return
            try:
                await self._spend(oid, question["round"], state)
            except TalkError:
                return  # the board closed: the question was told to decide alone
            member = self._members.get((oid, did))
            delivered = ""
            if member is not None:
                delivered = await self._deliver(member, i18n.t("[Loro · the principal answers your question {}] {}",
                                                               question["id"], text))
            await self._add(oid, "answer", text, by="principal", question_id=question["id"], delegation_id=did,
                            executor_id=question["executor_id"], round=question["round"], delivered=delivered)

    async def _to_owner(self, oid: str, question: dict[str, Any], text: str, options: list[str]) -> None:
        did = question["delegation_id"]
        async with self._write:
            try:
                await self._spend(oid, question["round"], await self.state(oid))
            except TalkError:
                return
            await self._add(oid, "owner_question", text, question_id=question["id"], delegation_id=did,
                            executor_id=question["executor_id"], round=question["round"], options=options,
                            to_owner=True)
            member = self._members.get((oid, did))
            if member is not None:
                minutes = max(1, round(self.owner_wait / 60))
                await self._deliver(member, i18n.t(
                    "[Loro · your question {} went to the owner] Go on with the other parts. If the owner does not "
                    "answer in {} min, leave that part undone and say so in your report.", question["id"], minutes))
        self._owner_changed()
        await asyncio.sleep(self.owner_wait)
        async with self._write:
            now = (await self.state(oid)).questions.get(question["id"])
            if now is None or now["status"] != "with_owner":
                return
            await self._add(oid, "owner_timeout", "", question_id=question["id"], delegation_id=did,
                            executor_id=question["executor_id"], round=question["round"])
            member = self._members.get((oid, did))
            if member is not None:
                await self._deliver(member, i18n.t(
                    "[Loro · no answer from the owner to {}] Leave that part undone, go on with the rest and say in "
                    "your report what is left waiting for the owner.", question["id"]))

    async def _timed_out(self, oid: str, question: dict[str, Any], closed: bool = False) -> None:
        did = question["delegation_id"]
        await self._add(oid, "timeout", "", question_id=question["id"], delegation_id=did,
                        executor_id=question["executor_id"], round=question["round"], closed=closed)
        member = self._members.get((oid, did))
        if member is not None:
            await self._deliver(member, i18n.t(
                "[Loro · no answer to your question {}] Choose the most prudent option, the easiest to undo, go on, "
                "and record it with loro_team_decision (question_id {}, what you chose, files and lines).",
                question["id"], question["id"]))

    async def wait_idle(self) -> None:
        """Tests: wait until every question being answered is settled."""
        while self._tasks:
            await asyncio.gather(*list(self._tasks.values()), return_exceptions=True)

    async def close(self) -> None:
        for task in list(self._tasks.values()):
            task.cancel()
        for task in list(self._tasks.values()):
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        self._tasks.clear()

    # ----- what the principal and the owner see -----

    async def principal_view(self, oid: str) -> list[str]:
        """For loro_team_status: open questions, decisions to review, owner answers and the newest notes."""
        state = await self.state(oid)
        return principal_lines(state)

    async def principal_reminder(self, oid: str) -> str:
        """A line for the principal's next turn when decisions wait for its review ("" if none)."""
        state = await self.state(oid)
        pending = [d for d in state.decisions.values() if d["status"] == "pending_review"]
        if not pending:
            return ""
        return i18n.t("[Loro: {} team decision(s) taken without an answer wait for your review: {}. Check each "
                      "against the code and close it with loro_close_decision, or delegate a fix.]\n\n",
                      len(pending), ", ".join(d["id"] for d in pending))

    def owner_items(self) -> list[dict[str, Any]]:
        """The cards waiting for the owner in every orchestration, for «Waiting for you»."""
        items = []
        for row in self.store.team_owner_entries():
            state = fold(row["messages"])
            for q in state.questions.values():
                if q["status"] != "with_owner":
                    continue
                items.append({
                    "kind": "team_question", "title": i18n.t("The team asks you"),
                    "detail": _clip(q["owner_question"] or q["text"], 200), "conversation_id": row["orchestration_id"],
                    "engine": "orchestrator", "run_id": f"team:{row['orchestration_id']}:{q['id']}",
                    "question_id": q["id"], "question": q["owner_question"] or q["text"],
                    "options": list(q["owner_options"]), "executor_id": q["executor_id"],
                    "delegation_id": q["delegation_id"], "stopped": bool(q["stopped"]),
                    "orchestration_title": row["title"],
                })
        return items


def board_closed_text() -> str:
    return i18n.t("The team board is closed for this round ({} messages): decide on your own and note it in your "
                  "report.", MAX_MESSAGES_PER_ROUND)


def executor_rules(notes: list[str], *, hears: bool) -> str:
    """What an executor that can talk to the team is told when its task starts."""
    text = i18n.t(
        "Team (Loro): ask the principal (loro_ask_principal) only for a blocking decision: leaving your scope, "
        "choosing between two designs that matter, something destructive or hard to undo, or a task that is ambiguous "
        "or contradicts the code. Decide everything else yourself and note it in your report. After asking, do not "
        "wait: go on with another part and look at loro_team_inbox now and then. With no answer in {} min, choose "
        "the most prudent option, the easiest to undo, and record it with loro_team_decision. Leave a note on the "
        "board (loro_team_note) only when it affects the others (a changed signature, a file not to touch). Do not "
        "wait for or ask other executors. Limits per task: {} questions (up to {} characters), {} notes (up to {}).",
        max(1, round(ANSWER_WAIT_SECONDS / 60)), MAX_QUESTIONS_PER_TASK, QUESTION_CHARS, MAX_NOTES_PER_TASK, NOTE_CHARS)
    if hears:
        text += i18n.t(" Messages from the principal may also reach you while you work, marked «[Loro · …]».")
    if notes:
        text += "\n" + i18n.t("Team board so far:") + "\n" + "\n".join(notes)
    return text


def _inbox_line(e: dict[str, Any], did: str, state: TeamState) -> str:
    meta = e["meta"]
    mine = meta.get("delegation_id") == did
    kind = e["kind"]
    if kind == "note" and not mine:
        return i18n.t("Board · {}: {}", meta.get("executor_id") or "?", e["text"])
    if kind == "board_closed":
        return board_closed_text()
    if not mine:
        return ""
    qid = str(meta.get("question_id") or "")
    if kind == "answer":
        who = i18n.t("the owner") if meta.get("by") == "owner" else i18n.t("the principal")
        return i18n.t("Answer to {} from {}: {}", qid, who, e["text"])
    if kind == "message":
        return i18n.t("Message from the principal: {}", e["text"])
    if kind == "owner_question":
        return i18n.t("Your question {} went to the owner; go on with the other parts.", qid)
    if kind == "timeout":
        return i18n.t("No answer to {}: choose the most prudent option, the easiest to undo, and record it with "
                      "loro_team_decision.", qid)
    if kind == "owner_timeout":
        return i18n.t("No answer from the owner to {}: leave that part undone and say so in your report.", qid)
    if kind == "owner_dismissed":
        return i18n.t("The owner left {} for later: leave that part undone and say so in your report.", qid)
    return ""


def report_header(state: TeamState, did: str) -> str:
    """The top of a task's report for the principal: decisions taken without an answer and parts left for the owner."""
    lines = []
    for d in state.decisions.values():
        if d["delegation_id"] != did or d["status"] != "pending_review":
            continue
        chosen = d["chosen"] or i18n.t("(the executor did not say what it chose)")
        files = ", ".join(d["files"]) or "—"
        lines.append(i18n.t("- {} · question: {} · chosen: {} · files: {}", d["id"], d["question"], chosen, files))
    owner = [q for q in state.questions.values() if q["delegation_id"] == did and q["status"] in ("with_owner", "dismissed")]
    if not lines and not owner:
        return ""
    out = []
    if lines:
        out.append(i18n.t("[Loro · decisions taken without an answer: review each against the code, then close it "
                          "with loro_close_decision or delegate a fix in the next round]"))
        out += lines
    for q in owner:
        out.append(i18n.t("[Loro · left waiting for the owner: {} · {}]", q["id"], q["owner_question"] or q["text"]))
    return "\n".join(out) + "\n\n"


def principal_lines(state: TeamState) -> list[str]:
    lines = []
    for q in state.questions.values():
        if q["status"] == "open":
            lines.append(i18n.t("Open question {} from {}: {}", q["id"], q["executor_id"], q["text"]))
        elif q["status"] == "with_owner":
            lines.append(i18n.t("Waiting for the owner {}: {}", q["id"], q["owner_question"] or q["text"]))
        elif q["status"] == "answered" and q["answered_by"] == "owner":
            lines.append(i18n.t("The owner answered {} ({}): {}", q["id"], q["text"], q["answer"]))
    for d in state.decisions.values():
        if d["status"] == "pending_review":
            lines.append(i18n.t("Decision to review {} by {}: {} → {} ({})", d["id"], d["executor_id"], d["question"],
                                d["chosen"] or "?", ", ".join(d["files"]) or "—"))
    notes = [e for e in state.entries if e["kind"] == "note"][-BOARD_NOTES_IN_PROMPT:]
    lines += [i18n.t("Board · {}: {}", e["meta"].get("executor_id") or "?", e["text"]) for e in notes]
    return lines
