"""ORC-17 y SVR-25: lo que crece sin parar tiene tope y el diario no guarda secretos."""

import tempfile
import unittest
from pathlib import Path

from loro_api import project_secrets
from loro_api.knowledge_store import SIMILARITY_CHARS, similarity
from loro_api.orchestrator.store import OrchestrationStore
from loro_api.run_journal import RunJournal
from loro_api.task_store import TaskStore


class GrowthLimitsTest(unittest.TestCase):
    def test_tool_call_events_keep_only_the_newest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = TaskStore(Path(tmp) / "tasks.sqlite3")
            store.initialize()
            task_id = store.create_task("t", "objetivo")["id"]
            for n in range(12):
                store.append_event(task_id, "mcp_call", {"n": n}, event_id=f"e{n}")
            store.append_event(task_id, "other", {}, event_id="x")
            store.prune_events(task_id, "mcp_call", keep=5)
            with store._connection() as conn:
                kinds = [row[0] for row in conn.execute("SELECT type FROM task_events WHERE task_id = ?", (task_id,))]
            self.assertEqual(kinds.count("mcp_call"), 5)
            self.assertEqual(kinds.count("other"), 1)

    def test_similarity_is_bounded_in_cost_but_still_finds_near_copies(self) -> None:
        text = "dato de prueba " * 400
        self.assertGreater(similarity(text, text + " y algo más"), 0.9)
        self.assertGreater(SIMILARITY_CHARS, 100)

    def test_the_journal_does_not_keep_a_project_secret_typed_in_a_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project_secrets.configure(Path(tmp))
            project_secrets.set_secret(tmp, "API_KEY", "sk-live-abcdef123456")
            journal = RunJournal(Path(tmp) / "runs.sqlite3")
            journal.initialize()
            run = journal.start(engine="codex", conversation_id=None, workdir=tmp, prompt="usa sk-live-abcdef123456 para entrar")
            with journal._connection() as conn:
                saved = conn.execute("SELECT prompt FROM runs WHERE id = ?", (run,)).fetchone()[0]
            self.assertNotIn("sk-live-abcdef123456", saved)

    def test_the_team_talk_reads_only_team_messages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = OrchestrationStore(Path(tmp) / "orch.sqlite3")
            store.initialize()
            from loro_api.orchestrator import OrchestratorProfile

            profile = OrchestratorProfile.from_dict({"principal": {"engine": "claude"}, "executors": []})
            oid = store.create("o", tmp, profile)["id"]
            store.add_message(oid, "assistant", "informe " * 1000)
            store.add_message(oid, "team", "pregunta", {"kind": "question", "id": "q1"})
            self.assertEqual([m["role"] for m in store.messages(oid, "team")], ["team"])
            self.assertEqual(len(store.messages(oid)), 2)


if __name__ == "__main__":
    unittest.main()
