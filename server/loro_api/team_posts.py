"""«Bots»: a post is a scheduled task with a name, a mandate and a way of reporting.

A plain scheduled task is a post with none of that, so nothing is migrated: both live in `schedules.json` and the
old `/schedules` routes keep working. What makes a task a post is its name.
"""

from __future__ import annotations

import os
import re
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from . import i18n, legacy_markers
from .team_triggers import events_of

# What a post may change: "none" only reads and reports; "copy" may change files in its own copy of the project,
# which wait there for the owner. Nothing else exists on purpose (no push, no publishing).
WRITE_MODES = ("none", "copy")

# name: (lowest, highest, default). The defaults are deliberately small: a post starts asking little of the quota.
LIMITS: dict[str, tuple[int, int, int]] = {
    "max_runs_hour": (1, 12, 2),
    "max_runs_day": (1, 48, 6),
    "max_minutes": (1, 240, 20),
    "max_files": (1, 500, 30),
}

POST_FIELDS = ("name", "template", "mandate", "report", "events", "avatar")
# The faces a post may wear in «Bots» (the clients draw them; the server only keeps which one).
AVATARS = ("scribe", "guard", "linguist", "lock", "rocket", "detective", "builder", "gardener", "doctor", "artist",
           "analyst", "messenger")
NAME_MAX = 60
# Autonomy, by hand: the folders of the project where the post may apply its changes itself (empty: it always
# asks). Granted for one model (`apply_model`, "" for the engine's default): another model inherits only the
# experience, never the autonomy.
MAX_ZONES = 10
ZONE_MAX = 120


def is_post(task: dict[str, Any]) -> bool:
    return bool(str(task.get("name") or "").strip())


def default_mandate() -> dict[str, Any]:
    return {"write": "none", **{key: default for key, (_, _, default) in LIMITS.items()}, "apply_zones": [],
            "apply_model": "", "audit": False, "free_network": False}


def zone(raw: Any) -> str:
    """A folder of the project, as Loro keeps it: relative, with «/», no «..»; "" when it is not one (the whole
    project is never a zone: applying everywhere by itself is not offered)."""
    text = str(raw or "").strip().replace("\\", "/").strip("/")
    while text.startswith("./"):
        text = text[2:]
    parts = [part for part in text.split("/") if part and part != "."]
    if not parts or ".." in parts or len(text) > ZONE_MAX or ":" in parts[0]:
        return ""
    return "/".join(parts)


def zones(raw: Any) -> list[str]:
    items = raw.split(",") if isinstance(raw, str) else raw if isinstance(raw, list) else []
    out: list[str] = []
    for item in items:
        found = zone(item)
        if found and found not in out:
            out.append(found)
    if len(out) > MAX_ZONES:
        raise ValueError(i18n.t("A post may apply by itself in {} folders at most.", MAX_ZONES))
    return out


def in_zones(files: list[str], granted: list[str]) -> bool:
    """Every file is inside one of the granted folders (and there is at least one file)."""
    return bool(files) and bool(granted) and all(
        any(path == folder or path.startswith(folder + "/") for folder in granted) for path in files)


def mandate(raw: Any) -> dict[str, Any]:
    """The mandate as it is stored: every limit present and within its range; unknown keys are dropped."""
    out = default_mandate()
    if not isinstance(raw, dict):
        return out
    if raw.get("write") in WRITE_MODES:
        out["write"] = raw["write"]
    for key, (low, high, _) in LIMITS.items():
        if key not in raw:
            continue
        try:
            value = int(raw[key])
        except (TypeError, ValueError) as exc:
            raise ValueError(i18n.t("Check the limits of the post.")) from exc
        if not low <= value <= high:
            raise ValueError(i18n.t("Check the limits of the post."))
        out[key] = value
    if out["max_runs_day"] < out["max_runs_hour"]:
        raise ValueError(i18n.t("Check the limits of the post."))
    out["apply_zones"] = zones(raw.get("apply_zones")) if out["write"] == "copy" else []
    # Block 14: an engine of another maker tries to break what the post left before it reaches the owner. Only
    # where there is something to break (a post that may change files); off unless the owner turns it on (quota).
    out["audit"] = bool(raw.get("audit")) and out["write"] == "copy"
    out["apply_model"] = str(raw.get("apply_model") or "")[:200] if out["apply_zones"] else ""
    # Off unless the owner turns it on: the post then skips the egress proxy, so nothing but its instructions keeps
    # it from reaching the places where code is published (Git's push seal stays, but it lives in its environment).
    out["free_network"] = bool(raw.get("free_network"))
    return out


