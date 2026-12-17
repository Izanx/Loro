"""C-100: searching and reading MCP servers of the registry; nothing is installed or run."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from asgi_client import request

from loro_api import mcp_discovery, skill_discovery
from loro_api.config import ConfigManager
from loro_api.server import create_app


def entry(name: str, **server: object) -> dict:
    return {"server": {"name": name, "description": f"about {name}", "version": "1.0.0", **server},
            "_meta": {"io.modelcontextprotocol.registry/official": {"status": "active"}}}


FILESYSTEM = entry(
    "io.github.acme/server-filesystem", repository={"url": "https://github.com/acme/servers.git", "source": "github"},
    packages=[{"registryType": "npm", "identifier": "@acme/server-filesystem", "version": "2.1.0", "runtimeHint": "npx",
               "transport": {"type": "stdio"},
               "environmentVariables": [{"name": "ROOT", "isRequired": True}, {"name": "API_TOKEN", "description": "key"}]}])
REMOTE = entry("ai.example/files-remote", remotes=[{"type": "streamable-http", "url": "https://x.example/mcp", "headers": [{"name": "Authorization"}]}])
BARE = entry("io.github.zed/my-files-notes")
RETIRED = {**entry("io.github.old/files"), "_meta": {"io.modelcontextprotocol.registry/official": {"status": "deleted"}}}
REPO = {"stargazers_count": 900, "forks_count": 5, "open_issues_count": 1, "license": {"spdx_id": "MIT"}, "created_at": "2025-01-01T00:00:00Z",
        "pushed_at": "2026-12-01T00:00:00Z", "archived": False, "fork": False, "owner": {"type": "Organization"}}


def fetcher(search: list[dict] | None = None, one: dict | None = None):
    calls: list[str] = []

    def fetch(url: str) -> str:
        calls.append(url)
        if url.startswith("https://api.github.com/repos/"):
            return json.dumps(REPO)
        if "/versions/latest" in url:
            return json.dumps(one or FILESYSTEM)
        return json.dumps({"servers": search or []})
    fetch.calls = calls  # type: ignore[attr-defined]
    return fetch


class McpSearchTest(unittest.TestCase):
    def test_exact_name_first_then_runnable_then_with_repository(self) -> None:
        result = mcp_discovery.search("files", fetcher([BARE, REMOTE, entry("io.github.q/files", packages=[{"registryType": "pypi", "identifier": "f"}])]))
        self.assertEqual([i["name"] for i in result["items"]], ["io.github.q/files", "ai.example/files-remote", "io.github.zed/my-files-notes"])

    def test_retired_and_repeated_entries_are_dropped(self) -> None:
        result = mcp_discovery.search("files", fetcher([RETIRED, REMOTE, REMOTE]))
        self.assertEqual([i["name"] for i in result["items"]], ["ai.example/files-remote"])

    def test_kinds_and_repo(self) -> None:
        item = mcp_discovery.search("filesystem", fetcher([FILESYSTEM, REMOTE]))["items"][0]
        self.assertEqual((item["kinds"], item["repo"]), (["npm"], "acme/servers"))

    def test_short_query_and_dead_registry(self) -> None:
        with self.assertRaises(skill_discovery.DiscoveryError):
            mcp_discovery.search("a", fetcher())

        def boom(url: str) -> str:
            raise OSError("down")
        with self.assertRaises(skill_discovery.DiscoveryError):
            mcp_discovery.search("files", boom)


class McpDetailTest(unittest.TestCase):
    def test_card_reads_command_secrets_and_repository_health(self) -> None:
        fetch = fetcher()
        card = mcp_discovery.detail({"ref": "io.github.acme/server-filesystem"}, fetch)
        package = card["analysis"]["packages"][0]
        self.assertEqual(package["command"], "npx -y @acme/server-filesystem@2.1.0")
        self.assertEqual([(v["name"], v["required"], v["secret"]) for v in package["env"]], [("ROOT", True, False), ("API_TOKEN", False, True)])
        self.assertTrue(card["analysis"]["runs_code"] and card["analysis"]["asks_secrets"])
        self.assertEqual(card["facts"]["stars"], 900)
        self.assertIn("https://api.github.com/repos/acme/servers", fetch.calls)
        self.assertEqual(card["repository_url"], "https://github.com/acme/servers")

    def test_remote_server_and_no_repository(self) -> None:
        card = mcp_discovery.detail({"ref": "ai.example/files-remote"}, fetcher(one=REMOTE))
        self.assertTrue(card["analysis"]["remote"] and card["analysis"]["asks_secrets"] and not card["analysis"]["runs_code"])
        self.assertEqual(card["facts"], {})

    def test_the_name_is_checked_and_the_answer_must_be_that_server(self) -> None:
        for bad in ("../etc/passwd", "no-slash", "a/b/../c", "https://evil.example/x/y"):
            with self.assertRaises(skill_discovery.DiscoveryError, msg=bad):
                mcp_discovery.detail({"ref": bad}, fetcher())
        with self.assertRaises(skill_discovery.DiscoveryError):
            mcp_discovery.detail({"ref": "io.github.other/thing"}, fetcher(one=FILESYSTEM))

    def test_github_failure_leaves_the_card_without_facts(self) -> None:
        def fetch(url: str) -> str:
            if "api.github.com" in url:
                raise OSError("rate limit")
            return json.dumps(FILESYSTEM)
        self.assertEqual(mcp_discovery.detail({"ref": "io.github.acme/server-filesystem"}, fetch)["facts"], {})


class McpRoutesTest(unittest.TestCase):
    def setUp(self) -> None:
        data = tempfile.TemporaryDirectory()
        self.addCleanup(data.cleanup)
        self.cfg = ConfigManager(Path(data.name))
        self.app = create_app(cfg_mgr=self.cfg)
        patch = mock.patch.object(skill_discovery, "default_fetch", fetcher([FILESYSTEM]))
        patch.start()
        self.addCleanup(patch.stop)

    def test_search_and_card_routes(self) -> None:
        token = self.cfg.config.api_token
        status, data, _ = request(self.app, "GET", "/knowledge/mcp/discover?q=filesystem", token=token)
        self.assertEqual((status, data["items"][0]["name"]), (200, "io.github.acme/server-filesystem"))
        status, data, _ = request(self.app, "POST", "/knowledge/mcp/detail", token=token, body={"ref": "io.github.acme/server-filesystem"})
        self.assertEqual((status, data["analysis"]["packages"][0]["type"]), (200, "npm"))
        status, _, _ = request(self.app, "POST", "/knowledge/mcp/detail", token=token, body={"ref": "../x"})
        self.assertEqual(status, 400)


if __name__ == "__main__":
    unittest.main()
