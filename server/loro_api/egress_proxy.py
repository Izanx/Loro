"""The only way out to the network for an engine held by the system with «limit the network» on (block 13).

A small local HTTP proxy (CONNECT for https, absolute URLs for plain http) on 127.0.0.1. It lets through the hosts
the engines need to talk to their makers, plus the ones the owner added; anything else is refused and remembered,
so Settings can show «X tried to reach example.com» with a button to allow it. It never reads the encrypted traffic.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import logging
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import unquote, urlsplit

logger = logging.getLogger(__name__)

# The makers' own services (sign-in and models). Not GitHub: a held engine must not be able to publish.
DEFAULT_HOSTS = (
    "anthropic.com", "claude.ai", "claude.com",
    "openai.com", "chatgpt.com",
    # Google's by name, never `googleapis.com` whole: Drive, storage, mail or databases hang from it, and a held engine
    # could take files out through them (REV10-B7, review 0.9.0 S4). `www.` serves Drive's uploads too: see SMALL_HOSTS.
    "accounts.google.com", "oauth2.googleapis.com", "sts.googleapis.com", "cloudcode-pa.googleapis.com",
    "daily-cloudcode-pa.googleapis.com", "aicode.googleapis.com", "businessaicode.googleapis.com",
    "generativelanguage.googleapis.com", "aiplatform.googleapis.com",
    "opencode.ai", "models.dev",
)
# Vertex AI answers from one address per region: `europe-west1-aiplatform.googleapis.com`.
_REGIONAL = "-aiplatform.googleapis.com"
# Hosts an engine cannot start without, but which could also take files out: only as much as a question needs may be sent.
# agy asks `www.googleapis.com` who the account is (under 3 KB) at the start of every turn, and gives up without it.
SMALL_HOSTS = frozenset({"www.googleapis.com"})
SMALL_REQUEST = 8 * 1024  # per connection
SMALL_HOURLY = 512 * 1024  # all of them together: some 180 turns
MAX_BLOCKED = 50
_HEAD_LIMIT = 16 * 1024


def normalize_host(raw: str) -> str:
    """`https://Api.Example.com:443/x` → `api.example.com`; '' when it is not a host."""
    text = raw.strip().lower()
    if "://" in text:
        text = urlsplit(text).hostname or ""
    text = text.split("/")[0].split(":")[0].strip(".")
    text = text.removeprefix("*.")
    if not text or any(c.isspace() for c in text) or len(text) > 253:
        return ""
    return text


def allowed(host: str, extra: list[str] | tuple[str, ...]) -> bool:
    """`host` is one of the allowed ones or below one (`api.openai.com` under `openai.com`)."""
    name = normalize_host(host)
    if not name:
        return False
    if name.endswith(_REGIONAL) and "." not in name.removesuffix(_REGIONAL):
        return True
    return any(name == base or name.endswith("." + base) for base in (*DEFAULT_HOSTS, *extra) if base)


def asker(headers: str) -> tuple[str, str]:
    """Who asks (the proxy user name Loro gave the engine: a post's name or the engine) and the headers without it,
    so it never travels on to the site."""
    who, kept = "", []
    for line in headers.split("\r\n"):
        name, _, value = line.partition(":")
        if name.strip().lower() != "proxy-authorization":
            kept.append(line)
            continue
        scheme, _, token = value.strip().partition(" ")
        if scheme.lower() == "basic":
            with contextlib.suppress(ValueError, UnicodeDecodeError, binascii.Error):
                who = unquote(base64.b64decode(token.strip()).decode("utf-8").partition(":")[0])[:60]
    return who, "\r\n".join(kept)


class EgressProxy:
    def __init__(self, extra_hosts: Callable[[], list[str]]) -> None:
        self._extra = extra_hosts
        self._server: asyncio.base_events.Server | None = None
        self.port = 0
        self.blocked: dict[str, dict[str, Any]] = {}  # host -> {"count", "last", "who"}
        self._small_hour, self._small_sent = 0.0, 0  # what went to SMALL_HOSTS since that moment

    async def start(self) -> None:
        if self._server is not None:
            return
        try:
            self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        except OSError as exc:
            logger.warning("Egress proxy could not start: %s", exc)
            return
        self.port = int(self._server.sockets[0].getsockname()[1])

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            with contextlib.suppress(Exception):
                await self._server.wait_closed()
        self._server, self.port = None, 0

    def recent_blocked(self) -> list[dict[str, Any]]:
        """Refused hosts, most recent first, without the ones the owner has allowed since."""
        extra = self._extra()
        rows = [{"host": host, **info} for host, info in self.blocked.items() if not allowed(host, extra)]
        return sorted(rows, key=lambda row: -float(row["last"]))

    def _refuse(self, host: str, who: str = "") -> None:
        name = normalize_host(host) or host[:100]
        info = self.blocked.pop(name, {"count": 0})
        self.blocked[name] = {"count": int(info["count"]) + 1, "last": time.time(), "who": who or info.get("who", "")}
        while len(self.blocked) > MAX_BLOCKED:
            self.blocked.pop(next(iter(self.blocked)))
        logger.info("Egress proxy refused %s (asked by %s)", name, who or "unknown")

    def _small(self, size: int) -> bool:
        """Whether `size` more bytes may go to a small host this hour; when they may, they are counted."""
        now = time.monotonic()
        if now - self._small_hour > 3600:
            self._small_hour, self._small_sent = now, 0
        if self._small_sent + size > SMALL_HOURLY:
            return False
        self._small_sent += size
        return True

    async def _send_small(self, host: str, who: str, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """Like `_pipe`, up to what a question needs; whatever sends more is cut and shown as refused."""
        sent = 0
        try:
            while chunk := await reader.read(65536):
                sent += len(chunk)
                if sent > SMALL_REQUEST or not self._small(len(chunk)):
                    self._refuse(host, who)
                    return
                writer.write(chunk)
                await writer.drain()
        except (ConnectionError, OSError, asyncio.CancelledError):
            pass
        finally:
            with contextlib.suppress(Exception):
                writer.close()

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 30)
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, TimeoutError, ConnectionError):
            writer.close()
            return
        if len(head) > _HEAD_LIMIT:
            writer.close()
            return
        first, _, rest = head.decode("latin-1").partition("\r\n")
        parts = first.split(" ")
        if len(parts) != 3:
            writer.close()
            return
        method, target, version = parts
        who, rest = asker(rest)
        if method.upper() == "CONNECT":
            host, _, port_text = target.rpartition(":")
            port, tunnel, request = int(port_text) if port_text.isdigit() else 443, True, b""
        else:
            url = urlsplit(target)
            host, port, tunnel = url.hostname or "", url.port or 80, False
            path = (url.path or "/") + (f"?{url.query}" if url.query else "")
            request = f"{method} {path} {version}\r\n{rest}".encode("latin-1")
        host = host.strip("[]")
        free = bool(host) and allowed(host, self._extra())
        if not free and not (tunnel and port == 443 and normalize_host(host) in SMALL_HOSTS and self._small(0)):
            self._refuse(host, who)
            writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Type: text/plain\r\nConnection: close\r\n\r\n"
                         b"Blocked by Loro: this host is not allowed for engines.\n")
            with contextlib.suppress(ConnectionError):
                await writer.drain()
            writer.close()
            return
        try:
            up_reader, up_writer = await asyncio.wait_for(asyncio.open_connection(host, port), 20)
        except (OSError, TimeoutError):
            writer.write(b"HTTP/1.1 502 Bad Gateway\r\nConnection: close\r\n\r\n")
            with contextlib.suppress(ConnectionError):
                await writer.drain()
            writer.close()
            return
        if tunnel:
            writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
        else:
            up_writer.write(request)
        out = _pipe(reader, up_writer) if free else self._send_small(host, who, reader, up_writer)
        await asyncio.gather(out, _pipe(up_reader, writer))


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while chunk := await reader.read(65536):
            writer.write(chunk)
            await writer.drain()
    except (ConnectionError, OSError, asyncio.CancelledError):
        pass
    finally:
        with contextlib.suppress(Exception):
            writer.close()
