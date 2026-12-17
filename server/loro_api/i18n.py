"""Spanish and English for what Loro itself says. What the agent writes is never translated.

The language is chosen per request: the `X-Loro-Lang` header a client sends, or the server setting.
With the setting on "auto" the browser's `Accept-Language` decides, and anything but Spanish means English.
"""

from __future__ import annotations

import contextvars
from functools import lru_cache
from pathlib import Path
from typing import Any

LANGUAGES = ("es", "en")
SETTINGS = (*LANGUAGES, "auto")
_language: contextvars.ContextVar[str] = contextvars.ContextVar("loro_language", default="es")


def resolve(configured: str, requested: str = "", accept: str = "") -> str:
    asked = requested.strip().lower()[:2]
    if asked in LANGUAGES:
        return asked
    if configured in LANGUAGES:
        return configured
    first = accept.split(",")[0].strip().lower()[:2]
    return "es" if first in ("", "es") else "en"  # an app that sends nothing keeps Spanish


def set_language(value: str) -> None:
    _language.set(value if value in LANGUAGES else "es")


def language() -> str:
    return _language.get()


@lru_cache(maxsize=1)
def _errors() -> dict[str, str]:
    path = Path(__file__).with_name("errors_es.txt")
    if not path.is_file():
        return {}
    pairs = (line.split("=>", 1) for line in path.read_text(encoding="utf-8").splitlines() if "=>" in line)
    return dict((english, spanish) for english, spanish in pairs)


def translate_error(message: str) -> str:
    """An error written in English, in the language of the request; unknown ones stay as they are."""
    return _errors().get(message, message) if language() == "es" else message


def _unescape(value: str) -> str:
    return value.replace("\\n", "\n").replace("\\\\", "\\")


@lru_cache(maxsize=1)
def _server_texts() -> dict[str, str]:
    path = Path(__file__).with_name("server_es.txt")
    if not path.is_file():
        return {}
    lines = path.read_text(encoding="utf-8").splitlines()
    pairs = (line.split("=>", 1) for line in lines if "=>" in line and not line.startswith("#"))
    return {_unescape(english): _unescape(spanish) for english, spanish in pairs}


def t(english: str, *values: object) -> str:
    """A text written in English, in the language of the request, with each `{}` replaced by a value."""
    text = _server_texts().get(english, english) if language() == "es" else english
    parts = text.split("{}")
    # SVR-05: a missing value must not drop the rest of the sentence.
    padded = [*values, *[""] * max(0, len(parts) - 1 - len(values))]
    return parts[0] + "".join(str(value) + part for value, part in zip(padded, parts[1:], strict=False))


def mark(english: str) -> str:
    """A text of a table built when the server starts: kept in English and translated when it is used."""
    return english


def localize(value: Any) -> Any:
    """The same data with every marked text in the language of the request."""
    if isinstance(value, str):
        return _server_texts().get(value, value) if language() == "es" else value
    if isinstance(value, dict):
        return {key: localize(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return type(value)(localize(item) for item in value)
    return value


def tr(spanish: str, english: str) -> str:
    return english if language() == "en" else spanish
