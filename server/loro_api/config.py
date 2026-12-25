"""Cross-platform configuration, token management, and path discovery for loro-api."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import platform
import secrets
import shutil
import tempfile
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from . import engine_manifests, i18n, plugins
from .context_options import clean_override
from .engine_paths import find_program

logger = logging.getLogger(__name__)


def keep_unreadable(path: Path) -> None:
    """A JSON file that cannot be read is put aside as `<name>.unreadable` before anything writes over it, so what
    was in it can still be recovered by hand (REV10)."""
    try:
        aside = path.with_name(path.name + ".unreadable")
        if path.exists() and not aside.exists():
            os.replace(path, aside)
    except OSError:
        pass


def atomic_write_text(path: Path, content: str, *, mode: int | None = None) -> None:
    """Write `content` to a sibling temp file and atomically replace `path`, preserving previous data on error."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex[:8]}.tmp")  # one per writer
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    file_mode = mode if mode is not None else 0o644
    try:
        fd = os.open(tmp, flags, file_mode)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        if mode is not None and os.name == "posix":
            os.chmod(tmp, mode)
        _replace_with_retry(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _replace_with_retry(source: Path, target: Path) -> None:
    """`os.replace`; on Windows it fails with «access denied» while another writer is swapping the same file, so it waits a moment and tries again."""
    for attempt in range(12):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if os.name != "nt" or attempt == 11:
                raise
            time.sleep(0.005 * (attempt + 1))


def _lock_handle(handle: Any, os_name: str | None = None) -> None:
    target_os = os.name if os_name is None else os_name
    if target_os == "posix":
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    elif target_os == "nt":
        import msvcrt

        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)  # type: ignore[attr-defined]


def acquire_data_dir_lock(data_dir: Path, *, os_name: str | None = None) -> Any:
    """Acquire an exclusive non-blocking lock on `data_dir` so two servers never share one state.

    Compat: it also takes the lock file of the old name: a VoxNode server still running on the same folder (reached
    through the `VoxNode` link, compat) holds that one, and the two must not run at once."""
    data_dir.mkdir(parents=True, exist_ok=True)
    if os.name == "posix":
        try:
            data_dir.chmod(0o700)  # databases, keys and logs live here: not for other local users
        except OSError:
            pass
    handles: list[Any] = []
    try:
        for name in (".loro.lock", ".voxnode.lock"):  # compat: .voxnode.lock is the old server's lock
            handle = (data_dir / name).open("a+", encoding="utf-8")
            handles.append(handle)
            _lock_handle(handle, os_name=os_name)
            handle.seek(0)
            handle.truncate()
            handle.write(str(os.getpid()))
            handle.flush()
    except OSError as exc:
        for handle in handles:
            handle.close()
        raise RuntimeError(f"Ya hay otro servidor Loro usando {data_dir}") from exc
    return _DataDirLock(handles)


class _DataDirLock:
    """The open lock files; closing it releases the folder."""

    def __init__(self, handles: list[Any]) -> None:
        self.handles = handles

    def close(self) -> None:
        for handle in self.handles:
            handle.close()


def get_os_name() -> str:
    return platform.system()  # "Darwin", "Linux", "Windows"


def env_value(name: str, default: str = "") -> str:
    """Read the environment variable `LORO_X`; when it is missing or empty, the old `VOXNODE_X` (compat)."""
    value = os.environ.get(name, "").strip()
    if not value and name.startswith("LORO_"):
        value = os.environ.get("VOXNODE_" + name[len("LORO_"):], "").strip()  # compat: name before Loro
    return value or default


def current_tool_name(name: str) -> str:
    """A saved name of one of Loro's MCP tools as it is called now: `voxnode_x` was renamed `loro_x` (compat)."""
    return "loro_" + name[len("voxnode_"):] if name.startswith("voxnode_") else name  # compat: old tool names


def _standard_data_dir_parts() -> tuple[Path, str, str]:
    """The OS folder holding the data dir, its name and the name it had before the rename to Loro."""
    system = get_os_name()
    if system == "Darwin":
        return Path.home() / "Library" / "Application Support", "Loro", "VoxNode"  # compat: old folder name
    if system == "Windows":
        appdata = os.environ.get("APPDATA")
        base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
        return base, "Loro", "VoxNode"  # compat: old folder name
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".config"
    return base, "loro", "voxnode"  # compat: old folder name


