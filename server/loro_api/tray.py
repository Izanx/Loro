from __future__ import annotations

import io
import logging
import platform
import re
import subprocess
import sys
import threading
import time
import webbrowser

import pystray
import uvicorn
from PIL import Image, ImageDraw
from pystray import MenuItem as item

from . import i18n
from .autostart import disable_autostart, enable_autostart, is_autostart_enabled
from .config import ConfigManager
from .devices import create_local_ticket
from .launch import GRACEFUL_SHUTDOWN_SECONDS
from .server import create_app
from .tls import fallback_host, listen_host, resolve_tls_materials

logger = logging.getLogger("loro.tray")


_MAC = platform.system() == "Darwin"
# Linux's X11 window titles are Latin-1: a «—» there crashed the tray (and with it the server) at start.
_TITLE_DASH = " - " if platform.system() == "Linux" else " — "


# Loro's head from the «B» silhouette (branding/loro-silueta.svg), simplified on a 24-unit grid. The same paths draw the
# assistant's avatar in the web client (static/brand.js) and Android (LoroParrotGlyph): keep them in step. Only absolute
# M, H, V, L, C and Z commands, so a few lines can flatten them for PIL.
_PARROT_INK = (
    "M12 10.6C11.2 7.4 12.8 4.2 16 1C17.3 2.8 17.3 4.6 16.5 5.6C15 7.3 13 8.6 12 10.6Z"
    "M12.6 10.6C10.4 9.6 9.2 7 10.3 4.6C10.9 6.2 11.7 7.2 12.7 8Z"
    "M12.2 10.5C13.3 7.6 15.8 5.2 19.6 3.6C19.8 5.4 19 6.6 18 7.1C16 7.8 13.8 8.7 12.2 10.5Z"
    "M14.6 8.6C16.4 7.2 18.3 6.9 20.6 7.2C20 8.4 18.9 8.9 18.3 9C17 9.2 15.8 9.1 14.6 8.6Z"
    "M4.5 12.9H3.2C2 12.9 1.3 14 1.3 15.8C1.3 17.6 2 18.7 3.2 18.7H4.5Z"
    "M19.5 12.9H20.8C22 12.9 22.7 14 22.7 15.8C22.7 17.6 22 18.7 20.8 18.7H19.5Z"
    "M4 14.6C4 10.3 7.6 7.5 12 7.5C16.4 7.5 20 10.3 20 14.6V17.5C20 20.9 16.5 23 12 23C7.5 23 4 20.9 4 17.5Z"
)
# The visor and the hollow around the beak, cut out of the head.
_PARROT_HOLE = (
    "M7.6 11.6H16.4C17.39 11.6 18.2 12.41 18.2 13.4V15.6C18.2 16.59 17.39 17.4 16.4 17.4H15.22C15.44 18.47 15.21 19.59 14.58 20.44C13.95 21.3 13 21.8 12 21.8C11 21.8 10.05 21.3 9.42 20.44C8.79 19.59 8.56 18.47 8.78 17.4H7.6C6.61 17.4 5.8 16.59 5.8 15.6V13.4C5.8 12.41 6.61 11.6 7.6 11.6Z"
)
_PARROT_FACE = (
    "M9.7 17.4C9.7 16.13 10.73 15.1 12 15.1C13.27 15.1 14.3 16.13 14.3 17.4C14.3 18.8 13.3 19.9 12 21C10.7 19.9 9.7 18.8 9.7 17.4Z"
    "M8.55 13H8.55C9.02 13 9.4 13.38 9.4 13.85V15.35C9.4 15.82 9.02 16.2 8.55 16.2H8.55C8.08 16.2 7.7 15.82 7.7 15.35V13.85C7.7 13.38 8.08 13 8.55 13Z"
    "M15.45 13H15.45C15.92 13 16.3 13.38 16.3 13.85V15.35C16.3 15.82 15.92 16.2 15.45 16.2H15.45C14.98 16.2 14.6 15.82 14.6 15.35V13.85C14.6 13.38 14.98 13 15.45 13Z"
)
_PATH_TOKEN = re.compile(r"[MLHVCZ]|-?(?:\d+\.?\d*|\.\d+)")


