"""C-64: the owner stops one running task of an orchestration, with an optional reason.

Only that executor stops: its engine process is ended (`cancel_runtime_proc` on the executor's own run state) and
its turn ends as «cancelled» with `stopped_by_owner`. The batch then handles it as any cancelled task (a parallel
task's work is kept as a patch, not applied) and the principal is told why, so it does not launch the same again.
Kept in memory: a restart ends every task anyway.
"""

from __future__ import annotations

from collections.abc import Callable
from threading import Lock
from typing import Any

from . import i18n

REASON_LIMIT = 500


class IntegrationStarted(Exception):
    """The task has crossed the point where integration can be stopped."""


def clean_reason(reason: Any) -> str:
    return " ".join(str(reason or "").split())[:REASON_LIMIT]


class TaskStops:
    def __init__(self) -> None:
        self._runtimes: dict[tuple[str, str], dict[str, Any]] = {}  # (orchestration, task) -> executor run state
        self._reasons: dict[tuple[str, str], str] = {}
        self._integrating: set[tuple[str, str]] = set()
        self._lock = Lock()

    def begin_integration(
        self, oid: str, delegation_id: str, cancelled: Callable[[], bool],
    ) -> tuple[bool, str | None]:
        """Check both stop signals before the first write, atomically with an individual stop request."""
        key = (oid, delegation_id)
        with self._lock:
            reason = self._reasons.get(key)
            batch_cancelled = cancelled()
            if not batch_cancelled and reason is None:
                self._integrating.add(key)
            return batch_cancelled, reason

    def track(self, oid: str, delegation_id: str, runtime: dict[str, Any]) -> None:
        """An executor turn of that task started; `runtime` holds its engine process."""
        self._runtimes[(oid, delegation_id)] = runtime

    def untrack(self, oid: str, delegation_id: str, *, keep_reason: bool = False) -> None:
        """Its engine turn ended. For a copy, keep the stop reason until integration ends."""
        key = (oid, delegation_id)
        self._runtimes.pop(key, None)
        if not keep_reason:
            self._reasons.pop(key, None)

    def running(self, oid: str, delegation_id: str) -> bool:
        return (oid, delegation_id) in self._runtimes

    def request(self, oid: str, delegation_id: str, reason: str) -> dict[str, Any] | None:
        """Mark it stopped by the owner; its run state, to end its process (None if it has not started yet: it
        stops as soon as it starts)."""
        key = (oid, delegation_id)
        with self._lock:
            if key in self._integrating:
                raise IntegrationStarted
            self._reasons[key] = clean_reason(reason)
            return self._runtimes.get(key)

    def requested(self, oid: str, delegation_id: str) -> str | None:
        """The owner's reason ("" without one) if they stopped it, else None."""
        with self._lock:
            return self._reasons.get((oid, delegation_id))

    def forget(self, oid: str, delegation_id: str) -> None:
        key = (oid, delegation_id)
        with self._lock:
            self._reasons.pop(key, None)
            self._integrating.discard(key)


def stopped_event(reason: str, *, had_effects: bool) -> dict[str, Any]:
    """The end of an executor turn the owner stopped (it never leads to a substitute)."""
    return {"type": "cancelled", "message": i18n.t("Stopped by the owner"), "stopped_by_owner": True,
            "stop_reason": reason, "had_effects": had_effects}
