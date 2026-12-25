"""Every engine's models are listed with the name the engine itself gives them."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from loro_api import model_names
from loro_api.adapters import claude_models
from loro_api.adapters.acp import AcpAgentAdapter, EngineManifest
from loro_api.adapters.acp_models import offer_of
from loro_api.adapters.base import AgentRunContext
from loro_api.adapters.claude import ClaudeAdapter
from loro_api.adapters.codex import CodexAdapter
from loro_api.adapters.opencode import _api_models, _model_items
from loro_api.config import ConfigManager, EngineSettings

CLAUDE = [
    {"value": "default", "resolvedModel": "claude-opus-5-5", "displayName": "Default (recommended)",
     "supportedEffortLevels": ["low", "high"]},
    {"value": "opus", "resolvedModel": "claude-opus-5-6", "displayName": "Opus 5.6",
     "supportedEffortLevels": ["low", "high", "nuevo"]},
    {"value": "claude-opus-5-5", "resolvedModel": "claude-opus-5-5", "displayName": "Opus 5.5"},
]
AGENT = '''
import json, sys
log = open(sys.argv[1], "a")
for line in sys.stdin:
    m = json.loads(line)
    log.write(json.dumps([m.get("method"), m.get("params")]) + "\\n"); log.flush()
    r = {}
    if m["method"] == "initialize": r = {"protocolVersion": 1, "agentCapabilities": {}}
    if m["method"] == "session/new":
        r = {"sessionId": "s1", "configOptions": [{"id": "model", "category": "model", "type": "select",
             "currentValue": "a", "options": [{"value": "a", "name": "Modelo A"}, {"value": "b", "name": "Modelo B"}]}]}
    if m["method"] == "session/prompt":
        print(json.dumps({"jsonrpc": "2.0", "method": "session/update", "params": {"update": {
            "sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "hola"}}}}))
        r = {"stopReason": "end_turn"}
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
'''


class Names(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def test_claude_lists_the_exact_model_with_its_name_and_keeps_the_alias_apart(self) -> None:
        found = claude_models.items(CLAUDE, ("low", "medium", "high"))
        self.assertEqual(found[0], {"id": "default", "name": "Default (recommended) · Opus 5.5"})
        self.assertEqual([m["id"] for m in found[1:]],
                         ["claude-opus-5-6", "claude-opus-5-6@low", "claude-opus-5-6@high", "claude-opus-5-5"])
        self.assertEqual(found[3], {"id": "claude-opus-5-6@high", "name": "Opus 5.6 (high)", "alias": "opus@high"})

    @unittest.skipIf(os.name == "nt", "a script as the program")
    def test_claude_is_asked_without_sending_any_message(self) -> None:
        program = self.root / "claude"
        program.write_text(f"#!{sys.executable}\nimport json,sys\nm = json.loads(sys.stdin.readline())\n"
                           "assert m['request'] == {'subtype': 'initialize'}\n"
                           f"print(json.dumps({{'type': 'control_response', 'response': {{'response': {{'models': {CLAUDE!r}}}}}}}))\n",
                           encoding="utf-8")
        program.chmod(0o700)
        self.assertEqual(asyncio.run(claude_models.catalog(str(program))), CLAUDE)

    def test_a_claude_that_does_not_answer_shows_its_short_names_without_inventing_a_version(self) -> None:
        cfg = ConfigManager(data_dir=self.root / "data").config
        with patch("loro_api.adapters.claude.resolve_claude_bin", return_value="/no/existe"):
            found = asyncio.run(ClaudeAdapter(self.root / "data").list_models(cfg))
        self.assertIn({"id": "opus", "name": "opus"}, found)

    def test_codex_says_which_model_its_default_is(self) -> None:
        async def catalog(*_: object) -> list[dict[str, object]]:
            return [{"model": "g1", "displayName": "GPT-1"}, {"model": "g2", "displayName": "GPT-2", "loroDefault": True}]
        cfg = ConfigManager(data_dir=self.root / "data").config
        with patch("loro_api.adapters.codex.resolve_codex_bin", return_value="/x"), \
                patch("loro_api.adapters.codex._model_catalog", catalog):
            found = asyncio.run(CodexAdapter(self.root / "data").list_models(cfg))
        self.assertTrue(found[0]["name"].endswith(" · GPT-2"))
        self.assertEqual([m["name"] for m in found[1:]], ["GPT-1", "GPT-2"])

    def test_opencode_uses_the_name_and_tells_two_providers_apart(self) -> None:
        text = ('uno/m1\n{"name": "Modelo Uno", "variants": {"high": {}}}\n'
                'dos/m1\n{"name": "Modelo Uno"}\ndos/m2\n{"name": "Modelo Dos"}\ntres/m3\n')
        self.assertEqual({m["id"]: m["name"] for m in _model_items(text)}, {
            "uno/m1": "uno · Modelo Uno", "uno/m1#high": "uno · Modelo Uno (High)", "dos/m1": "dos · Modelo Uno",
            "dos/m2": "Modelo Dos", "tres/m3": "tres/m3"})

    def test_opencode_2_gives_the_names_apart_from_the_ids(self) -> None:
        details = _api_models(json.dumps({"data": [{"id": "m/1", "providerID": "uno", "name": "Uno (free)",
                                                    "variants": [{"id": "high"}]}]}))
        self.assertEqual([(m["id"], m["name"]) for m in _model_items("uno/m/1\nuno/m/2\n", details)],
                         [("uno/m/1", "Uno (free)"), ("uno/m/1#high", "Uno (free) (High)"), ("uno/m/2", "uno/m/2")])
        self.assertEqual(list(_api_models('{"data": {"id": "x", "providerID": "p", "name": "X"}}')), ["p/x"])
        self.assertEqual(_api_models("<!doctype html>"), {})

    def test_an_acp_agent_may_use_groups_or_the_older_field(self) -> None:
        grouped = offer_of({"configOptions": [{"id": "x", "category": "model", "type": "select", "currentValue": "a",
                                               "options": [{"group": "g", "options": [{"value": "a", "name": "A"}]}]}]})
        self.assertEqual((grouped.option, grouped.models), ("x", [{"id": "a", "name": "A"}]))
        older = offer_of({"models": {"currentModelId": "b", "availableModels": [{"modelId": "b", "name": "B"}]}})
        self.assertTrue(older.listed()[0]["name"].endswith(" · B"))
        self.assertEqual(older.request("s", "b")["method"], "session/set_model")
        self.assertEqual(offer_of(None).listed(), [])

    def test_an_acp_agent_lists_its_models_and_works_with_the_chosen_one(self) -> None:
        script, log = self.root / "agente.py", self.root / "log"
        script.write_text(AGENT, encoding="utf-8")

        class Fake(AcpAgentAdapter):
            manifest = EngineManifest("falso", "Falso", default_bin=sys.executable, permissions=("ask", "auto"))

            def command(self, binary: str, prompt: str, model: str, mode: str) -> list[str]:
                return [binary, str(script), str(log)]

        adapter = Fake()
        adapter.data_dir = self.root / "data"
        cfg = ConfigManager(data_dir=self.root / "data").config
        cfg.engines["falso"] = EngineSettings(bin=sys.executable)
        cfg.default_workdir = str(self.root)

        def turn(model: str) -> list[dict[str, object]]:
            log.write_text("", encoding="utf-8")
            ctx = AgentRunContext(
                cfg=cfg, runtime={}, download_registry={}, load_state=lambda: {"workdir": str(self.root)},
                save_state=lambda _: None, add_recent_workdir=lambda *_: None, exec_lock=asyncio.Lock(),
                state_lock=asyncio.Lock())

            async def run() -> list[dict[str, object]]:
                return [e async for e in adapter.stream_prompt(ctx, "hola", model=model, workdir=str(self.root))]
            return asyncio.run(run())

        def asked() -> list[str]:
            return [json.loads(line)[0] for line in log.read_text(encoding="utf-8").splitlines()]

        self.assertEqual([m["name"] for m in asyncio.run(adapter.list_models(cfg))][1:], ["Modelo A", "Modelo B"])
        self.assertNotIn("session/prompt", asked())  # listing sends it nothing
        self.assertEqual(turn("b")[-1]["type"], "done")
        self.assertEqual(asked(), ["initialize", "session/new", "session/set_config_option", "session/prompt"])
        self.assertEqual(turn("default")[-1]["type"], "done")
        self.assertNotIn("session/set_config_option", asked())
        self.assertEqual(turn("retirado")[-1]["type"], "error")
        self.assertNotIn("session/prompt", asked())

    def test_the_names_seen_are_kept_and_an_alias_never_renames_the_past(self) -> None:
        path = self.root / "model-names.json"
        model_names.configure(path)
        self.addCleanup(model_names.configure, self.root / "none.json")
        model_names.remember(claude_models.items(CLAUDE, ("high",)))
        model_names.configure(path)
        self.assertEqual(model_names.name("claude-opus-5-6@high"), "Opus 5.6 (high)")
        self.assertEqual(model_names.name("opus"), "opus")
        self.assertEqual(model_names.known()["aliases"]["opus"], "claude-opus-5-6")
        self.assertNotIn("default", model_names.known()["names"])

    @unittest.skipUnless(shutil.which("osascript"), "needs a JavaScript engine (macOS)")
    def test_the_web_recognises_an_alias_and_splits_only_efforts(self) -> None:
        static = Path(__file__).parent.parent / "loro_api" / "web" / "static"
        page = (static / "chat" / "04-server-status.js").read_text(encoding="utf-8")
        group = page[page.index("    const LEVELS = "):page.index("    const holdsActive = ")]
        script = self.root / "names.js"
        script.write_text("var window = this;\n" + (static / "model-names.js").read_text(encoding="utf-8") + group + """
var list = [{id: 'default', name: 'Default (recommended) · Opus 5.5'},
  {id: 'claude-opus-5-6', name: 'Opus 5.6', alias: 'opus'},
  {id: 'claude-opus-5-6@high', name: 'Opus 5.6 (high)', alias: 'opus@high'}, {id: 'g@ultra', name: 'GPT (ultra)'},
  {id: 'o', name: 'Orchestrator (Neon)'}];
window.LoroModels.remember(list);
var M = window.LoroModels;
JSON.stringify([M.pinned(list, 'opus@high'), M.current('opus@high'), M.name('opus@high'), M.name('raro'), M.current(''),
  groupBaseModels(list).map(function (g) { return g.baseName; })]);""", encoding="utf-8")
        out = subprocess.run(["osascript", "-l", "JavaScript", str(script)], capture_output=True, text=True, timeout=60,
                             stdin=subprocess.DEVNULL, check=True).stdout
        self.assertEqual(json.loads(out), ["claude-opus-5-6@high", "Opus 5.6 (high)", "opus@high", "raro", "", [
            "Default (recommended) · Opus 5.5", "Opus 5.6", "GPT", "Orchestrator (Neon)"]])


if __name__ == "__main__":
    unittest.main()
