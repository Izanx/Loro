"""Constants and helpers of the server that live outside `create_app`, shared with the route modules."""

from __future__ import annotations

import base64
import io
import json
import logging
import socket
import sys
from pathlib import Path
from typing import Any, ParamSpec, TypeVar

import qrcode

from . import i18n
from .engines import kill_session_leftovers, snapshot_descendants, terminate_process_tree
from .logging_setup import setup_ring_logger
from .owner_permission import answer_tool_permission
from .timed_value import TimedValue
from .tls import resolve_tls_materials

P = ParamSpec("P")
T = TypeVar("T")
logger = logging.getLogger("loro-api")


class TtlCache(TimedValue[T]):
    """A value kept for `seconds`, that a route can drop early (`invalidate`) when its source changes."""

    def invalidate(self) -> None:
        self.clear()

UPLOAD_PREFIX = "loro_api_file_"
VIEWABLE_IMAGES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
MAX_TEXT_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB for text/code files
SPEECH_LABELS = {
    "dictation": i18n.mark("Dictation (Whisper)"),
    "voice": i18n.mark("Offline voice (Kokoro)"),
}
MAX_CHAT_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB for images and PDFs
IMAGE_UPLOAD_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
TEXT_UPLOAD_EXTS = {
    ".txt", ".md", ".markdown", ".json", ".jsonl", ".yaml", ".yml", ".toml",
    ".xml", ".html", ".htm", ".css", ".scss", ".sql", ".csv", ".tsv", ".log",
    ".ini", ".conf", ".env", ".properties", ".gradle", ".diff", ".patch",
    ".py", ".kt", ".kts", ".java", ".js", ".jsx", ".ts", ".tsx",
    ".sh", ".bash", ".zsh", ".c", ".h", ".cpp", ".hpp", ".go", ".rs", ".swift",
}
DOC_UPLOAD_EXTS = {".pdf"}
ALLOWED_UPLOAD_EXTS = IMAGE_UPLOAD_EXTS | TEXT_UPLOAD_EXTS | DOC_UPLOAD_EXTS


def max_upload_bytes_for(ext: str) -> int:
    return MAX_TEXT_UPLOAD_BYTES if ext in TEXT_UPLOAD_EXTS else MAX_CHAT_UPLOAD_BYTES
VALID_MODES = {"auto", "plan", "accept-edits"}
ORCH_QUOTA_PROBE_SECONDS = 4.0
ORCH_QUOTA_STALE_SECONDS = 15 * 60
AUDITED_PATHS = ("/tasks", "/knowledge", "/orchestrator", "/runs", "/mcp")
AUDITED_EVENTS = {
    "error", "cancelled", "orchestration", "delegation", "report", "substitution", "quota_guard",
    "executor_error", "principal_note", "permission_request", "done", "executor_unavailable", "rating",
    "delegation_waiting", "delegation_not_started",
}
AUDITED_FIELDS = (
    "agent_role", "round", "engine", "from", "to", "error_kind", "had_effects", "message", "instruction",
    "text", "files", "rounds", "orchestration_id", "conversation_id", "task_suggestion", "remaining_percent",
    "threshold_percent", "role", "tool_name", "response", "delegation_id", "rating", "reason", "by", "status",
)
QUEUE_POLL_SECONDS = 15
BACKGROUND_RETRY_SECONDS = 3
# How long a background report waits for its busy project before it goes to «Waiting for you» (REV-066).
# Decided by the owner on 2026-12-10.
REPORT_BUSY_WAIT_SECONDS = 30 * 60
# How many times a background report tries to start a principal that fails, before it goes to «Waiting for you».
# Decided by the owner on 2026-12-10.
REPORT_START_ATTEMPTS = 3
# How long «Deliver now» waits to see whether the principal really started before answering.
REPORT_DELIVER_CHECK_SECONDS = 5.0
BUSY_MESSAGE = "An agent task is running. Stop it or wait before making this change."
SLOW_REQUEST_SECONDS = 5.0
RELAY_RUN_RETENTION_SECONDS = 300
USAGE_CACHE_SECONDS = 60
USAGE_TIMEOUT_SECONDS = 8
VALID_EFFORTS = {"low", "medium", "high", "xhigh", "max"}

_log_buffer = setup_ring_logger()
logging.getLogger().setLevel(logging.INFO)




def _resource_path(rel: str) -> Path:
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass))
        exe_parent = Path(sys.executable).resolve().parent
        candidates.append(exe_parent)
        candidates.append(exe_parent.parent / "Resources")
    candidates.append(Path(__file__).resolve().parent)

    for base in candidates:
        for sub in (base / rel, base / "loro_api" / rel):
            if sub.is_file():
                return sub
    return Path(__file__).resolve().parent / rel


def _detect_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = str(s.getsockname()[0])
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def _make_qr_data_uri(payload: str) -> str:
    qr = qrcode.QRCode(version=None, box_size=7, border=2)
    qr.add_data(payload)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#E8EAED", back_color="#171923")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


