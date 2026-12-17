"""Aptitude suggestions (design doc §16): signals, thresholds, dismissals, ratings in the store."""

import tempfile
import unittest
from pathlib import Path
from typing import Any

from loro_api import aptitude
from loro_api.orchestrator import OrchestrationStore, OrchestratorProfile, extract_ratings

TEAM = OrchestratorProfile.from_dict({"principal": {"engine": "claude"}, "executors": [
    {"id": "codex-1", "engine": "codex", "model": "m", "aptitudes": {"comandos": 3, "interfaz": 4}},
]}).executors


def history(results: list[tuple[str, str]], area: str = "comandos", model: str = "m", difficulty: str = "media",
            by: str = "principal") -> list[dict[str, Any]]:
    """results: (rating or 'fallo'/'cuota'/'arreglo'/'', reason) per delegation, oldest first."""
    out: list[dict[str, Any]] = []
    for i, (kind, _why) in enumerate(results):
        did = f"{i:06x}aa"
        out.append({"role": "delegation", "orchestration_id": "o", "created_at": f"2026-12-05T10:{i:02d}",
                    "meta": {"delegation_id": did, "executor_id": "codex-1", "model": model, "area": area,
                             "difficulty": difficulty}})
        report: dict[str, Any] = {"delegation_id": did}
        if kind in aptitude.SCORES:
            report.update(rating=kind, rating_by=by)
        elif kind == "fallo":
            report.update(failed=True, error_kind="other")
        elif kind == "cuota":
            report.update(failed=True, error_kind="quota")
        elif kind == "arreglo":
            out.append({"role": "delegation", "orchestration_id": "o", "created_at": f"2026-12-05T11:{i:02d}",
                        "meta": {"delegation_id": f"{i:06x}bb", "executor_id": "other", "continues": did}})
        out.append({"role": "report", "orchestration_id": "o", "meta": report})
    return out


def suggest(results: list[tuple[str, str]], **kw: Any) -> list[aptitude.Suggestion]:
    return aptitude.suggestions(aptitude.outcomes_from_history(history(results, **kw)), TEAM, kw.pop("dismissed", None))


class SuggestionTests(unittest.TestCase):
    def test_raise_after_consistent_success(self) -> None:
        [s] = suggest([("bien", "")] * 5)
        self.assertEqual((s.area, s.current, s.proposed), ("comandos", 3, 4))

    def test_too_few_or_no_signal(self) -> None:
        self.assertEqual(suggest([("bien", "")] * 4), [])
        self.assertEqual(suggest([("", "")] * 8), [])  # unrated delegations are not evidence

    def test_lower_after_failures_and_fixes(self) -> None:
        [s] = suggest([("mal", ""), ("fallo", ""), ("arreglo", ""), ("mal", ""), ("bien", "")])
        self.assertEqual((s.current, s.proposed), (3, 2))

    def test_environment_errors_do_not_count(self) -> None:
        self.assertEqual(suggest([("cuota", "")] * 5 + [("bien", "")] * 4), [])

    def test_recent_failure_blocks_a_raise(self) -> None:
        self.assertEqual(suggest([("bien", "")] * 6 + [("mal", "")]), [])

    def test_other_model_history_is_ignored(self) -> None:
        self.assertEqual(suggest([("bien", "")] * 5, model="otro"), [])

    def test_dismissed_returns_after_five_more(self) -> None:
        outcomes = aptitude.outcomes_from_history(history([("bien", "")] * 6))
        self.assertEqual(aptitude.suggestions(outcomes, TEAM, {("codex-1", "m", "comandos"): 6}), [])
        more = aptitude.outcomes_from_history(history([("bien", "")] * 11))
        self.assertEqual(len(aptitude.suggestions(more, TEAM, {("codex-1", "m", "comandos"): 6})), 1)

    def test_user_rating_weighs_double(self) -> None:
        mixed = history([("mal", "")] * 3) + history([("bien", "")] * 2, by="usuario")
        for i, m in enumerate(mixed):
            m["meta"]["delegation_id"] = f"{i:06x}cc"
        # 2 user «bien» (weight 2 each) vs 3 principal «mal»: 4/7 ≈ 57 % → neither raise nor lower.
        self.assertEqual(aptitude.suggestions(aptitude.outcomes_from_history(mixed), TEAM), [])

    def test_performance(self) -> None:
        perf = aptitude.performance(aptitude.outcomes_from_history(history([("bien", ""), ("mal", "")])), TEAM)
        self.assertEqual(perf["codex-1"], {"rated": 2, "good_percent": 50,
                                            "summary": "1 bien, 0 regular, 1 mal; últimos fallos en comandos"})