def _path_polygons(d: str, steps: int = 16) -> list[list[tuple[float, float]]]:
    """Closed polygons of an SVG path written with absolute M, L, H, V, C and Z only; curves become `steps` segments."""
    tokens = _PATH_TOKEN.findall(d)
    polygons: list[list[tuple[float, float]]] = []
    points: list[tuple[float, float]] = []
    x = y = 0.0
    cmd, i = "", 0

    def take(count: int) -> list[float]:
        nonlocal i
        i += count
        return [float(t) for t in tokens[i - count : i]]

    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]
            i += 1
        if cmd == "Z":
            polygons.append(points)
            points = []
        elif cmd == "M":
            x, y = take(2)
            points = [(x, y)]
            cmd = "L"  # Further pairs after a moveto are linetos.
        elif cmd == "L":
            x, y = take(2)
            points.append((x, y))
        elif cmd == "H":
            (x,) = take(1)
            points.append((x, y))
        elif cmd == "V":
            (y,) = take(1)
            points.append((x, y))
        elif cmd == "C":
            x1, y1, x2, y2, x3, y3 = take(6)
            for step in range(1, steps + 1):
                t = step / steps
                u = 1 - t
                points.append((
                    u * u * u * x + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t * t * t * x3,
                    u * u * u * y + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t * t * t * y3,
                ))
            x, y = x3, y3
        else:
            raise ValueError(f"Unsupported path command {cmd!r}")
    return polygons


