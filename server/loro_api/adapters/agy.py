"""Antigravity (`agy`) CLI adapter implementing the AgentAdapter protocol."""

from __future__ import annotations

import asyncio
import json
import shutil
import sqlite3
import tempfile
import time
from collections import deque
from collections.abc import AsyncIterator
from contextlib import closing, suppress
from pathlib import Path
from typing import Any

from .. import i18n, project_secrets, subagents, system_limits
from ..agy_conversations import has_conversation
from ..agy_subagents import LaunchLog, TranscriptFollower
from ..agy_transcripts import _find_transcript_path
from ..config import ServerConfig
from ..engine_processes import cmd_script_unsafe, option_value
from ..engines import (
    agy_env,
    agy_question_items,
    extract_send_files,
    generate_smart_title,
    get_cli_conversation_workdir,
    get_desktop_conversation_meta,
    list_recent_conversations,
    marked_environment,
    process_group_kwargs,
    read_conversation_messages,
    search_conversations_content,
    terminate_process_tree,
)
from ..quota_errors import classify_error
from ..stream_lines import LIMIT, read_line
from .agy_ask import AskingAgy
from .approvals import PERMISSION_FULL_CHARS, Approvals
from .base import AgentCapabilities, AgentRunContext

AGY_PRINT_TIMEOUT_SECONDS = 7 * 24 * 3600
AGY_COMMAND_SECONDS = 60  # its own short commands (models, usage, compact, clean): one that hangs is ended
VALID_MODES = frozenset({"auto", "plan", "accept-edits"})
VALID_EFFORTS = frozenset({"low", "medium", "high", "xhigh", "max"})


def model_accepts_effort(model: str) -> bool:
    """agy rejects --effort for models that carry their effort in the id ("...-low") and for its
    own orchestrator models ("gemini-pro-orchestrator*", which have no effort at all)."""
    name = model.strip().lower()
    return "orchestrator" not in name and not any(name.endswith(f"-{e}") for e in VALID_EFFORTS)

_TOOL_ALIASES: dict[str, str] = {
    "write_to_file": "write_file",
    "replace_file_content": "edit_file",
    "multi_replace_file_content": "edit_file",
}


def _normalize_tool_name(raw_name: str) -> str:
    return _TOOL_ALIASES.get(raw_name, raw_name)


def _pb_varint(buf: bytes, pos: int) -> tuple[int, int]:
    val = shift = 0
    while pos < len(buf):
        b = buf[pos]
        pos += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, pos
        shift += 7
    raise ValueError("Truncated varint")


def _pb_fields(buf: bytes) -> dict[int, list[bytes | int]]:
    out: dict[int, list[bytes | int]] = {}
    pos = 0
    while pos < len(buf):
        key, pos = _pb_varint(buf, pos)
        field_no, wire = key >> 3, key & 0x07
        val: bytes | int
        if wire == 0:
            val, pos = _pb_varint(buf, pos)
        elif wire == 1:
            val = int.from_bytes(buf[pos:pos + 8], "little")
            pos += 8
        elif wire == 2:
            ln, pos = _pb_varint(buf, pos)
            val = buf[pos:pos + ln]
            pos += ln
        elif wire == 5:
            val = int.from_bytes(buf[pos:pos + 4], "little")
            pos += 4
        else:
            break
        out.setdefault(field_no, []).append(val)
    return out


def _decode_gen_metadata_usage(blob: bytes) -> tuple[int, int, int]:
    """Extract (input_tokens, output_tokens, cache_read_tokens) from gen_metadata protobuf (1.4.{2,3,5})."""
    inp = out = cache = 0
    try:
        top = _pb_fields(blob)
    except ValueError:
        return 0, 0, 0
    for f1 in top.get(1, []):
        if not isinstance(f1, (bytes, bytearray)):
            continue
        try:
            sub1 = _pb_fields(bytes(f1))
        except ValueError:
            continue
        for f4 in sub1.get(4, []):
            if not isinstance(f4, (bytes, bytearray)):
                continue
            try:
                u = _pb_fields(bytes(f4))
            except ValueError:
                continue
            for v in u.get(2, []):
                if isinstance(v, int):
                    inp += v
            for v in u.get(3, []):
                if isinstance(v, int):
                    out += v
            for v in u.get(5, []):
                if isinstance(v, int):
                    cache += v
    return inp, out, cache


