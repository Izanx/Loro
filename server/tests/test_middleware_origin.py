"""Host / Origin checks of the security middleware (sprint «optimización», A2)."""

from __future__ import annotations

import asyncio
import unittest
from types import SimpleNamespace
from typing import Any

from loro_api.middleware import BearerAuthMiddleware, _extract_auth_token, host_allowed

TOKEN = "t" * 40


class _Sessions:
    """Stands in for the device store: one browser session of a full-permission device."""

    def authenticate_token(self, raw: str, ip: str = "") -> None:
        return None

    def authenticate_session(self, sid: str) -> dict[str, str] | None:
        return {"device_id": "d1", "scope": "full"} if sid == "sid123" else None


def run(scope_type: str, path: str, *, client: str = "127.0.0.1", method: str = "GET",
        headers: dict[str, str] | None = None, public_url: str = "", device_store: Any = None) -> tuple[bool, int | None]:
    """Returns (inner app was reached, rejection status or close code)."""
    reached = False
    sent: list[dict[str, Any]] = []

    async def inner(scope: dict[str, Any], receive: Any, send: Any) -> None:
        nonlocal reached
        reached = True

    cfg = SimpleNamespace(config=SimpleNamespace(api_token=TOKEN, public_url=public_url))
    mw = BearerAuthMiddleware(inner, cfg, device_store)  # type: ignore[arg-type]
    scope = {
        "type": scope_type, "path": path, "method": method, "query_string": b"",
        "scheme": "ws" if scope_type == "websocket" else "http", "client": (client, 5000),
        "headers": [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()],
    }

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    async def receive() -> dict[str, Any]:
        return {"type": "http.request"}

    asyncio.run(mw(scope, receive, send))
    status = next((m.get("status") or m.get("code") for m in sent if m["type"] in ("http.response.start", "websocket.close")), None)
    return reached, status


class HealthProbeTests(unittest.TestCase):
    """The update waiter asks `/health` with no key, from this computer only (a packaged update never confirmed without it)."""

    def test_local_get_health_needs_no_key(self) -> None:
        self.assertTrue(run("http", "/health", headers={"host": "127.0.0.1:8765"})[0])

    def test_health_from_elsewhere_or_with_a_foreign_host_still_needs_a_key(self) -> None:
        self.assertEqual(run("http", "/health", client="192.168.1.20", headers={"host": "192.168.1.5:8765"})[1], 401)
        self.assertEqual(run("http", "/health", headers={"host": "evil.example:8765"})[1], 401)

    def test_only_get_health_is_open(self) -> None:
        self.assertEqual(run("http", "/health", method="POST", headers={"host": "127.0.0.1:8765"})[1], 401)


