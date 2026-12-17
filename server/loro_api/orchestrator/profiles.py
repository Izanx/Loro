"""Named orchestrator profiles on disk (orchestrator.json): versions, model presets and detection
of edits made outside Loro."""

from __future__ import annotations

import difflib
import hashlib
import json
import logging
import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from functools import wraps
from pathlib import Path
from typing import Any, TypeVar, cast

from .. import i18n
from .models import DECISION_MODES, MAX_PROFILE_VERSIONS, OrchestratorProfile


def _atomic_write_json(path: Path, payload: Any) -> tuple[str, str]:
    """Write `payload` atomically; returns (sha256 of the bytes on disk, the text written).

    Written as bytes so Windows does not turn "\\n" into "\\r\\n": the hash must match `_file_sha256`.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    data = text.encode("utf-8")
    tmp = path.with_suffix(f".{threading.get_ident()}.tmp")  # one per thread: two writers must not share it
    tmp.write_bytes(data)
    tmp.replace(path)
    return hashlib.sha256(data).hexdigest(), text


def _file_sha256(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


_F = TypeVar("_F", bound=Callable[..., Any])


def _locked(method: _F) -> _F:
    """The whole read-modify-write of orchestrator.json, one thread at a time (ORC-08)."""
    @wraps(method)
    def wrapper(self: ProfileStore, *args: Any, **kwargs: Any) -> Any:
        with self._lock:
            return method(self, *args, **kwargs)
    return cast(_F, wrapper)


class ProfileStore:
    """Manages named orchestrator profiles in orchestrator.json, plus version backups and external-edit detection."""

    def __init__(self, path: Path) -> None:
        self._lock = threading.RLock()
        self.path = path
        self.meta_path = path.with_name(f"{path.stem}-meta.json")

    def _read_meta(self) -> dict[str, Any]:
        try:
            data = json.loads(self.meta_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (OSError, ValueError):
            pass
        return {"last_saved_sha256": None, "versions": []}

    def _write_meta(self, meta: dict[str, Any]) -> None:
        _atomic_write_json(self.meta_path, meta)

    _warned_shas: set[str] = set()  # log each external edit once, not on every read

    def _read_raw_doc(self) -> dict[str, Any] | None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(raw, dict):
            return None
        if "profiles" in raw and isinstance(raw["profiles"], list):
            return raw
        try:
            prof = OrchestratorProfile.from_dict(raw)
        except ValueError:
            return None
        pname = prof.name or "Predeterminado"
        prof.name = pname
        return {"active_id": "default", "profiles": [{"id": "default", "name": pname, "profile": prof.as_dict()}]}

    @_locked
    def load_state(self) -> dict[str, Any]:
        doc = self._read_raw_doc()
        meta = self._read_meta()
        raw_presets = meta.get("model_presets")
        model_presets = dict(raw_presets) if isinstance(raw_presets, dict) else {}
        if not doc or not doc.get("profiles"):
            return {
                "active_id": None,
                "profiles": [],
                "external_change": None,
                "versions": [],
                "model_presets": model_presets,
            }
        entries: list[dict[str, Any]] = []
        for item in doc["profiles"]:
            if not isinstance(item, dict):
                continue
            try:
                prof = OrchestratorProfile.from_dict(item.get("profile") or item)
            except ValueError:
                continue
            pid = str(item.get("id") or "").strip() or uuid.uuid4().hex[:8]
            name = str(item.get("name") or prof.name or pid).strip()[:60]
            prof.name = name
            entries.append({"id": pid, "name": name, "profile": prof.as_dict()})
        if not entries:
            return {
                "active_id": None,
                "profiles": [],
                "external_change": None,
                "versions": [],
                "model_presets": model_presets,
            }
        active_id = str(doc.get("active_id") or "")
        if not any(e["id"] == active_id for e in entries):
            active_id = entries[0]["id"]
        external_change = self._detect_external_change(meta)
        versions = [{"id": v["id"], "timestamp": v["timestamp"], "reason": v.get("reason", "")}
                    for v in (meta.get("versions") or []) if isinstance(v, dict)]
        return {
            "active_id": active_id,
            "profiles": entries,
            "external_change": external_change,
            "versions": versions,
            "model_presets": model_presets,
        }

    def _detect_external_change(self, meta: dict[str, Any]) -> dict[str, Any] | None:
        saved_sha = meta.get("last_saved_sha256")
        current_sha = _file_sha256(self.path)
        if not saved_sha or not current_sha or saved_sha == current_sha:
            return None
        # The baseline is the file exactly as Loro last wrote it (not an older snapshot), so the diff
        # shows only what was edited from outside.
        prev_text = str(meta.get("last_saved_text") or "")
        try:
            curr_text = self.path.read_text(encoding="utf-8")
        except OSError:
            curr_text = ""
        try:  # same layout on both sides, so reformatting from outside is not shown as "everything changed"
            curr_text = json.dumps(json.loads(curr_text), ensure_ascii=False, indent=2)
        except ValueError:
            pass
        diff = "\n".join(difflib.unified_diff(
            prev_text.splitlines(), curr_text.splitlines(),
            fromfile="guardado-por-loro", tofile="orchestrator.json-actual", lineterm="",
        ))
        if current_sha not in self._warned_shas:
            self._warned_shas.add(current_sha)
            logging.getLogger(__name__).warning(
                "orchestrator.json modified outside Loro (saved=%s current=%s)", saved_sha[:8], current_sha[:8]
            )
        return {"previous_timestamp": str(meta.get("last_saved_at") or ""), "diff": diff[:6000]}

    def _save_doc(self, doc: dict[str, Any], reason: str = "guardado") -> None:
        meta = self._read_meta()
        versions = [v for v in (meta.get("versions") or []) if isinstance(v, dict)]
        prev = self._read_raw_doc()
        if prev is not None:
            versions.insert(0, {
                "id": uuid.uuid4().hex[:10],
                "timestamp": datetime.now(UTC).isoformat(),
                "reason": reason,
                "snapshot": prev,
            })
            versions = versions[:MAX_PROFILE_VERSIONS]
        sha, text = _atomic_write_json(self.path, doc)
        raw_presets = meta.get("model_presets")
        presets = dict(raw_presets) if isinstance(raw_presets, dict) else {}
        for item in doc.get("profiles") or []:
            if not isinstance(item, dict):
                continue
            raw_prof = item.get("profile")
            prof = raw_prof if isinstance(raw_prof, dict) else item
            for ex in prof.get("executors") or []:
                if not isinstance(ex, dict):
                    continue
                engine = str(ex.get("engine") or "").strip()
                if not engine:
                    continue
                model = str(ex.get("model") or "").strip()
                presets[f"{engine}:{model}"] = {
                    "cost": ex.get("cost") or "normal",
                    "aptitudes": dict(ex.get("aptitudes") or {}) if isinstance(ex.get("aptitudes"), dict) else {},
                    "capabilities": dict(ex.get("capabilities") or {}) if isinstance(ex.get("capabilities"), dict) else {},
                    "notes": str(ex.get("notes") or ""),
                    "min_remaining_percent": ex.get("min_remaining_percent"),
                }
        meta["last_saved_sha256"] = sha
        meta["last_saved_text"] = text
        meta["last_saved_at"] = datetime.now(UTC).isoformat()
        meta["versions"] = versions
        meta["model_presets"] = presets
        self._write_meta(meta)

    def active_profile(self) -> OrchestratorProfile | None:
        st = self.load_state()
        entry = next((e for e in st["profiles"] if e["id"] == st["active_id"]), None)
        return OrchestratorProfile.from_dict(entry["profile"]) if entry else None

    @_locked
    def save_active_profile(self, profile: OrchestratorProfile, reason: str = i18n.t("update")) -> dict[str, Any]:
        st = self.load_state()
        profiles = list(st["profiles"])
        active_id = st["active_id"]
        if not profiles:
            pid = "default"
            name = profile.name or "Predeterminado"
            p = profile.copy()
            p.name = name
            doc = {"active_id": pid, "profiles": [{"id": pid, "name": name, "profile": p.as_dict()}]}
            self._save_doc(doc, reason=reason)
            return doc
        for entry in profiles:
            if entry["id"] == active_id:
                name = profile.name or entry["name"]
                p = profile.copy()
                p.name = name
                entry["name"] = name
                entry["profile"] = p.as_dict()
                break
        doc = {"active_id": active_id, "profiles": profiles}
        self._save_doc(doc, reason=reason)
        return doc

    @_locked
    def create_profile(self, name: str, profile: OrchestratorProfile, *, activate: bool = True) -> dict[str, Any]:
        clean_name = name.strip()[:60]
        if not clean_name:
            raise ValueError(i18n.t("The profile needs a name"))
        st = self.load_state()
        profiles = list(st["profiles"])
        pid = uuid.uuid4().hex[:8]
        p = profile.copy()
        p.name = clean_name
        profiles.append({"id": pid, "name": clean_name, "profile": p.as_dict()})
        doc = {"active_id": pid if activate else (st["active_id"] or pid), "profiles": profiles}
        self._save_doc(doc, reason=f"nuevo perfil: {clean_name}")
        return {"id": pid, "name": clean_name, "profile": p.as_dict(), "active_id": doc["active_id"]}

    @_locked
    def update_profile(self, pid: str, *, name: str | None = None, profile: OrchestratorProfile | None = None) -> dict[str, Any]:
        st = self.load_state()
        profiles = list(st["profiles"])
        target: dict[str, Any] | None = next((e for e in profiles if e["id"] == pid), None)
        if target is None:
            raise ValueError("Profile not found")
        new_name = name.strip()[:60] if name is not None else target["name"]
        if not new_name:
            raise ValueError(i18n.t("The profile needs a name"))
        p = profile.copy() if profile is not None else OrchestratorProfile.from_dict(target["profile"])
        p.name = new_name
        target["name"] = new_name
        target["profile"] = p.as_dict()
        self._save_doc({"active_id": st["active_id"], "profiles": profiles}, reason=i18n.t("edit: {}", new_name))
        return target

    @_locked
    def activate_profile(self, pid: str) -> dict[str, Any]:
        st = self.load_state()
        profiles = list(st["profiles"])
        target: dict[str, Any] | None = next((e for e in profiles if e["id"] == pid), None)
        if target is None:
            raise ValueError("Profile not found")
        self._save_doc({"active_id": pid, "profiles": profiles}, reason=f"activado: {target['name']}")
        return target

    @_locked
    def delete_profile(self, pid: str) -> str:
        st = self.load_state()
        profiles = [e for e in st["profiles"] if e["id"] != pid]
        if len(profiles) == len(st["profiles"]):
            raise ValueError("Profile not found")
        if not profiles:
            raise ValueError("At least one profile must remain")
        active_id = str(st["active_id"] if any(e["id"] == st["active_id"] for e in profiles) else profiles[0]["id"])
        self._save_doc({"active_id": active_id, "profiles": profiles}, reason=f"eliminado: {pid}")
        return active_id

    @_locked
    def set_decision_mode(self, mode: str) -> OrchestratorProfile:
        clean = mode.strip().lower()
        if clean not in DECISION_MODES:
            raise ValueError(i18n.t("Invalid decision mode"))
        prof = self.active_profile()
        if prof is None:
            raise ValueError(i18n.t("There is no active profile"))
        prof.decision_mode = clean
        self.save_active_profile(prof, reason=f"modo: {clean}")
        return prof

    @_locked
    def restore_version(self, version_id: str) -> dict[str, Any]:
        meta = self._read_meta()
        versions = [v for v in (meta.get("versions") or []) if isinstance(v, dict)]
        target = next((v for v in versions if v.get("id") == version_id), None)
        if target is None or not isinstance(target.get("snapshot"), dict):
            raise ValueError(i18n.t("Version not found"))
        self._save_doc(target["snapshot"], reason=i18n.t("version {} restored", version_id))
        return self.load_state()

    @_locked
    def acknowledge_external_change(self) -> None:
        meta = self._read_meta()
        sha = _file_sha256(self.path)
        if sha:
            meta["last_saved_sha256"] = sha
            try:
                meta["last_saved_text"] = self.path.read_text(encoding="utf-8")
            except OSError:
                pass
            self._write_meta(meta)


def load_profile(path: Path) -> OrchestratorProfile | None:
    return ProfileStore(path).active_profile()


def save_profile(path: Path, profile: OrchestratorProfile) -> None:
    ProfileStore(path).save_active_profile(profile)
