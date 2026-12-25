"""Message cleanup, conversation titles and attachment markers."""

from __future__ import annotations

import logging
import re
import uuid
from pathlib import Path
from typing import Any

from . import i18n, legacy_markers
from .config import get_temp_dir
from .knowledge_context import strip_context
from .protected_paths import is_protected

# A marker is a command only on a line of its own: up to three spaces of indentation (four would be a Markdown
# code block) and an optional list bullet are accepted, anything else on the line makes it plain text.
_SEND_FILE_RE = re.compile(r"^ {0,3}(?:[-*+][ \t]+)?\[\[SEND_FILE:([^\]\r\n]+)\]\][ \t]*$")
_CODE_FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")


_FILLER_PREFIX_RE = re.compile(
    r"^(?:oye|mira|hola|buenas|por favor|puedes|podrías|quiero que|necesito que|me gustaría que|"
    r"haz que|ayúdame a|dime|please|can you|could you|i want you to|i need you to|help me)\b[\s,:-]*",
    re.IGNORECASE,
)
_TRAILING_STOPWORDS = {
    "el", "la", "los", "las", "un", "una", "unos", "unas", "de", "del", "al", "a", "en",
    "con", "por", "para", "que", "y", "o", "e", "u", "mi", "mis", "tu", "su",
    "the", "an", "to", "for", "of", "in", "on", "with", "and", "or", "my",
}


# How the instructions Loro adds start, in either language, to recognise them in saved transcripts.
WRAPPER_STARTS = ("Instrucción: Responde de forma directa", "Instruction: Reply directly and concisely")


TITLE_MAX_CHARS = 80  # the menu cuts by width on its own; this only stops absurd titles


def generate_smart_title(raw_prompt: str, max_words: int = 4) -> str:
    text = (raw_prompt or "").strip()
    if "[Nuevo mensaje del usuario]" in text:
        text = text.split("[Nuevo mensaje del usuario]", 1)[1].strip()
    text = re.sub(r"\[(?:Archivos/imágenes adjuntos|Files/images attached)[^\]]*\]", "", text).strip()
    text = re.sub(r"https?://\S+", "", text).strip()
    text = re.sub(r"\s+", " ", text).strip(" \t\r\n.,;:!?¡¿\"'")
    for _ in range(3):
        updated = _FILLER_PREFIX_RE.sub("", text).strip(" \t\r\n.,;:!?¡¿\"'")
        if updated == text:
            break
        text = updated
    if not text:
        return i18n.t("New conversation")
    words = [w.strip(".,;:!?¡¿\"'()[]{}") for w in text.split() if w.strip(".,;:!?¡¿\"'()[]{}")]
    if not words:
        return i18n.t("New conversation")
    chosen = words[:max_words]
    while len(chosen) > 2 and chosen[-1].lower() in _TRAILING_STOPWORDS:
        chosen.pop()
    title = " ".join(w if w.isupper() and len(w) > 1 else w.capitalize() for w in chosen)
    if len(title) > TITLE_MAX_CHARS:
        title = title[:TITLE_MAX_CHARS - 1].rstrip() + "…"
    return title


def _clean_user_transcript_content(raw: str) -> str:
    m = re.search(r"<USER_REQUEST>\s*([\s\S]*?)\s*</USER_REQUEST>", raw)
    text = m.group(1) if m else raw
    if text.startswith(WRAPPER_STARTS):
        parts = text.split("\n\n", 1)
        text = parts[1] if len(parts) > 1 else text
    from .adapters.base import (  # deferred because adapters import engine helpers
        VOICE_STYLE,
        VOICE_STYLE_EN,
    )

    return strip_context(text.removeprefix(VOICE_STYLE).removeprefix(VOICE_STYLE_EN)).strip()


def extract_send_files(text_out: str, download_registry: dict[str, Path]) -> tuple[str, list[dict[str, Any]]]:
    attachments: list[dict[str, Any]] = []
    seen_paths: set[str] = set()
    visible: list[str] = []
    fence: str | None = None
    # A marker is a command only on its own line outside Markdown code. Examples in prose stay visible.
    for line in _without_final_proposals(text_out).splitlines(keepends=True):
        content = line.rstrip("\r\n")
        ending = line[len(content):]
        opening = _CODE_FENCE_RE.match(content)
        if opening:
            ticks = opening.group(1)
            if fence is None:
                fence = ticks
            elif ticks[0] == fence[0] and len(ticks) >= len(fence) and not content[opening.end():].strip():
                fence = None
            visible.append(line)
            continue
        match = _SEND_FILE_RE.match(content) if fence is None else None
        if match is None:
            visible.append(line)
            continue
        raw_path = match.group(1).strip()
        fp = Path(raw_path).expanduser()
        if fp.is_file():
            if is_protected(fp):
                logging.getLogger("loro-api").warning("[[SEND_FILE]] refused for a protected path: %s", fp.name)
                visible.append(f"(No se envió «{fp.name}»: está en una ruta protegida.){ending}")
                continue
            rp = str(fp.resolve())
            if rp in seen_paths:
                continue
            seen_paths.add(rp)
            fid = uuid.uuid4().hex[:16]
            download_registry[fid] = Path(rp)
            attachments.append({
                "id": fid,
                "name": fp.name,
                "filename": fp.name,  # the field user attachments use; the web only looked at this one
                "is_image": fp.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".gif"},
                "size": fp.stat().st_size,
            })
        else:
            # Say it instead of swallowing the line: the agent told the user a file was coming.
            visible.append(f"(No se envió «{fp.name or raw_path}»: el archivo no existe.){ending}")
    cleaned = "".join(visible).strip()
    return cleaned, attachments


