"""Cross-platform native autostart management (macOS launchd, Linux systemd --user, Windows Run)."""

from __future__ import annotations

import ntpath
import os
import platform
import plistlib
import subprocess
import sys
from pathlib import Path

from . import i18n
from .launch import server_command, working_directory

APP_ID = "dev.sergiomoral.loro-api"
# compat: names of the autostart entry before the rename to Loro, removed by migrate_legacy_autostart().
LEGACY_APP_ID = "dev.sergiomoral.voxnode-api"  # compat
LEGACY_LINUX_SERVICE = "voxnode-api.service"  # compat
LEGACY_WINDOWS_VALUE = "VoxNodeServer"  # compat


def _launch_command_args() -> list[str]:
    return server_command(windowless=True)


def windows_run_command(args: list[str], frozen: bool | None = None) -> str:
    """The login entry's command line. The packaged program is a console program: started by Windows at login it opened
    a console window for an instant before hiding it. `conhost.exe --headless` runs it with no console window at all."""
    quoted = " ".join(f'"{a}"' for a in args)
    if frozen is None:
        frozen = bool(getattr(sys, "frozen", False))
    if frozen:
        conhost = ntpath.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32", "conhost.exe")
        return f'"{conhost}" --headless {quoted}'
    return quoted


def _macos_plist_path(app_id: str = APP_ID) -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{app_id}.plist"


def _linux_service_path(name: str = "loro-api.service") -> Path:
    return Path.home() / ".config" / "systemd" / "user" / name


def is_autostart_enabled() -> bool:
    system = platform.system()
    if system == "Darwin":
        return _macos_plist_path().is_file()
    if system == "Linux":
        svc = _linux_service_path()
        if not svc.is_file():
            return False
        res = subprocess.run(
            ["systemctl", "--user", "is-enabled", "loro-api.service"],
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
        )
        return res.returncode == 0
    if sys.platform == "win32" and system == "Windows":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Run",
                0,
                winreg.KEY_READ,
            ) as key:
                winreg.QueryValueEx(key, "LoroServer")
                return True
        except Exception:
            return False
    return False


def refresh_windows_entry() -> bool:
    """The packaged program became a console one in 0.9.0: a login entry written by an older version would open a console
    window for an instant. Rewrite it when it is on, starts this very program and is written the old way."""
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_READ) as key:
            written = str(winreg.QueryValueEx(key, "LoroServer")[0])
    except OSError:
        return False
    if not old_windows_entry(written, _launch_command_args()):
        return False
    return enable_autostart(load=False)[0]


def old_windows_entry(written: str, args: list[str]) -> bool:
    return written.strip().lower() == windows_run_command(args, frozen=False).lower() != windows_run_command(args).lower()


def _is_the_launchd_job() -> bool:
    """True when this very server was started by the LaunchAgent: `launchctl bootout` of it would end this process
    in the middle of the request that asked for it (FSG-23). launchd sets the job's label in `XPC_SERVICE_NAME`."""
    return os.environ.get("XPC_SERVICE_NAME") == APP_ID


def enable_autostart(*, load: bool = True) -> tuple[bool, str]:
    """Install the autostart entry. `load=False` only writes it, for the next login (macOS)."""
    system = platform.system()
    args = _launch_command_args()
    try:
        if sys.platform == "darwin" and system == "Darwin":
            plist_path = _macos_plist_path()
            plist_path.parent.mkdir(parents=True, exist_ok=True)
            data = {
                "Label": APP_ID,
                "ProgramArguments": args,
                "RunAtLoad": True,
                "KeepAlive": {"SuccessfulExit": False},
                "WorkingDirectory": working_directory(args),
            }
            plist_path.write_bytes(plistlib.dumps(data))
            if load and not _is_the_launchd_job():  # already running as that job: the new file applies at the next login
                uid = os.getuid()
                subprocess.run(["launchctl", "bootout", f"gui/{uid}", str(plist_path)], capture_output=True)
                subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", str(plist_path)], capture_output=True)
            return True, i18n.t("LaunchAgent installed in {}", plist_path)

        if system == "Linux":
            svc_path = _linux_service_path()
            svc_path.parent.mkdir(parents=True, exist_ok=True)
            exec_cmd = " ".join(f'"{a}"' for a in [*args, "--headless"])
            unit = (
                "[Unit]\n"
                "Description=Loro Multi-Agent API\n"
                "After=network-online.target\n\n"
                "[Service]\n"
                "Type=simple\n"
                f"ExecStart={exec_cmd}\n"
                "Restart=on-failure\n"
                "RestartSec=5\n\n"
                "[Install]\n"
                "WantedBy=default.target\n"
            )
            svc_path.write_text(unit, encoding="utf-8")
            subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)
            enabled = subprocess.run(
                ["systemctl", "--user", "enable", "loro-api.service"], capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
            )
            if enabled.returncode != 0:
                return False, i18n.t("systemd could not enable the service: {}", enabled.stderr.strip() or i18n.t("unknown error"))
            return True, i18n.t("User systemd service enabled in {}", svc_path)

        if sys.platform == "win32" and system == "Windows":
            import winreg

            cmd_str = windows_run_command(args)
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Run",
                0,
                winreg.KEY_SET_VALUE,
            ) as key:
                winreg.SetValueEx(key, "LoroServer", 0, winreg.REG_SZ, cmd_str)
            return True, i18n.t("Startup entry added to the Windows registry")
    except Exception as exc:
        return False, str(exc)

    return False, i18n.t("Unsupported system: {}", system)


