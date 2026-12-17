"""Delegation blocks written with the wrong closing tag (the failed Antigravity-principal test)."""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from typing import Any

from loro_api.orchestrator import (
    Executor,
    OrchestrationStore,
    OrchestratorProfile,
    Participant,
    extract_delegation_requests,
    run_orchestration,
)

TURN = "a0df2db156b54241b7009ed4d17a5eb2"


def block(executor: str, area: str, scope: str, close: str) -> str:
    return (f"[[LORO:delegate turn={TURN} executor={executor}]]\nÁrea: {area}\nDificultad: alta\nEscribe: sí\n"
            f"Capacidades: run\nÁmbito: {scope}\nMotivo: auditoría\n\nObjetivo:\nHaz el informe en {scope}.\n{close}")


class ClosingTagTests(unittest.TestCase):
    def test_the_real_failure_three_blocks_closed_with_the_delegate_tag(self) -> None:
        text = ("Voy a lanzar tres análisis en paralelo.\n\n"
                + block("gemini-1", "seguridad", "informes/pruebas/01.md", "[[/LORO:delegate]]") + "\n\n"
                + block("codex-1", "arquitectura", "informes/pruebas/02.md", "[[/LORO:delegate]]") + "\n\n"
                + block("codex-1", "interfaz", "informes/pruebas/03.md", "[[/LORO:delegate]]"))
        visible, requests = extract_delegation_requests(text, TURN)
        self.assertEqual(len(requests), 3)  # before: 0, the answer ended with raw markup and nothing was delegated
        self.assertEqual([r.executor_id for r in requests], ["gemini-1", "codex-1", "codex-1"])
        self.assertEqual(requests[0].area, "codigo-sencillo")  # «seguridad» is not an area: it falls back
        self.assertEqual(visible, "Voy a lanzar tres análisis en paralelo.")

    def test_the_documented_closing_still_works(self) -> None:
        _, requests = extract_delegation_requests("Hola\n" + block("codex-1", "pruebas", "a.md", "[[/LORO]]"), TURN)
        self.assertEqual(len(requests), 1)

    def test_a_block_of_another_turn_is_still_ignored(self) -> None:
        text = block("codex-1", "pruebas", "a.md", "[[/LORO:delegate]]").replace(TURN, "b" * 32)
        self.assertEqual(extract_delegation_requests(text, TURN)[1], [])


class MalformedBlockRetryTests(unittest.TestCase):
    def run_flow(self, first_reply: str, second_reply: str) -> tuple[list[dict[str, Any]], dict[str, int]]:
        calls = {"principal": 0, "executor": 0, "notices": 0}
        with tempfile.TemporaryDirectory() as tmp:
            store = OrchestrationStore(Path(tmp) / "o.sqlite3")
            store.initialize()
            profile = OrchestratorProfile(principal=Participant("claude", mode="plan"),
                                          executors=[Executor("codex", id="codex-1", default=True)])
            orch = store.create("t", tmp, profile)

            async def run_child(turn: Any):  # type: ignore[no-untyped-def]
                if turn.role == "principal":
                    calls["principal"] += 1
                    if "[Aviso de Loro]" in turn.prompt:
                        calls["notices"] += 1
                    if calls["principal"] == 1:
                        reply = first_reply.replace("TURN", turn.turn_id)
                    elif calls["principal"] == 2 and calls["notices"]:
                        reply = second_reply.replace("TURN", turn.turn_id)
                    else:
                        reply = "Terminado."
                    yield {"type": "done", "conversation_id": "p", "response": reply}
                    return
                calls["executor"] += 1
                yield {"type": "done", "conversation_id": "e", "response": "## Informe\nCambios: ninguno"}

            async def save(fn: Any, *args: Any) -> Any:
                return fn(*args)

            async def go() -> list[dict[str, Any]]:
                return [ev async for ev in run_orchestration(
                    orchestration=orch, profile=profile, prompt="Hazlo", store=store, run_child=run_child,
                    files_changed=lambda _e: [], save=save)]

            return asyncio.run(go()), calls

    GOOD = "Lo encargo.\n[[LORO:delegate turn=TURN executor=codex-1]]\nEscribe: no\nHaz algo\n[[/LORO]]"
    UNCLOSED = "Lo encargo.\n[[LORO:delegate turn=TURN executor=codex-1]]\nEscribe: no\nHaz algo"

    def test_an_unreadable_block_gets_one_chance_to_be_rewritten(self) -> None:
        events, calls = self.run_flow(self.UNCLOSED, self.GOOD)
        self.assertEqual(calls["notices"], 1)
        self.assertEqual(calls["executor"], 1)  # the second attempt did delegate
        self.assertEqual(events[-1]["type"], "done")
        self.assertNotIn("LORO", events[-1]["response"])

    def test_it_does_not_loop_when_the_second_try_is_also_unreadable(self) -> None:
        events, calls = self.run_flow(self.UNCLOSED, self.UNCLOSED)
        self.assertEqual((calls["notices"], calls["executor"]), (1, 0))
        self.assertEqual(events[-1]["type"], "done")

    def test_a_normal_answer_is_not_questioned(self) -> None:
        events, calls = self.run_flow("Todo bien, nada que encargar.", "")
        self.assertEqual((calls["notices"], calls["executor"]), (0, 0))
        self.assertEqual(events[-1]["response"], "Todo bien, nada que encargar.")

class LateHeaderTests(unittest.TestCase):
    """C-102: a header written after the first line of text is not read as a header; the reader says which."""

    def parse(self, body: str):
        text = f"[[LORO:delegate turn={TURN} executor=codex]]\n{body}\n[[/LORO]]"
        _, requests = extract_delegation_requests(text, TURN)
        return requests[0]

    def test_a_header_after_the_text_is_reported(self) -> None:
        request = self.parse("Área: codigo-sencillo\nHaz el cambio.\nÁmbito: server/x.py\nComprobación: test")
        self.assertEqual(request.scope, [])
        self.assertEqual(request.late_headers, ["Ámbito", "Comprobación"])

    def test_headers_at_the_top_are_not_late(self) -> None:
        request = self.parse("Área: codigo-sencillo\nÁmbito: server/x.py\n\nHaz el cambio.")
        self.assertEqual(request.scope, ["server/x.py"])
        self.assertEqual(request.late_headers, [])

    def test_quoted_words_are_not_flagged(self) -> None:
        for body in ("Haz el cambio y explica qué hace Ámbito en el código.",
                     "Haz el cambio.\nCita en el informe: «Ámbito: servidor» tal cual.",
                     "Haz el cambio.\n```\nÁmbito: server/x.py\n```",
                     "Haz el cambio.\nEl título: algo\nid: 3"):
            self.assertEqual(self.parse(body).late_headers, [], body)


if __name__ == "__main__":
    unittest.main()
