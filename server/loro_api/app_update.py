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
import logging
import os
import platform
import re
import shlex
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
logger = logging.getLogger("loro-api")

PREVIOUS_SUFFIX = ".previous"  # the old program, kept until the new one has started
PENDING_SUFFIX = ".pending"  # there while the new program has not said it started: the waiter puts the old one back
ROLLBACK_SECONDS = 90  # how long the new program has to start before the old one comes back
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
    if os_name == "windows":
        arch = arch and "x64"  # the only build for Windows: the ARM ones run it too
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
            done = subprocess.run(["/usr/bin/ditto", "-x", "-k", str(archive), str(destination)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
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
    # Beside the target first: from another disk this is a long copy, and cut halfway it must leave the old program whole.
    beside = target.with_name(target.name + ".new")
    _remove(beside)
    try:
        shutil.move(str(new), str(beside))
    except (OSError, shutil.Error) as exc:
        _remove(beside)
        raise UpdateError(i18n.t("The update could not be put in place: {}", exc)) from exc
    _remove(backup)
    try:
        target.rename(backup)
    except OSError as exc:
        _remove(beside)
        raise UpdateError(i18n.t("The update could not be put in place: {}", exc)) from exc
    try:
        beside.rename(target)
    except OSError as exc:
        backup.rename(target)  # the old program comes back
        _remove(beside)
        raise UpdateError(i18n.t("The update could not be put in place: {}", exc)) from exc
    return backup


def undo_swap(target: Path) -> None:
    """The new program could not be started: the old one, still running, goes back to its place."""
    backup, failed = target.with_name(target.name + PREVIOUS_SUFFIX), target.with_name(target.name + ".failed")
    if not backup.exists():
        return
    try:
        _remove(failed)
        target.rename(failed)
        backup.rename(target)
        pending_marker(target).unlink(missing_ok=True)
        _remove(failed)
    except OSError:
        logger.warning("The previous program could not be put back", exc_info=True)


def _remove(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path, ignore_errors=True)
    elif path.exists() or path.is_symlink():
        try:
            path.unlink()
        except OSError:
            pass


def pending_marker(target: Path) -> Path:
    return target.with_name(target.name + PENDING_SUFFIX)


def cleanup_previous() -> None:
    """At start: the old program kept by the last update is no longer needed (on Windows it was locked until then).
    Not while the new one has yet to say it started: the waiter may still need to put the old one back."""
    target = packaged_target()
    if is_packaged() and target is not None and not pending_marker(target).exists():
        _remove(target.with_name(target.name + PREVIOUS_SUFFIX))


ATTEMPT_FILE, FAILED_FILE = "update-attempt.json", "update-failed.json"


def _updates_file(data_dir: Path, name: str) -> Path:
    return data_dir / "updates" / name


def record_attempt(data_dir: Path, version: str) -> None:
    """The version an update is about to start: if the next start is another one, it was rolled back."""
    import json

    folder = data_dir / "updates"
    folder.mkdir(parents=True, exist_ok=True)
    _remove(folder / FAILED_FILE)
    (folder / ATTEMPT_FILE).write_text(json.dumps({"version": version}), encoding="utf-8")


def settle_attempt(data_dir: Path, running: str) -> str:
    """At start: the version of an update that was rolled back (the one running is another), else ''. It is
    remembered, so the daily automatic update does not install the same failing version every 6 hours (REV10-B12)."""
    import json

    attempt = _updates_file(data_dir, ATTEMPT_FILE)
    try:
        tried = str(json.loads(attempt.read_text(encoding="utf-8")).get("version") or "")
    except (OSError, ValueError, AttributeError):
        return ""
    if not tried or tried == running:
        _remove(attempt)
        return ""
    try:
        os.replace(attempt, _updates_file(data_dir, FAILED_FILE))
    except OSError:
        return ""
    return tried


def failed_update(data_dir: Path) -> str:
    """The version whose update was rolled back and not tried by hand since, or ''."""
    import json

    try:
        return str(json.loads(_updates_file(data_dir, FAILED_FILE).read_text(encoding="utf-8")).get("version") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def answers_as_loro(port: int) -> bool:
    """True when what listens on this port is a Loro (`/health` says so): plain or with the native certificate."""
    import json
    import ssl
    import urllib.request

    for scheme in ("http", "https"):
        context = ssl._create_unverified_context() if scheme == "https" else None  # noqa: S323 - our own loopback
        try:
            with urllib.request.urlopen(f"{scheme}://127.0.0.1:{port}/health", timeout=2, context=context) as response:  # noqa: S310
                return bool(json.loads(response.read().decode()).get("service") == "loro-api")
        except (OSError, ValueError):
            continue
    return False


def confirm_started() -> None:
    """The server is up: the update worked, the waiter stops watching and the old program can go."""
    target = packaged_target()
    if is_packaged() and target is not None:
        _remove(pending_marker(target))


def schedule_cleanup_previous(delay: float = 120.0) -> None:
    """The old program is only deleted once the new one has been running a while: if it dies at start, it is still there."""
    if is_packaged():
        timer = threading.Timer(delay, cleanup_previous)
        timer.daemon = True
        timer.start()


def stage_and_swap(repository: str, tag: str, version: str, work_dir: Path, *, fetch: Fetch = download,
                   before_swap: Callable[[], object] | None = None) -> Path:
    """Download, check, unpack and swap. Returns the program that must be started now. Raises `UpdateError`.
    `before_swap` runs when all is ready and nothing has changed yet: if it raises, there is no update."""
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
        if before_swap is not None:
            before_swap()
        swap(new, target)
        try:
            pending_marker(target).write_text(version, encoding="utf-8")
        except OSError:
            logger.warning("Could not leave the update marker: a new program that fails will not be undone by itself")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return target


SNAPSHOT_DIR = "pre-update"


def snapshot_databases(data_dir: Path) -> Path | None:
    """A consistent copy of every database before the new program runs. The new program migrates them on start and
    the old one refuses a schema newer than its own, so a rollback must put them back too (REV10-M4).

    All of them or none: a rollback puts back whatever is there, so half a copy (a full disk) would replace a good
    database (review 0.9.0). When one cannot be copied there is no update: `UpdateError`."""
    import sqlite3

    target = data_dir / "updates" / SNAPSHOT_DIR
    shutil.rmtree(target, ignore_errors=True)
    copied = 0
    for source in sorted(data_dir.glob("*.sqlite3")):
        partial = target / f"{source.name}.part"  # the rollback only looks at `*.sqlite3`
        try:
            target.mkdir(parents=True, exist_ok=True)
            origin = sqlite3.connect(f"{source.absolute().as_uri()}?mode=ro", uri=True)
            try:
                destination = sqlite3.connect(partial)
                try:
                    origin.backup(destination)
                    if destination.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                        raise sqlite3.DatabaseError(source.name)
                finally:
                    destination.close()
            finally:
                origin.close()
            partial.replace(target / source.name)
            copied += 1
        except (sqlite3.Error, OSError) as exc:
            logger.warning("Could not keep a copy of %s before updating", source.name, exc_info=True)
            shutil.rmtree(target, ignore_errors=True)
            raise UpdateError(i18n.t("Not updated: {} could not be copied first, and without that copy there is no way back. "
                                     "Check the free disk space.", source.name)) from exc
    return target if copied else None


def start_command(target: Path, system: str | None = None, args: list[str] | None = None, *, start: bool = True,
                  wait_seconds: int = ROLLBACK_SECONDS, restore: tuple[Path, Path] | None = None) -> list[str]:
    """The waiter that runs once this process has ended: two Loros cannot share a port.

    It starts the new program with the arguments this one had (`--data-dir`, a port...), so it comes back as the same
    server; with `start=False` a supervisor starts it instead. Then it watches: if within `wait_seconds` the new program
    has not said it started (it removes the `.pending` marker), it is stopped, the old program is put back in its place
    and started again (or left for the supervisor's next attempt). With `restore` (copy folder, data folder) the
    databases are put back too, since the new program may have migrated them."""
    system, pid = system or platform.system(), os.getpid()
    args = list(sys.argv[1:] if args is None else args)
    if system == "Windows":
        # PowerShell also closes a string at the typographic single quotes (‘ ’ ‚ ‛), common in a user's folder name.
        quote = lambda text: "'" + re.sub("(['\u2018\u2019\u201a\u201b])", r"\1\1", text) + "'"  # noqa: E731
        # One string: Windows PowerShell does not quote the elements of an array, so a path with spaces came as two
        # arguments (REV10-M13). The command line is built with the rules every Windows program parses.
        listed = f" -ArgumentList {quote(subprocess.list2cmdline(args))}" if args else ""
        launch = f"Start-Process -FilePath $t{listed}; "
        script = (
            f"Wait-Process -Id {pid} -ErrorAction SilentlyContinue; $t = {quote(str(target))}; $p = $t + '{PENDING_SUFFIX}'; "
            + (launch if start else "")
            + f"for ($i = 0; $i -lt {wait_seconds} -and (Test-Path -LiteralPath $p); $i++) {{ Start-Sleep -Seconds 1 }}; "
            "if (Test-Path -LiteralPath $p) { "
            "Get-Process | Where-Object { $_.Path -eq $t } | Stop-Process -Force -ErrorAction SilentlyContinue; "
            "Start-Sleep -Seconds 1; Remove-Item -LiteralPath ($t + '.failed') -Force -ErrorAction SilentlyContinue; "
            f"Move-Item -LiteralPath $t -Destination ($t + '.failed') -Force; "
            f"Move-Item -LiteralPath ($t + '{PREVIOUS_SUFFIX}') -Destination $t -Force; "
            + (f"$s = {quote(str(restore[0]))}; $d = {quote(str(restore[1]))}; "
               "Get-ChildItem -LiteralPath $s -Filter *.sqlite3 -ErrorAction SilentlyContinue | ForEach-Object { "
               "$o = Join-Path $d $_.Name; Remove-Item -LiteralPath ($o + '-wal'),($o + '-shm') -Force -ErrorAction SilentlyContinue; "
               "Copy-Item -LiteralPath $_.FullName -Destination $o -Force }; " if restore else "")
            +
            "Remove-Item -LiteralPath $p -Force -ErrorAction SilentlyContinue; "
            "Remove-Item -LiteralPath ($t + '.failed') -Force -ErrorAction SilentlyContinue; "
            + (launch if start else "") + "}"
        )
        return ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", script]
    if system == "Darwin":
        launch, stop = 'open "$t" --args "$@"', 'pkill -f "$t/Contents/MacOS/"'
    else:
        launch, stop = 'nohup "$t" "$@" >/dev/null 2>&1 &', 'pkill -f "^$t( |\\$)"'  # this very program, not any of that name
    script = "\n".join([
        f"while kill -0 {pid} 2>/dev/null; do sleep 0.3; done; sleep 0.5",
        f't=$1; shift; p="$t{PENDING_SUFFIX}"',
        launch if start else "true",
        f'i=0; while [ -e "$p" ] && [ $i -lt {wait_seconds} ]; do sleep 1; i=$((i+1)); done',
        '[ -e "$p" ] || exit 0',
        f'{stop} 2>/dev/null; sleep 1; rm -rf "$t.failed"',
        f'mv "$t" "$t.failed" && mv "$t{PREVIOUS_SUFFIX}" "$t" && rm -f "$p" && rm -rf "$t.failed" || exit 1',
        *([f'snap={shlex.quote(str(restore[0]))}; data={shlex.quote(str(restore[1]))}',
           'for f in "$snap"/*.sqlite3; do [ -e "$f" ] || continue; b=$(basename "$f"); '
           'rm -f "$data/$b-wal" "$data/$b-shm"; cp -f "$f" "$data/$b"; done'] if restore else []),
        launch if start else "true",
    ])
    return ["/bin/sh", "-c", script, "loro-update", str(target), *args]


def clean_environment() -> dict[str, str]:
    """The environment for the new program. A PyInstaller app leaves variables that tell a child it belongs to this very
    process (its unpacked folder, already deleted by the swap): without this the new one would try to reuse them."""
    return {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}


def _watch_outside_the_service(command: list[str]) -> bool:
    """Under a systemd user service the whole control group dies when the service exits (75), the waiter included, and
    nothing would put the old program back (REV10-M5). A transient unit of its own survives it. True when it started."""
    if not sys.platform.startswith("linux") or not os.environ.get("INVOCATION_ID"):
        return False
    tool = shutil.which("systemd-run")
    if tool is None:
        return False
    try:
        done = subprocess.run(
            [tool, "--user", "--collect", "--quiet", f"--unit=loro-update-{os.getpid()}", *command],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def relaunch_and_exit(target: Path, data_dir: Path | None = None) -> None:
    """End this process; the new program starts (by the supervisor if there is one, else by the waiter)."""
    from .self_restart import RESTART_EXIT_CODE, supervised

    kwargs: dict[str, object] = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if sys.platform == "win32":
        kwargs["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000  # detached, new group, no window
    else:
        kwargs["start_new_session"] = True
    # Under a supervisor the waiter only watches (the supervisor starts the program); without one it starts it too.
    managed = supervised()
    kept = data_dir / "updates" / SNAPSHOT_DIR if data_dir is not None else None
    restore = (kept, data_dir) if kept is not None and data_dir is not None and kept.is_dir() else None
    if managed and _watch_outside_the_service(start_command(target, start=False, restore=restore)):
        os._exit(RESTART_EXIT_CODE)
        return
    subprocess.Popen(start_command(target, start=not managed, restore=restore), env=clean_environment(), **kwargs)  # type: ignore[call-overload]
    os._exit(RESTART_EXIT_CODE if managed else 0)
