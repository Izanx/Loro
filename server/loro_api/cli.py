from __future__ import annotations

import argparse
import asyncio
import platform
import sys
from pathlib import Path
from typing import Any

import uvicorn

from loro_api.autostart import (
    disable_autostart,
    enable_autostart,
    is_autostart_enabled,
    migrate_legacy_autostart,
)
from loro_api.config import (
    ConfigManager,
    acquire_data_dir_lock,
    env_value,
    migrate_default_data_dir,
)
from loro_api.db_backup import decrypt_backup
from loro_api.devices import create_local_ticket
from loro_api.server import create_app
from loro_api.tls import listen_host, resolve_tls_materials


def _configure_event_loop() -> None:
    """Use ProactorEventLoop on Windows so asyncio.create_subprocess_exec works."""
    if platform.system() == "Windows" and hasattr(asyncio, "WindowsProactorEventLoopPolicy"):
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="loro",
        description="Loro cross-platform FastAPI server and system tray daemon",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run HTTP/WebSocket server without system tray icon (recommended for Linux servers / systemd).",
    )
    parser.add_argument("--host", type=str, default=None, help="Override bind host (default from config).")
    parser.add_argument("--port", type=int, default=None, help="Override bind port (default from config).")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="Override configuration & state directory (default: OS standard app data dir).",
    )
    parser.add_argument(
        "--install-autostart",
        action="store_true",
        help="Install native OS autostart entry and exit.",
    )
    parser.add_argument(
        "--uninstall-autostart",
        action="store_true",
        help="Remove native OS autostart entry and exit.",
    )
    parser.add_argument(
        "--print-token",
        action="store_true",
        help="Print the active API_TOKEN and exit.",
    )
    parser.add_argument("--restore-backup", metavar="ARCHIVO.enc", help="Decrypt a scheduled backup next to it.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args_in = sys.argv[1:] if argv is None else argv
    if args_in[:1] == ["--mcp-stdio"]:
        # An engine launched Loro's MCP server: stdout belongs to JSON-RPC, so nothing else runs.
        from loro_api.mcp_server import serve

        return serve(args_in[1] if len(args_in) > 1 else "")
    if args_in[:1] == ["setup"]:
        # `loro setup`: the guided installation the install scripts hand over to.
        from loro_api.setup_wizard import run as run_setup

        return run_setup(args_in[1:])
    _configure_event_loop()
    args = parse_args(argv)

    if args.data_dir is None and not env_value("LORO_DATA_DIR"):
        # compat, brand rename (VoxNode → Loro): move the old data folder before anything reads it.
        moved = migrate_default_data_dir()
        if moved == "busy":
            # The old app is still open on its folder: starting on a new empty one would hide the owner's data.
            print("VoxNode sigue abierto: ciérralo y vuelve a abrir Loro.")  # compat
            return 0
        if moved != "none":
            print(f"Carpeta de datos de VoxNode: {moved}")  # compat
        # Only the packaged app replaces the login entry: it points at the app, and a server run from the
        # source code (tests, emulator, CDP checks) must never change the owner's.
        if getattr(sys, "frozen", False):
            autostart_moved = migrate_legacy_autostart()
            if autostart_moved != "none":
                print(f"Arranque automático de VoxNode: {autostart_moved}")  # compat
    cfg_mgr = ConfigManager(data_dir=args.data_dir)
    patch = {}
    if args.host:
        patch["host"] = args.host
    if args.port:
        patch["port"] = args.port
    if patch:
        cfg_mgr.update(patch)

    if args.install_autostart:
        ok, msg = enable_autostart()
        print(msg)
        return 0 if ok else 1

    if args.uninstall_autostart:
        ok, msg = disable_autostart()
        print(msg)
        return 0 if ok else 1

    if args.restore_backup:
        source = Path(args.restore_backup).expanduser()
        target = source.with_suffix(".sqlite3")
        target.write_bytes(decrypt_backup(source, cfg_mgr.data_dir))
        print(f"Copia descifrada en {target}")
        return 0

    if args.print_token:
        print(cfg_mgr.config.api_token)
        return 0

    cfg = cfg_mgr.config
    certfile, keyfile, _ = resolve_tls_materials(
        tls_mode=cfg.tls_mode,
        data_dir=cfg_mgr.data_dir,
        public_url=cfg.public_url,
        tls_cert_path=cfg.tls_cert_path,
        tls_key_path=cfg.tls_key_path,
    )
    scheme = "https" if (certfile and keyfile) else "http"
    print(f"Loro Data Dir : {cfg_mgr.data_dir}")
    print(f"Loro Setup UI : {scheme}://127.0.0.1:{cfg.port}/setup#ticket={create_local_ticket()}", flush=True)
    print(f"Autostart        : {'enabled' if is_autostart_enabled() else 'disabled'}")

    try:
        _instance_lock = acquire_data_dir_lock(cfg_mgr.data_dir)
    except RuntimeError as exc:
        # A clean exit: the macOS login agent restarts crashes, and a second copy is not one (CAL-08).
        print(exc)
        return 0
    def run_headless() -> int:
        app = create_app(cfg_mgr=cfg_mgr)
        run_kwargs: dict[str, Any] = dict(
            host=listen_host(cfg.host, cfg.tls_mode, certfile),
            port=cfg.port,
            log_level="info",
            access_log=False,
        )
        if certfile and keyfile:
            run_kwargs["ssl_certfile"] = certfile
            run_kwargs["ssl_keyfile"] = keyfile
        uvicorn.run(app, **run_kwargs)
        return 0

    if args.headless:
        return run_headless()

    try:
        from loro_api.tray import run_tray
    except Exception as exc:  # no screen (a Linux server, SSH, a container) or no tray support: the server still runs
        print(f"No tray icon here ({type(exc).__name__}); running without it.", flush=True)
        return run_headless()

    run_tray(cfg_mgr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
