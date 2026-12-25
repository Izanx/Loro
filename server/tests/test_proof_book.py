"""Proof book: each check an answer claims, against what the turn really ran."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from loro_api import i18n, proof_book
from loro_api.activity import ActivityStore, TurnActivity


def run(command: str, code: int = 0, state: str = "DONE") -> dict:
    return {"tool_name": "bash", "command": command, "exit_code": code, "step_state": state}


def said(command: str, output: str, code: int = 0) -> dict:
    return {**run(command, code), "output": output}


def edit(path: str) -> dict:
    return {"tool_name": "edit_file", "paths": [path]}


class ProofCase(unittest.TestCase):
    def setUp(self) -> None:
        i18n.set_language("en")
        self.addCleanup(i18n.set_language, "es")

    def claim(self, answer: str, steps: list[dict], declared: list[dict] | None = None) -> dict:
        proof = proof_book.read(answer, steps, declared)
        self.assertIsNotNone(proof)
        assert proof is not None
        return proof["claims"][0]


class ClaimsTest(ProofCase):
    def test_spanish_and_english_claims_are_found(self) -> None:
        kinds = [k for k, _ in proof_book.claims_in(
            "He arreglado el fallo. Todas las pruebas pasan.\nIt builds without errors. Ruff passes.")]
        self.assertEqual(kinds, ["tests", "build", "lint"])

    def test_a_count_of_passed_tests_is_a_claim(self) -> None:
        self.assertEqual([k for k, _ in proof_book.claims_in("Result: 42 passed in 3.1s")], ["tests"])

    def test_a_negated_claim_is_none(self) -> None:
        self.assertEqual(proof_book.claims_in("Los tests no pasan todavía. The tests don't pass."), [])

    def test_an_answer_that_claims_nothing_has_no_book(self) -> None:
        self.assertIsNone(proof_book.read("He cambiado el título.", [run("pytest")]))


class StatesTest(ProofCase):
    def test_a_claim_proven_by_a_run_after_the_last_change_is_verified(self) -> None:
        c = self.claim("The tests pass.", [edit("app.py"), run("python -m pytest")])
        self.assertEqual((c["state"], c["command"], c["exit_code"]), ("verified", "python -m pytest", 0))

    def test_a_claim_nothing_ran_is_unverified(self) -> None:
        self.assertEqual(self.claim("Las pruebas pasan.", [edit("app.py")])["state"], "unverified")

    def test_a_failed_last_run_is_failed_even_if_the_engine_says_done(self) -> None:
        # OpenCode and Antigravity report DONE with an exit code ≠ 0
        self.assertEqual(self.claim("The tests pass.", [run("npm test", 1, "DONE")])["state"], "failed")
        self.assertEqual(self.claim("The tests pass.", [run("pytest", None, "FAILED")])["state"], "failed")

    def test_a_hidden_failure_is_masked(self) -> None:
        self.assertEqual(self.claim("The tests pass.", [run("pytest || true")])["state"], "masked")

    def test_what_hides_a_failure_somewhere_else_does_not_count(self) -> None:
        for command in ("git merge-base --is-ancestor a b && echo yes || echo no\npytest", "ls x || true; pytest",
                        "cat > a.sh <<'EOF'\nfoo || true\nEOF\npytest", "/bin/zsh -lc 'git status || true; pytest'",
                        "pytest 2>&1", "pytest -k 'a|b;c'", "pytest && echo ok", "set -o pipefail; pytest | tail -5",
                        "set -e; pytest; echo ok", "cd server && \\\n  pytest"):
            self.assertEqual(self.claim("The tests pass.", [run(command)])["state"], "verified", command)

    def test_an_exit_code_that_is_not_the_tests_own_proves_nothing(self) -> None:
        for command in ("pytest | tail -5", "pytest; echo done", "pytest & wait", "pytest || echo no", "pytest\ngit status",
                        "vitest --passWithNoTests", "pytest a; pytest b"):
            self.assertEqual(self.claim("The tests pass.", [run(command)])["state"], "masked", command)

    def test_then_the_output_says_how_it_ended(self) -> None:
        for output, state in (("===== 5 passed in 0.1s =====", "verified"), ("Ran 5 tests in 0.1s\n\nOK", "verified"),
                              ("1 failed, 4 passed", "failed"), ("Ran 5 tests in 0.1s\n\nFAILED (errors=1)", "failed"),
                              ("Ran 5 tests in 0.1s", "masked"), ("All checks passed!", "masked")):
            self.assertEqual(self.claim("The tests pass.", [said("pytest 2>&1 | tail -5", output)])["state"], state, output)
        self.assertEqual(self.claim("Ruff passes.", [said("ruff check . | tail -1", "All checks passed!")])["state"], "verified")

    def test_tests_run_from_a_script_are_seen_by_what_it_prints(self) -> None:
        for command in ("bash /tmp/rt.sh test_a", "./check.sh", "python tools/check.py"):
            for output, state in (("Ran 5 tests in 0.1s\nOK", "verified"), ("FAIL: test_x (a.B)\nRan 5 tests in 1s", "failed"),
                                  ("Ran 5 tests in 0.1s", "masked"), ("hello", "unverified")):
                self.assertEqual(self.claim("The tests pass.", [said(command, output)])["state"], state, (command, output))
        self.assertEqual(self.claim("The tests pass.", [said("cat old.log", "5 passed")])["state"], "unverified")
        c = self.claim("The tests pass.", [said("cd x; bash rt.sh a\nruff check .", "Ran 5 tests in 0.1s\nOK")])
        self.assertEqual((c["state"], c["command"]), ("verified", "bash rt.sh a"))

    def test_a_file_that_talks_of_tests_is_not_a_run(self) -> None:
        self.assertEqual(self.claim("The tests pass.", [run("cat > notes.md <<'E'\nrun pytest\nE")])["state"], "unverified")

    def test_one_command_may_check_several_things(self) -> None:
        steps = [run("./gradlew testDebugUnitTest detekt assembleDebug")]
        for answer in ("The tests pass.", "Detekt passes.", "It builds successfully."):
            self.assertEqual(self.claim(answer, steps)["state"], "verified", answer)

    def test_the_card_quotes_the_tests_and_not_what_came_before(self) -> None:
        c = self.claim("The tests pass.", [run("cd /a/very/long/path; git log || echo no; pytest tests | tail -3")])
        self.assertEqual((c["state"], c["command"]), ("masked", "pytest tests | tail -3"))

    def test_a_run_before_a_later_change_is_stale(self) -> None:
        self.assertEqual(self.claim("The tests pass.", [run("pytest"), edit("app.py")])["state"], "stale")

    def test_all_the_tests_with_a_single_file_is_partial(self) -> None:
        steps = [run("pytest tests/test_login.py")]
        self.assertEqual(self.claim("All the tests pass.", steps)["state"], "partial")
        self.assertEqual(self.claim("The tests pass.", steps)["state"], "verified")  # it did not say all
        self.assertEqual(self.claim("Todos los tests pasan.", [run("pytest -k login")])["state"], "partial")

    def test_build_and_lint_commands_are_told_apart(self) -> None:
        self.assertEqual(self.claim("It builds successfully.", [run("./gradlew assembleDebug")])["state"], "verified")
        self.assertEqual(self.claim("Lint is clean.", [run("./gradlew detekt")])["state"], "verified")
        self.assertEqual(self.claim("Lint is clean.", [run("./gradlew assembleDebug")])["state"], "unverified")

    def test_a_declared_check_is_recognised_by_its_command(self) -> None:
        declared = [{"name": "test", "command": "bin/check-all"}]
        self.assertEqual(self.claim("The tests pass.", [run("bin/check-all --fast")], declared)["state"], "verified")


class WarningsTest(ProofCase):
    def test_a_test_made_to_pass_by_changing_only_tests_is_warned(self) -> None:
        proof = proof_book.read("The tests pass.", [run("pytest", 1), edit("tests/test_app.py"), run("pytest")])
        assert proof is not None
        self.assertEqual(proof["warnings"][0]["kind"], "fixed_in_tests")
        self.assertEqual(proof["warnings"][0]["files"], ["tests/test_app.py"])

    def test_the_files_are_shown_relative_to_the_project(self) -> None:
        steps = [run("pytest", 1), {"tool_name": "edit_file", "paths": ["/private/tmp/p/tests/test_a.py"]}, run("pytest")]
        proof = proof_book.read("The tests pass.", steps, root="/tmp/p")
        assert proof is not None
        self.assertEqual(proof["warnings"][0]["files"], ["tests/test_a.py"])

    def test_a_fix_in_the_code_is_not_warned(self) -> None:
        proof = proof_book.read("The tests pass.", [run("pytest", 1), edit("app.py"), edit("tests/test_app.py"),
                                                    run("pytest")])
        assert proof is not None
        self.assertEqual([w["kind"] for w in proof["warnings"]], ["tests_edited"])

    def test_edited_tests_without_a_claim_about_tests_are_not_warned(self) -> None:
        self.assertIsNone(proof_book.read("Done.", [edit("tests/test_app.py")]))


class LabelsTest(ProofCase):
    def test_labels_follow_the_language_of_the_request(self) -> None:
        proof = proof_book.read("The tests pass.", [run("pytest", 2)])
        shown = proof_book.labelled(proof)
        assert shown is not None
        self.assertIn("the last run failed", shown["claims"][0]["label"])
        self.assertIn("exit 2", shown["claims"][0]["label"])
        i18n.set_language("es")
        shown = proof_book.labelled(proof)
        assert shown is not None
        self.assertIn("la última vez falló", shown["claims"][0]["label"])
        self.assertEqual(shown["summary"], {"verified": 0, "unproven": 1})

    def test_an_unknown_state_from_an_older_record_is_dropped(self) -> None:
        self.assertIsNone(proof_book.labelled({"claims": [{"kind": "tests", "state": "weird", "text": "x"}]}))


class StoredTest(ProofCase):
    def test_the_book_is_kept_with_the_answer_and_read_back_with_the_conversation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ActivityStore(Path(tmp) / "a.sqlite3")
            activity = TurnActivity()
            activity.proof = proof_book.read("The tests pass.", [run("pytest")])
            store.save("claude", "c1", "The tests pass.", activity)
            messages = [{"role": "user", "text": "fix"}, {"role": "assistant", "text": "The tests pass."}]
            store.enrich("claude", "c1", messages)
            self.assertEqual(messages[1]["proof"]["claims"][0]["state"], "verified")
            self.assertIn("proven by", messages[1]["proof"]["claims"][0]["label"])

    def test_an_older_diary_without_the_column_still_reads(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:  # Windows keeps the file locked a moment
            path = Path(tmp) / "a.sqlite3"
            with sqlite3.connect(path) as conn:
                conn.execute("CREATE TABLE activity (id INTEGER PRIMARY KEY, engine TEXT NOT NULL, conversation_id "
                             "TEXT NOT NULL, reply TEXT NOT NULL, steps TEXT NOT NULL, timing TEXT NOT NULL DEFAULT '')")
            messages = [{"role": "assistant", "text": "hi"}]
            ActivityStore(path).enrich("claude", "c1", messages)
            self.assertNotIn("proof", messages[0])
            ActivityStore(path).save("claude", "c1", "hi", TurnActivity())  # adds the column


if __name__ == "__main__":
    unittest.main()


class LongCommandTest(unittest.TestCase):
    """A test run after a long first part of the same command (a file written with a heredoc) must be seen."""

    def test_a_finished_claude_command_keeps_all_of_it_and_its_test_run_proves_the_claim(self) -> None:
        from loro_api.adapters.claude import ClaudeAdapter
        command = "cat > Test.kt <<'EOF'\n" + "x" * 900 + "\nEOF\n./gradlew testPlayDebugUnitTest --tests '*TeamBotsTest*'"
        tool_steps = {"t1": (0, "Bash", {"command": command})}
        event = ClaudeAdapter._tool_finished({}, tool_steps, {"tool_use_id": "t1", "content": "ok"})
        assert event is not None
        self.assertEqual(event["command"], command)
        self.assertLess(len(event["detail"]), len(command), "what is shown stays short")
        step = {"command": event["command"], "exit_code": 0, "step_state": "DONE"}
        proof = proof_book.read("Las cuatro pruebas pasan.", [step])
        assert proof is not None
        self.assertEqual(proof["claims"][0]["state"], "verified")
