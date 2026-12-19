"""Minimal ASGI client for the tests: real middleware and routes, no network and no extra dependency."""

import asyncio
import json
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

CHAT_END = ("done", "error", "cancelled")


async def wait_until(condition: Callable[[], bool], description: str, *, timeout: float = 30) -> None:
    """Poll a test condition and name it if the deadline expires."""
    try:
        async with asyncio.timeout(timeout):
            while not condition():
                await asyncio.sleep(0.01)
    except TimeoutError as exc:
        raise AssertionError(f"Timed out waiting for {description}") from exc


async def wait_for_stream(events: list[dict[str, Any]], stream: str, *kinds: str) -> None:
    await wait_until(
        lambda: any(e.get("stream_id") == stream and e["type"] in kinds for e in events),
        f"stream {stream!r} to send one of {kinds}",
    )


def request(app: Any, method: str, url: str, **options: Any) -> tuple[int, Any, dict[str, str]]:
    return asyncio.run(arequest(app, method, url, **options))


async def arequest(app: Any, method: str, url: str, *, token: str = "", cookie: str = "", body: Any = None,
                   ip: str = "203.0.113.7", headers: dict[str, str] | None = None) -> tuple[int, Any, dict[str, str]]:
    """The same call inside a running loop: several at once (`asyncio.gather`) share the app's loop, as in production."""
    parts = urlsplit(url)
    sent_headers = {"host": "loro.local", **(headers or {})}
    if token:
        sent_headers["authorization"] = f"Bearer {token}"
    if cookie:
        sent_headers["cookie"] = cookie
    payload = b""
    if body is not None:
        payload = body if isinstance(body, bytes) else json.dumps(body).encode()
        sent_headers.setdefault("content-type", "application/json")
    sent_headers["content-length"] = str(len(payload))
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http",
        "path": parts.path, "raw_path": parts.path.encode(), "query_string": parts.query.encode(), "root_path": "",
        "headers": [(k.lower().encode(), v.encode("latin1")) for k, v in sent_headers.items()],
        "client": (ip, 50000), "server": ("loro.local", 80),
    }
    received = False
    status = 0
    out_headers: dict[str, str] = {}
    chunks = bytearray()

    async def receive() -> dict[str, Any]:
        nonlocal received
        if received:
            await asyncio.Future()  # The client remains connected until the response ends.
        received = True
        return {"type": "http.request", "body": payload, "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        nonlocal status
        if message["type"] == "http.response.start":
            status = message["status"]
            out_headers.update({k.decode(): v.decode("latin1") for k, v in message.get("headers", [])})
        elif message["type"] == "http.response.body":
            chunks.extend(message.get("body", b""))

    await asyncio.wait_for(app(scope, receive, send), timeout=30)
    try:
        data: Any = json.loads(chunks.decode())
    except ValueError:
        data = bytes(chunks)
    return status, data, out_headers


def websocket_rejected(app: Any, path: str, *, token: str = "", origin: str = "") -> bool:
    """True when the socket is closed before being accepted."""
    headers = [(b"host", b"loro.local")]
    if token:
        headers.append((b"authorization", f"Bearer {token}".encode()))
    if origin:
        headers.append((b"origin", origin.encode()))
    scope = {"type": "websocket", "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "",
             "scheme": "ws", "headers": headers, "client": ("203.0.113.7", 50000), "server": ("loro.local", 80),
             "subprotocols": []}
    messages: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        if not messages:
            return {"type": "websocket.connect"}
        return {"type": "websocket.disconnect", "code": 1000}

    async def send(message: dict[str, Any]) -> None:
        messages.append(message)

    async def run() -> None:
        try:
            await asyncio.wait_for(app(scope, receive, send), timeout=5)
        except Exception:  # an accepted socket may fail later; only the first message matters here
            pass

    asyncio.run(run())
    return bool(messages) and messages[0]["type"] == "websocket.close"
