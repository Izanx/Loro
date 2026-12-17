"""Read-only, ticket-scoped preview of an explicitly selected loopback port."""

from __future__ import annotations

import http.client
import json
import re
import secrets
import time
from pathlib import Path
from urllib.parse import quote, urlsplit

from . import i18n
from .config import atomic_write_text

MAX_PREVIEW_RESPONSE = 16 * 1024 * 1024
TICKET_SECONDS = 30 * 60


PORTS_KEPT = 8


class PortHistory:
    """Ports already previewed in each project, newest first, so any device offers them again."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def _all(self) -> dict[str, list[int]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def of(self, project: str) -> list[int]:
        return [port for port in self._all().get(project, []) if isinstance(port, int)]

    def add(self, project: str, port: int) -> None:
        data = self._all()
        data[project] = [port, *(p for p in self.of(project) if p != port)][:PORTS_KEPT]
        atomic_write_text(self.path, json.dumps(data))


class PreviewStore:
    # FSG-25: browser debugging, the engines' own servers and common databases listen on this machine and are not apps to show.
    DENIED_PORTS = frozenset({9222, 9229, 4096, 3306, 5432, 6379, 11211, 11434, 27017})

    def __init__(self) -> None:
        self.tickets: dict[str, tuple[int, float]] = {}

    def add(self, port: int) -> str:
        now = time.monotonic()
        self.tickets = {token: data for token, data in self.tickets.items() if data[1] > now}
        ticket = secrets.token_urlsafe(24)
        self.tickets[ticket] = (port, now + TICKET_SECONDS)
        return ticket

    def port(self, ticket: str) -> int | None:
        data = self.tickets.get(ticket)
        return data[0] if data and data[1] > time.monotonic() else None


# Static assets and ES module URLs emitted by common development servers.
_ABSOLUTE_URL = re.compile(
    r"""((?:\b(?:src|href|poster)\s*=\s*["']|\b(?:from\s*|import\s*\(?\s*)["']|\burl\(\s*["']?))(/(?!/))""",
    re.IGNORECASE,
)


def fetch(port: int, ticket: str, path: str, query: str) -> tuple[int, bytes, dict[str, str]]:
    target = "/" + quote(path, safe="/~!$&'()*+,;=:@")
    if query:
        target += "?" + query
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=8)
    prefix = f"/preview/{ticket}"
    try:
        connection.request("GET", target, headers={"Accept-Encoding": "identity"})
        remote = connection.getresponse()
        kind = remote.getheader("Content-Type") or "application/octet-stream"
        content = remote.read(MAX_PREVIEW_RESPONSE + 1)
        if len(content) > MAX_PREVIEW_RESPONSE:
            raise ValueError(i18n.t("The response is over the preview size limit."))
        headers = {
            "Content-Type": kind,
            "Cache-Control": "no-store",
            "X-Frame-Options": "SAMEORIGIN",
            "Content-Security-Policy": "sandbox allow-scripts; frame-ancestors 'self'; form-action 'none'",
            "Access-Control-Allow-Origin": "null",
        }
        location = remote.getheader("Location")
        if location:
            parsed = urlsplit(location)
            if parsed.scheme and parsed.scheme != "http":
                raise ValueError(i18n.t("The redirect does not belong to the preview."))
            if parsed.netloc and (
                parsed.hostname not in ("localhost", "127.0.0.1") or parsed.port != port
            ):
                raise ValueError(
                    i18n.t("The preview got a redirect outside the allowed port.")
                )
            headers["Location"] = (
                prefix + location
                if location.startswith("/")
                else (
                    prefix + parsed.path + (f"?{parsed.query}" if parsed.query else "")
                    if parsed.netloc
                    else location
                )
            )
        if any(media in kind.lower() for media in ("text/html", "text/css", "javascript")):
            text = content.decode("utf-8", errors="replace")
            content = _ABSOLUTE_URL.sub(lambda match: match[1] + prefix + match[2], text).encode(
                "utf-8"
            )
        return remote.status, content, headers
    finally:
        connection.close()
