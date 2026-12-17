"""The two switches of the orchestrator profile: choose by skill and check permissions (off = «Libre»)."""

from __future__ import annotations

import asyncio
import unittest
from typing import Any

from loro_api.orchestrator import Delegation, OrchestratorProfile, choose_executor
from loro_api.orchestrator.prompts import _team_intro, _team_rule

STRONG = {"id": "strong", "engine": "claude", "model": "opus", "default": True,
          "aptitudes": {"codigo-complejo": 5}}
WEAK = {"id": "weak", "engine": "claude", "model": "haiku", "aptitudes": {"codigo-complejo": 1}}


def profile(**flags: Any) -> OrchestratorProfile:
    return OrchestratorProfile.from_dict({"principal": {"engine": "agy"}, "executors": [STRONG, WEAK], **flags})


def choose(prof: OrchestratorProfile, **request: Any) -> Any:
    delegation = Delegation(instruction="x", area="codigo-complejo", difficulty="alta", **request)
    return asyncio.run(choose_executor(prof, delegation, "/tmp", None, {"claude"}, set()))


class SwitchesTests(unittest.TestCase):
    def test_both_are_on_by_default_and_survive_a_round_trip(self) -> None:
        prof = profile()
        self.assertTrue(prof.route_by_skill and prof.check_capabilities)
        off = OrchestratorProfile.from_dict(profile(route_by_skill=False, check_capabilities=False).as_dict())
        self.assertFalse(off.route_by_skill or off.check_capabilities)

    def test_a_weak_executor_asked_for_a_hard_task_is_replaced_unless_skills_are_off(self) -> None:
        picked, _, _ = choose(profile(), executor_id="weak")
        self.assertEqual(picked.id, "strong")
        free, _, _ = choose(profile(route_by_skill=False), executor_id="weak")
        self.assertEqual(free.id, "weak")

    def test_without_a_request_the_default_goes_first_when_skills_are_off(self) -> None:
        picked, _, _ = choose(profile(route_by_skill=False))
        self.assertEqual(picked.id, "strong")

    def test_a_capability_marked_no_only_blocks_while_permissions_are_checked(self) -> None:
        said_no = {**WEAK, "aptitudes": {"codigo-complejo": 5},
                   "capabilities": {"run_commands": {"status": "no", "reason": "sin shell"}}}
        team = {"principal": {"engine": "agy"}, "executors": [STRONG, said_no]}
        checked, _, _ = choose(OrchestratorProfile.from_dict(team), executor_id="weak", required_capabilities=["run_commands"])
        self.assertEqual(checked.id, "strong")
        free, _, _ = choose(OrchestratorProfile.from_dict({**team, "check_capabilities": False}),
                            executor_id="weak", required_capabilities=["run_commands"])
        self.assertEqual(free.id, "weak")

    def test_publishing_still_needs_a_yes_without_the_permission_check(self) -> None:
        prof = profile(check_capabilities=False)
        picked, candidates, _ = choose(prof, required_capabilities=["publish_changes"])
        self.assertIsNone(picked)
        self.assertTrue(all(row["rejection"] for row in candidates))

    def test_the_text_for_the_principal_follows_the_switches(self) -> None:
        team = "weak (claude)"
        both = _team_intro(profile(), team)
        free = _team_intro(profile(route_by_skill=False, check_capabilities=False), team)
        self.assertIn("area", both.lower() + "área")
        self.assertNotEqual(both, free)
        self.assertNotIn("Área:", free)
        self.assertNotIn("Capacidades:", free)
        self.assertNotEqual(_team_rule(profile()), _team_rule(profile(route_by_skill=False, check_capabilities=False)))


if __name__ == "__main__":
    unittest.main()
