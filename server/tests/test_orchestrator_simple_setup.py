"""CAP-29: the simple orchestrator settings: roles, single quota reserve, deduced capabilities, automatic backup
engines and templates, keeping old profiles loadable."""

from __future__ import annotations

import unittest

from loro_api.orchestrator import OrchestratorProfile, capability_status, next_fallback_engine
from loro_api.orchestrator.models import missing_capabilities_text
from loro_api.orchestrator.roles import QUOTA_RESERVE_PERCENT, ROLE_APTITUDES
from loro_api.orchestrator.simple_setup import auto_fallbacks, simple_settings, templates


def _profile(**extra: object) -> OrchestratorProfile:
    raw: dict[str, object] = {"principal": {"engine": "claude"},
                              "executors": [{"id": "codex-1", "engine": "codex"}]}
    raw.update(extra)
    return OrchestratorProfile.from_dict(raw)


class RoleTests(unittest.TestCase):
    def test_role_sets_starting_aptitudes_and_cost(self) -> None:
        profile = _profile(executors=[{"id": "codex-1", "engine": "codex", "role": "complex"}])
        worker = profile.executors[0]
        self.assertEqual(worker.aptitudes, ROLE_APTITUDES["complex"])
        self.assertEqual(worker.cost, "high")
        # A cost the owner set is kept over the role's.
        chosen = _profile(executors=[{"id": "codex-1", "engine": "codex", "role": "complex", "cost": "low"}])
        self.assertEqual(chosen.executors[0].cost, "low")
        self.assertEqual(profile.as_dict()["executors"][0]["role"], "complex")

    def test_manual_cost_survives_save_and_reload(self) -> None:
        # C-91: a cost the owner chose, different from the role's, is saved and loaded back unchanged.
        profile = _profile(executors=[{"id": "codex-1", "engine": "codex", "role": "simple", "cost": "high"}])
        reloaded = OrchestratorProfile.from_dict(profile.as_dict())
        self.assertEqual(reloaded.executors[0].cost, "high")

    def test_templates_carry_the_cost_of_the_role(self) -> None:
        for template in templates(["claude", "codex"]):
            for worker in template["profile"]["executors"]:
                self.assertEqual(worker["cost"], simple_settings(["claude", "codex"])["role_costs"][worker["role"]])

    def test_adjusted_aptitudes_are_kept_over_the_role(self) -> None:
        profile = _profile(executors=[{"id": "codex-1", "engine": "codex", "role": "simple",
                                       "aptitudes": {"codigo-complejo": 4}}])
        self.assertEqual(profile.executors[0].aptitudes["codigo-complejo"], 4)
        self.assertEqual(profile.executors[0].aptitudes["codigo-sencillo"], ROLE_APTITUDES["simple"]["codigo-sencillo"])

    def test_invalid_role_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            _profile(executors=[{"id": "codex-1", "engine": "codex", "role": "boss"}])

    def test_profile_saved_before_cap29_loads_as_it_was(self) -> None:
        raw = {"principal": {"engine": "claude"}, "min_executor_remaining_percent": 20,
               "min_principal_remaining_percent": 10, "fallback_engines": ["codex"],
               "executors": [{"id": "codex-1", "engine": "codex", "cost": "low", "min_remaining_percent": 40,
                              "aptitudes": {"interfaz": 5}}]}
        profile = OrchestratorProfile.from_dict(raw)
        worker = profile.executors[0]
        self.assertEqual((worker.role, worker.cost, worker.aptitudes["interfaz"], worker.aptitudes["pruebas"]),
                         ("", "low", 5, 3))
        self.assertEqual((profile.min_executor_remaining_percent, profile.min_principal_remaining_percent), (20, 10))
        self.assertEqual(worker.min_remaining_percent, 40)
        self.assertEqual(profile.quota_reserve, "")
        self.assertFalse(profile.fallback_auto)
        # Saved and loaded again, nothing changes.
        self.assertEqual(OrchestratorProfile.from_dict(profile.as_dict()).as_dict(), profile.as_dict())


