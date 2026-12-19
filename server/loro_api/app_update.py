"""Update of the packaged app (`Loro.app`, `Loro.exe`, `loro-api`): the same code on macOS, Windows and Linux.

Installations made with the installer update with `pip` (`updates.run_server_update`). The packaged app has no `pip`:
the release of GitHub carries one zip per system (`Loro-<version>-<os>-<arch>.zip`, built by
`.github/workflows/release.yml` with `scripts/package_release.py`) and a `.sha256` next to it. The steps:

1. download both, check the sum (nothing is touched if it does not match);
2. unpack next to the data folder;
3. swap the program for the new one by *renaming*: all three systems let a running program be renamed, so there is
   no helper script and a failure puts the old one back;
4. start the new program once this one has ended (a supervisor does it if there is one) and leave.
"""

from __future__ import annotations

import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import urllib.request
import zipfile
from collections.abc import Callable
from pathlib import Path

from . import i18n

MAX_DOWNLOAD_BYTES = 600 * 1024 * 1024
PREVIOUS_SUFFIX = ".previous"  # the old program, kept until the new one has started
_GITHUB = re.compile(r"^(?:https://github\.com/|git@github\.com:)([\w.\-]+)/([\w.\-]+?)(?:\.git)?/?$")
_OS = {"Darwin": "macos", "Windows": "windows", "Linux": "linux"}
_ARCH = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "x64", "amd64": "x64"}

Fetch = Callable[[str, Path], str]  # (url, destination) -> sha256 of what was written


class UpdateError(RuntimeError):
    """Something went wrong before or while putting the new program in place. The message is for the owner."""


def asset_name(version: str, system: str | None = None, machine: str | None = None) -> str:
    """`Loro-0.8.3-macos-arm64.zip`, or "" when there is no build for this system."""
    os_name = _OS.get(system or platform.system())
    arch = _ARCH.get((machine or platform.machine()).lower())
    return f"Loro-{version}-{os_name}-{arch}.zip" if os_name and arch else ""


def asset_url(repository: str, tag: str, name: str) -> str:
    """The address of a file of a GitHub release, or "" for any other host: only GitHub is downloaded from by itself."""
    found = _GITHUB.match(repository or "")
    if not found or not re.fullmatch(r"[\w.\-]+", tag or "") or not re.fullmatch(r"[\w.\-]+", name or ""):
        return ""
    return f"https://github.com/{found.group(1)}/{found.group(2)}/releases/download/{tag}/{name}"


def is_packaged() -> bool:
    return bool(getattr(sys, "frozen", False))


def packaged_target(system: str | None = None, executable: str | None = None) -> Path | None:
    """What gets replaced: the `.app` folder on macOS, the executable file on the others."""
    exe = Path(executable or sys.executable)
    if (system or platform.system()) == "Darwin":
        return next((parent for parent in exe.parents if parent.suffix == ".app"), None)
    return exe


def can_update_packaged() -> bool:
    """A packaged app that may rewrite its own place and for which the release has a build."""
    target = packaged_target()
    return bool(is_packaged() and target is not None and asset_name("0") and os.access(target.parent, os.W_OK))


def parse_checksum(text: str, name: str = "") -> str:
    """The sum of a `.sha256` file (`<sum>  <file>` or only `<sum>`); "" when it does not look like one."""
    for line in text.splitlines():
        parts = line.split()
        if parts and re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]) and (len(parts) == 1 or not name or parts[-1].lstrip("*") == name):
            return parts[0].lower()
    return ""


