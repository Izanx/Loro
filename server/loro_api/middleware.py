"""Pure-ASGI security middleware: Bearer/Cookie auth, proxy-safe local bypass, rate limiting, and security headers."""

from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import re
import time
from collections import defaultdict, deque
from collections.abc import Iterable, Mapping
from http.cookies import SimpleCookie
from typing import Any
from urllib.parse import urlsplit

from . import audit, i18n
from .config import ConfigManager
from .devices import DeviceStore
from .secret_compare import same_secret

logger = logging.getLogger("loro-api")

SESSION_COOKIE_NAME = "loro_session"
LEGACY_SESSION_COOKIE_NAME = "voxnode_session"  # compat: browsers logged in before the rename keep their session


def session_cookie_name(host: str = "") -> str:
    """Name of the session cookie for the address a request came to.

    Browsers share cookies between ports of the same host, so two Loro servers on 127.0.0.1 (the real one and a test one)
    would keep overwriting each other's session. With the port in the name each keeps its own."""
    port = host.rsplit(":", 1)[-1].strip() if ":" in host and not host.endswith("]") else ""
    return f"{SESSION_COOKIE_NAME}_{port}" if port.isdigit() else SESSION_COOKIE_NAME


def session_cookie(cookies: Mapping[str, str], host: str = "") -> str:
    """The web session id a request carries: the one of this address, else the unnumbered or the old name."""
    named = cookies.get(session_cookie_name(host))
    if named:
        return named.strip()
    return (cookies.get(SESSION_COOKIE_NAME) or cookies.get(LEGACY_SESSION_COOKIE_NAME) or "").strip()


WEB_SHELL_PATHS = frozenset({
    "/",
    "/app",
    "/chat",
    "/auth/session",
    "/manifest.webmanifest",
    "/sw.js",
    "/icon-192.png",
    "/icon-512.png",
})

PROXY_HEADERS = (
    b"cf-connecting-ip",
    b"x-forwarded-for",
    b"x-real-ip",
    b"forwarded",
    # Proxies that leave out the client's address often still add one of these (nginx with only
    # `X-Forwarded-Proto`, Akamai, Fastly…): any of them means someone else relayed the request.
    b"x-forwarded-host",
    b"x-forwarded-proto",
    b"true-client-ip",
    b"via",
)

SECURITY_HEADERS: tuple[tuple[bytes, bytes], ...] = (
    (b"x-frame-options", b"DENY"),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
)


# Content Security Policy for Loro's own pages. Inline scripts and styles stay allowed (the pages are
# built with them), so this is defence in depth, not the XSS fix: it stops a script that did get in from
# loading code, sending data or posting forms to other sites, from embedding objects and from being framed.
# The web libraries are served from /static/vendor, so no script origin is needed.
CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' 'unsafe-eval'; "
    "style-src 'self' 'unsafe-inline'; "
    "font-src 'self' data:; "
    "img-src 'self' data: blob:; media-src 'self' data: blob:; "
    "connect-src 'self'; worker-src 'self'; manifest-src 'self'; "
    # The project browser shows deployed sites too; they load sandboxed and on their own origin.
    "frame-src 'self' https: http:; "
    "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'"
)


def _header_map(headers: list[tuple[bytes, bytes]]) -> dict[bytes, bytes]:
    return {k.lower(): v for k, v in headers}


# With a proxy or tunnel in front, the peer is always 127.0.0.1 and nothing says who is really there, so nobody
# is «this computer»: the owner's panel and the owner-only routes ask for the key. Set from the setting each request.
_behind_proxy = False


def _peer_is_loopback(scope: Mapping[str, Any]) -> bool:
    client = scope.get("client")
    return (client[0] if client else "") in ("127.0.0.1", "::1", "localhost")


# What made Loro think a proxy or tunnel is in front while «Behind a proxy or a tunnel» is off: {"at": epoch, "why": …}.
# Only a hint for the owner's panel: requests are already judged by their own headers.
_proxy_hint: dict[str, Any] | None = None


def proxy_hint() -> dict[str, Any] | None:
    """The last sign of a proxy in front with the setting off, or None (also once the setting is on)."""
    return None if _behind_proxy else _proxy_hint


