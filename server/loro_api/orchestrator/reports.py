"""Executor reports: the structured summary the principal reads, how the task ended, the check
Loro runs itself and the prompt that carries the report back to the principal."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from .. import i18n
from ..mcp_config import autodetect_suite, project_root, resolve_action, suite_names
from ..shell_run import run_shell
from .markers import RATING_INSTRUCTION
from .models import MAX_REPORT_TO_PRINCIPAL, REPORT_SECTION_LIMIT

UNSTRUCTURED_REPORT_LIMIT = 6000
REPORT_BODY_PREVIEW_CHARS = 600
VERIFICATION_TIMEOUT_SECONDS = 600
# The report format, in Spanish or English (the executor is asked in the server's language).
_REPORT_HEADINGS = ("## Informe", "## Report")
_REPORT_LABELS = {"Cambios": "Cambios", "Changes": "Cambios", "Comandos": "Comandos", "Commands": "Comandos",
                  "Pendiente": "Pendiente", "Pending": "Pendiente", "Riesgos": "Riesgos", "Risks": "Riesgos",
                  "Estado": "Estado", "Status": "Estado"}
# How a task ended (68), as fixed codes: the logic and the clients never compare the visible words.
TASK_STATUSES = ("done", "done_with_problems", "not_done")
_STATUS_WORDS = {"done": "done", "terminado": "done", "hecho": "done",
                 "done with problems": "done_with_problems", "terminado con problemas": "done_with_problems",
                 "hecho con problemas": "done_with_problems",
                 "not done": "not_done", "no terminado": "not_done", "sin terminar": "not_done"}
_STATUS_LINE = re.compile(r"(?mi)^[ \t*_]*(?:Status|Estado)[ \t*_]*:[ \t*_]*(.+?)[ \t*_.]*$")
_COMMANDS_BLOCK = re.compile(r"(?ms)^[ \t*_]*(?:Commands|Comandos)[ \t*_]*:(.*?)(?=^[ \t*_]*(?:"
                             + "|".join(_REPORT_LABELS) + r")[ \t*_]*:|\Z)")


def _shows_command_output(report: str) -> bool:
    """At least one «command → result» line with a result: the check's real output was pasted."""
    block = _COMMANDS_BLOCK.search(report)
    lines = block.group(1).splitlines() if block else []
    return any(len(part[1].strip(" .…-—")) > 0 for line in lines
               for part in [re.split(r"→|->", line, maxsplit=1)] if len(part) == 2)


def report_status(text: str, *, verification: str = "", failed: bool = False) -> str:
    """The code of how the executor says its task ended (68), or "" when its report does not say.

    A task that failed is `not_done`. «Done» with a check asked and no command output pasted is only
    `done_with_problems`: the executor writes the status itself, so this catches the missing output (not a lie).
    """
    if failed:
        return "not_done"
    heading = max(_REPORT_HEADINGS, key=text.rfind)
    report = text.rsplit(heading, 1)[-1] if heading in text else text
    found = _STATUS_LINE.findall(report)
    status = _STATUS_WORDS.get(found[-1].strip().lower(), "") if found else ""
    if status == "done" and verification and not _shows_command_output(report):
        return "done_with_problems"
    return status


def status_label(status: str) -> str:
    """The words of a status code, in the language of the request."""
    if status == "done":
        return i18n.t("done")
    if status == "done_with_problems":
        return i18n.t("done with problems")
    if status == "not_done":
        return i18n.t("not done")
    return i18n.t("not reported")


def _read_whole_hint(delegation_id: str) -> str:
    if delegation_id:
        return i18n.t("; read it whole with loro_read_report (delegation_id={})", delegation_id)
    return i18n.t("; read it whole with loro_read_report")


def clip_middle(text: str, limit: int, delegation_id: str = "") -> str:
    """Fit `text` in `limit` characters by cutting its middle, never its start or its end, with a clear mark
    that says how much is missing and how to read it whole."""
    if len(text) <= limit:
        return text
    where = _read_whole_hint(delegation_id)
    mark_len = len(i18n.t("\n[… {} characters cut from the middle{} …]\n", 0, where)) + 8
    room = max(limit - mark_len, 40)
    head_end = room * 2 // 3
    tail_start = len(text) - (room - head_end)
    # Cut at whitespace so no word is split in two.
    space = text.rfind(" ", max(head_end - 80, 0), head_end)
    head_end = space if space > 0 else head_end
    space = text.find(" ", tail_start, tail_start + 80)
    tail_start = space + 1 if space >= 0 else tail_start
    mark = i18n.t("\n[… {} characters cut from the middle{} …]\n", tail_start - head_end, where)
    return text[:head_end].rstrip() + mark + text[tail_start:].lstrip()


