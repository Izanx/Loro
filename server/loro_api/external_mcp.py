"""MCP servers made by others, installed in Loro (C-100).

What Loro keeps for each one: the card (name, version, where it came from), the command to start it and the NAMES of
the variables it asks for. The values of the keys live in a second file, `external_mcp_secrets.json` (0600), and
never in the card, in a log or in an answer to a client. A server is installed **switched off**: the owner turns it on
for one project or for all of them. Only then does a turn of Claude, Codex or OpenCode get it, next to Loro's own tools.

A turn that only reads (plan mode) gets none of them: Loro cannot tell which of their tools write. Antigravity has no MCP
in the mode Loro uses, so it gets none either.
"""

from __future__ import annotations

import os
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import i18n
from .json_store import read_store

CARDS_FILE = "external_mcp.json"
SECRETS_FILE = "external_mcp_secrets.json"
_SLUG = re.compile(r"[^a-z0-9]+")
_ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
MAX_VALUE = 4096


def normalize_folder(folder: str) -> str:
    """The folder as the store keeps it: absolute, resolved, no trailing slash. Empty when none was given."""
    return str(Path(folder).expanduser().resolve()) if folder else ""


class ExternalMcpError(ValueError):
    """The server cannot be installed or changed; the message is for the owner."""


@dataclass
class Resolved:
    """A server ready to be given to an engine: with its keys read from the secrets file."""
    id: str
    kind: str  # "stdio" or "remote"
    command: str = ""
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    url: str = ""
    headers: dict[str, str] = field(default_factory=dict)


def server_id(name: str) -> str:
    """`io.github.acme/weather-mcp` -> `ext_weather_mcp`: a prefix Loro's own tools never have, letters and digits only."""
    short = _SLUG.sub("_", name.split("/")[-1].lower()).strip("_")
    return "ext_" + (short or "server")[:40]


def _arguments(package: dict[str, Any], key: str) -> list[str]:
    """The fixed arguments a registry entry lists (`runtimeArguments` / `packageArguments`). One that is required and
    has no value is something Loro cannot ask for yet: the server is not installed."""
    out: list[str] = []
    for arg in package.get(key) or []:
        value = arg.get("value")
        if value is None:
            value = arg.get("default")
        if value is None:
            if arg.get("isRequired"):
                raise ExternalMcpError(i18n.t("This server needs an argument Loro cannot ask for yet. Install it by hand."))
            continue
        if arg.get("type") == "named":
            out.extend([str(arg.get("name") or ""), str(value)])
        else:
            out.append(str(value))
    return out


