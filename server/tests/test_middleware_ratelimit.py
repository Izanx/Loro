"""Failed-attempt limiter of the security middleware (sprint «optimización», A4)."""

from __future__ import annotations

import asyncio
import unittest
from types import SimpleNamespace
from typing import Any

from loro_api import middleware
from loro_api.middleware import BearerAuthMiddleware

TOKEN = "t" * 40


def make(inner_status: int | None = None, *, behind_proxy: bool = False) -> BearerAuthMiddleware:
    async def inner(scope: dict[str, Any], receive: Any, send: Any) -> None:
        if inner_status is not None:
            await send({"type": "http.response.start", "status": inner_status, "headers": []})
            await send({"type": "http.response.body", "body": b"{}"})

    cfg = SimpleNamespace(config=SimpleNamespace(api_token=TOKEN, public_url="", behind_proxy=behind_proxy))
    return BearerAuthMiddleware(inner, cfg)  # type: ignore[arg-type]


def call(mw: BearerAuthMiddleware, path: str, *, peer: str, headers: dict[str, str] | None = None,
         method: str = "GET") -> int | None:
    scope = {"type": "http", "path": path, "method": method, "query_string": b"", "scheme": "http",
             "client": (peer, 5000), "headers": [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]}
    sent: list[dict[str, Any]] = []

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    async def receive() -> dict[str, Any]:
        return {"type": "http.request"}

    asyncio.run(mw(scope, receive, send))
    return next((m["status"] for m in sent if m["type"] == "http.response.start"), None)


class Ipv6LimiterTests(unittest.TestCase):
    """SEC-09: one IPv6 network is one attacker; changing the last 64 bits does not give a fresh counter."""

    def test_addresses_of_the_same_64_share_a_counter(self) -> None:
        self.assertEqual(middleware.limiter_key("2001:db8:1:2::1"), middleware.limiter_key("2001:db8:1:2:aaaa:bbbb:cccc:dddd"))
        self.assertNotEqual(middleware.limiter_key("2001:db8:1:2::1"), middleware.limiter_key("2001:db8:1:3::1"))

    def test_ipv4_loopback_and_garbage_are_left_alone(self) -> None:
        for value in ("192.168.1.5", "127.0.0.1", "::1", "unknown", "fe80::1%en0x"):
            self.assertIn(middleware.limiter_key(value), (value, "fe80::/64"))
        self.assertEqual(middleware.limiter_key("::ffff:10.0.0.7"), "10.0.0.7")

    def test_guessing_from_many_addresses_of_one_network_is_stopped(self) -> None:
        mw = make(200)
        statuses = [call(mw, "/tasks", peer=f"2001:db8:1:2::{i:x}", headers={"host": "mac.local", "authorization": "Bearer nope"})
                    for i in range(1, 30)]
        self.assertIn(429, statuses)


