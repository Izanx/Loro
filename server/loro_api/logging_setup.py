"""Structured logging setup with configurable level, category filters, privacy masking, and retention."""

from __future__ import annotations

import logging
import os
import re
import sys
import time
from collections import deque
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from .config import LogSettings

LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"

_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._~+/=-]{6,}", re.IGNORECASE)
_KV_SECRET_RE = re.compile(
    r"((?:api[_-]?token|token|password|secret|authorization|x-api-key)[\"']?\s*[:=]\s*[\"']?)([^\s\"',;}{]{6,})",
    re.IGNORECASE,
)
_PROMPT_RE = re.compile(r"(prompt\s*[:=]\s*[\"']?)([^\"'\n]{24,})", re.IGNORECASE)
_HOME_STR = str(Path.home())


def mask_sensitive_text(text: str) -> str:
    """Redact bearer tokens, API keys, long prompt snippets, and the user's home prefix."""
    masked = _BEARER_RE.sub(r"\1***", text)
    masked = _KV_SECRET_RE.sub(lambda m: m.group(0) if m.group(2).lower() == "bearer" else f"{m.group(1)}***", masked)
    masked = _PROMPT_RE.sub(r"\1[texto oculto]", masked)
    if _HOME_STR and _HOME_STR != "~":
        masked = masked.replace(_HOME_STR, "~")
    return masked


def classify_log_category(logger_name: str, message: str) -> str:
    """Map a log record to one of the user-configurable categories."""
    low = (logger_name or "").lower()
    if low.startswith("uvicorn"):
        return "http"
    if "orchestrat" in low or message.startswith("[Orquestador]"):
        return "orchestrator"
    if message.startswith("Cliente "):
        return "client"
    return "agents"


class PrivacyAndCategoryFilter(logging.Filter):
    """Filter log records by enabled category and dynamically enforce privacy masking."""

    def __init__(self, settings: LogSettings | None = None) -> None:
        super().__init__()
        self.settings = settings or LogSettings()

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:
            msg = str(record.msg)
        cat = classify_log_category(record.name, msg)
        # Switching a category off never hides what went wrong. "client" is the exception: that switch
        # is precisely about the errors the web and the app report.
        if record.levelno >= logging.WARNING and cat != "client":
            return True
        return bool(self.settings.categories.get(cat, True))


class LoroFormatter(logging.Formatter):
    """Formatter that optionally masks sensitive values when privacy_mask is active."""

    def __init__(self, fmt: str = LOG_FORMAT, privacy_mask: bool = True) -> None:
        super().__init__(fmt)
        self.privacy_mask = privacy_mask

    def format(self, record: logging.LogRecord) -> str:
        rendered = super().format(record)
        return mask_sensitive_text(rendered) if self.privacy_mask else rendered


class RingBufferHandler(logging.Handler):
    """Keep the most recent formatted log lines in memory for live diagnostics."""

    def __init__(self, maxlen: int = 250) -> None:
        super().__init__()
        self.lines: deque[str] = deque(maxlen=maxlen)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.lines.append(self.format(record))
        except Exception:
            pass


def _release_file(handler: logging.FileHandler) -> None:
    """On Windows an open file cannot be deleted, renamed or replaced by anybody else (the user clearing the log folder, an
    uninstall, a test cleaning up): close it after each record and let the next one open it again in append mode."""
    if sys.platform == "win32" and handler.stream is not None:
        handler.acquire()
        try:
            if handler.stream is not None:
                handler.stream.flush()
                handler.stream.close()
                handler.stream = None  # type: ignore[assignment]
        finally:
            handler.release()


def _ignore_missing_file(handler: logging.Handler, record: logging.LogRecord) -> bool:
    """The log folder was deleted or is locked: a log line must never turn into a traceback for every handler and every record."""
    return isinstance(sys.exc_info()[1], OSError)


class ReleasingFileHandler(logging.FileHandler):
    def emit(self, record: logging.LogRecord) -> None:
        try:
            super().emit(record)
        except OSError:  # opening a file that is gone must not raise into the code that logged
            self.handleError(record)
            return
        _release_file(self)

    def handleError(self, record: logging.LogRecord) -> None:
        if not _ignore_missing_file(self, record):
            super().handleError(record)


class ReleasingRotatingFileHandler(RotatingFileHandler):
    def emit(self, record: logging.LogRecord) -> None:
        try:
            super().emit(record)
        except OSError:  # opening a file that is gone must not raise into the code that logged
            self.handleError(record)
            return
        _release_file(self)

    def handleError(self, record: logging.LogRecord) -> None:
        if not _ignore_missing_file(self, record):
            super().handleError(record)


def _drop_file_handlers(*loggers: logging.Logger) -> None:
    """Loro writes one log file per process (its data folder): a file handler left from an earlier configuration, for another
    folder, must not stay attached (it would keep a deleted folder's file in every record from now on)."""
    for logger in loggers:
        for existing in list(logger.handlers):
            if isinstance(existing, (ReleasingFileHandler, ReleasingRotatingFileHandler)):
                logger.removeHandler(existing)
                try:
                    existing.close()
                except Exception:
                    pass


