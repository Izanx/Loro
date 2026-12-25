"""Base class for a connector that runs one command per message and shows what it prints.

Subclass it, set `manifest`, write `command()` and expose it as `ADAPTER`. Loro takes care of the single
run slot, stop, time limit, project secrets and events. See `docs/conectores/`.
"""

from __future__ import annotations

import asyncio
import codecs
import shutil
import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from .. import i18n, project_secrets, system_limits
from ..config import ServerConfig
from ..engine_manifests import EngineManifest
from ..engine_processes import cmd_script_unsafe
from ..engines import marked_environment, process_group_kwargs, terminate_process_tree
from .base import AgentCapabilities, AgentRunContext

__all__ = ["CliAgentAdapter", "EngineManifest"]


class CliAgentAdapter:
    manifest: EngineManifest
    # Set when the connector is loaded: where it may keep its own files.
    data_dir: Path | None = None
    # Nothing is kept between messages unless a connector says otherwise.
    capabilities = AgentCapabilities(supports_conversations=False, supports_models=False)

    @property
    def engine_id(self) -> str:
        return self.manifest.id

    @property
    def display_name(self) -> str:
        return self.manifest.name

    def command(self, binary: str, prompt: str, model: str, mode: str) -> list[str]:
        """The program and its arguments. Never build a shell line: the prompt is one argument."""
        raise NotImplementedError

    def binary(self, cfg: ServerConfig) -> str | None:
        settings = cfg.engines.get(self.engine_id)
        wanted = (settings.bin if settings else "") or self.manifest.default_bin
        return shutil.which(str(Path(wanted).expanduser())) if wanted else None

    def is_available(self, cfg: ServerConfig) -> bool:
        return self.binary(cfg) is not None

    async def stream_prompt(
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
        binary = self.binary(ctx.cfg)
        if not binary:
            yield {"type": "error", "message": i18n.t("{} is not installed on the server.", self.display_name)}
            return
        async with ctx.exec_lock:
            async with ctx.state_lock:
                state = ctx.load_state()
            folder = workdir or state.get("workdir") or ctx.cfg.default_workdir
            if ctx.runtime.get("cancel_requested"):  # Stop came in while the turn was being prepared (REV10-A6)
                yield {"type": "cancelled", "message": i18n.t("Run cancelled")}
                return
            runtime = ctx.runtime
            runtime.update(active_proc=None, cancel_requested=False, running=True, conversation_id=None,
                           prompt=prompt, status="Pensando…", text="", steps=[], checklist=[], questions=[],
                           subagents=[], artifacts=[])
            started = time.monotonic()
            settings = ctx.cfg.engines.get(self.engine_id)
            limit = settings.timeout_seconds if settings else 900
            proc: asyncio.subprocess.Process | None = None
            response = ""
            try:
                args = self.command(binary, f"{ctx.system_wrapper}{prompt}{file_suffix}",
                                    model or "", mode or state.get("mode") or "auto")
                if cmd_script_unsafe(args):  # a .cmd launcher would run what the text says (MP84-05)
                    raise OSError  # the handler below tells the user it could not run
                marked, mark = marked_environment(project_secrets.environment(folder))
                launch, environment = system_limits.wrap(args, folder, self.engine_id, marked)
                proc = await asyncio.create_subprocess_exec(
                    *launch, cwd=folder, env=environment, stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, **process_group_kwargs(),
                )
                ctx.set_active_process(proc, self.engine_id, sweep=mark)
                assert proc.stdout is not None
                decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
                while chunk := await asyncio.wait_for(proc.stdout.read(4096), limit):  # silence, not duration
                    text = decoder.decode(chunk)
                    response += text
                    runtime.update(text=response, status="")
                    yield {"type": "delta", "text": text}
                code = await asyncio.wait_for(proc.wait(), limit)
                if runtime.get("cancel_requested"):
                    yield {"type": "cancelled", "response": response}
                elif code != 0:
                    yield {"type": "error", "message": i18n.t("{} ended with code {}.", self.display_name, code)}
                else:
                    yield {"type": "done", "conversation_id": "", "response": response.strip(), "attachments": [],
                           "duration_seconds": round(time.monotonic() - started, 1)}
            except TimeoutError:
                yield {"type": "error", "message": i18n.t("{} exceeded the time limit.", self.display_name)}
            except OSError:
                yield {"type": "error", "message": i18n.t("Could not run {}.", self.display_name)}
            finally:
                if proc is not None and proc.returncode is None:
                    await terminate_process_tree(proc)
                runtime.update(running=False, active_proc=None, status="")

    # A connector without its own history answers every question about it with nothing.
    async def conversation_workdir(self, cfg: ServerConfig, conversation_id: str) -> str | None:
        return None

    async def list_conversations(self, cfg: ServerConfig, limit: int = 30) -> list[dict[str, str]]:
        return []

    async def read_messages(
        self, cfg: ServerConfig, conversation_id: str, download_registry: dict[str, Path], limit: int = 120,
    ) -> list[dict[str, Any]]:
        return []

    def search_conversations(
        self, query: str, conversations: list[dict[str, Any]], limit: int = 30,
    ) -> list[dict[str, Any]]:
        return []

    async def list_models(self, cfg: ServerConfig) -> list[dict[str, str]]:
        return []

    async def get_usage(self, cfg: ServerConfig) -> list[dict[str, Any]]:
        return []

    async def compact_conversation(self, cfg: ServerConfig, conversation_id: str | None = None) -> dict[str, Any]:
        raise RuntimeError(f"{self.display_name} no permite compactar.")

    async def delete_conversation(self, cfg: ServerConfig, conversation_id: str) -> dict[str, Any]:
        raise RuntimeError(f"{self.display_name} no guarda conversaciones.")
