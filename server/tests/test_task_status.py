"""68: how each delegated task ended, read from the executor's report as a fixed code."""

import unittest

from loro_api import i18n
from loro_api.orchestrator import (
    TASK_STATUSES,
    executor_prompt,
    parse_report,
    report_prompt,
    report_status,
)


def report(status: str, commands: str = "pytest → 12 passed") -> str:
    return f"Hecho.\n## Report\nChanges: a.py\nCommands: {commands}\nPending: nothing\nRisks: none\nStatus: {status}"


class TaskStatusTests(unittest.TestCase):
    def setUp(self) -> None:
        self.addCleanup(i18n.set_language, "es")

    def test_each_status_in_both_languages(self) -> None:
        cases = {"done": "done", "done with problems": "done_with_problems", "not done": "not_done",
                 "terminado": "done", "Terminado con problemas": "done_with_problems", "no terminado": "not_done"}
        for written, code in cases.items():
            self.assertEqual(report_status(report(written)), code, written)
            self.assertIn(code, TASK_STATUSES)
        spanish = "## Informe\nCambios: x\nComandos: ls → ok\nPendiente: —\nRiesgos: —\nEstado: terminado"
        self.assertEqual(report_status(spanish), "done")

    def test_formatting_around_the_line_is_tolerated(self) -> None:
        self.assertEqual(report_status(report("**done with problems**.")), "done_with_problems")
        self.assertEqual(report_status("## Report\nChanges: x\n**Status:** not done"), "not_done")

    def test_missing_or_unknown_status_is_no_status(self) -> None:
        self.assertEqual(report_status("## Report\nChanges: x\nCommands: ls → ok\nPending: —\nRisks: —"), "")
        self.assertEqual(report_status(report("almost")), "")
        self.assertEqual(report_status("free text with no report"), "")

    def test_a_failed_task_is_not_done_whatever_it_says(self) -> None:
        self.assertEqual(report_status(report("done"), failed=True), "not_done")

    def test_done_without_the_checks_output_is_done_with_problems(self) -> None:
        check = "python -m unittest"
        self.assertEqual(report_status(report("done", commands="none"), verification=check), "done_with_problems")
        self.assertEqual(report_status(report("done", commands="pytest →"), verification=check), "done_with_problems")
        self.assertEqual(report_status(report("done"), verification=check), "done")
        self.assertEqual(report_status(report("done", commands="none")), "done")  # no check asked
        self.assertEqual(report_status(report("not done", commands="none"), verification=check), "not_done")

    def test_the_status_line_does_not_leak_into_risks(self) -> None:
        parsed = parse_report(report("done"))
        self.assertIn("Riesgos: none", parsed)
        self.assertNotIn("Status", parsed)

    def test_the_principal_reads_the_status_in_its_language(self) -> None:
        for lang, line in (("es", "Estado: terminado con problemas"), ("en", "Status: done with problems")):
            i18n.set_language(lang)
            self.assertIn(line, report_prompt(report("done with problems"), 1, 3, [], status="done_with_problems"))
        i18n.set_language("en")
        self.assertIn("Status: not reported", report_prompt(report("x"), 1, 3, []))

    def test_the_executor_is_asked_for_the_status_in_both_languages(self) -> None:
        for lang, line in (("es", "Estado: terminado | terminado con problemas | no terminado"),
                           ("en", "Status: done | done with problems | not done")):
            i18n.set_language(lang)
            self.assertIn(line, executor_prompt("Haz x", 1))


if __name__ == "__main__":
    unittest.main()