class SetupRouteTests(unittest.TestCase):
    def test_local_visit_with_loopback_host_is_allowed(self) -> None:
        for host in ("127.0.0.1:8765", "localhost:8765", "[::1]:8765", "127.0.0.1"):
            self.assertTrue(run("http", "/api/setup/state", headers={"host": host})[0], host)

    def test_dns_rebinding_host_is_not_treated_as_local(self) -> None:
        reached, status = run("http", "/api/setup/state", headers={"host": "evil.example:8765"})
        self.assertFalse(reached)
        self.assertEqual(status, 401)

    def test_cross_site_post_is_refused(self) -> None:
        for extra in ({"origin": "http://evil.example"}, {"origin": "null"},
                      {"origin": "http://localhost:3000"},  # another local app on another port
                      {"sec-fetch-site": "cross-site"}, {"sec-fetch-site": "same-site"}):
            reached, _ = run("http", "/api/setup/config", method="POST", headers={"host": "127.0.0.1:8765", **extra})
            self.assertFalse(reached, extra)

    def test_same_origin_post_is_allowed(self) -> None:
        for extra in ({"origin": "http://127.0.0.1:8765"}, {"origin": "http://127.0.0.1:8765", "sec-fetch-site": "same-origin"},
                      {"sec-fetch-site": "none"}):
            owner = {"host": "127.0.0.1:8765", "authorization": f"Bearer {TOKEN}", **extra}
            reached, _ = run("http", "/api/setup/config", method="POST", headers=owner)
            self.assertTrue(reached, extra)

    def test_welcome_opens_after_the_jump_from_http_to_https(self) -> None:
        """Applying the connection restarts over HTTPS: the browser calls that navigation cross-site, and the
        page must still open (it was answering «Unauthorized»)."""
        jump = {"host": "127.0.0.1:8765", "sec-fetch-site": "cross-site", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document"}
        for path in ("/welcome", "/setup", "/ui"):
            self.assertTrue(run("http", path, headers=jump)[0], path)

    def test_cross_site_requests_to_setup_data_stay_refused(self) -> None:
        base = {"host": "127.0.0.1:8765", "sec-fetch-site": "cross-site"}
        for extra in ({"sec-fetch-mode": "cors", "sec-fetch-dest": "empty"},
                      {"sec-fetch-mode": "navigate", "sec-fetch-dest": "iframe"},
                      {"sec-fetch-mode": "navigate", "sec-fetch-dest": "document", "origin": "http://evil.example"}):
            self.assertFalse(run("http", "/welcome", headers={**base, **extra})[0], extra)
        navigate = {**base, "sec-fetch-mode": "navigate", "sec-fetch-dest": "document"}
        self.assertFalse(run("http", "/api/setup/state", headers=navigate)[0])

    def test_changing_settings_on_this_computer_needs_the_key(self) -> None:
        for path in ("/api/setup/config", "/api/setup/pair-code", "/api/setup/token/regenerate"):
            reached, status = run("http", path, method="POST", headers={"host": "127.0.0.1:8765"})
            self.assertEqual((reached, status), (False, 401), path)

    def test_remote_client_never_gets_the_local_exemption(self) -> None:
        reached, status = run("http", "/api/setup/state", client="192.168.1.20", headers={"host": "127.0.0.1:8765"})
        self.assertFalse(reached)
        self.assertEqual(status, 401)


class WebSocketOriginTests(unittest.TestCase):
    AUTH = {"authorization": f"Bearer {TOKEN}", "host": "mac.local:8765"}

    def test_native_client_without_origin_is_allowed(self) -> None:
        self.assertTrue(run("websocket", "/ws/chat", client="192.168.1.20", headers=self.AUTH)[0])

    def test_same_origin_browser_is_allowed(self) -> None:
        headers = {**self.AUTH, "origin": "http://mac.local:8765"}
        self.assertTrue(run("websocket", "/ws/chat", client="192.168.1.20", headers=headers)[0])

    def test_foreign_origin_is_closed_even_with_a_valid_token(self) -> None:
        headers = {**self.AUTH, "origin": "https://evil.example"}
        reached, code = run("websocket", "/ws/chat", client="192.168.1.20", headers=headers)
        self.assertFalse(reached)
        self.assertEqual(code, 4403)

    def test_public_url_and_forwarded_host_count_as_same_origin(self) -> None:
        proxied = {"authorization": f"Bearer {TOKEN}", "host": "127.0.0.1:8765", "origin": "https://loro.example.com"}
        self.assertTrue(run("websocket", "/ws/chat", headers=proxied, public_url="https://loro.example.com")[0])
        forwarded = {**proxied, "x-forwarded-host": "loro.example.com"}
        self.assertTrue(run("websocket", "/ws/chat", headers=forwarded)[0])
        self.assertFalse(run("websocket", "/ws/chat", headers=proxied)[0])


class UnchangedBehaviourTests(unittest.TestCase):
    def test_authenticated_http_from_any_host_still_works(self) -> None:
        headers = {"authorization": f"Bearer {TOKEN}", "host": "mac.local:8765"}
        self.assertTrue(run("http", "/tasks", client="192.168.1.20", headers=headers)[0])

    def test_mcp_call_from_the_local_process_still_works(self) -> None:
        self.assertTrue(run("http", "/mcp/call", method="POST", headers={"host": "127.0.0.1:8765"})[0])

    def test_http_without_token_is_still_unauthorized(self) -> None:
        reached, status = run("http", "/tasks", client="192.168.1.20", headers={"host": "mac.local:8765"})
        self.assertEqual((reached, status), (False, 401))


class CspTests(unittest.TestCase):
    @staticmethod
    def headers_of(path: str) -> dict[str, str]:
        async def inner(scope: dict[str, Any], receive: Any, send: Any) -> None:
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        mw = BearerAuthMiddleware(inner, SimpleNamespace(config=SimpleNamespace(api_token=TOKEN, public_url="")))  # type: ignore[arg-type]
        sent: list[dict[str, Any]] = []

        async def send(message: dict[str, Any]) -> None:
            sent.append(message)

        async def receive() -> dict[str, Any]:
            return {"type": "http.request"}

        scope = {"type": "http", "path": path, "method": "GET", "query_string": b"", "client": ("127.0.0.1", 5000),
                 "headers": [(b"host", b"127.0.0.1:8765")]}
        asyncio.run(mw(scope, receive, send))
        start = next(m for m in sent if m["type"] == "http.response.start")
        return {k.decode(): v.decode() for k, v in start["headers"]}

    def test_pages_carry_a_csp_that_closes_the_useful_doors(self) -> None:
        csp = self.headers_of("/chat")["content-security-policy"]
        for directive in ("default-src 'self'", "object-src 'none'", "base-uri 'self'", "form-action 'self'", "connect-src 'self'", "frame-src 'self' https: http:"):
            self.assertIn(directive, csp)
        self.assertNotIn("cdn.", csp)  # the libraries are served locally now

    def test_previews_of_the_owners_app_are_left_alone(self) -> None:
        self.assertNotIn("content-security-policy", self.headers_of("/preview/abc/index.html"))


class _FullDevice:
    def authenticate_token(self, raw: str, ip: str = "") -> dict[str, str] | None:
        return {"device_id": "d1", "scope": "full"} if raw == "phone" else None

    def authenticate_session(self, sid: str) -> None:
        return None


class OwnerOnlySettingsTests(unittest.TestCase):
    """SEC-08: where updates come from and which tools exist are the owner's, not a full phone's."""

    PHONE = {"authorization": "Bearer phone", "host": "mac.local:8765"}

    def test_full_phone_cannot_change_the_update_source_or_the_tools(self) -> None:
        for path in ("/updates", "/mcp/config"):
            reached, status = run("http", path, client="192.168.1.20", method="PUT", device_store=_FullDevice(), headers=self.PHONE)
            self.assertEqual((reached, status), (False, 403), path)

    def test_full_phone_can_still_read_them(self) -> None:
        self.assertTrue(run("http", "/updates", client="192.168.1.20", device_store=_FullDevice(), headers=self.PHONE)[0])

    def test_the_owner_token_can_change_them(self) -> None:
        owner = {"authorization": f"Bearer {TOKEN}", "host": "mac.local:8765"}
        self.assertTrue(run("http", "/updates", client="192.168.1.20", method="PUT", device_store=_FullDevice(), headers=owner)[0])


class UploadSizeTests(unittest.TestCase):
    """SEC-07 / FSG-10: an upload bigger than the cap is refused before it is written anywhere."""

    OWNER = {"authorization": f"Bearer {TOKEN}", "host": "mac.local:8765"}

    def test_a_huge_declared_upload_is_refused_with_413(self) -> None:
        for path in ("/upload", "/workspace/upload"):
            headers = {**self.OWNER, "content-length": str(50 * 1024 * 1024 * 1024)}
            reached, status = run("http", path, client="192.168.1.20", method="POST", headers=headers)
            self.assertEqual((reached, status), (False, 413), path)

    def test_a_normal_upload_goes_through(self) -> None:
        headers = {**self.OWNER, "content-length": str(5 * 1024 * 1024)}
        self.assertTrue(run("http", "/upload", client="192.168.1.20", method="POST", headers=headers)[0])

    def test_other_routes_are_not_affected_by_the_upload_cap(self) -> None:
        headers = {**self.OWNER, "content-length": str(200 * 1024 * 1024)}
        self.assertTrue(run("http", "/speech/transcribe", client="192.168.1.20", method="POST", headers=headers)[0])


class CookieWritesOriginTests(unittest.TestCase):
    """SEG-16: a browser session may write only from its own origin."""

    def test_cookie_write_from_another_origin_is_refused(self) -> None:
        reached, code = run("http", "/devices/abc", method="DELETE", device_store=_Sessions(),
                            headers={"cookie": "loro_session=sid123", "origin": "http://127.0.0.1:9999"})
        self.assertFalse(reached)
        self.assertEqual(code, 403)

    def test_cookie_write_from_the_same_origin_passes(self) -> None:
        reached, _ = run("http", "/devices/abc", method="DELETE", device_store=_Sessions(),
                         headers={"cookie": "loro_session=sid123", "origin": "http://127.0.0.1:8765",
                                  "host": "127.0.0.1:8765"})
        self.assertTrue(reached)


class HostAllowedTests(unittest.TestCase):
    """SEG-16: `host_allowed` rejects DNS rebinding attacks while allowing legitimate local names."""

    def _scope(self, host: str) -> dict[str, Any]:
        return {"headers": [(b"host", host.encode())], "path": "/test"}

    def test_loopback_is_allowed(self) -> None:
        for host in ("127.0.0.1:8765", "localhost", "[::1]:8765"):
            self.assertTrue(host_allowed(self._scope(host), None), host)

    def test_ip_address_is_allowed(self) -> None:
        self.assertTrue(host_allowed(self._scope("192.168.1.20:8765"), None))

    def test_local_names_are_allowed(self) -> None:
        for host in ("mac.local:8765", "desktop.home:8765", "dev.lan", "host.internal"):
            self.assertTrue(host_allowed(self._scope(host), None), host)

    def test_public_url_is_allowed(self) -> None:
        cfg = SimpleNamespace(config=SimpleNamespace(public_url="https://loro.example.com"))
        self.assertTrue(host_allowed(self._scope("loro.example.com"), cfg))

    def test_reserved_example_domains_are_allowed(self) -> None:
        self.assertTrue(host_allowed(self._scope("mac.tail1234.ts.net:8765"), None))

    def test_arbitrary_multi_label_name_is_refused(self) -> None:
        self.assertFalse(host_allowed(self._scope("evil.com:8765"), None))

    def test_single_label_name_is_allowed(self) -> None:
        self.assertTrue(host_allowed(self._scope("testserver:8765"), None))

    def test_missing_host_header_is_allowed(self) -> None:
        self.assertTrue(host_allowed({"headers": [], "path": "/test"}, None))


class TokenInQueryTests(unittest.TestCase):
    """SEG-08: `_extract_auth_token` no longer reads the `token` query parameter."""

    def test_query_string_token_is_ignored(self) -> None:
        self.assertEqual(_extract_auth_token([], b"token=abc123"), "")

    def test_bearer_header_still_works(self) -> None:
        self.assertEqual(_extract_auth_token([(b"authorization", b"Bearer abc123")], b""), "abc123")

    def test_cookie_still_works(self) -> None:
        self.assertEqual(_extract_auth_token([(b"cookie", b"loro_session=sid123")], b""), "sid123")

    def test_no_token_returns_empty(self) -> None:
        self.assertEqual(_extract_auth_token([], b""), "")


if __name__ == "__main__":
    unittest.main()
