"""A3: warn when an answer carries local file links or credential paths that nobody asked about.

It is a hint, not a barrier: instructions hidden in a file or a web page often end in one of these.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import i18n
from .protected_paths import is_protected

_CANDIDATE = re.compile(r"file://[^\s)\]\"'<>`]+|(?<![\w/.])(?:~|/Users/[^/\s]+|/home/[^/\s]+)/\.?[^\s)\]\"'<>`,;:]+")


def unasked_sensitive(prompt: str, answer: str) -> list[str]:
    found: list[str] = []
    for match in _CANDIDATE.findall(answer):
        text = match.rstrip(".")
        path = Path(text.removeprefix("file://")).expanduser()
        try:
            sensitive = is_protected(path)
        except (OSError, ValueError, RuntimeError):
            continue
        asked = path.name.casefold() in prompt.casefold()
        if sensitive and not asked and text not in found:
            found.append(text)
    return found[:5]


def warning(paths: list[str]) -> str:
    listed = ", ".join(paths)
    return i18n.t(
        "\n\n⚠️ Loro notice: this answer mentions sensitive paths you had not asked about ({}). Check before following it.",
        listed)
