"""Antigravity (`agy`) CLI adapter implementing the AgentAdapter protocol."""

from __future__ import annotations

import asyncio
import json
import shutil
import sqlite3
import tempfile
import time
import uuid
from collections import deque
from collections.abc import AsyncIterator
from contextlib import suppress
from datetime import datetime
from pathlib import Path
from typing import Any

from .. import i18n, project_secrets, subagents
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
    process_group_kwargs,
    read_conversation_messages,
    search_conversations_content,
    subprocess_kwargs,
    terminate_process_tree,
)
from ..quota_errors import classify_error
from .base import AgentCapabilities, AgentRunContext

AGY_PRINT_TIMEOUT_SECONDS = 7 * 24 * 3600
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
            conn = sqlite3.connect(db_path, timeout=2)
            rows = conn.execute("SELECT data FROM gen_metadata").fetchall()
            conn.close()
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
        conn = sqlite3.connect(db_path, timeout=2)
        rows = conn.execute("SELECT data FROM gen_metadata ORDER BY rowid DESC LIMIT 5").fetchall()
        conn.close()
    except sqlite3.Error:
        return 0
    for (blob,) in rows:
        if isinstance(blob, (bytes, bytearray)):
            inp, out, cache = _decode_gen_metadata_usage(bytes(blob))
            if inp + cache:
                return inp + out + cache
    return 0


