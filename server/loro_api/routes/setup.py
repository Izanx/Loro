"""The web pages and the server's own setup: permissions, engines, TLS, settings, token and logs."""

from __future__ import annotations

import asyncio
import errno
import hmac
import ipaddress
import platform
import socket
import subprocess
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, Response

from .. import audit, engine_manifests, i18n, project_secrets, tailscale
from ..autostart import disable_autostart, enable_autostart, is_autostart_enabled
from ..config import AutomationSettings
from ..engine_setup import describe_engines, detect_engine_bin, login_cache, test_engine
from ..helper_engine import JOBS as HELPER_JOBS
from ..keep_awake import AwakeHolder
from ..logging_setup import (
    apply_log_settings,
    clear_logs,
    export_logs_text,
    prune_expired_logs,
    read_log_stats,
)
from ..middleware import close_live_connections, is_direct_local_scope, proxy_hint, session_cookie
from ..notify_webhook import valid_webhook
from ..orchestrator.profiles import ProfileStore
from ..request_body import json_object
from ..schemas import AutostartRequest, SetupConfigRequest
from ..server_shared import _log_buffer, _resource_path, pairing_address
from ..tls import fallback_host, resolve_tls_materials
from .context import ServerContext


def _default_gateway() -> str | None:
    """The real IPv4 default gateway (macOS), or None if it cannot be read."""
    try:
        out = subprocess.run(
            ["route", "-n", "get", "default"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=0.5, check=False
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for line in out.splitlines():
        key, _, value = line.strip().partition(":")
        if key == "gateway":
            gateway = value.strip()
            try:
                return str(ipaddress.IPv4Address(gateway))
            except ValueError:
                return None
    return None

def _check_macos_local_network() -> bool | None:
    """True if the LAN is reachable, False if macOS blocks it, None if it cannot be told (REV-008).

    Probes the real default gateway, whatever the netmask. Only the errors macOS gives when Local
    Network access is denied count as blocked; no answer at all (timeout, no web on the router) is
    unknown, not blocked."""
    if platform.system() != "Darwin":
        return True
    gateway = _default_gateway()
    if not gateway:
        return None
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(0.8)
    try:
        err = sock.connect_ex((gateway, 80))
    except OSError:
        return None
    finally:
        sock.close()
    if err in (0, errno.ECONNREFUSED):  # the router answered: the network is reachable
        return True
    if err in (errno.EPERM, errno.EACCES, errno.EHOSTUNREACH):  # what macOS returns when it blocks
        return False
    return None


def register(app: FastAPI, ctx: ServerContext) -> None:
    cfg_mgr = ctx.cfg_mgr
    device_store = ctx.device_store
    ensure_registered_project = ctx.ensure_registered_project
    on_restart_requested = ctx.on_restart_requested
    schedules = ctx.schedules
    awake = ctx.awake

    # ------------------------------------------------------------------
    # Local Setup / Web UI & Token / QR Management
    # ------------------------------------------------------------------
    def _build_setup_payload() -> dict[str, Any]:
        cfg = cfg_mgr.config
        node_url, tls_active, cert_sha256 = pairing_address(cfg, cfg_mgr.data_dir)
        return {
            "os": platform.system(),
            "hostname": socket.gethostname(),
            "data_dir": str(cfg_mgr.data_dir),
            "config": cfg.to_public_dict(),
            "keep_awake_available": AwakeHolder.available(),
            "keep_awake_active": awake.active(),
            "autostart_enabled": is_autostart_enabled(),
            "tls_active": tls_active,
            "cert_sha256": cert_sha256,
            "local_url": node_url,
            # True when TLS is on but there is no certificate: the server then listens on this computer only (SEC-04).
            "tls_fallback": bool(fallback_host()),
            # A request came through a proxy or tunnel while «Behind a proxy or a tunnel» is off: the panel warns.
            "proxy_hint": proxy_hint(),
        }

    # One table for the pages and files of the web app: route -> (file, media type; None = HTML page) (REV-006).
    web_files: dict[str, tuple[str, str | None]] = {
        "/": ("chat.html", None), "/app": ("chat.html", None), "/chat": ("chat.html", None),
        "/setup": ("setup.html", None), "/ui": ("setup.html", None), "/welcome": ("welcome.html", None),
        "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
        "/sw.js": ("sw.js", "application/javascript"),
        "/icon-192.png": ("icon-192.png", "image/png"),
        "/icon-512.png": ("icon-512.png", "image/png"),
    }

    def _serve_web_file(name: str, media_type: str | None) -> Response:
        fp = _resource_path(f"web/{name}")
        if not fp.is_file():
            raise HTTPException(status_code=404, detail=f"{name} not found")
        if media_type is None:
            return HTMLResponse(fp.read_text(encoding="utf-8"))
        return FileResponse(path=str(fp), media_type=media_type)

    def _web_file_route(name: str, media_type: str | None) -> Callable[[], Response]:
        async def serve() -> Response:
            return _serve_web_file(name, media_type)
        return serve  # type: ignore[return-value]

    for _route, (_file, _media) in web_files.items():
        app.add_api_route(_route, _web_file_route(_file, _media), methods=["GET"],
                          response_class=HTMLResponse if _media is None else FileResponse)

    def _check_macos_disk_access() -> tuple[bool | None, list[str]]:
        if platform.system() != "Darwin":
            return True, []
        ext_vols: list[str] = []
        vols_dir = Path("/Volumes")
        if vols_dir.is_dir():
            try:
                for v in vols_dir.iterdir():
                    if v.is_dir() and not v.is_symlink() and v.name != "Macintosh HD":
                        ext_vols.append(str(v))
            except Exception:
                pass
        # ~/Library/Safari returns PermissionError immediately without blocking on TCC modal
        safari_dir = Path.home() / "Library/Safari"
        if safari_dir.exists():
            try:
                next(safari_dir.iterdir(), None)
                return True, ext_vols
            except PermissionError:
                return False, ext_vols
            except Exception:
                pass
        return None, ext_vols

    @app.get("/api/setup/permissions")
    async def setup_permissions() -> dict[str, Any]:
        payload = _build_setup_payload()
        try:
            disk_ok, ext_vols = await asyncio.wait_for(
                asyncio.to_thread(_check_macos_disk_access), timeout=1.5
            )
        except TimeoutError:
            disk_ok, ext_vols = False, []
        try:
            lan_ok = await asyncio.wait_for(
                asyncio.to_thread(_check_macos_local_network), timeout=1.5
            )
        except TimeoutError:
            lan_ok = None
        payload["disk_access_ok"] = disk_ok
        payload["external_volumes"] = ext_vols
        payload["local_network_ok"] = lan_ok
        payload["autostart_enabled"] = is_autostart_enabled()
        return payload

    @app.post("/api/setup/open-privacy")
    async def setup_open_privacy(area: str = Query(default="all_files")) -> dict[str, Any]:
        if platform.system() == "Darwin":
            pref_url = (
                "x-apple.systempreferences:com.apple.preference.security?Privacy_LocalNetwork"
                if area == "local_network"
                else "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles"
            )
            try:
                await asyncio.create_subprocess_exec(
                    "open",
                    pref_url,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                return {"ok": True}
            except Exception as exc:
                raise HTTPException(status_code=500, detail=str(exc)) from exc
        return {"ok": False, "detail": i18n.t("Only needed on macOS")}

    @app.post("/api/setup/onboarding-complete")
    async def setup_onboarding_complete() -> dict[str, Any]:
        cfg_mgr.update({"onboarding_completed": True})
        return {"ok": True, "onboarding_completed": True}

    def _owner_payload() -> dict[str, Any]:
        """The setup payload with the key, for whoever already proved to be the owner."""
        return {**_build_setup_payload(), "api_token": cfg_mgr.config.api_token}

    @app.get("/api/setup/state")
    async def setup_state(request: Request) -> dict[str, Any]:
        # Reading is open on this computer, but the key is only repeated to someone who already has it.
        auth = request.headers.get("authorization", "")
        session = device_store.authenticate_session(session_cookie(request.cookies, request.headers.get("host", "")))
        owner = (session or {}).get("scope") == "master" or hmac.compare_digest(
            auth.encode(), f"Bearer {cfg_mgr.config.api_token}".encode()
        )
        if owner:
            return _owner_payload()
        payload = _build_setup_payload()
        # The webhook address (an ntfy or Telegram link is the secret itself) is only for whoever has the key.
        hidden = bool(payload["config"].get("notify_webhook_url"))
        payload["config"] = {**payload["config"], "notify_webhook_url": "", "notify_webhook_hidden": hidden}
        return payload

    @app.get("/api/setup/engines")
    async def setup_engines() -> dict[str, Any]:
        """Catalog, settings and live status of every engine, for the setup page and wizard."""
        return {"engines": await describe_engines(cfg_mgr.config)}

    @app.post("/api/setup/engines/{engine_id}/detect")
    async def setup_detect_engine(engine_id: str, request: Request) -> dict[str, Any]:
        if engine_id not in engine_manifests.ids():
            raise HTTPException(status_code=404, detail="Unknown engine")
        if not is_direct_local_scope(request.scope):
            raise HTTPException(status_code=403, detail="Detect engines from the computer itself.")
        found = await asyncio.to_thread(detect_engine_bin, engine_id)
        if found:
            cfg_mgr.update({"engines": {engine_id: {"bin": found}}})
        login_cache.forget(f"{engine_id}:")
        return {"found": bool(found), "path": found or ""}

    @app.post("/api/setup/engines/{engine_id}/test")
    async def setup_test_engine(engine_id: str) -> dict[str, Any]:
        if engine_id not in engine_manifests.ids():
            raise HTTPException(status_code=404, detail="Unknown engine")
        return await test_engine(engine_id, cfg_mgr.config)

    @app.get("/api/setup/tls-cert")
    async def setup_download_tls_cert() -> FileResponse:
        cfg = cfg_mgr.config
        certfile, _, _ = resolve_tls_materials(
            tls_mode=cfg.tls_mode,
            data_dir=cfg_mgr.data_dir,
            public_url=cfg.public_url,
            tls_cert_path=cfg.tls_cert_path,
            tls_key_path=cfg.tls_key_path,
        )
        if not certfile or not Path(certfile).is_file():
            raise HTTPException(status_code=404, detail="No active TLS certificate")
        return FileResponse(path=certfile, filename="loro.crt", media_type="application/x-x509-ca-cert")

    @app.get("/api/setup/tailscale")
    async def tailscale_status() -> dict[str, Any]:
        name = await asyncio.to_thread(tailscale.dns_name)
        return {"available": bool(name), "name": name}

    @app.post("/api/setup/tailscale/certificate")
    async def tailscale_certificate(request: Request) -> dict[str, Any]:
        name = await asyncio.to_thread(tailscale.dns_name)
        try:
            cert, key = await asyncio.to_thread(tailscale.fetch_certificate, cfg_mgr.data_dir, name)
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        cfg_mgr.update({"tls_mode": "custom", "tls_cert_path": str(cert), "tls_key_path": str(key),
                        "public_url": f"https://{name}:{cfg_mgr.config.port}"})
        audit.record("settings_changed", i18n.t("Tailscale certificate"))
        return _owner_payload()

    @app.get("/audit")
    async def security_log() -> dict[str, Any]:
        return {"events": await asyncio.to_thread(audit.recent)}

    @app.get("/api/setup/secrets")
    async def list_project_secrets() -> dict[str, Any]:
        return {"projects": project_secrets.names()}  # names only: a value never leaves this computer

    @app.post("/api/setup/secrets")
    async def save_project_secret(request: Request) -> dict[str, Any]:
        body = await json_object(request)
        folder = await ensure_registered_project(Path(str(body.get("project") or "")))
        try:
            project_secrets.set_secret(str(folder), str(body.get("name") or ""), str(body.get("value") or ""))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        audit.record("secret_changed", i18n.t("{} in {}", body.get("name"), folder.name))
        return {"projects": project_secrets.names()}

    def automation_status() -> dict[str, Any]:
        """Counts and hints for the Automation section: the reviews of today, and whether the adversarial review can
        work (it needs «Final review» in the active orchestrator profile; Loro never turns that on for the owner)."""
        status: dict[str, Any] = app.state.day_after.status() if getattr(app.state, "day_after", None) else {}
        try:
            profile = ProfileStore(ctx.orchestrator_profile_path).active_profile()
        except (OSError, ValueError, KeyError):
            profile = None
        status["cross_review_needs_final_review"] = not (profile is not None and profile.final_review)
        status["helper_jobs"] = list(HELPER_JOBS)  # what the helper engine does when it is set
        return status

    @app.get("/config")
    async def client_config() -> dict[str, Any]:
        """The server settings a paired client may read and change from its own screens."""
        return {"sandbox_turns": bool(cfg_mgr.config.sandbox_turns), "language": cfg_mgr.config.language,
                "copy_changes": cfg_mgr.config.copy_changes, "artifact_kinds": cfg_mgr.config.artifact_kinds,
                "keep_awake": bool(cfg_mgr.config.keep_awake), "keep_awake_available": AwakeHolder.available(),
                "keep_awake_active": awake.active(), "automation": asdict(cfg_mgr.config.automation),
                "automation_status": await asyncio.to_thread(automation_status)}

    @app.put("/config")
    async def update_client_config(req: dict[str, Any], request: Request) -> dict[str, Any]:
        patch: dict[str, Any] = {}
        if "sandbox_turns" in req:
            # REV-011: turning the isolated copies off lowers a protection: only from the computer itself.
            if not bool(req["sandbox_turns"]) and cfg_mgr.config.sandbox_turns and not is_direct_local_scope(request.scope):
                raise HTTPException(
                    status_code=403, detail="The isolated copies can only be turned off from the computer itself.")
            patch["sandbox_turns"] = bool(req["sandbox_turns"])
        if "keep_awake" in req:
            if not isinstance(req["keep_awake"], bool):
                raise HTTPException(status_code=400, detail="Unknown value")
            patch["keep_awake"] = req["keep_awake"]
        if "automation" in req:
            sent = req["automation"]
            if not AutomationSettings.valid(sent):
                raise HTTPException(status_code=400, detail="Unknown automation setting")
            patch["automation"] = sent
        if "copy_changes" in req:
            if req["copy_changes"] not in ("approve", "branch"):
                raise HTTPException(status_code=400, detail="Unknown way of handling changes")
            patch["copy_changes"] = req["copy_changes"]
        if "artifact_kinds" in req:
            if not isinstance(req["artifact_kinds"], list):
                raise HTTPException(status_code=400, detail="Unknown kinds of file")
            patch["artifact_kinds"] = req["artifact_kinds"]
        if "language" in req:
            if req["language"] not in i18n.SETTINGS:
                raise HTTPException(status_code=400, detail="Unknown language")
            patch["language"] = req["language"]
        if patch:
            cfg_mgr.update(patch)
            audit.record("settings_changed", ", ".join(patch))
            if "keep_awake" in patch:
                await asyncio.to_thread(awake.apply, cfg_mgr.config.keep_awake)
            if (patch.get("automation") or {}).get("case_bank"):  # first time on: freeze the starting configuration
                await asyncio.to_thread(ctx.case_bank.ensure_baseline)
        return await client_config()

    @app.post("/api/setup/config")
    async def setup_update_config(req: SetupConfigRequest, request: Request) -> dict[str, Any]:
        old_host = cfg_mgr.config.host
        old_port = cfg_mgr.config.port
        old_tls_mode = cfg_mgr.config.tls_mode
        old_tls_cert = cfg_mgr.config.tls_cert_path
        old_tls_key = cfg_mgr.config.tls_key_path
        old_public_url = cfg_mgr.config.public_url
        patch = {k: v for k, v in req.model_dump().items() if v is not None}
        turns_remote_terminal_on = bool(patch.get("allow_remote_terminal")) and not cfg_mgr.config.allow_remote_terminal
        # Opening the server to the network without encryption would send the code, the token and every
        # conversation in clear over the Wi-Fi (SEG-03): HTTPS with the pinned self-signed certificate is the default there.
        new_host = str(patch.get("host", old_host) or "")
        if "tls_mode" not in patch and new_host not in ("127.0.0.1", "localhost", "::1") and old_tls_mode == "off":
            patch["tls_mode"] = "self_signed"
        # Engine binaries/permissions and the remote terminal decide what can run on this
        # computer, so only someone sitting at it may change them.
        sensitive = "engines" in patch or any(
            key in patch and patch[key] != getattr(cfg_mgr.config, key)
            for key in ("allow_remote_terminal", "allow_cloud_voice", "behind_proxy")
        )
        # Behind a proxy nobody counts as «this computer», so the owner's master key stands in; otherwise the
        # switch could never be turned off again without editing config.json (N-27).
        # Only that: engines, the remote terminal and the online voice stay for the computer itself.
        master = (request.scope.get("loro_auth") or {}).get("scope") == "master"
        only_proxy_off = cfg_mgr.config.behind_proxy and master and set(patch) == {"behind_proxy"} and not patch["behind_proxy"]
        if sensitive and not is_direct_local_scope(request.scope) and not only_proxy_off:
            raise HTTPException(
                status_code=403,
                detail="Engines, the remote terminal and the online voice can only be set up from the computer itself.",
            )
        if patch.get("notify_webhook_url") and not valid_webhook(str(patch["notify_webhook_url"]).strip()):
            raise HTTPException(status_code=400, detail="The notice must be a valid http:// or https:// address.")
        # The security log only tells what was applied: a rejected request above must leave no trace (REV-009).
        cfg_mgr.update(patch)
        if "keep_awake" in patch:
            await asyncio.to_thread(awake.apply, cfg_mgr.config.keep_awake)
        if turns_remote_terminal_on:
            audit.record("remote_terminal_enabled")
        audit.record("settings_changed", ", ".join(sorted(patch)))
        payload = _owner_payload()
        needs_restart = (
            (cfg_mgr.config.host != old_host)
            or (cfg_mgr.config.port != old_port)
            or (cfg_mgr.config.tls_mode != old_tls_mode)
            or (cfg_mgr.config.tls_cert_path != old_tls_cert)
            or (cfg_mgr.config.tls_key_path != old_tls_key)
            or (cfg_mgr.config.tls_mode == "self_signed" and cfg_mgr.config.public_url != old_public_url)
        )
        if needs_restart and on_restart_requested is not None:
            asyncio.get_running_loop().call_later(0.25, on_restart_requested)
            payload["restarting"] = True
        else:
            payload["restarting"] = False
        return payload

    @app.post("/api/setup/token/regenerate")
    async def setup_regenerate_token(request: Request) -> dict[str, Any]:
        """A new owner token. By default it also expels every paired device and ends their open connections."""
        audit.record("token_regenerated")
        try:
            parsed = await request.json()
        except ValueError:
            parsed = {}
        expel = not (isinstance(parsed, dict) and parsed.get("expel_devices") is False)
        cfg_mgr.regenerate_token()
        device_store.revoke_sessions_of("master")  # a replaced key must not stay usable through its cookies
        if expel:
            device_store.revoke_all_devices()
            schedules.disable_of(None)
        await close_live_connections(None if expel else ["master"])
        return _owner_payload()

    @app.post("/api/setup/autostart")
    async def setup_autostart(req: AutostartRequest) -> dict[str, Any]:
        ok, msg = enable_autostart() if req.enabled else disable_autostart()
        if not ok:
            raise HTTPException(status_code=500, detail=msg)
        return {"ok": True, "message": msg, "autostart_enabled": is_autostart_enabled()}

    def can_manage_logs(request: Request) -> bool:
        auth = request.scope.get("loro_auth")  # absent on the token-free setup routes of this machine
        return auth is None or auth.get("scope") == "master" or is_direct_local_scope(request.scope)

    @app.get("/api/setup/logs")
    @app.get("/logs")
    async def setup_logs(request: Request) -> dict[str, Any]:
        return {
            "can_manage": can_manage_logs(request),
            "lines": list(_log_buffer.lines),
            "settings": asdict(cfg_mgr.config.logs),
            "stats": read_log_stats(cfg_mgr.log_file, _log_buffer),
        }

    @app.put("/api/setup/logs/config")
    @app.post("/api/setup/logs/config")
    @app.put("/logs/config")
    @app.post("/logs/config")
    async def setup_logs_config(request: Request) -> dict[str, Any]:
        try:
            body = await request.json()
        except ValueError as err:
            raise HTTPException(status_code=400, detail="Invalid JSON") from err
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="A JSON object was expected")
        cfg_mgr.update({"logs": body})
        apply_log_settings(cfg_mgr.log_file, cfg_mgr.config.logs, _log_buffer)
        prune_expired_logs(cfg_mgr.log_file, cfg_mgr.config.logs.retention_days)
        return {
            "ok": True,
            "can_manage": can_manage_logs(request),
            "settings": asdict(cfg_mgr.config.logs),
            "stats": read_log_stats(cfg_mgr.log_file, _log_buffer),
        }

    @app.post("/api/setup/logs/clear")
    @app.post("/logs/clear")
    async def setup_logs_clear() -> dict[str, Any]:
        clear_logs(cfg_mgr.log_file, _log_buffer)
        return {"ok": True, "stats": read_log_stats(cfg_mgr.log_file, _log_buffer)}

    @app.get("/api/setup/logs/download")
    @app.get("/logs/download")
    async def setup_logs_download() -> PlainTextResponse:
        content = export_logs_text(cfg_mgr.log_file, _log_buffer)
        return PlainTextResponse(
            content,
            headers={"Content-Disposition": 'attachment; filename="loro-logs.txt"'},
        )

    @app.post("/api/setup/restart")
    async def setup_restart() -> dict[str, Any]:
        if on_restart_requested is not None:
            on_restart_requested()
            return {"ok": True, "message": i18n.t("Restarting server…")}
        return {"ok": False, "message": i18n.t("Manual restart required in headless mode")}