class RemainingSec09Tests(unittest.TestCase):
    def test_a_tab_with_no_session_does_not_lock_the_owner_out(self) -> None:
        mw = make(200)
        peer = "192.168.1.20"
        # Opening the chat without a session fires several 401s each time; none of them is a guess.
        statuses = {call(mw, "/status", peer=peer, headers={"host": "mac.local:8765"}) for _ in range(40)}
        self.assertEqual(statuses, {401})
        self.assertEqual(call(mw, "/auth/session", peer=peer, headers={"host": "mac.local:8765"}, method="POST"), 200)

    def test_a_good_key_goes_in_while_others_behind_the_same_address_fail(self) -> None:
        mw = make(200)
        peer, host = "192.168.1.30", "mac.local:8765"
        for _ in range(40):
            last = call(mw, "/status", peer=peer, headers={"host": host, "authorization": "Bearer nope"})
        self.assertEqual(last, 429)
        self.assertEqual(call(mw, "/status", peer=peer, headers={"host": host, "authorization": f"Bearer {TOKEN}"}), 200)
        mw.cfg_mgr.config.api_token = "1234"  # one the owner made up could be guessed: it waits
        self.assertEqual(call(mw, "/status", peer=peer, headers={"host": host, "authorization": "Bearer 1234"}), 429)

    def test_a_wrong_key_still_counts_as_a_guess(self) -> None:
        mw = make(200)
        wrong = {"host": "mac.local:8765", "authorization": "Bearer nope"}
        statuses = [call(mw, "/status", peer="192.168.1.21", headers=wrong) for _ in range(30)]
        self.assertIn(429, [call(mw, "/auth/session", peer="192.168.1.21", headers={"host": "mac.local:8765"}, method="POST")] + statuses)

    def test_a_page_of_another_site_cannot_burn_the_owners_failure_budget(self) -> None:
        mw = make(200)
        hostile = {"host": "mac.local:8765", "origin": "https://evil.example"}
        statuses = {call(mw, "/pair", peer="192.168.1.9", headers=hostile, method="POST") for _ in range(30)}
        self.assertEqual(statuses, {403})
        # the owner's own address still has its whole budget
        self.assertEqual(call(mw, "/pair", peer="192.168.1.9", headers={"host": "mac.local:8765"}, method="POST"), 200)

    def test_every_route_shares_the_global_cap_but_a_valid_key_is_not_held_back(self) -> None:
        mw = make(200)
        for n in range(mw._max_global_failures):
            call(mw, "/tasks", peer=f"10.0.{n // 250}.{n % 250 + 1}", headers={"host": "mac.local", "authorization": "Bearer nope"})
        self.assertEqual(call(mw, "/tasks", peer="10.9.9.9", headers={"host": "mac.local", "authorization": "Bearer nope"}), 429)
        self.assertEqual(call(mw, "/tasks", peer="10.9.9.9", headers={"host": "mac.local", "authorization": f"Bearer {TOKEN}"}), 200)

    def test_the_security_log_gets_one_line_per_source_and_minute(self) -> None:
        from unittest import mock

        mw = make(200)
        with mock.patch.object(middleware.audit, "record") as record:
            for _ in range(10):
                call(mw, "/tasks", peer="192.168.1.50", headers={"host": "mac.local", "authorization": "Bearer nope"})
        self.assertEqual(sum(1 for c in record.call_args_list if c.args[0] == "access_failed"), 1)


class BehindProxyTests(unittest.TestCase):
    """Review SEC-01: a proxy or tunnel on this computer makes every client look local; the setting turns «local» off."""

    LOCAL = {"host": "127.0.0.1:8765"}

    def setUp(self) -> None:
        self.addCleanup(setattr, middleware, "_behind_proxy", False)  # a module-level flag: leave it as found

    def test_without_the_setting_the_peer_on_loopback_is_this_computer(self) -> None:
        self.assertEqual(call(make(200), "/api/setup/devices", peer="127.0.0.1", headers=self.LOCAL), 200)

    def test_with_the_setting_nobody_is_this_computer_and_the_key_is_asked(self) -> None:
        mw = make(200, behind_proxy=True)
        self.assertEqual(call(mw, "/api/setup/devices", peer="127.0.0.1", headers=self.LOCAL), 401)
        self.assertEqual(call(mw, "/api/setup/devices", peer="127.0.0.1",
                              headers={**self.LOCAL, "authorization": f"Bearer {TOKEN}"}), 200)

    def test_the_setting_follows_the_configuration_without_a_restart(self) -> None:
        mw = make(200)
        self.assertEqual(call(mw, "/api/setup/devices", peer="127.0.0.1", headers=self.LOCAL), 200)
        mw.cfg_mgr.config.behind_proxy = True
        self.assertEqual(call(mw, "/api/setup/devices", peer="127.0.0.1", headers=self.LOCAL), 401)
        mw.cfg_mgr.config.behind_proxy = False


class NonAsciiTokenTests(unittest.TestCase):
    def test_a_token_with_accents_is_a_plain_failure_that_counts(self) -> None:
        mw = make()
        statuses = [call(mw, "/tasks", peer="203.0.113.8", headers={"authorization": "Bearer é€"}) for _ in range(25)]
        self.assertEqual(statuses[:20], [401] * 20)  # before: a TypeError, a 500 that never counted
        self.assertEqual(statuses[20:], [429] * 5)

    def test_the_right_token_still_gets_in(self) -> None:
        self.assertEqual(call(make(200), "/tasks", peer="203.0.113.9", headers={"authorization": f"Bearer {TOKEN}"}), 200)


