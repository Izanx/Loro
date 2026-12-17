"""Export a whole task (all its linked conversations) to Markdown, to read or continue it outside
Loro. Secrets are redacted; nothing is written to the repository by the server."""

from __future__ import annotations

from typing import Any

from . import i18n
from .handoff import SOURCE_NAMES, redact_secrets

ROLE_LABELS = {
    "user": i18n.mark("You"), "assistant": i18n.mark("Agent"), "principal": "Principal", "delegation": i18n.mark("Task for the executor"),
    "report": i18n.mark("Executor report"), "error": i18n.mark("Notice"),
}
MAX_MESSAGE_CHARS = 20_000


def task_markdown(task: dict[str, Any], sections: list[dict[str, Any]], known_secrets: tuple[str, ...] = ()) -> str:
    """`sections`: [{engine, conversation_id, role, messages: [{role, text, meta?}]}] in task order."""
    lines = [f"# {task.get('title') or i18n.t('Task')}", ""]
    if task.get("goal"):
        lines += [f"**{i18n.t('Goal')}:** {task['goal']}", ""]
    if task.get("project"):
        lines += [f"**{i18n.t('Project')}:** `{task['project']}`", ""]
    lines += [i18n.t("Linked conversations: {}. Exported from Loro.", len(sections)), ""]
    for index, section in enumerate(sections, start=1):
        name = SOURCE_NAMES.get(section["engine"], section["engine"])
        origin = {"origin": i18n.mark("origin"), "relay": i18n.mark("relay"), "orchestrator": i18n.mark("orchestrator")}.get(section.get("role", ""), "")
        lines += ["---", "", f"## {index}. {name}" + (f" ({i18n.t(origin)})" if origin else ""), "",
                  i18n.t("Conversation `{}`", section['conversation_id']), ""]
        if section.get("error"):
            lines += [i18n.t("_Could not read: {}_", section['error']), ""]
            continue
        for message in section.get("messages") or []:
            meta = message.get("meta") or {}
            label = i18n.t(ROLE_LABELS.get(message.get("role", ""), message.get("role", "")))
            if meta.get("executor_id") or meta.get("engine"):
                label += f" · {meta.get('executor_id') or SOURCE_NAMES.get(meta['engine'], meta['engine'])}"
            text = str(message.get("text") or "").strip()
            if len(text) > MAX_MESSAGE_CHARS:
                text = text[:MAX_MESSAGE_CHARS] + "\n\n" + i18n.t("[…trimmed]")
            lines += [f"### {label}", "", text or i18n.t("_(empty)_"), ""]
            if meta.get("files"):
                lines += [i18n.t("Files:") + " " + ", ".join(f"`{f}`" for f in meta["files"][:40]), ""]
    text, _ = redact_secrets("\n".join(lines).rstrip() + "\n", known_secrets=known_secrets)
    return text