def plan(server: dict[str, Any], package_index: int = 0, remote_index: int | None = None) -> dict[str, Any]:
    """What running `server` (a registry entry) means: the command and arguments, or the remote address, and the names of
    the variables or headers to fill in. Nothing is run."""
    name = str(server.get("name") or "")
    packages, remotes = server.get("packages") or [], server.get("remotes") or []
    base = {"name": name, "title": str(server.get("title") or ""), "version": str(server.get("version") or ""),
            "description": str(server.get("description") or "")}
    if remote_index is not None:
        if not 0 <= remote_index < len(remotes):
            raise ExternalMcpError(i18n.t("That server does not have that way to run it."))
        remote = remotes[remote_index]
        url = str(remote.get("url") or "")
        if not url.startswith("https://") or "{" in url:
            raise ExternalMcpError(i18n.t("Only remote servers with a fixed https address can be installed."))
        headers = [str(h.get("name") or "") for h in remote.get("headers") or [] if h.get("name")]
        needed = [str(h.get("name") or "") for h in remote.get("headers") or [] if h.get("name") and h.get("isRequired")]
        return {**base, "kind": "remote", "url": url, "headers": headers, "env": [], "required": needed, "command": "", "args": []}
    if not 0 <= package_index < len(packages):
        raise ExternalMcpError(i18n.t("That server does not have that way to run it."))
    package = packages[package_index]
    kind, ident, version = (str(package.get(k) or "") for k in ("registryType", "identifier", "version"))
    transport = str((package.get("transport") or {}).get("type") or "stdio")
    if transport != "stdio":
        raise ExternalMcpError(i18n.t("Only servers that talk through standard input can be installed."))
    if not ident or ident.startswith("-"):
        raise ExternalMcpError(i18n.t("That server does not have that way to run it."))
    env = [str(v.get("name") or "") for v in package.get("environmentVariables") or []]
    required = [str(v.get("name") or "") for v in package.get("environmentVariables") or [] if v.get("isRequired")]
    if any(not _ENV_NAME.match(n) for n in env):
        raise ExternalMcpError(i18n.t("That server asks for a variable with a strange name."))
    runtime, program = _arguments(package, "runtimeArguments"), _arguments(package, "packageArguments")
    if kind == "npm":
        command, args = "npx", ["-y", *runtime, f"{ident}@{version}" if version else ident, *program]
    elif kind == "pypi":
        command, args = "uvx", [*runtime, f"{ident}=={version}" if version else ident, *program]
    elif kind == "oci":
        command = "docker"
        args = ["run", "-i", "--rm", *[x for n in env for x in ("-e", n)], *runtime, ident, *program]
    else:
        raise ExternalMcpError(i18n.t("Loro cannot install this kind of package. Install it by hand."))
    return {**base, "kind": "stdio", "url": "", "headers": [], "env": env, "required": required, "command": command, "args": args}


