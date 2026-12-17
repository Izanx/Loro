"""config.json for the isolated test servers (emulator, Chrome checks, screenshots).

Every engine, built-in or connector, points at scripts/fake_engine.sh, so no test message reaches a real
engine. A test that brings its own fake sets LORO_<ENGINE>_BIN (e.g. LORO_CLAUDE_BIN) and that one is used.

    python scripts/isolated_server_config.py TOKEN WORKDIR > DATA/config.json
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent
FAKE_ENGINE = REPO / "scripts" / "fake_engine.sh"


def engine_bins() -> dict[str, dict[str, str]]:
    if str(REPO / "server") not in sys.path:
        sys.path.insert(0, str(REPO / "server"))
    from loro_api import engine_manifests

    def own_fake(engine_id: str) -> str:
        name = f"{engine_id.upper().replace('-', '_')}_BIN"
        return (os.environ.get(f"LORO_{name}") or os.environ.get(f"VOXNODE_{name}", "")).strip()  # compat: old prefix

    return {engine_id: {"bin": own_fake(engine_id) or str(FAKE_ENGINE)} for engine_id in engine_manifests.ids()}


def isolated_config(token: str, workdir: str, onboarding_completed: bool = True) -> dict[str, Any]:
    return {
        "tls_mode": "off",
        "api_token": token,
        "default_workdir": workdir,
        "onboarding_completed": onboarding_completed,
        "engines": engine_bins(),
    }


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    print(json.dumps(isolated_config(sys.argv[1], sys.argv[2])))