class LoginBodyLimitTests(unittest.TestCase):
    def test_a_huge_login_body_is_refused_before_it_is_read(self) -> None:
        mw = make(401)
        self.assertEqual(call(mw, "/auth/session", peer="203.0.113.10", method="POST",
                              headers={"content-length": str(40 * 1024 * 1024)}), 413)
        self.assertEqual(call(mw, "/pair", peer="203.0.113.10", method="POST",
                              headers={"content-length": "200"}), 401)  # a normal one goes through

    def test_a_chunked_body_is_cut_at_the_limit(self) -> None:
        seen: list[int] = []

        async def inner(scope: dict[str, Any], receive: Any, send: Any) -> None:
            total = 0
            while True:
                message = await receive()
                total += len(message.get("body", b""))
                if not message.get("more_body"):
                    break
            seen.append(total)
            await send({"type": "http.response.start", "status": 400, "headers": []})
            await send({"type": "http.response.body", "body": b"{}"})

        cfg = SimpleNamespace(config=SimpleNamespace(api_token=TOKEN, public_url=""))
        mw = BearerAuthMiddleware(inner, cfg)  # type: ignore[arg-type]
        chunks = [{"type": "http.request", "body": b"x" * 40_000, "more_body": True} for _ in range(10)]
        chunks.append({"type": "http.request", "body": b"", "more_body": False})
        scope = {"type": "http", "path": "/pair", "method": "POST", "query_string": b"", "scheme": "http",
                 "client": ("203.0.113.11", 5000), "headers": []}

        async def receive() -> dict[str, Any]:
            return chunks.pop(0)

        async def send(message: dict[str, Any]) -> None:
            return None

        asyncio.run(mw(scope, receive, send))
        self.assertLessEqual(seen[0], 64 * 1024 + 40_000)  # never the 400 KB that were sent


class ProxyHeaderTrustTests(unittest.TestCase):
    def test_a_remote_client_cannot_rotate_its_counter_with_a_header(self) -> None:
        mw = make()
        statuses = [call(mw, "/tasks", peer="203.0.113.7", headers={"authorization": "Bearer nope", "x-forwarded-for": f"198.51.100.{i}"}) for i in range(25)]
        self.assertEqual(statuses[:20], [401] * 20)
        self.assertEqual(statuses[20:], [429] * 5)  # before: every guess had a fresh counter and none was ever limited

    def test_behind_a_local_proxy_only_the_hop_it_added_counts(self) -> None:
        mw = make()
        statuses = [call(mw, "/tasks", peer="127.0.0.1", headers={"authorization": "Bearer nope", "x-forwarded-for": f"198.51.100.{i}, 203.0.113.9"})
                    for i in range(25)]
        self.assertEqual(statuses[20:], [429] * 5)

    def test_a_local_proxy_is_trusted_to_say_who_the_client_is(self) -> None:
        mw = make()
        for i in range(25):  # 25 different clients behind cloudflared, one failure each
            self.assertEqual(call(mw, "/tasks", peer="127.0.0.1", headers={"authorization": "Bearer nope", "cf-connecting-ip": f"198.51.100.{i}"}), 401)
        for _ in range(20):  # one client failing over and over
            call(mw, "/tasks", peer="127.0.0.1", headers={"authorization": "Bearer nope", "cf-connecting-ip": "198.51.100.200"})
        self.assertEqual(call(mw, "/tasks", peer="127.0.0.1", headers={"authorization": "Bearer nope", "cf-connecting-ip": "198.51.100.200"}), 429)
        self.assertEqual(call(mw, "/tasks", peer="127.0.0.1", headers={"authorization": "Bearer nope", "cf-connecting-ip": "198.51.100.201"}), 401)


class LoginLimitTests(unittest.TestCase):
    def test_failed_logins_are_limited_too(self) -> None:
        mw = make(inner_status=401)  # the endpoint answers 401 to a wrong token
        results = [call(mw, "/auth/session", peer="192.168.1.50", method="POST") for _ in range(24)]
        self.assertEqual(results[:20], [401] * 20)
        self.assertEqual(results[20:], [429] * 4)

    def test_successful_logins_do_not_count(self) -> None:
        mw = make(inner_status=200)
        self.assertEqual({call(mw, "/auth/session", peer="192.168.1.50", method="POST") for _ in range(40)}, {200})


class BoundedMemoryTests(unittest.TestCase):
    def test_the_counter_table_cannot_grow_without_limit(self) -> None:
        mw = make()
        mw._max_tracked_ips = 50
        for i in range(500):
            call(mw, "/tasks", peer=f"10.1.{i // 250}.{i % 250}")
        self.assertLessEqual(len(mw._failed_attempts), 51)


if __name__ == "__main__":
    unittest.main()