def download(url: str, destination: Path, timeout: int = 60) -> str:
    """Write `url` to `destination` and return its sha256. Refuses what is too big."""
    digest, size = hashlib.sha256(), 0
    request = urllib.request.Request(url, headers={"User-Agent": "Loro-updater"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply, destination.open("wb") as out:  # noqa: S310 - https only, checked by asset_url
            while chunk := reply.read(1 << 20):
                size += len(chunk)
                if size > MAX_DOWNLOAD_BYTES:
                    raise UpdateError(i18n.t("The update is too big."))
                digest.update(chunk)
                out.write(chunk)
    except OSError as exc:
        raise UpdateError(i18n.t("Could not download the update: {}", exc)) from exc
    return digest.hexdigest()


def extract(archive: Path, destination: Path, system: str | None = None) -> Path:
    """Unpack the zip and return the new program inside it (the `.app` folder or the executable)."""
    system = system or platform.system()
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True)
    root = destination.resolve()
    try:
        if system == "Darwin":  # `ditto` keeps the links and the signature a bundle needs
            done = subprocess.run(["/usr/bin/ditto", "-x", "-k", str(archive), str(destination)], capture_output=True, text=True, timeout=300)
            if done.returncode != 0:
                raise UpdateError(i18n.t("Could not unpack the update: {}", done.stderr.strip()[:200]))
        else:
            with zipfile.ZipFile(archive) as bundle:
                for info in bundle.infolist():
                    placed = (destination / info.filename).resolve()
                    if root != placed and root not in placed.parents:
                        raise UpdateError(i18n.t("The update has a file outside its folder; nothing was changed."))
                    bundle.extract(info, destination)
                    mode = (info.external_attr >> 16) & 0o777
                    if mode and not info.is_dir():
                        placed.chmod(mode)
    except (zipfile.BadZipFile, OSError) as exc:
        raise UpdateError(i18n.t("Could not unpack the update: {}", exc)) from exc
    items = list(destination.iterdir())
    wanted = next((p for p in items if p.suffix == ".app"), None) if system == "Darwin" else (items[0] if len(items) == 1 and items[0].is_file() else None)
    if wanted is None:
        raise UpdateError(i18n.t("The update does not contain the program for this computer."))
    return wanted


def swap(new: Path, target: Path) -> Path:
    """Put `new` where `target` is, keeping the old one as `<target>.previous`; undo everything if it fails."""
    backup = target.with_name(target.name + PREVIOUS_SUFFIX)
    _remove(backup)
    try:
        target.rename(backup)
    except OSError as exc:
        raise UpdateError(i18n.t("The update could not be put in place: {}", exc)) from exc
    try:
        shutil.move(str(new), str(target))
    except (OSError, shutil.Error) as exc:
        _remove(target)
        backup.rename(target)  # the old program comes back
        raise UpdateError(i18n.t("The update could not be put in place: {}", exc)) from exc
    return backup


def _remove(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path, ignore_errors=True)
    elif path.exists() or path.is_symlink():
        try:
            path.unlink()
        except OSError:
            pass


def cleanup_previous() -> None:
    """At start: the old program kept by the last update is no longer needed (on Windows it was locked until then)."""
    target = packaged_target()
    if is_packaged() and target is not None:
        _remove(target.with_name(target.name + PREVIOUS_SUFFIX))


def schedule_cleanup_previous(delay: float = 120.0) -> None:
    """The old program is only deleted once the new one has been running a while: if it dies at start, it is still there."""
    if is_packaged():
        timer = threading.Timer(delay, cleanup_previous)
        timer.daemon = True
        timer.start()


def stage_and_swap(repository: str, tag: str, version: str, work_dir: Path, *, fetch: Fetch = download) -> Path:
    """Download, check, unpack and swap. Returns the program that must be started now. Raises `UpdateError`."""
    target = packaged_target()
    name = asset_name(version)
    if target is None or not name:
        raise UpdateError(i18n.t("This release has no build for this computer ({}).", f"{platform.system()} {platform.machine()}"))
    if not os.access(target.parent, os.W_OK):
        raise UpdateError(i18n.t("Loro cannot write in its own folder ({}); update it by hand.", target.parent))
    archive_url, sum_url = asset_url(repository, tag, name), asset_url(repository, tag, name + ".sha256")
    if not archive_url:
        raise UpdateError(i18n.t("Only GitHub is downloaded from by itself."))
    work = work_dir / version
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    try:
        sum_file = work / (name + ".sha256")
        fetch(sum_url, sum_file)
        expected = parse_checksum(sum_file.read_text(encoding="utf-8", errors="replace"), name)
        if not expected:
            raise UpdateError(i18n.t("The release has no valid checksum for this build."))
        archive = work / name
        if fetch(archive_url, archive) != expected:
            raise UpdateError(i18n.t("The downloaded update does not match its checksum; nothing was changed."))
        new = extract(archive, work / "new")
        swap(new, target)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return target


def start_command(target: Path, system: str | None = None, args: list[str] | None = None) -> list[str]:
    """What starts the program once this process has ended: a small waiter, because two Loros cannot share a port.

    The program starts with the arguments this one had (`--data-dir`, a port...), so it comes back as the same server."""
    system, pid = system or platform.system(), os.getpid()
    args = list(sys.argv[1:] if args is None else args)
    if system == "Windows":
        quote = lambda text: "'" + text.replace("'", "''") + "'"  # noqa: E731 - an apostrophe cannot break out of the quotes
        listed = f" -ArgumentList @({','.join(quote(a) for a in args)})" if args else ""
        script = f"Wait-Process -Id {pid} -ErrorAction SilentlyContinue; Start-Process -FilePath {quote(str(target))}{listed}"
        return ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", script]
    start = 'open "$t" --args "$@"' if system == "Darwin" else 'nohup "$t" "$@" >/dev/null 2>&1 &'
    wait = f"while kill -0 {pid} 2>/dev/null; do sleep 0.3; done; sleep 0.5; t=$1; shift; {start}"
    return ["/bin/sh", "-c", wait, "loro-update", str(target), *args]


def clean_environment() -> dict[str, str]:
    """The environment for the new program. A PyInstaller app leaves variables that tell a child it belongs to this very
    process (its unpacked folder, already deleted by the swap): without this the new one would try to reuse them."""
    return {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}


def relaunch_and_exit(target: Path) -> None:
    """End this process; the new program starts (by the supervisor if there is one, else by the waiter)."""
    from .self_restart import RESTART_EXIT_CODE, supervised

    if supervised():
        os._exit(RESTART_EXIT_CODE)
        return  # never reached; keeps a test that replaces `_exit` from starting a waiter
    kwargs: dict[str, object] = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if sys.platform == "win32":
        kwargs["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000  # detached, new group, no window
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen(start_command(target), env=clean_environment(), **kwargs)  # type: ignore[call-overload]
    os._exit(0)