def _agy_child_ids(root_id: str, agy_dir: Path) -> list[str]:
    """BFS all descendant conversation IDs from conversation_summaries.db."""
    sum_db = agy_dir / "conversation_summaries.db"
    if not sum_db.exists():
        return [root_id]
    seen = {root_id}
    queue = deque([root_id])
    ordered = [root_id]
    try:
        conn = sqlite3.connect(sum_db, timeout=2)
    except sqlite3.Error:
        return ordered
    try:
        while queue:
            pid = queue.popleft()
            found: list[str] = []
            for sql in (
                "SELECT conversation_id FROM conversation_summaries WHERE parent_conversation_id = ?",
                "SELECT conversation_id FROM conversation_parents WHERE parent_id = ?",
            ):
                try:
                    found.extend(str(r[0]) for r in conn.execute(sql, (pid,)).fetchall() if r[0])
                except sqlite3.Error:
                    continue
            for cid in found:
                if cid not in seen:
                    seen.add(cid)
                    queue.append(cid)
                    ordered.append(cid)
    finally:
        conn.close()
    return ordered


def read_agy_conversation_usage(
    conversation_id: str | None,
    *,
    agy_dir: Path | None = None,
    include_children: bool = True,
) -> dict[str, int]:
    """Read cumulative token usage (including subagents) from Antigravity's local SQLite DBs."""
    if not conversation_id:
        return {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0, "total_tokens": 0, "subagents": 0}
    root = agy_dir or (Path.home() / ".gemini" / "antigravity-cli")
    cids = _agy_child_ids(conversation_id, root) if include_children else [conversation_id]
    inp = out = cache = 0
    for cid in cids:
        db_path = root / "conversations" / f"{cid}.db"
        if not db_path.exists():
            continue
        try:
            with closing(sqlite3.connect(db_path, timeout=2)) as conn:
                rows = conn.execute("SELECT data FROM gen_metadata").fetchall()
        except sqlite3.Error:
            continue
        for (blob,) in rows:
            if isinstance(blob, (bytes, bytearray)):
                i, o, c = _decode_gen_metadata_usage(bytes(blob))
                inp += i
                out += o
                cache += c
    return {
        "input_tokens": inp,
        "output_tokens": out,
        "cache_read_input_tokens": cache,
        "total_tokens": inp + out,
        "processed_tokens": inp + out + cache,
        "subagents": max(0, len(cids) - 1),
    }


def read_agy_context_tokens(conversation_id: str, agy_dir: Path | None = None) -> int:
    """What the last request of a conversation carried: how full it is."""
    db_path = (agy_dir or Path.home() / ".gemini" / "antigravity-cli") / "conversations" / f"{conversation_id}.db"
    if not db_path.is_file():
        return 0
    try:
        with closing(sqlite3.connect(db_path, timeout=2)) as conn:
            rows = conn.execute("SELECT data FROM gen_metadata ORDER BY rowid DESC LIMIT 5").fetchall()
    except sqlite3.Error:
        return 0
    for (blob,) in rows:
        if isinstance(blob, (bytes, bytearray)):
            inp, out, cache = _decode_gen_metadata_usage(bytes(blob))
            if inp + cache:
                return inp + out + cache
    return 0


def _last_call(brain_dir: Path, cid: str) -> dict[str, Any] | None:
    """What a child conversation did last, from the end of its transcript: its last tool call, or `{}` while it
    thinks; None when there is nothing to tell."""
    transcript = brain_dir / cid / ".system_generated" / "logs" / "transcript.jsonl"
    try:
        size = transcript.stat().st_size
        with transcript.open("rb") as fh:
            if size > 16384:
                fh.seek(size - 16384)
            chunk = fh.read().decode("utf-8", errors="replace")
    except OSError:
        return None
    lines = chunk.splitlines()
    if size > 16384 and lines:
        lines = lines[1:]
    for raw_line in reversed(lines):
        try:
            entry = json.loads(raw_line)
        except json.JSONDecodeError:
            continue
        if not isinstance(entry, dict):
            continue
        tcs = entry.get("tool_calls")
        if isinstance(tcs, list) and tcs and isinstance(tcs[-1], dict):
            return tcs[-1]
        if entry.get("status") == "RUNNING" or entry.get("thinking"):
            return {}
    return None


def _call_view(call: dict[str, Any]) -> dict[str, str]:
    """A child's tool call as the `last_action` of the contract (label in the server's language)."""
    if not call:
        return {"label": i18n.t("Thinking…"), "detail": "", "tool_name": ""}
    tool = _normalize_tool_name(str(call.get("name") or ""))
    raw = call.get("args")
    args: dict[str, Any] = raw if isinstance(raw, dict) else {}
    target = str(args.get("toolSummary") or "").strip().strip('"')
    if not target:
        path = str(args.get("Path") or args.get("AbsolutePath") or "").strip().strip('"')
        target = (Path(path).name or path) if path else str(
            args.get("CommandLine") or args.get("query") or args.get("Role") or "").strip().strip('"')
    return subagents.action_view(tool, target)


