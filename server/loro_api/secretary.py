"""«Bots»: the secretary, a post that writes the owner's daily report.

What the report says is gathered by code from what Loro already knows («Waiting for you», what the other posts did,
quotas running low). Only when something is new since the last report does a model (the cheapest of the engine) turn
it into five lines and up to three decisions; a quiet day gets a short report written here, with no quota spent.
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any

from . import i18n

TEMPLATE = "secretary"
LOW_QUOTA = 20  # percent left under which a quota is worth a line in the report
MAX_LINES = 6  # rows of «Waiting for you» written out; the rest are counted
REPORT_KEEP = 6000  # characters of a report kept on the post's card
REPORT_SPEAK = 1200  # and of the one read aloud
SKIPPED_KINDS = {"background"}  # work in progress is not news: it ends with its own note


def is_secretary(task: dict[str, Any]) -> bool:
    return str(task.get("template") or "") == TEMPLATE


def _key(item: dict[str, Any]) -> str:
    raw = f"{item.get('kind') or ''}|{item.get('title') or ''}|{item.get('detail') or ''}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def gather(task: dict[str, Any], inbox: list[dict[str, Any]], tasks: list[dict[str, Any]],
           quotas: dict[str, int | None], names: dict[str, str]) -> dict[str, Any]:
    """The facts of the report, and how many of them are new since the last one."""
    since = str((task.get("last_report") or {}).get("at") or "")
    seen = set(task.get("report_seen") or [])
    waiting = [{"kind": str(item.get("kind") or ""), "title": str(item.get("title") or ""),
                "detail": str(item.get("detail") or "")}
               for item in inbox
               if item.get("kind") not in SKIPPED_KINDS and item.get("source") != task.get("id")]
    posts = []
    for other in tasks:
        if other.get("id") == task.get("id") or not str(other.get("name") or "").strip():
            continue
        runs = [stamp for stamp in other.get("recent_runs") or [] if str(stamp) > since]
        if runs:
            posts.append({"name": str(other["name"]), "runs": len(runs), "status": str(other.get("last_status") or "")})
    low = [{"engine": names.get(engine, engine), "percent": percent}
           for engine, percent in sorted(quotas.items()) if percent is not None and percent < LOW_QUOTA]
    keys = [_key(item) for item in waiting]
    return {"waiting": waiting, "posts": posts, "low_quota": low, "keys": keys, "first": not since,
            "new": len([key for key in keys if key not in seen]) + len(posts)}


def facts_text(facts: dict[str, Any]) -> str:
    """The facts as plain lines: the report on a quiet day, and what the model reads on a busy one."""
    lines: list[str] = []
    waiting = facts["waiting"]
    if waiting:
        lines.append(i18n.t("Waiting for you ({}):", len(waiting)))
        lines.extend(f"- {item['title']}" + (f": {item['detail']}" if item["detail"] else "")
                     for item in waiting[:MAX_LINES])
        if len(waiting) > MAX_LINES:
            lines.append(i18n.t("- and {} more", len(waiting) - MAX_LINES))
    else:
        lines.append(i18n.t("Nothing is waiting for you."))
    if facts["posts"]:
        lines.append(i18n.t("Your posts worked: {}.", ", ".join(
            i18n.t("{} ({} runs)", post["name"], post["runs"]) for post in facts["posts"])))
    for quota in facts["low_quota"]:
        lines.append(i18n.t("{} has {}% of its quota left.", quota["engine"], quota["percent"]))
    return "\n".join(lines)


def quiet_report(facts: dict[str, Any]) -> str:
    """The report written by code: nothing new since the last one, so no model is woken."""
    head = i18n.t("Your first report.") if facts.get("first") else i18n.t("Nothing new since the last report.")
    return f"{head}\n{facts_text(facts)}"


def model_prompt(facts: dict[str, Any], owner_note: str) -> str:
    """What the model is asked: only the facts, and to invent nothing."""
    parts = [
        i18n.t("Write the owner's daily report from the facts below, in the owner's language."),
        i18n.t("At most five short lines, then up to three decisions the owner has to take, one per line, "
               "each starting with «→». Use only these facts; do not open or change any file."),
    ]
    if owner_note.strip() and owner_note.strip() not in {"Daily report", i18n.t("Daily report")}:
        parts.append(i18n.t("The owner also asked: {}", owner_note.strip()))
    return "\n".join(parts) + "\n\n" + facts_text(facts)


def remembered(text: str, facts: dict[str, Any] | None, now: datetime) -> dict[str, Any]:
    """What a post keeps: its last report, for the card; the secretary also keeps what it already told, so it is
    not news again tomorrow."""
    kept: dict[str, Any] = {"last_report": {"at": now.isoformat(timespec="minutes"), "text": text.strip()[:REPORT_KEEP]}}
    if facts is not None:
        kept["report_seen"] = list(facts["keys"])
    return kept
