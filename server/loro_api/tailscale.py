"""Direct access through Tailscale (SEG-13) and its Let's Encrypt certificate, obtained by DNS-01.

Everything here is optional: without a running Tailscale every function says so and nothing else changes.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
from pathlib import Path

from . import i18n

_MAC_APP = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"


def _binary() -> str | None:
    return shutil.which("tailscale") or (_MAC_APP if os.path.isfile(_MAC_APP) else None)


def dns_name() -> str:
    """This computer's name in the tailnet, or "" when Tailscale is not installed or not connected."""
    binary = _binary()
    if not binary:
        return ""
    try:
        out = subprocess.run([binary, "status", "--json"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5, check=True)
        data = json.loads(out.stdout)
        if data.get("BackendState") != "Running":
            return ""
        return str((data.get("Self") or {}).get("DNSName") or "").rstrip(".")
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""


def answers(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=3):
            return True
    except OSError:
        return False


def certificate_paths(data_dir: Path) -> tuple[Path, Path]:
    return data_dir / "tls" / "tailscale.crt", data_dir / "tls" / "tailscale.key"


def fetch_certificate(data_dir: Path, name: str) -> tuple[Path, Path]:
    """Ask Tailscale for the certificate (or its renewal). Raises RuntimeError with what Tailscale said."""
    binary = _binary()
    if not binary or not name:
        raise RuntimeError(i18n.t("Tailscale is not connected on this computer."))
    cert, key = certificate_paths(data_dir)
    cert.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        subprocess.run(
            [binary, "cert", "--cert-file", str(cert), "--key-file", str(key), name],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90, check=True,
        )
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(i18n.t("Tailscale could not create the certificate: {}", exc.stderr.strip()[:200])) from exc
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(i18n.t("Tailscale did not answer when asked for the certificate.")) from exc
    return cert, key