def _legacy_folder_in_use(folder: Path) -> bool:
    """Whether a server of the old name holds its lock in `folder` (compat: `.voxnode.lock`)."""
    lock_path = folder / ".voxnode.lock"  # compat
    if not lock_path.is_file():
        return False
    with lock_path.open("a+", encoding="utf-8") as handle:
        try:
            _lock_handle(handle)
        except OSError:
            return True
    return False  # closing the handle releases the lock just taken


def _is_link(path: Path) -> bool:
    """A symbolic link or, on Windows, a junction (what Loro leaves when the symlink privilege is missing)."""
    isjunction = getattr(os.path, "isjunction", None)  # Python 3.12+
    return path.is_symlink() or bool(isjunction and isjunction(path))


def _link_folder(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        if os.name != "nt":
            raise
        import subprocess

        # A symbolic link needs a privilege most Windows users lack; a junction needs none (same idea as worktree_include).
        done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, text=True, encoding="oem", errors="replace", timeout=30)
        if done.returncode != 0:
            raise


def migrate_legacy_data_dir(base: Path, new_name: str, old_name: str) -> str:
    """Move the data dir of the old name to the new one and leave a link with the old name pointing to it.

    The link lets the old app find its data if the owner goes back to it. Returns what happened:
    "none" (nothing old), "linked" (already migrated), "moved", "both" (the two exist: nothing touched)
    or "busy" (a server of the old name still has the folder open: nothing touched).
    """
    old, new = base / old_name, base / new_name
    if _is_link(old):
        return "linked"
    if not old.exists():
        return "none"
    if new.exists() or new.is_symlink():
        logger.warning("Existen %s y %s: no se mueve ninguna; Loro usa %s", old, new, new)
        return "both"
    if _legacy_folder_in_use(old):
        logger.warning("%s sigue abierta por otro servidor: no se mueve", old)
        return "busy"
    old.rename(new)
    try:
        _link_folder(old, new)
    except OSError as exc:  # no link could be made: the data already moved
        logger.warning("Datos movidos a %s, pero no se pudo dejar el enlace %s: %s", new, old, exc)
    logger.info("Datos movidos de %s a %s", old, new)
    return "moved"


def migrate_default_data_dir() -> str:
    """Brand rename: bring the standard data dir of the old name to the new one (only when none is forced)."""
    if env_value("LORO_DATA_DIR"):
        return "none"
    return migrate_legacy_data_dir(*_standard_data_dir_parts())


def get_default_data_dir() -> Path:
    env_dir = env_value("LORO_DATA_DIR")
    if env_dir:
        return Path(env_dir).expanduser().resolve()

    # A server from before the standard folder, started where its data is. Many projects have a `.env` and a
    # `state.json` of their own: only Loro's database tells, and never a repository (review 0.9.0, I-1).
    here = Path.cwd()
    if (here / ".env").is_file() and (here / "state.json").is_file() and (here / "knowledge.sqlite3").is_file() \
            and not (here / ".git").exists():
        return here.resolve()

    base, name, _ = _standard_data_dir_parts()
    return base / name


def detect_agy_bin() -> str:
    found = find_program("agy")
    if found:
        return found

    system = get_os_name()
    home = Path.home()
    candidates: list[Path] = []
    if system == "Windows":
        local_app = Path(os.environ.get("LOCALAPPDATA", str(home / "AppData" / "Local")))
        prog_files = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
        candidates = [
            local_app / "Programs" / "agy" / "agy.exe",
            local_app / "Programs" / "Antigravity" / "agy.exe",
            local_app / "Programs" / "Antigravity" / "resources" / "app" / "bin" / "agy.exe",
            local_app / "Programs" / "Gemini" / "agy.exe",
            prog_files / "Antigravity" / "agy.exe",
            prog_files / "Gemini" / "agy.exe",
            home / ".local" / "bin" / "agy.exe",
            home / ".local" / "bin" / "agy.cmd",
        ]
    elif system == "Darwin":
        candidates = [
            Path("/Applications/Gemini.app/Contents/Helpers/agy"),
            Path("/Applications/Antigravity.app/Contents/Helpers/agy"),
            Path("/Applications/Antigravity.app/Contents/Resources/app/bin/agy"),
            home / "Applications" / "Gemini.app" / "Contents" / "Helpers" / "agy",
            home / "Applications" / "Antigravity.app" / "Contents" / "Helpers" / "agy",
            home / "Applications" / "Antigravity.app" / "Contents" / "Resources" / "app" / "bin" / "agy",
            home / ".local" / "bin" / "agy",
            Path("/opt/homebrew/bin/agy"),
            Path("/usr/local/bin/agy"),
        ]
    else:
        candidates = [
            home / ".local" / "bin" / "agy",
            Path("/usr/local/bin/agy"),
            Path("/usr/bin/agy"),
            Path("/opt/antigravity/bin/agy"),
            Path("/opt/antigravity/resources/app/bin/agy"),
            Path("/opt/gemini/bin/agy"),
        ]

    for c in candidates:
        if c.is_file():
            return str(c)
    return "agy"


