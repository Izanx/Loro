"""Project discovery from settings and Antigravity workspaces."""

from __future__ import annotations

import json
import os
import platform
import sqlite3
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from .config import ServerConfig


def _ide_vscdb_candidates() -> list[Path]:
    home = Path.home()
    system = platform.system()
    if system == "Darwin":
        return [home / "Library/Application Support/Antigravity/User/globalStorage/state.vscdb"]
    if system == "Windows":
        appdata = Path(os.environ.get("APPDATA", str(home / "AppData/Roaming")))
        return [appdata / "Antigravity/User/globalStorage/state.vscdb"]
    return [home / ".config/Antigravity/User/globalStorage/state.vscdb"]


def discover_projects(state: dict[str, Any], cfg: ServerConfig) -> list[dict[str, str]]:
    found: dict[str, str] = {}

    def add_dir(p: Path, label: str | None = None) -> None:
        try:
            if not p.is_dir():
                return
            rp = str(p.resolve())
            if rp not in found:
                found[rp] = label or p.name or rp
        except Exception:
            pass

    skip_names = {
        "lost+found",
        "Library",
        "Applications",
        "Applications (Parallels)",
        "Movies",
        "Music",
        "Pictures",
        "Public",
        "Parallels",
        "AppData",
        "Desktop",
        "Documents",
        "Downloads",
    }

    default_wd = Path(cfg.default_workdir).expanduser()
    add_dir(default_wd, f"Home ({default_wd.name or 'Home'})")

    if state.get("workdir"):
        wp = Path(state["workdir"]).expanduser()
        add_dir(wp, wp.name or str(wp))
        try:
            if wp.is_dir():
                for child in sorted(wp.iterdir()):
                    if (
                        child.is_dir()
                        and not child.name.startswith(".")
                        and child.name not in skip_names
                        and not child.name.startswith("Creative Cloud Files")
                        and (child / ".git").exists()
                    ):
                        add_dir(child, child.name)
        except Exception:
            pass

    for p_str in state.get("recent_workdirs", []):
        p = Path(p_str).expanduser()
        add_dir(p, p.name or p_str)

    for vscdb in _ide_vscdb_candidates():
        if not vscdb.is_file():
            continue
        try:
            conn = sqlite3.connect(f"file:{vscdb}?mode=ro", uri=True)
            row = conn.execute(
                "SELECT value FROM ItemTable WHERE key = 'history.recentlyOpenedPathsList'"
            ).fetchone()
            conn.close()
            if row and row[0]:
                entries = json.loads(row[0]).get("entries", [])
                for ent in entries:
                    uri = ent.get("folderUri") or ""
                    if uri.startswith("file://"):
                        raw_path = unquote(uri[7:])
                        if platform.system() == "Windows" and raw_path.startswith("/") and len(raw_path) > 2 and raw_path[2] == ":":
                            raw_path = raw_path[1:]
                        fp = Path(raw_path)
                        add_dir(fp, f"IDE: {fp.name}")
        except Exception:
            pass

    # Recent workspaces from Antigravity conversation_summaries.db
    home = Path.home()
    for db in (
        home / ".gemini/antigravity-cli/conversation_summaries.db",
        home / ".gemini/antigravity/conversation_summaries.db",
    ):
        if db.is_file():
            try:
                conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
                rows = conn.execute(
                    "SELECT workspace_uris FROM conversation_summaries "
                    "WHERE workspace_uris IS NOT NULL AND workspace_uris != '' "
                    "ORDER BY last_modified_time DESC LIMIT 40"
                ).fetchall()
                conn.close()
                for (raw_uris,) in rows:
                    try:
                        uris = json.loads(raw_uris)
                    except Exception:
                        continue
                    for uri in uris if isinstance(uris, list) else []:
                        if isinstance(uri, str) and uri.startswith("file://"):
                            raw_path = unquote(uri[7:])
                            if platform.system() == "Windows" and raw_path.startswith("/") and len(raw_path) > 2 and raw_path[2] == ":":
                                raw_path = raw_path[1:]
                            fp = Path(raw_path)
                            add_dir(fp, f"IDE: {fp.name}")
            except Exception:
                pass

    skip_names = {
        "lost+found",
        "Library",
        "Applications",
        "Applications (Parallels)",
        "Movies",
        "Music",
        "Pictures",
        "Public",
        "Parallels",
        "AppData",
    }
    for root_str in cfg.projects_dirs:
        root = Path(root_str).expanduser()
        if not root.is_dir():
            continue
        try:
            for child in sorted(root.iterdir(), key=lambda x: x.name.lower()):
                if (
                    child.is_dir()
                    and not child.name.startswith(".")
                    and child.name not in skip_names
                    and not child.name.startswith("Creative Cloud Files")
                ):
                    add_dir(child, child.name)
        except Exception:
            pass

    return [{"label": label, "path": path} for path, label in list(found.items())[:30]]