def report(raw: Any) -> dict[str, bool]:
    raw = raw if isinstance(raw, dict) else {}
    return {"notify": bool(raw.get("notify", True)), "voice": bool(raw.get("voice", False))}


def post_fields(fields: dict[str, Any], current: dict[str, Any] | None = None) -> dict[str, Any]:
    """The post part of a task being saved, normalised.

    A field the request leaves out (None) keeps what the task had: a client that does not know about posts (an
    older app) edits the prompt or the time and the post stays a post.
    """
    current = current or {}
    given = {key: fields.get(key) for key in POST_FIELDS}
    merged = {key: current.get(key) if given[key] is None else given[key] for key in POST_FIELDS}
    name = str(merged["name"] or "").strip()
    if len(name) > NAME_MAX:
        raise ValueError(i18n.t("The name of the post is too long."))
    if not name:  # a plain scheduled task: no post fields at all, so it behaves as it always did
        return {"name": "", "template": "", "mandate": None, "report": None, "events": [], "avatar": ""}
    template = str(merged["template"] or "")[:32]
    raw = dict(merged["mandate"]) if isinstance(merged["mandate"], dict) else {}
    before = mandate(current.get("mandate")) if current.get("mandate") else default_mandate()
    granted_now = "apply_zones" in raw
    if not granted_now:  # a client that does not know about autonomy keeps what the post had, and for whom
        raw["apply_zones"], raw["apply_model"] = before["apply_zones"], before["apply_model"]
    if "audit" not in raw:  # nor does one older than the auditor (block 14)
        raw["audit"] = before["audit"]
    if "free_network" not in raw:  # nor does one older than the free network
        raw["free_network"] = before["free_network"]
    limits = mandate(raw)
    if template == "secretary":  # the daily report only reads: it never changes the project
        limits.update(write="none", apply_zones=[], apply_model="", audit=False)
    if limits["apply_zones"] and granted_now:
        # The owner saves the folders with the model in the same form: that is the model they grant them to.
        limits["apply_model"] = str(fields.get("model") if fields.get("model") is not None else current.get("model") or "")
    return {"name": name, "template": template, "mandate": limits, "report": report(merged["report"]),
            "events": events_of(merged["events"]), "avatar": avatar_of(merged["avatar"], template)}


def avatar_of(value: Any, template: str = "") -> str:
    """A known face, or the template's own, or none (the clients then pick one from the name)."""
    if value in AVATARS:
        return str(value)
    from .team_templates import TEMPLATES  # noqa: PLC0415 - the templates import this module
    return str((TEMPLATES.get(template) or {}).get("avatar") or "")


# ----- Containment: what a post may not do, enforced by Loro and not left to the model -----

# Git rewrites every push URL (an empty prefix matches them all) to a scheme that does not exist, so `git push` fails
# from any remote, path or protocol while fetch and pull keep working. Given to the engine's process, not written in
# the project, so the owner's own Git is untouched.
PUSH_BLOCKED = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "url.loro-post-may-not-push:.pushInsteadOf",
                "GIT_CONFIG_VALUE_0": ""}

_sealed: dict[str, tuple[str, bool]] = {}  # sealed copy -> (the post at work there, its network is free)
_sealed_lock = threading.Lock()


def _key(folder: str | Path) -> str:
    return os.path.normcase(str(Path(folder).resolve()))


def seal(folder: str | Path, who: str = "", free_network: bool = False) -> None:
    """While a post works in `folder` (its copy), no engine started there can push. `who`: the post's name."""
    with _sealed_lock:
        _sealed[_key(folder)] = (who, free_network)


def unseal(folder: str | Path) -> None:
    with _sealed_lock:
        _sealed.pop(_key(folder), None)


def sealed_environment(folder: str | Path) -> dict[str, str]:
    """The variables that stop a push when `folder` is, or is inside, a sealed copy; empty otherwise."""
    if not _sealed:  # the usual case, asked on every engine start: no path to resolve
        return {}
    try:
        key = _key(folder)
    except (OSError, ValueError):
        return {}
    with _sealed_lock:
        inside = any(key == sealed or key.startswith(sealed + os.sep) for sealed in _sealed)
    return dict(PUSH_BLOCKED) if inside else {}


