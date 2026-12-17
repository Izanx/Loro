"""Metrics for this server and processes observed under its engine launches."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Any

import psutil

MEMORY_WARNING_BYTES = 2 * 1024**3


@dataclass
class EngineProcess:
    process: psutil.Process
    engine: str
    conversation_id: str | None
    runtime: dict[str, Any] | None

    @property
    def in_turn(self) -> bool:
        return getattr((self.runtime or {}).get("active_proc"), "pid", None) == self.process.pid

    def live(self) -> bool:
        return self.process.is_running() and self.process.status() != psutil.STATUS_ZOMBIE


class EngineProcesses:
    def __init__(self) -> None:
        self.server = psutil.Process()
        self.server.cpu_percent()
        self.roots: dict[int, EngineProcess] = {}
        self.children: dict[int, tuple[psutil.Process, EngineProcess]] = {}

    def record(self, proc: asyncio.subprocess.Process, engine: str, runtime: dict[str, Any]) -> None:
        """Called only where an adapter starts a turn process."""
        try:
            process = psutil.Process(proc.pid)
            if process.ppid() == self.server.pid and proc.returncode is None:
                process.cpu_percent()
                self.roots[proc.pid] = EngineProcess(process, engine, runtime.get("conversation_id"), runtime)
        except (psutil.Error, OSError):
            pass  # short-lived engines may already be gone

    def refresh(self) -> None:
        """Prune dead identities and remember descendants while their ancestry is verifiable."""
        for pid, row in list(self.roots.items()):
            try:
                if not row.live():
                    self.roots.pop(pid, None)
                    continue
                if row.in_turn and row.runtime is not None:
                    row.conversation_id = row.runtime.get("conversation_id") or row.conversation_id
                    for child in row.process.children(recursive=True):
                        previous = self.children.get(child.pid)
                        if previous is None or previous[1].process != child:
                            child.cpu_percent()
                            self.children[child.pid] = (row.process, EngineProcess(child, row.engine, row.conversation_id, None))
                        else:
                            previous[1].conversation_id = row.conversation_id
                else:
                    row.runtime = None
            except (psutil.NoSuchProcess, psutil.ZombieProcess):
                self.roots.pop(pid, None)
            except (psutil.Error, OSError):
                continue
        for pid, (_, row) in list(self.children.items()):
            try:
                if not row.live():
                    self.children.pop(pid, None)
            except (psutil.NoSuchProcess, psutil.ZombieProcess):
                self.children.pop(pid, None)
            except (psutil.Error, OSError):
                continue

    def busy(self) -> bool:
        return any(row.in_turn for row in self.roots.values())

    def snapshot(self, owner: bool, busy: bool) -> dict[str, Any]:
        self.refresh()

        def metrics(proc: psutil.Process) -> dict[str, Any]:
            return {"rss_bytes": proc.memory_info().rss, "cpu_percent": proc.cpu_percent()}

        engines = []
        blocked = busy or self.busy()
        rows: list[tuple[EngineProcess, bool | None, bool]] = [(row, row.in_turn, True) for row in self.roots.values()]
        for parent, child in self.children.values():
            if child.process.pid in self.roots:
                continue
            root = self.roots.get(parent.pid)
            # A descendant can outlive the engine; its own protocol and usage are unknown.
            rows.append((child, True if root and root.process == parent and root.in_turn else None, False))
        for row, in_turn, managed in rows:
            try:
                started = row.process.create_time()
                engines.append({
                    **metrics(row.process), "pid": row.process.pid, "engine": row.engine,
                    "conversation_id": row.conversation_id, "started_at": started,
                    "uptime_seconds": int(max(0, time.time() - started)), "in_turn": in_turn,
                    "can_restart": owner and managed and not blocked,
                })
            except (psutil.Error, OSError):
                continue
        server = metrics(self.server)
        return {
            "server": server, "engines": sorted(engines, key=lambda row: row["pid"]),
            "memory_warning_bytes": MEMORY_WARNING_BYTES,
        }
