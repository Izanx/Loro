"""C-100: installing an MCP server of the registry: switched off, keys in their own file, given only to turns that may."""

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from asgi_client import request
from posix_only import posix_only

from loro_api import skill_discovery
from loro_api.config import ConfigManager
from loro_api.external_mcp import ExternalMcpError, ExternalMcpStore, plan
from loro_api.mcp_grants import McpGrants
from loro_api.server import create_app

NPM = {"name": "io.github.acme/weather-mcp", "version": "1.2.0", "description": "weather", "packages": [
    {"registryType": "npm", "identifier": "@acme/weather", "version": "1.2.0", "transport": {"type": "stdio"},
     "environmentVariables": [{"name": "WEATHER_KEY", "isRequired": True, "isSecret": True}, {"name": "UNITS"}]}]}
PYPI = {"name": "io.github.acme/notes", "version": "0.3.0", "packages": [
    {"registryType": "pypi", "identifier": "acme-notes", "version": "0.3.0", "transport": {"type": "stdio"}}]}
OCI = {"name": "io.github.acme/db", "version": "1", "packages": [
    {"registryType": "oci", "identifier": "ghcr.io/acme/db:1", "transport": {"type": "stdio"},
     "environmentVariables": [{"name": "DB_PASSWORD", "isRequired": True}]}]}
REMOTE = {"name": "ai.example/files", "version": "1", "remotes": [
    {"type": "streamable-http", "url": "https://x.example/mcp", "headers": [{"name": "Authorization", "isRequired": True}]}]}


class PlanTests(unittest.TestCase):
    def test_commands_per_kind(self) -> None:
        self.assertEqual((plan(NPM)["command"], plan(NPM)["args"]), ("npx", ["-y", "@acme/weather@1.2.0"]))
        self.assertEqual((plan(PYPI)["command"], plan(PYPI)["args"]), ("uvx", ["acme-notes==0.3.0"]))
        oci = plan(OCI)
        self.assertEqual((oci["command"], oci["args"]), ("docker", ["run", "-i", "--rm", "-e", "DB_PASSWORD", "ghcr.io/acme/db:1"]))

    def test_required_keys_are_listed(self) -> None:
        self.assertEqual(plan(NPM)["required"], ["WEATHER_KEY"])
        self.assertEqual(plan(NPM, 0)["env"], ["WEATHER_KEY", "UNITS"])

    def test_remote_needs_a_fixed_https_address(self) -> None:
        self.assertEqual(plan(REMOTE, remote_index=0)["url"], "https://x.example/mcp")
        bad = {**REMOTE, "remotes": [{"type": "sse", "url": "http://x.example/mcp"}]}
        with self.assertRaises(ExternalMcpError):
            plan(bad, remote_index=0)
        templated = {**REMOTE, "remotes": [{"type": "sse", "url": "https://{tenant}.example/mcp"}]}
        with self.assertRaises(ExternalMcpError):
            plan(templated, remote_index=0)

    def test_what_loro_cannot_ask_or_run_is_refused(self) -> None:
        with self.assertRaises(ExternalMcpError):
            plan({**PYPI, "packages": [{**PYPI["packages"][0], "packageArguments": [{"type": "positional", "isRequired": True}]}]})
        with self.assertRaises(ExternalMcpError):
            plan({**PYPI, "packages": [{**PYPI["packages"][0], "registryType": "nuget"}]})
        with self.assertRaises(ExternalMcpError):
            plan({**PYPI, "packages": [{**PYPI["packages"][0], "transport": {"type": "streamable-http"}}]})
        with self.assertRaises(ExternalMcpError):
            plan({**PYPI, "packages": [{**PYPI["packages"][0], "identifier": "--evil"}]})
        with self.assertRaises(ExternalMcpError):
            plan({**NPM, "packages": [{**NPM["packages"][0], "environmentVariables": [{"name": "A B"}]}]})

    def test_fixed_arguments_are_passed(self) -> None:
        package = {**PYPI["packages"][0], "packageArguments": [
            {"type": "positional", "value": "serve"}, {"type": "named", "name": "--port", "value": "9"}]}
        self.assertEqual(plan({**PYPI, "packages": [package]})["args"], ["acme-notes==0.3.0", "serve", "--port", "9"])


class StoreTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.project = (self.dir / "proj")
        self.project.mkdir()
        self.store = ExternalMcpStore(self.dir)

    def test_it_must_be_confirmed(self) -> None:
        with self.assertRaises(ExternalMcpError):
            self.store.install(NPM, {})

    @posix_only("0600 permission bits")
    def test_installed_switched_off_and_keys_apart(self) -> None:
        item = self.store.install(NPM, {"WEATHER_KEY": "sk-secret-123"}, confirmed=True)
        self.assertEqual(item["id"], "ext_weather_mcp")
        self.assertFalse(item["all"])
        self.assertEqual(item["projects"], [])
        self.assertEqual([k["set"] for k in item["keys"]], [True, False])
        self.assertNotIn("sk-secret-123", (self.dir / "external_mcp.json").read_text(encoding="utf-8"))
        self.assertIn("sk-secret-123", (self.dir / "external_mcp_secrets.json").read_text(encoding="utf-8"))
        self.assertNotIn("sk-secret-123", json.dumps(self.store.listing()))
        self.assertEqual(stat.S_IMODE(os.stat(self.dir / "external_mcp_secrets.json").st_mode), 0o600)
        self.assertEqual(self.store.for_workdir(str(self.project)), [])  # off: no turn gets it

    def test_switched_on_for_one_project_only(self) -> None:
        self.store.install(NPM, {"WEATHER_KEY": "k"}, confirmed=True)
        self.store.set_enabled("ext_weather_mcp", on=True, folder=str(self.project))
        got = self.store.for_workdir(str(self.project))
        self.assertEqual([s.id for s in got], ["ext_weather_mcp"])
        self.assertEqual(got[0].env, {"WEATHER_KEY": "k"})
        other = self.dir / "other"
        other.mkdir()
        self.assertEqual(self.store.for_workdir(str(other)), [])
        self.store.set_enabled("ext_weather_mcp", on=False, folder=str(self.project))
        self.assertEqual(self.store.for_workdir(str(self.project)), [])

    def test_everywhere(self) -> None:
        self.store.install(PYPI, {}, confirmed=True)
        self.store.set_enabled("ext_notes", on=True, everywhere=True)
        self.assertEqual(len(self.store.for_workdir(str(self.project))), 1)

    def test_a_server_missing_a_required_key_is_left_out(self) -> None:
        self.store.install(NPM, {}, confirmed=True)
        self.store.set_enabled("ext_weather_mcp", on=True, everywhere=True)
        self.assertEqual(self.store.for_workdir(str(self.project)), [])
        self.store.set_keys("ext_weather_mcp", {"WEATHER_KEY": "k"})
        self.assertEqual(len(self.store.for_workdir(str(self.project))), 1)

    def test_unknown_or_ugly_values_are_refused(self) -> None:
        with self.assertRaises(ExternalMcpError):
            self.store.install(NPM, {"OTHER": "x"}, confirmed=True)
        with self.assertRaises(ExternalMcpError):
            self.store.install(NPM, {"WEATHER_KEY": "a\nb"}, confirmed=True)

    def test_remove_deletes_the_keys_too(self) -> None:
        self.store.install(NPM, {"WEATHER_KEY": "sk-secret-123"}, confirmed=True)
        self.store.remove("ext_weather_mcp")
        self.assertEqual(self.store.listing(), [])
        self.assertNotIn("sk-secret-123", (self.dir / "external_mcp_secrets.json").read_text(encoding="utf-8"))


class GrantTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.project = self.dir / "proj"
        self.project.mkdir()
        self.store = ExternalMcpStore(self.dir)
        self.store.install(NPM, {"WEATHER_KEY": "sk-secret-123"}, confirmed=True)
        self.store.install(REMOTE, {"Authorization": "Bearer abc"}, remote_index=0, confirmed=True)
        for key in ("ext_weather_mcp", "ext_files"):
            self.store.set_enabled(key, on=True, everywhere=True)
        self.grants = McpGrants(self.dir / "mcp", self.store)

    def open(self, **kw):
        return self.grants.open(engine="claude", workdir=str(self.project), turn_id="t" * 12, api_url="http://x", **kw)

    def test_engines_get_the_servers_and_the_keys_stay_out_of_codex_arguments(self) -> None:
        grant = self.open()
        claude = json.loads(grant.claude_config_path.read_text(encoding="utf-8"))["mcpServers"]
        self.assertEqual(claude["ext_weather_mcp"]["env"], {"WEATHER_KEY": "sk-secret-123"})
        self.assertEqual(claude["ext_files"], {"type": "http", "url": "https://x.example/mcp", "headers": {"Authorization": "Bearer abc"}})
        opencode = json.loads(grant.opencode_config_path.read_text(encoding="utf-8"))["mcp"]
        self.assertEqual(opencode["ext_weather_mcp"]["command"], ["npx", "-y", "@acme/weather@1.2.0"])
        args = McpGrants.codex_arguments(grant)
        self.assertNotIn("sk-secret-123", " ".join(args))
        self.assertIn('mcp_servers.ext_weather_mcp.env_vars=["WEATHER_KEY"]', args)
        self.assertFalse(any("ext_files" in a for a in args))  # a remote with headers cannot go on a command line
        self.assertEqual(McpGrants.external_environment(grant), {"WEATHER_KEY": "sk-secret-123"})

    def test_the_servers_are_not_preapproved_when_the_owner_asked_to_be_asked_first(self) -> None:
        """SEC84-02: «ask me first» also covers the tools of the owner's other servers (they may write or send)."""
        grant = self.open()
        self.assertTrue(any("default_tools_approval_mode" in a for a in McpGrants.codex_arguments(grant)))
        grant.ask_first = True
        self.assertFalse(any("default_tools_approval_mode" in a for a in McpGrants.codex_arguments(grant)))

    def test_a_turn_with_read_tools_only_loads_none_of_them(self) -> None:
        grant = self.open(with_external=False)
        self.assertEqual(grant.external, [])

    def test_a_turn_that_only_reads_gets_none(self) -> None:
        grant = self.open(read_only=True)
        self.assertEqual(grant.external, [])
        self.assertEqual(list(json.loads(grant.claude_config_path.read_text(encoding="utf-8"))["mcpServers"]), ["loro"])


class RouteTests(unittest.TestCase):
    def setUp(self) -> None:
        data, project = tempfile.TemporaryDirectory(), tempfile.TemporaryDirectory()
        self.addCleanup(data.cleanup)
        self.addCleanup(project.cleanup)
        self.project = Path(project.name).resolve()
        self.cfg = ConfigManager(Path(data.name))
        self.cfg.update({"projects_dirs": [str(self.project)], "allow_remote_terminal": True})
        self.app = create_app(cfg_mgr=self.cfg)
        fetch = lambda url: json.dumps({"server": NPM, "_meta": {}})  # noqa: E731
        patch = mock.patch.object(skill_discovery, "default_fetch", fetch)
        patch.start()
        self.addCleanup(patch.stop)

    def call(self, method: str, url: str, body: dict | None = None):
        return request(self.app, method, url, token=self.cfg.config.api_token, body=body)

    def test_a_device_without_the_remote_terminal_cannot_install(self) -> None:
        self.cfg.update({"allow_remote_terminal": False})
        body = {"ref": NPM["name"], "confirmed": True}
        self.assertEqual(self.call("POST", "/knowledge/mcp/install", body)[0], 403)
        self.assertEqual(self.call("DELETE", "/knowledge/mcp/ext_weather_mcp")[0], 403)

    def test_install_enable_keys_and_remove(self) -> None:
        body = {"ref": NPM["name"], "values": {"WEATHER_KEY": "sk-1"}, "confirmed": False}
        self.assertEqual(self.call("POST", "/knowledge/mcp/install", body)[0], 400)
        status, item, _ = self.call("POST", "/knowledge/mcp/install", {**body, "confirmed": True})
        self.assertEqual((status, item["id"]), (200, "ext_weather_mcp"))
        status, data, _ = self.call("POST", "/knowledge/mcp/ext_weather_mcp/enable", {"on": True, "project": str(self.project)})
        self.assertEqual((status, data["items"][0]["projects"]), (200, [str(self.project)]))
        status, data, _ = self.call("GET", "/knowledge/mcp/installed")
        self.assertNotIn("sk-1", json.dumps(data))
        self.assertEqual(self.call("POST", "/knowledge/mcp/ext_weather_mcp/keys", {"values": {"UNITS": "metric"}})[0], 200)
        self.assertEqual(self.call("DELETE", "/knowledge/mcp/ext_weather_mcp")[1]["items"], [])
        self.assertEqual(self.call("POST", "/knowledge/mcp/nope/enable", {"on": True, "everywhere": True})[0], 400)


if __name__ == "__main__":
    unittest.main()
