"""Revocable per-device tokens, single-use pairing codes, and opaque web sessions (E3)."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
import threading
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .config import atomic_write_text
from .json_store import StoreUnreadable, read_store
from .secret_compare import same_secret

logger = logging.getLogger(__name__)

PAIRING_TTL_SECONDS = 120
# At most this many unused codes at a time: opening the settings page again must not pile up full-control codes.
MAX_PAIRING_CODES = 5
# "Last used" and the sliding session expiry only matter to the minute: writing devices.json (with fsync) on
# every request, from several clients polling every second or two, would keep the disk busy for nothing.
TOUCH_INTERVAL_SECONDS = 60
SESSION_REFRESH_AFTER_SECONDS = 3600
SESSION_TTL_SECONDS = 30 * 24 * 3600
VALID_SCOPES = frozenset({"full", "readonly"})


def _hash_secret(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


LOCAL_TICKET_TTL_SECONDS = 600
_local_tickets: dict[str, float] = {}


def create_local_ticket() -> str:
    """One-time key for the owner's own browser, minted by the tray or the console (SEG-02). Kept in memory only."""
    ticket = secrets.token_urlsafe(32)
    _local_tickets[_hash_secret(ticket)] = time.monotonic() + LOCAL_TICKET_TTL_SECONDS
    return ticket


def consume_local_ticket(ticket: str) -> bool:
    expires = _local_tickets.pop(_hash_secret(ticket), 0.0)
    return time.monotonic() < expires


