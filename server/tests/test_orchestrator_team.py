"""Team of executors (design doc §15): profile, delegation parsing, B2 selection, report, store."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from typing import Any

from loro_api.orchestrator import (
    ChildTurn,
    Delegation,
    OrchestrationStore,
    OrchestratorProfile,
    choose_executor,
    extract_delegation_request,
    parse_report,
    run_orchestration,
)
from loro_api.orchestrator.routing import describe_assignment, requested_blocked

TURN = "ab" * 16
BASE = {"principal": {"engine": "agy"}, "max_rounds": 3}


def team(*workers: dict[str, Any], **extra: Any) -> OrchestratorProfile:
    return OrchestratorProfile.from_dict({**BASE, "executors": list(workers), **extra})


CODEX = {"id": "codex-1", "engine": "codex", "cost": "low", "aptitudes": {"comandos": 5, "interfaz": 2}}
CLAUDE = {"id": "claude-1", "engine": "claude", "cost": "high", "aptitudes": {"comandos": 4, "interfaz": 5}}


def choose(profile: OrchestratorProfile, request: Delegation, quotas: dict[str, int] | None = None,
           history: list[dict[str, Any]] | None = None, failing: dict[str, str] | None = None):  # type: ignore[no-untyped-def]
    async def remaining(engine: str, _model: str) -> int | None:
        return (quotas or {}).get(engine)

    return asyncio.run(choose_executor(
        profile, request, "/tmp", remaining, {"agy", "codex", "claude", "opencode"}, set(), history,
        (lambda engine, _model="": (failing or {}).get(engine)),
    ))


class ProfileTests(unittest.TestCase):
    def test_legacy_single_executor_becomes_a_default_team_member(self) -> None:
        p = OrchestratorProfile.from_dict({**BASE, "executor": {"engine": "codex", "model": "m"}})
        self.assertEqual([(w.id, w.engine, w.default) for w in p.executors], [("codex-1", "codex", True)])
        self.assertEqual(p.executors[0].aptitudes["interfaz"], 3)  # neutral base
        assert p.executor is not None
        self.assertEqual(p.executor.engine, "codex")

    def test_validation(self) -> None:
        bad: list[dict[str, Any]] = [
            {"executors": [CODEX, CODEX]},
            {"executors": [{**CODEX, "default": True}, {**CLAUDE, "default": True}]},
            {"executors": [{**CODEX, "aptitudes": {"interfaz": 7}}]},
            {"executors": [{**CODEX, "aptitudes": {"cocina": 3}}]},
            {"executors": [{**CODEX, "cost": "gratis"}]},
            {"executors": [{**CODEX, "id": f"c{i}"} for i in range(7)]},
        ]
        for extra in bad:
            with self.assertRaises(ValueError, msg=str(extra)):
                OrchestratorProfile.from_dict({**BASE, **extra})


class DelegationParsingTests(unittest.TestCase):
    def test_block_with_executor_and_fields(self) -> None:
        text = (f"Voy.\n[[LORO:delegate turn={TURN} executor=claude-1]]\nMotivo: interfaz\nÁrea: interfaz\n"
                "Dificultad: alta\nEscribe: sí\nÁmbito: web/static, web/chat.html\nRediseña el panel\n[[/LORO]]")
        visible, d = extract_delegation_request(text, TURN)
        self.assertEqual(visible, "Voy.")
        assert d is not None
        self.assertEqual((d.executor_id, d.area, d.difficulty, d.writes, d.scope, d.instruction),
                         ("claude-1", "interfaz", "alta", True, ["web/static", "web/chat.html"], "Rediseña el panel"))

    def test_short_capability_codes_are_accepted(self) -> None:
        d = Delegation.from_dict({"instruction": "x", "required_capabilities": ["run", "build"]})
        self.assertEqual(d.required_capabilities, ["run_commands", "build_and_test"])
        text = f"[[LORO:delegate turn={TURN}]]\nCapacidades: run, build\nCompila\n[[/LORO]]"
        request = extract_delegation_request(text, TURN)[1]
        assert request is not None
        self.assertEqual(request.required_capabilities, ["run_commands", "build_and_test"])
        with self.assertRaises(ValueError):
            Delegation.from_dict({"instruction": "x", "required_capabilities": ["volar"]})

    def test_unknown_area_falls_back_instead_of_dropping_the_task(self) -> None:
        text = f"[[LORO:delegate turn={TURN}]]\nÁrea: archivos\nHaz X\n[[/LORO]]"
        request = extract_delegation_request(text, TURN)[1]
        assert request is not None
        self.assertEqual(request.area, "codigo-sencillo")

    def test_labels_without_accents_and_windows_paths(self) -> None:
        text = f"[[LORO:delegate turn={TURN}]]\nArea: pruebas\nAmbito: web\nHaz X\n[[/LORO]]"
        request = extract_delegation_request(text, TURN)[1]
        assert request is not None
        self.assertEqual((request.area, request.scope, request.instruction), ("pruebas", ["web"], "Haz X"))
        for bad in (["..\\secreto"], ["C:\\Users\\x"], ["C:/Users/x"]):
            with self.assertRaises(ValueError):
                Delegation.from_dict({"instruction": "x", "scope": bad})

    def test_bad_fields_keep_the_text_visible(self) -> None:
        for body in ("Escribe: quizá\nHaz X", "Ámbito: /etc\nHaz X"):
            text = f"[[LORO:delegate turn={TURN}]]\n{body}\n[[/LORO]]"
            self.assertEqual(extract_delegation_request(text, TURN), (text, None))


class SelectionTests(unittest.TestCase):
    def test_easy_task_goes_to_the_cheap_one(self) -> None:
        worker, _c, _r = choose(team(CODEX, CLAUDE), Delegation("lista archivos", area="comandos", difficulty="baja"))
        self.assertEqual(worker.id, "codex-1")

    def test_hard_task_goes_to_the_most_able(self) -> None:
        worker, _c, _r = choose(team(CODEX, CLAUDE), Delegation("rediseña", area="interfaz", difficulty="alta"))
        self.assertEqual(worker.id, "claude-1")

    def test_preference_is_respected_only_within_the_margin(self) -> None:
        # comandos/media: codex 3·5−1·1.5 = 13.5; opus 3·5−2·1.5 = 12 → within 2 points: respected.
        opus = {"id": "opus-1", "engine": "claude", "cost": "normal", "aptitudes": {"comandos": 5}}
        close, _c, _r = choose(team(CODEX, opus), Delegation("x", executor_id="opus-1", area="comandos", difficulty="media"))
        self.assertEqual(close.id, "opus-1")
        # comandos/media: claude 3·4−3·1.5 = 7.5 is 6 points below codex → the best is used.
        far, _c, _r = choose(team(CODEX, CLAUDE), Delegation("x", executor_id="claude-1", area="comandos", difficulty="media"))
        self.assertEqual(far.id, "codex-1")
        hard, _c, reason = choose(team(CODEX, CLAUDE), Delegation("x", executor_id="codex-1", area="interfaz", difficulty="alta"))
        self.assertEqual(hard.id, "claude-1")
        self.assertIn("aptitud", reason)

    def test_hard_filters(self) -> None:
        ro = {**CLAUDE, "mode": "plan"}
        worker, _c, _r = choose(team(CODEX, ro), Delegation("x", area="interfaz", difficulty="baja", writes=True))
        self.assertEqual(worker.id, "codex-1")  # the read-only one cannot write
        worker, cands, _r = choose(team(CODEX, CLAUDE, min_executor_remaining_percent=20),
                                   Delegation("x", area="comandos", difficulty="baja"), quotas={"codex": 5})
        self.assertEqual(worker.id, "claude-1")
        self.assertTrue(next(c for c in cands if c["id"] == "codex-1")["rejection"].startswith("cuota"))
        worker, _c, _r = choose(team(CODEX, CLAUDE), Delegation("x", area="comandos", difficulty="baja"),
                                failing={"codex": "sesión caducada"})
        self.assertEqual(worker.id, "claude-1")
        worker, _c, msg = choose(team(CODEX), Delegation("x", required_capabilities=["install_and_deploy"]))
        self.assertIsNone(worker)
        self.assertIn("capacidades", msg)

    def test_a_blocked_requested_executor_is_reported_not_replaced_silently(self) -> None:
        # C-75: the principal asked for claude-1 but it is under its quota threshold; codex-1 would take it.
        request = Delegation("x", executor_id="claude-1", area="comandos", difficulty="baja")
        profile = team(CODEX, CLAUDE, min_executor_remaining_percent=20)
        worker, cands, _r = choose(profile, request, quotas={"claude": 5})
        self.assertEqual(worker.id, "codex-1")
        text = requested_blocked(request, cands, worker)
        self.assertIn("claude-1", text)
        self.assertIn("codex-1", text)
        # Nothing to say when the requested one is free, when nothing was requested or when nobody else is chosen.
        free, cands, _r = choose(profile, request)
        self.assertEqual(requested_blocked(request, cands, free), "")
        worker, cands, _r = choose(profile, Delegation("x", area="comandos", difficulty="baja"), quotas={"claude": 5})
        self.assertEqual(requested_blocked(Delegation("x", area="comandos"), cands, worker), "")
        self.assertEqual(requested_blocked(request, cands, None), "")

    def test_the_delegate_preview_matches_what_the_launch_does(self) -> None:  # C-107
        profile = team(CODEX, CLAUDE, min_executor_remaining_percent=20)
        request = Delegation("x", executor_id="claude-1", area="comandos", difficulty="baja")
        # The proposed one is blocked: the launch gives the task to nobody, so the preview must not promise codex-1.
        worker, cands, why = choose(profile, request, quotas={"claude": 5})
        text = describe_assignment(request, worker, cands, why)
        self.assertNotIn("will give it to", text)
        self.assertIn("claude-1", text)
        # Free and as proposed: it just says who.
        worker, cands, why = choose(profile, request)
        self.assertIn("claude-1", describe_assignment(request, worker, cands, why))
        # Nobody can take it.
        worker, cands, why = choose(team(CODEX), Delegation("x", required_capabilities=["install_and_deploy"]))
        self.assertIn("ningún ejecutor", describe_assignment(Delegation("x"), worker, cands, why))

    def test_unknown_quota_never_blocks(self) -> None:
        worker, _c, _r = choose(team(CODEX, min_executor_remaining_percent=90), Delegation("x", area="comandos"))
        self.assertEqual(worker.id, "codex-1")

    def test_unknown_preferred_id_uses_the_default(self) -> None:
        worker, _c, reason = choose(team(CODEX, {**CLAUDE, "default": True}), Delegation("x", executor_id="nadie"))
        self.assertEqual(worker.id, "claude-1")
        self.assertIn("no existe", reason)

    def test_continuity_keeps_the_same_executor(self) -> None:
        history = [{"role": "user", "text": "u", "meta": {}},
                   {"role": "report", "text": "ok", "meta": {"executor_id": "claude-1", "delegation_id": "d1"}}]
        # revision/media (neutral 3 each): codex 7.5, claude 4.5; continuity +4 → claude 8.5 wins.
        request = Delegation("arregla", area="revision", difficulty="media", continues="d1")
        self.assertEqual(choose(team(CODEX, CLAUDE), request)[0].id, "codex-1")
        self.assertEqual(choose(team(CODEX, CLAUDE), request, history=history)[0].id, "claude-1")


class ReportTests(unittest.TestCase):
    def test_structured_report_is_compacted(self) -> None:
        text = "mucho ruido\n" * 50 + "## Informe\nCambios: a.py\nComandos: " + "\n".join(f"cmd{i} → ok" for i in range(20)) + "\nPendiente: nada\nRiesgos: ninguno"
        out = parse_report(text)
        self.assertTrue(out.startswith("Cambios: a.py"))
        self.assertIn("cmd9", out)
        self.assertNotIn("cmd15", out)
        self.assertNotIn("ruido", out)

    def test_missing_block_keeps_start_and_end_with_a_mark(self) -> None:
        text = "inicio " + "x" * 9000 + " final"
        out = parse_report(text)
        self.assertTrue(out.startswith("inicio"))
        self.assertTrue(out.endswith("final"))
        self.assertIn("loro_read_report", out)
        self.assertLessEqual(len(out), 6000)


class StoreMigrationTests(unittest.TestCase):
    def test_v1_orchestration_keeps_its_executor_conversation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "o.sqlite3"
            conn = sqlite3.connect(db)
            conn.execute("""CREATE TABLE orchestrations (id TEXT PRIMARY KEY, title TEXT NOT NULL, workdir TEXT NOT NULL,
                profile_json TEXT NOT NULL, principal_engine TEXT NOT NULL, principal_conversation_id TEXT,
                executor_engine TEXT, executor_conversation_id TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
            conn.execute("""CREATE TABLE orchestration_messages (orchestration_id TEXT NOT NULL, seq INTEGER NOT NULL,
                role TEXT NOT NULL, text TEXT NOT NULL, meta_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL,
                PRIMARY KEY (orchestration_id, seq))""")
            profile = {"principal": {"engine": "claude"}, "executor": {"engine": "codex", "model": "gpt"}}
            conn.execute("INSERT INTO orchestrations VALUES ('o1','t','/tmp',?,'claude','p1','codex','x1','2026','2026')",
                         (json.dumps(profile),))
            conn.execute("PRAGMA user_version = 1")
            conn.commit()
            conn.close()
            store = OrchestrationStore(db)
            store.initialize()
            self.assertEqual(store.workers("o1"), [{"executor_id": "codex-1", "engine": "codex", "model": "gpt", "conversation_id": "x1"}])
            self.assertEqual(store.internal_conversations(), {"p1", "x1"})


class TwoExecutorFlowTests(unittest.TestCase):
    def test_each_executor_keeps_its_own_conversation(self) -> None:
        calls: list[ChildTurn] = []

        async def run_child(turn: ChildTurn):  # type: ignore[no-untyped-def]
            calls.append(turn)
            engine = turn.participant.engine
            cid = f"{engine}-conv"
            yield {"type": "init", "conversation_id": cid}
            if turn.role == "executor":
                text = f"Hecho por {engine}\n## Informe\nCambios: algo\nComandos: —\nPendiente: —\nRiesgos: —"
            elif turn.prompt.startswith("[Informe del ejecutor") and turn.round_no >= 2:
                text = "Todo listo."
            else:
                target = "claude-1" if turn.round_no == 0 else "codex-1"
                area = "interfaz" if target == "claude-1" else "comandos"
                text = f"Encargo.\n[[LORO:delegate turn={turn.turn_id} executor={target}]]\nÁrea: {area}\nHaz tu parte\n[[/LORO]]"
            yield {"type": "delta", "text": text}
            yield {"type": "done", "conversation_id": cid, "response": text}

        with tempfile.TemporaryDirectory() as tmp:
            store = OrchestrationStore(Path(tmp) / "o.sqlite3")
            store.initialize()
            prof = team(CODEX, CLAUDE)
            orch = store.create("t", tmp, prof)

            async def save(fn: Any, *args: Any) -> Any:
                return fn(*args)

            async def go() -> list[dict[str, Any]]:
                return [ev async for ev in run_orchestration(
                    orchestration=orch, profile=prof, prompt="Hazlo", store=store, run_child=run_child,
                    files_changed=lambda _e: [], save=save, available=lambda: {"agy", "codex", "claude"},
                )]

            events = asyncio.run(go())
            delegations = [e for e in events if e["type"] == "delegation"]
            self.assertEqual([e.get("executor_id") for e in delegations], ["claude-1", "codex-1"])
            self.assertEqual(events[-1]["type"], "done")
            workers = {w["executor_id"]: w["conversation_id"] for w in store.workers(orch["id"])}
            self.assertEqual(workers, {"claude-1": "claude-conv", "codex-1": "codex-conv"})
            self.assertEqual([t.participant.engine for t in calls if t.role == "executor"], ["claude", "codex"])


class AttachmentTests(unittest.TestCase):
    def test_only_the_first_principal_turn_gets_the_files(self) -> None:
        seen: list[tuple[str, list[Path], str]] = []

        async def run_child(turn: ChildTurn):  # type: ignore[no-untyped-def]
            seen.append((turn.role, turn.file_paths, turn.file_suffix))
            yield {"type": "init", "conversation_id": f"{turn.role}-c"}
            text = ("ok" if turn.role == "executor" or turn.prompt.startswith("[Informe")
                    else f"[[LORO:delegate turn={turn.turn_id}]]\nMira la foto\n[[/LORO]]")
            yield {"type": "delta", "text": text}
            yield {"type": "done", "conversation_id": f"{turn.role}-c", "response": text}

        with tempfile.TemporaryDirectory() as tmp:
            store = OrchestrationStore(Path(tmp) / "o.sqlite3")
            store.initialize()
            prof = team(CODEX)
            orch = store.create("t", tmp, prof)
            photo = Path(tmp) / "foto.png"

            async def save(fn: Any, *args: Any) -> Any:
                return fn(*args)

            async def go() -> None:
                async for _ in run_orchestration(
                    orchestration=orch, profile=prof, prompt="Mira", store=store, run_child=run_child,
                    files_changed=lambda _e: [], save=save, available=lambda: {"agy", "codex"},
                    attachments=([photo], "\n[adjuntos: /copia/foto.png]"),
                ):
                    pass

            asyncio.run(go())
            self.assertEqual(seen[0], ("principal", [photo], "\n[adjuntos: /copia/foto.png]"))
            self.assertTrue(all(paths == [] and suffix == "" for _role, paths, suffix in seen[1:]))


if __name__ == "__main__":
    unittest.main()


class ParallelFlowTests(unittest.TestCase):
    """Two independent delegations in one principal turn, each in its own git worktree."""

    def setUp(self) -> None:
        import subprocess

        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "repo"
        (self.repo / "web").mkdir(parents=True)
        (self.repo / "server").mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        (self.repo / "README.md").write_text("x\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@t", "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "i"], check=True)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_flow(self, scopes: tuple[str, str], *, first_needs_caps: bool = False,
                 quota_fail: bool = False, hard_fail: bool = False) -> tuple[list[dict[str, Any]], list[ChildTurn]]:
        from loro_api import worktrees
        from loro_api.orchestrator import ParallelTools

        calls: list[ChildTurn] = []

        async def run_child(turn: ChildTurn):  # type: ignore[no-untyped-def]
            calls.append(turn)
            yield {"type": "init", "conversation_id": f"{turn.participant.engine}-{len(calls)}"}
            if turn.role == "executor" and quota_fail and turn.participant.engine == "claude":
                yield {"type": "delta", "text": "PARCIAL-FALLIDO"}
                yield {"type": "error", "message": "sin cuota", "error_kind": "quota", "had_effects": False}
                return
            if turn.role == "executor" and hard_fail and turn.participant.engine == "claude":
                target = Path(turn.workdir or self.repo, "web", "parcial.txt")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text("a medias\n", encoding="utf-8")
                yield {"type": "error", "message": "se rompió", "error_kind": "other", "had_effects": True}
                return
            if turn.role == "executor":
                folder = "web" if "parte web" in turn.prompt else "server"
                target = Path(turn.workdir or self.repo, folder, f"{turn.participant.engine}.txt")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text("hecho\n", encoding="utf-8")
                await asyncio.sleep(0.01)  # Simulate work before the executor reports.
                text = "## Informe\nCambios: un archivo\nComandos: —\nPendiente: —\nRiesgos: —"
            elif turn.prompt.startswith("[Informe"):
                text = "Terminado."
            else:
                t = turn.turn_id
                text = (f"Dos cosas a la vez.\n[[LORO:delegate turn={t} executor=claude-1]]\nÁmbito: {scopes[0]}\n"
                        f"{'Capacidades: deploy' + chr(10) if first_needs_caps else ''}"
                        f"Haz la parte web\n[[/LORO]]\n[[LORO:delegate turn={t} executor=codex-1]]\nÁmbito: {scopes[1]}\n"
                        "Haz la parte server\n[[/LORO]]")
            yield {"type": "delta", "text": text}
            yield {"type": "done", "conversation_id": f"{turn.participant.engine}-{len(calls)}", "response": text}

        async def create(name: str) -> Any:
            return worktrees.create(self.repo, Path(self.tmp.name) / "trees", name)

        async def finish(tree: Any, _id: str, apply: bool = True):  # type: ignore[no-untyped-def]
            patch = worktrees.collect(tree)
            if not apply:
                return False, "no aplicado", worktrees.changed_files(patch), "/tmp/kept.patch"
            ok, msg = worktrees.apply(tree.project_root, patch)
            return ok, msg, worktrees.changed_files(patch), ""

        async def remove(tree: Any) -> None:
            worktrees.remove(tree)

        store = OrchestrationStore(Path(self.tmp.name) / "o.sqlite3")
        store.initialize()
        opencode = {"id": "opencode-1", "engine": "opencode", "cost": "high", "aptitudes": {"comandos": 1, "interfaz": 1}}
        prof = (team(CODEX, CLAUDE, opencode, max_parallel=2, quota_policy="auto") if quota_fail
                else team(CODEX, CLAUDE, max_parallel=2))
        orch = store.create("t", str(self.repo), prof)

        async def save(fn: Any, *args: Any) -> Any:
            return fn(*args)

        async def go() -> list[dict[str, Any]]:
            return [ev async for ev in run_orchestration(
                orchestration=orch, profile=prof, prompt="Hazlo", store=store, run_child=run_child,
                files_changed=lambda _e: [], save=save, available=lambda: {"agy", "codex", "claude", "opencode"},
                parallel=ParallelTools(create, finish, remove),
            )]

        return asyncio.run(go()), calls

    def test_independent_delegations_run_in_parallel_and_merge(self) -> None:
        events, calls = self.run_flow(("web", "server"))
        executors = [t for t in calls if t.role == "executor"]
        self.assertEqual(len(executors), 2)
        self.assertTrue(all(t.isolated and t.workdir and "trees" in t.workdir for t in executors))
        reports = [e for e in events if e["type"] == "report"]
        self.assertEqual(sorted(r["executor_id"] for r in reports), ["claude-1", "codex-1"])
        self.assertTrue(all(r["applied"] for r in reports))
        # CAP-11: the live report says how many commits reached the branch, for the chat's «Linked» line.
        self.assertTrue(all(r["commits"] == 0 for r in reports))
        self.assertEqual(len(list((self.repo / "web").glob("*.txt"))), 1)
        self.assertEqual(len(list((self.repo / "server").glob("*.txt"))), 1)
        self.assertFalse((Path(self.tmp.name) / "trees").exists() and any((Path(self.tmp.name) / "trees").iterdir()))
        self.assertIn("en paralelo", calls[-1].prompt)
        self.assertEqual(events[-1]["type"], "done")

    def test_overlapping_scopes_run_only_the_first(self) -> None:
        events, calls = self.run_flow(("web", "web/static"))
        executors = [t for t in calls if t.role == "executor"]
        self.assertEqual(len(executors), 1)
        self.assertFalse(executors[0].isolated)
        self.assertIn("No se lanzaron en paralelo", calls[-1].prompt)

    def test_when_only_a_later_request_is_usable_that_one_runs(self) -> None:
        events, calls = self.run_flow(("web", "server"), first_needs_caps=True)
        executors = [t for t in calls if t.role == "executor"]
        self.assertEqual(len(executors), 1)
        self.assertIn("parte server", executors[0].prompt)
        # C-37b: the user also sees why the first one did not start.
        unavailable = [e for e in events if e["type"] == "executor_unavailable"]
        self.assertEqual([e["type"] for e in events if e["type"] in {"report", "executor_unavailable"}],
                         ["executor_unavailable", "report"])
        self.assertIn("claude-1", unavailable[0]["message"])

    def test_quota_retry_in_parallel_does_not_mix_attempts(self) -> None:
        events, calls = self.run_flow(("web", "server"), quota_fail=True)
        [swap] = [e for e in events if e["type"] == "substitution"]
        self.assertEqual((swap["to"], swap["agent_role"]), ("codex", "executor"))
        reports = [e for e in events if e["type"] == "report"]
        self.assertEqual([r["executor_id"] for r in reports], ["codex-1", "codex-1"])
        [original] = [e for e in events if e["type"] == "delegation" and e["executor_id"] == "claude-1"]
        self.assertEqual(swap["delegation_id"], original["delegation_id"])
        self.assertEqual(len({r["delegation_id"] for r in reports}), 2)
        self.assertFalse(any("PARCIAL-FALLIDO" in str(r.get("text")) for r in reports))
        self.assertFalse(any(e["type"] == "executor_error" for e in events))

    def test_a_failed_child_never_applies_its_partial_changes(self) -> None:
        from loro_api.team_board import TeamBoard

        events, _ = self.run_flow(("web", "server"), hard_fail=True)
        board = TeamBoard()
        for event in events:
            board.apply("o1", event)
            if event["type"] == "executor_error":
                self.assertTrue(event["terminal"])
                rows = {r["executor_id"]: r for r in board.team("o1")}
                self.assertTrue(rows["claude-1"]["finished"])
                self.assertTrue(rows["claude-1"]["failed"])
                self.assertFalse(rows["claude-1"]["stalled"])
                self.assertFalse(rows["codex-1"].get("failed"))
                break
        else:
            self.fail("The failed executor did not announce its error")
        reports = {e["executor_id"]: e for e in events if e["type"] == "report"}
        self.assertIn("NO se aplicaron", reports["claude-1"]["text"])
        self.assertFalse(reports["claude-1"]["applied"])
        self.assertEqual(reports["claude-1"]["status"], "not_done")  # 68: a failed task is «not done»
        self.assertTrue(reports["codex-1"]["applied"])
        self.assertFalse((self.repo / "web" / "parcial.txt").exists())
        self.assertEqual(events[-1]["type"], "done")
