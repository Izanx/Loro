"""The loop detective: the same command failing the same way again and again while files are edited in between.
Pure: it reads events and says, once, when it sees it."""

import time
import unittest
from typing import Any

from loro_api.loop_watch import LoopSignal, LoopWatch, fingerprint, output_tail

FAIL = "FAILED test_a (tests.test_x)\nAssertionError: 1 != 2\n2 failed"


def run(command: str, output: str = FAIL, state: str = "FAILED", **extra: Any) -> dict[str, Any]:
    return {"type": "status", "state": "tool", "tool_name": "run_command", "command": command, "output": output,
            "step_state": state, "detail": command, **extra}


def edit(tool: str = "edit_file", **extra: Any) -> dict[str, Any]:
    return {"type": "status", "state": "tool", "tool_name": tool, "step_state": "DONE", "detail": "a.py", **extra}


def feed(watch: LoopWatch, events: list[dict[str, Any]]) -> list[LoopSignal | None]:
    return [watch.see(event) for event in events]


class LoopWatchTests(unittest.TestCase):
    def test_three_equal_failures_with_an_edit_between_each_tell_at_the_third(self) -> None:
        signals = feed(LoopWatch(), [run("make test"), edit(), run("make test"), edit(), run("make test")])
        self.assertEqual([s is not None for s in signals], [False, False, False, False, True])
        signal = signals[-1]
        assert signal is not None
        self.assertEqual((signal.kind, signal.command, signal.count, signal.edits_between), ("same_failure", "make test", 3, 1))
        self.assertEqual(signal.tail, "AssertionError: 1 != 2 2 failed")  # the last lines of the output, for the note it can leave

    def test_equal_failures_without_edits_are_a_retry_not_a_loop(self) -> None:
        self.assertEqual(feed(LoopWatch(), [run("make test")] * 5), [None] * 5)

    def test_a_command_that_passes_starts_the_count_again(self) -> None:
        events = [run("make test"), edit(), run("make test"), run("git status", "", "DONE"), edit(), run("make test")]
        self.assertEqual(feed(LoopWatch(), events), [None] * 6)

    def test_polling_something_that_takes_long_is_never_a_loop(self) -> None:
        events = [run("gh run view 1", "in progress 12s", "DONE") for _ in range(10)]
        self.assertEqual(feed(LoopWatch(), events), [None] * 10)

    def test_times_temporary_paths_and_hashes_do_not_make_failures_different(self) -> None:
        a = fingerprint("make test", "FAILED in 1.2s\nsee /tmp/pytest-of-x/run1/log at 10:21:33\ncommit a1b2c3d4e5")
        b = fingerprint("make   test", "FAILED in 9.8s\nsee /tmp/pytest-of-x/run7/log at 11:02:59\ncommit 0f9e8d7c6b")
        self.assertEqual(a, b)
        self.assertNotEqual(a, fingerprint("make build", "FAILED in 1.2s\nsee /tmp/x/log at 10:21:33\ncommit a1b2c3d4e5"))

    def test_different_failed_tests_are_different_failures_and_tell_nothing(self) -> None:
        outputs = [f"FAILED test_{name}\n1 failed" for name in "abc"]
        events = [run("make test", outputs[0]), edit(), run("make test", outputs[1]), edit(), run("make test", outputs[2])]
        self.assertEqual(feed(LoopWatch(), events), [None] * 5)
        self.assertNotEqual(fingerprint("t", "3 failed"), fingerprint("t", "1 failed"))  # numbers are not noise

    def test_a_fourth_equal_failure_does_not_tell_again(self) -> None:
        events = [run("make test"), edit(), run("make test"), edit(), run("make test"), edit(), run("make test")]
        signals = feed(LoopWatch(), events)
        self.assertEqual(sum(1 for s in signals if s is not None), 1)

    def test_what_a_subagent_or_an_executor_does_is_ignored(self) -> None:
        events = [run("make test", agent_role="executor"), edit(agent_role="executor")] * 3
        self.assertEqual(feed(LoopWatch(), events), [None] * 6)
        # …and their edits do not count as the principal's edits either
        mixed = [run("make test"), edit(agent_role="executor"), run("make test"), edit(agent_role="executor"), run("make test")]
        self.assertEqual(feed(LoopWatch(), mixed), [None] * 5)

    def test_the_number_of_failures_is_respected(self) -> None:
        for attempts in (2, 10):
            watch = LoopWatch(attempts)
            told_at = 0
            for number in range(1, 20):
                watch.see(edit())
                if watch.see(run("make test")) is not None:
                    told_at = number
                    break
            self.assertEqual(told_at, attempts)

    def test_a_command_that_exits_with_an_error_code_but_is_marked_done_is_a_failure(self) -> None:
        # OpenCode and Antigravity mark a finished command done and give the exit code apart.
        events = [run("make test", state="DONE", exit_code=2), edit(), run("make test", state="DONE", exit_code=2), edit(),
                  run("make test", state="DONE", exit_code=2)]
        self.assertIsNotNone(feed(LoopWatch(), events)[-1])
        self.assertIsNone(LoopWatch().see(run("make test", state="DONE", exit_code=0)))

    def test_the_other_names_of_the_edit_tools_count_as_edits(self) -> None:
        for tool in ("replace_file_content", "multi_replace_file_content", "apply_patch", "write_file", "write_to_file"):
            events = [run("make test"), edit(tool), run("make test"), edit(tool), run("make test")]
            self.assertIsNotNone(feed(LoopWatch(), events)[-1], tool)

    def test_events_that_are_not_finished_steps_say_nothing(self) -> None:
        watch = LoopWatch()
        self.assertIsNone(watch.see({"type": "delta", "text": "hola"}))
        self.assertIsNone(watch.see(run("make test", state="RUNNING")))
        self.assertIsNone(watch.see({"type": "status", "state": "thinking", "detail": "…"}))
        self.assertIsNone(watch.see(run("", state="FAILED")))

    def test_it_keeps_counters_not_outputs_and_a_huge_output_costs_milliseconds(self) -> None:
        watch = LoopWatch()
        started = time.monotonic()
        watch.see(run("make test", "x" * 8000 + "\n" + "line\n" * 5000))
        self.assertLess(time.monotonic() - started, 0.5)
        self.assertTrue(all(isinstance(v, int) for v in watch._failures.values()))
        self.assertEqual(output_tail("a\nb\nc\n"), "b c")


if __name__ == "__main__":
    unittest.main()