def _parse_iso_epoch(raw: str) -> float | None:
    text = (raw or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = f"{text[:-1]}+00:00"
    try:
        return datetime.fromisoformat(text).timestamp()
    except ValueError:
        return None


def _format_transcript_action(tc: dict[str, Any]) -> str:
    t_name = _normalize_tool_name(str(tc.get("name") or ""))
    raw_args = tc.get("args")
    args: dict[str, Any] = raw_args if isinstance(raw_args, dict) else {}
    target = str(args.get("toolSummary") or "").strip()
    if not target:
        raw_path = str(args.get("Path") or "").strip()
        raw_cmd = str(args.get("CommandLine") or "").strip()
        raw_query = str(args.get("query") or args.get("Role") or "").strip()
        if raw_path:
            target = Path(raw_path).name or raw_path
        elif raw_cmd:
            target = raw_cmd[:60]
        elif raw_query:
            target = raw_query[:60]
    labels = {
        "read_file": "Leyendo",
        "edit_file": "Editando",
        "write_file": "Escribiendo",
        "run_command": "Ejecutando",
        "search_web": "Buscando",
        "send_message": "Respondiendo",
        "invoke_subagent": "Lanzando",
    }
    if t_name in labels:
        base = labels[t_name]
        return f"{base} {target}"[:90] if (target and t_name != "send_message") else base
    if target:
        return f"{t_name}: {target}"[:90]
    return t_name or "Trabajando…"


def _read_transcript_last_action(brain_dir: Path, cid: str) -> str:
    transcript = brain_dir / cid / ".system_generated" / "logs" / "transcript.jsonl"
    if not transcript.exists():
        return ""
    try:
        size = transcript.stat().st_size
        with transcript.open("rb") as fh:
            if size > 16384:
                fh.seek(size - 16384)
            chunk = fh.read().decode("utf-8", errors="replace")
    except OSError:
        return ""
    lines = chunk.splitlines()
    if size > 16384 and lines:
        lines = lines[1:]
    for raw_line in reversed(lines):
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        try:
            entry = json.loads(raw_line)
        except json.JSONDecodeError:
            continue
        if not isinstance(entry, dict):
            continue
        tcs = entry.get("tool_calls")
        if isinstance(tcs, list) and tcs and isinstance(tcs[-1], dict):
            return _format_transcript_action(tcs[-1])
        if entry.get("status") == "RUNNING" or entry.get("thinking"):
            return "Pensando…"
    return ""


def _read_agy_subagents(
    root_id: str,
    *,
    agy_dir: Path | None = None,
    turn_started_epoch: float | None = None,
    known_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Read live child subagent state from conversation_summaries.db and their transcript logs."""
    if not root_id:
        return []
    root = agy_dir or (Path.home() / ".gemini" / "antigravity-cli")
    child_ids = [cid for cid in _agy_child_ids(root_id, root) if cid != root_id]
    if not child_ids:
        return []
    sum_db = root / "conversation_summaries.db"
    if not sum_db.exists():
        return []
    placeholders = ",".join("?" for _ in child_ids)
    try:
        conn = sqlite3.connect(sum_db, timeout=1.5)
        rows = conn.execute(
            f"SELECT conversation_id, title, agent_name, status, step_count, not_fully_idle, killed, last_modified_time "
            f"FROM conversation_summaries WHERE conversation_id IN ({placeholders}) ORDER BY last_modified_time ASC",
            tuple(child_ids),
        ).fetchall()
        conn.close()
    except sqlite3.Error:
        return []
    known = known_ids or set()
    brain_dir = root / "brain"
    results: list[dict[str, Any]] = []
    for cid, title, agent_name, status, step_count, not_fully_idle, killed, lmt in rows:
        cid_str = str(cid or "")
        if not cid_str:
            continue
        done = bool(killed) or (str(status or "") == "CASCADE_RUN_STATUS_IDLE" and not bool(not_fully_idle))
        if turn_started_epoch is not None and cid_str not in known and done:
            mod_epoch = _parse_iso_epoch(str(lmt or ""))
            if mod_epoch is not None and mod_epoch < turn_started_epoch - 2.0:
                continue
        type_name = str(agent_name or "").strip()
        role_base = str(title or "").strip() or type_name or "Subagente"
        detail = "Completado" if done else (_read_transcript_last_action(brain_dir, cid_str) or "Trabajando…")
        results.append({
            "id": cid_str,
            "role": role_base,
            "type_name": type_name,
            "done": done,
            "detail": detail,
            "step_count": int(step_count or 0),
            **({"state": "failed"} if killed else {}),
        })
    return results


def _sync_subagents(
    runtime: dict[str, Any],
    discovered: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], str | None]:
    """Reconcile runtime['subagents'] with DB snapshots and return (changed_events, status_summary)."""
    subs: list[dict[str, Any]] = [dict(s) for s in (runtime.get("subagents") or [])]
    changed: list[dict[str, Any]] = []
    any_change = False

    for item in discovered:
        cid = item["id"]
        target = next((s for s in subs if s.get("id") == cid), None)
        if target is None:
            target = next(
                (
                    s for s in subs
                    if str(s.get("id") or "").startswith("step:")
                    and (not item["type_name"] or not s.get("type_name") or s.get("type_name") == item["type_name"])
                ),
                None,
            )
        if target is None:
            new_entry = subagents.normalise_legacy(dict(item))
            subs.append(new_entry)
            changed.append(dict(new_entry))
            any_change = True
        else:
            prev = dict(target)
            target["id"] = cid
            if not target.get("role") or target.get("role") in ("Subagente", item["type_name"]):
                target["role"] = item["role"]
                target["base_role"] = item["role"]
            if item["type_name"]:
                target["type_name"] = item["type_name"]
            target["done"] = item["done"]
            target["detail"] = item["detail"]
            target["step_count"] = item["step_count"]
            subagents.normalise_legacy(target, failed=item.get("state") == "failed")
            if target != prev:
                changed.append(dict(target))
                any_change = True

    if not any_change:
        return [], None

    # Disambiguate identical generic roles (e.g. multiple parallel "self" or "Subagente" workers).
    counts: dict[str, int] = {}
    for s in subs:
        base = str(s.get("base_role") or s.get("role") or "Subagente")
        s["base_role"] = base
        counts[base] = counts.get(base, 0) + 1
    seen_idx: dict[str, int] = {}
    for s in subs:
        base = s["base_role"]
        if counts[base] > 1:
            seen_idx[base] = seen_idx.get(base, 0) + 1
            numbered = f"{base} {seen_idx[base]}"
            if s.get("role") != numbered:
                s["role"] = numbered
                if not any(c.get("id") == s.get("id") for c in changed):
                    changed.append(dict(s))

    runtime["subagents"] = subs
    active = [s for s in subs if not s.get("done")]
    if active:
        sample = next((s.get("detail") for s in active if s.get("detail")), "")
        n = len(active)
        noun = "subagente activo" if n == 1 else "subagentes activos"
        summary = f"{n} {noun} · {sample}" if sample else f"{n} {noun}"
    else:
        n = len(subs)
        noun = "subagente completado" if n == 1 else "subagentes completados"
        summary = f"{n} {noun}"
    return changed, summary


def _parse_json_field(val: Any) -> Any:
    if isinstance(val, str):
        stripped = val.strip()
        if stripped.startswith("[") or stripped.startswith("{"):
            try:
                return json.loads(stripped)
            except Exception:
                return val
    return val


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
                **subprocess_kwargs(),
            )
            out_b, err_b = await proc.communicate()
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
                **subprocess_kwargs(),
            )
            out_b, err_b = await proc.communicate()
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
            **subprocess_kwargs(),
        )
        out_b, err_b = await proc.communicate()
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
            **subprocess_kwargs(),
        )
        out_b, err_b = await proc.communicate()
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
            if safe_mode:
                cmd.extend(["--input-format", "stream-json"])
            else:
                cmd.append("--dangerously-skip-permissions")
            if resolved_mode in VALID_MODES:
                cmd.extend(["--mode", resolved_mode])
            # Model ids like "claude-sonnet-5-5-low" already carry their effort; a different
            # --effort makes agy reject the turn ("conflicts with --effort=medium").
            if resolved_effort in VALID_EFFORTS and model_accepts_effort(resolved_model):
                cmd.extend(["--effort", resolved_effort])
            if settings.sandbox:
                cmd.append("--sandbox")
            if conv_id and option_value(conv_id):
                cmd.extend(["--conversation", conv_id])

            if cmd_script_unsafe(cmd):  # `agy.cmd` would run what the text says (MP84-05)
                yield {"type": "error", "message": i18n.t("This Antigravity is a .cmd launcher, which cannot receive the message safely. Install the agy.exe version.")}
                return

            # stderr goes to a file, not a pipe nobody reads until the end: a chatty agy would fill the pipe and stall.
            stderr_file = tempfile.TemporaryFile()  # noqa: SIM115 -- closed in the `finally` below
            try:
                proc = await asyncio.create_subprocess_exec(
                    *cmd,
                    cwd=resolved_workdir,
                    env=project_secrets.environment(resolved_workdir, agy_env()),
                    stdin=asyncio.subprocess.PIPE if safe_mode else asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=stderr_file,
                    **process_group_kwargs(),
                )
            except OSError as exc:  # the program is gone, or the prompt is longer than the system allows in argv (ORC-12)
                stderr_file.close()
                yield {"type": "error", "message": i18n.t("Could not start agy: {}", exc)}
                return
            ctx.set_active_process(proc, self.engine_id)
            runtime["active_stdin"] = proc.stdin if safe_mode else None
            runtime["pending_permission_id"] = None
            runtime["pending_permission_nonce"] = None
            runtime["running"] = True
            runtime["conversation_id"] = conv_id
            runtime["prompt"] = prompt
            runtime["status"] = "Pensando…"
            runtime["text"] = ""
            runtime["steps"] = []
            runtime["checklist"] = []
            runtime["questions"] = []
            runtime["subagents"] = []
            runtime["artifacts"] = []

            turn_started_mono = time.monotonic()
            turn_started_epoch = time.time()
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
                        read_task = asyncio.create_task(proc.stdout.readline())
                    done_tasks, _ = await asyncio.wait({read_task}, timeout=1.5)
                    now_mono = time.monotonic()
                    if result_cid and now_mono - last_subagent_poll >= 1.4:
                        last_subagent_poll = now_mono
                        known_ids = {
                            str(s.get("id") or "")
                            for s in (runtime.get("subagents") or [])
                            if s.get("id") and not str(s.get("id")).startswith("step:")
                        }
                        discovered = await asyncio.to_thread(
                            _read_agy_subagents,
                            result_cid,
                            turn_started_epoch=turn_started_epoch,
                            known_ids=known_ids,
                        )
                        changed_subs, summary = _sync_subagents(runtime, discovered)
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

                    ev_type = ev.get("event")
                    if ev_type == "permission_request":
                        req_id = str(ev.get("request_id") or ev.get("id") or "")
                        tool = _normalize_tool_name(str(ev.get("tool_name") or ev.get("tool") or "tool"))
                        detail = str(ev.get("detail") or ev.get("command") or ev.get("path") or "")[:300]
                        title = str(ev.get("title") or i18n.t("Allow {}", tool))
                        runtime["status"] = i18n.t("Waiting for approval…")
                        runtime["pending_permission_id"] = req_id
                        request_nonce = uuid.uuid4().hex
                        runtime["pending_permission_nonce"] = request_nonce
                        yield {
                            "type": "permission_request",
                            "request_id": req_id,
                            "request_nonce": request_nonce,
                            "tool_name": tool,
                            "detail": detail,
                            "title": title,
                        }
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
                            elif t_name == "invoke_subagent":
                                role = str(
                                    params.get("Role")
                                    or params.get("role")
                                    or params.get("TypeName")
                                    or params.get("type_name")
                                    or "Subagente"
                                ).strip() or "Subagente"
                                t_type = str(params.get("TypeName") or params.get("type_name") or "").strip()
                                done = (step_state or "").lower() in (
                                    "done",
                                    "completed",
                                    "finished",
                                    "success",
                                )
                                subs = [dict(s) for s in (runtime.get("subagents") or [])]
                                step_idx = su.get("step_index")
                                sub_id = f"step:{step_idx}" if step_idx is not None else f"step:{len(subs)}"
                                existing = next((s for s in subs if s.get("id") == sub_id), None)
                                sub_detail = "Lanzado" if done else "Iniciando…"
                                if existing:
                                    existing["done"] = done
                                    if role != "Subagente":
                                        existing["role"] = role
                                        existing["base_role"] = role
                                    if t_type:
                                        existing["type_name"] = t_type
                                    existing["detail"] = sub_detail
                                    emit_sub = dict(subagents.normalise_legacy(existing))
                                else:
                                    emit_sub = {
                                        "id": sub_id,
                                        "role": role,
                                        "base_role": role,
                                        "type_name": t_type,
                                        "done": done,
                                        "detail": sub_detail,
                                        "step_count": 0,
                                    }
                                    subagents.normalise_legacy(emit_sub)
                                    subs.append(emit_sub)
                                runtime["subagents"] = subs
                                yield {"type": "subagent", **emit_sub}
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
                                known_ids = {
                                    str(s.get("id") or "")
                                    for s in (runtime.get("subagents") or [])
                                    if s.get("id") and not str(s.get("id")).startswith("step:")
                                }
                                discovered = await asyncio.to_thread(
                                    _read_agy_subagents,
                                    result_cid,
                                    turn_started_epoch=turn_started_epoch,
                                    known_ids=known_ids,
                                )
                                changed_subs, _ = _sync_subagents(runtime, discovered)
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
