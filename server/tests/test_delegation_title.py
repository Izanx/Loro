"""ORQ-VISTA-2: task titles (given or deduced) and the runs of the Worktree tab."""

import unittest
from datetime import timedelta

from test_orchestration_live import ORCH, PROFILE, T0, history, message

from loro_api.delegation_title import deduce, title_of
from loro_api.orchestration_live import build_live
from loro_api.orchestrator.markers import extract_delegation_request
from loro_api.orchestrator.models import Delegation
from loro_api.orchestrator.parallel import chain_fields

TEMPLATE = """Proyecto Loro (/Users/x/Loro), rama sprint/07-correccion (compruébala antes de cada commit).
Lee antes .agents/skills/loro-workflow/SKILL.md y .agents/skills/loro-engineering/SKILL.md.

{}

Comprobación: make test"""


class DeduceTests(unittest.TestCase):
    def test_skips_the_template_lines_and_puts_the_code_first(self) -> None:
        text = TEMPLATE.format("Arregla los estados que no se refrescan (C-56) en la lista.")
        self.assertEqual(deduce(text), "Arregla los estados que no se refrescan (C-56) en la lista.")

    def test_code_found_elsewhere_goes_in_front(self) -> None:
        text = TEMPLATE.format("Los chips de estado no cambian solos.\nEs la tarea REV-101 del sprint.")
        self.assertEqual(deduce(text), "REV-101 · Los chips de estado no cambian solos.")

    def test_other_codes(self) -> None:
        self.assertTrue(deduce("Trabaja en la carpeta actual.\nORQ-VISTA-2: pestaña Worktree").startswith(
            "ORQ-VISTA-2"))
        self.assertEqual(deduce("Rama main\nHaz los tests de Tarea 74"), "Haz los tests de Tarea 74")
        self.assertEqual(deduce("/Users/x/p/README.md\nCAP-13 mira el tablón"), "CAP-13 mira el tablón")

    def test_without_template_or_code_it_is_the_first_line(self) -> None:
        self.assertEqual(deduce("**Fix the login**\nmore"), "Fix the login")
        self.assertEqual(deduce(""), "")

    def test_only_template_lines_keeps_the_first(self) -> None:
        self.assertEqual(deduce("Proyecto Loro, rama x"), "Proyecto Loro, rama x")

    def test_long_titles_are_clipped(self) -> None:
        title = deduce("x" * 200)
        self.assertEqual(len(title), 80)
        self.assertTrue(title.endswith("…"))

    def test_given_title_wins(self) -> None:
        self.assertEqual(title_of(TEMPLATE.format("Anything"), "  C-56 · estados  "), "C-56 · estados")
        self.assertEqual(title_of("Fix it", ""), "Fix it")

    def test_given_title_keeps_the_code_the_instruction_opens_with(self) -> None:
        text = TEMPLATE.format("C-91, ronda de correcciones.\nArregla lo de la barra.")
        self.assertEqual(title_of(text, "Correcciones de la barra"), "C-91 · Correcciones de la barra")
        # C-910 is another task: the code of the instruction is still put in front; a long title keeps it visible.
        self.assertEqual(title_of(text, "Sobre la C-910 y mas"), "C-91 · Sobre la C-910 y mas")
        long_title = "x" * 79 + " C-91"
        self.assertTrue(title_of(text, long_title).startswith("C-91 · "))
        self.assertEqual(title_of(text, "C-91 · Barra"), "C-91 · Barra")
        self.assertEqual(title_of(text, "Barra de C-91"), "Barra de C-91")
        # A code that is only mentioned further on is not added.
        mention = TEMPLATE.format("Arregla la barra (ver C-91).")
        self.assertEqual(title_of(mention, "Barra"), "Barra")
        self.assertEqual(len(title_of(text, "x" * 200)), 80)


class DelegateTitleTests(unittest.TestCase):
    def test_mcp_title_is_kept_and_clipped_never_rejected(self) -> None:
        self.assertEqual(Delegation.from_dict({"instruction": "x", "title": "C-56 · estados"}).title, "C-56 · estados")
        long = Delegation.from_dict({"instruction": "x", "title": "y" * 200})
        self.assertEqual(len(long.title), 80)
        self.assertEqual(Delegation.from_dict({"instruction": "x"}).title, "")

    def test_text_block_reads_the_titulo_line(self) -> None:
        response = ("Delego.\n[[LORO:delegate turn=abcdef12]]\nÁrea: interfaz\nTítulo: C-56 · estados que no se refrescan\n"
                    "Dificultad: baja\nHaz el arreglo\n[[/LORO]]")
        _, request = extract_delegation_request(response, "abcdef12")
        assert request is not None
        self.assertEqual(request.title, "C-56 · estados que no se refrescan")
        self.assertEqual(request.instruction, "Haz el arreglo")
        self.assertEqual(request.area, "interfaz")
        _, plain = extract_delegation_request("[[LORO:delegate turn=abcdef12]]\nTitulo: sin tilde\nHaz\n[[/LORO]]", "abcdef12")
        assert plain is not None
        self.assertEqual(plain.title, "sin tilde")

    def test_the_title_reaches_the_delegation_message(self) -> None:
        request = Delegation.from_dict({"instruction": "x", "title": "C-1 · t"})
        self.assertEqual(chain_fields(request)["title"], "C-1 · t")
        self.assertNotIn("title", chain_fields(request, report=True))
        self.assertNotIn("title", chain_fields(Delegation.from_dict({"instruction": "x"})))