def default_projects_dirs() -> list[str]:
    home = Path.home()
    candidates = [
        home / "proyectos",
        home / "Projects",
        home / "datos" / "apps",
        home / "srv",
        home / "Developer",
    ]
    existing = [str(p) for p in candidates if p.is_dir()]
    return existing or [str(home)]


def get_temp_dir() -> Path:
    return Path(tempfile.gettempdir())


def purge_old_files(directory: Path, prefix: str, max_age_seconds: float, now: float | None = None) -> int:
    """Delete files `prefix*` of `directory` not touched for `max_age_seconds`; returns how many.

    Chat attachments are kept (so old messages can still show them) but must not pile up forever in the
    temporary folder: they are the user's own files, logs and screenshots.
    """
    import time

    cutoff = (now if now is not None else time.time()) - max_age_seconds
    removed = 0
    try:
        candidates = [p for p in directory.iterdir() if p.name.startswith(prefix) and p.is_file()]
    except OSError:
        return 0
    for path in candidates:
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
                removed += 1
        except OSError:
            continue
    return removed


REASONING_EFFORTS = ("low", "medium", "high", "xhigh", "max")
AGY_DEFAULT_MODEL = "gemini-4-hydrogen-medium"


@dataclass
class EngineSettings:
    """Per-engine preferences. Empty strings mean "use the engine's own default"."""

    bin: str = ""
    default_model: str = ""
    default_effort: str = ""
    timeout_seconds: int = 900
    permission: str = ""
    sandbox: bool = False
    # Register Loro's MCP server in this engine's turns (memory/skills tools). Off = text fallback.
    knowledge_mcp: bool = True

    @classmethod
    def from_dict(cls, engine_id: str, raw: dict[str, Any]) -> EngineSettings:
        settings = cls()
        settings.apply(engine_id, raw)
        if not settings.permission:
            settings.permission = engine_manifests.get(engine_id).permissions[0]
        return settings

    def apply(self, engine_id: str, patch: dict[str, Any]) -> None:
        """Merge a partial update, ignoring invalid values instead of storing them."""
        if "bin" in patch:
            self.bin = str(patch["bin"] or "").strip()
        if "default_model" in patch:
            self.default_model = str(patch["default_model"] or "").strip()
        if "default_effort" in patch:
            effort = str(patch["default_effort"] or "").strip()
            self.default_effort = effort if effort in REASONING_EFFORTS else ""
        if "timeout_seconds" in patch:
            try:
                self.timeout_seconds = min(7200, max(30, int(patch["timeout_seconds"])))
            except (TypeError, ValueError):
                pass
        if "permission" in patch and str(patch["permission"]) in engine_manifests.get(engine_id).permissions:
            self.permission = str(patch["permission"])
        if "sandbox" in patch:
            self.sandbox = bool(patch["sandbox"])
        if "knowledge_mcp" in patch:
            self.knowledge_mcp = bool(patch["knowledge_mcp"])


def _default_engines() -> dict[str, EngineSettings]:
    engines = {engine_id: EngineSettings.from_dict(engine_id, {}) for engine_id in engine_manifests.ids()}
    engines["agy"].default_model = AGY_DEFAULT_MODEL
    return engines


LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")
LOG_CATEGORIES = ("http", "agents", "orchestrator", "client")


@dataclass
class LogSettings:
    level: str = "INFO"
    categories: dict[str, bool] = field(default_factory=lambda: {
        "http": True,
        "agents": True,
        "orchestrator": True,
        "client": True,
    })
    privacy_mask: bool = True
    max_file_mb: int = 2
    backup_count: int = 3
    retention_days: int = 14

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> LogSettings:
        settings = cls()
        if isinstance(raw, dict):
            settings.apply(raw)
        return settings

    def apply(self, patch: dict[str, Any]) -> None:
        if "level" in patch:
            lvl = str(patch["level"]).strip().upper()
            if lvl in LOG_LEVELS:
                self.level = lvl
        cats = patch.get("categories")
        if isinstance(cats, dict):
            for key in LOG_CATEGORIES:
                if key in cats:
                    self.categories[key] = bool(cats[key])
        if "privacy_mask" in patch:
            self.privacy_mask = bool(patch["privacy_mask"])
        if "max_file_mb" in patch:
            try:
                mb = int(patch["max_file_mb"])
                if 1 <= mb <= 50:
                    self.max_file_mb = mb
            except (TypeError, ValueError):
                pass
        if "backup_count" in patch:
            try:
                cnt = int(patch["backup_count"])
                if 1 <= cnt <= 20:
                    self.backup_count = cnt
            except (TypeError, ValueError):
                pass
        if "retention_days" in patch:
            try:
                days = int(patch["retention_days"])
                if 0 <= days <= 365:
                    self.retention_days = days
            except (TypeError, ValueError):
                pass


