"""Review of the device-token work (E3): management through the setup aliases, disk writes and stored XSS."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import Any

from test_device_tokens import _ok_app, _run_asgi

from loro_api.config import ConfigManager
from loro_api.devices import DeviceStore
from loro_api.middleware import BearerAuthMiddleware

WEB = Path(__file__).resolve().parents[1] / "loro_api" / "web"
MANAGEMENT = [("POST", "/api/setup/pair-code"), ("GET", "/api/setup/devices"), ("DELETE", "/api/setup/devices/abc"),
              ("POST", "/api/setup/devices/logout-all"), ("POST", "/api/setup/token/regenerate"),
              ("POST", "/api/setup/config"), ("POST", "/pair/code"), ("GET", "/devices"), ("DELETE", "/devices/abc")]


def request(mw: BearerAuthMiddleware, method: str, path: str, *, token: str = "", client: str = "192.168.1.9",
            host: str = "mac.local:8765") -> int:
    headers = [(b"host", host.encode())]
    if token:
        headers.append((b"authorization", f"Bearer {token}".encode()))
    res = _run_asgi(mw, {"type": "http", "method": method, "path": path, "query_string": b"", "scheme": "http",
                         "client": (client, 1234), "headers": headers})
    return int(res[0]["status"])


class ManagementTests(unittest.TestCase):
    def make(self) -> tuple[BearerAuthMiddleware, DeviceStore, dict[str, Any], tempfile.TemporaryDirectory[str]]:
        tmp = tempfile.TemporaryDirectory()
        root = Path(tmp.name)
        cfg = ConfigManager(root)
        cfg.config.api_token = "master-secret"
        store = DeviceStore(root / "devices.json")
        issued = store.exchange_pairing_code(store.create_pairing_code(scope="full")["code"], name="Móvil")
        assert issued is not None
        return BearerAuthMiddleware(_ok_app, cfg, device_store=store), store, issued, tmp

    def test_a_paired_phone_cannot_manage_devices_or_settings_through_any_alias(self) -> None:
        mw, _, issued, tmp = self.make()
        with tmp:
            for method, path in MANAGEMENT:
                # before: only "/devices" and "/pair/code" were guarded, so every /api/setup/* alias let a full-scope
                # device mint pairing codes, revoke the others or regenerate the master token
                self.assertEqual(request(mw, method, path, token=issued["token"]), 403, f"{method} {path}")

    def test_the_owner_still_manages_with_the_master_token_and_locally(self) -> None:
        mw, _, _, tmp = self.make()
        with tmp:
            for method, path in MANAGEMENT:
                self.assertEqual(request(mw, method, path, token="master-secret"), 200, f"{method} {path}")
            self.assertEqual(request(mw, "GET", "/api/setup/devices", client="127.0.0.1", host="127.0.0.1:8765"), 200)  # the Mac itself, no token

    def test_a_paired_phone_still_uses_the_normal_api(self) -> None:
        mw, _, issued, tmp = self.make()
        with tmp:
            self.assertEqual(request(mw, "GET", "/status", token=issued["token"]), 200)
            self.assertEqual(request(mw, "POST", "/chat/stream", token=issued["token"]), 200)


class WriteThrottleTests(unittest.TestCase):
    def test_authenticating_does_not_rewrite_devices_json_on_every_request(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = DeviceStore(Path(tmp) / "devices.json")
            issued = store.exchange_pairing_code(store.create_pairing_code()["code"], name="Móvil", ip="10.0.0.2")
            assert issued is not None
            sid = store.create_session(issued["device_id"], "full")
            writes = 0
            original = store._write_doc

            def counting(doc: dict[str, Any]) -> None:
                nonlocal writes
                writes += 1
                original(doc)

            store._write_doc = counting  # type: ignore[method-assign]
            for _ in range(50):  # a client polling every second or two
                self.assertIsNotNone(store.authenticate_token(issued["token"], ip="10.0.0.2"))
                self.assertIsNotNone(store.authenticate_session(sid))
            self.assertEqual(writes, 0)  # before: 100 writes (each with fsync)
            self.assertIsNotNone(store.authenticate_token(issued["token"], ip="10.0.0.99"))  # a new address is worth a write
            self.assertEqual(writes, 1)

    def test_last_used_is_refreshed_once_it_is_old(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = DeviceStore(Path(tmp) / "devices.json")
            issued = store.exchange_pairing_code(store.create_pairing_code()["code"], ip="10.0.0.2")
            assert issued is not None
            doc = store._read_doc()
            doc["devices"][0]["last_used_at"] = "2020-01-01T00:00:00+00:00"
            store._write_doc(doc)
            store.authenticate_token(issued["token"], ip="10.0.0.2")
            self.assertNotEqual(store.list_devices()[0]["last_used_at"], "2020-01-01T00:00:00+00:00")


class StoredXssTests(unittest.TestCase):
    def test_device_names_come_from_the_client_so_the_setup_page_must_escape_them(self) -> None:
        html = (WEB / "setup.html").read_text(encoding="utf-8")
        html += "".join(path.read_text(encoding="utf-8") for path in sorted((WEB / "static").glob("setup-*.js")))
        for raw in ("${d.name}", "${d.last_ip", "${d.id}", "${data.code}"):
            self.assertNotIn(raw, html, f"unescaped {raw} in setup.html")
        self.assertIn("${esc(d.name)}", html)


if __name__ == "__main__":
    unittest.main()