def _note_proxy_signs(scope: Mapping[str, Any], public_hosts: tuple[str, ...]) -> None:
    """Remember a request that reached this computer through someone else while the setting is off.

    Two signs: a proxy header, or a browser whose `Origin` is the configured public address while `Host` is a
    loopback name (a reverse proxy that forwards neither the client's address nor the public name, the one case
    Loro cannot tell apart from a visit on this computer; the `Origin` shows up as soon as that browser logs in or
    posts). The public address has to match so a hostile page the owner visits cannot raise a false alarm."""
    global _proxy_hint
    if _behind_proxy or not _peer_is_loopback(scope):
        return
    hmap = _header_map(scope.get("headers", []))
    why = next((h.decode() for h in PROXY_HEADERS if h in hmap), "")
    if not why and is_loopback_host_header(scope):
        origin = urlsplit(_header(scope, b"origin"))
        names = {_split_host_port(h)[0] for h in public_hosts}
        if origin.hostname and origin.hostname.lower() in names:
            why = "origin"
    if not why:
        return
    if _proxy_hint is None:
        logger.warning("A request reached Loro through a proxy or tunnel (%s) but «Behind a proxy or a tunnel» is off", why)
    _proxy_hint = {"at": time.time(), "why": why}


def is_direct_local_scope(scope: Mapping[str, Any]) -> bool:
    """Return True only for direct loopback requests without reverse-proxy headers (never behind a proxy)."""
    if _behind_proxy or not _peer_is_loopback(scope):
        return False
    hmap = _header_map(scope.get("headers", []))
    return not any(h in hmap for h in PROXY_HEADERS)


LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_DEFAULT_PORTS = {"http": 80, "ws": 80, "https": 443, "wss": 443}


def _split_host_port(value: str) -> tuple[str, int | None]:
    """"Host: [::1]:8765" -> ("::1", 8765); lower-cased, no brackets; port None when absent."""
    text = value.strip().lower()
    if text.startswith("["):
        host, _, rest = text[1:].partition("]")
        port_text = rest.lstrip(":")
    else:
        host, _, port_text = text.partition(":")
    try:
        return host, int(port_text) if port_text else None
    except ValueError:
        return host, None


def _header(scope: Mapping[str, Any], name: bytes) -> str:
    return _header_map(scope.get("headers", [])).get(name, b"").decode("latin1").strip()


def is_loopback_host_header(scope: Mapping[str, Any]) -> bool:
    """DNS rebinding sends the attacker's name in `Host`; a real local visit uses a loopback name."""
    return _split_host_port(_header(scope, b"host"))[0] in LOOPBACK_HOSTS


def origin_allowed(scope: Mapping[str, Any], extra_hosts: tuple[str, ...] = ()) -> bool:
    """Same-origin check for requests a browser can forge from another site.

    No `Origin` is fine (native clients, plain navigations). `null`, another host or another port is
    not. Behind a proxy the public name (`X-Forwarded-Host` or the configured public URL) also counts.
    Browsers also say it themselves with `Sec-Fetch-Site`: anything but same-origin/none is refused.
    """
    fetch_site = _header(scope, b"sec-fetch-site").lower()
    if fetch_site and fetch_site not in ("same-origin", "none"):
        return False
    origin = _header(scope, b"origin")
    if not origin:
        return True
    if origin.lower() == "null":
        return False
    parts = urlsplit(origin)
    if parts.hostname is None or parts.scheme not in ("http", "https"):
        return False
    origin_host = parts.hostname.lower()
    origin_port = parts.port or _DEFAULT_PORTS[parts.scheme]
    candidates = [_header(scope, b"host"), _header(scope, b"x-forwarded-host").split(",")[0], *extra_hosts]
    for candidate in candidates:
        if not candidate:
            continue
        host, port = _split_host_port(candidate)
        # Without an explicit port (typical behind a proxy) only the name can be compared.
        if host == origin_host and (port is None or port == origin_port):
            return True
    return False