@dataclass
class AutomationSettings:
    """What Loro does by itself, one switch each (the «Automation» section of the settings). New ones are added here."""

    # Keeps a record of every finished task (what was asked, the project before and after, what the owner did with
    # the result) so later it can be measured. It stays on this computer and uses no AI.
    case_bank: bool = True
    # A memory that names files which changed after it was written stops being sent in full (title only, «may be
    # outdated») until the owner confirms it still holds.
    stale_memories: bool = True
    # Tells the owner when the agent repeats the same failure while it edits files («Watch for loops»), after this many
    # identical failures (2 to 10). It only tells: nothing is stopped.
    loop_watch: bool = True
    loop_attempts: int = 3
    # The agent writes down where a long task stands (`loro_save_state`) and gets it back after a cut: a quota
    # error, a restart, a change of model. Off: the tool says so, nothing is delivered and the files stay as they are.
    task_state: bool = True
    # After a large change, a cheaper agent reads it in a copy of the project and reports only what it finds. Off by
    # default: it spends quota nobody asked for. Empty engine/model: chosen by Loro (another engine, its cheapest model).
    day_after: bool = False
    day_after_engine: str = ""
    day_after_model: str = ""
    # In the orchestrator, the final review becomes adversarial: another engine tries to break the change and the author
    # fixes, once, what is proven. Off by default: it uses more quota. Needs «Final review» in the active profile.
    cross_review: bool = False
    # Discarding a change or going back to an earlier point may carry a reason; with three alike, a cheap engine words one
    # short rule, proposed as a pending memory. Off by default: the reasons of the owner go to an engine.
    learn_corrections: bool = False
    # Each night every installed engine answers two fixed requests in an empty folder, to tell the owner when Loro stops
    # understanding one or its output changes. Off by default: it spends a little quota every day.
    engine_canary: bool = False
    # Who does Loro's small jobs (commit message, summary and name of a conversation, rule learnt from corrections):
    # empty = none, each job uses the engine it used before; else an engine and a model (empty = its cheapest).
    helper_engine: str = ""
    helper_model: str = ""
    # When an engine lists a model Loro did not know, that night it replays a few of the owner's tasks with the new one
    # and the one in use, in copies, and the morning report says how it went. Off by default: it spends quota.
    compare_new_models: bool = False
    # What counts as a «large» change for the review after big changes: this many files or this many changed lines
    # (either one is enough).
    big_change_files: int = 5
    big_change_lines: int = 150
    # The quota every automatic job (review after big changes, nightly canary, model comparison, helper engine, rules
    # learnt from corrections) leaves for the owner's own work: below this percent left on an engine they do not use it.
    quota_floor: int = 20
    # The night window, the computer's hours [from, to): the model comparison runs inside it and the canary starts
    # at its first hour. «To» may be smaller than «from» (a window through midnight).
    night_from: int = 2
    night_to: int = 6

    FLAGS = ("case_bank", "stale_memories", "loop_watch", "task_state", "day_after", "cross_review", "learn_corrections",
             "engine_canary", "compare_new_models")  # the names that are switches
    TEXTS = ("day_after_engine", "day_after_model", "helper_engine", "helper_model")  # free choices, checked for shape only
    # The whole numbers and what each may be, lowest and highest.
    NUMBERS = {"loop_attempts": (2, 10), "big_change_files": (1, 100), "big_change_lines": (10, 5000),
               "quota_floor": (0, 50), "night_from": (0, 23), "night_to": (0, 23)}
    ATTEMPTS = NUMBERS["loop_attempts"]  # what `loop_attempts` may be

    @classmethod
    def _number_ok(cls, name: str, value: object) -> bool:
        low, high = cls.NUMBERS[name]
        return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high

    @classmethod
    def _attempts_ok(cls, value: object) -> bool:
        return cls._number_ok("loop_attempts", value)

    @staticmethod
    def _text_ok(value: object) -> bool:
        return isinstance(value, str) and len(value) <= 120 and value == value.strip() and "\n" not in value

    @classmethod
    def valid(cls, patch: object) -> bool:
        """Whether a client's patch is one this version understands: only known names, switches that are booleans and
        the number of failures inside its range (a request that is not is refused, not half applied)."""
        if not isinstance(patch, dict) or not patch:
            return False
        return all(
            (isinstance(value, bool) if name in cls.FLAGS else cls._number_ok(name, value) if name in cls.NUMBERS
             else cls._text_ok(value) if name in cls.TEXTS else False)
            for name, value in patch.items())

    def apply(self, patch: dict[str, Any]) -> None:
        for name in self.FLAGS:
            if isinstance(patch.get(name), bool):
                setattr(self, name, patch[name])
        for name in self.TEXTS:
            if self._text_ok(patch.get(name)):
                setattr(self, name, patch[name])
        for name in self.NUMBERS:  # out of range: it stays as it was (the default when loading)
            if self._number_ok(name, patch.get(name)):
                setattr(self, name, patch[name])

    def is_night(self, hour: int) -> bool:
        """Whether this hour of the computer's clock is inside the night window (one that wraps midnight works too;
        «from» equal to «to» is a window of no hours)."""
        if self.night_from <= self.night_to:
            return self.night_from <= hour < self.night_to
        return hour >= self.night_from or hour < self.night_to


