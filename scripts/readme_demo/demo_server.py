#!/usr/bin/env python3
"""Isolated server for the README screenshots: scripted Claude, simulated limits, a neutral demo project.

    demo_server.py DATA_DIR PROJECT_DIR [PORT]      (token: demo-token-0123456789abcdef)

Never run it against your real data folder. Every engine binary is the scripted fake of fake_claude.py, and the
limits of the four engines are made up, so nothing reaches a real account.
"""

from __future__ import annotations

import json
import os
import socket
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT / "scripts"))

TOKEN = "demo-token-0123456789abcdef"


def hours(n: float) -> str:
    return (datetime.now(UTC) + timedelta(hours=n)).isoformat()


# Made-up limits: (group, window, % left, hours until reset, model scope).
LIMITS = {
    "claude": [("Claude", "5h", 62, 3.2, ""), ("Claude", "Weekly (Opus)", 47, 19, "opus")],
    "codex": [("Codex", "5h", 88, 4.1, ""), ("Codex", "Weekly", 64, 22, "")],
    "agy": [("Gemini 3 Pro", "5h", 71, 2.6, ""), ("Gemini 3 Flash", "5h", 93, 2.6, "")],
    "opencode": [("OpenRouter", "Credit", 76, 0, "")],
}


def patch_limits() -> None:
    from loro_api.adapters import agy, claude, codex, opencode

    def make(engine: str):
        async def get_usage(self, cfg):  # noqa: ARG001
            return [
                {"group": group, "window": window, "remaining_percent": left, "reset_at": hours(h) if h else "",
                 **({"model_scope": scope} if scope else {})}
                for group, window, left, h, scope in LIMITS[engine]
            ]
        return get_usage

    claude.ClaudeAdapter.get_usage = make("claude")
    codex.CodexAdapter.get_usage = make("codex")
    agy.AgyAdapter.get_usage = make("agy")
    opencode.OpenCodeAdapter.get_usage = make("opencode")


def main() -> None:
    data, project = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    port = int(sys.argv[3]) if len(sys.argv) > 3 else 8799
    os.environ["HOME"] = str(data.parent / "home")  # the project path shows as ~/projects/taskly
    os.environ["PATH"] = f"{HERE / 'bin'}:{os.environ['PATH']}"  # the stand-in npm
    # The terminal shows its prompt: no real user or computer name in it.
    os.environ.update(SHELL="/bin/sh", PS1="$ ", USER="demo", LOGNAME="demo")
    os.environ["LORO_CLAUDE_BIN"] = str(HERE / "fake_claude.sh")
    os.environ["CLAUDE_CONFIG_DIR"] = str(data / "claude-home")
    for engine in ("CODEX", "AGY", "OPENCODE"):
        os.environ[f"LORO_{engine}_BIN"] = str(HERE / "fake_claude.sh")
    from isolated_server_config import isolated_config

    data.mkdir(parents=True, exist_ok=True)
    config = isolated_config(TOKEN, str(project))
    config.update({"allow_remote_terminal": True, "host": "127.0.0.1", "port": port, "onboarding_completed": True, "language": "en",
                   "public_url": "http://loro.example.net:8765"})
    (data / "config.json").write_text(json.dumps(config), encoding="utf-8")
    os.environ["LORO_DATA_DIR"] = str(data)
    patch_limits()
    socket.gethostname = lambda: "home-mac.local"  # it goes inside the pairing QR, where no mask of the page reaches
    from loro_api import cli

    sys.exit(cli.main(["--headless", "--host", "127.0.0.1", "--port", str(port)]))


if __name__ == "__main__":
    main() if len(sys.argv) >= 3 else sys.exit(__doc__)