# Memory and skill proposals are read once, when the turn ends; what the user sees only hides them.
# The name an agent proposes for a new conversation is read once, when the turn ends (see `extract_title`).
_TITLE_BLOCK_RE = re.compile(
    r"^[ \t]*\[\[LORO:title turn=[0-9A-Za-z-]+\]\][ \t]*\n.{1,200}?[ \t]*\n[ \t]*\[\[/LORO\]\][ \t]*(?:\n|\Z)",
    re.MULTILINE,
)


# The task state an agent without MCP ends its answer with (read once, when the turn ends).
_STATE_BLOCK_RE = re.compile(
    r"^[ \t]*\[\[LORO:state turn=[0-9A-Za-z-]+\]\][ \t]*\n[\s\S]{1,6000}?\n[ \t]*\[\[/LORO\]\][ \t]*(?:\n|\Z)",
    re.MULTILINE,
)


# A read-only turn said it needs to change files (C-32): the clients already offered what to do back then.
_NEEDS_WRITE_RE = re.compile(
    r"^[ \t]*\[\[LORO:needs_write turn=[0-9A-Za-z-]+\]\][ \t]*(?:\n[ \t]*\[\[/LORO\]\][ \t]*)?(?:\n|\Z)",
    re.MULTILINE,
)


def strip_title_blocks(text: str) -> str:
    """For a conversation read again from history: the proposed name was applied back then, so it is not shown;
    neither is the hidden mark of a read-only answer that needed to write."""
    text = legacy_markers.normalize(text)
    if "LORO:title" in text:
        text = _TITLE_BLOCK_RE.sub("", text).rstrip()
    if "LORO:state" in text:
        text = _STATE_BLOCK_RE.sub("", text).rstrip()
    if "LORO:needs_write" in text:
        text = _NEEDS_WRITE_RE.sub("", text).rstrip()
    return text


_PROPOSAL_OPEN_RE = re.compile(r"\n?\[\[LORO:(?:memory|skill) [^\]\n]*\]\]\n")
_BLOCK_CLOSE_RE = re.compile(r"\n\[\[/LORO\]\]")


def _without_final_proposals(text: str) -> str:
    """The text without the memory and skill blocks it ends with, read from the end, each part of the text once.
    One regular expression for all of them took seconds with 16 blocks and froze the server (review 0.9.0)."""
    closes = [match.span() for match in _BLOCK_CLOSE_RE.finditer(text)]
    cut = len(text)
    for index in range(len(closes) - 1, -1, -1):
        start, end = closes[index]
        if text[end:cut].strip():  # something else after this block: it is not at the end
            break
        opening = _PROPOSAL_OPEN_RE.search(text, closes[index - 1][1] if index else 0, start + 1)
        if opening is None:  # a block of another kind
            break
        cut = opening.start()
    return text[:cut]


def strip_proposal_blocks(text: str) -> str:
    """The answer without the memory and skill proposals an agent ends it with (read apart, at the end of the turn)."""
    text = legacy_markers.normalize(text)
    return _without_final_proposals(text) if "[[LORO:" in text else text


_ATTACHED_FILES_RE = re.compile(
    r"\s*\[(?:Archivos/imágenes adjuntos en el servidor para inspeccionar|Files/images attached on the server to inspect):\s*([^\]]+)\]\s*",
    re.IGNORECASE,
)


def _is_own_upload(path: Path) -> bool:
    """Only files Loro itself stored as uploads may be offered for download from a message's text.

    The marker is plain text inside a user message, so anyone able to send one could otherwise
    name any file of the Mac (an SSH key, Loro's own configuration) and get a download link.
    """
    try:
        resolved = path.resolve()
        return (
            resolved.name.startswith("loro_api_file_")
            and resolved.parent == get_temp_dir().resolve()
            and not is_protected(resolved)
        )
    except OSError:
        return False


def _extract_user_attachments(
    text: str,
    download_registry: dict[str, Path],
) -> tuple[str, list[dict[str, Any]]]:
    attachments: list[dict[str, Any]] = []
    image_exts = {".jpg", ".jpeg", ".png", ".webp", ".gif"}

    def _repl(match: re.Match[str]) -> str:
        raw_paths = match.group(1)
        for raw in raw_paths.split(","):
            p = Path(raw.strip()).expanduser()
            if not p.name:
                continue
            fname = p.name
            if fname.startswith("loro_api_file_"):
                fid = fname[len("loro_api_file_"):]
            else:
                fid = f"{uuid.uuid4().hex[:12]}_{fname}"
            if p.is_file() and _is_own_upload(p):
                download_registry[fid] = p
            attachments.append({
                "id": fid,
                "filename": fname,
                "is_image": p.suffix.lower() in image_exts,
                "url": f"/files/{fid}",
            })
        return ""

    cleaned = _ATTACHED_FILES_RE.sub(_repl, text).strip()
    return cleaned, attachments


def with_user_attachments(
    messages: list[dict[str, Any]], download_registry: dict[str, Path]
) -> list[dict[str, Any]]:
    """User messages with the server's attachment note turned into attachments (thumbnails in the clients).

    Returns new dicts for the messages it changes: adapters may hand out cached lists.
    """
    result = []
    for message in messages:
        if message.get("role") == "user":
            text, attachments = _extract_user_attachments(str(message.get("text") or ""), download_registry)
            if attachments:
                message = {**message, "text": text, "attachments": attachments}
        result.append(message)
    return result