def recent_runs(task: dict[str, Any], now: datetime) -> list[str]:
    """The runs of the last day (ISO minutes), oldest first; older ones are forgotten."""
    since = now - timedelta(days=1)
    kept = []
    for stamp in task.get("recent_runs") or []:
        try:
            if datetime.fromisoformat(str(stamp)) > since:
                kept.append(str(stamp))
        except ValueError:
            continue
    return kept


def may_run(task: dict[str, Any], now: datetime) -> bool:
    """False when the post already used its runs for this hour or this day."""
    limits = mandate(task.get("mandate"))
    runs = [datetime.fromisoformat(stamp) for stamp in recent_runs(task, now)]
    last_hour = [run for run in runs if run > now - timedelta(hours=1)]
    return len(last_hour) < int(limits["max_runs_hour"]) and len(runs) < int(limits["max_runs_day"])


def brief(task: dict[str, Any]) -> str:
    """Hidden block that tells the engine its post and mandate. Loro enforces it anyway: this only saves wasted work."""
    limits = mandate(task.get("mandate"))
    lines = [i18n.t("You hold the post «{}» in the owner's team.", str(task.get("name") or "").strip())]
    if limits["write"] == "none":
        lines.append(i18n.t("Your mandate is to read and report: do not change any file. Changes would be discarded."))
    else:
        lines.append(i18n.t("You may change files in this copy of the project, at most {}; they wait for the owner.",
                            limits["max_files"]))
        if limits["audit"]:
            lines.append(i18n.t("An engine of another maker will try to break your changes before the owner sees them."))
        if limits["apply_zones"] and str(task.get("model") or "") == limits["apply_model"]:
            lines.append(i18n.t("Changes only inside {} are applied without waiting, if every check you claim is "
                                "proven by a command you ran: run them.", ", ".join(limits["apply_zones"])))
    if limits["free_network"]:
        lines.append(i18n.t("Your network is not filtered: the owner trusts you to keep to what their instructions "
                            "forbid, to the letter."))
    lines.append(i18n.t("Never push, publish or open pull requests. You have {} minutes.", limits["max_minutes"]))
    return "\n".join(lines)


_MARK_BLOCK_RE = re.compile(r"\[\[LORO:[a-z_]+[^\]\n]*\]\][\s\S]*?\[\[/LORO\]\]")
_MARK_LONE_RE = re.compile(r"\[\[(?:/)?LORO(?::[a-z_]+[^\]\n]*)?\]\]")


def report_text(text: str) -> str:
    """A post's answer as its report: without Loro's marks (a proposed title, memories, state), which a model may
    write on one line where the turn's own readers do not find them."""
    text = legacy_markers.normalize(text)
    if "[[" not in text:
        return text.strip()
    text = _MARK_LONE_RE.sub("", _MARK_BLOCK_RE.sub("", text))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def experience_brief(lived: list[tuple[str, str, str]]) -> str:
    """What the owner did with the post's last changes, so it learns from them whatever model it runs on."""
    lines = [i18n.t("What the owner did with your last changes, oldest first:")]
    for outcome, summary, reason in lived:
        said = f"«{summary}»" if summary else ""
        if outcome == "discarded":
            lines.append("- " + (i18n.t("Discarded {}: {}", said, reason) if reason else i18n.t("Discarded {}", said)))
        elif outcome == "applied_alone":
            lines.append("- " + i18n.t("Applied by yourself {}", said))
        else:
            lines.append("- " + i18n.t("Applied {}", said))
    return "\n".join(lines)



def _seal_of(folder: str | Path) -> tuple[str, bool] | None:
    """The seal on `folder` (or a folder above it), if any."""
    if not _sealed:
        return None
    try:
        key = _key(folder)
    except (OSError, ValueError):
        return None
    with _sealed_lock:
        for sealed, seal_ in _sealed.items():
            if key == sealed or key.startswith(sealed + os.sep):
                return seal_
    return None


def sealed_by(folder: str | Path) -> str:
    """The name of the post at work in `folder` (or a folder above it); empty when none or unnamed."""
    found = _seal_of(folder)
    return found[0] if found else ""


def network_free(folder: str | Path) -> bool:
    """The owner let the post at work in `folder` skip the egress proxy."""
    found = _seal_of(folder)
    return bool(found and found[1])


def is_sealed(folder: str | Path) -> bool:
    """A post is at work in `folder` (or a folder above it): the system holds its engines (block 13)."""
    return bool(sealed_environment(folder))
