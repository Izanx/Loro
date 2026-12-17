"""The relay packet is bounded, reviewable, and does not misattribute files."""

from __future__ import annotations

import unittest

from loro_api import i18n
from loro_api.handoff import build_handoff_package, redact_secrets


class HandoffTests(unittest.TestCase):
    def test_every_heading_speaks_the_language_of_the_request(self) -> None:
        """«Current goal» and «Observed steps» were Spanish in the English text (the README screenshot showed it)."""
        self.addCleanup(i18n.set_language, "es")
        args = dict(goal="Fix it", source_engine="codex", source_conversation_id="t-1", user_messages=[],
                    assistant_messages=["Done"], checklist=["Read the file"])
        i18n.set_language("en")
        english = build_handoff_package(**args).text
        self.assertIn("Current goal:\nFix it", english)
        self.assertIn("Observed steps:\n- Read the file", english)
        self.assertNotIn("Objetivo vigente", english)
        i18n.set_language("es")
        spanish = build_handoff_package(**args).text
        self.assertIn("Objetivo vigente:\nFix it", spanish)
        self.assertIn("Pasos observados:\n- Read the file", spanish)

    def test_redacts_known_credentials_before_rendering(self) -> None:
        token = "ghp_" + "a" * 36
        packet = build_handoff_package(
            goal="Arregla el fallo",
            source_engine="codex",
            source_conversation_id="thread-1",
            user_messages=[f"El token es {token}"],
            assistant_messages=["Probé la API"],
            observed_files=["README.md"],
            attributed_files=["app.py"],
        )
        self.assertNotIn(token, packet.text)
        self.assertIn("[SECRETO OCULTO]", packet.text)
        self.assertIn("Archivos atribuidos al turno:\n- app.py", packet.text)
        self.assertIn("Otros cambios observados; autoría desconocida:\n- README.md", packet.text)
        self.assertGreaterEqual(packet.redacted_count, 1)

    def test_omitted_user_corrections_require_review(self) -> None:
        packet = build_handoff_package(
            goal="Objetivo principal",
            source_engine="agy",
            source_conversation_id="conversation-1",
            user_messages=["Corrección " + "x" * 500] * 8,
            assistant_messages=["Respuesta larga " + "y" * 1000] * 8,
            max_chars=1_200,
        )
        self.assertLessEqual(len(packet.text), 1_200)
        self.assertIn("Objetivo principal", packet.text)
        self.assertGreater(packet.omitted_user_messages, 0)
        self.assertTrue(packet.requires_review)

    def test_redaction_is_best_effort_not_a_security_proof(self) -> None:
        text, count = redact_secrets("Mi clave inventada: formato-sin-patron-123")
        self.assertEqual(text, "Mi clave inventada: formato-sin-patron-123")
        self.assertEqual(count, 0)

    def test_urls_basic_auth_json_and_fine_grained_tokens_are_redacted(self) -> None:
        samples = [
            "clone https://usuario:secreto123@gitea.local/repo.git",
            "Authorization: Basic dXN1YXJpbzpjbGF2ZXNlY3JldGE=",
            '{"api_token": "abcdef123456"}',
            "password: hunter2hunter2",
            "github_pat_" + "A1b2C3d4E5f6G7h8I9j0K1l2",
        ]
        for sample in samples:
            text, count = redact_secrets(sample)
            self.assertGreaterEqual(count, 1, sample)
            self.assertIn("[SECRETO OCULTO]", text, sample)
        self.assertEqual(redact_secrets("Ver https://github.com/org/repo y el token del usuario")[1], 0)


if __name__ == "__main__":
    unittest.main()
