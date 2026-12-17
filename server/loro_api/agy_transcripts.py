"""Antigravity transcript lookup, message parsing and search."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from . import i18n
from .engine_messages import (
    _clean_user_transcript_content,
    _extract_user_attachments,
    extract_send_files,
    strip_title_blocks,
)

logger = logging.getLogger("loro-api")


def agy_question_items(raw: Any) -> list[dict[str, Any]]:
    """Antigravity's ask_question as the clients' question card.

    Its user's next message is the answer, so an answer in their own words is always possible (CAP-10).
    """
    if not isinstance(raw, list):
        return []
    return [
        {
            "question": str(q.get("question") or ""),
            "options": [str(o) for o in (q.get("options") or [])],
            "is_multi_select": bool(q.get("is_multi_select")),
            "allow_free_text": True,
        }
        for q in raw
        if isinstance(q, dict) and q.get("question")
    ]


def _find_transcript_path(conversation_id: str, full: bool = False) -> Path | None:
    safe_id = Path(conversation_id).name
    home = Path.home()
    filename = "transcript_full.jsonl" if full else "transcript.jsonl"
    candidates = [
        home / ".gemini/antigravity-cli/brain" / safe_id / f".system_generated/logs/{filename}",
        home / ".gemini/antigravity/brain" / safe_id / f".system_generated/logs/{filename}",
    ]
    found = next((c for c in candidates if c.is_file()), None)
    if found is None and full:
        return _find_transcript_path(conversation_id, full=False)
    return found


def read_conversation_messages(
    conversation_id: str,
    download_registry: dict[str, Path],
    limit: int = 60,
) -> list[dict[str, Any]]:
    transcript = _find_transcript_path(conversation_id)
    if transcript is None:
        return []

    messages: list[dict[str, Any]] = []
    pending_steps: list[dict[str, Any]] = []
    pending_checklist: list[dict[str, str]] = []
    pending_questions: list[dict[str, Any]] = []
    pending_subagents: list[dict[str, Any]] = []
    pending_artifacts: list[dict[str, str]] = []
    turn_started_at: str = ""

    def _parse_field(val: Any) -> Any:
        if isinstance(val, str):
            try:
                return json.loads(val)
            except Exception:
                return val
        return val

    try:
        for line in transcript.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(entry, dict):
                continue  # one odd line must not cut the rest of the history
            etype = entry.get("type")
            raw_content = entry.get("content")
            content = raw_content.strip() if isinstance(raw_content, str) else ""
            created_at = entry.get("created_at") or ""
            if etype == "USER_INPUT" and content:
                cleaned = _clean_user_transcript_content(content)
                if cleaned:
                    cleaned, user_atts = _extract_user_attachments(cleaned, download_registry)
                    pending_steps = []
                    pending_checklist = []
                    pending_questions = []
                    pending_subagents = []
                    pending_artifacts = []
                    turn_started_at = created_at
                    messages.append({
                        "role": "user",
                        "text": cleaned,
                        "attachments": user_atts,
                        "created_at": created_at,
                    })
            elif etype == "PLANNER_RESPONSE":
                thinking = (entry.get("thinking") or "").strip()
                if thinking:
                    pending_steps.append({"kind": "thought", "text": thinking[:600]})
                for tc in entry.get("tool_calls") or []:
                    if not isinstance(tc, dict):
                        continue
                    tname = str(tc.get("name") or "").strip()
                    if not tname or tname in ("system_message", "agent_response", "ephemeral_message"):
                        continue
                    args = _parse_field(tc.get("args") or {})
                    if not isinstance(args, dict):
                        args = {}
                    if tname == "update_steps":
                        steps_val = _parse_field(args.get("steps"))
                        if isinstance(steps_val, list):
                            pending_checklist = [
                                {"title": str(s.get("title") or ""), "status": str(s.get("status") or "pending")}
                                for s in steps_val
                                if isinstance(s, dict) and s.get("title")
                            ]
                    elif tname == "ask_question":
                        qs_val = _parse_field(args.get("questions"))
                        if isinstance(qs_val, list):
                            pending_questions = agy_question_items(qs_val)
                    elif tname == "invoke_subagent":
                        role = str(args.get("Role") or args.get("TypeName") or "Subagente").strip().strip('"')
                        t_type = str(args.get("TypeName") or "").strip().strip('"')
                        pending_subagents.append({
                            "id": f"step:{len(pending_subagents)}", "role": role, "type_name": t_type, "done": True,
                            "state": "done", "started_at": created_at or None, "ended_at": created_at or None})
                    elif tname == "write_file":
                        wpath = str(args.get("Path") or "").strip().strip('"')
                        if wpath.endswith(".md") and ".gemini" in Path(wpath).parts and not any(a["path"] == wpath for a in pending_artifacts):
                            pending_artifacts.append({"path": wpath, "name": Path(wpath).name})
                    raw_detail = (
                        args.get("CommandLine")
                        or args.get("Path")
                        or args.get("query")
                        or args.get("Url")
                        or args.get("ToolName")
                        or ""
                    )
                    detail_str = str(raw_detail).strip().strip('"')
                    pending_steps.append({
                        "kind": "tool",
                        "tool_name": tname,
                        "detail": detail_str[:220],
                    })
                if content:
                    clean_content, msg_attachments = extract_send_files(strip_title_blocks(content), download_registry)
                    out_tok = int(entry.get("output_tokens") or 0)
                    in_tok = int(entry.get("input_tokens") or 0)
                    messages.append({
                        "role": "assistant",
                        "text": clean_content,
                        "attachments": msg_attachments,
                        "steps": pending_steps,
                        "checklist": pending_checklist,
                        "questions": pending_questions,
                        "subagents": pending_subagents,
                        "artifacts": pending_artifacts,
                        "tokens": (in_tok + out_tok) if (in_tok or out_tok) else 0,
                        "started_at": turn_started_at,
                        "created_at": created_at,
                    })
                    pending_steps = []
                    pending_checklist = []
                    pending_questions = []
                    pending_subagents = []
                    pending_artifacts = []
                    turn_started_at = ""
    except Exception as exc:
        logger.warning("Failed reading transcript for %s: %s", conversation_id, exc)

    return messages[-limit:]


def search_conversations_content(
    query: str,
    conversations: list[dict[str, Any]],
    limit: int = 30,
) -> list[dict[str, Any]]:
    """Filter conversations matching query in title or transcript messages, returning snippets."""
    q = (query or "").strip()
    if not q:
        return conversations[:limit]
    q_low = q.lower()
    results: list[dict[str, Any]] = []

    for conv in conversations:
        cid = conv.get("id", "")
        title = conv.get("title") or ""
        title_match = q_low in title.lower()
        snippet = ""

        transcript = _find_transcript_path(cid)
        if transcript is not None:
            try:
                for raw_line in transcript.read_text(encoding="utf-8", errors="replace").splitlines():
                    if q_low not in raw_line.lower():
                        continue
                    try:
                        entry = json.loads(raw_line)
                    except json.JSONDecodeError:
                        continue
                    etype = entry.get("type")
                    if etype not in ("USER_INPUT", "PLANNER_RESPONSE"):
                        continue
                    text = (entry.get("content") or "").strip()
                    if etype == "USER_INPUT":
                        text = _clean_user_transcript_content(text)
                    idx = text.lower().find(q_low)
                    if idx >= 0:
                        start = max(0, idx - 35)
                        end = min(len(text), idx + len(q) + 65)
                        prefix = "…" if start > 0 else ""
                        suffix = "…" if end < len(text) else ""
                        snippet = prefix + " ".join(text[start:end].split()) + suffix
                        break
            except Exception:
                pass

        if title_match or snippet:
            item = dict(conv)
            if snippet:
                item["match_snippet"] = snippet
            elif title_match:
                item["match_snippet"] = i18n.t("Match in the title")
            results.append(item)
            if len(results) >= limit:
                break

    return results
