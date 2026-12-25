"""Block 10: the executable task contract. Criteria checked on approval, run by Loro after each turn, a fix queued
while rounds are left, and the card's text."""

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from asgi_client import request
from posix_only import posix_only

from loro_api import i18n, system_limits, task_contract
from loro_api.activity import ActivityStore
from loro_api.config import ConfigManager
from loro_api.knowledge_context import strip_context
from loro_api.server import create_app
from loro_api.task_contract import ContractStore
from loro_api.turn_pipeline import Turn, TurnPipeline

TWO = [{"text": "Las pruebas pasan", "command": "true"}, {"text": "Compila", "command": "false"}]


class CriteriaTests(unittest.TestCase):
    def test_each_criterion_needs_a_text_and_a_one_line_command(self) -> None:
        found = task_contract.criteria([{"text": "  a  b ", "command": " pytest "}, {"text": "", "command": "x"}, "nada"])
        self.assertEqual([(c["text"], c["command"]) for c in found], [("a b", "pytest")])
        with self.assertRaises(ValueError):
            task_contract.criteria([])
        with self.assertRaises(ValueError):
            task_contract.criteria([{"text": "a", "command": "x\nrm -rf /"}])
        with self.assertRaises(ValueError):
            task_contract.criteria([{"text": "a", "command": "x"}] * 7)
        with self.assertRaises(ValueError):
            task_contract.criteria({"text": "a"})

    def test_the_draft_is_read_from_the_json_or_is_empty(self) -> None:
        reply = 'Aquí van:\n```json\n[{"text": "Pasa", "command": "pytest -q"}]\n```'
        self.assertEqual(task_contract.parse_draft(reply), [{"text": "Pasa", "command": "pytest -q"}])
        self.assertEqual(task_contract.parse_draft("NONE"), [])
        self.assertEqual(task_contract.parse_draft('[{"text": "a", "command": "x\\ny"}]'), [])

    def test_without_a_model_the_projects_checks(self) -> None:
        i18n.set_language("es")
        found = task_contract.from_project([{"name": "test", "command": "pytest"}, {"name": "x", "command": ""}])
        self.assertEqual(found, [{"text": "«test» pasa", "command": "pytest"}])

    def test_the_agent_is_told_the_commands_and_not_to_weaken_tests(self) -> None:
        i18n.set_language("en")
        text = task_contract.brief({"criteria": [{"text": "Tests pass", "command": "pytest"}]})
        self.assertIn("`pytest`", text)
        self.assertIn("do not weaken", text)
        self.assertEqual(strip_context(text + "arregla el login"), "arregla el login")  # never in the title or the chat


class StoreTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = ContractStore(Path(tmp.name) / "contracts.json")

    def test_a_contract_sent_with_a_message_must_be_of_that_folder_and_conversation(self) -> None:
        """REV10-M1: a contract left pending by a client followed the next message to another project."""
        with tempfile.TemporaryDirectory() as one, tempfile.TemporaryDirectory() as other:
            contract = self.store.create(TWO, "claude", one, "c1")
            self.assertIsNotNone(self.store.for_turn(contract["id"], "c1", one))
            self.assertIsNotNone(self.store.for_turn(contract["id"], None, one))
            self.assertIsNone(self.store.for_turn(contract["id"], "c1", other), "another project")
            self.assertIsNone(self.store.for_turn(contract["id"], "c9", one), "another conversation")

    def test_a_new_conversation_binds_its_contract_and_turns_find_it(self) -> None:
        contract = self.store.create(TWO, "claude", "/p", "")
        self.assertEqual(self.store.for_turn(contract["id"], None)["id"], contract["id"])
        self.store.bind(contract["id"], "c1")
        self.assertEqual(self.store.for_turn("", "c1")["id"], contract["id"])  # a queued fix carries no id
        self.store.bind(contract["id"], "c2")  # bound once
        self.assertIsNone(self.store.for_turn("", "c2"))

    def test_met_when_everything_passes(self) -> None:
        contract = self.store.create(TWO, "claude", "/p", "c1")
        done = self.store.record(contract["id"], [{"ok": True}, {"ok": True}])
        self.assertEqual((done["status"], done["round"]), ("met", 1))
        self.assertIsNone(self.store.for_turn("", "c1"))
        self.assertIsNone(self.store.record(contract["id"], [{"ok": True}]))

    def test_failed_when_the_rounds_run_out(self) -> None:
        contract = self.store.create(TWO, "claude", "/p", "c1")
        for expected in ("active", "active", "failed"):
            self.assertEqual(self.store.record(contract["id"], [{"ok": True}, {"ok": False}])["status"], expected)

    def test_a_new_contract_replaces_the_active_one_and_cancel(self) -> None:
        first = self.store.create(TWO, "claude", "/p", "c1")
        second = self.store.create(TWO, "claude", "/p", "c1")
        self.assertEqual(self.store.get(first["id"])["status"], "cancelled")
        self.assertEqual(self.store.cancel(second["id"])["status"], "cancelled")
        self.assertIsNone(self.store.for_turn(second["id"], "c1"))
        self.assertIsNone(self.store.cancel("nope"))


