import unittest
from unittest import mock

from loro_api import i18n
from loro_api.activity_service import ActivityService
from loro_api.activity_titles import short_title


class ShortTitleTests(unittest.TestCase):
    def test_an_internal_report_prompt_gets_a_generic_title(self) -> None:
        self.assertEqual(short_title("[Informes de 1 encargos en paralelo — ronda 1 de 3]\nFoo bar"), "Foo bar")
        self.assertEqual(short_title("[Informes de 1 encargos en paralelo — ronda 1 de 3]"), "Informe de encargos")

    def test_an_internal_review_prompt_gets_a_generic_title(self) -> None:
        self.assertEqual(short_title("[Revisión final del cambio, por otro agente]"), "Revisión final")

    def test_loro_blocks_and_context_are_dropped(self) -> None:
        text = "[[LORO:contexto]]\nmemoria\n[[/LORO:contexto]]\n\nAnaliza la documentación"
        self.assertEqual(short_title(text), "Analiza la documentación")

    def test_a_long_first_line_is_cut_with_an_ellipsis(self) -> None:
        title = short_title("Rama sprint/09-publicacion " + "x" * 200)
        self.assertEqual(len(title), 60)
        self.assertTrue(title.endswith("…"))

    def test_the_generic_titles_follow_the_language(self) -> None:
        i18n.set_language("en")
        self.addCleanup(i18n.set_language, "es")
        self.assertEqual(short_title("[Revisión final del cambio, por otro agente]"), "Final review")

    def test_nothing_falls_back(self) -> None:
        self.assertEqual(short_title("", "Conversation turn"), "Conversation turn")


class BackgroundRowTests(unittest.TestCase):
    def test_rows_show_executor_and_title_never_the_prompt(self) -> None:
        service = ActivityService(
            slots=mock.MagicMock(), background_jobs={}, board=mock.MagicMock(), prompt_queue=mock.MagicMock(),
            copies=mock.MagicMock(), schedule_results=mock.MagicMock(), abandoned_runs=mock.MagicMock(),
            run_journal=mock.MagicMock(), orchestrations=mock.MagicMock(), knowledge_store=mock.MagicMock(),
            orchestrator_profile_path=mock.MagicMock(), orch_suggestions_cache=mock.MagicMock(),
            capability_probes=mock.MagicMock())
        service.team_board = mock.MagicMock()
        service.team_board.team.return_value = [{
            "executor_id": "sonnet-1", "engine": "claude", "title": "Rama sprint/09 " + "y" * 100,
            "started_at": "2026-12-15T10:00:00+00:00"}]
        rows = service.background_team("o1")
        self.assertEqual(rows[0]["executor_id"], "sonnet-1")
        self.assertLessEqual(len(rows[0]["title"]), 60)
        self.assertEqual(rows[0]["started_at"], "2026-12-15T10:00:00+00:00")


if __name__ == "__main__":
    unittest.main()
