"""Projects, the files of a project (browse, read, write, search, upload) and the folder browser."""

from __future__ import annotations

import asyncio
import os
import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from .. import i18n, workspace
from ..config import get_temp_dir
from ..engines import discover_projects
from ..project_access import workspace_call
from ..protected_paths import is_protected, is_within
from ..schemas import (
    FolderCreateRequest,
    WorkspaceArchiveRequest,
    WorkspaceCreateRequest,
    WorkspaceEntryRequest,
    WorkspaceMoveRequest,
    WorkspaceOpenRequest,
    WorkspaceSaveRequest,
)
from ..server_shared import (
    ALLOWED_UPLOAD_EXTS,
    IMAGE_UPLOAD_EXTS,
    UPLOAD_PREFIX,
    VIEWABLE_IMAGES,
    max_upload_bytes_for,
)
from .context import ServerContext

# The most of an artifact that is read and returned.
ARTIFACT_CHARS = 80_000


ARCHIVE_PREFIX = "loro_archive_"  # FSG-18: a download cut halfway leaves its zip behind; the server clears old ones at start


def _copy_private(source: Path, dest: Path) -> None:
    """Copy a file into the shared temp folder readable only by this user (FAB84-12)."""
    with open(source, "rb") as src, os.fdopen(os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as out:
        shutil.copyfileobj(src, out)


def register(app: FastAPI, ctx: ServerContext) -> None:
    _resolve_git_workdir = ctx._resolve_git_workdir
    add_recent_workdir = ctx.add_recent_workdir
    cfg_mgr = ctx.cfg_mgr
    download_registry = ctx.download_registry
    ensure_registered_project = ctx.ensure_registered_project
    load_state = ctx.load_state
    opened_roots = ctx.opened_roots
    project_use = ctx.project_use
    save_state = ctx.save_state
    state_lock = ctx.state_lock
    workspace_root = ctx.workspace_root
    workspace_write_lock = ctx.workspace_write_lock

    def with_last_use(proj_list: list[dict[str, Any]]) -> list[dict[str, Any]]:
        used = project_use.all()
        return [{**p, "last_used": used.get(str(p.get("path")), 0)} for p in proj_list]

    @app.get("/projects")
    async def projects() -> dict[str, Any]:
        async with state_lock:
            state = load_state()
        try:
            proj_list = await asyncio.wait_for(
                asyncio.to_thread(discover_projects, state, cfg_mgr.config),
                timeout=4.0,
            )
        except TimeoutError:
            proj_list = []
        return {
            "active_workdir": state["workdir"],
            "projects": with_last_use(proj_list),
        }

    @app.post("/projects/add")
    async def add_project(req: dict[str, Any]) -> dict[str, Any]:
        raw_path = str(req.get("path") or "").strip()
        if not raw_path:
            raise HTTPException(status_code=400, detail="Missing path")
        wp = Path(raw_path).expanduser()
        if not wp.is_dir():
            raise HTTPException(status_code=400, detail=i18n.t("Directory not found: {}", raw_path))
        resolved_path = wp.resolve()
        home = Path.home().resolve()
        if resolved_path in (Path(resolved_path.anchor), home) or is_protected(resolved_path):
            raise HTTPException(
                status_code=403,
                detail="The home folder, the disk root and credential folders cannot be opened. Open a project inside.",
            )
        resolved = str(resolved_path)
        async with state_lock:
            state = load_state()
            state["workdir"] = resolved  # working turns have their own copy of the session
            add_recent_workdir(state, resolved)
            save_state(state)
        try:
            proj_list = await asyncio.wait_for(
                asyncio.to_thread(discover_projects, state, cfg_mgr.config),
                timeout=4.0,
            )
        except TimeoutError:
            proj_list = []
        return {
            "active_workdir": resolved,
            "projects": with_last_use(proj_list),
        }

    @app.get("/workspace/files")
    async def workspace_files(
        project: str, path: str = "", q: str = "", hidden: bool = False,
        offset: int = Query(default=0, ge=0), limit: int = Query(default=100, ge=1, le=200),
        sort: str = Query(default="name", pattern="^(name|date|size)$"),
    ) -> dict[str, Any]:
        root = await workspace_root(project)
        listing = await workspace_call(workspace.list_entries, root, path, q, hidden, offset, limit, sort)
        marks = await asyncio.to_thread(workspace.git_marks, root)
        for entry in listing["entries"]:
            entry["git"] = marks.get(entry["path"], "")
        return listing

    @app.get("/workspace/revision")
    async def workspace_revision(project: str, path: str) -> dict[str, Any]:
        root = await workspace_root(project)
        target = await workspace_call(workspace.workspace_path, root, path)
        return await workspace_call(workspace.revision_of, target)

    @app.post("/workspace/open")
    async def workspace_open(req: WorkspaceOpenRequest) -> dict[str, bool]:
        root = await workspace_root(req.project)
        target = await workspace_call(workspace.workspace_path, root, req.path)
        await workspace_call(workspace.open_on_computer, target, req.how)
        return {"ok": True}

    def _read_only(request: Request) -> bool:
        """A device that only looks: it never gets `.env` files, keys or certificates."""
        return (request.scope.get("loro_auth") or {}).get("scope") == "readonly"

    @app.get("/workspace/search")
    async def workspace_search(request: Request, project: str, q: str = Query(max_length=200), text: bool = False) -> dict[str, Any]:
        root = await ensure_registered_project(Path(project).expanduser().resolve())
        return await workspace_call(workspace.search, root, q, text, hide_secrets=_read_only(request))

    @app.get("/workspace/text")
    async def workspace_read(request: Request, project: str, path: str) -> dict[str, str]:
        root = await workspace_root(project)
        target = await workspace_call(workspace.workspace_path, root, path, hide_secrets=_read_only(request))
        return await workspace_call(workspace.read_text, target)

    @app.put("/workspace/text")
    async def workspace_save(req: WorkspaceSaveRequest) -> dict[str, str]:
        root = await workspace_root(req.project)
        async with workspace_write_lock:
            target = await workspace_call(workspace.workspace_path, root, req.path, write=True)
            return await workspace_call(workspace.save_text, target, req.content, req.revision)

    @app.get("/workspace/download")
    async def workspace_download(request: Request, project: str, path: str) -> FileResponse:
        root = await workspace_root(project)
        target = await workspace_call(workspace.workspace_path, root, path, hide_secrets=_read_only(request))
        if not target.is_file():
            raise HTTPException(status_code=404, detail="File not found.")
        return FileResponse(target, filename=Path(path).name, media_type="application/octet-stream")

    @app.post("/workspace/archive")
    async def workspace_archive(request: Request, req: WorkspaceArchiveRequest) -> FileResponse:
        root = await workspace_root(req.project)
        with tempfile.NamedTemporaryFile(prefix=ARCHIVE_PREFIX, suffix=".zip", delete=False) as output:
            archive = Path(output.name)
        try:
            await workspace_call(workspace.make_archive, root, req.paths, archive, hide_secrets=_read_only(request))
        except BaseException:
            archive.unlink(missing_ok=True)
            raise
        return FileResponse(
            archive, filename=i18n.t("loro-files.zip"), media_type="application/zip",
            background=BackgroundTask(archive.unlink, missing_ok=True),
        )

    @app.post("/workspace/attach")
    async def workspace_attach(req: WorkspaceEntryRequest) -> dict[str, Any]:
        root = await workspace_root(req.project)
        source = await workspace_call(workspace.workspace_path, root, req.path)
        if not source.is_file():
            raise HTTPException(status_code=404, detail="File not found.")
        ext = source.suffix.lower()
        if ext not in ALLOWED_UPLOAD_EXTS:
            raise HTTPException(
                status_code=400,
                detail=i18n.t("File type not accepted in the chat ({}). Use images, PDF or text/code.", ext or i18n.t('no extension')),
            )
        max_bytes = max_upload_bytes_for(ext)
        if source.stat().st_size > max_bytes:
            raise HTTPException(
                status_code=413, detail=i18n.t("The file is over the {} MB limit.", max_bytes // (1024 * 1024)))
        file_id = f"{uuid.uuid4().hex}{ext}"
        dest = get_temp_dir() / f"{UPLOAD_PREFIX}{file_id}"
        await workspace_call(_copy_private, source, dest)
        download_registry[file_id] = dest
        return {"id": file_id, "filename": source.name, "url": f"/files/{file_id}",
                "is_image": ext in IMAGE_UPLOAD_EXTS}

    @app.post("/workspace/create")
    async def workspace_create(req: WorkspaceCreateRequest) -> dict[str, bool]:
        root = await workspace_root(req.project)
        target = await workspace_call(workspace.workspace_path, root, req.path, write=True)
        if req.directory:
            await workspace_call(target.mkdir)
        else:
            await workspace_call(target.touch, exist_ok=False)
        return {"ok": True}

    @app.post("/workspace/upload")
    async def workspace_upload(
        project: str, path: str = "", conflict: str = Query(default="fail", pattern="^(fail|replace|rename)$"),
        parents: bool = False, files: list[UploadFile] = File(...),
    ) -> dict[str, Any]:
        root = await workspace_root(project)
        uploaded = []
        for source in files:
            name = Path(source.filename or "").name
            if not name or name in (".", ".."):
                raise HTTPException(status_code=400, detail="Invalid file name.")
            relative = (Path(path) / name).as_posix()
            target = await workspace_call(workspace.workspace_path, root, relative, write=True)
            if parents:  # a whole folder being uploaded brings its subfolders
                await workspace_call(target.parent.mkdir, parents=True, exist_ok=True)
            if conflict == "rename" and target.exists():
                target = await workspace_call(workspace.free_name, target)
            await workspace_call(workspace.upload_file, target, source.file, replace=conflict == "replace")
            uploaded.append(target.relative_to(root).as_posix())
        return {"paths": uploaded}

    @app.post("/workspace/move")
    async def workspace_move(req: WorkspaceMoveRequest) -> dict[str, bool]:
        root = await workspace_root(req.project)
        async with workspace_write_lock:
            source = await workspace_call(workspace.workspace_path, root, req.path, write=True)
            target = await workspace_call(workspace.workspace_path, root, req.destination, write=True)
            # FSG-17: on a case-insensitive disk «readme.md» -> «README.md» is the same file, not a clash.
            only_case = target.exists() and target.samefile(source) and source.name.lower() == target.name.lower()
            if target.exists() and not only_case:
                raise HTTPException(status_code=409, detail="A file or folder with that name already exists.")
            await workspace_call(source.rename, target)
        return {"ok": True}

    @app.post("/workspace/duplicate")
    async def workspace_duplicate(req: WorkspaceEntryRequest) -> dict[str, str]:
        root = await workspace_root(req.project)
        async with workspace_write_lock:
            source = await workspace_call(workspace.workspace_path, root, req.path, write=True)
            return {"name": await workspace_call(workspace.duplicate, source)}

    @app.post("/workspace/delete")
    async def workspace_delete(req: WorkspaceEntryRequest) -> dict[str, bool]:  # `trashed`: False = removed for good (FSG-19)
        root = await workspace_root(req.project)
        async with workspace_write_lock:  # like move, duplicate and save: a delete must not cross a save (REV-026)
            target = await workspace_call(workspace.workspace_path, root, req.path, write=True)
            trashed = await workspace_call(workspace.delete, target)
        return {"ok": True, "trashed": bool(trashed)}

    def browsable_roots() -> list[Path]:
        """Where the project picker may look: the personal folder and the configured project folders."""
        configured = [Path(d).expanduser().resolve() for d in cfg_mgr.config.projects_dirs if str(d).strip()]
        return [Path.home().resolve(), *configured]

    def browsable(folder: Path, opened: list[Path] | None = None) -> bool:
        """Inside a browsable root, and no hidden or protected folder on the way (REV-024).

        `opened` adds the projects already opened: one outside the personal folder must not leave the picker empty.
        """
        for root in [*browsable_roots(), *(opened or [])]:
            if folder == root or is_within(folder, root):
                hidden = any(part.startswith(".") for part in folder.relative_to(root).parts)
                return not hidden and not is_protected(folder)
        return False

    @app.get("/fs/browse")
    async def fs_browse(request: Request, path: str | None = Query(default=None)) -> dict[str, Any]:
        if (request.scope.get("loro_auth") or {}).get("scope") == "readonly":
            raise HTTPException(status_code=403, detail="Read-only device")
        async with state_lock:
            state = load_state()
        base = Path(path or state.get("workdir") or Path.home()).expanduser()
        resolved = base.resolve() if base.is_dir() else Path.home().resolve()
        opened = await opened_roots()
        if not browsable(resolved, opened):
            raise HTTPException(status_code=403, detail="This folder cannot be browsed.")

        def _scan() -> list[dict[str, Any]]:
            items: list[dict[str, Any]] = []
            try:
                for entry in sorted(resolved.iterdir(), key=lambda p: p.name.lower()):
                    if entry.is_dir() and not entry.name.startswith(".") and not is_protected(entry):
                        items.append({
                            "name": entry.name,
                            "path": str(entry),
                            "is_git": (entry / ".git").exists(),
                        })
            except PermissionError:
                pass
            return items[:200]

        try:
            dirs = await asyncio.wait_for(asyncio.to_thread(_scan), timeout=4.0)
        except TimeoutError:
            dirs = []
        parent = str(resolved.parent) if resolved.parent != resolved and browsable(resolved.parent, opened) else None
        return {
            "current_path": str(resolved),
            "parent_path": parent,
            "dirs": dirs,
        }

    @app.post("/fs/folder")
    async def fs_new_folder(req: FolderCreateRequest) -> dict[str, str]:
        """A new folder from the project picker, with `git init` if asked: only where the picker can look (REV-025)."""
        parent = Path(req.parent).expanduser()
        if not parent.is_dir() or not browsable(parent.resolve(), await opened_roots()):
            raise HTTPException(status_code=403, detail="A folder cannot be created here.")
        try:
            path = await asyncio.to_thread(workspace.create_folder, parent, req.name, req.git)
        except FileExistsError as exc:
            raise HTTPException(status_code=409, detail="A folder with that name already exists") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"path": path}

    @app.get("/fs/files")
    async def fs_files(
        workdir: str | None = Query(default=None),
        q: str = Query(default=""),
        limit: int = Query(default=40, ge=1, le=120),
    ) -> dict[str, Any]:
        target_dir = await _resolve_git_workdir(workdir)
        if not target_dir.is_dir():
            return {"files": []}
        q_low = q.strip().lower()
        skip_dirs = {".git", "node_modules", ".gradle", "build", "dist", "__pycache__", ".venv", ".idea"}

        def _walk_files() -> list[str]:
            matches: list[str] = []
            for root, dirnames, filenames in os.walk(target_dir):
                dirnames[:] = [d for d in sorted(dirnames) if d not in skip_dirs and not d.startswith(".")]
                for fname in sorted(filenames):
                    if fname.startswith("."):
                        continue
                    rel = os.path.relpath(os.path.join(root, fname), str(target_dir))
                    if not q_low or q_low in rel.lower():
                        matches.append(rel)
                        if len(matches) >= limit:
                            return matches
            return matches

        try:
            files = await asyncio.wait_for(asyncio.to_thread(_walk_files), timeout=3.0)
        except TimeoutError:
            files = []
        return {"files": files}

    @app.get("/fs/artifact")
    async def fs_artifact(request: Request, path: str = Query(...)) -> dict[str, Any]:
        """A text file an agent names: from the engines' artifact folders and opened projects only.

        Never the whole personal folder (the default workdir out of the box): a read-only device must not
        be able to read notes or settings outside the projects (REV-023).
        """
        p = Path(path).expanduser().resolve()
        home = Path.home().resolve()
        allowed_roots = [
            home / ".gemini/antigravity-cli/brain",
            home / ".gemini/antigravity/brain",
            cfg_mgr.data_dir / "worktrees",
            cfg_mgr.data_dir / "copies",
            *await opened_roots(),
        ]
        if not any(is_within(p, r) for r in allowed_roots) or is_protected(p):
            raise HTTPException(status_code=403, detail="Artifact path not allowed")
        # `.git/config` holds remotes with tokens; a device that only looks gets no `.env` or keys either.
        if any(part.casefold() == ".git" for part in p.parts) or (_read_only(request) and workspace.looks_secret(p)):
            raise HTTPException(status_code=403, detail="Artifact path not allowed")
        if not p.is_file():
            raise HTTPException(status_code=404, detail="Artifact not found")

        def _read() -> str:  # only what is returned, not the whole file
            with p.open("rb") as handle:
                return handle.read(ARTIFACT_CHARS * 4).decode("utf-8", errors="replace")[:ARTIFACT_CHARS]

        return {"path": str(p), "name": p.name, "content": await asyncio.to_thread(_read)}

    @app.get("/fs/image")
    async def fs_image(path: str = Query(...), project: str | None = Query(default=None)) -> FileResponse:
        """An image an agent or the explorer names, for the full-screen viewer: only from opened projects, uploads and /tmp."""
        async with state_lock:
            state = load_state()
        cfg = cfg_mgr.config
        wanted = Path(path).expanduser()
        if not wanted.is_absolute():
            wanted = Path(project or state.get("workdir") or cfg.default_workdir).expanduser() / wanted
        target = wanted.resolve()
        home = Path.home().resolve()
        roots = await opened_roots()  # never the whole personal folder or disk
        roots += [home / ".gemini/antigravity-cli/brain", home / ".gemini/antigravity/brain",
                  cfg_mgr.data_dir / "worktrees", cfg_mgr.data_dir / "copies"]
        if os.name == "posix":  # screenshots and test captures an agent saves there and then looks at (images only)
            roots.append(Path("/tmp").resolve())
        uploaded = target.parent == get_temp_dir().resolve() and target.name.startswith(UPLOAD_PREFIX)
        allowed = uploaded or any(is_within(target, root) for root in roots)
        if target.suffix.lower() not in VIEWABLE_IMAGES or not allowed or is_protected(target):
            raise HTTPException(status_code=403, detail="This image cannot be shown.")
        if not target.is_file():
            raise HTTPException(status_code=404, detail="File not found")
        return FileResponse(path=str(target))