def host_allowed(scope: Mapping[str, Any], cfg_mgr: Any) -> bool:
    """Reject a `Host` header that does not match a known name.

    Without this, a DNS rebinding attack can point a remote domain to 127.0.0.1 and send cookies
    because the browser believes both share the same origin. Allowed: loopback names, plain IP
    addresses, local mDNS/LLMNR names (.local, .home, .lan), and the configured public URL.
    """
    host_header = _header(scope, b"host")
    if not host_header:
        return True
    host_name = _split_host_port(host_header)[0]
    if host_name in LOOPBACK_HOSTS:
        return True
    if _is_ipv4_address(host_name):
        return True
    if "." not in host_name or host_name.endswith((".local", ".home", ".lan", ".internal", ".ts.net")):
        return True
    cfg = getattr(cfg_mgr, "config", None)
    if cfg:
        public_url = str(getattr(cfg, "public_url", "") or "")
        if public_url:
            public_name = _split_host_port(urlsplit(public_url).netloc)[0]
            if host_name == public_name:
                return True
    return False


def _is_ipv4_address(value: str) -> bool:
    return bool(re.match(r"^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}$", value))


def _client_ip_from_scope(scope: dict[str, Any]) -> str:
    """Who is calling, for the failed-attempt limiter.

    Proxy headers (`CF-Connecting-IP`, `X-Forwarded-For`…) are written by whoever sends them, so they
    only count when the connection itself comes from a proxy running on this machine (cloudflared, a
    local reverse proxy). From anyone else they are ignored, or rotating the header would give every
    guess a fresh counter.
    """
    client = scope.get("client")
    peer = client[0] if client else "unknown"
    if peer not in LOOPBACK_HOSTS:
        return peer
    hmap = _header_map(scope.get("headers", []))
    for h in (b"cf-connecting-ip", b"x-forwarded-for", b"x-real-ip"):
        raw = hmap.get(h, b"").decode("latin1").strip()
        if raw:
            return raw.split(",")[-1].strip()
    return peer


def limiter_key(ip: str) -> str:
    """What the failed-attempt limiter counts by: an IPv6 network of 64 bits, because whoever has one on a LAN
    owns 2^64 addresses and could otherwise start from a fresh counter at every guess (SEC-09)."""
    if ":" not in ip or ip in LOOPBACK_HOSTS:
        return ip
    try:
        address = ipaddress.ip_address(ip.split("%")[0])
    except ValueError:
        return ip
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return str(address.ipv4_mapped)
        return str(ipaddress.ip_network(f"{address}/64", strict=False))
    return ip


def _cookie(scope: Mapping[str, Any], name: str) -> str:
    """A browser cannot add headers to its socket or its images: the web says its language in a cookie."""
    for part in _header(scope, b"cookie").split(";"):
        key, _, value = part.strip().partition("=")
        if key == name:
            return value
    return ""


def method_is_write(scope: Mapping[str, Any]) -> bool:
    return str(scope.get("method") or "GET").upper() in ("POST", "PUT", "PATCH", "DELETE")


def _extract_auth_token(headers: list[tuple[bytes, bytes]], query_string: bytes) -> str:
    hmap = _header_map(headers)
    auth_raw = hmap.get(b"authorization", b"").decode("latin1").strip()
    if auth_raw.lower().startswith("bearer "):
        return auth_raw[7:].strip()

    cookie_raw = hmap.get(b"cookie", b"").decode("latin1").strip()
    if cookie_raw:
        try:
            jar = SimpleCookie()
            jar.load(cookie_raw)
            sid = session_cookie({name: morsel.value for name, morsel in jar.items()}, hmap.get(b"host", b"").decode("latin1"))
            if sid:
                return sid
        except Exception:
            pass

    return ""


# Open WebSocket connections by the subject that opened them (a device id, or "master"), so that revoking a
# device or replacing the owner's token can end the sessions it still has open. Values are the raw ASGI `send`.
_live_sockets: dict[str, set[Any]] = defaultdict(set)


class _Stream:
    """One HTTP request that may turn into an event stream (SSE), so that revoking can end it too."""

    def __init__(self) -> None:
        self.task: asyncio.Task[None] | None = None
        self.streaming = False
        self.revoked = False

    def end(self) -> bool:
        if not self.streaming or self.task is None or self.task.done():
            return False
        self.revoked = True
        self.task.cancel()
        return True


# Open event streams by subject, like the sockets above. Nothing is remembered once a stream ends, so signing in
# again (the owner after replacing the key) is not affected.
_live_streams: dict[str, set[_Stream]] = defaultdict(set)


