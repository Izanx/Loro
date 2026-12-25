"""The models Claude Code itself offers, with the names it gives them.

Its `initialize` control request answers with the list of its own model picker. No message is sent to the API, so it
spends no quota and takes a moment.
"""

from __future__ import annotations

import asyncio
import json
import tempfile
import time
from pathlib import Path
from typing import Any

from ..engines import process_group_kwargs, terminate_process_tree
from ..stream_lines import read_line

ANSWER_SECONDS = 10
KEEP_SECONDS = 600
KEEP_FAILURE_SECONDS = 90
_asking = asyncio.Lock()
_kept: dict[tuple[str, int], tuple[float, list[dict[str, Any]]]] = {}  # (program, its date) -> when, its models


def items(catalog: list[Any], efforts: tuple[str, ...]) -> list[dict[str, str]]:
    """Loro's list from Claude's: one entry per model and effort, by the exact model and not by the alias.

    `alias` keeps the short name («opus») that points at that model today, so what was saved with it is recognised.
    """
    found: list[dict[str, str]] = []
    rows = [row for row in catalog if isinstance(row, dict) and row.get("value")]
    names = {str(row.get("resolvedModel") or row["value"]): str(row.get("displayName") or row["value"])
             for row in rows if row["value"] != "default"}
    for row in rows:
        value = str(row["value"])
        model = str(row.get("resolvedModel") or value)
        name = str(row.get("displayName") or value)
        if value == "default":
            found.append({"id": "default", "name": f"{name} · {names.get(model, model)}" if model != value else name})
            continue
        alias = value if value != model else ""
        found.append({"id": model, "name": name, **({"alias": alias} if alias else {})})
        for level in row.get("supportedEffortLevels") or []:
            if level in efforts:
                found.append({"id": f"{model}@{level}", "name": f"{name} ({level})",
                              **({"alias": f"{alias}@{level}"} if alias else {})})
    unique: dict[str, dict[str, str]] = {}
    for item in found:
        unique.setdefault(item["id"], item)
    return list(unique.values())


async def _ask(binary: str) -> list[dict[str, Any]]:
    with tempfile.TemporaryDirectory(prefix="loro-models-") as folder:  # no project: nothing of it is loaded
        proc = await asyncio.create_subprocess_exec(
            binary, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
            "--strict-mcp-config", "--no-session-persistence",
            cwd=folder, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, limit=16 * 1024 * 1024, **process_group_kwargs())
        try:
            assert proc.stdin is not None and proc.stdout is not None
            proc.stdin.write(json.dumps({"type": "control_request", "request_id": "loro-models",
                                         "request": {"subtype": "initialize"}}).encode() + b"\n")
            await proc.stdin.drain()
            async with asyncio.timeout(ANSWER_SECONDS):
                while line := await read_line(proc.stdout):
                    try:
                        message = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(message, dict) and message.get("type") == "control_response":
                        answer = (message.get("response") or {}).get("response") or {}
                        return [m for m in answer.get("models") or [] if isinstance(m, dict)]
            return []
        finally:
            if proc.returncode is None:
                await terminate_process_tree(proc)


async def catalog(binary: str) -> list[dict[str, Any]]:
    """What Claude Code offers now; empty when it could not say. Asked again when the program is updated."""
    try:
        key = (binary, Path(binary).stat().st_mtime_ns)
    except OSError:
        return []
    if (kept := _still_good(key)) is not None:
        return kept
    async with _asking:  # one question at a time: who waited takes the answer of the one before
        if (kept := _still_good(key)) is not None:
            return kept
        try:
            found = await _ask(binary)
        except (OSError, TimeoutError, ValueError):
            found = []
        _kept.clear()
        _kept[key] = (time.monotonic(), found)
        return found


def _still_good(key: tuple[str, int]) -> list[dict[str, Any]] | None:
    kept = _kept.get(key)
    if kept is None:
        return None
    # «It could not say» is kept too, for less: asking again at each page load would make every load wait.
    return kept[1] if time.monotonic() - kept[0] < (KEEP_SECONDS if kept[1] else KEEP_FAILURE_SECONDS) else None
