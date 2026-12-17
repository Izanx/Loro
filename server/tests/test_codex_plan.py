"""Codex's plan reaches the clients as a checklist."""

import unittest

from loro_api.adapters.codex import _plan_steps


class CodexPlanTests(unittest.TestCase):
    def test_items_become_steps(self) -> None:
        item = {"type": "todo_list", "items": [{"text": "mirar", "completed": True}, {"text": "arreglar"}, {}]}
        self.assertEqual(_plan_steps(item),
                         [{"title": "mirar", "status": "done"}, {"title": "arreglar", "status": "pending"}])
        self.assertEqual(_plan_steps({"type": "web_search"}), [])


if __name__ == "__main__":
    unittest.main()
