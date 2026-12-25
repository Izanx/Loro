"""Antigravity conversation listings and workspace metadata."""

from __future__ import annotations

import asyncio
import json
import platform
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.parse import unquote

from . import i18n
from .config import ServerConfig
from .engine_messages import WRAPPER_STARTS, _clean_user_transcript_content, generate_smart_title
from .engine_processes import agy_env, subprocess_kwargs


def _first_user_title(cid: str) -> str:
    home = Path.home()
    for base in (home / ".gemini/antigravity-cli/brain", home / ".gemini/antigravity/brain"):
        tpath = base / cid / ".system_generated/logs/transcript.jsonl"
        if not tpath.is_file():
            continue
        try:
            with tpath.open(encoding="utf-8", errors="replace") as lines:  # it is near the top: not the whole file
                for line in lines:
                    if '"USER_INPUT"' not in line:
                        continue
                    entry = json.loads(line)
                    if entry.get("type") == "USER_INPUT":
                        cleaned = _clean_user_transcript_content((entry.get("content") or "").strip())
                        if cleaned:
                            return generate_smart_title(cleaned)
        except Exception:
            pass
    return ""


def _parse_first_workspace_uri(raw_uris: str | None) -> str:
    if not raw_uris:
        return ""
    try:
        uris = json.loads(raw_uris)
        for uri in uris if isinstance(uris, list) else []:
            if isinstance(uri, str) and uri.startswith("file://"):
                raw_path = unquote(uri[7:])
                if platform.system() == "Windows" and raw_path.startswith("/") and len(raw_path) > 2 and raw_path[2] == ":":
                    raw_path = raw_path[1:]
                if Path(raw_path).is_dir():
                    return raw_path
    except Exception:
        pass
    return ""


def list_desktop_conversations(limit: int = 30) -> list[dict[str, str]]:
    home = Path.home()
    desktop_db = home / ".gemini/antigravity/conversation_summaries.db"
    if not desktop_db.is_file():
        return []

    cli_conv_dir = home / ".gemini/antigravity-cli/conversations"
    cli_ids: set[str] = set()
    if cli_conv_dir.is_dir():
        for p in cli_conv_dir.iterdir():
            if p.suffix in (".pb", ".db") and len(p.stem) >= 32:
                cli_ids.add(p.stem)

    items: list[dict[str, str]] = []
    try:
        with closing(sqlite3.connect(f"file:{desktop_db}?mode=ro", uri=True)) as conn:
            rows = conn.execute(
                "SELECT conversation_id, COALESCE(NULLIF(TRIM(title), ''), NULLIF(TRIM(preview), ''), conversation_id), "
                "last_modified_time, workspace_uris "
                "FROM conversation_summaries "
                "ORDER BY last_modified_time DESC LIMIT ?",
                (max(limit * 3, 80),),
            ).fetchall()
        for cid, raw_title, modified, raw_uris in rows:
            if cid in cli_ids:
                continue
            transcript = home / ".gemini/antigravity/brain" / cid / ".system_generated/logs/transcript.jsonl"
            if not transcript.is_file():
                continue
            title = (raw_title or "").strip() or _first_user_title(cid) or cid
            mod_str = str(modified or "")[:16].replace("T", " ")
            workdir = _parse_first_workspace_uri(raw_uris)
            items.append({"id": cid, "modified": mod_str, "title": title, "workdir": workdir})
            if len(items) >= limit:
                break
    except Exception:
        pass
    return items


def get_desktop_conversation_meta(cid: str) -> dict[str, str]:
    home = Path.home()
    desktop_db = home / ".gemini/antigravity/conversation_summaries.db"
    if not desktop_db.is_file():
        return {}
    try:
        with closing(sqlite3.connect(f"file:{desktop_db}?mode=ro", uri=True)) as conn:
            row = conn.execute(
                "SELECT COALESCE(NULLIF(TRIM(title), ''), NULLIF(TRIM(preview), ''), conversation_id), workspace_uris "
                "FROM conversation_summaries WHERE conversation_id = ?",
                (cid,),
            ).fetchone()
        if row:
            return {"title": (row[0] or "").strip(), "workdir": _parse_first_workspace_uri(row[1])}
    except Exception:
        pass
    return {}


def get_cli_conversation_workdir(cid: str) -> str:
    """Folder an Antigravity CLI conversation worked in, or "" when unknown."""
    db = Path.home() / ".gemini/antigravity-cli/conversation_summaries.db"
    if not db.is_file():
        return ""
    try:
        with closing(sqlite3.connect(f"file:{db}?mode=ro", uri=True)) as conn:
            row = conn.execute(
                "SELECT workspace_uris FROM conversation_summaries WHERE conversation_id = ?", (cid,)
            ).fetchone()
    except sqlite3.Error:
        return ""
    return _parse_first_workspace_uri(row[0]) if row else ""