def _create_status_icon(running: bool) -> Image.Image:
    """Just Loro's head, with no background.

    On macOS it is a template image: black ink on transparency that the menu bar tints for the light or dark mode,
    so colour cannot carry the state; a stopped server is drawn faded. Elsewhere a green or red dot shows it.
    """
    size, scale = 64, 8
    big = size * scale
    # The 24-unit drawing fills 54 of the 64 pixels, so in the menu bar it is about as tall as the native icons.
    unit = big * 54 / 64 / 24
    offset = (big - 24 * unit) / 2
    shape = Image.new("L", (big, big), 0)
    draw = ImageDraw.Draw(shape)
    for d, ink in ((_PARROT_INK, 255), (_PARROT_HOLE, 0), (_PARROT_FACE, 255)):
        for polygon in _path_polygons(d):
            draw.polygon([(offset + px * unit, offset + py * unit) for px, py in polygon], fill=ink)
    shape = shape.resize((size, size), Image.Resampling.LANCZOS)

    color, alpha = ((0, 0, 0), 255 if running else 110) if _MAC else ((138, 180, 248), 255)
    img = Image.new("RGBA", (size, size), (*color, 0))
    img.putalpha(shape.point(lambda value: value * alpha // 255))
    if _MAC:
        return img
    dot = (34, 197, 94, 255) if running else (239, 68, 68, 255)
    ImageDraw.Draw(img).ellipse((42, 42, size - 1, size - 1), fill=dot, outline=(14, 15, 20, 255), width=3)
    return img


def _tray_executables(executable: str | None = None) -> set[str]:
    """The program paths Windows may record for the tray icon. In a virtual environment `sys.executable` is a small
    launcher, but the process that draws the icon is the base interpreter, and that is the path Windows writes; also
    `python.exe` and `pythonw.exe` are used by turns."""
    given = [executable] if executable else [sys.executable, getattr(sys, "_base_executable", "")]
    found: set[str] = set()
    for path in filter(None, given):
        low = str(path).lower()
        found.add(low)
        for swap in (("\\python.exe", "\\pythonw.exe"), ("\\pythonw.exe", "\\python.exe")):
            if low.endswith(swap[0]):
                found.add(low[: -len(swap[0])] + swap[1])
    return found


def pin_tray_icon(executable: str | None = None) -> bool:
    """Windows 11 keeps a new tray icon in the «^» overflow until the user pins it. Pin Loro's once, so the icon next to
    the clock is there from the first run. An entry that already has a choice (shown or hidden) is left alone."""
    if sys.platform != "win32":
        return False
    import winreg

    wanted = _tray_executables(executable)
    base = r"Control Panel\NotifyIconSettings"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base) as root:
            index = 0
            while True:
                try:
                    name = winreg.EnumKey(root, index)
                except OSError:
                    return False
                index += 1
                with winreg.OpenKey(root, name, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as entry:
                    try:
                        path = winreg.QueryValueEx(entry, "ExecutablePath")[0]
                    except OSError:
                        continue
                    if str(path).lower() not in wanted:
                        continue
                    try:
                        winreg.QueryValueEx(entry, "IsPromoted")
                        return False
                    except OSError:
                        winreg.SetValueEx(entry, "IsPromoted", 0, winreg.REG_DWORD, 1)
                        return True
    except OSError:
        logger.debug("Could not pin the tray icon", exc_info=True)
        return False


def _setup_icon(icon: pystray.Icon) -> None:
    """Runs once the icon exists: show it, then give Windows a moment to register it before pinning it."""
    icon.visible = True
    if platform.system() == "Windows":
        for _ in range(10):
            time.sleep(1)
            if pin_tray_icon():
                break


def _copy_to_clipboard(text: str) -> bool:
    """Best-effort cross-platform clipboard copy without extra heavy deps."""
    system = platform.system()
    try:
        if system == "Darwin":
            subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=True)
            return True
        if system == "Windows":
            subprocess.run(["clip"], input=text.encode("utf-16-le"), check=True)
            return True
        for cmd in (["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"], ["wl-copy"]):
            try:
                subprocess.run(cmd, input=text.encode("utf-8"), check=True)
                return True
            except FileNotFoundError:
                continue
    except Exception as exc:
        logger.warning("Clipboard copy failed: %s", exc)
    return False


class TrayController:
    """Runs Uvicorn in a background thread and controls it via pystray."""

    def __init__(self, cfg_mgr: ConfigManager) -> None:
        self.cfg_mgr = cfg_mgr
        self._server: uvicorn.Server | None = None
        self._server_thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._restart_lock = threading.Lock()
        self._running = False
        self._active_port: int = cfg_mgr.config.port
        self._tls_active: bool = False
        self._stop_event = threading.Event()
        self.icon: pystray.Icon | None = None

    def _start_server(self) -> None:
        with self._lock:
            if self._server_thread and self._server_thread.is_alive():
                return

            self.cfg_mgr.reload()
            cfg = self.cfg_mgr.config
            self._active_port = cfg.port
            certfile, keyfile, _ = resolve_tls_materials(
                tls_mode=cfg.tls_mode,
                data_dir=self.cfg_mgr.data_dir,
                public_url=cfg.public_url,
                tls_cert_path=cfg.tls_cert_path,
                tls_key_path=cfg.tls_key_path,
            )
            self._tls_active = bool(certfile and keyfile)
            serve_host = listen_host(cfg.host, cfg.tls_mode, certfile)
            if fallback_host() and self.icon is not None and hasattr(self.icon, "notify"):
                try:  # SEC-04: without this the owner would only find out when no phone connects
                    self.icon.notify(
                        i18n.t("Secure connection is on but there is no certificate: the server only answers on this computer."),
                        "Loro",
                    )
                except Exception:
                    pass
            app = create_app(
                cfg_mgr=self.cfg_mgr,
                on_restart_requested=self.restart_server,
            )
            self._notify_rescued_work()
            uv_kwargs: dict = {
                "host": serve_host,
                "port": cfg.port,
                "log_level": "info",
                "access_log": False,
                # Open WebSockets and streams would keep the old thread alive for ever on Windows and the restart
                # would be aborted: after this many seconds uvicorn cancels what is still open.
                "timeout_graceful_shutdown": GRACEFUL_SHUTDOWN_SECONDS,
            }
            if certfile and keyfile:
                uv_kwargs["ssl_certfile"] = certfile
                uv_kwargs["ssl_keyfile"] = keyfile
            uv_config = uvicorn.Config(app, **uv_kwargs)
            self._server = uvicorn.Server(uv_config)
            self._server_thread = threading.Thread(
                target=self._run_uvicorn,
                name="loro-uvicorn",
                daemon=True,
            )
            self._server_thread.start()

    def _notify_rescued_work(self) -> None:
        """A restart saved the unfinished work of some delegated tasks as patches: tell the owner once (it was only in the log)."""
        folder = self.cfg_mgr.data_dir / "interrupted-tasks"
        seen = folder / ".seen"
        try:
            since = seen.stat().st_mtime if seen.exists() else 0.0
            fresh = [p for p in folder.glob("*.patch") if p.stat().st_mtime > since]
            if not fresh:
                return
            seen.touch()
            if self.icon is not None and hasattr(self.icon, "notify"):
                self.icon.notify(
                    i18n.t("A restart interrupted {} delegated tasks; their unfinished work was saved in {}.")
                    .replace("{}", str(len(fresh)), 1).replace("{}", str(folder), 1),
                    "Loro",
                )
        except Exception:
            pass

    def _run_uvicorn(self) -> None:
        self._running = True
        self._refresh_icon()
        try:
            assert self._server is not None
            self._server.run()
        except Exception as exc:
            logger.exception("Uvicorn server crashed: %s", exc)
        finally:
            self._running = False
            self._refresh_icon()

    def _stop_server(self, timeout: float = 8.0) -> bool:
        with self._lock:
            srv = self._server
            thr = self._server_thread
            if srv is not None:
                srv.should_exit = True
        if thr is not None and thr.is_alive():
            thr.join(timeout=timeout)
            if thr.is_alive():
                logger.warning("Previous uvicorn thread still alive after %.1fs; aborting restart", timeout)
                if self.icon is not None and hasattr(self.icon, "notify"):
                    try:
                        self.icon.notify(
                            i18n.t("The previous server did not stop in time; restart aborted."),
                            "Loro",
                        )
                    except Exception:
                        pass
                return False
        with self._lock:
            self._server = None
            self._server_thread = None
            self._running = False
        self._refresh_icon()
        return True

    def restart_server(self) -> None:
        if not self._restart_lock.acquire(blocking=False):
            logger.info("Restart already in progress; ignoring duplicate request")
            return

        def _worker() -> None:
            try:
                logger.info("Restarting Loro server...")
                if not self._stop_server():
                    return
                time.sleep(0.3)
                self._start_server()
            finally:
                self._restart_lock.release()

        threading.Thread(target=_worker, name="loro-restart", daemon=True).start()

    def _refresh_icon(self) -> None:
        if self.icon is None:
            return
        try:
            self.icon.icon = _create_status_icon(self._running)
            state_label = f"Activo (:{self._active_port})" if self._running else "Detenido"
            self.icon.title = f"Loro{_TITLE_DASH}{state_label}"
            self.icon.update_menu()
        except Exception:
            pass

    def _local_scheme(self) -> str:
        return "https" if self._tls_active else "http"

    def _open_web(self, _icon=None, _item=None) -> None:
        url = f"{self._local_scheme()}://127.0.0.1:{self._active_port}/#ticket={create_local_ticket()}"
        webbrowser.open(url)

    def _open_setup(self, _icon=None, _item=None) -> None:
        url = f"{self._local_scheme()}://127.0.0.1:{self._active_port}/setup#ticket={create_local_ticket()}"
        webbrowser.open(url)

    def _open_welcome(self, _icon=None, _item=None) -> None:
        url = f"{self._local_scheme()}://127.0.0.1:{self._active_port}/welcome#ticket={create_local_ticket()}"
        webbrowser.open(url)

    def _copy_token(self, _icon=None, _item=None) -> None:
        token = self.cfg_mgr.config.api_token
        if _copy_to_clipboard(token):
            logger.info("API_TOKEN copied to clipboard.")
        else:
            logger.info("Could not copy API_TOKEN to clipboard; open /setup instead.")

    def _toggle_autostart(self, _icon=None, _item=None) -> None:
        if is_autostart_enabled():
            ok, msg = disable_autostart()
        else:
            ok, msg = enable_autostart()
        logger.info("Autostart toggle (%s): %s", ok, msg)
        self._refresh_icon()

    def _quit(self, icon=None, _item=None) -> None:
        self._stop_event.set()
        self._stop_server()
        if icon is not None:
            icon.stop()

    def _build_menu(self) -> pystray.Menu:
        return pystray.Menu(
            item(
                lambda _i: i18n.t("Status: {} (:{})", i18n.t("Running") if self._running else i18n.t("Stopped"), self._active_port),
                None,
                enabled=False,
            ),
            pystray.Menu.SEPARATOR,
            item(i18n.t("Open Loro Web"), self._open_web, default=True),
            item(i18n.t("Open settings (/setup)"), self._open_setup),
            item(i18n.t("Welcome guide"), self._open_welcome),
            item(i18n.t("Copy API token"), self._copy_token),
            item(i18n.t("Restart server"), lambda _i, _m: self.restart_server()),
            item(
                i18n.t("Start automatically"),
                self._toggle_autostart,
                checked=lambda _i: is_autostart_enabled(),
            ),
            pystray.Menu.SEPARATOR,
            item(i18n.t("Quit"), self._quit),
        )

    def run(self) -> None:
        self._start_server()
        if not self.cfg_mgr.config.onboarding_completed:
            def _open_first_run() -> None:
                time.sleep(1.2)
                self._open_welcome()
            threading.Thread(target=_open_first_run, daemon=True).start()
        try:
            self.icon = pystray.Icon(
                name="loro",
                icon=_create_status_icon(True),
                title=f"Loro{_TITLE_DASH}Activo (:{self.cfg_mgr.config.port})",
                menu=self._build_menu(),
            )
            if _MAC:
                self._follow_menu_bar_appearance(self.icon)
            self.icon.run(setup=_setup_icon)
        except Exception as exc:  # noqa: BLE001 - a desktop with no usable tray must not take the running server down
            logger.warning("The tray icon failed (%s); the server keeps running without it.", type(exc).__name__)
            self.icon = None
            self._stop_event.wait()

    @staticmethod
    def _follow_menu_bar_appearance(icon: pystray.Icon) -> None:
        """Mark the icon as a template so macOS draws it dark or light like the native ones.

        pystray hands the menu bar one pixel per point (22 px for a 22 pt bar), which a Retina screen blurs.
        The image is swapped for one with twice the pixels at the same size in points.
        """
        original = icon._assert_image

        def mark() -> None:
            original()
            image = getattr(icon, "_icon_image", None)
            if image is None:
                return
            if not image.isTemplate():
                image = _retina_template_image(icon.icon, image) or image
                image.setTemplate_(True)
                icon._icon_image = image
                icon._status_item.button().setImage_(image)

        icon._assert_image = mark


def _retina_template_image(source: Image.Image, shown):  # noqa: ANN001, ANN202 - AppKit objects
    """An NSImage with `source` at two pixels per point, as big in points as `shown`; None if it cannot be made."""
    try:
        import AppKit
        import Foundation

        points = shown.size()
        pixels = (round(points.width * 2), round(points.height * 2))
        if pixels[0] <= 0 or pixels[1] <= 0:
            return None
        frame = source if source.size == pixels else source.resize(pixels, Image.Resampling.LANCZOS)
        png = io.BytesIO()
        frame.save(png, "png")
        sharp = AppKit.NSImage.alloc().initWithData_(Foundation.NSData(png.getvalue()))
        if sharp is None:
            return None
        sharp.setSize_(points)
        return sharp
    except Exception:  # noqa: BLE001 - a blurry icon is better than none
        logger.debug("Could not build the Retina menu bar icon", exc_info=True)
        return None


def run_tray(cfg_mgr: ConfigManager) -> None:
    controller = TrayController(cfg_mgr)
    controller.run()
