"""Which folders a request may work in: only projects the user opened, never any folder on the disk."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import ParamSpec, TypeVar

from fastapi import HTTPException

from . import workspace
from .config import ConfigManager
from .protected_paths import is_protected, is_within
from .session_store import SessionStore

P = ParamSpec("P")
T = TypeVar("T")


class ProjectAccess:
    def __init__(self, cfg_mgr: ConfigManager, session: SessionStore) -> None:
        self.cfg_mgr = cfg_mgr
        self.session = session

    async def ensure_registered(self, directory: Path) -> Path:
        """Git, diff and file search only run in a folder the user opened, never in any folder on the disk."""
        async with self.session.lock:
            state = self.session.load()
        cfg = self.cfg_mgr.config
        root = directory.expanduser().resolve()
        if is_protected(root):
            raise HTTPException(status_code=403, detail="This folder holds credentials and cannot be used.")
        # The personal folder (the default workdir out of the box) and anything above it are never "a project".
        if Path.home().resolve().is_relative_to(root):
            raise HTTPException(status_code=403, detail="Open a project: the home folder and disk root are not browsed.")
        # Working copies of the orchestrator and the sandbox live in Loro's data folder by design.
        work_dirs = [self.cfg_mgr.data_dir / name for name in ("worktrees", "copies")]
        if any(is_within(root, work) for work in work_dirs):
            return root
        selected = [state.get("workdir"), cfg.default_workdir, *state.get("recent_workdirs", [])]
        registered = {Path(value).expanduser().resolve() for value in selected if value}
        configured = [Path(value).expanduser().resolve() for value in cfg.projects_dirs]
        if root not in registered and not any(root.is_relative_to(parent) for parent in configured):
            raise HTTPException(status_code=403, detail="Open the project before accessing its files.")
        return root

    async def ensure_agent_folder(self, directory: Path) -> Path:
        """Where an agent may work: an opened project, or the default folder the owner configured.

        Laxer than `ensure_registered` in one way only: the default workdir may be the personal folder (it
        is out of the box), and a chat there is allowed. Never a folder with credentials, never the disk root
        or anything above the personal folder unless the owner made it the default, never a folder nobody opened.
        """
        root = directory.expanduser().resolve()
        if is_protected(root):
            raise HTTPException(status_code=403, detail="This folder holds credentials and cannot be used.")
        cfg = self.cfg_mgr.config
        default = Path(cfg.default_workdir).expanduser().resolve()
        if root == default:
            return root
        if Path.home().resolve().is_relative_to(root):
            raise HTTPException(status_code=403, detail="Open a project: the home folder and disk root are not browsed.")
        return await self.ensure_registered(root)

    async def opened_roots(self) -> list[Path]:
        """The folders opened as projects, never the whole personal folder or the disk."""
        async with self.session.lock:
            state = self.session.load()
        cfg = self.cfg_mgr.config
        opened = [state.get("workdir"), cfg.default_workdir, *state.get("recent_workdirs", []), *cfg.projects_dirs]
        roots = [Path(str(value)).expanduser().resolve() for value in opened if str(value or "").strip()]
        home = Path.home().resolve()
        return [root for root in roots if not home.is_relative_to(root)]

    async def workspace_root(self, project: str) -> Path:
        root = await self.ensure_registered(Path(project))
        if not root.is_dir():
            raise HTTPException(status_code=404, detail="Project not found.")
        return root


async def workspace_call(operation: Callable[P, T], *args: P.args, **kwargs: P.kwargs) -> T:
    """Runs a workspace operation off the event loop and turns its errors into HTTP answers."""
    try:
        return await asyncio.to_thread(operation, *args, **kwargs)
    except workspace.WorkspaceForbidden as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except workspace.WorkspaceConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except workspace.WorkspaceTooLarge as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="The file or folder is not in this project copy.") from exc
    except FileExistsError as exc:
        raise HTTPException(status_code=409, detail="A file or folder with that name already exists.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=400, detail="The system could not complete the operation.") from exc