def _load_automation(raw: object) -> AutomationSettings:
    """Unknown keys are ignored and wrong types fall back to the default: an older or hand-edited file never stops the server."""
    settings = AutomationSettings()
    if isinstance(raw, dict):
        settings.apply(raw)
    return settings


@dataclass
class ServerConfig:
    api_token: str = ""
    host: str = "127.0.0.1"
    port: int = 8765
    public_url: str = ""
    # Where a short notice goes when a run needs the user (AVI-12). Empty: none.
    notify_webhook_url: str = ""
    default_workdir: str = field(default_factory=lambda: str(Path.home()))
    projects_dirs: list[str] = field(default_factory=default_projects_dirs)
    engines: dict[str, EngineSettings] = field(default_factory=_default_engines)
    # Off by default: the remote terminal runs any command on this computer.
    allow_remote_terminal: bool = False
    # Off by default (REV-013): the text of the answers leaves this computer for Microsoft's online voices.
    allow_cloud_voice: bool = False
    # Off by default: keeps this computer from going to idle sleep while the server runs (the screens may still turn off).
    keep_awake: bool = False
    sandbox_turns: bool = False
    # Block 13: when the system holds the engines ("off", "team": the posts in Bots, "all": every turn), whether
    # their network goes only through Loro's proxy, and the hosts the owner allowed there besides the makers' own.
    system_limits: str = "team"
    limit_network: bool = False
    allowed_hosts: list[str] = field(default_factory=list)
    # Which kinds of file a turn creates go to the artifact gallery (turn_documents.DOCUMENT_KINDS); an empty list: none.
    artifact_kinds: list[str] = field(default_factory=lambda: ["md", "html", "txt"])
    # What happens with what a conversation changes in its copy: "approve" in Loro, or a Git "branch" to merge.
    copy_changes: str = "approve"
    shared_folders: list[str] = field(default_factory=list)  # projects whose conversations share the folder
    language: str = "es"  # "es", "en" or "auto": what Loro itself says
    backup_every_hours: int = 24  # encrypted copies of the databases (N6); 0 = off
    mcp_disabled_tools: list[str] = field(default_factory=list)
    # What Loro adds to a turn by default (see context_options.py); empty = everything.
    context_defaults: dict[str, Any] = field(default_factory=dict)
    mcp_action_timeout: int = 240
    update_repository: str = ""
    auto_update: bool = False  # install a new Loro version by itself when the server is idle (off: only tell the owner)
    onboarding_completed: bool = False
    tls_mode: str = "off"
    behind_proxy: bool = False  # a proxy or tunnel is in front: no request counts as coming from this computer
    tls_cert_path: str = ""
    tls_key_path: str = ""
    logs: LogSettings = field(default_factory=LogSettings)
    automation: AutomationSettings = field(default_factory=AutomationSettings)

    def engine(self, engine_id: str) -> EngineSettings:
        """Settings of an engine; one added while running (an ACP agent) starts with the defaults."""
        if engine_id not in self.engines:
            self.engines[engine_id] = EngineSettings.from_dict(engine_id, {})
        return self.engines[engine_id]

    def to_public_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d.pop("api_token", None)
        return d


