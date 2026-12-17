"""C-79: with the orchestrator open, the web Knowledge window asks for the orchestration's project, not the
folder of the direct session (which may be the copy of an old task that no longer exists); it never shows an
answer about another project, and its actions write to the project the server resolved."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

from web_page import chat_page_source

WEB = Path(__file__).resolve().parents[1] / "loro_api" / "web"
NODE = shutil.which("node") or next((p for p in ("/opt/homebrew/bin/node", "/usr/local/bin/node") if os.path.exists(p)), None)

RUNNER = r"""
const fs = require('fs');
const vm = require('vm');
const ctx = { window: {}, LoroI18n: { t: (s) => s }, LoroSafe: { esc: (s) => String(s) }, console };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), ctx);
const fn = ctx.window.LoroKnowledge[process.argv[2]];
console.log(JSON.stringify(JSON.parse(fs.readFileSync(0, 'utf8')).map((args) => fn(...args) ?? null)));
"""

PROJECT = "/Users/owner/AndroidStudioProjects/VoxNode"
DEAD = "/Users/owner/Library/Application Support/VoxNode/worktrees/867f-e496"


@unittest.skipUnless(NODE, "node is not installed")
class KnowledgeProjectForTests(unittest.TestCase):
    def call(self, name: str, *cases: list[object]) -> list[object]:
        out = subprocess.run([str(NODE), "-e", RUNNER, str(WEB / "static" / "knowledge.js"), name],
                             input=json.dumps(list(cases)), capture_output=True, text=True, check=True)
        return list(json.loads(out.stdout))

    def project_for(self, *cases: list[object]) -> list[object]:
        return self.call("projectFor", *cases)

    def test_an_answer_about_another_project_is_never_shown(self) -> None:
        # Opened before the orchestration's folder arrived: the answer for the old folder is not kept.
        self.assertEqual(self.call(
            "answerFate",
            [PROJECT, PROJECT, PROJECT],
            [DEAD, PROJECT, PROJECT],  # a load for the right folder is already on its way
            [DEAD, PROJECT, DEAD],  # nobody asked for the right folder yet
            ["", "", ""],
        ), ["show", "drop", "again", "show"])

    def test_the_actions_use_the_project_the_server_resolved(self) -> None:
        self.assertEqual(self.call(
            "writeProjectFor",
            [{"project": PROJECT}, DEAD],  # the dead folder was asked for; the default one is on screen
            [{"memories": []}, DEAD],  # a failed load says nothing: the asked one
            [None, DEAD],
            [None, ""],
        ), [PROJECT, DEAD, DEAD, ""])

    def test_a_new_orchestration_takes_its_folder_when_its_id_arrives(self) -> None:
        old = {"id": "o1", "workdir": "/old"}
        self.assertEqual(self.call(
            "workdirOnStart",
            ["o2", PROJECT, "/sent", old],  # the server says it
            ["o2", "", PROJECT, old],  # continued from another agent: the folder it was sent with
            ["o1", "", "/sent", old],  # already known for that id: kept
            ["o2", "", "", old],  # nothing known: unchanged
            ["o2", "", "~", None],
        ), [{"id": "o2", "workdir": PROJECT}, {"id": "o2", "workdir": PROJECT}, old, old, None])

    def test_the_orchestrator_asks_for_the_folder_of_its_orchestration(self) -> None:
        opened = {"id": "o1", "workdir": PROJECT}
        self.assertEqual(self.project_for(["orchestrator", "o1", DEAD, opened]), [PROJECT])

    def test_direct_engines_and_other_orchestrations_use_the_active_folder(self) -> None:
        opened = {"id": "o1", "workdir": PROJECT}
        self.assertEqual(self.project_for(
            ["claude", "o1", DEAD, opened],
            ["orchestrator", "o2", "/other", opened],
            ["orchestrator", None, "/other", opened],
            ["orchestrator", "o1", "/other", None],
            ["claude", None, "", None],
        ), [DEAD, "/other", "/other", "/other", ""])


class KnowledgeProjectSourceTests(unittest.TestCase):
    def test_opening_an_orchestration_remembers_its_folder(self) -> None:
        page = chat_page_source()
        self.assertIn("let openOrchestrationWorkdir = null;", page)
        self.assertIn("openOrchestrationWorkdir = { id: cid, workdir: data.orchestration.workdir };", page)

    def test_reloading_the_context_does_not_move_the_orchestrators_folder(self) -> None:
        page = chat_page_source()
        start = page.index("async function loadServerContext(")
        body = page[start:page.index("const SERVER_ICONS", start)]
        guard = "if (!(orchestrating && activeEngine === LoroOrch.ID && activeWorkdir)) {"
        self.assertIn(guard, body)
        self.assertLess(body.index("const orchestrating = LoroOrch.remembered();"), body.index(guard))
        self.assertLess(body.index(guard), body.index("activeWorkdir = st.session.workdir"))

    def test_the_knowledge_window_uses_the_orchestration_folder(self) -> None:
        source = (WEB / "static" / "knowledge.js").read_text(encoding="utf-8")
        self.assertIn("typeof openOrchestrationWorkdir === 'object' ? openOrchestrationWorkdir : null", source)

    def test_every_action_uses_the_resolved_project(self) -> None:
        source = (WEB / "static" / "knowledge.js").read_text(encoding="utf-8")
        # project() (what the chat has open) is only for asking: the load, the stale check and refresh.
        uses = [line.strip() for line in source.splitlines() if "project()" in line]
        self.assertEqual(len(uses), 5, uses)
        self.assertIn("const writeProject = () => writeProjectFor(data, project());", uses)
        for path in ("/knowledge/export", "/knowledge/skills/", "/knowledge/import", "/knowledge/memories'", "/knowledge/skill-proposals'"):
            self.assertIn(path, source)
        self.assertIn("query(writeProject())", source)
        self.assertIn("project: writeProject(), memories, skills", source)

    def test_the_window_reloads_when_the_orchestrations_folder_arrives(self) -> None:
        page = chat_page_source()
        opened = page.index("openOrchestrationWorkdir = { id: cid, workdir: data.orchestration.workdir };")
        self.assertLess(opened, page.index("window.LoroKnowledge?.refresh();", opened))
        orch = (WEB / "static" / "orchestrator.js").read_text(encoding="utf-8")
        start = orch.index("case 'orchestration':")
        case = orch[start:orch.index("return;", start)]
        self.assertIn("openOrchestrationWorkdir = LoroKnowledge.workdirOnStart(ev.orchestration_id, ev.workdir, sentWorkdir, openOrchestrationWorkdir);", case)
        self.assertIn("LoroKnowledge.refresh();", case)
        self.assertIn("sentWorkdir = extra.workdir || activeWorkdir || '';", orch)


if __name__ == "__main__":
    unittest.main()
