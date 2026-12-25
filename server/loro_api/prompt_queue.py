"""The queue of messages waiting for the agent, shared by every client and run by the server (CONV-02).

A message goes out as soon as its project is free, whichever chat is on screen. After Stop or an error
what waits for that project waits for the user (everything, after a restart); out of quota, it goes on by
itself once there is some again (MOT-04).
"""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import uuid
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import i18n
from .db_backup import backup_before_migration
from .run_slots import folder_key, same_project

logger = logging.getLogger("loro-api")

SCHEMA_VERSION = 1
MAX_QUEUED = 50
QUOTA_CHECK_SECONDS = 60
QUOTA_BACK_PERCENT = 5

# Why the queue is waiting.
STOPPED = "stopped"  # the user stopped a turn, or one failed
QUOTA = "quota"
RESTART = "restart"  # nothing goes out by itself after the server restarts


class QueuedAttachment(BaseModel):
    id: str = Field(max_length=128)
    filename: str = Field(default="", max_length=256)
    is_image: bool = False


class QueueRequest(BaseModel):
    id: str = Field(default="", max_length=64)  # sent again after a drop, the same id is not queued twice
    prompt: str = Field(min_length=1)
    engine: str = Field(max_length=64)
    workdir: str = ""
    conversation_id: str | None = None
    model: str | None = None
    mode: str | None = None
    effort: str | None = None
    attachments: list[QueuedAttachment] = []
    voice_mode: bool = False
    hold: bool = False  # keep it waiting until the user lets the queue go on


class SendNow(BaseModel):
    """«Send now»: `stop` confirms stopping an orchestration that keeps the message waiting (C-32)."""

    stop: bool = False


# Why «Send now» asks first: what it would stop is an orchestration (C-32). Clients react to the code.
STOPS_ORCHESTRATION = "stops_orchestration"


class QueueChange(BaseModel):
    """What the user changes on one waiting message: its text, or whether it waits on its own."""

    prompt: str | None = Field(default=None, min_length=1)
    paused: bool | None = None
    attachments: list[QueuedAttachment] | None = None  # the whole new list: removing one or adding another


class QueueStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    @contextmanager
    def _connection(self, write: bool = False) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=10)
        try:
            if write:
                conn.execute("BEGIN IMMEDIATE")
            yield conn
            if write:
                conn.commit()
        except BaseException:
            if write:
                conn.rollback()
            raise
        finally:
            conn.close()

    def initialize(self) -> None:
        with self._connection(write=True) as conn:
            version = int(conn.execute("PRAGMA user_version").fetchone()[0])
            if version > SCHEMA_VERSION:
                raise RuntimeError(f"Queue schema {version} is newer than {SCHEMA_VERSION}")
            backup_before_migration(conn, self.path, current_version=version, target_version=SCHEMA_VERSION)
            if version == 0:
                conn.execute("CREATE TABLE queue (id TEXT PRIMARY KEY, position INTEGER NOT NULL, item TEXT NOT NULL)")
                conn.execute("CREATE TABLE state (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
                conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def items(self) -> list[dict[str, Any]]:
        with self._connection() as conn:
            return [json.loads(row[0]) for row in conn.execute("SELECT item FROM queue ORDER BY position")]

    def add(self, item: dict[str, Any], *, first: bool = False) -> bool:
        with self._connection(write=True) as conn:
            if conn.execute("SELECT 1 FROM queue WHERE id = ?", (item["id"],)).fetchone():
                return False
            edge = "MIN(position) - 1" if first else "MAX(position) + 1"
            position = conn.execute(f"SELECT COALESCE({edge}, 0) FROM queue").fetchone()[0]
            conn.execute("INSERT INTO queue (id, position, item) VALUES (?, ?, ?)",
                         (item["id"], position, json.dumps(item, ensure_ascii=False)))
        return True

    def get(self, item_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute("SELECT item FROM queue WHERE id = ?", (item_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def delete(self, item_id: str) -> bool:
        with self._connection(write=True) as conn:
            return conn.execute("DELETE FROM queue WHERE id = ?", (item_id,)).rowcount > 0

    def clear(self) -> None:
        with self._connection(write=True) as conn:
            conn.execute("DELETE FROM queue")

    def change(self, item_id: str, changes: dict[str, Any]) -> bool:
        with self._connection(write=True) as conn:
            row = conn.execute("SELECT item FROM queue WHERE id = ?", (item_id,)).fetchone()
            if row is None:
                return False
            item = {**json.loads(row[0]), **changes}
            conn.execute("UPDATE queue SET item = ? WHERE id = ?", (json.dumps(item, ensure_ascii=False), item_id))
        return True

    def move_first(self, item_id: str) -> bool:
        with self._connection(write=True) as conn:
            position = conn.execute("SELECT COALESCE(MIN(position) - 1, 0) FROM queue").fetchone()[0]
            return conn.execute("UPDATE queue SET position = ? WHERE id = ?", (position, item_id)).rowcount > 0

    def adopt(self, engine: str, workdir: str, conversation_id: str) -> bool:
        """Messages queued while a new conversation had no id yet now belong to it."""
        changed = False
        with self._connection(write=True) as conn:
            for item_id, raw in conn.execute("SELECT id, item FROM queue").fetchall():
                item = json.loads(raw)
                if item["engine"] == engine and not item["conversation_id"] and same_folder(item["workdir"], workdir):
                    item["conversation_id"] = conversation_id
                    conn.execute("UPDATE queue SET item = ? WHERE id = ?", (json.dumps(item, ensure_ascii=False), item_id))
                    changed = True
        return changed

    def paused(self, project: str = "") -> str:
        """Why that project's messages wait; without a project, why everything does."""
        with self._connection() as conn:
            row = conn.execute("SELECT value FROM state WHERE key = ?", (f"paused:{project}",)).fetchone()
            return str(row[0]) if row else ""

    def pause(self, reason: str, project: str = "") -> None:
        with self._connection(write=True) as conn:
            if reason:
                conn.execute("INSERT OR REPLACE INTO state (key, value) VALUES (?, ?)", (f"paused:{project}", reason))
            else:
                conn.execute("DELETE FROM state WHERE key = ?", (f"paused:{project}",))

    def unpause_all(self) -> None:
        with self._connection(write=True) as conn:
            conn.execute("DELETE FROM state WHERE key LIKE 'paused:%'")

    def mark_started(self, item_id: str) -> None:
        """FAB84-02: remember that this message already started a turn, so a client that resends it (the answer was lost on
        a bad network) does not make the agent do the same thing twice. Kept for a day."""
        now = datetime.now(UTC)
        with self._connection(write=True) as conn:
            conn.execute("INSERT OR REPLACE INTO state (key, value) VALUES (?, ?)", (f"started:{item_id}", now.isoformat()))
            conn.execute("DELETE FROM state WHERE key LIKE 'started:%' AND value < ?", ((now - timedelta(days=1)).isoformat(),))

    def was_started(self, item_id: str) -> bool:
        with self._connection() as conn:
            return conn.execute("SELECT 1 FROM state WHERE key = ?", (f"started:{item_id}",)).fetchone() is not None


class NotYet(Exception):
    """The message cannot start right now, but nothing is wrong: it stays where it is and is tried again."""


RETRY_SECONDS = 1.0


def same_folder(first: str, second: str) -> bool:
    return folder_key(first) == folder_key(second)


class PromptQueue:
    """Decides when the next message goes out. How it runs is the server's business, given as callbacks."""

    def __init__(
        self, store: QueueStore, *,
        default_workdir: Callable[[], str],
        reserve: Callable[[dict[str, Any]], Awaitable[Any]],
        start: Callable[[dict[str, Any], Any], Awaitable[Any]],
        cancel: Callable[[dict[str, Any]], Awaitable[bool]],
        quota_remaining: Callable[[str, str], Awaitable[int | None]],
        folder_of: Callable[[dict[str, Any]], str] | None = None,
        shares: Callable[[str], bool] = lambda _folder: False,
        blocker_kind: Callable[[dict[str, Any]], str] = lambda _item: "",
        blocker_reason: Callable[[dict[str, Any]], str] = lambda _item: "",
        release: Callable[[Any], None] = lambda _slot: None,
    ) -> None:
        self._release = release  # gives back a slot `reserve` took for a message that is no longer there to send
        self._blocker_kind = blocker_kind  # "orchestration" when one keeps the item from starting
        self._blocker_reason = blocker_reason  # UX-12: what the turn in its way is (see `waiting_for`)
        self._shares = shares
        self.store = store
        self._folder_of = folder_of or (lambda item: str(item["workdir"]))
        self._default_workdir = default_workdir
        self._reserve = reserve  # takes the item's project, or returns None while it is busy
        self._start = start
        self._cancel = cancel  # stops what keeps the item from starting
        self._quota_remaining = quota_remaining
        self._lock = asyncio.Lock()
        self._listeners: set[asyncio.Queue[dict[str, Any]]] = set()
        # Projects stopped to send a message now: those stops must not pause. It lasts until that message goes
        # out, since several turns may have been stopped for it (C-32).
        self._chosen: set[str] = set()
        self._quota_watch: asyncio.Task[None] | None = None
        self._tasks: set[asyncio.Task[Any]] = set()
        self._starting: set[str] = set()  # messages already taken to start: removing or editing them no longer works

    def initialize(self) -> None:
        self.store.initialize()
        if self.store.items():
            self.store.unpause_all()
            self.store.pause(RESTART)

    # ----- What clients see -----

    def _pause_of(self, item: dict[str, Any]) -> str:
        return self.store.paused() or self.store.paused(self._folder(item))

    def _folder(self, item: dict[str, Any]) -> str:
        """The folder it would work in: pauses and turn order go by it."""
        return folder_key(self._folder_of(item))

    def waiting_for(self, items: list[dict[str, Any]]) -> list[str]:
        """UX-12: why each message waits, in queue order: a pause («stopped», «quota», «restart»), «held» (kept back
        on its own), «behind» (another message of the same folder goes first), or else what runs in its way
        («own_turn», «orchestration», «background_work», «other_conversation», «maintenance»). Empty when it is about to go out."""
        ahead: set[str] = set()
        reasons = []
        for item in items:
            folder = self._folder(item)
            # «behind» comes before the blocker: the second message waits for the first one, which is what
            # the owner reads (the turn in its way is the first message's reason too).
            reason = self._pause_of(item) or ("held" if item.get("hold") or item.get("paused") else "") or ("behind" if folder in ahead else "") \
                or self._blocker_reason(item)
            ahead.add(folder)
            reasons.append(reason)
        return reasons

    def snapshot(self) -> dict[str, Any]:
        items = self.store.items()
        paused = next((reason for reason in map(self._pause_of, items) if reason), "")
        shown = [{**item, "waiting_for": reason} for item, reason in zip(items, self.waiting_for(items), strict=True)]
        return {"type": "queue", "items": shown, "paused": paused}

    def listen(self) -> asyncio.Queue[dict[str, Any]]:
        listener: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        listener.put_nowait(self.snapshot())
        self._listeners.add(listener)
        return listener

    def forget(self, listener: asyncio.Queue[dict[str, Any]]) -> None:
        self._listeners.discard(listener)

    def _tell(self, message: dict[str, Any]) -> None:
        for listener in self._listeners:
            listener.put_nowait(message)

    def announce(self, message: dict[str, Any]) -> None:
        """Something else every connected client should hear: the queue's listeners are all of them."""
        self._tell(message)

    def _changed(self) -> None:
        self._tell(self.snapshot())

    # ----- What clients do -----

    def add(self, request: QueueRequest) -> dict[str, Any]:
        if request.id and self.store.was_started(request.id):
            return self.snapshot()  # FAB84-02: a resend of a message that already left the queue and started
        items = self.store.items()
        if len(items) >= MAX_QUEUED:
            raise HTTPException(status_code=409, detail="The queue is full")
        item = {
            **request.model_dump(exclude={"hold"}),
            "id": request.id or uuid.uuid4().hex,
            "workdir": request.workdir or self._default_workdir(),
            "language": i18n.language(),
            "created_at": datetime.now(UTC).isoformat(),
        }
        project = self._folder(item)
        # A queue left from before keeps waiting; a new one starts running.
        if not items:
            self.store.unpause_all()
        elif not any(self._folder(i) == project for i in items):
            self.store.pause("", project)
        if request.hold:
            item["paused"] = True  # FAB84-15: only this message waits; the rest of the queue goes on
        self.store.add(item)
        self._changed()
        self.kick()
        return self.snapshot()

    def _refuse_if_starting(self, item_id: str) -> None:
        if item_id in self._starting:
            raise HTTPException(status_code=409, detail="That message is already starting")

    def remove(self, item_id: str) -> dict[str, Any]:
        self._refuse_if_starting(item_id)
        self.store.delete(item_id)
        self._changed()
        return self.snapshot()

    def change(self, item_id: str, change: QueueChange) -> dict[str, Any]:
        """Edit a waiting message or hold it back on its own; the ones behind it do not wait for it."""
        self._refuse_if_starting(item_id)
        changes = change.model_dump(exclude_none=True)
        if not changes or not self.store.change(item_id, changes):
            raise HTTPException(status_code=404, detail="That message is no longer queued")
        self._changed()
        self.kick()
        return self.snapshot()

    def clear(self) -> dict[str, Any]:
        self._stop_quota_watch()
        self.store.clear()
        self.store.unpause_all()
        self._changed()
        return self.snapshot()

    def resume(self) -> dict[str, Any]:
        self._stop_quota_watch()
        self.store.unpause_all()
        self._changed()
        self.kick()
        return self.snapshot()

    async def send_now(self, item_id: str, stop: bool = False) -> dict[str, Any]:
        """Stop what keeps this message waiting and send it next.

        An orchestration is never stopped without `stop`: the client asks the user first (C-32).
        """
        item = next((i for i in self.store.items() if i["id"] == item_id), None)
        if item is None:
            raise HTTPException(status_code=404, detail="That message is no longer queued")
        if not stop and self._blocker_kind(item) == "orchestration":
            raise HTTPException(status_code=409, detail="This will stop the orchestration",
                                headers={"X-Loro-Error": STOPS_ORCHESTRATION})
        if not self.store.move_first(item_id):
            raise HTTPException(status_code=404, detail="That message is no longer queued")
        self.store.change(item_id, {"paused": False})  # sending it now takes it out of its own hold
        project = self._folder(item)
        self.store.pause("")
        self.store.pause("", project)
        self._chosen.add(project)
        self._changed()
        if not await self._cancel(item):
            self._chosen.discard(project)
        self.kick()
        return self.snapshot()

    def sent_directly(self, workdir: str) -> None:
        """The user sent something without queueing it: what waits there may go on after it."""
        project = folder_key(workdir or self._default_workdir())
        if self.store.paused() or self.store.paused(project):
            self.store.pause("")
            self.store.pause("", project)
            self._changed()

    # ----- What the server reports -----

    def conversation_started(self, engine: str, workdir: str, conversation_id: str) -> None:
        if self.store.adopt(engine, workdir, conversation_id):
            self._changed()

    def turn_ended(self, project: str, outcome: str, error_kind: str = "") -> None:
        chosen = next((p for p in self._chosen if same_project(p, project)), None)
        waiting = {self._folder(i) for i in self.store.items()}
        affected = [p for p in waiting if same_project(p, project)]
        if chosen is not None and not affected:
            self._chosen.discard(chosen)  # the message it was for is no longer waiting
        if outcome != "done" and chosen is None and affected:
            for each in affected:
                self.store.pause(QUOTA if error_kind == "quota" else STOPPED, each)
            if error_kind == "quota":
                self._watch_quota()
            self._changed()
        self.kick()

    def kick(self) -> None:
        """Send what can go now. Safe to call whenever something changes."""
        task = asyncio.get_running_loop().create_task(self.dispatch())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def dispatch(self) -> bool:
        sent = False
        async with self._lock:
            waiting: list[str] = []  # where a message cannot go: the ones behind must not overtake it
            for item in self.store.items():
                project = self._folder(item)
                # In a shared folder each conversation has its own turn order.
                if self._shares(project):
                    project = f"{project}|{item['conversation_id']}"
                if item.get("paused"):
                    continue  # the user holds this one back; the others go on
                if self._pause_of(item) or project in waiting:
                    continue
                slot = await self._reserve(item)
                if slot is None:
                    waiting.append(project)
                    continue
                # Reserving may wait: the user may have removed, held or edited the message meanwhile. What goes
                # out is the message as it is now, or nothing.
                current = self.store.get(str(item["id"]))
                if current is None or current.get("paused"):
                    self._release(slot)
                    continue
                item = current
                self._chosen = {p for p in self._chosen if not same_project(p, self._folder(item))}
                # From here on the start may wait (an orchestration's turn does all its waiting inside it): the
                # owner can no longer remove or edit it, or the engine would get it anyway (REV10-M2).
                self._starting.add(str(item["id"]))
                try:
                    run = await self._start(item, slot)
                except NotYet:
                    # The turn in its way ended a moment ago, or a report took the principal first: not a failure,
                    # so no pause. Another end of turn dispatches again, and this retry covers a missed one.
                    self._starting.discard(str(item["id"]))
                    waiting.append(project)
                    asyncio.get_running_loop().call_later(RETRY_SECONDS, self.kick)
                    continue
                except Exception:
                    logger.exception("A queued message could not start: it goes back to the queue")
                    self._starting.discard(str(item["id"]))
                    self.requeue(item)
                    waiting.append(project)
                    continue
                except BaseException:  # stopped mid-start: nothing may stay marked as starting
                    self._starting.discard(str(item["id"]))
                    raise
                # Removed only once it started: a stop between the two leaves it in the queue (and the restart
                # pause asks the owner), never lost without a trace (ORC-13).
                self.store.mark_started(str(item["id"]))
                self.store.delete(item["id"])
                self._starting.discard(str(item["id"]))
                self._tell({"type": "queue_started", "item": item, "_run": run})
                self._changed()
                sent = True
        return sent

    def requeue(self, item: dict[str, Any]) -> None:
        """A message taken out to start that never reached its engine: back first in line, waiting for the
        user like after a failed turn, so it is never lost without a trace (C-32)."""
        self.store.add(item, first=True)
        self.store.pause(STOPPED, self._folder(item))
        self._changed()

    # ----- Quota -----

    def _watch_quota(self) -> None:
        self._stop_quota_watch()
        self._quota_watch = asyncio.get_running_loop().create_task(self._wait_for_quota())

    def _stop_quota_watch(self) -> None:
        watch, self._quota_watch = self._quota_watch, None
        if watch is not None:
            watch.cancel()

    async def _wait_for_quota(self) -> None:
        while True:
            await asyncio.sleep(QUOTA_CHECK_SECONDS)
            waiting = [i for i in self.store.items() if self._pause_of(i) == QUOTA]
            if not waiting:
                return
            for item in waiting:
                try:
                    remaining = await self._quota_remaining(item["engine"], item.get("model") or "")
                except Exception:
                    logger.warning("Could not check the quota for the queue", exc_info=True)
                    continue
                if remaining is not None and remaining > QUOTA_BACK_PERCENT:
                    self.store.pause("", self._folder(item))
                    self._changed()
                    self.kick()


ORCHESTRATOR = "orchestrator"  # a message for an orchestration: its `conversation_id` is the orchestration (C-105)


def queue_router(
    queue: PromptQueue, known_engines: Callable[[], set[str]],
    check_folder: Callable[[Path], Awaitable[Path]] | None = None,
    orchestration_folder: Callable[[str], str | None] = lambda _id: None,
) -> APIRouter:
    router = APIRouter(prefix="/queue")

    @router.get("")
    async def read_queue() -> dict[str, Any]:
        return queue.snapshot()

    @router.post("")
    async def add_to_queue(request: QueueRequest) -> dict[str, Any]:
        if request.engine == ORCHESTRATOR:
            # Only a message for an orchestration that exists: a new one starts with its first message, not queued.
            folder = orchestration_folder(request.conversation_id or "")
            if folder is None:
                raise HTTPException(status_code=404, detail="Orchestration not found")
            return queue.add(request.model_copy(update={"workdir": folder}))
        if request.engine not in known_engines():
            raise HTTPException(status_code=400, detail="Unknown engine")
        if request.workdir and check_folder is not None:  # an agent will run there: only an opened project
            await check_folder(Path(request.workdir))
        return queue.add(request)

    @router.delete("")
    async def clear_queue() -> dict[str, Any]:
        return queue.clear()

    @router.delete("/{item_id}")
    async def remove_from_queue(item_id: str) -> dict[str, Any]:
        return queue.remove(item_id)

    @router.patch("/{item_id}")
    async def change_queued(item_id: str, change: QueueChange) -> dict[str, Any]:
        return queue.change(item_id, change)

    @router.post("/resume")
    async def resume_queue() -> dict[str, Any]:
        return queue.resume()

    @router.post("/{item_id}/now")
    async def send_queued_now(item_id: str, request: SendNow | None = None) -> dict[str, Any]:
        return await queue.send_now(item_id, stop=bool(request and request.stop))

    return router