class DeviceStore:
    """Stores hashed device tokens and opaque web sessions in `devices.json` (0600)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._pairing_codes: dict[str, dict[str, Any]] = {}
        self._unreadable = False

    def _read_doc(self) -> dict[str, Any]:
        empty: dict[str, Any] = {"devices": [], "sessions": []}
        try:
            raw = read_store(self.path)
        except StoreUnreadable:
            # Nobody is let in on a file that cannot be read, but nothing is saved over it either (see _write_doc).
            self._unreadable = True
            logger.exception("devices.json could not be read: paired devices are kept as they are on disk")
            return empty
        self._unreadable = False
        if not isinstance(raw, dict):
            return empty
        devices = [d for d in (raw.get("devices") or []) if isinstance(d, dict)]
        sessions = [s for s in (raw.get("sessions") or []) if isinstance(s, dict)]
        return {"devices": devices, "sessions": sessions}

    def _write_doc(self, doc: dict[str, Any]) -> None:
        if self._unreadable:  # the last read failed: this document is empty by accident, not by choice
            raise StoreUnreadable("devices.json could not be read: nothing was saved so as not to lose the paired devices")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.path, json.dumps(doc, indent=2, ensure_ascii=False), mode=0o600)

    def create_pairing_code(self, *, scope: str = "full", name_hint: str = "") -> dict[str, Any]:
        clean_scope = scope if scope in VALID_SCOPES else "readonly"  # an unknown scope must never widen access
        code = secrets.token_hex(4).upper()
        expires_at = time.monotonic() + PAIRING_TTL_SECONDS
        with self._lock:
            self._prune_pairing_codes()
            self._pairing_codes[code] = {
                "scope": clean_scope,
                "name_hint": name_hint.strip()[:60],
                "expires_at": expires_at,
            }
            while len(self._pairing_codes) > MAX_PAIRING_CODES:
                oldest = min(self._pairing_codes, key=lambda k: float(self._pairing_codes[k].get("expires_at") or 0))
                del self._pairing_codes[oldest]
        return {"code": code, "scope": clean_scope, "expires_in": PAIRING_TTL_SECONDS}

    def clear_pairing_codes(self) -> int:
        with self._lock:
            count = len(self._pairing_codes)
            self._pairing_codes.clear()
            return count

    def pairing_code_for_setup(self, *, scope: str = "full", min_seconds: float = 30) -> dict[str, Any]:
        """The code the settings page shows: a still-valid one is reused, so reloading the page creates nothing new."""
        with self._lock:
            self._prune_pairing_codes()
            now = time.monotonic()
            for code, entry in self._pairing_codes.items():
                left = float(entry.get("expires_at") or 0) - now
                if entry.get("scope") == scope and not entry.get("name_hint") and left >= min_seconds:
                    return {"code": code, "scope": scope, "expires_in": int(left)}
        return self.create_pairing_code(scope=scope)

    def _prune_pairing_codes(self) -> None:
        now = time.monotonic()
        expired = [k for k, v in self._pairing_codes.items() if now > float(v.get("expires_at") or 0)]
        for k in expired:
            del self._pairing_codes[k]

    def exchange_pairing_code(self, code: str, *, name: str = "", ip: str = "") -> dict[str, Any] | None:
        candidate = (code or "").strip().upper()
        if not candidate:
            return None
        with self._lock:
            self._prune_pairing_codes()
            matched_key = None
            for known in list(self._pairing_codes):
                if same_secret(known, candidate):
                    matched_key = known
                    break
            if matched_key is None:
                return None
            entry = self._pairing_codes.pop(matched_key)
            self._pairing_codes.clear()
            if time.monotonic() > float(entry.get("expires_at") or 0):
                return None
            raw_token = secrets.token_urlsafe(32)
            device_id = uuid.uuid4().hex[:12]
            dev_name = (name or entry.get("name_hint") or "Dispositivo").strip()[:60] or "Dispositivo"
            scope = str(entry.get("scope") or "full")
            now = _now_iso()
            doc = self._read_doc()
            doc["devices"].append({
                "id": device_id,
                "name": dev_name,
                "scope": scope,
                "token_hash": _hash_secret(raw_token),
                "created_at": now,
                "last_used_at": now,
                "last_ip": ip[:64],
                "acknowledged": False,  # the owner has not yet said «yes, that is mine»: clients show an alert
            })
            self._write_doc(doc)
            return {"device_id": device_id, "name": dev_name, "scope": scope, "token": raw_token}

    def authenticate_token(self, raw_token: str, *, ip: str = "") -> dict[str, Any] | None:
        if not raw_token:
            return None
        digest = _hash_secret(raw_token)
        with self._lock:
            doc = self._read_doc()
            for dev in doc["devices"]:
                stored = str(dev.get("token_hash") or "")
                if stored and hmac.compare_digest(stored, digest):
                    if self._touch_due(dev, ip):
                        dev["last_used_at"] = _now_iso()
                        if ip:
                            dev["last_ip"] = ip[:64]
                        self._write_doc(doc)
                    return {
                        "device_id": str(dev["id"]),
                        "name": str(dev.get("name") or "Dispositivo"),
                        "scope": str(dev.get("scope") or "full"),
                    }
        return None

    @staticmethod
    def _touch_due(dev: dict[str, Any], ip: str) -> bool:
        """True when `last_used_at` is older than the touch interval or the address changed."""
        if ip and ip[:64] != str(dev.get("last_ip") or ""):
            return True
        try:
            last = datetime.fromisoformat(str(dev.get("last_used_at") or ""))
        except ValueError:
            return True
        return (datetime.now(UTC) - last).total_seconds() >= TOUCH_INTERVAL_SECONDS

    def create_session(self, subject_id: str, scope: str) -> str:
        sid = secrets.token_urlsafe(32)
        now = time.time()
        with self._lock:
            doc = self._read_doc()
            doc["sessions"] = [s for s in doc["sessions"] if float(s.get("expires_at") or 0) > now]
            doc["sessions"].append({
                "sid_hash": _hash_secret(sid),
                "subject_id": subject_id,
                "scope": scope,
                "expires_at": now + SESSION_TTL_SECONDS,
            })
            self._write_doc(doc)
        return sid

    def authenticate_session(self, sid: str) -> dict[str, Any] | None:
        if not sid:
            return None
        digest = _hash_secret(sid)
        now = time.time()
        with self._lock:
            doc = self._read_doc()
            active_ids = {str(d.get("id")) for d in doc["devices"]}
            for sess in doc["sessions"]:
                stored = str(sess.get("sid_hash") or "")
                if not stored or not hmac.compare_digest(stored, digest):
                    continue
                if float(sess.get("expires_at") or 0) <= now:
                    return None
                subj = str(sess.get("subject_id") or "")
                if subj != "master" and subj not in active_ids:
                    return None
                if float(sess.get("expires_at") or 0) - now < SESSION_TTL_SECONDS - SESSION_REFRESH_AFTER_SECONDS:
                    sess["expires_at"] = now + SESSION_TTL_SECONDS  # sliding expiry, refreshed at most hourly
                    self._write_doc(doc)
                return {"device_id": subj, "scope": str(sess.get("scope") or "full")}
        return None

    def revoke_session(self, sid: str) -> None:
        if not sid:
            return
        digest = _hash_secret(sid)
        with self._lock:
            doc = self._read_doc()
            doc["sessions"] = [
                s for s in doc["sessions"]
                if not hmac.compare_digest(str(s.get("sid_hash") or ""), digest)
            ]
            self._write_doc(doc)

    def revoke_sessions_of(self, subject_id: str) -> None:
        """End the web sessions opened with one key (e.g. "master" when the owner's token is replaced)."""
        with self._lock:
            doc = self._read_doc()
            doc["sessions"] = [s for s in doc["sessions"] if str(s.get("subject_id") or "") != subject_id]
            self._write_doc(doc)

    def revoke_all_sessions(self) -> int:
        with self._lock:
            doc = self._read_doc()
            count = len(doc["sessions"])
            doc["sessions"] = []
            self._write_doc(doc)
            return count

    def new_devices(self, *, exclude: str = "") -> list[dict[str, Any]]:
        """Devices paired and not yet acknowledged by the owner (older ones have no flag and count as acknowledged)."""
        with self._lock:
            return [
                {"id": str(d.get("id") or ""), "name": str(d.get("name") or "Dispositivo"),
                 "scope": str(d.get("scope") or "full"), "created_at": str(d.get("created_at") or ""),
                 "ip": str(d.get("last_ip") or "")}
                for d in self._read_doc()["devices"]
                if d.get("acknowledged") is False and str(d.get("id") or "") != exclude
            ]

    def acknowledge(self, device_id: str) -> bool:
        with self._lock:
            doc = self._read_doc()
            for dev in doc["devices"]:
                if str(dev.get("id") or "") == device_id:
                    dev["acknowledged"] = True
                    self._write_doc(doc)
                    return True
        return False

    def list_devices(self) -> list[dict[str, Any]]:
        with self._lock:
            doc = self._read_doc()
            return [
                {
                    "id": str(d.get("id") or ""),
                    "name": str(d.get("name") or "Dispositivo"),
                    "scope": str(d.get("scope") or "full"),
                    "created_at": str(d.get("created_at") or ""),
                    "last_used_at": str(d.get("last_used_at") or ""),
                    "last_ip": str(d.get("last_ip") or ""),
                }
                for d in doc["devices"]
            ]

    def rename_device(self, device_id: str, name: str) -> bool:
        clean = name.strip()[:60]
        if not clean:
            return False
        with self._lock:
            doc = self._read_doc()
            for dev in doc["devices"]:
                if str(dev.get("id") or "") == device_id:
                    dev["name"] = clean
                    self._write_doc(doc)
                    return True
        return False

    def revoke_all_devices(self) -> int:
        """Forget every paired device and its web sessions (the owner's token was replaced)."""
        with self._lock:
            doc = self._read_doc()
            count = len(doc["devices"])
            doc["devices"] = []
            doc["sessions"] = []
            self._write_doc(doc)
            return count

    def revoke_device(self, device_id: str) -> bool:
        with self._lock:
            doc = self._read_doc()
            before = len(doc["devices"])
            doc["devices"] = [d for d in doc["devices"] if str(d.get("id") or "") != device_id]
            if len(doc["devices"]) == before:
                return False
            doc["sessions"] = [s for s in doc["sessions"] if str(s.get("subject_id") or "") != device_id]
            self._write_doc(doc)
            return True
