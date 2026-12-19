"""Filesystem operations shared by the Android and web workspace."""

from __future__ import annotations

import hashlib
import importlib
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from . import i18n
from .git_safe import hardened
from .protected_paths import is_protected

MAX_TEXT_BYTES = 2 * 1024 * 1024
MAX_UPLOAD_BYTES = 100 * 1024 * 1024  # one uploaded file
MAX_ARCHIVE_BYTES = 1024 * 1024 * 1024  # total of one downloaded archive
MAX_ARCHIVE_ENTRIES = 20_000


class WorkspaceConflict(ValueError):
    """The on-disk revision differs from the open editor buffer."""


class WorkspaceTooLarge(ValueError):
    """An upload or an archive goes over its size limit (HTTP 413)."""


def _in_git_folder(relative: Path) -> bool:
    # Case-insensitive file systems open `.GIT/hooks` as `.git/hooks`, and a hook runs commands.
    return any(part.casefold() == ".git" for part in relative.parts)


_GIT_SECRET_FILES = ("config", "credentials", "hooks")


def _is_git_secret(relative: Path) -> bool:
    """`.git/config` often holds `https://user:token@host/...` remotes; `.git/hooks` runs commands."""
    parts = [part.casefold() for part in relative.parts]
    return any(part == ".git" and nxt in _GIT_SECRET_FILES for part, nxt in zip(parts, parts[1:], strict=False))


_SECRET_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".jks", ".keystore")
_SECRET_NAMES = ("id_rsa", "id_ed25519", "id_ecdsa", "id_dsa", ".npmrc", ".netrc", ".pypirc")


def looks_secret(relative: Path | str) -> bool:
    """A file that usually holds credentials (`.env`, keys, certificates): a read-only device never gets it."""
    name = Path(relative).name.casefold()
    return name == ".env" or name.startswith(".env.") or name.endswith(_SECRET_SUFFIXES) or name in _SECRET_NAMES


def publish_new_file(temporary: Path, path: Path) -> None:
    """Give a finished temporary file its final name without ever overwriting an existing file."""
    temporary.chmod(0o644)  # temporary files are created private; a project file is a normal file
    try:
        os.link(temporary, path)
    except FileExistsError:
        raise
    except OSError:  # no hard links on this volume (exFAT, FAT, some network shares)
        with temporary.open("rb") as source, path.open("xb") as target:
            shutil.copyfileobj(source, target)


class WorkspaceForbidden(ValueError):
    """A credential or Loro's own data: never shown, read, written or archived, whoever asks."""


def workspace_path(root: Path, relative: str, *, write: bool = False, hide_secrets: bool = False) -> Path:
    part = Path(relative)
    if part.is_absolute() or part.anchor or ".." in part.parts:
        raise ValueError(i18n.t("The path is outside the project."))
    candidate = root / part
    resolved = candidate.resolve()
    if not resolved.is_relative_to(root):
        raise ValueError(i18n.t("The path is outside the project."))
    if is_protected(resolved) or _is_git_secret(resolved.relative_to(root)):
        raise WorkspaceForbidden(i18n.t("This path holds credentials or Loro internal data and cannot be used."))
    if hide_secrets and looks_secret(resolved):
        raise WorkspaceForbidden(i18n.t("This path holds credentials or Loro internal data and cannot be used."))
    if write and (candidate != resolved or _in_git_folder(part) or resolved == root):
        raise ValueError(i18n.t("This path cannot be changed from the explorer."))
    return resolved


def list_entries(
    root: Path,
    relative: str,
    query: str,
    show_hidden: bool,
    offset: int,
    limit: int,
    sort: str = "name",
) -> dict[str, Any]:
    folder = workspace_path(root, relative)
    if not folder.is_dir():
        raise FileNotFoundError("Folder not found.")
    entries: list[dict[str, Any]] = []
    for entry in folder.iterdir():
        if entry.is_symlink() or (not show_hidden and entry.name.startswith(".")) or is_protected(entry):
            continue
        if query and query.casefold() not in entry.name.casefold():
            continue
        try:
            info = entry.stat()
        except FileNotFoundError:
            continue
        directory = stat.S_ISDIR(info.st_mode)
        if directory or stat.S_ISREG(info.st_mode):
            entries.append(
                {
                    "name": entry.name,
                    "path": entry.relative_to(root).as_posix(),
                    "directory": directory,
                    "size": info.st_size if not directory else None,
                    "modified": int(info.st_mtime),
                }
            )
    # Folders first always; then by name, newest first or biggest first.
    entries.sort(key=lambda entry: entry["name"].casefold())
    if sort != "name":
        field = "modified" if sort == "date" else "size"
        entries.sort(key=lambda entry: entry[field] or 0, reverse=True)
    entries.sort(key=lambda entry: not entry["directory"])
    end = offset + limit
    path = folder.relative_to(root)
    return {
        "path": "" if path == Path(".") else path.as_posix(),
        "entries": entries[offset:end],
        "next_offset": end if end < len(entries) else None,
    }


