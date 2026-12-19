"""Orchestrator end to end with a scripted engine playing principal and executor."""

from __future__ import annotations

import asyncio
import json
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from fakes import ScriptedRegistry

from loro_api.config import ConfigManager
from loro_api.orchestrator import (
    Delegation,
    OrchestrationStore,
    OrchestratorProfile,
    executor_prompt,
    extract_delegation,
    extract_delegation_request,
    remaining_quota_percent,
    report_prompt,
    save_profile,
    workdir_snapshot,
)
from loro_api.server import create_app

TURN = "ab" * 16


class OrchestraAdapter:
    """Principal delegates once, executor edits a file and reports, principal answers."""

    engine_id = "fake"
    display_name = "Fake"

    def __init__(self, *, fail_executor: bool = False, never_stop: bool = False, quota: int | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self.fail_executor = fail_executor
        self.never_stop = never_stop
        self.quota = quota
        self.capabilities = SimpleNamespace(supports_quotas=True)

    async def get_usage(self, _config: object) -> list[dict[str, Any]]:
        return [] if self.quota is None else [{"group": "fake", "window": "5h", "remaining_percent": self.quota}]

    def is_available(self, _config: object) -> bool:
        return True

    async def read_messages(self, *_args: object) -> list[dict[str, str]]:
        return []

    async def list_conversations(self, *_args: object, **_kw: object) -> list[dict[str, Any]]:
        return [{"id": c, "title": c, "workdir": "/"} for c in ("principal-1", "executor-1", "normal-1")]

    async def stream_prompt(self, **kw: Any):  # type: ignore[no-untyped-def]
        self.calls.append(kw)
        prompt, wrapper = kw["prompt"], kw["ctx"].system_wrapper
        if prompt.startswith("Encargo de Loro"):
            yield {"type": "init", "conversation_id": "executor-1"}
            if self.fail_executor:
                yield {"type": "error", "message": "Rate limit exceeded (429)"}
                return
            target = Path(kw["workdir"]) / "hecho.txt"
            target.write_text("ok", encoding="utf-8")
            yield {"type": "status", "state": "tool", "tool_name": "edit_file", "detail": str(target), "paths": [str(target)]}
            yield {"type": "delta", "text": "Creado hecho.txt y comprobado."}
            yield {"type": "done", "conversation_id": "executor-1", "response": "Creado hecho.txt y comprobado."}
            return
        if prompt.startswith("Eres el revisor final"):
            yield {"type": "init", "conversation_id": "reviewer-1", "model": "modelo-real"}
            yield {"type": "status", "state": "tool", "tool_name": "read_file", "detail": "hecho.txt"}
            verdict = "VEREDICTO: corregir antes\nhecho.txt no tiene salto de línea."
            yield {"type": "delta", "text": verdict}
            yield {"type": "done", "conversation_id": "reviewer-1", "response": verdict}
            return
        yield {"type": "init", "conversation_id": "principal-1"}
        if prompt.startswith("[Revisión final"):
            text = "Lo mantengo: el archivo está bien."
        elif "El ejecutor no está disponible" in wrapper:
            text = "No pude delegar: la cuota del ejecutor está por debajo del umbral."
        elif prompt.startswith("[Informe del ejecutor") and not self.never_stop:
            text = "Listo: el ejecutor creó hecho.txt."
        else:
            turn = re.search(r"delegate turn=([0-9a-f]+)", wrapper)
            text = f"Se lo encargo al ejecutor.\n[[LORO:delegate turn={turn.group(1) if turn else 'x'}]]\nCrea hecho.txt con 'ok'\n[[/LORO]]"
        yield {"type": "delta", "text": text}
        yield {"type": "done", "conversation_id": "principal-1", "response": text}


def _route(app: Any, path: str, method: str = "GET") -> Any:
    return next(r.endpoint for r in app.routes if getattr(r, "path", None) == path and method in getattr(r, "methods", {method}))


class FakeRequest:
    def __init__(self, body: dict[str, Any]) -> None:
        self.body = body
        self.headers: dict[str, str] = {}

    async def json(self) -> dict[str, Any]:
        return self.body


def _events(chunks: list[Any]) -> list[dict[str, Any]]:
    text = "".join(c.decode() if isinstance(c, bytes) else c for c in chunks)
    return [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]


class DelegationParsingTests(unittest.TestCase):
    def test_valid_block_is_taken(self) -> None:
        visible, instruction = extract_delegation(f"Voy.\n[[LORO:delegate turn={TURN}]]\nHaz X\n[[/LORO]]", TURN)
        self.assertEqual((visible, instruction), ("Voy.", "Haz X"))

    def test_other_turn_or_quoted_block_is_ignored(self) -> None:
        for text in (f"[[LORO:delegate turn={'cd' * 16}]]\nHaz X\n[[/LORO]]",
                     f"```\n[[LORO:delegate turn={TURN}]]\nHaz X\n[[/LORO]]",
                     f"[[LORO:delegate turn={TURN}]]\n\n[[/LORO]]"):
            self.assertEqual(extract_delegation(text, TURN), (text, None))

    def test_snapshot_sees_files_written_by_any_means(self) -> None:
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["git", "init", "-q", tmp], check=True)
            before = workdir_snapshot(tmp)
            (Path(tmp) / "nuevo.txt").write_text("hola", encoding="utf-8")
            after = workdir_snapshot(tmp)
            changed = {p for p in before.keys() | after.keys() if before.get(p) != after.get(p)}
            self.assertEqual({Path(p).name for p in changed}, {"nuevo.txt"})
        self.assertEqual(workdir_snapshot("/nonexistent-dir"), {})

    def test_report_prompt_marks_last_round(self) -> None:
        self.assertIn("última ronda", report_prompt("hecho", 3, 3, []))
        self.assertIn("otra ronda", report_prompt("hecho", 1, 3, ["a.py"]))


