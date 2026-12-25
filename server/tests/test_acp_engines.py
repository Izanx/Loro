"""Block 12: ACP engines from the catalogue and local models through OpenCode."""

from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from loro_api import acp_engines, engine_manifests, local_models
from loro_api.acp_engines import AcpEngines
from loro_api.adapters.opencode import OpenCodeAdapter
from loro_api.adapters.registry import AdapterRegistry
from loro_api.config import ConfigManager


class Catalogue(unittest.TestCase):
    def test_no_agent_of_the_list_takes_a_built_in_engine(self) -> None:
        ids = [agent.id for agent in acp_engines.CATALOG]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse(set(ids) & {"agy", "codex", "claude", "opencode"})

    def test_it_says_what_is_installed_and_what_starts_it(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            store = AcpEngines(Path(folder))
            rows = {r["id"]: r for r in store.catalog(set(), binary=lambda name: "/bin/x" if name == "gemini" else None)}
            self.assertTrue(rows["gemini"]["installed"])
            self.assertFalse(rows["goose"]["installed"])
            self.assertEqual(rows["gemini"]["command"], "gemini --acp")
            self.assertEqual(rows["kiro"]["command"], "kiro-cli acp")

    def test_add_remember_and_remove(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            store = AcpEngines(Path(folder))
            adapter = store.add("goose")
            self.assertEqual(adapter.command("/usr/bin/goose", "hola", "", "auto"), ["/usr/bin/goose", "acp"])
            self.assertEqual(adapter.manifest.permissions[0], "ask")  # it asks before anything sensitive
            self.assertEqual(engine_manifests.NAMES.get("goose"), "goose")
            store.add("goose")  # twice: once in the list
            self.assertEqual(AcpEngines(Path(folder)).added(), ["goose"])
            self.assertTrue(store.remove("goose"))
            self.assertFalse(store.remove("goose"))
            self.assertNotIn("goose", engine_manifests.NAMES)
            self.assertEqual(store.added(), [])

    def test_only_ids_of_the_list(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            store = AcpEngines(Path(folder))
            for wrong in ("rm -rf /", "claude", "codex"):
                with self.assertRaises(ValueError):
                    store.add(wrong)
            (Path(folder) / "acp-engines.json").write_text('{"added": ["gemini", "made-up"]}')
            self.assertEqual(store.added(), ["gemini"])  # an id written by hand that is not in the list is ignored

    def test_an_id_a_connector_already_took_is_left_alone(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            store = AcpEngines(Path(folder))
            store.add("gemini")
            store.add("kilo")
            self.assertEqual([a.engine_id for a in store.adapters({"gemini"})], ["kilo"])
            store.remove("gemini")
            store.remove("kilo")

    def test_the_environment_of_an_agent_goes_with_it(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            adapter = AcpEngines(Path(folder)).add("auggie")
            self.assertEqual(adapter.extra_environment(True), {"AUGMENT_DISABLE_AUTO_UPDATE": "1"})
            self.assertEqual(adapter.data_dir, Path(folder))
            AcpEngines(Path(folder)).remove("auggie")

    def test_the_registry_never_drops_a_built_in_engine(self) -> None:
        registry = AdapterRegistry()
        registry.unregister_adapter("claude")
        self.assertEqual(registry.get_adapter("claude").engine_id, "claude")


class SettingsOfAnAddedEngine(unittest.TestCase):
    def test_an_engine_added_while_running_gets_settings_that_survive_a_restart(self) -> None:
        from loro_api.config import ConfigManager

        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            store = AcpEngines(data)
            store.add("qwen-code")
            try:
                mgr = ConfigManager(data)
                self.assertEqual(mgr.config.engine("qwen-code").bin, "")
                mgr.update({"engines": {"qwen-code": {"bin": "/opt/qwen"}}})
                self.assertEqual(ConfigManager(data).config.engine("qwen-code").bin, "/opt/qwen")
            finally:
                store.remove("qwen-code")


class LocalModels(unittest.TestCase):
    CONFIG = """{
      // OpenCode with a model on this computer
      "provider": {
        "casa": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "http://localhost:11434/v1"}, },
        "remoto": {"options": {"baseURL": "https://api.example.com/v1"}},
        "url": {"options": {"baseURL": "http://127.0.0.1:1234/v1 // not a comment"}},
      },
      /* trailing commas too */
    }"""

    def test_jsonc_with_comments_and_trailing_commas(self) -> None:
        data = local_models.parse_jsonc(self.CONFIG)
        self.assertEqual(data["provider"]["url"]["options"]["baseURL"], "http://127.0.0.1:1234/v1 // not a comment")

    def test_providers_pointed_at_this_computer(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "opencode.jsonc"
            path.write_text(self.CONFIG)
            (Path(folder) / "broken.json").write_text("{ not json")
            found = local_models.configured_local([path, Path(folder) / "broken.json", Path(folder) / "missing.json"])
            self.assertEqual(found, {"casa", "url"})

    def test_which_models_are_local(self) -> None:
        self.assertTrue(local_models.is_local("ollama/qwen3:8b"))
        self.assertTrue(local_models.is_local("lmstudio/gemma-3"))
        self.assertTrue(local_models.is_local("casa/llama", {"casa"}))
        self.assertFalse(local_models.is_local("openrouter/ollama-like"))
        self.assertFalse(local_models.is_local("default"))
        marked = local_models.mark([{"id": "ollama/x", "name": "x"}, {"id": "groq/y", "name": "y"}], set())
        self.assertEqual([m.get("local", False) for m in marked], [True, False])



class LocalModelsOfAProject(unittest.TestCase):
    """Review 1.0: a project's own `opencode.json` may add a local provider; the default folder does not know it."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root / "config").mkdir()
        self.default, self.project = self.root / "default", self.root / "project"
        self.default.mkdir()
        self.project.mkdir()
        (self.project / "opencode.json").write_text(
            '{"provider": {"casa": {"options": {"baseURL": "http://localhost:11434/v1"}}}}', encoding="utf-8")
        env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.root / "config")})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("OPENCODE_CONFIG", None)
        seen = mock.patch.object(local_models, "_seen_local", set())
        seen.start()
        self.addCleanup(seen.stop)

    def test_a_provider_of_a_project_stays_local_for_the_quota_checks(self) -> None:
        self.assertNotIn("casa", local_models.local_providers(self.default))
        self.assertIn("casa", local_models.local_providers(self.project))
        self.assertIn("casa", local_models.local_providers(self.default), "remembered once seen")

    def test_the_models_are_listed_in_the_project_that_asks(self) -> None:
        from fakes import python_program

        ran_in = self.root / "cwd.txt"
        binary = python_program(self.root, "opencode", (
            "import os, sys\n"
            f"open({str(ran_in)!r}, 'w').write(os.getcwd())\n"
            "print('casa/llama3' if os.path.exists('opencode.json') else 'openai/gpt-5')\n"))
        cfg = ConfigManager(self.root / "data")
        cfg.config.engine("opencode").bin = str(binary)
        cfg.config.default_workdir = str(self.default)
        models = asyncio.run(OpenCodeAdapter(self.root / "data").list_models(cfg.config, workdir=str(self.project)))
        self.assertEqual(Path(ran_in.read_text()).resolve(), self.project)
        self.assertEqual([m for m in models if m["id"] == "casa/llama3"][0].get("local"), True)


if __name__ == "__main__":
    unittest.main()
