"""Scripted fake engine for end-to-end tests of relays and chats without spending real quota.

Test-only: never shipped. Each scenario mimics what a real adapter yields.
"""

from __future__ import annotations

import asyncio
import re
import sys
from pathlib import Path
from typing import Any

SCENARIOS = {"ok", "edit", "quota_before", "claude_real_quota", "quota_after_edit", "fail_mid", "hang", "memory"}


def python_program(folder: Path, name: str, script: str) -> Path:
    """A fake engine written in Python that the server can start like the real program.

    On macOS and Linux it is the script itself with a `#!python` line. Windows ignores that line, so it gets a `.cmd` that
    runs the script with this same Python: no `sh`, no `sleep`, nothing the system may lack."""
    if sys.platform != "win32":
        program = folder / name
        program.write_text(f"#!{sys.executable}\n{script}", encoding="utf-8")
        program.chmod(0o755)
        return program
    (folder / f"{name}.py").write_text(script, encoding="utf-8")
    program = folder / f"{name}.cmd"
    program.write_text(f'@"{sys.executable}" "{folder / (name + ".py")}" %*\r\n', encoding="utf-8")
    return program



class JsonBody:
    """What a route reads from its request when it is called directly: the parsed JSON body."""

    def __init__(self, data: Any) -> None:
        self._data = data

    async def json(self) -> Any:
        return self._data


class ScriptedAdapter:
    engine_id = "fake"
    display_name = "Fake"

    def __init__(self, scenario: str = "ok", conversation_id: str = "fake-thread") -> None:
        assert scenario in SCENARIOS, scenario
        self.scenario = scenario
        self.conversation_id = conversation_id
        self.calls: list[dict[str, Any]] = []
        self.release = asyncio.Event()  # lets "hang" finish when a test decides

    def is_available(self, _config: object) -> bool:
        return True

    async def read_messages(self, *_args: object) -> list[dict[str, str]]:
        return [{"role": "user", "text": "Objetivo de prueba"}, {"role": "assistant", "text": "Trabajando"}]

    def _edit(self, workdir: str) -> dict[str, Any]:
        target = Path(workdir) / "fake-edit.txt"
        target.write_text("editado por el motor simulado\n", encoding="utf-8")
        return {"type": "status", "state": "tool", "tool_name": "edit_file", "detail": str(target),
                "step_state": "DONE", "paths": [str(target)]}

    async def stream_prompt(self, **kwargs: Any):  # type: ignore[no-untyped-def]
        self.calls.append(kwargs)
        workdir = str(kwargs.get("workdir") or ".")
        yield {"type": "init", "conversation_id": self.conversation_id}
        if self.scenario == "quota_before":
            yield {"type": "error", "message": "You've hit your usage limit. Try again in 2 hours."}
            return
        if self.scenario == "claude_real_quota":
            yield {"type": "error", "message": "You've hit your 5-hour limit · resets 11:50am (Europe/Madrid)"}
            return
        yield {"type": "status", "state": "tool", "tool_name": "view_file", "detail": "README.md", "step_state": "DONE"}
        if self.scenario in {"edit", "quota_after_edit"}:
            yield self._edit(workdir)
        if self.scenario == "quota_after_edit":
            yield {"type": "error", "message": "Rate limit exceeded (429)"}
            return
        if self.scenario == "fail_mid":
            yield {"type": "delta", "text": "Empiezo…"}
            yield {"type": "error", "message": "El proceso terminó de forma inesperada"}
            return
        if self.scenario == "hang":
            await self.release.wait()
        if self.scenario == "memory":
            # Like a real agent: quote the turn id Loro gave in the context block.
            wrapper = kwargs["ctx"].system_wrapper
            turn = re.search(r"(?:turn=|Turno )([0-9a-f]{16,64})", wrapper)
            yield {"type": "delta", "text": "Hecho.\n"}
            yield {"type": "delta", "text": (
                f"[[LORO:memory turn={turn.group(1) if turn else 'none'} scope=general category=entorno]]\n"
                "Los logs están en ~/Library/Application Support/Loro\n[[/LORO]]\n"
            )}
            yield {"type": "done", "conversation_id": self.conversation_id, "response": "Hecho."}
            return
        yield {"type": "delta", "text": "Hecho."}
        yield {"type": "done", "conversation_id": self.conversation_id, "response": "Hecho."}


class ScriptedRegistry:
    def __init__(self, adapter: ScriptedAdapter) -> None:
        self.adapter = adapter
        self.codex = adapter
        self.claude = adapter
        self.opencode = adapter

    def get_adapter(self, _engine: str | None = None) -> ScriptedAdapter:
        return self.adapter

    def list_adapters(self) -> list[ScriptedAdapter]:
        return [self.adapter]
