"""The final review's steps fold into one line; the generic «agent response» marker is no step; the review card has no «View task»."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

from web_page import WEB

NODE = shutil.which("node") or ("/opt/homebrew/bin/node" if Path("/opt/homebrew/bin/node").exists() else None)
STATIC = WEB / "static"


def run_js(expression: str):
    script = f"const R = require({json.dumps(str(STATIC / 'review-steps.js'))}); console.log(JSON.stringify({expression}));"
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(out.stdout)


@unittest.skipUnless(NODE, "node is not installed")
class ReviewStepsTest(unittest.TestCase):
    def test_generic_agent_response_is_dropped_for_any_spelling(self) -> None:
        for ev in ({"tool_name": "agent_response"}, {"state": "agent response"}, {"label": "Agent Response"}):
            self.assertTrue(run_js(f"R.isGeneric({json.dumps(ev)})"), ev)

    def test_agent_response_with_text_or_tool_is_kept(self) -> None:
        self.assertFalse(run_js('R.isGeneric({tool_name: "agent_response", detail: "Encontré un fallo"})'))
        self.assertFalse(run_js('R.isGeneric({tool_name: "agent_response", paths: ["a.js"]})'))
        self.assertFalse(run_js('R.isGeneric({tool_name: "read_file", detail: "a.js"})'))

    def test_review_steps_fold_into_one_line_and_update_in_place(self) -> None:
        folded = run_js("""(() => {
          const steps = [{ kind: 'tool', key: 'x' }];
          const ev = { executor_id: 'review-gemini-1', round: 1, review: true };
          R.fold(steps, ev, { key: 'a', label: 'Reading' }, 'Final review · Antigravity');
          R.fold(steps, ev, { key: 'b', label: 'Running' }, 'Final review · Antigravity');
          R.fold(steps, ev, { key: 'a', label: 'Reading', phase: 'DONE' }, 'Final review · Antigravity');
          const running = steps[1].running;
          R.finish(steps);
          return { count: steps.length, kind: steps[1].kind, label: steps[1].label, children: steps[1].children.length,
                   phase: steps[1].children[0].phase, running, after: steps[1].running, closed: steps[1].expanded };
        })()""")
        self.assertEqual(folded, {"count": 2, "kind": "review", "label": "Final review · Antigravity", "children": 2,
                                  "phase": "DONE", "running": True, "after": False, "closed": False})

    def test_review_events_are_recognised(self) -> None:
        self.assertTrue(run_js('R.isReview({executor_id: "review-gemini-1"})'))
        self.assertTrue(run_js('R.isReview({review: true})'))
        self.assertFalse(run_js('R.isReview({executor_id: "sonnet-1"})'))


class ReviewWiringTest(unittest.TestCase):
    def test_orchestrator_uses_the_fold_and_the_review_card_has_no_task_button(self) -> None:
        source = (STATIC / "orchestrator.js").read_text(encoding="utf-8")
        self.assertIn("LoroReviewSteps.isGeneric(ev)", source)
        self.assertIn("LoroReviewSteps.fold(", source)
        self.assertIn("delegationId: r.review ? undefined : r.delegation_id", source)
        self.assertIn("review-steps.js", (WEB / "chat.html").read_text(encoding="utf-8"))
        self.assertIn("reviewStepHtml", (STATIC / "chat" / "08-messages.js").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
