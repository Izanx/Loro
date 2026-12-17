"""Task 74: tasks that wait for others of the same turn.

The principal gives a task a short `id` and another one `after: [ids]`. Loro runs at once the tasks that wait for
nothing; when they end, each waiting task whose prerequisites all finished (with or without a pending conflict
patch) runs as the next link, without going back to the principal. Each link is a round, so `max_rounds` bounds a
chain; `max_parallel` applies to each link as to any batch. Problems other than a pending conflict patch block
dependents, as does reaching the round limit.

The principal gets the reports of every link together, once nothing else can start.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .. import i18n
from ..delegation_title import title_of
from .models import Delegation

DONE = "done"
DONE_WITH_PATCH_PENDING = "done_with_patch_pending"
COMPLETED = frozenset({DONE, DONE_WITH_PATCH_PENDING})
NOT_STARTED = "not_started"
# The message a waiting task is saved as, until it starts (then a normal «delegation» with the same id follows) or a
# «not started» report (`not_started` and `waiting_id` in its meta) says it never will.
WAITING_ROLE = "waiting"
TITLE_LIMIT = 60


def short_title(request: Delegation) -> str:
    return title_of(request.instruction, request.title, TITLE_LIMIT)


def uses_dependencies(requests: list[Delegation]) -> bool:
    return any(r.after for r in requests)


def dependency_error(requests: list[Delegation]) -> str:
    """Why these tasks cannot be chained (repeated or unknown ids, a task waiting for itself, a cycle); "" if fine."""
    ids = [r.local_id for r in requests if r.local_id]
    repeated = sorted({i for i in ids if ids.count(i) > 1})
    if repeated:
        return i18n.t("These task ids are repeated: {}. Give each task its own id.", ", ".join(repeated))
    known = set(ids)
    unknown = sorted({a for r in requests for a in r.after if a not in known})
    if unknown:
        return i18n.t("«after» names tasks that do not exist in this turn: {}. Known ids: {}.", ", ".join(unknown),
                      ", ".join(sorted(known)) or "—")
    selfish = sorted(r.local_id for r in requests if r.local_id and r.local_id in r.after)
    if selfish:
        return i18n.t("A task cannot wait for itself: {}.", ", ".join(selfish))
    waits = {r.local_id: set(r.after) for r in requests if r.local_id}
    cycle = _cycle(waits)
    if cycle:
        return i18n.t("These tasks wait for each other in a circle, so none could start: {}.", " → ".join(cycle))
    return ""


def _cycle(waits: dict[str, set[str]]) -> list[str]:
    """One cycle of the «waits for» graph, as the ids along it (first id repeated at the end); [] if none."""
    state: dict[str, int] = {}  # 1 = on the current path, 2 = done
    path: list[str] = []

    def visit(node: str) -> list[str]:
        state[node] = 1
        path.append(node)
        for nxt in sorted(waits.get(node, ())):
            if state.get(nxt) == 1:
                return [*path[path.index(nxt):], nxt]
            if state.get(nxt) is None and (found := visit(nxt)):
                return found
        path.pop()
        state[node] = 2
        return []

    for node in sorted(waits):
        if state.get(node) is None and (found := visit(node)):
            return found
    return []


def rejection_notice(error: str, final: bool) -> str:
    """What the principal is told when its tasks cannot be chained."""
    if final:
        return i18n.t("[Loro notice] Your tasks could not be chained again: {} Nothing was delegated. Do not "
                      "delegate in this turn: answer the user with the real state.", error)
    return i18n.t("[Loro notice] Your tasks could not be chained, so none was started: {} Delegate them again with "
                  "valid ids (id on the task that others wait for, after on the one that waits), or without after.",
                  error)


def order(requests: list[Delegation]) -> list[Delegation]:
    """The tasks in an order where each comes after the ones it waits for, otherwise as written (no cycles)."""
    placed: list[Delegation] = []
    done: set[str] = set()
    pending = list(requests)
    while pending:
        nxt = next((r for r in pending if all(a in done for a in r.after)), pending[0])
        pending.remove(nxt)
        placed.append(nxt)
        if nxt.local_id:
            done.add(nxt.local_id)
    return placed


def status_text(status: str) -> str:
    return {
        DONE: i18n.t("done"), DONE_WITH_PATCH_PENDING: i18n.t("done with patch pending"),
        "done_with_problems": i18n.t("done with problems"), "not_done": i18n.t("not done"),
        NOT_STARTED: i18n.t("not started"),
    }.get(status, status)


def not_started_text(request: Delegation, why: str) -> str:
    return i18n.t("«{}» was not started: {}", short_title(request), why)


@dataclass
class Chain:
    """The tasks of one principal answer that wait for others, and how the ones they wait for ended."""

    waiting: list[Delegation] = field(default_factory=list)
    statuses: dict[str, str] = field(default_factory=dict)
    running: list[Delegation] = field(default_factory=list)  # the link that runs now
    reports: list[str] = field(default_factory=list)  # what earlier links told the principal
    not_started: list[tuple[Delegation, str]] = field(default_factory=list)
    stop_reason: str = ""

    @classmethod
    def split(cls, requests: list[Delegation]) -> tuple[list[Delegation], Chain]:
        """The tasks that can start now (the first link) and the chain with the ones that wait. The titles of what
        each one waits for are filled in here. Without any `after`, the chain is empty (not `started`)."""
        titles = {r.local_id: short_title(r) for r in requests if r.local_id}
        for r in requests:
            r.after_titles = [titles.get(a, a) for a in r.after]
        ready = [r for r in requests if not r.after]
        return ready, cls(waiting=[r for r in requests if r.after], running=list(ready))

    @property
    def started(self) -> bool:
        """Something of this chain is still running or waiting (a chain without waiting tasks is no chain)."""
        return bool(self.waiting or self.reports or self.not_started)

    def record(self, request: Delegation, status: str) -> None:
        if request.local_id:
            self.statuses[request.local_id] = status
        if request in self.running:
            self.running.remove(request)

    def defer(self, requests: list[Delegation]) -> None:
        """Tasks that could not start in their link (no room, scopes that overlap): they go in the next one."""
        self.waiting = [*requests, *(r for r in self.waiting if r not in requests)]

    def close_link(self, launched: list[Delegation], statuses: dict[str, str],
                   link: list[Delegation]) -> tuple[list[Delegation], list[tuple[Delegation, str]]]:
        """The tasks of a link that ran, with how each one ended (`statuses` by id); the ones of the link that could
        not start go in the next link. Returns the next link and the tasks that will never start."""
        for r in launched:
            self.record(r, statuses.get(r.local_id, NOT_STARTED) if r.local_id else NOT_STARTED)
        self.defer([r for r in link if r not in launched])
        self.running = []
        return self.next_link()

    def next_link(self) -> tuple[list[Delegation], list[tuple[Delegation, str]]]:
        """The tasks that start now (everything they wait for is complete), and the ones that never will, with why.

        A task that will not start counts as not started, so the ones waiting for it do not start either."""
        blocked: list[tuple[Delegation, str]] = []
        while True:
            newly = []
            for r in self.waiting:
                bad = [a for a in r.after if a in self.statuses and self.statuses[a] not in COMPLETED]
                if bad:
                    newly.append((r, bad))
            if not newly:
                break
            for r, bad in newly:
                self.waiting.remove(r)
                titles = dict(zip(r.after, r.after_titles, strict=False))
                why = "; ".join(i18n.t("«{}» ended as {}", titles.get(a, a), status_text(self.statuses[a])) for a in bad)
                blocked.append((r, why))
                self.record(r, NOT_STARTED)
        ready = [r for r in self.waiting if all(self.statuses.get(a) in COMPLETED for a in r.after)]
        self.waiting = [r for r in self.waiting if r not in ready]
        self.not_started.extend(blocked)
        return ready, blocked

    def give_up(self, reason: str) -> list[tuple[Delegation, str]]:
        """Every task still waiting or not run in its link will not start (round limit, nobody to run it…)."""
        out = [(r, reason) for r in [*self.running, *self.waiting] if r.after or r.planned_id]
        for r in [*self.running, *self.waiting]:
            self.record(r, NOT_STARTED)
        self.waiting, self.running = [], []
        self.not_started.extend(out)
        return out

    def principal_prompt(self, last: str) -> str:
        """Every link's reports for the principal, then the tasks that were not started."""
        parts = [*self.reports, last]
        if self.not_started:
            lines = "\n".join(f"- «{short_title(r)}»: {why}" for r, why in self.not_started)
            parts.append(i18n.t("[Loro: these tasks that waited for others were NOT started:\n{}\nRead the reports "
                                "and decide: delegate them again (fixed first, if needed), do them yourself or tell "
                                "the user.]", lines))
        return "\n\n".join(p for p in parts if p)