async def send_permission_decision(
    runtimes: list[dict[str, Any]], approved: bool, request_id: str | None = None, *,
    explanation: str = "", code: str = "",
) -> bool:
    """Route a permission decision to whichever runtime (main or isolated) owns `request_id`.

    `explanation` tells the agent why it was rejected, where its CLI can hear it (72); `code` says to the clients
    why it was answered without them ("unanswered": nobody did in time)."""
    wanted = request_id or ""
    if wanted.startswith("loro-") and answer_tool_permission(runtimes, wanted, bool(approved), explanation):
        return True  # a card of one of Loro's own tools: the tool is waiting for it, not the engine
    for target in runtimes:
        stdin = target.get("active_stdin")
        pending_id = target.get("pending_permission_id")
        if stdin is None or pending_id is None or pending_id != wanted:
            continue
        reply = target.get("permission_reply")  # each CLI has its own words; agy's otherwise
        payload = reply(bool(approved), explanation) if reply else (json.dumps({
            "type": "permission_response",
            "request_id": wanted,
            "approved": bool(approved),
        }) + "\n").encode("utf-8")
        try:
            stdin.write(payload)
            await stdin.drain()
            target["pending_permission_id"] = None
            target["pending_permission_nonce"] = None
            # Every client following the turn learns it was answered (it may have been on another device).
            target["permission_resolution"] = {"type": "permission_resolved", "request_id": wanted,
                                               "approved": bool(approved), **({"code": code} if code else {})}
            answered = target.get("permission_answered")
            if answered:
                answered()
            return True
        except Exception:
            return False
    return False


async def cancel_runtime_proc(state: dict[str, Any]) -> bool:
    """Cancel only the active subprocess inside `state`, without touching other runs."""
    proc = state.get("active_proc")
    if proc is not None and proc.returncode is None:
        state["cancel_requested"] = True
        sweep = isinstance(getattr(proc, "pid", None), int) and state.get("orphan_session") == proc.pid  # engine asked (Claude, OpenCode)
        children = await snapshot_descendants(proc.pid) if sweep else []  # before it dies: then nothing links them
        await terminate_process_tree(proc)
        if sweep:  # what the agent left outside the group of its CLI
            await kill_session_leftovers(proc.pid, children, str(state.get("orphan_mark") or ""))
        return True
    return False


def preferred_conversation_workdir(
    state: dict[str, Any], engine: str, conversation_id: str, from_transcript: str
) -> str:
    """Folder to open a conversation in: the one Loro last used for it, if it still exists.

    The folder read from the transcript is only a fallback: it is the *last* cwd of the agent's shell,
    which drifts into subfolders whenever the agent runs `cd` (and then became the project).
    """
    saved = ((state.get("conversation_workdirs") or {}).get(engine) or {}).get(conversation_id)
    if isinstance(saved, str) and Path(saved).is_dir():
        return saved
    return from_transcript


# Bumped when a client needs something new from the server. Fields are only ever added, never removed or
# narrowed, so an older client keeps working (CAL-05).
API_LEVEL = 2
SERVER_FEATURES = (
    "client_message_id",  # sends can be acknowledged and are not run twice
    "pending_kind",  # /status says whether a permission or a question waits
    "device_scope",  # /status says whether this device is read-only
    "voice_mode",  # answers heard in Live are short
    "notify_webhook",  # a short notice can go out to a webhook
    "server_queue",  # queued messages are kept and sent by the server (/queue)
    "quota_notices",  # «out of quota» notices on the chat socket and in /status (C-59)
    "status_by_folder",  # /status?workdir= answers about that folder only; an older server ignores it (REV10-M11)
)


def _resolve_pairing_url(raw_public: str, lan_ip: str, port: int, tls_enabled: bool = False) -> str:
    scheme = "https" if tls_enabled else "http"
    val = raw_public.strip().rstrip("/")
    if not val:
        return f"{scheme}://{lan_ip}:{port}"
    if "://" in val:
        return val
    # Bare host (e.g. loro.example.com) -> scheme://<host>:<port> (unless port already given)
    if ":" in val.split("/")[0]:
        return f"{scheme}://{val}"
    return f"{scheme}://{val}:{port}"


def pairing_address(cfg: Any, data_dir: Path) -> tuple[str, bool, str]:
    """The address a device pairs with: (node URL, TLS active, certificate SHA-256). One place for both callers (REV-005)."""
    certfile, keyfile, cert_sha256 = resolve_tls_materials(
        tls_mode=cfg.tls_mode, data_dir=data_dir, public_url=cfg.public_url,
        tls_cert_path=cfg.tls_cert_path, tls_key_path=cfg.tls_key_path,
    )
    tls_active = bool(certfile and keyfile)
    return _resolve_pairing_url(cfg.public_url, _detect_lan_ip(), cfg.port, tls_enabled=tls_active), tls_active, cert_sha256


class DownloadRegistry(dict[str, Path]):
    """The files the agent offers to download, by id. It keeps the latest ones so it cannot grow for ever (REV-015)."""

    MAX_ENTRIES = 2000

    def __setitem__(self, key: str, value: Path) -> None:
        super().__setitem__(key, value)
        while len(self) > self.MAX_ENTRIES:
            del self[next(iter(self))]  # dicts keep insertion order: the first is the oldest
