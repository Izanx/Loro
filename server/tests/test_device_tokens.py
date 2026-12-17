"""Tests for E3: revocable per-device tokens, single-use pairing codes, readonly scope, and opaque sessions."""

from __future__ import annotations

import asyncio
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any

from loro_api.config import ConfigManager
from loro_api.devices import DeviceStore
from loro_api.middleware import BearerAuthMiddleware


async def _ok_app(scope: dict[str, Any], _receive: Any, send: Any) -> None:
    if scope["type"] == "websocket":
        await send({"type": "websocket.accept"})
        return
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"ok"})


def _run_asgi(mw: BearerAuthMiddleware, scope: dict[str, Any]) -> list[dict[str, Any]]:
    sent: list[dict[str, Any]] = []

    async def _receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def _send(msg: dict[str, Any]) -> None:
        sent.append(msg)

    asyncio.run(mw(scope, _receive, _send))
    return sent


class DeviceTokensTests(unittest.TestCase):
    def test_single_use_and_expiry_and_no_raw_token_on_disk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = DeviceStore(Path(tmp) / "devices.json")
            pair = store.create_pairing_code(scope="full", name_hint="Pixel")
            issued = store.exchange_pairing_code(pair["code"], name="Vivo", ip="192.168.1.5")
            self.assertIsNotNone(issued)
            assert issued is not None
            raw_token = issued["token"]

            # Second exchange of the same single-use code fails
            self.assertIsNone(store.exchange_pairing_code(pair["code"]))

            # Expired code fails
            pair2 = store.create_pairing_code(scope="readonly")
            store._pairing_codes[pair2["code"]]["expires_at"] = time.monotonic() - 1.0
            self.assertIsNone(store.exchange_pairing_code(pair2["code"]))

            # Raw token must never appear in devices.json
            disk_text = (Path(tmp) / "devices.json").read_text(encoding="utf-8")
            self.assertNotIn(raw_token, disk_text)

    def test_middleware_enforces_revocation_readonly_and_opaque_sessions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = ConfigManager(root)
            cfg.config.api_token = "master-secret"
            store = DeviceStore(root / "devices.json")
            mw = BearerAuthMiddleware(_ok_app, cfg, device_store=store)

            p_ro = store.create_pairing_code(scope="readonly")
            ro = store.exchange_pairing_code(p_ro["code"], name="Invitado")
            assert ro is not None

            # Readonly allows GET, blocks POST with 403 and WS with 4403
            get_res = _run_asgi(mw, {
                "type": "http", "method": "GET", "path": "/status", "client": ("192.168.1.9", 1234),
                "headers": [(b"authorization", f"Bearer {ro['token']}".encode())],
            })
            self.assertEqual(get_res[0]["status"], 200)

            post_res = _run_asgi(mw, {
                "type": "http", "method": "POST", "path": "/chat/stream", "client": ("192.168.1.9", 1234),
                "headers": [(b"authorization", f"Bearer {ro['token']}".encode())],
            })
            self.assertEqual(post_res[0]["status"], 403)

            ws_ro = _run_asgi(mw, {
                "type": "websocket", "path": "/ws", "client": ("192.168.1.9", 1234),
                "headers": [(b"authorization", f"Bearer {ro['token']}".encode())],
            })
            self.assertEqual(ws_ro[0]["code"], 4403)

            # Opaque session works and invalidates on device revocation
            sid = store.create_session(ro["device_id"], "readonly")
            self.assertNotEqual(sid, ro["token"])
            sess_ok = _run_asgi(mw, {
                "type": "http", "method": "GET", "path": "/status", "client": ("192.168.1.9", 1234),
                "headers": [(b"cookie", f"loro_session={sid}".encode())],
            })
            self.assertEqual(sess_ok[0]["status"], 200)

            self.assertTrue(store.revoke_device(ro["device_id"]))
            revoked_http = _run_asgi(mw, {
                "type": "http", "method": "GET", "path": "/status", "client": ("192.168.1.9", 1234),
                "headers": [(b"authorization", f"Bearer {ro['token']}".encode())],
            })
            self.assertEqual(revoked_http[0]["status"], 401)
            revoked_ws = _run_asgi(mw, {
                "type": "websocket", "path": "/ws", "client": ("192.168.1.9", 1234),
                "headers": [(b"authorization", f"Bearer {ro['token']}".encode())],
            })
            self.assertEqual(revoked_ws[0]["code"], 4401)
            revoked_sess = _run_asgi(mw, {
                "type": "http", "method": "GET", "path": "/status", "client": ("192.168.1.9", 1234),
                "headers": [(b"cookie", f"loro_session={sid}".encode())],
            })
            self.assertEqual(revoked_sess[0]["status"], 401)


if __name__ == "__main__":
    unittest.main()