def revision_of(path: Path) -> dict[str, Any]:
    """What an open editor compares to notice that the file changed on disk (COD-12)."""
    if not path.is_file():
        return {"missing": True, "revision": ""}
    return {"missing": False, "revision": hashlib.sha256(_read_text(path)).hexdigest()}


def git_marks(root: Path) -> dict[str, str]:
    """«new» or «modified» for each changed file of the project, and for the folders holding one (COD-13)."""
    prefix = _git_lines_raw(root, "rev-parse", "--show-prefix")
    status = _git_lines_raw(root, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--", ".")
    if prefix is None or status is None:
        return {}
    prefix = prefix.strip()
    marks: dict[str, str] = {}
    rows = iter(status.split("\0"))
    for row in rows:
        if len(row) < 4:
            continue
        code, path = row[:2], row[3:]
        if code[0] in "RC":
            next(rows, None)  # a rename also names where it came from
        if not path.startswith(prefix):
            continue
        parts = path[len(prefix):].rstrip("/").split("/")
        mark = "new" if code in ("??", "A ") else "modified"
        marks["/".join(parts)] = mark
        for size in range(1, len(parts)):
            marks.setdefault("/".join(parts[:size]), "modified")
    return marks


def open_on_computer(path: Path, how: str) -> None:
    """Shows a file in the file manager or opens it as text. It never runs it: opening a script or an app
    the normal way would let a remote client execute code."""
    if sys.platform == "darwin":
        command = ["open", "-R" if how == "reveal" else "-t", str(path)]
    elif os.name == "nt":
        command = ["explorer", f"/select,{path}"] if how == "reveal" else ["notepad", str(path)]
    else:
        raise ValueError(i18n.t("Opening files on the computer is not available on this system."))
    if how != "reveal" and not path.is_file():
        raise FileNotFoundError("File not found.")
    subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


SEARCH_LIMIT = 100
SEARCH_MAX_FILES = 20_000
SEARCH_MAX_FILE_BYTES = 1024 * 1024
SEARCH_SECONDS = 15
_SKIPPED_FOLDERS = {".git", "node_modules", "build", "dist", "__pycache__", ".gradle", ".venv", "venv"}


def _git_lines_raw(root: Path, *args: str) -> str | None:
    try:
        result = subprocess.run(["git", "-C", str(root), *hardened(root, args)],
                                capture_output=True, timeout=SEARCH_SECONDS)
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.decode("utf-8", errors="replace") if result.returncode == 0 else None


def _git_lines(root: Path, *args: str, split: str = "\n") -> list[str] | None:
    """Output of a read-only Git command in the project, or None when it is not a repository."""
    try:
        done = subprocess.run(["git", "-C", str(root), *hardened(root, args)],
                              capture_output=True, timeout=SEARCH_SECONDS)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode not in (0, 1):  # 1: git grep found nothing
        return None
    return [part for part in done.stdout.decode("utf-8", errors="replace").split(split) if part]


def _project_files(root: Path) -> list[str]:
    listed = _git_lines(root, "-c", "core.quotepath=false", "ls-files", "-z", "--cached", "--others", "--exclude-standard", split="\0")
    if listed is not None:
        return listed[:SEARCH_MAX_FILES]
    found: list[str] = []
    for folder, subfolders, files in os.walk(root):
        subfolders[:] = [d for d in subfolders if d not in _SKIPPED_FOLDERS and not d.startswith(".")]
        found += [(Path(folder) / name).relative_to(root).as_posix() for name in files]
        if len(found) >= SEARCH_MAX_FILES:
            break
    return found[:SEARCH_MAX_FILES]


def _visible(root: Path, relative: str) -> bool:
    path = root / relative
    return not path.is_symlink() and path.is_file() and path.resolve().is_relative_to(root) and not is_protected(path)


def search(root: Path, query: str, in_text: bool, *, hide_secrets: bool = False) -> dict[str, Any]:
    """Files of the whole project whose name, or whose lines, hold `query` (COD-04)."""
    needle = query.strip()
    if len(needle) < 2:
        return {"matches": [], "truncated": False}
    matches: list[dict[str, Any]] = []
    if not in_text:
        for name in _project_files(root):
            if needle.casefold() in name.casefold() and _visible(root, name):
                matches.append({"path": name, "line": 0, "text": ""})
                if len(matches) > SEARCH_LIMIT:
                    break
    else:
        found = _git_lines(root, "grep", "--line-number", "-I", "--ignore-case", "--fixed-strings", "--untracked",
                           "--max-count=20", "-z", "-e", needle, "--")
        if found is not None:
            for row in found:
                name, _, rest = row.partition("\0")
                number, _, line = rest.partition("\0")
                if number.isdigit() and _visible(root, name) and not (hide_secrets and looks_secret(name)):
                    matches.append({"path": name, "line": int(number), "text": line.strip()[:200]})
                    if len(matches) > SEARCH_LIMIT:
                        break
        else:
            lowered = needle.casefold()
            for name in _project_files(root):
                if not _visible(root, name) or (hide_secrets and looks_secret(name)) or (root / name).stat().st_size > SEARCH_MAX_FILE_BYTES:
                    continue
                data = (root / name).read_bytes()
                if b"\0" in data:
                    continue
                for position, line in enumerate(data.decode("utf-8", errors="replace").splitlines(), 1):
                    if lowered in line.casefold():
                        matches.append({"path": name, "line": position, "text": line.strip()[:200]})
                        if len(matches) > SEARCH_LIMIT:
                            break
                if len(matches) > SEARCH_LIMIT:
                    break
    return {"matches": matches[:SEARCH_LIMIT], "truncated": len(matches) > SEARCH_LIMIT}


def create_folder(parent: Path, name: str, git_init: bool) -> str:
    """A new folder for a project, optionally a Git repository."""
    clean = name.strip()
    if not clean or clean.startswith(".") or "/" in clean or "\\" in clean or len(clean) > 80:
        raise ValueError(i18n.t("That is not a valid folder name."))
    parent = parent.expanduser().resolve()
    if not parent.is_dir() or parent == Path(parent.anchor) or is_protected(parent):
        raise ValueError(i18n.t("A folder cannot be created there."))
    target = parent / clean
    target.mkdir()
    if git_init:
        try:
            subprocess.run(["git", "-c", f"core.hooksPath={os.devnull}", "init", "--quiet", str(target)],
                           check=True, capture_output=True, timeout=SEARCH_SECONDS)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError(i18n.t("The folder was created, but Git could not be started in it.")) from exc
    return str(target)


def _read_text(path: Path) -> bytes:
    if not path.is_file():
        raise FileNotFoundError("File not found.")
    with path.open("rb") as source:
        data = source.read(MAX_TEXT_BYTES + 1)
    if len(data) > MAX_TEXT_BYTES or b"\0" in data:
        raise ValueError(i18n.t("Binary file or too big for the editor. You can download it."))
    return data


def read_text(path: Path) -> dict[str, str]:
    data = _read_text(path)
    try:
        content = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(
            i18n.t("The file uses an encoding other than UTF-8. You can download it.")
        ) from exc
    return {"content": content, "revision": hashlib.sha256(data).hexdigest()}


def save_text(path: Path, content: str, revision: str) -> dict[str, str]:
    data = content.encode()
    if len(data) > MAX_TEXT_BYTES or b"\0" in data:
        raise ValueError(i18n.t("The content is over the editor limit or holds binary data."))
    if hashlib.sha256(_read_text(path)).hexdigest() != revision:
        raise WorkspaceConflict(
            i18n.t("The file changed on the server. Copy your draft before reloading.")
        )
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
        temporary = Path(output.name)
        try:
            output.write(data)
            output.close()
            temporary.chmod(stat.S_IMODE(path.stat().st_mode))
            if hashlib.sha256(_read_text(path)).hexdigest() != revision:
                raise WorkspaceConflict(
                    i18n.t("The file changed on the server. Reload before saving.")
                )
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
    return {"revision": hashlib.sha256(data).hexdigest()}


def make_archive(root: Path, paths: list[str], output: Path, *, hide_secrets: bool = False,
                 max_bytes: int = MAX_ARCHIVE_BYTES, max_entries: int = MAX_ARCHIVE_ENTRIES) -> None:
    seen: set[str] = set()
    total = 0
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for relative in paths:
            source = workspace_path(root, relative, hide_secrets=hide_secrets)
            if not source.exists():
                raise FileNotFoundError(i18n.t("A selected file no longer exists."))
            if source == root:
                raise ValueError(i18n.t("Select the files or folders you want to download."))
            entries = source.rglob("*") if source.is_dir() else (source,)
            if source.is_dir():
                archive.write(source, source.relative_to(root).as_posix())
            for entry in entries:
                name = entry.relative_to(root).as_posix()
                if name in seen or entry.is_symlink() or _in_git_folder(entry.relative_to(root)):
                    continue
                if is_protected(entry) or (hide_secrets and looks_secret(entry)):  # a folder archived as a whole must not carry ~/.ssh along
                    continue
                if entry.resolve().is_relative_to(root) and (entry.is_file() or entry.is_dir()):
                    total += entry.stat().st_size if entry.is_file() else 0
                    if total > max_bytes or len(seen) >= max_entries:
                        raise WorkspaceTooLarge(i18n.t("The selection is too big to download at once."))
                    archive.write(entry, name)
                    seen.add(name)


def free_name(path: Path, label: str = "") -> Path:
    """The first name like `path` that is not taken: «a (2).txt», or «a copy.txt», «a copy 2.txt»."""
    suffix = "" if path.is_dir() else path.suffix
    stem = path.name[: len(path.name) - len(suffix)]
    number = 1 if label else 2
    while True:
        extra = f" {label}{f' {number}' if number > 1 else ''}" if label else f" ({number})"
        candidate = path.with_name(f"{stem}{extra}{suffix}")
        if not candidate.exists() and not candidate.is_symlink():
            return candidate
        number += 1


def _holds_protected(folder: Path) -> bool:
    return any(is_protected(entry) for entry in folder.rglob("*"))


def duplicate(path: Path, *, max_bytes: int = MAX_ARCHIVE_BYTES, max_entries: int = MAX_ARCHIVE_ENTRIES) -> str:
    """A copy next to the original; links are copied as links, never what they point to."""
    if not path.exists():
        raise FileNotFoundError("File not found.")
    inside = list(path.rglob("*")) if path.is_dir() else []
    size = sum(e.stat().st_size for e in inside or [path] if e.is_file() and not e.is_symlink())
    if size > max_bytes or len(inside) > max_entries:
        raise WorkspaceTooLarge(i18n.t("That is too big to duplicate."))
    if any(is_protected(entry) for entry in inside):
        raise WorkspaceForbidden(i18n.t("This path holds credentials or Loro internal data and cannot be used."))
    target = free_name(path, i18n.t("copy"))
    if path.is_dir():
        shutil.copytree(path, target, symlinks=True)
    else:
        shutil.copy2(path, target)
    return target.name


def move_to_trash(path: Path) -> bool:
    """To the macOS Trash, from where it can be put back. False where there is no such thing."""
    if sys.platform != "darwin":
        return False
    try:
        foundation = importlib.import_module("Foundation")
    except ImportError:
        return False
    url = foundation.NSURL.fileURLWithPath_(str(path))
    done = foundation.NSFileManager.defaultManager().trashItemAtURL_resultingItemURL_error_(url, None, None)
    return bool(done[0] if isinstance(done, tuple) else done)


def delete(path: Path) -> bool:
    """Deleted things go to the Trash. Without one, only files and empty folders are removed, for good.

    True when it went to the Trash; False when it was removed for good (FSG-19: the client can say so).
    """
    if not path.exists():
        raise FileNotFoundError("File not found.")
    if path.is_dir() and _holds_protected(path):
        raise WorkspaceForbidden(i18n.t("This path holds credentials or Loro internal data and cannot be used."))
    if move_to_trash(path):
        return True
    if path.is_dir():
        if any(path.iterdir()):
            raise ValueError(i18n.t("There is no Trash here: only empty folders can be deleted."))
        path.rmdir()
    else:
        path.unlink()
    return False


def upload_file(path: Path, source: Any, *, max_bytes: int = MAX_UPLOAD_BYTES, replace: bool = False) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
        temporary = Path(output.name)
        try:
            written = 0
            while chunk := source.read(1024 * 1024):
                written += len(chunk)
                if written > max_bytes:
                    raise WorkspaceTooLarge(i18n.t("The file is over the {} MB limit.", max_bytes // (1024 * 1024)))
                output.write(chunk)
            output.close()
            if replace and path.is_file():
                temporary.chmod(path.stat().st_mode & 0o777)
                os.replace(temporary, path)
            else:
                publish_new_file(temporary, path)
        finally:
            output.close()  # Windows cannot delete a file that is still open
            temporary.unlink(missing_ok=True)