class ExternalMcpStore:
    """The installed servers and their keys, on disk. Reads are cheap (a small file); writes are serialised."""

    def __init__(self, directory: Path) -> None:
        self.cards_path = directory / CARDS_FILE
        self.secrets_path = directory / SECRETS_FILE
        self._lock = threading.Lock()

    # -- reading and writing the two files --------------------------------------------------------------
    def _cards(self) -> dict[str, dict[str, Any]]:
        data = read_store(self.cards_path)
        return data if isinstance(data, dict) else {}

    def _secrets(self) -> dict[str, dict[str, str]]:
        data = read_store(self.secrets_path)
        return data if isinstance(data, dict) else {}

    @staticmethod
    def _write_private(path: Path, data: Any) -> None:
        import json
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, path)

    # -- what the clients see ---------------------------------------------------------------------------
    def listing(self) -> list[dict[str, Any]]:
        """Every installed server, with which keys are filled in (never their values)."""
        secrets = self._secrets()
        out = []
        for key, card in sorted(self._cards().items()):
            have = secrets.get(key, {})
            out.append({
                "id": key, "name": card.get("name", ""), "title": card.get("title", ""), "version": card.get("version", ""),
                "kind": card.get("kind", "stdio"), "command": " ".join([card.get("command", ""), *card.get("args", [])]).strip(),
                "url": card.get("url", ""), "source": card.get("source", ""), "installed_at": card.get("installed_at", 0),
                "keys": [{"name": n, "set": bool(have.get(n)), "required": n in card.get("required", [])}
                         for n in [*card.get("env", []), *card.get("headers", [])]],
                "all": bool(card.get("all")), "projects": list(card.get("projects", [])),
            })
        return out

    # -- changes ----------------------------------------------------------------------------------------
    def install(self, server: dict[str, Any], values: dict[str, str], *, package_index: int = 0,
                remote_index: int | None = None, confirmed: bool = False, source: str = "registry") -> dict[str, Any]:
        """Register a registry entry, switched off. `confirmed` is the owner saying «it runs code on my computer»."""
        if not confirmed:
            raise ExternalMcpError(i18n.t("Confirm first: this server runs code on your computer."))
        spec = plan(server, package_index, remote_index)
        wanted = [*spec["env"], *spec["headers"]]
        clean: dict[str, str] = {}
        for name, value in (values or {}).items():
            if name not in wanted:
                raise ExternalMcpError(i18n.t("That server does not ask for «{}».", name))
            if len(str(value)) > MAX_VALUE or "\n" in str(value) or "\x00" in str(value):
                raise ExternalMcpError(i18n.t("The value of «{}» is not valid.", name))
            if str(value).strip():
                clean[name] = str(value).strip()
        key = server_id(spec["name"])
        with self._lock:
            cards, secrets = self._cards(), self._secrets()
            if key in cards and cards[key].get("name") != spec["name"]:
                key = f"{key}_{int(time.time()) % 10000}"
            old = cards.get(key, {})
            cards[key] = {
                "name": spec["name"], "title": spec["title"], "version": spec["version"], "kind": spec["kind"],
                "command": spec["command"], "args": spec["args"], "url": spec["url"], "env": spec["env"],
                "headers": spec["headers"], "required": spec["required"], "source": f"{source}:{spec['name']}", "installed_at": int(time.time()),
                # a reinstall keeps where it was switched on
                "all": bool(old.get("all")), "projects": list(old.get("projects", [])),
            }
            secrets[key] = {**secrets.get(key, {}), **clean}
            self._write_private(self.cards_path, cards)
            self._write_private(self.secrets_path, secrets)
        return next(item for item in self.listing() if item["id"] == key)

    def set_keys(self, key: str, values: dict[str, str]) -> None:
        with self._lock:
            cards, secrets = self._cards(), self._secrets()
            card = cards.get(key)
            if card is None:
                raise ExternalMcpError(i18n.t("That server is not installed."))
            wanted = [*card.get("env", []), *card.get("headers", [])]
            kept = dict(secrets.get(key, {}))
            for name, value in values.items():
                if name not in wanted or len(str(value)) > MAX_VALUE or "\n" in str(value):
                    raise ExternalMcpError(i18n.t("The value of «{}» is not valid.", name))
                if str(value).strip():
                    kept[name] = str(value).strip()
                else:
                    kept.pop(name, None)
            secrets[key] = kept
            self._write_private(self.secrets_path, secrets)

    def set_enabled(self, key: str, *, on: bool, folder: str | None = None, everywhere: bool = False) -> None:
        """Switch a server on or off for one project (`folder`) or for all of them (`everywhere`)."""
        with self._lock:
            cards = self._cards()
            card = cards.get(key)
            if card is None:
                raise ExternalMcpError(i18n.t("That server is not installed."))
            if everywhere:
                card["all"] = on
            else:
                root = normalize_folder(folder or "")
                if not root:
                    raise ExternalMcpError(i18n.t("Choose a project."))
                projects = [p for p in card.get("projects", []) if p != root]
                card["projects"] = [*projects, root] if on else projects
            self._write_private(self.cards_path, cards)

    def remove(self, key: str) -> None:
        with self._lock:
            cards, secrets = self._cards(), self._secrets()
            if key not in cards:
                raise ExternalMcpError(i18n.t("That server is not installed."))
            cards.pop(key)
            secrets.pop(key, None)
            self._write_private(self.cards_path, cards)
            self._write_private(self.secrets_path, secrets)

    # -- what a turn gets -------------------------------------------------------------------------------
    def for_workdir(self, workdir: str) -> list[Resolved]:
        """The servers switched on for this project (or everywhere), with their keys. A server missing a key it requires is
        left out of the turn rather than started half-configured."""
        try:
            cards, secrets = self._cards(), self._secrets()
        except OSError:
            return []
        root = normalize_folder(workdir or "")
        out: list[Resolved] = []
        for key, card in sorted(cards.items()):
            if not (card.get("all") or (root and root in card.get("projects", []))):
                continue
            have = secrets.get(key, {})
            if any(not have.get(n) for n in card.get("required", [])):
                continue
            if card.get("kind") == "remote":
                out.append(Resolved(key, "remote", url=card.get("url", ""),
                                    headers={n: have[n] for n in card.get("headers", []) if have.get(n)}))
            else:
                out.append(Resolved(key, "stdio", card.get("command", ""), list(card.get("args", [])),
                                    {n: have[n] for n in card.get("env", []) if have.get(n)}))
        return out