async def close_live_connections(subjects: Iterable[str] | None, code: int = 4401,
                                 reason: str | None = None) -> int:
    """Close the open WebSockets and event streams of `subjects` (every one when None).

    Returns how many WebSockets were asked to close."""
    if reason is None:
        reason = i18n.translate_error("Access revoked")
    subjects = None if subjects is None else set(subjects)
    for subject, streams in list(_live_streams.items()):
        if subjects is None or subject in subjects:
            for stream in list(streams):
                stream.end()
    targets = [(subject, send) for subject, sends in list(_live_sockets.items())
               if subjects is None or subject in subjects for send in list(sends)]
    closed = 0
    for _subject, send in targets:
        try:
            await send({"type": "websocket.close", "code": code, "reason": reason})
            closed += 1
        except Exception:  # already gone: nothing to end
            pass
    return closed


MIN_UNGUESSABLE = 20  # characters of an access key nobody finds by trying
LOGIN_BODY_LIMIT = 64 * 1024  # these routes are open to anyone who reaches the port


# The most a whole upload request may carry, set before Starlette copies it to disk (SEC-07, FSG-10): the per-file
# limits of the routes only apply after the body was already written.
UPLOAD_BODY_LIMITS = {"/upload": 128 * 1024 * 1024, "/workspace/upload": 512 * 1024 * 1024}


def _declared_length(scope: dict[str, Any]) -> int:
    for name, value in scope.get("headers", []):
        if name == b"content-length":
            try:
                return int(value)
            except ValueError:
                return 0
    return 0


def _limited_receive(receive: Any, limit: int) -> Any:
    """`receive` that ends the body early once more than `limit` bytes arrived (a chunked body has no length)."""
    seen = 0

    async def limited() -> dict[str, Any]:
        nonlocal seen
        message: dict[str, Any] = await receive()
        if message.get("type") == "http.request":
            seen += len(message.get("body", b""))
            if seen > limit:  # what was read so far is cut: it is not valid JSON, so it fails as a bad request
                return {"type": "http.request", "body": b"", "more_body": False}
        return message

    return limited