def _read_agy_children(cids: list[str], agy_dir: Path | None = None) -> dict[str, dict[str, Any]]:
    """How each child conversation is doing: finished (idle), stopped (killed), its steps and its last action."""
    if not cids:
        return {}
    root = agy_dir or (Path.home() / ".gemini" / "antigravity-cli")
    sum_db = root / "conversation_summaries.db"
    if not sum_db.exists():
        return {}
    try:
        with closing(sqlite3.connect(sum_db, timeout=1.5)) as conn:
            rows = conn.execute(
                "SELECT conversation_id, status, step_count, not_fully_idle, killed FROM conversation_summaries "
                f"WHERE conversation_id IN ({','.join('?' for _ in cids)})",
                tuple(cids),
            ).fetchall()
    except sqlite3.Error:
        return {}
    found: dict[str, dict[str, Any]] = {}
    for cid, status, step_count, not_fully_idle, killed in rows:
        idle = str(status or "") == "CASCADE_RUN_STATUS_IDLE" and not bool(not_fully_idle)
        call = None if idle or killed else _last_call(root / "brain", str(cid))
        found[str(cid)] = {"idle": idle, "killed": bool(killed), "steps": int(step_count or 0),
                           "last_action": _call_view(call) if call is not None else None}
    return found


# A child that went idle without telling its parent: its notice (the report, or why it failed) may be a moment behind.
CHILD_NOTICE_GRACE = 6.0


class _AgySubagents:
    """The subagents of one agy turn, followed in the parent's transcript (`agy_subagents.LaunchLog`) and in the
    children's own conversations. `poll()` returns the `subagent` events of the ones that changed."""

    def __init__(self, runtime: dict[str, Any], transcript: Path | None, *, agy_dir: Path | None = None,
                 clock: Any = time.monotonic) -> None:
        self.log = LaunchLog()
        runtime["subagents"] = self.log.launches
        self.follower = TranscriptFollower(transcript) if transcript is not None else None
        self.agy_dir = agy_dir
        self.clock = clock
        self._sent: dict[str, str] = {}
        self._idle_since: dict[str, float] = {}

    def follow(self, transcript: Path | None) -> None:
        """The conversation got its transcript only now (a new one): read it from the start."""
        if self.follower is None and transcript is not None:
            self.follower = TranscriptFollower(transcript, from_start=True)

    def poll(self) -> tuple[list[dict[str, Any]], str | None]:
        was_running = {s["id"] for s in self.log.running()}
        for entry in self.follower.read() if self.follower else []:
            self.log.feed(entry)
        # Also the ones whose end was just read: their last count of steps still counts.
        working = {self.log.child_of[s["id"]]: s for s in self.log.launches
                   if s["id"] in self.log.child_of and (s["state"] == "running" or s["id"] in was_running)}
        now = self.clock()
        for cid, child in _read_agy_children(list(working), self.agy_dir).items():
            sub = working[cid]
            sub["tool_count"] = child["steps"]
            if sub["state"] != "running":
                pass
            elif child["killed"]:
                subagents.finish(sub, True, i18n.t("Stopped"))
            elif child["idle"]:
                if now - self._idle_since.setdefault(cid, now) >= CHILD_NOTICE_GRACE:
                    subagents.finish(sub, False)
            else:
                self._idle_since.pop(cid, None)
                if child["last_action"] is not None:
                    sub["last_action"] = child["last_action"]
            subagents.refresh_compat(sub)
        return self._changes()

    def close(self, failed: bool) -> list[dict[str, Any]]:
        """The turn ended: what still runs ends with it (failed if the turn was cut)."""
        for sub in self.log.running():
            subagents.finish(sub, failed)
        return self._changes()[0]

    def _changes(self) -> tuple[list[dict[str, Any]], str | None]:
        events = []
        for sub in self.log.launches:
            snapshot = json.dumps(sub, sort_keys=True, default=str)
            if self._sent.get(sub["id"]) != snapshot:
                self._sent[sub["id"]] = snapshot
                events.append({"type": "subagent", **sub})
        if not events:
            return [], None
        running = len(self.log.running())
        if running:
            return events, i18n.t("One subagent still working") if running == 1 else i18n.t(
                "{} subagents still working", running)
        done = len(self.log.launches)
        return events, i18n.t("One subagent finished") if done == 1 else i18n.t("{} subagents finished", done)


def _parse_json_field(val: Any) -> Any:
    if isinstance(val, str):
        stripped = val.strip()
        if stripped.startswith("[") or stripped.startswith("{"):
            try:
                return json.loads(stripped)
            except Exception:
                return val
    return val


async def _finish(proc: asyncio.subprocess.Process) -> tuple[bytes, bytes]:
    """What one of agy's short commands wrote; one that hangs, or that nobody waits for any more, is ended."""
    try:
        return await asyncio.wait_for(proc.communicate(), AGY_COMMAND_SECONDS)
    except TimeoutError:
        raise RuntimeError(i18n.t("{} exceeded the time limit.", "Antigravity")) from None
    finally:
        if proc.returncode is None:
            await terminate_process_tree(proc)