def _system_limits_mode(raw: Any) -> str:
    from .system_limits import DEFAULT_MODE, MODES
    return raw if isinstance(raw, str) and raw in MODES else DEFAULT_MODE


def _hosts(raw: Any) -> list[str]:
    """The owner's allowed hosts, cleaned, without repeats, at most 100."""
    from .egress_proxy import normalize_host
    if not isinstance(raw, list):
        return []
    return list(dict.fromkeys(host for host in (normalize_host(str(item)) for item in raw) if host))[:100]


def _artifact_kinds(raw: Any) -> list[str]:
    """The chosen artifact kinds, known ones only and in the usual order; missing or malformed: the default."""
    from .turn_documents import DEFAULT_KINDS, DOCUMENT_KINDS
    if not isinstance(raw, list):
        return list(DEFAULT_KINDS)
    return [kind for kind in DOCUMENT_KINDS if kind in raw]


def _load_engines(raw: dict[str, Any], env_str: Callable[..., str]) -> dict[str, EngineSettings]:
    """Read per-engine settings, migrating the flat keys used before Loro 1.1."""
    stored = raw.get("engines")
    if isinstance(stored, dict):
        kept = [*engine_manifests.ids(), *(key for key in stored if key not in engine_manifests.ids()
                                         and isinstance(stored[key], dict))]  # ACP agents register later
        engines = {
            engine_id: EngineSettings.from_dict(engine_id, stored.get(engine_id) or {})
            for engine_id in kept
        }
    else:
        legacy_timeout = raw.get("agy_timeout_seconds") or env_str("LORO_AGY_TIMEOUT_SECONDS", "AGY_TIMEOUT_SECONDS")
        shared = {"timeout_seconds": legacy_timeout} if legacy_timeout else {}
        engines = {
            "agy": EngineSettings.from_dict("agy", {
                **shared,
                "bin": raw.get("agy_bin") or env_str("LORO_AGY_BIN", "AGY_BIN"),
                "default_model": raw.get("default_model") or env_str("LORO_DEFAULT_MODEL", "DEFAULT_MODEL")
                or AGY_DEFAULT_MODEL,
            }),
            "codex": EngineSettings.from_dict("codex", {**shared, "bin": raw.get("codex_bin") or ""}),
            "claude": EngineSettings.from_dict("claude", {
                **shared,
                "bin": raw.get("claude_bin") or "",
                "permission": raw.get("claude_permission_mode") or env_str("LORO_CLAUDE_PERMISSION_MODE"),
            }),
            "opencode": EngineSettings.from_dict("opencode", {
                **shared,
                "bin": raw.get("opencode_bin") or env_str("LORO_OPENCODE_BIN"),
            }),
        }
    for engine_id in engine_manifests.ids():  # connectors, when the settings still come from an old version
        engines.setdefault(engine_id, EngineSettings.from_dict(engine_id, {}))
    if not engines["agy"].bin:
        engines["agy"].bin = detect_agy_bin()
    return engines


def _read_settings(path: Path) -> str:
    """The settings file. One that exists and cannot be read stops the start: going on with the defaults would write a new
    access key over it, and every paired device would be left out."""
    for attempt in range(5):
        try:
            return path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            if attempt == 4:
                raise
            time.sleep(0.2)
    return ""


def _number(value: object, default: int, low: int, high: int) -> int:
    """A number of the settings file, which may have been edited by hand."""
    try:
        found = int(str(value))
    except ValueError:
        return default
    return found if low <= found <= high else default