class QuotaReserveTests(unittest.TestCase):
    def test_one_reserve_for_everybody(self) -> None:
        profile = _profile(quota_reserve="plenty", min_executor_remaining_percent=3,
                           executors=[{"id": "codex-1", "engine": "codex", "min_remaining_percent": 70}])
        percent = QUOTA_RESERVE_PERCENT["plenty"]
        self.assertEqual((profile.min_executor_remaining_percent, profile.min_principal_remaining_percent), (percent, percent))
        self.assertIsNone(profile.executors[0].min_remaining_percent)

    def test_invalid_reserve_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            _profile(quota_reserve="lots")


class DeducedCapabilityTests(unittest.TestCase):
    def test_read_only_executor_cannot_build_install_or_publish(self) -> None:
        profile = _profile(executors=[{"id": "codex-1", "engine": "codex", "mode": "plan"}])
        worker = profile.executors[0]
        self.assertEqual(capability_status(worker, "/tmp", "build_and_test"), "no")
        self.assertEqual(capability_status(worker, "/tmp", "publish_changes"), "no")
        self.assertEqual(capability_status(worker, "/tmp", "run_commands"), "unknown")
        self.assertRegex(missing_capabilities_text(worker, "/tmp", ["build_and_test"]), "read only|solo lectura")

    def test_owner_choice_wins_and_auto_mode_stays_unknown(self) -> None:
        profile = _profile(executors=[
            {"id": "codex-1", "engine": "codex", "mode": "plan", "capabilities": {"build_and_test": {"status": "yes"}}},
            {"id": "claude-1", "engine": "claude", "capabilities": {"run_commands": {"status": "unknown"}}},
        ])
        self.assertEqual(capability_status(profile.executors[0], "/tmp", "build_and_test"), "yes")
        self.assertEqual(capability_status(profile.executors[1], "/tmp", "build_and_test"), "unknown")
        self.assertEqual(capability_status(profile.executors[1], "/tmp", "run_commands"), "unknown")


class FallbackTests(unittest.IsolatedAsyncioTestCase):
    def test_no_backup_engines_means_automatic(self) -> None:
        self.assertTrue(_profile().fallback_auto)
        self.assertFalse(_profile(fallback_engines=["agy"]).fallback_auto)
        self.assertFalse(_profile(fallback_auto=False).fallback_auto)

    def test_cheapest_first(self) -> None:
        profile = _profile(executors=[{"id": "claude-1", "engine": "claude", "role": "complex"},
                                      {"id": "codex-1", "engine": "codex", "role": "simple"}])
        self.assertEqual(auto_fallbacks(profile, {"claude", "codex", "agy"}), ["codex", "agy", "claude"])

    async def test_backup_skips_engines_without_quota(self) -> None:
        profile = _profile(quota_policy="auto", executors=[{"id": "claude-1", "engine": "claude", "role": "complex"},
                                                            {"id": "codex-1", "engine": "codex", "role": "simple"}])

        async def remaining(engine: str, model: str) -> int | None:
            return 0 if engine == "codex" else None

        picked = await next_fallback_engine(profile, "executor", {"claude", "codex", "agy"}, set(), "auto",
                                            remaining, None)
        self.assertIsNotNone(picked)
        assert picked is not None
        self.assertEqual(picked.engine, "agy")


class TemplateTests(unittest.TestCase):
    def test_five_templates_with_claude_and_all_load(self) -> None:
        found = templates(["agy", "claude", "codex"])
        self.assertEqual([t["id"] for t in found], ["fast_cheap", "only_claude", "mixed", "max_quality", "free"])
        for template in found:
            profile = OrchestratorProfile.from_dict(template["profile"])
            profile.validate({"agy", "claude", "codex"})
            self.assertTrue(profile.executors[0].default)
            self.assertTrue(profile.fallback_auto)
            self.assertTrue(all(worker.role for worker in profile.executors))

    def test_only_claude_needs_claude(self) -> None:
        self.assertNotIn("only_claude", [t["id"] for t in templates(["codex"])])
        self.assertEqual(templates([]), [])

    def test_settings_payload(self) -> None:
        data = simple_settings(["codex"])
        self.assertEqual(data["roles"], ["simple", "all", "complex"])
        self.assertEqual(data["deduced_capabilities"]["plan"]["build_and_test"], "no")
        self.assertEqual(data["deduced_capabilities"]["auto"]["build_and_test"], "unknown")
        self.assertIn("some", data["quota_reserves"])


if __name__ == "__main__":
    unittest.main()