class AgyAdapter:
    """Adapter for Google Antigravity CLI (`agy`)."""

    engine_id = "agy"
    display_name = "Antigravity (agy)"
    capabilities = AgentCapabilities(
        supports_streaming=True,
        supports_conversations=True,
        supports_models=True,
        supports_quotas=True,
        supports_subagents=True,
        supports_artifacts=True,
        supports_diff_revert=True,
        supports_interactive_permissions=True,
        read_only_mode=True,
    )

    def is_available(self, cfg: ServerConfig) -> bool:
        return bool(shutil.which(cfg.engine("agy").bin) or Path(cfg.engine("agy").bin).is_file())

    async def list_conversations(self, cfg: ServerConfig, limit: int = 30) -> list[dict[str, str]]:
        return await list_recent_conversations(cfg, limit=limit)

    async def conversation_workdir(self, cfg: ServerConfig, conversation_id: str) -> str | None:
        found = get_cli_conversation_workdir(conversation_id) or get_desktop_conversation_meta(conversation_id).get("workdir")
        return found or None

    async def has_conversation(self, cfg: ServerConfig, conversation_id: str) -> bool:
        return await asyncio.to_thread(has_conversation, conversation_id)

    async def read_messages(
        self,
        cfg: ServerConfig,
        conversation_id: str,
        download_registry: dict[str, Path],
        limit: int = 120,
    ) -> list[dict[str, Any]]:
        return await asyncio.to_thread(
            read_conversation_messages, conversation_id, download_registry, limit=limit
        )

    def search_conversations(
        self,
        query: str,
        conversations: list[dict[str, Any]],
        limit: int = 30,
    ) -> list[dict[str, Any]]:
        return search_conversations_content(query, conversations, limit=limit)

    async def list_models(self, cfg: ServerConfig) -> list[dict[str, str]]:
        try:
            proc = await asyncio.create_subprocess_exec(
                cfg.engine("agy").bin,
                "models",
                env=agy_env(),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                **process_group_kwargs(),
            )
            out_b, err_b = await _finish(proc)
        except FileNotFoundError:
            return []
        if proc.returncode != 0:
            raise RuntimeError(err_b.decode("utf-8", errors="replace").strip() or "agy models failed")
        parsed: list[dict[str, str]] = []
        for line in out_b.decode("utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line or line.startswith("Fetching"):
                continue
            if "\t" in line:
                mid, name = line.split("\t", 1)
                parsed.append({"id": mid.strip(), "name": name.strip()})
            else:
                parts = line.split(None, 1)
                if parts:
                    parsed.append({"id": parts[0], "name": parts[1] if len(parts) > 1 else parts[0]})
        return parsed

    async def get_usage(self, cfg: ServerConfig) -> list[dict[str, Any]]:
        try:
            proc = await asyncio.create_subprocess_exec(
                cfg.engine("agy").bin,
                "usage",
                env=agy_env(),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                **process_group_kwargs(),
            )
            out_b, err_b = await _finish(proc)
        except FileNotFoundError:
            return []
        if proc.returncode != 0:
            raise RuntimeError(err_b.decode("utf-8", errors="replace").strip() or "agy usage failed")
        quotas: list[dict[str, Any]] = []
        for line in out_b.decode("utf-8", errors="replace").splitlines():
            parts = [p.strip() for p in line.split("\t")]
            if len(parts) >= 3:
                pct_str = parts[2].rstrip("%")
                try:
                    pct = int(pct_str)
                except ValueError:
                    pct = 0
                quotas.append({
                    "group": parts[0],
                    "window": parts[1],
                    "remaining_percent": pct,
                    "reset_at": parts[3] if len(parts) > 3 else "",
                })
        return quotas

    async def compact_conversation(
        self,
        cfg: ServerConfig,
        conversation_id: str | None = None,
    ) -> dict[str, Any]:
        cmd = [cfg.engine("agy").bin, "conversations", "compact", "--yes"]
        if conversation_id:
            cmd.append(conversation_id)
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            env=agy_env(),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            **process_group_kwargs(),
        )
        out_b, err_b = await _finish(proc)
        output = (out_b + b"\n" + err_b).decode("utf-8", errors="replace").strip()
        if proc.returncode != 0:
            raise RuntimeError(output or "compact failed")
        return {"ok": True, "output": output}

    async def delete_conversation(
        self,
        cfg: ServerConfig,
        conversation_id: str,
    ) -> dict[str, Any]:
        safe_id = Path(conversation_id).name
        proc = await asyncio.create_subprocess_exec(
            cfg.engine("agy").bin,
            "conversations",
            "clean",
            "--yes",
            safe_id,
            env=agy_env(),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            **process_group_kwargs(),
        )
        out_b, err_b = await _finish(proc)
        output = (out_b + b"\n" + err_b).decode("utf-8", errors="replace").strip()
        if proc.returncode != 0:
            raise RuntimeError(output or "clean failed")
        return {"ok": True, "deleted": safe_id, "output": output}

    async def stream_prompt(
        self,
        ctx: AgentRunContext,
        prompt: str,
        model: str | None = None,
        mode: str | None = None,
        effort: str | None = None,
        workdir: str | None = None,
        conversation_id: str | None = None,
        file_paths: list[Path] | None = None,
        file_suffix: str = "",
    ) -> AsyncIterator[dict[str, Any]]:
        cfg = ctx.cfg
        runtime = ctx.runtime
        async with ctx.exec_lock:
            if runtime.get("cancel_requested"):  # SRV84-01: Stop came in while the turn was still being prepared
                yield {"type": "cancelled", "message": i18n.t("Run cancelled")}
                return
            runtime["cancel_requested"] = False
            async with ctx.state_lock:
                state = ctx.load_state()

            settings = cfg.engine("agy")
            resolved_model = option_value(model or state.get("model") or settings.default_model) or option_value(settings.default_model)
            resolved_mode = (mode or state.get("mode", "auto")).strip()
            resolved_effort = (effort or state.get("effort") or settings.default_effort or "medium").strip()
            resolved_workdir = workdir or state["workdir"] or cfg.default_workdir
            if not Path(resolved_workdir).is_dir():
                resolved_workdir = cfg.default_workdir

            conv_id = conversation_id if conversation_id is not None else state.get("conversation_id")
            desktop_context_prefix = ""
            if conv_id:
                safe_cid = Path(conv_id).name
                cli_conv_dir = Path.home() / ".gemini" / "antigravity-cli" / "conversations"
                cli_exists = (cli_conv_dir / f"{safe_cid}.pb").is_file() or (
                    cli_conv_dir / f"{safe_cid}.db"
                ).is_file()
                if not cli_exists:
                    hist = await asyncio.to_thread(
                        read_conversation_messages, safe_cid, ctx.download_registry, 8
                    )
                    if hist:
                        lines_ctx: list[str] = []
                        for m in hist:
                            who = i18n.t("User") if m.get("role") == "user" else i18n.t("Assistant")
                            snippet = (m.get("text") or "").strip()[:600]
                            if snippet:
                                lines_ctx.append(f"{who}: {snippet}")
                        if lines_ctx:
                            desktop_context_prefix = (
                                "[Contexto previo de la conversación en Antigravity Desktop]\n"
                                + "\n".join(lines_ctx)
                                + "\n\n[Nuevo mensaje del usuario]\n"
                            )
                    conv_id = None

            # Approvals go through the phone in safe mode or when the owner asked for them.
            safe_mode = bool(state.get("safe_mode", False)) or settings.permission == "ask"
            # A turn with nobody to ask (the principal, a capability test) only reads, as in Claude and Codex.
            silent = bool(ctx.extra.get("detached")) and not ctx.extra.get("asks_owner")
            asking = safe_mode and not silent
            if safe_mode and silent:
                resolved_mode = "plan"
            wrapped = f"{ctx.system_wrapper}{desktop_context_prefix}{prompt}{file_suffix}"
            cmd = [
                cfg.engine("agy").bin,
                "-p",
                wrapped,
                "--output-format",
                "stream-json",
                "--model",
                resolved_model,
                # The CLI's own cap counts the whole turn: set it far away; Loro only cuts on silence.
                "--print-timeout",
                f"{AGY_PRINT_TIMEOUT_SECONDS}s",
            ]
            if not safe_mode:
                cmd.append("--dangerously-skip-permissions")
            if resolved_mode in VALID_MODES:
                cmd.extend(["--mode", resolved_mode])
            # Model ids like "claude-sonnet-5-5-low" already carry their effort; a different
            # --effort makes agy reject the turn ("conflicts with --effort=medium").
            effort_sent = resolved_effort if resolved_effort in VALID_EFFORTS and model_accepts_effort(resolved_model) else None
            if effort_sent:
                cmd.extend(["--effort", resolved_effort])
            if settings.sandbox:
                cmd.append("--sandbox")
            if conv_id and option_value(conv_id):
                cmd.extend(["--conversation", conv_id])
            if asking:  # `agy -p` cannot ask: the same turn goes through `agy acp`, which can
                cmd = [cfg.engine("agy").bin, "acp", *(["--sandbox"] if settings.sandbox else [])]

            if cmd_script_unsafe(cmd):  # `agy.cmd` would run what the text says (MP84-05)
                yield {"type": "error", "message": i18n.t("This Antigravity is a .cmd launcher, which cannot receive the message safely. Install the agy.exe version.")}
                return

            # stderr goes to a file, not a pipe nobody reads until the end: a chatty agy would fill the pipe and stall.
            stderr_file = tempfile.TemporaryFile()  # noqa: SIM115 -- closed in the `finally` below
            try:
                marked, mark = marked_environment(project_secrets.environment(resolved_workdir, agy_env()))
                launch, environment = system_limits.wrap(cmd, resolved_workdir, self.engine_id, marked)
                proc = await asyncio.create_subprocess_exec(
                    *launch,
                    cwd=resolved_workdir,
                    env=environment,
                    stdin=asyncio.subprocess.PIPE if asking else asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=stderr_file,
                    limit=LIMIT,
                    **process_group_kwargs(),
                )
            except OSError as exc:  # the program is gone, or the prompt is longer than the system allows in argv (ORC-12)
                stderr_file.close()
                yield {"type": "error", "message": i18n.t("Could not start agy: {}", exc)}
                return
            ctx.set_active_process(proc, self.engine_id, sweep=mark)
            runtime["active_stdin"] = proc.stdin if asking else None
            approvals = Approvals(runtime)
            acp = AskingAgy(proc, wrapped, workdir=resolved_workdir, model=resolved_model, effort=effort_sent,
                            mode=resolved_mode, conversation=conv_id if conv_id and option_value(conv_id) else None,
                            ) if asking else None
            runtime["running"] = True
            runtime["conversation_id"] = conv_id
            runtime["prompt"] = prompt
            runtime["status"] = "Pensando…"
            runtime["text"] = ""
            runtime["steps"] = []
            runtime["checklist"] = []
            runtime["questions"] = []
            runtime["artifacts"] = []
            # Its subagents are read from what agy writes down (one id each, from launch to end).
            team = _AgySubagents(runtime, _find_transcript_path(conv_id) if conv_id else None)

            turn_started_mono = time.monotonic()
            silence_limit = cfg.engine("agy").timeout_seconds + 15
            last_line_mono = turn_started_mono
            last_subagent_poll = 0.0
            pre_db_usage = await asyncio.to_thread(read_agy_conversation_usage, conv_id) if conv_id else None
            result_cid: str | None = conv_id
            accumulated_text = ""
            final_usage: dict[str, Any] = {}
            got_result = False

            read_task: asyncio.Task[bytes] | None = None
            try:
                assert proc.stdout is not None
                while True:
                    if read_task is None:
                        read_task = asyncio.create_task(acp.read_line() if acp else read_line(proc.stdout))
                    done_tasks, _ = await asyncio.wait({read_task}, timeout=1.5)
                    now_mono = time.monotonic()
                    for asked in approvals.progress():  # an answer that arrived, or the next request in line
                        yield asked
                    if result_cid and now_mono - last_subagent_poll >= 1.4:
                        last_subagent_poll = now_mono
                        team.follow(_find_transcript_path(result_cid))
                        changed_subs, summary = await asyncio.to_thread(team.poll)
                        if changed_subs:  # its subagents are working: not stuck
                            last_line_mono = now_mono
                        for sub_ev in changed_subs:
                            yield {"type": "subagent", **sub_ev}
                        if summary:
                            runtime["status"] = summary
                            yield {"type": "status", "state": "subagents", "detail": summary}
                    if not done_tasks:
                        if runtime.get("pending_permission_id"):
                            # The user may take as long as they like to answer; a request nobody can see is
                            # cancelled by whoever runs the turn (chat or background), not by this limit.
                            last_line_mono = now_mono
                            continue
                        if now_mono - last_line_mono > silence_limit:
                            raise TimeoutError
                        continue
                    last_line_mono = now_mono
                    line_b = read_task.result()
                    read_task = None
                    if not line_b:
                        break
                    line = line_b.decode("utf-8", errors="replace").strip()
                    if not line:
                        continue
                    try:
                        ev = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(ev, dict):  # a line that is JSON but not an event (a number, a list): not for us
                        continue

                    ev_type = ev.get("event")
                    if ev_type == "permission_request" and acp:
                        req_id = str(ev.get("request_id") or ev.get("id") or "")
                        tool = _normalize_tool_name(str(ev.get("tool_name") or ev.get("tool") or "tool"))
                        detail_full = str(ev.get("detail") or "")[:PERMISSION_FULL_CHARS]  # the whole command is seen before saying yes
                        detail = detail_full[:300]
                        title = (i18n.t("Allow running a command") if tool == "run_command" else
                                 i18n.t("Allow changing files") if tool in ("write_file", "edit_file") else
                                 i18n.t("Allow {}", tool))
                        shown = approvals.ask(req_id, tool, detail, title, acp.reply(req_id),
                                              {"full": detail_full} if len(detail_full) > 300 else None)
                        if shown is not None:
                            yield shown
                    elif ev_type == "init":
                        result_cid = ev.get("conversation_id") or result_cid
                        runtime["conversation_id"] = result_cid
                        yield {
                            "type": "init",
                            "conversation_id": result_cid,
                            "model": resolved_model,
                            "workdir": resolved_workdir,
                        }
                    elif ev_type == "step_update":
                        su = ev.get("step_update") or {}
                        step_type = su.get("step_type", "")
                        step_state = su.get("state", "")
                        delta = su.get("text_delta") or ""
                        if step_type == "agent_response" and delta:
                            accumulated_text += delta
                            runtime["text"] = accumulated_text
                            runtime["status"] = ""
                            yield {"type": "delta", "text": delta}
                        elif step_type and step_type not in (
                            "user_input",
                            "system_message",
                            "ephemeral_message",
                            "checkpoint",
                            "planner_response",
                        ):
                            t_info = su.get("tool_info") or {}
                            raw_tool_name = su.get("tool_name") or t_info.get("name") or ""
                            t_name = _normalize_tool_name(raw_tool_name)
                            if t_name in ("system_message", "agent_response", "ephemeral_message"):
                                continue
                            params = t_info.get("parameters") or {}
                            detail = (
                                params.get("CommandLine")
                                or params.get("Path")
                                or params.get("query")
                                or params.get("Url")
                                or params.get("Role")
                                or params.get("role")
                                or su.get("text_delta")
                                or ""
                            )
                            if not detail and params:
                                detail = ", ".join(f"{k}={v}" for k, v in list(params.items())[:2])
                            raw_out = (t_info.get("output") or "").strip()
                            out_snip = raw_out[-8000:]
                            runtime["status"] = t_name or step_type
                            if step_type == "thinking" and not t_name:
                                if detail:
                                    s_steps = runtime["steps"]
                                    if s_steps and s_steps[-1].get("kind") == "thought":
                                        s_steps[-1]["text"] = (s_steps[-1]["text"] + str(detail))[:600]
                                    else:
                                        s_steps.append({"kind": "thought", "text": str(detail)[:600]})
                            elif t_name and t_name not in ("system_message", "agent_response"):
                                s_steps = runtime["steps"]
                                if not (
                                    s_steps
                                    and s_steps[-1].get("kind") == "tool"
                                    and s_steps[-1].get("tool_name") == t_name
                                    and s_steps[-1].get("detail") == str(detail)[:220]
                                ):
                                    s_steps.append(
                                        {"kind": "tool", "tool_name": t_name, "detail": str(detail)[:220]}
                                    )
                            steps_val = _parse_json_field(params.get("steps"))
                            qs_val = _parse_json_field(params.get("questions"))
                            if (t_name == "update_steps" or (t_name in ("", "unknown") and isinstance(steps_val, list))) and isinstance(steps_val, list):
                                chk = [
                                    {
                                        "title": str(s.get("title") or ""),
                                        "status": str(s.get("status") or "pending"),
                                    }
                                    for s in steps_val
                                    if isinstance(s, dict) and s.get("title")
                                ]
                                runtime["checklist"] = chk
                                yield {"type": "checklist", "steps": chk}
                            elif (t_name == "ask_question" or (t_name in ("", "unknown") and isinstance(qs_val, list))) and isinstance(qs_val, list):
                                qs = agy_question_items(qs_val)
                                if qs:
                                    runtime["questions"] = qs
                                    yield {"type": "question", "questions": qs}
                            elif t_name == "write_file":
                                wpath = str(params.get("Path") or "").strip()
                                if wpath.endswith(".md") and ".gemini" in Path(wpath).parts:
                                    arts = list(runtime.get("artifacts") or [])
                                    if not any(a["path"] == wpath for a in arts):
                                        art = {"path": wpath, "name": Path(wpath).name}
                                        arts.append(art)
                                        runtime["artifacts"] = arts
                                        yield {"type": "artifact", **art}
                            yield {
                                "type": "status",
                                "state": step_type,
                                "step_state": step_state,
                                "step_index": su.get("step_index"),
                                "tool_name": t_name,
                                "detail": str(detail)[:220],
                                "output": out_snip,
                                "command": str(params.get("CommandLine") or ""),
                                "paths": [str(params["Path"])] if params.get("Path") else [],
                                "exit_code": t_info.get("exit_code") if isinstance(t_info.get("exit_code"), int) else None,
                            }
                    elif ev_type == "result":
                        if runtime["cancel_requested"]:  # agy tells its own Stop as an error: the end below says it
                            continue
                        got_result = True
                        res = ev.get("result") or {}
                        result_cid = res.get("conversation_id") or result_cid
                        final_usage = res.get("usage") or {}
                        resp_text = (res.get("response") or accumulated_text).strip()
                        failure = str(res.get("error") or "")
                        # A limit or an expired login ends the turn even after some words: the card says what to do.
                        if res.get("status") == "ERROR" and (not resp_text or classify_error(failure) in {"quota", "auth"}):
                            yield {"type": "error", "message": failure or "Error en agy"}
                        else:
                            async with ctx.state_lock:
                                st = ctx.load_state()
                                # Detached turns (orchestrator children) keep the user's session as is.
                                detached = bool(ctx.extra.get("detached"))
                                if not detached:
                                    st["model"] = resolved_model
                                    st["mode"] = resolved_mode
                                    st["effort"] = resolved_effort
                                    st["workdir"] = resolved_workdir
                                    ctx.add_recent_workdir(st, resolved_workdir)
                                if result_cid:
                                    if not detached:
                                        st["conversation_id"] = result_cid
                                    custom_titles = dict(st.get("custom_titles") or {})
                                    if result_cid not in custom_titles:
                                        custom_titles[result_cid] = generate_smart_title(prompt)
                                        st["custom_titles"] = custom_titles
                                if result_cid:
                                    post_db = await asyncio.to_thread(read_agy_conversation_usage, result_cid)
                                    base = pre_db_usage or {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0}
                                    d_in = max(0, post_db["input_tokens"] - base.get("input_tokens", 0))
                                    d_out = max(0, post_db["output_tokens"] - base.get("output_tokens", 0))
                                    d_cache = max(0, post_db["cache_read_input_tokens"] - base.get("cache_read_input_tokens", 0))
                                    if d_in + d_out + d_cache > 0:
                                        final_usage = {
                                            **final_usage,
                                            "input_tokens": d_in,
                                            "output_tokens": d_out,
                                            "cache_read_input_tokens": d_cache,
                                            "new_tokens": d_in + d_out,
                                            "total_tokens": d_in + d_out,
                                            "processed_tokens": d_in + d_out + d_cache,
                                            "subagents": post_db.get("subagents", 0),
                                        }
                                if final_usage and "new_tokens" not in final_usage:
                                    f_in = int(final_usage.get("input_tokens") or 0)
                                    f_out = int(final_usage.get("output_tokens") or 0)
                                    f_cache = int(final_usage.get("cache_read_input_tokens") or final_usage.get("cache_read_tokens") or 0)
                                    f_new = int(final_usage.get("total_tokens") or (f_in + f_out))
                                    final_usage["new_tokens"] = f_new
                                    final_usage["processed_tokens"] = max(f_new, f_new + f_cache)
                                if not detached:
                                    st["turns"] = int(st.get("turns", 0)) + 1
                                    st["total_tokens"] = int(st.get("total_tokens", 0)) + int(
                                        final_usage.get("total_tokens", 0)
                                    )
                                ctx.save_state(st)
                            if result_cid:
                                carried = await asyncio.to_thread(read_agy_context_tokens, result_cid)
                                if carried:
                                    final_usage = {**final_usage, "context_tokens": carried}
                            clean_resp, out_attachments = extract_send_files(
                                resp_text, ctx.download_registry
                            )
                            if result_cid:
                                team.follow(_find_transcript_path(result_cid))
                                changed_subs, _ = await asyncio.to_thread(team.poll)
                                changed_subs += team.close(False)
                                for sub_ev in changed_subs:
                                    yield {"type": "subagent", **sub_ev}
                                runtime["unread_cids"].add(result_cid)
                            yield {
                                "type": "done",
                                "conversation_id": result_cid,
                                "response": clean_resp,
                                "attachments": out_attachments,
                                "usage": final_usage,
                                "duration_seconds": round(max(0.1, time.monotonic() - turn_started_mono), 1),
                            }

                rc = await proc.wait()
                if not got_result:  # the turn ends without its answer: its subagents end with it
                    for sub_ev in team.close(runtime["cancel_requested"] or rc != 0):
                        yield sub_ev
                if runtime["cancel_requested"]:
                    yield {"type": "cancelled", "message": i18n.t("Run cancelled")}
                elif not got_result:
                    stderr_str = ""
                    stderr_file.seek(0)
                    stderr_str = stderr_file.read(64 * 1024).decode("utf-8", errors="replace").strip()
                    if rc != 0:
                        yield {"type": "error", "message": stderr_str or f"agy exited with code {rc}"}
                    else:
                        clean_acc, out_attachments = extract_send_files(
                            accumulated_text.strip(), ctx.download_registry
                        )
                        yield {
                            "type": "done",
                            "conversation_id": result_cid,
                            "response": clean_acc,
                            "attachments": out_attachments,
                            "usage": final_usage,
                        }
            except TimeoutError:
                await terminate_process_tree(proc)
                for sub_ev in team.close(True):
                    yield sub_ev
                yield {"type": "error", "message": i18n.t("Timed out ({}s)", cfg.engine('agy').timeout_seconds)}
            finally:
                # The consumer may close the generator (quota cap, cancelled task): agy and what it started must go too.
                await terminate_process_tree(proc)
                stderr_file.close()
                if read_task is not None and not read_task.done():
                    read_task.cancel()
                    with suppress(asyncio.CancelledError):
                        await read_task
                runtime["running"] = False
                runtime["active_stdin"] = None
                runtime["pending_permission_id"] = None
                runtime["pending_permission_nonce"] = None
                if runtime["active_proc"] is proc:
                    runtime["active_proc"] = None