class TeamHistoryTests(unittest.TestCase):
    """Task 70: the principal sees how each executor did in this project."""

    def outcomes(self, results: list[tuple[str, str]], workdir: str = "/p", **kw: Any) -> list[aptitude.Outcome]:
        messages = history(results, **kw)
        for m in messages:
            m["workdir"] = workdir
        return aptitude.outcomes_from_history(messages)

    def test_counts_and_failed_areas(self) -> None:
        found = self.outcomes([("bien", "")] * 4 + [("regular", ""), ("mal", "")], area="interfaz")
        entry = aptitude.team_history(found, TEAM, "/p")["codex-1"]
        self.assertEqual((entry["good"], entry["fair"], entry["bad"], entry["rated"]), (4, 1, 1, 6))
        self.assertEqual(entry["failed_areas"], ["interfaz"])
        self.assertEqual(aptitude.history_line(entry), "4 bien, 1 regular, 1 mal; últimos fallos en interfaz")

    def test_needs_five_and_only_this_project(self) -> None:
        self.assertEqual(aptitude.team_history(self.outcomes([("bien", "")] * 4), TEAM, "/p"), {})
        self.assertEqual(aptitude.team_history(self.outcomes([("bien", "")] * 6, workdir="/other"), TEAM, "/p"), {})

    def test_window_keeps_the_last_thirty(self) -> None:
        found = self.outcomes([("mal", "")] * 10 + [("bien", "")] * 30)
        entry = aptitude.team_history(found, TEAM, "/p")["codex-1"]
        self.assertEqual((entry["rated"], entry["bad"], entry["score"]), (30, 0, 100))

    def test_owner_ratings_weigh_double(self) -> None:
        found = self.outcomes([("bien", "")] * 3 + [("mal", "")] * 3)
        found[0].source = "usuario"
        self.assertEqual(aptitude.team_history(found, TEAM, "/p")["codex-1"]["score"], 57)

    def test_reported_status_counts(self) -> None:
        messages = history([("", "")] * 2)
        reports = [m for m in messages if m["role"] == "report"]
        reports[0]["meta"]["status"] = "done_with_problems"
        reports[1]["meta"]["status"] = "not_done"
        self.assertEqual([o.rating for o in aptitude.outcomes_from_history(messages)], ["regular", "mal"])


class ProjectHistoryStoreTests(unittest.TestCase):
    def test_store_and_principal_block(self) -> None:
        from loro_api.orchestrator import principal_instructions
        with tempfile.TemporaryDirectory() as tmp:
            store = OrchestrationStore(Path(tmp) / "o.sqlite3")
            store.initialize()
            profile = OrchestratorProfile.from_dict({"principal": {"engine": "claude"}, "executors": [
                {"id": "codex-1", "engine": "codex", "model": "m"}]})
            here, other = store.create("a", "/p", profile)["id"], store.create("b", "/q", profile)["id"]
            for oid in (here, other):
                for i in range(5):
                    did = f"{oid[:4]}{i:04x}"
                    store.add_message(oid, "delegation", "x", {"delegation_id": did, "executor_id": "codex-1",
                                                               "model": "m", "area": "interfaz"})
                    store.add_message(oid, "report", "y", {"delegation_id": did,
                                                           "rating": "mal" if i == 4 else "bien"})
            past = store.project_delegations("/p")
            self.assertEqual({m["orchestration_id"] for m in past}, {here})
            lines = {k: aptitude.history_line(v) for k, v in aptitude.team_history(
                aptitude.outcomes_from_history(past), profile.executors, "/p").items()}
            self.assertEqual(lines, {"codex-1": "4 bien, 0 regular, 1 mal; últimos fallos en interfaz"})
            block = principal_instructions(profile, "a" * 16, mcp=True, round_no=1, workdir="/p", team_history=lines)
            self.assertIn("historial en este proyecto: 4 bien, 0 regular, 1 mal", block)


class RatingTests(unittest.TestCase):
    def test_rating_lines_are_taken_and_hidden(self) -> None:
        text, found = extract_ratings("Listo.\n[[LORO:rate abc123 bien]] hizo lo pedido\n```\n[[LORO:rate abc123 mal]]\n```")
        self.assertEqual(found, [("abc123", "bien", "hizo lo pedido")])
        self.assertIn("```\n[[LORO:rate abc123 mal]]\n```", text)
        self.assertNotIn("hizo lo pedido", text)

    def test_store_keeps_the_users_rating(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = OrchestrationStore(Path(tmp) / "o.sqlite3")
            store.initialize()
            prof = OrchestratorProfile.from_dict({"principal": {"engine": "claude"}, "executor": {"engine": "codex"}})
            oid = store.create("t", tmp, prof)["id"]
            store.add_message(oid, "user", "pide")
            store.add_message(oid, "delegation", "haz", {"delegation_id": "d1"})
            store.add_message(oid, "report", "hecho", {"delegation_id": "d1"})
            self.assertEqual(store.rate_last_request(oid, positive=False), 1)
            self.assertFalse(store.rate_delegation(oid, "d1", "bien", "principal"))  # user wins
            meta = next(m["meta"] for m in store.messages(oid) if m["role"] == "report")
            self.assertEqual((meta["rating"], meta["rating_by"]), ("mal", "usuario"))
            store.dismiss("codex-1", "m", "comandos", 6)
            self.assertEqual(store.dismissals(), {("codex-1", "m", "comandos"): 6})


if __name__ == "__main__":
    unittest.main()