class ConfigManager:
    def __init__(self, data_dir: Path | None = None) -> None:
        self.data_dir = (data_dir or get_default_data_dir()).resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        if os.name == "posix":  # conversations, memories and logs: not for this computer's other users
            with contextlib.suppress(OSError):
                self.data_dir.chmod(0o700)
        self.config_file = self.data_dir / "config.json"
        self.state_file = self.data_dir / "state.json"
        self.log_file = self.data_dir / "loro-api.log"
        plugins.load(self.data_dir)  # before reading the settings: each connector has its own
        self.config = self._load()

    def _load(self) -> ServerConfig:
        # Optional .env in data_dir or cwd for headless compatibility
        for env_path in (self.data_dir / ".env", Path.cwd() / ".env"):
            if env_path.is_file():
                load_dotenv(env_path, override=False)

        raw: dict[str, Any] = {}
        if self.config_file.is_file():
            written = _read_settings(self.config_file)
            try:
                loaded = json.loads(written)
                if isinstance(loaded, dict):
                    raw = loaded
            except Exception:
                raw = {}
                # SEC-14: a settings file that cannot be read is kept aside before the next save writes a new one over it.
                try:
                    shutil.copy2(self.config_file, self.config_file.with_name("config.json.bad"))
                    logging.getLogger("loro-api").warning("config.json could not be read; a copy is in config.json.bad and defaults are used")
                except OSError:
                    pass

        def env_str(*names: str) -> str:
            for name in names:
                val = env_value(name)
                if val:
                    return val
            return ""

        env_proj = env_str("LORO_PROJECTS_DIRS", "PROJECTS_DIRS")
        env_projects_list = [p.strip() for p in env_proj.split(",") if p.strip()] if env_proj else None

        token = str(raw.get("api_token") or env_str("LORO_API_TOKEN", "API_TOKEN")).strip()
        if not token:
            token = secrets.token_urlsafe(32)

        allow_term_raw = raw.get("allow_remote_terminal")
        if allow_term_raw is None:
            env_term = env_str("LORO_ALLOW_REMOTE_TERMINAL")
            allow_remote_terminal = env_term.lower() in {"1", "true", "yes", "on"}
        else:
            allow_remote_terminal = bool(allow_term_raw)

        cfg = ServerConfig(
            api_token=token,
            host=str(raw.get("host") or env_str("LORO_HOST", "HOST") or "127.0.0.1").strip(),
            port=_number(raw.get("port") or env_str("LORO_PORT", "PORT"), 8765, 1, 65535),
            public_url=str(raw.get("public_url") or env_str("LORO_PUBLIC_URL", "PUBLIC_URL")).strip().rstrip("/"),
            notify_webhook_url=str(raw.get("notify_webhook_url") or "").strip(),
            default_workdir=str(
                raw.get("default_workdir") or env_str("LORO_DEFAULT_WORKDIR", "DEFAULT_WORKDIR") or str(Path.home())
            ).strip(),
            projects_dirs=raw.get("projects_dirs") or env_projects_list or default_projects_dirs(),
            engines=_load_engines(raw, env_str),
            allow_remote_terminal=allow_remote_terminal,
            allow_cloud_voice=bool(raw.get("allow_cloud_voice", False)),
            keep_awake=bool(raw.get("keep_awake", False)),
            sandbox_turns=bool(raw.get("sandbox_turns", False)),
            system_limits=_system_limits_mode(raw.get("system_limits")),
            limit_network=bool(raw.get("limit_network", False)),
            allowed_hosts=_hosts(raw.get("allowed_hosts")),
            artifact_kinds=_artifact_kinds(raw.get("artifact_kinds")),
            copy_changes="branch" if raw.get("copy_changes") == "branch" else "approve",
            shared_folders=[str(p) for p in raw.get("shared_folders") or []],
            backup_every_hours=_number(raw.get("backup_every_hours"), 24, 0, 720),
            language=str(raw.get("language")) if raw.get("language") in i18n.SETTINGS else "es",
            mcp_disabled_tools=[current_tool_name(str(t)) for t in raw.get("mcp_disabled_tools") or []],
            context_defaults=clean_override(raw.get("context_defaults")),
            mcp_action_timeout=_number(raw.get("mcp_action_timeout"), 240, 1, 86400),
            update_repository=str(raw.get("update_repository") or ""),
            auto_update=bool(raw.get("auto_update", False)),
            onboarding_completed=bool(raw.get("onboarding_completed", False)),
            tls_mode=str(raw.get("tls_mode") or env_str("LORO_TLS_MODE") or "off").strip().lower(),
            behind_proxy=bool(raw.get("behind_proxy", env_str("LORO_BEHIND_PROXY") in {"1", "true", "yes"})),
            tls_cert_path=str(raw.get("tls_cert_path") or env_str("LORO_TLS_CERT_PATH")).strip(),
            tls_key_path=str(raw.get("tls_key_path") or env_str("LORO_TLS_KEY_PATH")).strip(),
            logs=LogSettings.from_dict(raw.get("logs") if isinstance(raw.get("logs"), dict) else None),
            automation=_load_automation(raw.get("automation")),
        )
        # Also persist once after migrating the legacy flat engine keys.
        if not self.config_file.is_file() or not raw.get("api_token") or "engines" not in raw:
            self._save(cfg)
        return cfg

    def _save(self, cfg: ServerConfig) -> None:
        atomic_write_text(
            self.config_file,
            json.dumps(asdict(cfg), indent=2, ensure_ascii=False),
            mode=0o600,
        )

    def update(self, patch: dict[str, Any]) -> ServerConfig:
        c = self.config
        if "host" in patch and str(patch["host"]).strip():
            c.host = str(patch["host"]).strip()
        if "port" in patch:
            port = int(patch["port"])
            if 1 <= port <= 65535:
                c.port = port
        if "public_url" in patch:
            c.public_url = str(patch["public_url"]).strip().rstrip("/")
        if "notify_webhook_url" in patch:
            c.notify_webhook_url = str(patch["notify_webhook_url"] or "").strip()
        if "default_workdir" in patch and str(patch["default_workdir"]).strip():
            c.default_workdir = str(patch["default_workdir"]).strip()
        engines_patch = patch.get("engines")
        if isinstance(engines_patch, dict):
            for engine_id, engine_patch in engines_patch.items():
                if (engine_id in c.engines or engine_id in engine_manifests.ids()) and isinstance(engine_patch, dict):
                    c.engine(engine_id).apply(engine_id, engine_patch)
        if "allow_remote_terminal" in patch:
            c.allow_remote_terminal = bool(patch["allow_remote_terminal"])
        if "allow_cloud_voice" in patch:
            c.allow_cloud_voice = bool(patch["allow_cloud_voice"])
        if "keep_awake" in patch:
            c.keep_awake = bool(patch["keep_awake"])
        if isinstance(patch.get("automation"), dict):
            c.automation.apply(patch["automation"])
        if "language" in patch and patch["language"] in i18n.SETTINGS:
            c.language = str(patch["language"])
        if "backup_every_hours" in patch:
            c.backup_every_hours = max(0, min(720, int(patch["backup_every_hours"])))
        if "artifact_kinds" in patch:
            c.artifact_kinds = _artifact_kinds(patch["artifact_kinds"])
        if "sandbox_turns" in patch:
            c.sandbox_turns = bool(patch["sandbox_turns"])
        if "system_limits" in patch:
            c.system_limits = _system_limits_mode(patch["system_limits"])
        if "limit_network" in patch:
            c.limit_network = bool(patch["limit_network"])
        if "allowed_hosts" in patch:
            c.allowed_hosts = _hosts(patch["allowed_hosts"])
        if patch.get("copy_changes") in ("approve", "branch"):
            c.copy_changes = str(patch["copy_changes"])
        if "shared_folders" in patch:
            c.shared_folders = sorted({str(p) for p in patch["shared_folders"]})
        if "context_defaults" in patch:
            c.context_defaults = clean_override(patch["context_defaults"])
        if "mcp_disabled_tools" in patch:
            c.mcp_disabled_tools = sorted({current_tool_name(str(t)) for t in patch["mcp_disabled_tools"]})
        if "mcp_action_timeout" in patch:
            c.mcp_action_timeout = int(patch["mcp_action_timeout"])
        if "update_repository" in patch:
            c.update_repository = str(patch["update_repository"]).strip()
        if "auto_update" in patch:
            c.auto_update = bool(patch["auto_update"])
        if "onboarding_completed" in patch:
            c.onboarding_completed = bool(patch["onboarding_completed"])
        if "tls_mode" in patch:
            mode = str(patch["tls_mode"]).strip().lower()
            if mode in {"off", "self_signed", "custom"}:
                c.tls_mode = mode
        if "behind_proxy" in patch:
            c.behind_proxy = bool(patch["behind_proxy"])
        if "tls_cert_path" in patch:
            c.tls_cert_path = str(patch["tls_cert_path"]).strip()
        if "tls_key_path" in patch:
            c.tls_key_path = str(patch["tls_key_path"]).strip()
        if "projects_dirs" in patch:
            val = patch["projects_dirs"]
            if isinstance(val, str):
                c.projects_dirs = [p.strip() for p in val.split(",") if p.strip()]
            elif isinstance(val, list):
                c.projects_dirs = [str(p).strip() for p in val if str(p).strip()]
        if isinstance(patch.get("logs"), dict):
            c.logs.apply(patch["logs"])
        self._save(c)
        return c

    def reload(self) -> ServerConfig:
        self.config = self._load()
        return self.config

    def regenerate_token(self) -> str:
        self.config.api_token = secrets.token_urlsafe(32)
        self._save(self.config)
        return self.config.api_token
