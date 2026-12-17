"""Find MCP servers made by others (C-100): search the official MCP registry and show a card with what the server
would do on this computer. Nothing is installed or run here.

Source (checked 2026-12-13): `registry.modelcontextprotocol.io/v0/servers` (public, no key; its answers come in name
order, so Loro ranks them: an exact name first, then the ones that say how to run them). A card adds the health of the
GitHub repository (stars, licence, last update, archived) through the same code as the skills of C-99, and a reading of the
entry itself: runs code (npx, uvx, a container) or is a remote service, which variables it asks for and which are secret.
Every network call goes through `fetch`, so tests run on saved answers.
"""

from __future__ import annotations

import json
import re
import urllib.parse
from typing import Any

from . import i18n
from .skill_discovery import DiscoveryError, Fetch, default_fetch, repo_facts

REGISTRY = "https://registry.modelcontextprotocol.io/v0/servers"
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9_.-]+$")
_GITHUB = re.compile(r"^https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?(?:/.*)?$")
RUNNERS = {"npm": "npx", "pypi": "uvx", "nuget": "dnx", "oci": "docker", "mcpb": ""}


def _repo(server: dict[str, Any]) -> tuple[str, str]:
    match = _GITHUB.match(str((server.get("repository") or {}).get("url") or ""))
    return (match.group(1), match.group(2)) if match else ("", "")


def _item(entry: dict[str, Any]) -> dict[str, Any]:
    server = entry.get("server") or {}
    owner, repo = _repo(server)
    kinds = sorted({str(p.get("registryType") or "") for p in server.get("packages") or []} - {""})
    if server.get("remotes"):
        kinds.append("remote")
    return {
        "source": "registry", "ref": str(server.get("name") or ""), "name": str(server.get("name") or ""),
        "title": str(server.get("title") or ""), "description": str(server.get("description") or ""),
        "version": str(server.get("version") or ""), "url": str(server.get("websiteUrl") or ""),
        "repo": f"{owner}/{repo}" if owner else "", "kinds": kinds,
    }


def _rank(item: dict[str, Any], query: str) -> tuple[int, int, int]:
    """Lower is better: the name says it, then it can be run, then it has a repository to look at."""
    low = query.lower()
    short = item["name"].split("/")[-1].lower()
    name_hit = 0 if short == low else 1 if low in short else 2 if low in item["name"].lower() else 3
    return name_hit, 0 if item["kinds"] else 1, 0 if item["repo"] else 1


def search(query: str, fetch: Fetch = default_fetch) -> dict[str, Any]:
    query = (query or "").strip()
    if len(query) < 2:
        raise DiscoveryError(i18n.t("Write at least two letters to search."))
    url = REGISTRY + "?" + urllib.parse.urlencode({"search": query, "limit": 60, "version": "latest"})
    try:
        data = json.loads(fetch(url))
    except Exception as exc:  # noqa: BLE001 - the registry is down or answered something else
        raise DiscoveryError(i18n.t("The MCP registry did not answer. Try again later.")) from exc
    seen: set[str] = set()
    items = []
    for entry in data.get("servers", []):
        meta = (entry.get("_meta") or {}).get("io.modelcontextprotocol.registry/official") or {}
        item = _item(entry)
        if not item["name"] or item["name"] in seen or meta.get("status", "active") != "active":
            continue
        seen.add(item["name"])
        items.append(item)
    items.sort(key=lambda item: _rank(item, query))
    return {"items": items[:30], "failed": [], "sources": ["registry"]}


def _secret_like(name: str) -> bool:
    return bool(re.search(r"KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL", name, re.I))


def _command(package: dict[str, Any]) -> str:
    """The command a person would type to run the package, only to be read: Loro never runs it."""
    kind = str(package.get("registryType") or "")
    ident, version = str(package.get("identifier") or ""), str(package.get("version") or "")
    runner = str(package.get("runtimeHint") or RUNNERS.get(kind, ""))
    if kind == "npm":
        return f"{runner or 'npx'} -y {ident}{'@' + version if version else ''}" if ident else ""
    if kind == "pypi":
        return f"{runner or 'uvx'} {ident}=={version}" if ident and version else f"{runner or 'uvx'} {ident}".strip()
    if kind == "oci":
        return f"docker run -i --rm {ident}"
    return f"{runner} {ident}".strip()


def analyze(server: dict[str, Any]) -> dict[str, Any]:
    packages = []
    secrets = False
    for package in server.get("packages") or []:
        env = [{"name": str(v.get("name") or ""), "description": str(v.get("description") or ""),
                "required": bool(v.get("isRequired")), "secret": bool(v.get("isSecret")) or _secret_like(str(v.get("name") or ""))}
               for v in package.get("environmentVariables") or []]
        secrets = secrets or any(v["secret"] for v in env)
        packages.append({"type": str(package.get("registryType") or ""), "identifier": str(package.get("identifier") or ""),
                         "version": str(package.get("version") or ""), "command": _command(package),
                         "transport": str((package.get("transport") or {}).get("type") or "stdio"), "env": env})
    remotes = [{"type": str(r.get("type") or ""), "url": str(r.get("url") or ""),
                "headers": [str(h.get("name") or "") for h in r.get("headers") or []]} for r in server.get("remotes") or []]
    return {
        "runs_code": bool(packages),
        "remote": bool(remotes), "asks_secrets": secrets or any(r["headers"] for r in remotes),
        "packages": packages, "remotes": remotes,
        "repository": bool(_repo(server)[0]),
    }


def fetch_server(name: str, fetch: Fetch = default_fetch) -> dict[str, Any]:
    """The registry entry of `name`, read from the registry (never from what a client sent)."""
    if not _NAME.match(name) or ".." in name:
        raise DiscoveryError(i18n.t("That is not the name of an MCP server in the registry."))
    url = f"{REGISTRY}/{urllib.parse.quote(name, safe='')}/versions/latest"
    try:
        entry = json.loads(fetch(url))
    except Exception as exc:  # noqa: BLE001
        raise DiscoveryError(i18n.t("The MCP registry did not answer. Try again later.")) from exc
    server = entry.get("server") or {}
    if str(server.get("name") or "") != name:
        raise DiscoveryError(i18n.t("That is not the name of an MCP server in the registry."))
    return dict(entry)


def detail(candidate: dict[str, Any], fetch: Fetch = default_fetch) -> dict[str, Any]:
    """The whole registry entry, read again from the registry by name (never from what the client sent), its analysis and
    the health of its GitHub repository."""
    entry = fetch_server(str(candidate.get("ref") or candidate.get("name") or ""), fetch)
    server = entry.get("server") or {}
    owner, repo = _repo(server)
    try:
        facts = repo_facts(owner, repo, fetch) if owner else {}
    except Exception:  # noqa: BLE001 - GitHub's limit or a private repository: the card opens without those data
        facts = {}
    return {"item": _item(entry), "analysis": analyze(server), "facts": facts, "repository_url": f"https://github.com/{owner}/{repo}" if owner else ""}
