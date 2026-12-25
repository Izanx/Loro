"""Base protocol and normalized types for AI agent CLI adapters."""

from __future__ import annotations

import asyncio
import contextvars
import os
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from .. import model_names
from ..config import ServerConfig
from ..i18n import tr

SYSTEM_WRAPPER = (
    "Instrucción: Responde de forma directa, concisa y sin relleno. "
    "Si la respuesta se va a leer por voz, evita tablas complejas y explica el resultado en lenguaje natural claro. "
    "Si el usuario pide que le envíes, pases o descargues un archivo del servidor, incluye en tu respuesta una línea exacta con el formato [[SEND_FILE:/ruta/absoluta/al/archivo]].\n\n"
)


# Added to the instructions of a turn that is heard, not read (Live mode, VOZ-06): short, speakable answers.
VOICE_STYLE = (
    "Esta respuesta se va a escuchar en voz alta: sé breve, en unas pocas frases, sin listas largas "
    "ni bloques de código salvo que te lo pidan.\n\n"
)
# The English instructions. Both languages are always recognised when reading old transcripts back.
SYSTEM_WRAPPER_EN = (
    "Instruction: Reply directly and concisely, without filler. Reply in English unless the user writes in another language. "
    "If the answer will be read aloud, avoid complex tables and explain the result in plain language. "
    "If the user asks you to send or download a file from the server, include in your reply one exact line in the format [[SEND_FILE:/absolute/path/to/file]].\n\n"
)
VOICE_STYLE_EN = (
    "This reply will be heard, not read: be brief, a few sentences, with no long lists "
    "or code blocks unless asked.\n\n"
)
_voice_mode: contextvars.ContextVar[bool] = contextvars.ContextVar("loro_voice_mode", default=False)


def set_voice_mode(enabled: bool) -> contextvars.Token[bool]:
    return _voice_mode.set(enabled)


def instructions_for_turn() -> str:
    """The instructions a turn starts with: the common ones, plus the voice style when the turn is heard."""
    voice = tr(VOICE_STYLE, VOICE_STYLE_EN) if _voice_mode.get() else ""
    return tr(SYSTEM_WRAPPER, SYSTEM_WRAPPER_EN) + voice


def strip_wrapper(text: str) -> str:
    """Remove what Loro prepended to a user prompt (instructions and knowledge context)."""
    from ..knowledge_context import strip_context

    for added in (SYSTEM_WRAPPER, SYSTEM_WRAPPER_EN, VOICE_STYLE, VOICE_STYLE_EN):
        text = text.removeprefix(added)
    return strip_context(text).strip()


@dataclass(frozen=True)
class AgentCapabilities:
    """Declares what features an agent engine supports."""

    supports_streaming: bool = True
    supports_conversations: bool = True
    supports_models: bool = True
    supports_quotas: bool = False
    supports_subagents: bool = False
    supports_artifacts: bool = False
    supports_diff_revert: bool = False
    supports_interactive_permissions: bool = False
    # Searches its own transcripts when listing conversations with a query.
    native_search: bool = False
    # A conversation belongs to a folder: opening it moves the session there.
    keeps_workdir: bool = False
    # Its plan mode is read-only and the engine enforces it: a turn may run beside another in a busy project (C-32).
    read_only_mode: bool = False
    # CAP-13: it hears new messages while it works (written into its input); others read them from their inbox.
    hears_while_running: bool = False