class OrchestrationFlowTests(unittest.TestCase):
    def run_flow(self, adapter: OrchestraAdapter, max_rounds: int = 3, minimum: int = 0) -> tuple[list[dict[str, Any]], Any, Path]:
        temp = Path(tempfile.mkdtemp())
        cfg = ConfigManager(temp / "data")
        with patch("loro_api.server.create_registry", return_value=ScriptedRegistry(adapter)):
            app = create_app(cfg)
        profile = {"principal": {"engine": "fake", "model": "m1"}, "executor": {"engine": "fake", "model": "m2"},
                   "max_rounds": max_rounds, "min_executor_remaining_percent": minimum}
        work = temp / "proj"
        work.mkdir()

        async def run() -> list[dict[str, Any]]:
            await _route(app, "/orchestrator/profile", "PUT")(FakeRequest(profile))
            response = await _route(app, "/orchestrations/stream", "POST")(FakeRequest({"prompt": "Crea hecho.txt", "workdir": str(work)}))
            return _events([c async for c in response.body_iterator])

        return asyncio.run(run()), app, work

    def test_existing_orchestration_follows_current_profile(self) -> None:
        temp = Path(tempfile.mkdtemp())
        cfg = ConfigManager(temp / "data")
        with patch("loro_api.server.create_registry", return_value=ScriptedRegistry(OrchestraAdapter())):
            app = create_app(cfg)
        base = {"principal": {"engine": "fake", "model": "m1"}, "executor": {"engine": "fake", "model": "m2"}, "max_rounds": 3}
        work = temp / "proj"
        work.mkdir()

        async def run() -> tuple[Any, Any, list[dict[str, Any]]]:
            await _route(app, "/orchestrator/profile", "PUT")(FakeRequest(base))
            first = await _route(app, "/orchestrations/stream", "POST")(FakeRequest({"prompt": "Crea hecho.txt", "workdir": str(work)}))
            started = _events([c async for c in first.body_iterator])[0]
            oid = started["orchestration_id"]
            # C-79: the clients learn the new orchestration's folder with its id.
            self.assertEqual(Path(started["workdir"]).resolve(), work.resolve())
            await _route(app, "/orchestrator/profile", "PUT")(FakeRequest({**base, "max_rounds": 5}))
            second = await _route(app, "/orchestrations/stream", "POST")(FakeRequest({"prompt": "Otra", "orchestration_id": oid}))
            _events([c async for c in second.body_iterator])
            save_profile(cfg.data_dir / "orchestrator.json",
                         OrchestratorProfile.from_dict({**base, "principal": {"engine": "codex", "model": "x"}}))
            ask = await _route(app, "/orchestrations/stream", "POST")(FakeRequest({"prompt": "Otra", "orchestration_id": oid}))
            return oid, ask, []

        oid, ask, _ = asyncio.run(run())
        store = OrchestrationStore(cfg.data_dir / "orchestrations.sqlite3")
        stored = json.loads(store.get(oid)["profile_json"])  # type: ignore[index]
        self.assertEqual(stored["max_rounds"], 5)
        self.assertEqual(stored["principal"]["engine"], "fake")
        self.assertEqual(ask.status_code, 409)
        self.assertEqual(json.loads(ask.body)["code"], "principal_changed")

    def test_final_review_runs_once_and_the_principal_hears_it(self) -> None:
        temp = Path(tempfile.mkdtemp())
        cfg = ConfigManager(temp / "data")
        adapter = OrchestraAdapter()
        with patch("loro_api.server.create_registry", return_value=ScriptedRegistry(adapter)):
            app = create_app(cfg)
        profile = {"principal": {"engine": "fake", "model": "m1"}, "executor": {"engine": "fake", "model": "m2"},
                   "max_rounds": 3, "final_review": True}
        work = temp / "proj"
        work.mkdir()

        async def run() -> list[dict[str, Any]]:
            await _route(app, "/orchestrator/profile", "PUT")(FakeRequest(profile))
            response = await _route(app, "/orchestrations/stream", "POST")(FakeRequest({"prompt": "Crea hecho.txt", "workdir": str(work)}))
            return _events([c async for c in response.body_iterator])

        events = asyncio.run(run())
        reviews = [e for e in events if e["type"] == "report" and e.get("review")]
        self.assertEqual(len(reviews), 1)
        self.assertTrue(reviews[0]["text"].startswith("VEREDICTO: corregir antes"))
        self.assertEqual(reviews[0]["model"], "modelo-real")
        # The reviewer's own steps say they are the review's (the clients fold them into one line).
        steps = [e for e in events if e["type"] == "status" and str(e.get("executor_id", "")).startswith("review-")]
        self.assertTrue(steps)
        self.assertTrue(all(e["review"] is True and e["executor_engine"] == "fake" for e in steps))
        self.assertFalse(any(e.get("review") for e in events if e["type"] == "status" and not str(e.get("executor_id", "")).startswith("review-")))
        self.assertEqual(events[-1]["response"], "Lo mantengo: el archivo está bien.")
        review_call = next(c for c in adapter.calls if c["prompt"].startswith("Eres el revisor final"))
        self.assertEqual(review_call["mode"], "plan")

    def test_executor_report_names_the_model_that_ran_and_the_check_asked(self) -> None:
        delegation = Delegation.from_dict({"instruction": "Haz X", "verification": "pytest -q", "constraints": "No toques la API"})
        text = delegation.full_instruction()
        self.assertIn("Comprobación: pytest -q", text)
        self.assertIn("Restricciones: No toques la API", text)
        self.assertIn("Comprobación", executor_prompt(text, 1))
        self.assertIn("pytest -q", report_prompt("hecho", 1, 3, [], verification=delegation.verification))
        parsed = extract_delegation_request(
            f"[[LORO:delegate turn={TURN}]]\nComprobacion: make test\nRestricciones: nada\nHaz X\n[[/LORO]]", TURN)[1]
        assert parsed is not None
        self.assertEqual((parsed.verification, parsed.constraints, parsed.instruction), ("make test", "nada", "Haz X"))

    def test_principal_delegates_executor_reports_principal_answers(self) -> None:
        adapter = OrchestraAdapter()
        events, app, work = self.run_flow(adapter)
        kinds = [e["type"] for e in events]
        self.assertEqual(kinds[0], "orchestration")
        self.assertIn("delegation", kinds)
        self.assertIn("report", kinds)
        done = events[-1]
        self.assertEqual((done["type"], done["rounds"]), ("done", 1))
        self.assertEqual(done["response"], "Listo: el ejecutor creó hecho.txt.")
        self.assertTrue((work / "hecho.txt").exists())
        report = next(e for e in events if e["type"] == "report")
        self.assertEqual(report["files"], [str((work / "hecho.txt").resolve())])
        # Executor never sees the principal's conversation; children are detached.
        self.assertTrue(all(c["ctx"].extra.get("detached") for c in adapter.calls))
        self.assertNotIn("Crea hecho.txt\n", adapter.calls[1]["prompt"].split("te pide:")[0])
        detail = asyncio.run(_route(app, "/orchestrations/{orchestration_id}")(done["orchestration_id"]))
        self.assertEqual([m["role"] for m in detail["messages"]], ["user", "principal", "delegation", "report", "principal"])
        self.assertEqual(detail["orchestration"]["principal_conversation_id"], "principal-1")
        listed = asyncio.run(_route(app, "/conversations")(limit=20))
        self.assertEqual([c["id"] for c in listed["conversations"]], ["normal-1"])

    def test_enter_from_a_relay_and_leave_with_a_handoff(self) -> None:
        from loro_api.schemas import HandoffPreviewRequest

        adapter = OrchestraAdapter()
        temp = Path(tempfile.mkdtemp())
        with patch("loro_api.server.create_registry", return_value=ScriptedRegistry(adapter)):
            app = create_app(ConfigManager(temp / "data"))
        work = temp / "proj"
        work.mkdir()
        profile = {"principal": {"engine": "fake", "model": "m"}, "executor": {"engine": "fake", "model": "m"}}

        async def run() -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
            await _route(app, "/orchestrator/profile", "PUT")(FakeRequest(profile))
            response = await _route(app, "/orchestrations/stream", "POST")(FakeRequest({
                "prompt": "Paquete de relevo: crea hecho.txt", "workdir": str(work), "goal": "Crear hecho.txt",
                "source": {"engine": "codex", "conversation_id": "thread-9"},
            }))
            events = _events([c async for c in response.body_iterator])
            oid = events[-1]["orchestration_id"]
            links = await _route(app, "/tasks/by-conversation")("codex", "thread-9")
            none = await _route(app, "/tasks/by-conversation")("codex", "sin-tarea")
            self.assertEqual(none, {"task": None, "conversations": []})  # not a 404 on every chat opening
            preview = await _route(app, "/tasks/handoff-preview", "POST")(HandoffPreviewRequest(engine="orchestrator", conversation_id=oid))
            return events, links, preview

        events, links, preview = asyncio.run(run())
        self.assertEqual(events[-1]["type"], "done")
        self.assertEqual([c["engine"] for c in links["conversations"]], ["codex", "orchestrator"])
        self.assertIn("Crear hecho.txt", preview["packet"])
        self.assertIn("Listo: el ejecutor creó hecho.txt.", preview["packet"])
        # The principal can read the source conversation through MCP: the grant knows where it came from.
        self.assertEqual(links["task"]["title"], "Crear hecho.txt")
        exported = asyncio.run(_route(app, "/tasks/{task_id}/export.md")(links["task"]["id"]))
        text = exported.body.decode()
        self.assertIn("# Crear hecho.txt", text)
        self.assertIn("## 2. Orquestador (orquestador)", text)
        self.assertIn("### Encargo al ejecutor", text)
        self.assertIn("Listo: el ejecutor creó hecho.txt.", text)

    def test_rounds_are_limited(self) -> None:
        events, _app, _work = self.run_flow(OrchestraAdapter(never_stop=True), max_rounds=2)
        self.assertEqual(sum(1 for e in events if e["type"] == "delegation"), 2)
        self.assertEqual(events[-1]["type"], "done")
        self.assertEqual(events[-1]["rounds"], 2)

    def test_executor_failure_goes_back_to_the_principal(self) -> None:
        adapter = OrchestraAdapter(fail_executor=True)
        events, _app, _work = self.run_flow(adapter, max_rounds=1)
        failure = next(e for e in events if e["type"] == "executor_error")
        self.assertEqual(failure["error_kind"], "quota")
        self.assertTrue(adapter.calls[-1]["prompt"].startswith("[Informe del ejecutor"))
        self.assertIn("El ejecutor falló", adapter.calls[-1]["prompt"])
        self.assertIn("Estado: no terminado", adapter.calls[-1]["prompt"])  # 68
        self.assertEqual(events[-1]["type"], "done")

    def test_profile_validation(self) -> None:
        with self.assertRaises(ValueError):
            OrchestratorProfile.from_dict({"executor": {"engine": "codex"}})
        profile = OrchestratorProfile.from_dict({"principal": {"engine": "claude"}, "max_rounds": 99})
        self.assertEqual(profile.max_rounds, 6)
        self.assertFalse(profile.delegates)
        with self.assertRaises(ValueError):
            profile.validate({"codex"})
        with self.assertRaises(ValueError):
            OrchestratorProfile.from_dict({"principal": {"engine": "codex"}, "min_executor_remaining_percent": 101})

    def test_known_low_quota_skips_executor_and_principal_answers(self) -> None:
        adapter = OrchestraAdapter(quota=4)
        events, _app, work = self.run_flow(adapter, minimum=10)
        self.assertIn("quota_guard", [event["type"] for event in events])
        self.assertEqual(len(adapter.calls), 2)  # two principal turns; no executor turn
        self.assertFalse((work / "hecho.txt").exists())
        self.assertEqual(events[-1]["rounds"], 0)
        self.assertIn("No pude delegar", events[-1]["response"])

    def test_unknown_quota_does_not_block_and_group_mismatch_stays_unknown(self) -> None:
        adapter = OrchestraAdapter(quota=None)
        events, _app, work = self.run_flow(adapter, minimum=50)
        self.assertNotIn("quota_guard", [event["type"] for event in events])
        self.assertTrue((work / "hecho.txt").exists())
        self.assertIsNone(remaining_quota_percent([
            {"group": "Gemini Pro", "remaining_percent": 0},
            {"group": "Claude Sonnet", "remaining_percent": 80},
        ], "agy", "Hydrogen"))
        self.assertEqual(remaining_quota_percent([
            {"group": "Hydrogen", "window": "5h", "remaining_percent": 34},
            {"group": "Hydrogen", "window": "weekly", "remaining_percent": 12},
            {"group": "Gemini Pro", "window": "5h", "remaining_percent": 0},
        ], "agy", "hydrogen-medium"), 12)


if __name__ == "__main__":
    unittest.main()
