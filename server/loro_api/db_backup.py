"""Backups of the Loro databases: before migrating (CAL-07) and encrypted on a schedule (N6)."""

from __future__ import annotations

import logging
import os
import sqlite3
import tempfile
import threading
import time
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger("loro-api")

SCHEDULED_DIR = "db_backups/programadas"
_NONCE_BYTES = 12


def _has_user_tables(conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' LIMIT 1"
    ).fetchone()
    return row is not None


def _prune_old_backups(backup_dir: Path, db_name: str, keep: int) -> None:
    if keep <= 0 or not backup_dir.is_dir():
        return
    matches = sorted(
        (p for p in backup_dir.iterdir() if p.is_file() and p.name.startswith(f"{db_name}.v") and p.name.endswith(".sqlite3")),
        key=lambda p: (p.stat().st_mtime_ns, len(p.name), p.name),  # same tick: the suffixed name is the later one
        reverse=True,
    )
    for old in matches[keep:]:
        with suppress(OSError):
            old.unlink()


def backup_before_migration(
    conn: sqlite3.Connection,
    db_path: Path,
    *,
    current_version: int,
    target_version: int,
    keep: int = 5,
) -> Path | None:
    """Create a consistent SQLite backup before migrating an existing database to a newer schema.

    Skips brand-new empty databases (`current_version == 0` with no tables) and up-to-date ones.
    """
    if current_version >= target_version:
        return None
    if current_version == 0 and not _has_user_tables(conn):
        return None

    backup_dir = db_path.parent / "db_backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    with suppress(OSError):
        os.chmod(backup_dir, 0o700)

    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")
    dest = backup_dir / f"{db_path.name}.v{current_version}-to-v{target_version}.{stamp}.sqlite3"
    taken = 0
    while dest.exists():  # Windows' clock ticks every few milliseconds: two copies in one tick would overwrite each other
        taken += 1
        dest = backup_dir / f"{db_path.name}.v{current_version}-to-v{target_version}.{stamp}-{taken}.sqlite3"
    fd, tmp_name = tempfile.mkstemp(prefix=f".{db_path.name}.", suffix=".tmp", dir=backup_dir)
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with suppress(OSError):
            os.chmod(tmp_path, 0o600)
        src_conn = sqlite3.connect(f"{db_path.absolute().as_uri()}?mode=ro", uri=True)  # the path escaped: `?` or `#` in it
        dst_conn = sqlite3.connect(tmp_path)
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()
        os.replace(tmp_path, dest)
        with suppress(OSError):
            os.chmod(dest, 0o600)
    except Exception:
        with suppress(OSError):
            tmp_path.unlink()
        raise

    _prune_old_backups(backup_dir, db_path.name, keep)
    logger.info("Backup before migration: %s (v%s -> v%s)", dest, current_version, target_version)
    return dest


def _cipher(key: bytes) -> Any:
    # Imported on use: an installation without the library still starts, only the encrypted copies fail.
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    return AESGCM(key)


def _backup_key(data_dir: Path) -> bytes:
    """Own key, so that replacing the access key does not make older copies unreadable."""
    path = data_dir / "backup.key"
    if not path.is_file():
        # SVR-10: written complete under another name and then put in place: a death halfway leaves no empty key, and two
        # threads at the first use end with the same key (the second `link` finds it already there).
        temp = data_dir / f".backup.key.{os.getpid()}.{threading.get_ident()}"
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(os.urandom(32))
        try:
            os.link(temp, path)
        except FileExistsError:
            pass
        finally:
            temp.unlink(missing_ok=True)
    key = path.read_bytes()
    if len(key) != 32:
        raise ValueError(f"{path.name} is damaged (it has {len(key)} bytes, not 32): remove it only if no copy has to be read")
    return key


def decrypt_backup(enc_path: Path, data_dir: Path) -> bytes:
    """The original database; raises `cryptography.exceptions.InvalidTag` on a wrong key or a damaged file."""
    raw = enc_path.read_bytes()
    clear: bytes = _cipher(_backup_key(data_dir)).decrypt(raw[:_NONCE_BYTES], raw[_NONCE_BYTES:], None)
    return clear


def backup_all(data_dir: Path, *, keep: int = 7) -> list[Path]:
    """One encrypted copy of every database, keeping the last `keep` of each."""
    folder = data_dir / SCHEDULED_DIR
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    cipher = _cipher(_backup_key(data_dir))
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")
    made: list[Path] = []
    failed: list[str] = []
    for db_path in sorted(data_dir.glob("*.sqlite3")):
        dest = folder / f"{db_path.name}.{stamp}.enc"
        try:
            _seal_copy(db_path, folder, cipher, dest)
        except (sqlite3.Error, OSError):  # one damaged database must not leave the others without a copy
            logger.error("Could not back up %s", db_path.name, exc_info=True)
            failed.append(db_path.name)
            continue
        made.append(dest)
        for old in sorted(folder.glob(f"{db_path.name}.*.enc"), reverse=True)[keep:]:
            with suppress(OSError):
                old.unlink()
    if failed:
        logger.error("Backup incomplete, no copy of: %s", ", ".join(failed))
    return made


def _seal_copy(db_path: Path, folder: Path, cipher: Any, dest: Path) -> None:
    """Encrypts a consistent copy of the database into `dest`; the clear copy never outlives the call."""
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        plain = Path(tmp) / db_path.name
        source = sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True)
        target = sqlite3.connect(plain)
        try:
            source.backup(target)
        finally:
            target.close()
            source.close()
        nonce = os.urandom(_NONCE_BYTES)
        sealed = nonce + cipher.encrypt(nonce, plain.read_bytes(), None)
        partial = Path(tmp) / "sealed"
        partial.write_bytes(sealed)
        os.chmod(partial, 0o600)
        os.replace(partial, dest)


def backup_if_due(data_dir: Path, every_hours: int) -> list[Path]:
    """Scheduled run: 0 hours means off; otherwise copy once the newest copy is that old."""
    if every_hours <= 0:
        return []
    newest = max((p.stat().st_mtime for p in (data_dir / SCHEDULED_DIR).glob("*.enc")), default=0.0)
    if time.time() - newest < every_hours * 3600:
        return []
    made = backup_all(data_dir)
    if made:
        logger.info("Encrypted backup of %d databases", len(made))
    return made