def disable_autostart() -> tuple[bool, str]:
    system = platform.system()
    try:
        if sys.platform == "darwin" and system == "Darwin":
            plist_path = _macos_plist_path()
            if plist_path.exists():
                uid = os.getuid()
                if not _is_the_launchd_job():  # otherwise bootout would stop this server before it answers
                    subprocess.run(["launchctl", "bootout", f"gui/{uid}", str(plist_path)], capture_output=True)
                plist_path.unlink(missing_ok=True)
            return True, i18n.t("LaunchAgent removed")

        if system == "Linux":
            # `--now` would stop this very server when it is the unit's process: the phone would lose it.
            stop_now = [] if os.environ.get("INVOCATION_ID") else ["--now"]
            subprocess.run(["systemctl", "--user", "disable", *stop_now, "loro-api.service"], capture_output=True)
            _linux_service_path().unlink(missing_ok=True)
            return True, i18n.t("User systemd service removed")

        if sys.platform == "win32" and system == "Windows":
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Run",
                0,
                winreg.KEY_SET_VALUE,
            ) as key:
                try:
                    winreg.DeleteValue(key, "LoroServer")
                except FileNotFoundError:
                    pass
            return True, i18n.t("Startup entry removed from the registry")
    except Exception as exc:
        return False, str(exc)

    return False, i18n.t("Unsupported system: {}", system)


def _legacy_autostart_present(system: str) -> bool:
    """Whether the old VoxNode autostart entry exists (compat)."""
    if system == "Darwin":
        return _macos_plist_path(LEGACY_APP_ID).is_file()
    if system == "Linux":
        return _linux_service_path(LEGACY_LINUX_SERVICE).is_file()
    if sys.platform == "win32" and system == "Windows":
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
            try:
                winreg.QueryValueEx(key, LEGACY_WINDOWS_VALUE)
            except FileNotFoundError:
                return False
            return True
    return False


def _remove_legacy_autostart(system: str) -> None:
    """Remove the old VoxNode autostart entry (compat)."""
    if system == "Darwin":
        _macos_plist_path(LEGACY_APP_ID).unlink(missing_ok=True)
    elif system == "Linux":
        subprocess.run(["systemctl", "--user", "disable", LEGACY_LINUX_SERVICE], capture_output=True)
        _linux_service_path(LEGACY_LINUX_SERVICE).unlink(missing_ok=True)
    elif sys.platform == "win32" and system == "Windows":
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_ALL_ACCESS
        ) as key:
            winreg.DeleteValue(key, LEGACY_WINDOWS_VALUE)


def migrate_legacy_autostart() -> str:
    """Brand rename (compat): replace the old VoxNode autostart entry with Loro's when it was on.

    It neither stops nor launches anything: the running server may be the one the old entry started,
    and starting the new one now would make two. The change applies from the next login. The new entry
    is written first and the old one removed only then, so a failure never leaves the owner without either.
    Returns "none" when there was no old entry, "moved" when the new one replaced it, or an error.
    """
    system = platform.system()
    try:
        if not _legacy_autostart_present(system):
            return "none"
    except Exception as exc:
        return f"error: {exc}"
    ok, message = enable_autostart(load=False)
    if not ok:
        return f"error: {message}"
    try:
        _remove_legacy_autostart(system)
    except Exception as exc:
        return f"error: {exc}"
    return "moved"