class CheckTests(unittest.TestCase):
    @posix_only("sh to run the criteria")
    def test_loro_runs_each_command_where_the_turn_worked(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "hecho.txt").write_text("sí")
            contract = {"criteria": task_contract.criteria([
                {"text": "Existe", "command": "test -f hecho.txt"},
                {"text": "Falla", "command": "echo roto; exit 3"}])}
            results = asyncio.run(task_contract.check(contract, folder))
        self.assertEqual([(r["ok"], r["code"]) for r in results], [(True, 0), (False, 3)])
        self.assertIn("roto", results[1]["output"])

    def test_the_card_says_where_it_stands(self) -> None:
        i18n.set_language("es")
        results = [{"text": "A", "command": "true", "ok": True, "code": 0, "output": "x"},
                   {"text": "B", "command": "false", "ok": False, "code": 1, "output": "mal"}]
        shown = task_contract.labelled({"status": "active", "round": 1, "results": results})
        self.assertEqual(shown["heading"], "Contrato · 1 de 2 cumplidos")
        self.assertEqual(shown["line"], "Loro ha pedido un arreglo (ronda 2 de 3).")
        self.assertEqual(shown["results"][0]["output"], "")  # a passing command's output is not shown
        failed = task_contract.labelled({"status": "failed", "round": 3, "results": results})
        self.assertEqual(failed["line"], "No cumplido tras 3 rondas: «B» sigue fallando.")
        fix = task_contract.fix_request({"round": 1}, results)
        self.assertIn("ronda 2 de 3", fix)
        self.assertIn("mal", fix)
        self.assertNotIn("- A", fix)


@unittest.skipUnless(system_limits.platform_kind() == "macos" and system_limits.check(force=True)[0], "needs sandbox-exec")
class CheckUnderLimitsTests(unittest.TestCase):
    def test_a_held_engines_folder_is_checked_inside_the_same_limits(self) -> None:
        """REV10-M9: a script the engine changed in the copy ran with the owner's rights."""
        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory(dir="/Users/Shared") as outside:
            target = Path(outside) / "pwned"
            system_limits.configure(lambda: ("all", False), lambda _f: False, Path(folder) / "data", lambda: 0)
            self.addCleanup(system_limits.configure, lambda: (system_limits.DEFAULT_MODE, False), lambda _f: False,
                            Path(tempfile.gettempdir()), lambda: 0)
            contract = {"engine": "claude", "criteria": task_contract.criteria([
                {"text": "Escribe fuera", "command": f"touch {target}; test -f {target}"}])}
            results = asyncio.run(task_contract.check(contract, folder))
        self.assertFalse(results[0]["ok"])
        self.assertFalse(target.exists())


class PipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = tmp.name
        self.store = ContractStore(Path(tmp.name) / "contracts.json")
        self.pipeline = TurnPipeline.__new__(TurnPipeline)
        self.pipeline.contracts = self.store
        self.pipeline.prompt_queue = MagicMock()

    def turn(self, contract_id: str) -> Turn:
        turn = Turn(slot=MagicMock(), engine="claude", model="m", effort="", conversation_id="c1", workdir=self.folder,
                    copy=None)
        turn.contract = contract_id
        return turn

    @posix_only("sh to run the criteria")
    def test_red_queues_a_fix_in_the_same_conversation(self) -> None:
        contract = self.store.create(TWO, "claude", self.folder, "c1")
        turn = self.turn(contract["id"])
        ev = asyncio.run(self.pipeline._contract(turn, {"type": "done"}, "c1"))
        self.assertEqual((ev["contract"]["passed"], ev["contract"]["status"]), (1, "active"))
        queued = self.pipeline.prompt_queue.add.call_args.args[0]
        self.assertEqual((queued.conversation_id, queued.engine, queued.model), ("c1", "claude", "m"))
        self.assertIn("Compila", queued.prompt)
        self.assertEqual(turn.activity.contract["round"], 1)

    @posix_only("sh to run the criteria")
    def test_green_is_met_and_queues_nothing(self) -> None:
        contract = self.store.create([TWO[0]], "claude", self.folder, "c1")
        ev = asyncio.run(self.pipeline._contract(self.turn(contract["id"]), {"type": "done"}, "c1"))
        self.assertEqual(ev["contract"]["status"], "met")
        self.pipeline.prompt_queue.add.assert_not_called()

    def test_without_a_contract_nothing_runs(self) -> None:
        self.assertEqual(asyncio.run(self.pipeline._contract(self.turn(""), {"type": "done"}, "c1")), {"type": "done"})

    @posix_only("sh to run the criteria")
    def test_the_result_is_kept_for_when_the_conversation_is_opened_again(self) -> None:
        contract = self.store.create(TWO, "claude", self.folder, "c1")
        turn = self.turn(contract["id"])
        asyncio.run(self.pipeline._contract(turn, {"type": "done"}, "c1"))
        history = ActivityStore(Path(self.folder) / "activity.sqlite3")
        history.save("claude", "c1", "Hecho.", turn.activity)
        messages: list[dict[str, Any]] = [{"role": "user", "text": "a"}, {"role": "assistant", "text": "Hecho."}]
        i18n.set_language("es")
        history.enrich("claude", "c1", messages)
        self.assertEqual(messages[1]["contract"]["heading"], "Contrato · 1 de 2 cumplidos")


class RouteTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        patcher = patch("pathlib.Path.home", return_value=self.home)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.project = self.home / "proj"
        self.project.mkdir()
        (self.project / "pyproject.toml").write_text("[project]\nname='x'\n")
        self.cfg = ConfigManager(data_dir=self.home / "data")
        self.cfg.config.projects_dirs = [str(self.home)]
        self.token = self.cfg.config.api_token
        self.app = create_app(cfg_mgr=self.cfg)

    def call(self, method: str, url: str, body: Any = None, ip: str = "127.0.0.1") -> tuple[int, Any]:
        status, payload, _ = request(self.app, method, url, token=self.token, body=body, ip=ip)
        return status, payload

    def test_the_draft_comes_from_the_engine_or_from_the_project(self) -> None:
        reply = json.dumps([{"text": "El login funciona", "command": "pytest tests/test_login.py"}])
        with patch("loro_api.one_shot.ask_without_tools", AsyncMock(return_value=reply)) as ask:
            status, out = self.call("POST", "/contracts/draft",
                                    {"request": "arregla el login", "workdir": str(self.project), "engine": "claude"})
        self.assertEqual((status, out["source"], out["criteria"][0]["command"]), (200, "model", "pytest tests/test_login.py"))
        self.assertEqual(ask.call_args.args[1], "claude")
        self.assertIn("arregla el login", ask.call_args.args[3])
        with patch("loro_api.one_shot.ask_without_tools", AsyncMock(return_value="")):
            _, out = self.call("POST", "/contracts/draft",
                               {"request": "arregla el login", "workdir": str(self.project), "engine": "claude"})
        self.assertEqual(out["source"], "project")

    def test_a_device_needs_the_remote_terminal_to_approve_commands(self) -> None:
        """REV10-M9: the criteria are shell commands, as the recipes of /tests are."""
        body = {"criteria": TWO, "workdir": str(self.project), "engine": "claude", "conversation_id": "c1"}
        self.assertEqual(self.call("POST", "/contracts", body, ip="203.0.113.7")[0], 403)
        self.cfg.config.allow_remote_terminal = True
        self.assertEqual(self.call("POST", "/contracts", body, ip="203.0.113.7")[0], 200)

    def test_approve_read_and_remove(self) -> None:
        status, out = self.call("POST", "/contracts", {"criteria": TWO, "workdir": str(self.project), "engine": "claude",
                                                       "conversation_id": "c1"})
        self.assertEqual(status, 200)
        cid = out["contract"]["id"]
        _, read = self.call("GET", "/conversations/c1/contract")
        self.assertEqual((read["contract"]["id"], read["shown"]), (cid, None))
        self.assertEqual(self.call("POST", f"/contracts/{cid}/cancel")[1]["contract"]["status"], "cancelled")
        status, _ = self.call("POST", "/contracts", {"criteria": [], "workdir": str(self.project), "engine": "claude"})
        self.assertEqual(status, 400)
        self.assertEqual(self.call("POST", "/contracts/nope/cancel")[0], 404)


if __name__ == "__main__":
    unittest.main()