class LiveTitleAndRunsTests(unittest.TestCase):
    def two_runs(self) -> list[dict]:
        return history() + [
            message(9, "report", "Done", 7, delegation_id="d3", executor_id="codex-1", engine="codex", status="done"),
            message(10, "report", "Done", 7.5, delegation_id="d2", executor_id="claude-1", status="done"),
            message(11, "user", "Ahora la pestaña Worktree\ncon más detalle", 30),
            message(12, "delegation", TEMPLATE.format("Renombra la pestaña (ORQ-VISTA-2)"), 31, delegation_id="d4",
                    executor_id="claude-1", engine="claude"),
            message(13, "delegation", "Docs", 31, delegation_id="d5", executor_id="codex-1", engine="codex",
                    title="C-60 · docs del cambio"),
        ]

    def test_titles_given_or_deduced(self) -> None:
        live = build_live(ORCH, PROFILE, self.two_runs(), background=1, now=T0 + timedelta(minutes=40))
        titles = {t["id"]: t["title"] for t in live["tasks"]}
        self.assertEqual(titles["d4"], "Renombra la pestaña (ORQ-VISTA-2)")
        self.assertEqual(titles["d5"], "C-60 · docs del cambio")

    def test_runs_one_per_request_with_the_running_one(self) -> None:
        live = build_live(ORCH, PROFILE, self.two_runs(), background=1, now=T0 + timedelta(minutes=40))
        first, second = live["runs"]
        self.assertEqual((first["id"], second["id"]), (1, 2))
        self.assertEqual(first["title"], "Arregla el login")
        self.assertEqual(second["title"], "Ahora la pestaña Worktree")
        self.assertEqual(first["tasks"], ["d1", "d2", "d3"])
        self.assertEqual(second["tasks"], ["d4", "d5"])
        self.assertEqual(first["state"], "done")
        self.assertEqual(first["ended_at"], (T0 + timedelta(minutes=7.5)).isoformat(timespec="seconds"))
        self.assertEqual(second["state"], "running")
        self.assertIsNone(second["ended_at"])
        self.assertEqual(second["participants"], ["principal", "claude-1", "codex-1"])
        self.assertEqual(live["current_runs"], [2])
        self.assertIn("tokens", first["cost"])
        self.assertNotIn("tasks", first["cost"])
        runs_of = {m["seq"]: m["run"] for m in live["messages"] if m["seq"]}
        self.assertEqual((runs_of[1], runs_of[9], runs_of[11], runs_of[13]), (1, 1, 2, 2))

    def test_a_late_background_report_belongs_to_its_run(self) -> None:
        messages = [
            message(1, "user", "Primera", 0),
            message(2, "delegation", "Long job", 1, delegation_id="b1", executor_id="codex-1", engine="codex"),
            message(3, "user", "Segunda", 5),
            message(4, "report", "Done", 20, delegation_id="b1", executor_id="codex-1", status="done_with_problems"),
        ]
        live = build_live(ORCH, PROFILE, messages, now=T0 + timedelta(minutes=30))
        first, second = live["runs"]
        self.assertEqual(first["state"], "done_with_problems")
        self.assertEqual(first["ended_at"], (T0 + timedelta(minutes=20)).isoformat(timespec="seconds"))
        self.assertEqual(second["state"], "done")
        self.assertEqual(second["tasks"], [])
        self.assertEqual([m["run"] for m in live["messages"] if m["seq"] == 4], [1])
        self.assertEqual(live["current_runs"], [])

    def test_no_request_no_runs(self) -> None:
        live = build_live(ORCH, PROFILE, [], now=T0)
        self.assertEqual((live["runs"], live["current_runs"]), ([], []))

    def test_a_turn_of_the_principal_runs_its_request(self) -> None:
        live = build_live(ORCH, PROFILE, [message(1, "user", "Hola", 0)], running=True, now=T0)
        self.assertEqual(live["runs"][0]["state"], "running")
        self.assertEqual(live["current_runs"], [1])


if __name__ == "__main__":
    unittest.main()
