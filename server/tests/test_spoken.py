"""Short spoken sentences: test results and what waits for the user (IDEA-12, IDEA-14)."""

import unittest

from loro_api import spoken


class CheckSummaryTests(unittest.TestCase):
    def test_unittest_output_says_how_many_and_where(self) -> None:
        output = ('Traceback (most recent call last):\n  File "/w/server/tests/test_server.py", line 45, in test_a\n'
                  "Ran 12 tests in 0.4s\n\nFAILED (failures=1, errors=1)")
        said = spoken.check_summary("tests", output, 1)
        self.assertIn("2", said)
        self.assertIn("10", said)
        self.assertIn("test_server.py", said)
        self.assertNotIn("Traceback", said)

    def test_passing_runs_of_common_tools(self) -> None:
        self.assertIn("7", spoken.check_summary("tests", "===== 7 passed in 1.2s =====", 0))
        self.assertIn("634", spoken.check_summary("tests", "Ran 634 tests in 20s\n\nOK (skipped=4)", 0))
        self.assertNotIn("0", spoken.check_summary("lint", "All checks passed!", 0))

    def test_unknown_output_still_says_it_failed(self) -> None:
        self.assertIn("2", spoken.check_summary("tests", "boom", 2))


class ReportChecksTests(unittest.TestCase):
    REPORT = ("## Report\nChanges: a.py\nCommands:\n- `python -m pytest -q` → 5 passed\n"
              "- `ruff check .` → sin errores.\n- `ls` → three files\nPending: nothing")

    def test_only_the_checks_are_said(self) -> None:
        said = spoken.report_checks([self.REPORT])
        self.assertIn("5 passed", said)
        self.assertIn("sin errores", said)
        self.assertNotIn("three files", said)

    def test_a_later_run_replaces_the_earlier_one(self) -> None:
        later = "Comandos: pytest -> 6 passed"
        self.assertNotIn("5 passed", spoken.report_checks([self.REPORT, later]))

    def test_a_report_without_checks_says_nothing(self) -> None:
        self.assertEqual("", spoken.report_checks(["Done.", "Commands: ls → ok"]))


class WaitingSummaryTests(unittest.TestCase):
    def test_nothing_waiting(self) -> None:
        self.assertEqual(spoken.waiting_summary([], 0, []).count("."), 1)

    def test_counts_by_kind_and_what_ended_unseen(self) -> None:
        items = [{"kind": "permission"}, {"kind": "changes"}, {"kind": "changes"}, {"kind": "background"}]
        said = spoken.waiting_summary(items, 3, ["done", "failed", "running"])
        for fragment in ("2", "3"):
            self.assertIn(fragment, said)
        self.assertNotIn("{}", said)


if __name__ == "__main__":
    unittest.main()
