"""Signing in, pairing devices and managing them."""

from __future__ import annotations

import asyncio
import json
import socket
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from .. import audit, i18n, tailscale
from ..devices import SESSION_TTL_SECONDS, consume_local_ticket
from ..middleware import (
    LEGACY_SESSION_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    close_live_connections,
    is_direct_local_scope,
    session_cookie,
    session_cookie_name,
)
from ..request_body import json_model
from ..schemas import AuthSessionReq, PairRequest, RenameDeviceRequest
from ..secret_compare import same_secret
from ..server_shared import _make_qr_data_uri, pairing_address
from .context import ServerContext


def register(app: FastAPI, ctx: ServerContext) -> None:
    cfg_mgr = ctx.cfg_mgr
    device_store = ctx.device_store
    schedules = ctx.schedules

    @app.post("/auth/session")
    async def create_auth_session(req: AuthSessionReq, request: Request) -> JSONResponse:
        raw_tok = req.token.strip()
        expected = cfg_mgr.config.api_token
        if is_direct_local_scope(request.scope) and consume_local_ticket(raw_tok):
            raw_tok = expected
        dev = device_store.authenticate_token(raw_tok, ip=request.client.host if request.client else "")
        if dev is not None:
            sid = device_store.create_session(dev["device_id"], dev["scope"])
        elif expected and same_secret(expected, raw_tok):
            sid = device_store.create_session("master", "master")
        else:
            raise HTTPException(status_code=401, detail="Invalid token")
        audit.record("web_login", ip=request.client.host if request.client else "")
        is_https = (
            request.url.scheme == "https"
            or request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower() == "https"
        )
        resp = JSONResponse({"ok": True})
        resp.set_cookie(
            key=session_cookie_name(request.headers.get("host", "")),
            value=sid,
            httponly=True,
            samesite="strict",
            secure=is_https,
            path="/",
            max_age=SESSION_TTL_SECONDS,  # as long as the server keeps it: closing the browser does not log out (REV-003)
        )
        return resp

    @app.post("/auth/logout")
    async def logout_auth_session(request: Request) -> JSONResponse:
        sid = session_cookie(request.cookies, request.headers.get("host", ""))
        if sid:
            device_store.revoke_session(sid)
            audit.record("web_logout", ip=request.client.host if request.client else "")
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(key=session_cookie_name(request.headers.get("host", "")), path="/")
        resp.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
        resp.delete_cookie(key=LEGACY_SESSION_COOKIE_NAME, path="/")
        return resp

    @app.post("/pair/code")
    @app.post("/api/setup/pair-code")
    async def create_pairing_code(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = {}
        try:
            parsed = await request.json()
            if isinstance(parsed, dict):
                body = parsed
        except Exception:
            pass
        scope = str(body.get("scope") or "full").strip().lower()
        name_hint = str(body.get("name_hint") or "").strip()
        pair = device_store.create_pairing_code(scope=scope, name_hint=name_hint)
        cfg = cfg_mgr.config
        node_url, tls_active, cert_sha256 = pairing_address(cfg, cfg_mgr.data_dir)
        # Only when the owner asks for it: otherwise the code carries the same address as always (SEG-13).
        if body.get("via") == "tailscale":
            name = await asyncio.to_thread(tailscale.dns_name)
            if not name or not await asyncio.to_thread(tailscale.answers, name, cfg.port):
                raise HTTPException(status_code=409, detail="The server does not answer over Tailscale. Check it is connected and accepts connections from your network.")
            node_url = f"{'https' if tls_active else 'http'}://{name}:{cfg.port}"
        pairing_obj: dict[str, Any] = {"name": socket.gethostname(), "url": node_url, "code": pair["code"]}
        if cfg.tls_mode == "self_signed" and cert_sha256:
            pairing_obj["cert_sha256"] = cert_sha256
        return {**pair, "pairing": pairing_obj, "qr_data_uri": _make_qr_data_uri(json.dumps(pairing_obj, ensure_ascii=False))}

    @app.post("/pair")
    async def exchange_pairing_code_endpoint(request: Request) -> dict[str, Any]:
        req = await json_model(request, PairRequest)  # a broken body answers 400 and counts as a failed attempt
        code, name = req.code, req.name
        ip = request.client.host if request.client else ""
        issued = device_store.exchange_pairing_code(code, name=name, ip=ip)
        if issued:
            audit.record("device_paired", name, ip)
        if issued is None:
            raise HTTPException(status_code=401, detail="Invalid or expired pairing code")
        return issued

    @app.post("/notices/new-device/{device_id}/ack")
    async def acknowledge_new_device(device_id: str) -> dict[str, bool]:
        """«It is mine»: the alert about a newly paired device stops showing."""
        if not device_store.acknowledge(device_id):
            raise HTTPException(status_code=404, detail="Device not found")
        return {"ok": True}

    @app.get("/devices")
    @app.get("/api/setup/devices")
    async def list_paired_devices() -> dict[str, Any]:
        return {"devices": device_store.list_devices()}

    @app.patch("/devices/{device_id}")
    @app.patch("/api/setup/devices/{device_id}")
    async def rename_paired_device(device_id: str, request: Request) -> dict[str, Any]:
        req = await json_model(request, RenameDeviceRequest)
        if not device_store.rename_device(device_id, req.name):
            raise HTTPException(status_code=404, detail="Device not found or invalid name")
        return {"ok": True}

    @app.delete("/devices/{device_id}")
    @app.delete("/api/setup/devices/{device_id}")
    async def revoke_paired_device(device_id: str) -> dict[str, Any]:
        if not device_store.revoke_device(device_id):
            raise HTTPException(status_code=404, detail="Device not found")
        audit.record("device_revoked", device_id)  # only once it really existed and was revoked
        schedules.disable_of(device_id)  # what it left programmed must not go on running
        await close_live_connections([device_id])
        return {"ok": True}

    @app.post("/devices/logout-all")
    @app.post("/api/setup/devices/logout-all")
    async def logout_all_devices() -> dict[str, Any]:
        revoked = device_store.revoke_all_sessions()
        audit.record("sessions_closed", i18n.t("{} sessions", revoked))
        await close_live_connections(None)
        return {"ok": True, "revoked_sessions": revoked}
