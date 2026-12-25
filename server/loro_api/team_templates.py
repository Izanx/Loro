"""«Bots»: ready-made posts. Each is a role, a mandate and what wakes it; the owner reviews it in the usual form and
it is created paused, so nothing acts until the owner resumes it.

The texts are in English and translated per request (`i18n.t`): the web and the app read the same list.
"""

from __future__ import annotations

from typing import Any

from . import i18n, team_posts

# The order they are offered in. The secretary is the daily report of block 4 (`secretary.py`).
TEMPLATES: dict[str, dict[str, Any]] = {
    "secretary": {
        "avatar": "scribe",
        "name": "Secretary",
        "description": "Every morning, what waits for you, what your posts did and which quotas run low.",
        "prompt": "Daily report",
        "mode": "plan", "kind": "daily", "time": "08:30",
        "events": [],
        "mandate": {"write": "none", "max_runs_hour": 1, "max_runs_day": 2, "max_minutes": 10, "max_files": 1},
    },
    "quality": {
        "avatar": "guard",
        "name": "Quality guardian",
        "description": "After each commit or failed check, tells you what broke or got weaker.",
        "prompt": "Look at the commits that woke you (Loro gives their range: review all of them, with their diff) and "
                  "at the checks of the project. If a check fails, or the change makes the "
                  "code weaker (tests removed or loosened, errors silenced, a change made in one client and not in the "
                  "other, texts left untranslated), say what and where in a few lines, most serious first. Run only the "
                  "tests of the files those commits change, never the whole suite. If all is "
                  "well, answer «No news». Do not change any file.",
        "mode": "plan", "kind": "event",
        "events": ["commit", "check_failed"],
        "mandate": {"write": "none", "max_runs_hour": 2, "max_runs_day": 6, "max_minutes": 15, "max_files": 1},
    },
    "translations": {
        "avatar": "linguist",
        "name": "Translations",
        "description": "Once a week, adds the texts missing from the translations, in its own copy.",
        "prompt": "Find the texts shown to the user that are missing from the project's translations, or whose "
                  "translation no longer matches the text. Add or fix only those translations in this copy, following "
                  "the style of the ones already there; change nothing else. Say which ones you touched.",
        "mode": "accept-edits", "kind": "weekly", "time": "10:00", "weekday": 0, "only_if_changed": True,
        "events": [],
        "mandate": {"write": "copy", "max_runs_hour": 1, "max_runs_day": 1, "max_minutes": 20, "max_files": 10},
    },
    "security": {
        "avatar": "lock",
        "name": "Security",
        "description": "Once a week, reads the week's changes looking for security problems.",
        "prompt": "Review the changes of the last week for security problems: secrets in the code or in the history, "
                  "input that is not checked, commands built from text, files or permissions too open, dependencies "
                  "with known problems. Give each finding with its file and line, the most serious first, and say how "
                  "sure you are. If there is nothing, answer «No news». Do not change any file.",
        "mode": "plan", "kind": "weekly", "time": "10:00", "weekday": 4, "only_if_changed": True,
        "events": [],
        "mandate": {"write": "none", "max_runs_hour": 1, "max_runs_day": 1, "max_minutes": 20, "max_files": 1},
    },
    "release": {
        "avatar": "rocket",
        "name": "Release",
        "description": "When you change branch, checks that version and changelog agree and drafts the notes.",
        "prompt": "Get the next release ready: list what changed since the last tag, check that the version numbers "
                  "and the changelog agree, and draft the release notes in the changelog in this copy. Never tag, push "
                  "or publish: that is the owner's.",
        "mode": "accept-edits", "kind": "event",
        "events": ["branch"],
        "mandate": {"write": "copy", "max_runs_hour": 1, "max_runs_day": 2, "max_minutes": 20, "max_files": 3},
    },
}

_DEFAULTS = {"time": "09:00", "weekday": 0, "every": 24, "only_if_changed": False, "same_conversation": False}


def offered() -> list[dict[str, Any]]:
    """The templates in the language of this request, ready to fill the form of a new post (born paused)."""
    out = []
    for template_id, raw in TEMPLATES.items():
        out.append({
            **_DEFAULTS, **raw, "id": template_id, "template": template_id,
            "name": i18n.t(raw["name"]), "description": i18n.t(raw["description"]), "prompt": i18n.t(raw["prompt"]),
            "mandate": team_posts.mandate(raw["mandate"]),  # with every field, as a stored post has it
            "report": {"notify": True, "voice": False}, "enabled": False,
        })
    return out
