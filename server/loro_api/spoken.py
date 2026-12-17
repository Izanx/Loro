"""Short sentences meant to be heard: how checks went and what is waiting for the user.

Built from data the server already has, so asking costs no tokens.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from loro_api import i18n

_MAX_FILES = 2
_MAX_RESULT_CHARS = 80
_MAX_CHECKS = 4


def _count(pattern: str, text: str) -> int | None:
    found = re.findall(pattern, text, re.IGNORECASE)
    return int(found[-1]) if found else None


def _counts(output: str) -> tuple[int | None, int | None]:
    """(passed, failed) of the usual test and lint tools; None when the output does not say."""
    unittest_ran = re.findall(r"(?m)^Ran (\d+) tests?\b", output)
    if unittest_ran:
        ran = int(unittest_ran[-1])
        failed = (_count(r"failures=(\d+)", output) or 0) + (_count(r"errors=(\d+)", output) or 0)
        return ran - failed, failed
    gradle = re.findall(r"(\d+) tests? completed, (\d+) failed", output)
    if gradle:
        total, failed = (int(value) for value in gradle[-1])
        return total - failed, failed
    passed = _count(r"(\d+) passed\b", output)
    failed_count = _count(r"(\d+) (?:failed|failing)\b", output)
    if passed is not None or failed_count is not None:
        errors = _count(r"(\d+) errors? in [\d.]+\s*s", output) or 0
        return passed or 0, (failed_count or 0) + errors
    problems = _count(r"Found (\d+) (?:errors?|problems?|issues?)", output)
    if problems is not None:
        return None, problems
    if re.search(r"All checks passed|Success: no issues found", output):
        return None, 0
    return None, None


def _failing_places(output: str) -> list[str]:
    """The first files named by a failure: `name.ext line N`."""
    places: list[str] = []
    for match in re.finditer(r'File "([^"]+)", line (\d+)|([\w./\\-]+\.[A-Za-z]{1,5}):(\d+)', output):
        path, line = (match[1], match[2]) if match[1] else (match[3], match[4])
        if "site-packages" in path or "/lib/python" in path:
            continue
        place = i18n.t("{} line {}", re.split(r"[/\\]", path)[-1], line)
        if place not in places:
            places.append(place)
        if len(places) == _MAX_FILES:
            break
    return places


def check_summary(kind: str, output: str, exit_code: int) -> str:
    """One sentence for a run of tests (`kind` "tests") or lint, instead of its whole output."""
    passed, failed = _counts(output)
    name = i18n.t("Tests") if kind == "tests" else i18n.t("Lint")
    if exit_code == 0 and not failed:
        return i18n.t("{}: all {} passed.", name, passed) if passed else i18n.t("{}: no problems.", name)
    parts = [i18n.t("{}: {} failed.", name, failed) if failed else i18n.t("{}: failed with code {}.", name, exit_code)]
    if passed:
        parts.append(i18n.t("{} passed.", passed))
    places = _failing_places(output)
    if places:
        parts.append(i18n.t("First at {}.", ", ".join(places)))
    return " ".join(parts)


_CHECK_WORDS = (
    ("tests", re.compile(r"test|pytest|unittest|jest|vitest", re.IGNORECASE)),
    ("lint", re.compile(r"lint|ruff|mypy|detekt|eslint|tsc\b", re.IGNORECASE)),
    ("build", re.compile(r"build|assemble|compil|gradlew|make\b", re.IGNORECASE)),
)


def report_checks(reports: Iterable[str]) -> str:
    """How the checks listed under "Commands" in the executors' reports went, or "" when none is listed."""
    found: dict[str, str] = {}
    for report in reports:
        listing = False
        for raw in str(report).splitlines():
            line = raw.strip().lstrip("-*• ").replace("`", "")
            header = re.match(r"(?:\*\*)?(Commands|Comandos)(?:\*\*)?\s*:\s*(.*)", line, re.IGNORECASE)
            if header:
                listing, line = True, header[2]
            elif re.match(r"(?:\*\*)?(Pending|Pendiente|Risks|Riesgos|Changes|Cambios)\b", line, re.IGNORECASE):
                listing = False
            if not listing or ("→" not in line and "->" not in line):
                continue
            command, result = re.split(r"→|->", line, maxsplit=1)
            kind = next((name for name, words in _CHECK_WORDS if words.search(command)), None)
            if kind and result.strip():
                found[kind] = result.strip().rstrip(".")[:_MAX_RESULT_CHARS]  # the latest run counts
    names = {"tests": i18n.t("Tests"), "lint": i18n.t("Lint"), "build": i18n.t("Build")}
    return " ".join(f"{names[kind]}: {result}." for kind, result in list(found.items())[:_MAX_CHECKS])


def took(seconds: float) -> str:
    """How long a long turn lasted, to say after the answer; "" for a turn under a minute."""
    if seconds < 60:
        return ""
    minutes = max(1, round(seconds / 60))
    return i18n.t("It took 1 minute.") if minutes == 1 else i18n.t("It took {} minutes.", minutes)


def _several(count: int, one: str, many: str) -> str:
    return i18n.t(one) if count == 1 else i18n.t(many, count)


def waiting_summary(items: Iterable[dict[str, Any]], proposals: int, unseen: Iterable[str]) -> str:
    """What «Waiting for you» holds, plus the conversations that ended unseen (`unseen`: done or failed)."""
    kinds = [str(item.get("kind")) for item in items]
    texts = (
        ("permission", "one permission to decide", "{} permissions to decide"),
        ("question", "one question to answer", "{} questions to answer"),
        ("changes", "changes of one conversation to approve", "changes of {} conversations to approve"),
        ("abandoned", "one turn cancelled for lack of an answer", "{} turns cancelled for lack of an answer"),
        ("interrupted", "one turn interrupted by a restart", "{} turns interrupted by a restart"),
        ("undelivered", "one background report not delivered", "{} background reports not delivered"),
    )
    waiting = [_several(kinds.count(kind), one, many) for kind, one, many in texts if kind in kinds]
    if proposals:
        waiting.append(_several(proposals, "one proposal to review", "{} proposals to review"))
    sentences = []
    if waiting:
        joined = waiting[0] if len(waiting) == 1 else i18n.t("{} and {}", ", ".join(waiting[:-1]), waiting[-1])
        sentences.append(i18n.t("Waiting for you: {}.", joined))
    else:
        sentences.append(i18n.t("Nothing is waiting for you."))
    ended = list(unseen)
    if ended.count("done"):
        sentences.append(_several(ended.count("done"), "One conversation finished and you have not seen it.",
                                  "{} conversations finished and you have not seen them."))
    if ended.count("failed"):
        sentences.append(_several(ended.count("failed"), "One ended with an error.", "{} ended with an error."))
    working = kinds.count("background")
    if working:
        sentences.append(_several(working, "One task is still working in the background.",
                                  "{} tasks are still working in the background."))
    return " ".join(sentences)