class BearerAuthMiddleware:
    """ASGI middleware enforcing Bearer/Cookie token on API/WS, with proxy-safe local /setup."""

    def __init__(self, app_inner: Any, cfg_mgr: ConfigManager, device_store: DeviceStore | None = None) -> None:
        self.app = app_inner
        self.cfg_mgr = cfg_mgr
        self.device_store = device_store
        self._failed_attempts: dict[str, deque[float]] = defaultdict(deque)
        self._max_failures = 20
        self._window_seconds = 60.0
        self._max_tracked_ips = 10_000
        self._global_failures: deque[float] = deque()
        self._max_global_failures = 200

    def _public_hosts(self) -> tuple[str, ...]:
        url = str(getattr(self.cfg_mgr.config, "public_url", "") or "")
        netloc = urlsplit(url).netloc if url else ""
        return (netloc,) if netloc else ()

    def _too_many_overall(self, ip: str, now: float) -> bool:
        """Cap on guesses from every address together; it never applies to this computer."""
        self._prune_global(now)
        return ip not in LOOPBACK_HOSTS and len(self._global_failures) >= self._max_global_failures

    def _is_rate_limited(self, ip: str, now: float) -> bool:
        bucket = self._failed_attempts.get(limiter_key(ip))  # reading must not create a counter for every address
        if bucket is None:
            return False
        while bucket and now - bucket[0] > self._window_seconds:
            bucket.popleft()
        return len(bucket) >= self._max_failures

    def _record_failure(self, ip: str, now: float) -> None:
        key = limiter_key(ip)
        self._failed_attempts[key].append(now)
        self._global_failures.append(now)
        if len(self._failed_attempts[key]) == 1:  # one line per source and minute: a flood must not push the real events out
            audit.record("access_failed", ip=ip)
        if len(self._failed_attempts[key]) == self._max_failures:
            audit.record("too_many_failures", ip=ip)
        if len(self._failed_attempts) > self._max_tracked_ips:
            self._prune(now)

    def _prune_global(self, now: float) -> None:
        while self._global_failures and now - self._global_failures[0] > self._window_seconds:
            self._global_failures.popleft()

    def _prune(self, now: float) -> None:
        """Forget expired counters; if an address flood still leaves too many, drop the oldest ones."""
        for ip in [k for k, bucket in self._failed_attempts.items() if not bucket or now - bucket[-1] > self._window_seconds]:
            del self._failed_attempts[ip]
        excess = len(self._failed_attempts) - self._max_tracked_ips
        if excess > 0:
            for ip in sorted(self._failed_attempts, key=lambda k: self._failed_attempts[k][-1])[:excess]:
                del self._failed_attempts[ip]

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        global _behind_proxy
        _behind_proxy = bool(getattr(self.cfg_mgr.config, "behind_proxy", False))

        async def send_with_security_headers(message: dict[str, Any]) -> None:
            if message.get("type") == "http.response.start":
                headers = list(message.get("headers") or [])
                existing = {k.lower() for k, _ in headers}
                for k, v in SECURITY_HEADERS:
                    if k not in existing:
                        headers.append((k, v))
                # Previews serve the owner's own app, which has its own scripts and CDNs: no CSP of ours there.
                if b"content-security-policy" not in existing and not scope.get("path", "").startswith("/preview/"):
                    headers.append((b"content-security-policy", CSP.encode("latin1")))
                # WEB-21: the page's ~60 scripts share globals; after an update the browser must ask again (a 304 costs nothing)
                # instead of mixing a new chat.html with old files kept by its own heuristics. Libraries under /vendor are fixed.
                static_path = scope.get("path", "")
                if (static_path.startswith("/static/") and "/vendor/" not in static_path
                        and b"cache-control" not in existing):
                    headers.append((b"cache-control", b"no-cache"))
                message = {**message, "headers": headers}
            await send(message)

        path = scope.get("path", "")
        i18n.set_language(i18n.resolve(
            str(getattr(self.cfg_mgr.config, "language", "es")),
            _header(scope, b"x-loro-lang") or _header(scope, b"x-voxnode-lang")  # compat: apps from before Loro
            or _cookie(scope, "loro_lang") or _cookie(scope, "voxnode_lang"),  # compat: cookie set before Loro
            _header(scope, b"accept-language"),
        ))
        extra_hosts = self._public_hosts()
        _note_proxy_signs(scope, extra_hosts)
        if scope["type"] == "websocket" and not origin_allowed(scope, extra_hosts):
            await self._reject(scope, send_with_security_headers, 403, "Origin not allowed")
            return
        # "Local" also needs a loopback `Host` and a same-origin request: otherwise any web page the owner
        # visits could reach the token-free setup routes (DNS rebinding, cross-site forms).
        is_setup_route = path in ("/setup", "/ui", "/welcome", "/favicon.ico") or path.startswith("/api/setup/")
        # Changing the connection restarts the server over HTTPS and the welcome page jumps from http:// to https://:
        # the browser calls that jump cross-site. Opening the page itself (a top-level navigation to its HTML)
        # reveals nothing to the site that sent the visitor, so it is allowed; everything the page then asks is same-origin.
        opens_setup_page = (
            scope["type"] == "http" and scope.get("method") == "GET" and path in ("/setup", "/ui", "/welcome")
            and _header(scope, b"sec-fetch-mode").lower() == "navigate"
            and _header(scope, b"sec-fetch-dest").lower() == "document"
            and not _header(scope, b"origin")
        )
        is_local = is_direct_local_scope(scope) and is_loopback_host_header(scope) and (
            origin_allowed(scope, extra_hosts) or opens_setup_page)
        is_web_shell = path in WEB_SHELL_PATHS or path.startswith("/static/")

        # Logging in (`/auth/session`) and pairing (`/pair`) are places to guess tokens/codes: rate-limit failures.
        if scope["type"] == "http" and path in ("/auth/session", "/pair") and scope.get("method") == "POST":
            # A web page of another site can post here from the owner's own browser: refused before it counts, or a
            # hostile page could lock the owner out by filling the failure limit with the owner's address (SEC-09).
            if not origin_allowed(scope, extra_hosts):
                await self._reject(scope, send_with_security_headers, 403, "Origin not allowed")
                return
            ip = _client_ip_from_scope(scope)
            now = time.monotonic()
            if self._is_rate_limited(ip, now) or self._too_many_overall(ip, now):
                await self._reject(scope, send_with_security_headers, 429, "Too many failed authentication attempts")
                return

            async def watch_login(message: dict[str, Any]) -> None:
                # 400 counts too: a broken body on /pair is a failed attempt as well (REV-001)
                if message.get("type") == "http.response.start" and message.get("status") in (400, 401, 403):
                    self._record_failure(ip, time.monotonic())
                await send_with_security_headers(message)

            if _declared_length(scope) > LOGIN_BODY_LIMIT:  # nobody needs 64 KB to say a token or a code
                self._record_failure(ip, time.monotonic())
                await self._reject(scope, send_with_security_headers, 413, "Request body too large")
                return
            await self.app(scope, _limited_receive(receive, LOGIN_BODY_LIMIT), watch_login)
            return

        # Preview routes authenticate their own expiring, port-scoped ticket.
        is_preview = scope["type"] == "http" and scope.get("method") == "GET" and path.startswith("/preview/")
        # Loro's own MCP process authenticates with its per-turn grant token in the endpoint.
        # (its own per-turn secret is what authorises it, so it also works with a proxy in front)
        is_mcp_call = scope["type"] == "http" and path == "/mcp/call" and (is_local or (
            _behind_proxy and _peer_is_loopback(scope) and is_loopback_host_header(scope)))
        # SEG-02: anything on this computer may read the settings, but changing them (pairing codes included)
        # takes the owner's key or the session the tray opens.
        needs_owner = path.startswith("/api/setup/") and scope["type"] == "http" and method_is_write(scope)
        # The update waiter asks this very computer who answers on the port: only from here, and it reveals no data.
        is_health_probe = scope["type"] == "http" and scope.get("method") == "GET" and path == "/health" and is_local
        if is_web_shell or is_preview or is_mcp_call or is_health_probe or (is_setup_route and is_local and not needs_owner):
            await self.app(scope, receive, send_with_security_headers)
            return

        ip = _client_ip_from_scope(scope)
        now = time.monotonic()
        api_token = self.cfg_mgr.config.api_token
        if not api_token:
            await self._reject(scope, send_with_security_headers, 500, "API_TOKEN not configured")
            return

        token = _extract_auth_token(
            scope.get("headers", []),
            scope.get("query_string", b""),
        )
        auth_info: dict[str, Any] | None = None
        if token:
            if self.device_store is not None:
                dev = self.device_store.authenticate_token(token, ip=ip)
                if dev is not None:
                    auth_info = dev
                else:
                    sess = self.device_store.authenticate_session(token)
                    if sess is not None:
                        auth_info = sess
            if auth_info is None and same_secret(api_token, token):
                auth_info = {"device_id": "master", "scope": "master"}

        # A good key goes in even when others behind the same address (a router, a tunnel) keep failing: a long one cannot
        # be guessed. A short one the owner chose by hand could, so it waits like the rest.
        limited = self._is_rate_limited(ip, now)
        if limited and auth_info is not None and auth_info.get("scope") == "master" and len(api_token) < MIN_UNGUESSABLE \
                and same_secret(api_token, token or ""):
            auth_info = None
        if auth_info is None:
            # Every route that answers 401 shares the cap, not only login and pairing.
            if limited or self._too_many_overall(ip, now):
                await self._reject(scope, send_with_security_headers, 429, "Too many failed authentication attempts")
                return
            if token:  # a request with no key at all (a browser tab with no session) guesses nothing: it must not lock the owner out
                self._record_failure(ip, now)
            await self._reject(scope, send_with_security_headers, 401, "Unauthorized")
            return

        # A browser that signed in with the cookie may change things only from its own origin: SameSite is not the
        # only wall (another local service on a different port counts as same-site).
        authorization = _header(scope, b"authorization")
        # DNS rebinding protection: cookie-authenticated requests must come from a known host and origin.
        # Session login/logout must work regardless of host: you need to log in before you can do anything.
        is_auth_route = path in ("/auth/session", "/auth/logout")
        if not authorization and not is_auth_route:
            if not host_allowed(scope, self.cfg_mgr):
                await self._reject(scope, send_with_security_headers, 421, "Unrecognised host")
                return
            if method_is_write(scope) and not origin_allowed(scope, extra_hosts):
                await self._reject(scope, send_with_security_headers, 403, "Origin not allowed")
                return
        scope["loro_auth"] = auth_info
        dev_scope = str(auth_info.get("scope") or "full")
        method = str(scope.get("method") or "GET").upper()
        # Only the owner (master token, or the Mac itself) manages devices and the server settings. The
        # `/api/setup/...` aliases count too: a paired phone must not be able to mint pairing codes, revoke
        # other devices, change the network settings or regenerate the token through them.
        if (path.startswith(("/devices", "/api/setup/", "/notices/new-device")) or path in ("/pair/code", "/audit")) and dev_scope != "master" and (needs_owner or not is_local):
            await self._reject(scope, send_with_security_headers, 403, "Only the owner can manage devices")
            return
        # Paired phones may read the logs; emptying them or changing what gets recorded (and whether secrets
        # are hidden) is a server setting, so it stays with the owner like the rest.
        if path in ("/logs/config", "/logs/clear") and dev_scope != "master" and not is_local:
            await self._reject(scope, send_with_security_headers, 403, "Only the owner can change or clear logs")
            return
        # Where updates come from and which of Loro's tools exist are server settings too: a full phone must
        # not point the update check (`git ls-remote`, with the owner's ssh agent) at an address of its choosing.
        if path in ("/updates", "/updates/server", "/mcp/config") and method_is_write(scope) and dev_scope != "master" and not is_local:
            await self._reject(scope, send_with_security_headers, 403, "Only the owner can change this setting")
            return
        if dev_scope == "readonly":
            readonly_blocked = (
                scope["type"] == "websocket"
                or (method in ("POST", "PUT", "PATCH", "DELETE") and path != "/auth/logout")
                or path.startswith(("/terminal", "/logs", "/maintenance/diagnostics"))  # it carries the log
            )
            if readonly_blocked:
                await self._reject(scope, send_with_security_headers, 403, "Read-only device")
                return

        if scope["type"] == "websocket":  # after every check above: a refused socket is never registered
            subject = str(auth_info.get("device_id") or "")
            _live_sockets[subject].add(send)
            try:
                await self.app(scope, receive, send_with_security_headers)
            finally:
                _live_sockets[subject].discard(send)
                if not _live_sockets[subject]:
                    _live_sockets.pop(subject, None)
            return
        upload_limit = UPLOAD_BODY_LIMITS.get(path) if method == "POST" else None
        if upload_limit is not None:
            if _declared_length(scope) > upload_limit:
                await self._reject(scope, send_with_security_headers, 413, "Request body too large")
                return
            receive = _limited_receive(receive, upload_limit)  # a chunked body declares no length
        await self._run_revocable(str(auth_info.get("device_id") or ""), scope, receive, send_with_security_headers)

    async def _run_revocable(self, subject: str, scope: dict[str, Any], receive: Any, send: Any) -> None:
        """Run an HTTP request so that, if it becomes an event stream, revoking its subject ends it at once."""
        stream = _Stream()

        async def watch(message: dict[str, Any]) -> None:
            if message.get("type") == "http.response.start":
                headers = dict(message.get("headers") or [])
                stream.streaming = headers.get(b"content-type", b"").startswith(b"text/event-stream")
            await send(message)

        async def serve() -> None:
            await self.app(scope, receive, watch)

        stream.task = asyncio.create_task(serve())
        _live_streams[subject].add(stream)
        try:
            await stream.task
        except asyncio.CancelledError:
            if not stream.revoked:
                stream.task.cancel()  # the request itself was dropped: take the work with it
                raise
            await send({"type": "http.response.body", "body": b"", "more_body": False})
        finally:
            _live_streams[subject].discard(stream)
            if not _live_streams[subject]:
                _live_streams.pop(subject, None)

    @staticmethod
    async def _reject(scope: dict[str, Any], send: Any, status: int, detail: str) -> None:
        detail = i18n.translate_error(detail)
        if scope["type"] == "http":
            body = json.dumps({"detail": detail}).encode("utf-8")
            await send({
                "type": "http.response.start",
                "status": status,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            })
            await send({"type": "http.response.body", "body": body})
        else:
            code = 4429 if status == 429 else 4403 if status == 403 else 4401
            await send({"type": "websocket.close", "code": code, "reason": detail})
