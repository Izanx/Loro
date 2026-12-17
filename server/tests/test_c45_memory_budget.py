"""C-45: the knowledge listing says how much of the shared memory budget the memories take, and which ones an
agent would not receive. Checked against the real application, through the same choice a turn makes."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from asgi_client import request

from loro_api.config import ConfigManager
from loro_api.knowledge_context import DEFAULT_BUDGET, fit_memories
from loro_api.server import create_app


def long_memory(label: str, size: int = 500) -> str:
    """A memory of about `size` characters that starts with `label` (so its title is unique)."""
    return (label + " " + "dato de prueba " * size)[:size]


class MemoryBudgetRouteTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.project = Path(folder.name) / "proyecto"
        (self.project / ".git").mkdir(parents=True)
        self.cfg = ConfigManager(Path(folder.name) / "datos")
        self.cfg.update({"projects_dirs": [str(self.project.resolve())]})  # memories only go to opened projects (ORC-11)
        self.app = create_app(cfg_mgr=self.cfg)
        self.token = self.cfg.config.api_token

    def remember(self, text: str, scope: str = "project") -> None:
        status, body, _ = request(
            self.app, "POST", "/knowledge/memories", token=self.token,
            body={"text": text, "scope": scope, "project": str(self.project), "force": True},
        )
        self.assertEqual(status, 200, body)

    def listing(self) -> dict:
        status, body, _ = request(self.app, "GET", f"/knowledge?project={self.project}", token=self.token)
        self.assertEqual(status, 200, body)
        return body["memory_budget"]

    def test_memories_over_the_budget_are_counted_and_the_ones_left_out_are_named(self) -> None:
        for label in ("Primera", "Segunda", "Tercera", "Cuarta"):
            self.remember(long_memory(label))  # 4 x 500 characters: only 3 fit in 1500
        budget = self.listing()

        self.assertEqual(budget["budget"], DEFAULT_BUDGET)
        self.assertEqual(budget["total"], 4 * 500)
        self.assertLessEqual(budget["used"], DEFAULT_BUDGET)
        self.assertEqual(budget["fits"], 3)
        self.assertEqual(len(budget["left"]), 1)
        left = budget["left"][0]
        self.assertEqual(left["scope"], "project")
        self.assertEqual(left["chars"], 500)
        self.assertTrue(left["title"], "the memory left out must be named")
        self.assertIn(left["id"], {e["id"] for e in self.entries()})

    def test_memories_within_the_budget_leave_nothing_out(self) -> None:
        self.remember(long_memory("Unica", 200))
        self.remember("Prefiere respuestas cortas", scope="general")
        budget = self.listing()

        self.assertEqual(budget["left"], [])
        self.assertEqual(budget["fits"], 2)
        self.assertEqual(budget["used"], budget["total"])
        self.assertLessEqual(budget["total"], DEFAULT_BUDGET)

    def test_a_memory_too_big_for_the_rest_is_skipped_and_the_next_one_still_fits(self) -> None:
        entries = [
            {"text": "a" * 1200, "id": "1", "title": "grande"},
            {"text": "b" * 500, "id": "2", "title": "mediana"},
            {"text": "c" * 200, "id": "3", "title": "pequeña"},
        ]
        fit, left, used = fit_memories(entries, DEFAULT_BUDGET)

        self.assertEqual([e["id"] for e in fit], ["1", "3"])
        self.assertEqual([e["id"] for e in left], ["2"])
        self.assertEqual(used, 1400)

    def entries(self) -> list[dict]:
        status, body, _ = request(self.app, "GET", f"/knowledge?project={self.project}", token=self.token)
        self.assertEqual(status, 200, body)
        return body["memories"]


if __name__ == "__main__":
    unittest.main()
