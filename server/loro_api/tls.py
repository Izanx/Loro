"""Cross-platform TLS certificate generation and fingerprint helpers for loro-api."""

from __future__ import annotations

import hashlib
import ipaddress
import logging
import os
import shutil
import socket
import ssl
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

from . import i18n

logger = logging.getLogger("loro-api")

VALID_TLS_MODES = ("off", "self_signed", "custom")


def normalize_tls_mode(raw: str | None) -> str:
    val = (raw or "off").strip().lower()
    return val if val in VALID_TLS_MODES else "off"


def _extract_host(public_url: str) -> str:
    raw = (public_url or "").strip()
    if not raw:
        return ""
    parsed = urlparse(raw if "://" in raw else f"https://{raw}")
    return (parsed.hostname or "").strip()


def _detect_lan_ip_for_san() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return str(s.getsockname()[0])
    except Exception:
        return ""


def _collect_san_entries(public_url: str = "") -> tuple[list[str], list[str]]:
    dns_names: list[str] = ["localhost"]
    ip_addrs: list[str] = ["127.0.0.1", "::1"]

    hostname = socket.gethostname().strip()
    if hostname and hostname not in dns_names:
        dns_names.append(hostname)

    lan_ip = _detect_lan_ip_for_san()
    if lan_ip and lan_ip not in ip_addrs:
        ip_addrs.append(lan_ip)

    pub_host = _extract_host(public_url)
    if pub_host:
        try:
            ipaddress.ip_address(pub_host)
            if pub_host not in ip_addrs:
                ip_addrs.append(pub_host)
        except ValueError:
            if pub_host not in dns_names:
                dns_names.append(pub_host)

    return dns_names, ip_addrs


def compute_cert_sha256(cert_path: Path) -> str:
    """Return lowercase 64-char SHA-256 hex digest of the DER X.509 certificate."""
    pem_bytes = cert_path.read_bytes()
    try:
        from cryptography import x509

        cert = x509.load_pem_x509_certificate(pem_bytes)
        from cryptography.hazmat.primitives import serialization

        der_bytes = cert.public_bytes(serialization.Encoding.DER)
        return hashlib.sha256(der_bytes).hexdigest()
    except ImportError:
        import base64

        lines = [
            line.strip()
            for line in pem_bytes.decode("ascii", errors="ignore").splitlines()
            if line.strip() and not line.strip().startswith("-----")
        ]
        der_bytes = base64.b64decode("".join(lines))
        return hashlib.sha256(der_bytes).hexdigest()


def _write_private(path: Path, data: bytes) -> None:
    """Write `data` so that no other local user can read it at any moment: the file is created already as 0600
    (a plain `write_bytes` follows the umask, normally 0644, and a `chmod` afterwards leaves a window)."""
    if os.name != "posix":
        path.write_bytes(data)
        return
    path.unlink(missing_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)


def _generate_with_cryptography(cert_path: Path, key_path: Path, dns_names: list[str], ip_addrs: list[str]) -> bool:
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.x509.oid import NameOID
    except ImportError:
        return False

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, dns_names[0] if dns_names else "Loro")])

    san_list: list[x509.GeneralName] = [x509.DNSName(name) for name in dns_names]
    for ip_str in ip_addrs:
        try:
            san_list.append(x509.IPAddress(ipaddress.ip_address(ip_str)))
        except ValueError:
            pass

    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=3650))
        .add_extension(x509.SubjectAlternativeName(san_list), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )

    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    _write_private(
        key_path,
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        ),
    )
    return True


def _generate_with_openssl(cert_path: Path, key_path: Path, dns_names: list[str], ip_addrs: list[str]) -> bool:
    openssl_bin = shutil.which("openssl")
    if not openssl_bin:
        return False

    san_parts = [f"DNS:{d}" for d in dns_names] + [f"IP:{i}" for i in ip_addrs]
    san_ext = ",".join(san_parts)
    cmd = [
        openssl_bin,
        "req",
        "-x509",
        "-newkey",
        "rsa:2048",
        "-nodes",
        "-keyout",
        str(key_path),
        "-out",
        str(cert_path),
        "-days",
        "3650",
        "-subj",
        f"/CN={dns_names[0] if dns_names else 'Loro'}",
        "-addext",
        f"subjectAltName={san_ext}",
    ]
    _write_private(key_path, b"")  # openssl keeps the mode of a file that already exists
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if res.returncode != 0:
        logger.warning("openssl self-signed cert generation failed: %s", res.stderr.strip())
        return False
    return cert_path.is_file() and key_path.is_file()