def parse_report(text: str, delegation_id: str = "") -> str:
    """Keep the executor's structured summary; never forward an entire terminal transcript.

    Keep the opening of a long analysis ahead of the structured fields. Clip oversized fields or
    unstructured reports in the middle and point the principal to `loro_read_report` for the rest.
    """
    heading = max(_REPORT_HEADINGS, key=text.rfind)
    body, separator, report = text.rpartition(heading)
    parts = re.split(r"(?m)^(" + "|".join(_REPORT_LABELS) + r"):\s*", report)
    if not separator or len(parts) < 3:
        return clip_middle(text.strip(), UNSTRUCTURED_REPORT_LIMIT, delegation_id) or i18n.t("(the executor returned no text)")
    fields: dict[str, str] = {}
    for label, value in zip(parts[1::2], parts[2::2], strict=False):
        fields.setdefault(_REPORT_LABELS[label], value)
    lines: list[str] = []
    body = "\n".join(part for part in (body.strip(), parts[0].strip()) if part)
    if len(body) > REPORT_BODY_PREVIEW_CHARS:
        preview = body[:REPORT_BODY_PREVIEW_CHARS].rstrip()
        lines.extend((preview, i18n.t("[… report body shortened{} …]", _read_whole_hint(delegation_id)), ""))
    for label in ("Cambios", "Comandos", "Pendiente", "Riesgos"):
        value = fields.get(label, "").strip()
        if label == "Comandos":
            rows = value.splitlines()
            value = "\n".join(rows[:10]) + (i18n.t("\n[… {} more lines]", len(rows) - 10) if len(rows) > 10 else "")
        lines.append(f"{label}: {clip_middle(value, REPORT_SECTION_LIMIT, delegation_id) or '—'}")
    return "\n".join(lines)


CHECK_ACTIONS = ("test", "lint", "build")


def check_command(verification: str, workdir: str) -> str | None:
    """The command Loro runs for a delegation's check, or None when the text is not one it may run.

    The check is text the principal writes, and the principal may be steered by whatever it read, so Loro
    never hands it to a shell: only `test`, `lint` or `build` run, with the project's own detected command
    (never a recipe of `.loro.json`, which an agent can edit). C-103: after the action it may name which suites,
    «test servidor», «test android + web»; Loro looks for each one's own command in its own folder.
    """
    text = verification.strip().strip("`").lower()
    action, _, rest = text.partition(" ")
    if action not in CHECK_ACTIONS:
        return None
    if not rest.strip():
        found = resolve_action(Path(workdir), action, allow_custom=False)
        return found[0] if found else None
    suites = suite_names(rest)
    if not suites:
        return None
    root = project_root(Path(workdir))
    commands = [autodetect_suite(root, action, suite) for suite in suites]
    return " && ".join(c for c in commands if c) if all(commands) else None


def not_run_note(verification: str) -> str:
    return i18n.t("Loro did not run the check «{}»: it only runs test, lint or build with the project's own command. "
                  "Run it yourself if it matters.", verification[:200])


def run_check(command: str, workdir: str, timeout: int, env: dict[str, str] | None = None) -> str:
    """Run a delegation's check in the project folder (C-49): its status and the end of its output."""
    try:
        proc = run_shell(command, cwd=workdir, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return i18n.t("`{}`: took more than {} s and was stopped.", command[:300], timeout)
    except OSError as exc:
        return i18n.t("`{}`: could not run ({}).", command[:300], exc)
    lines = (proc.stdout + "\n" + proc.stderr).strip().splitlines()
    status = "OK" if proc.returncode == 0 else i18n.t("FAILED (code {})", proc.returncode)
    return f"`{command[:300]}`: {status}\n" + "\n".join(lines[-35:])


def checked_note(result: str) -> str:
    """What Loro saw when it ran the task's check itself after merging its work (C-49)."""
    return i18n.t("\nLoro ran the requested check in the project after merging this work (trust this, not the report):\n{}", result)


def report_prompt(report: str, round_no: int, max_rounds: int, files: list[str],
                  *, diff_stat: str = "", scope_warning: str = "", verification: str = "",
                  delegation_id: str = "", checked: str = "", status: str = "") -> str:
    report = clip_middle(parse_report(report, delegation_id), MAX_REPORT_TO_PRINCIPAL, delegation_id)
    report = i18n.t("Status: {}", status_label(status)) + "\n" + report
    touched = ("\n" + i18n.t("Files it touched:") + " " + ", ".join(files[:40])) if files else ""
    stat = "\n" + i18n.t("Git summary:") + f" {diff_stat[:1000]}" if diff_stat else ""
    warning = "\n" + i18n.t("Scope warning:") + f" {scope_warning[:500]}" if scope_warning else ""
    closing = (
        i18n.t("Check the result (you can read the files) and answer the user, or delegate another round if something is missing.")
        if round_no < max_rounds else
        i18n.t("That was the last round allowed: check the result and answer the user with the real state.")
    )
    checked = checked_note(checked) if checked else (
        i18n.t("\nCheck requested: {}. If the report does not show its real output, do not take the task as done: ask again.", verification[:300])
        if verification else "")
    header = i18n.t("[Executor report — round {} of {}]", round_no, max_rounds)  # REV-043
    return (f"{header}\n{report}{touched}{stat}{warning}{checked}\n\n{closing}\n"
            f"{i18n.t(RATING_INSTRUCTION)}")
