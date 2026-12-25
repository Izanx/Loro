"""REV-057: the end of a chat turn writes the session once (model and effort, context options, title)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from loro_api.config import ConfigManager
from loro_api.knowledge_context import _MARK_CLOSE
from loro_api.recency import ProjectUse
from loro_api.session_store import SessionStore
from loro_api.turn_knowledge import TurnKnowledge
from loro_api.turn_pipeline import Turn, TurnPipeline


class FakeKnowledge:
    def __init__(self) -> None:
        self.delivered_to: list[tuple[str, str, str]] = []

    def delivered(self, engine: str, cid: str, key: str) -> None:
        self.delivered_to.append((engine, cid, key))

    def take_proposals(self, *_: Any) -> list[dict[str, Any]]:
        return []

    def take_skill_proposals(self, *_: Any) -> list[dict[str, Any]]:
        return []


class TurnEndTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.cfg = ConfigManager(root / "data")
        self.session = SessionStore(self.cfg, ProjectUse(root / "use.json"))
        self.knowledge = FakeKnowledge()
        self.turn_knowledge = TurnKnowledge(self.cfg, self.session, self.knowledge,  # type: ignore[arg-type]
                                            mock.Mock(), mock.Mock())
        self.pipeline = TurnPipeline(
            cfg_mgr=self.cfg, session=self.session, copies=mock.Mock(), turn_copies=mock.Mock(),
            knowledge=self.turn_knowledge, get_adapter=mock.Mock(), run_journal=mock.Mock(),
            project_use=mock.Mock(), prompt_queue=mock.Mock(), turn_history=mock.Mock(),
            context_hints=mock.Mock(check=mock.Mock(return_value=None)), task_store=mock.Mock(),
            runs=mock.Mock(), usage=mock.Mock(),
        )

    def turn(self, turn_id: str) -> Turn:
        slot = mock.Mock(read_only=False)
        return Turn(slot=slot, engine="claude", model="opus", effort="high", conversation_id=None,
                    workdir="/tmp/p", copy=None, turn_id=turn_id)

    async def test_choice_context_and_title_are_kept_in_one_write(self) -> None:
        state = self.session.load()
        state.update(conversation_id="c1", turns=3)
        self.session.save(state)
        self.turn_knowledge.context_for_new["t1"] = {"knowledge": "none"}
        turn = self.turn("t1")
        turn.answer = [f"Hecho.\n[[LORO:title turn=t1]]\nArreglo del login\n{_MARK_CLOSE}\n"]
        with mock.patch.object(self.session, "save", wraps=self.session.save) as save, \
                mock.patch("loro_api.turn_pipeline.task_suggestion", return_value=None) as suggestion:
            ev = await self.pipeline._conversation_finished(turn, {"type": "done", "conversation_id": "c1"}, "c1")
        self.assertEqual(save.call_count, 1)
        saved = self.session.load()
        self.assertEqual(saved["conversation_choices"]["claude"]["c1"], {"model": "opus", "effort": "high"})
        self.assertEqual(saved["context_options"]["c1"], {"knowledge": "none"})
        self.assertNotIn("t1", self.turn_knowledge.context_for_new)
        self.assertEqual(suggestion.call_args.args[-1], 3)  # the session's conversation and its turns
        self.assertEqual(self.knowledge.delivered_to, [("claude", "c1", "")])
        self.assertEqual(ev["conversation_title"], "Arreglo del login")
        self.assertEqual(saved["custom_titles"]["c1"], "Arreglo del login")

    async def test_the_end_of_the_turn_carries_the_proof_book_and_keeps_it_for_the_diary(self) -> None:
        turn = self.turn("t4")
        turn.answer = ["Arreglado. Las pruebas pasan."]
        turn.activity.record({"type": "status", "tool_name": "bash", "step_index": 0, "command": "pytest",
                              "exit_code": 1, "step_state": "DONE"})
        with mock.patch("loro_api.turn_pipeline.task_suggestion", return_value=None):
            ev = await self.pipeline._conversation_finished(
                turn, {"type": "done", "conversation_id": "c1", "response": "Arreglado. Las pruebas pasan."}, "c1")
        self.assertEqual(ev["proof"]["claims"][0]["state"], "failed")
        self.assertEqual(turn.activity.proof["claims"][0]["state"], "failed")  # type: ignore[index]
        self.assertNotIn("label", turn.activity.proof["claims"][0])  # type: ignore[index]

    async def test_a_title_the_user_chose_wins(self) -> None:
        state = self.session.load()
        state["custom_titles"] = {"c1": "Mío"}
        self.session.save(state)
        changed, titled = self.turn_knowledge.settle(self.session.load(), "c1", "t2", "Del agente")
        self.assertEqual((changed, titled), (False, False))
        changed, titled = self.turn_knowledge.settle(self.session.load(), "c2", "t2", "Del agente")
        self.assertEqual((changed, titled), (True, True))

    async def test_finish_without_anything_to_keep_does_not_touch_the_session(self) -> None:
        with mock.patch.object(self.session, "save") as save:
            ev = await self.turn_knowledge.finish({"type": "done", "conversation_id": "c1", "response": "ok"},
                                                  "claude", "/tmp/p", "k", "ok", "t3", None)
        save.assert_not_called()
        self.assertEqual(ev["response"], "ok")


if __name__ == "__main__":
    unittest.main()
