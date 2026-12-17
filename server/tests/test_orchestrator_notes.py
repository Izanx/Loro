"""The principal must read each executor's full notes, not the first 35 characters."""

import unittest

from loro_api.orchestrator import OrchestratorProfile, principal_instructions

NOTES = "arquitectura y tests de integración; no toca la interfaz, solo el servidor y sus pruebas"


class ExecutorNotesTests(unittest.TestCase):
    def test_principal_sees_the_whole_note(self) -> None:
        profile = OrchestratorProfile.from_dict({
            "principal": {"engine": "claude", "model": "sonnet"},
            "executors": [{"id": "sonnet-1", "engine": "claude", "model": "sonnet", "default": True, "notes": NOTES}],
        })
        block = principal_instructions(profile, "a" * 16, mcp=True, round_no=1)
        self.assertIn(NOTES, block)


if __name__ == "__main__":
    unittest.main()