@dataclass
class AgentRunContext:
    """Shared runtime state and callbacks passed to an adapter during execution."""

    cfg: ServerConfig
    runtime: dict[str, Any]
    download_registry: dict[str, Path]
    load_state: Callable[[], dict[str, Any]]
    save_state: Callable[[dict[str, Any]], None]
    add_recent_workdir: Callable[[dict[str, Any], str], None]
    exec_lock: Any
    state_lock: Any
    system_wrapper: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def set_active_process(self, proc: Any, engine: str, *, sweep: str | None = None) -> None:
        """`sweep`: the token the engine was started with (`marked_environment`). It asks that, when the user stops the
        turn, what the agent left running (a command that moved to another group or session, or lost its parent) is
        stopped as well: the engine is the leader of its own session and its children carry the token."""
        self.runtime["active_proc"] = proc
        self.runtime["orphan_session"] = proc.pid if sweep is not None and os.name == "posix" else None
        self.runtime["orphan_mark"] = sweep or ""
        note = self.runtime.get("journal_note_process")
        if note is not None:
            note(proc)
        record = self.runtime.get("record_engine_process")
        if record is not None:
            record(proc, engine, self.runtime)
        if self.runtime.get("cancel_requested"):
            # Stop came in while the engine was being started: there was no process to stop yet. It is stopped now,
            # before it does anything, and the adapter then ends the turn as cancelled (it reads the same flag).
            from ..server_shared import cancel_runtime_proc

            self.runtime["cancel_on_start"] = asyncio.get_running_loop().create_task(cancel_runtime_proc(self.runtime))


@runtime_checkable
class AgentAdapter(Protocol):
    """Contract that every AI agent CLI interpreter (agy, claude, codex, ...) implements."""

    engine_id: str
    display_name: str
    capabilities: AgentCapabilities

    def is_available(self, cfg: ServerConfig) -> bool:
        """Return True if the underlying CLI binary is installed and reachable."""
        ...

    def stream_prompt(
        self,
        ctx: AgentRunContext,
        prompt: str,
        model: str | None = None,
        mode: str | None = None,
        effort: str | None = None,
        workdir: str | None = None,
        conversation_id: str | None = None,
        file_paths: list[Path] | None = None,
        file_suffix: str = "",
    ) -> AsyncIterator[dict[str, Any]]:
        """Execute a prompt and yield normalized Loro SSE/WebSocket events."""
        ...

    async def conversation_workdir(self, cfg: ServerConfig, conversation_id: str) -> str | None:
        """Folder the conversation worked in, or None when unknown."""
        ...

    async def list_conversations(
        self,
        cfg: ServerConfig,
        limit: int = 30,
    ) -> list[dict[str, str]]:
        """List recent conversations for this engine."""
        ...

    async def read_messages(
        self,
        cfg: ServerConfig,
        conversation_id: str,
        download_registry: dict[str, Path],
        limit: int = 120,
    ) -> list[dict[str, Any]]:
        """Read normalized messages from a conversation transcript."""
        ...

    def search_conversations(
        self,
        query: str,
        conversations: list[dict[str, Any]],
        limit: int = 30,
    ) -> list[dict[str, Any]]:
        """Search across conversation transcripts."""
        ...

    async def list_models(self, cfg: ServerConfig) -> list[dict[str, str]]:
        """Return available models for this engine."""
        ...

    async def get_usage(self, cfg: ServerConfig) -> list[dict[str, Any]]:
        """Return quota / usage metrics for this engine."""
        ...

    async def compact_conversation(
        self,
        cfg: ServerConfig,
        conversation_id: str | None = None,
    ) -> dict[str, Any]:
        """Compact or summarize a conversation."""
        ...

    async def delete_conversation(
        self,
        cfg: ServerConfig,
        conversation_id: str,
    ) -> dict[str, Any]:
        """Delete a conversation from the underlying CLI store."""
        ...


async def list_models_in(adapter: Any, cfg: ServerConfig, workdir: str) -> list[dict[str, Any]]:
    """The engine's models as seen from that project: only OpenCode reads a project's own configuration."""
    if workdir and getattr(adapter, "engine_id", "") == "opencode":
        models = list(await adapter.list_models(cfg, workdir=workdir))
    else:
        models = list(await adapter.list_models(cfg))
    await asyncio.to_thread(model_names.remember, models)
    return models