def setup_ring_logger(logger_name: str = "loro-api", log_file: Path | None = None) -> RingBufferHandler:
    """Attach a ring buffer (and optional file handler) to the named logger."""
    target = logging.getLogger(logger_name)
    if log_file is not None:
        log_file = Path(os.path.abspath(log_file))  # a handler keeps an absolute path: compare like with like
    ring = RingBufferHandler(maxlen=250)
    fmt = LoroFormatter("%(asctime)s [%(levelname)s] %(message)s", privacy_mask=True)
    ring.setFormatter(fmt)

    for existing in list(target.handlers):
        if isinstance(existing, RingBufferHandler):
            target.removeHandler(existing)
    target.addHandler(ring)
    if log_file is not None:
        for existing in list(target.handlers):
            if isinstance(existing, ReleasingFileHandler) and Path(existing.baseFilename) != log_file:
                target.removeHandler(existing)  # a handler of another data folder from an earlier configuration
                existing.close()

    if log_file is not None and not any(
        isinstance(h, logging.FileHandler) and Path(getattr(h, "baseFilename", "")) == log_file
        for h in target.handlers
    ):
        try:
            fh = ReleasingFileHandler(log_file, encoding="utf-8", delay=True)  # not opened until the first record
            fh.setFormatter(fmt)
            target.addHandler(fh)
        except Exception:
            pass

    return ring


def _replace_filter(handler: logging.Handler, log_filter: PrivacyAndCategoryFilter) -> None:
    for existing in list(handler.filters):
        if isinstance(existing, PrivacyAndCategoryFilter):
            handler.removeFilter(existing)
    handler.addFilter(log_filter)


def apply_log_settings(
    log_file: Path,
    settings: LogSettings,
    ring: RingBufferHandler | None = None,
) -> None:
    """Apply level, category filters, privacy masking, and rotation parameters live."""
    level_val = getattr(logging, settings.level.upper(), logging.INFO)
    root = logging.getLogger()
    root.setLevel(level_val)
    for name in ("loro-api", "uvicorn", "uvicorn.error", "uvicorn.access", "loro.tray"):
        logging.getLogger(name).setLevel(level_val)

    fmt = LoroFormatter(LOG_FORMAT, privacy_mask=settings.privacy_mask)
    log_filter = PrivacyAndCategoryFilter(settings)

    # Close/remove the existing file handlers (this log file's, so size/backupCount take effect immediately, and any left by
    # another data folder: there is one log file per process).
    _drop_file_handlers(root, logging.getLogger("uvicorn"), logging.getLogger("loro-api"))

    try:
        handler = ReleasingRotatingFileHandler(
            log_file,
            maxBytes=max(1, settings.max_file_mb) * 1_000_000,
            backupCount=max(1, settings.backup_count),
            encoding="utf-8",
            delay=True,  # not opened until the first record: a quiet server holds no file
        )
        handler.setFormatter(fmt)
        _replace_filter(handler, log_filter)
        root.addHandler(handler)
    except OSError:
        handler = None

    for name in ("uvicorn",):
        server_logger = logging.getLogger(name)
        if handler is not None and handler not in server_logger.handlers:
            server_logger.addHandler(handler)

    if ring is not None:
        ring.setFormatter(fmt)
        _replace_filter(ring, log_filter)
        if ring not in root.handlers:
            lo_logger = logging.getLogger("loro-api")
            if ring in lo_logger.handlers:
                lo_logger.removeHandler(ring)
            root.addHandler(ring)


def attach_file_log(log_file: Path, ring: RingBufferHandler | None = None) -> None:
    """Persist every log record to a rotating file in the data dir using default settings."""
    apply_log_settings(log_file, LogSettings(), ring)


def _rotated_files(log_file: Path) -> list[Path]:
    parent = log_file.parent
    if not parent.is_dir():
        return []
    prefix = f"{log_file.name}."
    files = [p for p in parent.iterdir() if p.is_file() and p.name.startswith(prefix)]
    files.sort(key=lambda p: p.stat().st_mtime)
    return files


def prune_expired_logs(log_file: Path, retention_days: int) -> int:
    """Delete rotated log backups older than retention_days (0 disables day-based pruning)."""
    if retention_days <= 0:
        return 0
    cutoff = time.time() - retention_days * 86400
    removed = 0
    for path in _rotated_files(log_file):
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
                removed += 1
        except OSError:
            pass
    return removed


def clear_logs(log_file: Path, ring: RingBufferHandler | None = None) -> None:
    """Clear the in-memory ring buffer, truncate the active log file, and remove rotated backups."""
    if ring is not None:
        ring.lines.clear()
    for path in _rotated_files(log_file):
        try:
            path.unlink()
        except OSError:
            pass
    root = logging.getLogger()
    resolved_target = log_file.resolve()
    truncated = False
    for h in root.handlers:
        if isinstance(h, RotatingFileHandler) and Path(h.baseFilename).resolve() == resolved_target:
            h.acquire()
            try:
                if h.stream is not None:
                    h.stream.seek(0)
                    h.stream.truncate(0)
                    h.stream.flush()
                    truncated = True
            except OSError:
                pass
            finally:
                h.release()
    if not truncated and log_file.is_file():
        try:
            log_file.write_text("", encoding="utf-8")
        except OSError:
            pass


def read_log_stats(log_file: Path, ring: RingBufferHandler | None = None) -> dict[str, Any]:
    """Return disk size, rotated file count, and buffered line count."""
    files = ([log_file] if log_file.is_file() else []) + _rotated_files(log_file)
    total_bytes = 0
    for f in files:
        try:
            total_bytes += f.stat().st_size
        except OSError:
            pass
    return {
        "total_bytes": total_bytes,
        "file_count": len(files),
        "ring_count": len(ring.lines) if ring is not None else 0,
    }


def export_logs_text(log_file: Path, ring: RingBufferHandler | None = None) -> str:
    """Combine rotated backups + active log file (or ring buffer) as plain text for download."""
    parts: list[str] = []
    for f in [*_rotated_files(log_file), log_file]:
        if f.is_file():
            try:
                txt = f.read_text(encoding="utf-8", errors="replace")
                if txt:
                    parts.append(txt)
            except OSError:
                pass
    if parts:
        return "\n".join(parts)
    if ring is not None and ring.lines:
        return "\n".join(ring.lines) + "\n"
    return ""