def has_conversation(cid: str) -> bool:
    """Whether Antigravity (CLI or desktop) keeps a conversation with this id: opening another engine's id
    as an Antigravity one used to be accepted and remembered."""
    if not cid or any(part in cid for part in ("/", "\\", "..")):
        return False
    home = Path.home()
    for base in (home / ".gemini/antigravity-cli", home / ".gemini/antigravity"):
        if (base / "brain" / cid).is_dir():
            return True
        if any((base / "conversations" / f"{cid}{suffix}").is_file() for suffix in (".pb", ".db")):
            return True
    return bool(get_cli_conversation_workdir(cid) or get_desktop_conversation_meta(cid))


_IGNORE_PREFIXES = (
    "You are being used strictly as an LLM inference backend",
    "Responde solo OK",
    "Conversation transcript:",
    "Available tools (OpenAI function schema)",
)


def _from_summaries(limit: int) -> tuple[dict[str, str], list[dict[str, str]]]:
    """(titles by id, conversations) read from Antigravity's own database and transcripts: disk, never in the event loop."""
    home = Path.home()
    cli_conv_dir = home / ".gemini/antigravity-cli/conversations"
    cli_brain_dir = home / ".gemini/antigravity-cli/brain"
    cli_ids: set[str] = set()
    if cli_conv_dir.is_dir():
        for p in cli_conv_dir.iterdir():
            if p.suffix in (".pb", ".db") and len(p.stem) >= 32:
                cli_ids.add(p.stem)
    if cli_brain_dir.is_dir():
        for p in cli_brain_dir.iterdir():
            if p.is_dir() and len(p.name) >= 32:
                cli_ids.add(p.name)

    summaries_titles: dict[str, str] = {}
    db_conversations: list[dict[str, str]] = []

    cli_db = home / ".gemini/antigravity-cli/conversation_summaries.db"
    if cli_db.is_file():
        try:
            with closing(sqlite3.connect(f"file:{cli_db}?mode=ro", uri=True)) as conn:
                rows = conn.execute(
                    "SELECT conversation_id, COALESCE(NULLIF(TRIM(title), ''), NULLIF(TRIM(preview), ''), conversation_id), "
                    "last_modified_time "
                    "FROM conversation_summaries "
                    "ORDER BY last_modified_time DESC LIMIT ?",
                    (max(limit * 5, 100),),
                ).fetchall()
            for cid, raw_title, modified in rows:
                if cli_ids and cid not in cli_ids:
                    continue
                title = (raw_title or "").strip()
                if any(title.startswith(p) for p in _IGNORE_PREFIXES):
                    continue
                if title.startswith(WRAPPER_STARTS) or title == cid or not title:
                    title = _first_user_title(cid) or i18n.t("agy conversation")
                summaries_titles[cid] = title
                mod_str = str(modified or "")[:16].replace("T", " ")
                db_conversations.append({"id": cid, "modified": mod_str, "title": title})
        except Exception:
            pass
    return summaries_titles, db_conversations


async def list_recent_conversations(cfg: ServerConfig, limit: int = 20) -> list[dict[str, str]]:
    summaries_titles, db_conversations = await asyncio.to_thread(_from_summaries, limit)
    cli_parsed: list[dict[str, str]] = []
    try:
        proc = await asyncio.create_subprocess_exec(
            cfg.engine("agy").bin,
            "conversations",
            "list",
            "--sort",
            "age",
            "--limit",
            "0",
            env=agy_env(),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            **subprocess_kwargs(),
        )
        try:
            out_b, _ = await asyncio.wait_for(proc.communicate(), 15)  # SVR-11: a stuck agy must not hold the request
        except TimeoutError:
            proc.kill()
            await proc.wait()
            raise
        lines = out_b.decode("utf-8", errors="replace").splitlines()
        row_re = re.compile(
            r"^([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\s+\S+\s+\S+\s+(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2})\s+\S+\s+(.*)$"
        )
        for line in lines:
            m = row_re.match(line.strip())
            if not m:
                continue
            cid, modified, raw_title = m.groups()
            title = summaries_titles.get(cid) or raw_title.strip()
            if any(title.startswith(p) for p in _IGNORE_PREFIXES):
                continue
            if title.startswith(WRAPPER_STARTS):
                title = i18n.t("Mobile/Telegram session")
            cli_parsed.append({"id": cid, "modified": modified, "title": title})
        cli_parsed.reverse()
    except (FileNotFoundError, PermissionError, TimeoutError):  # SVR-11: no agy, not allowed to run it, or it hung
        pass

    merged: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    for item in cli_parsed + db_conversations:
        cid = item["id"]
        if cid in seen_ids:
            continue
        seen_ids.add(cid)
        merged.append(item)
        if len(merged) >= limit:
            break

    return merged