def _usable_pair(cert_path: Path, key_path: Path) -> bool:
    """The certificate and key exist, can be read, belong together and are not about to expire."""
    if not (cert_path.is_file() and key_path.is_file()):
        return False
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    try:
        context.load_cert_chain(cert_path, key_path)
    except (ssl.SSLError, OSError, ValueError):
        return False
    try:
        from cryptography import x509
    except ImportError:
        return True
    cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
    return cert.not_valid_after_utc > datetime.now(UTC) + timedelta(days=30)


def _adopt_legacy_cert(certs_dir: Path, targets: tuple[Path, Path, Path]) -> None:
    """Compat: phones pin the certificate VoxNode made: rename it to Loro's names instead of making another one."""
    old = [certs_dir / f"voxnode-selfsigned{t.suffix}" for t in targets]  # compat: names before the rename
    if targets[0].exists() or targets[1].exists() or not (old[0].is_file() and old[1].is_file()):
        return
    for source, target in zip(old, targets, strict=True):
        if source.is_file():
            source.rename(target)


def ensure_self_signed_cert(data_dir: Path, public_url: str = "") -> tuple[Path, Path, str]:
    """Ensure a valid self-signed cert/key pair exists in data_dir/certs and return (cert, key, sha256)."""
    certs_dir = data_dir / "certs"
    certs_dir.mkdir(parents=True, exist_ok=True)
    cert_path = certs_dir / "loro-selfsigned.crt"
    key_path = certs_dir / "loro-selfsigned.key"
    san_marker = certs_dir / "loro-selfsigned.san"
    _adopt_legacy_cert(certs_dir, (cert_path, key_path, san_marker))

    # Phones pin this exact certificate, so it is only replaced when it cannot be used any more: not when
    # the network address or the computer's name changes (they check the fingerprint, not the name).
    needs_gen = not _usable_pair(cert_path, key_path)
    dns_names, ip_addrs = _collect_san_entries(public_url)
    expected_marker = "|".join(dns_names) + "||" + "|".join(ip_addrs)

    if needs_gen:
        ok = _generate_with_cryptography(cert_path, key_path, dns_names, ip_addrs)
        if not ok:
            ok = _generate_with_openssl(cert_path, key_path, dns_names, ip_addrs)
        if not ok:
            raise RuntimeError(
                i18n.t("Could not generate the self-signed certificate (cryptography or openssl missing).")
            )
        san_marker.write_text(expected_marker, encoding="utf-8")
        try:
            if os.name == "posix":
                os.chmod(key_path, 0o600)
                os.chmod(cert_path, 0o644)
        except Exception:
            pass

    return cert_path, key_path, compute_cert_sha256(cert_path)


def resolve_tls_materials(
    *,
    tls_mode: str,
    data_dir: Path,
    public_url: str = "",
    tls_cert_path: str = "",
    tls_key_path: str = "",
) -> tuple[str | None, str | None, str]:
    """Return (ssl_certfile, ssl_keyfile, cert_sha256) for uvicorn and QR pairing."""
    mode = normalize_tls_mode(tls_mode)
    if mode == "off":
        return None, None, ""

    if mode == "custom":
        cert_p = Path(tls_cert_path).expanduser() if tls_cert_path.strip() else None
        key_p = Path(tls_key_path).expanduser() if tls_key_path.strip() else None
        if cert_p and key_p and cert_p.is_file() and key_p.is_file():
            try:
                sha = compute_cert_sha256(cert_p)
            except Exception:
                sha = ""
            return str(cert_p), str(key_p), sha
        logger.warning("tls_mode=custom but there is no valid cert/key; starting on HTTP.")
        return None, None, ""

    # self_signed
    try:
        cert_p, key_p, sha = ensure_self_signed_cert(data_dir, public_url=public_url)
        return str(cert_p), str(key_p), sha
    except Exception as exc:
        logger.error("Error preparando certificado autofirmado: %s", exc)
        return None, None, ""


_LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}


def listen_host(host: str, tls_mode: str, certfile: str | None) -> str:
    """The address to listen on: never the network in plain HTTP when the owner asked for TLS.

    `resolve_tls_materials` gives no certificate when it cannot make or find one. Starting anyway on
    `0.0.0.0` would send the token, the pairing codes and the conversations in the clear over the Wi-Fi without
    a word, so the server keeps to this computer until the certificate is fixed.
    """
    global _fallback_host
    _fallback_host = ""
    if normalize_tls_mode(tls_mode) != "off" and not certfile and host not in _LOOPBACK_HOSTS:
        logger.error("TLS is on but there is no certificate: listening only on 127.0.0.1 instead of %s. "
                     "Fix or renew the certificate (Setup) and restart.", host)
        _fallback_host = host
        return "127.0.0.1"
    return host


# The address the owner asked for when the server fell back to this computer only (empty when it did not): the setup
# page and the tray say so, because no phone can connect meanwhile and the log is the only other place it shows (SEC-04).
_fallback_host = ""


def fallback_host() -> str:
    return _fallback_host
