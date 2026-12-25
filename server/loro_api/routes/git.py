"""Diffs of a project and of a conversation, and every Git action of the Repository tab."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query

from .. import (
    diffstat,
    git_extras,
    git_graph,
    i18n,
    one_shot,
    pull_requests,
    turn_changes,
    workspace,
)
from ..diff_limit import truncate_diff
from ..engines import get_session_changes, revert_session_file_changes
from ..git_extras import PLAIN_DIFF
from ..git_workspace import commit_rows, status_files
from ..project_access import workspace_call
from ..protected_paths import is_home_or_above, is_protected
from ..schemas import (
    GitBranchAtRequest,
    GitBranchDeleteRequest,
    GitBranchRequest,
    GitCommitRequest,
    GitHunkRequest,
    GitRemoteRequest,
    GitRevertRequest,
    GitStageRequest,
    GitStashRequest,
    GitWorkdirRequest,
    GitWorktreeRequest,
    PullRequestCreate,
    PullRequestMerge,
    SessionDiffActionRequest,
    TurnRestoreRequest,
)
from ..server_shared import BUSY_MESSAGE, T
from .context import ServerContext

logger = logging.getLogger("loro-api")

UNTRACKED_PREVIEW_LINES = 300  # the lines of a new file the diff shows


def register(app: FastAPI, ctx: ServerContext) -> None:
    _git_toplevel = ctx._git_toplevel
    _resolve_git_workdir = ctx._resolve_git_workdir
    _run_git_cmd = ctx._run_git_cmd
    adapter_for = ctx.adapter_for
    cfg_mgr = ctx.cfg_mgr
    ensure_registered_project = ctx.ensure_registered_project
    get_adapter = ctx.get_adapter
    load_state = ctx.load_state
    patch_adapter = ctx.patch_adapter
    save_state = ctx.save_state
    slots = ctx.slots
    state_lock = ctx.state_lock
    helper = getattr(ctx, "helper", None)

    async def conversation_worked_in(conversation_id: str, directory: Path) -> bool:
        """Reading only (SEG-04): a conversation's changes can be seen even if its folder was never opened here."""
        root = directory.expanduser().resolve()
        if is_protected(root) or is_home_or_above(root):
            return False
        async with state_lock:
            state = load_state()
        try:
            found = await get_adapter(state.get("engine")).conversation_workdir(cfg_mgr.config, conversation_id)
        except (OSError, RuntimeError, ValueError):
            return False
        return bool(found) and Path(str(found)).expanduser().resolve() == root

    @app.get("/diff")
    async def project_diff(
        workdir: str | None = Query(default=None),
        path: str | None = Query(default=None),
        conversation_id: str | None = Query(default=None),
        source: str | None = Query(default=None),
        git_scope: str = Query(default="combined", pattern="^(combined|index|worktree)$"),
        engine: str | None = Query(default=None),
        session_scope: str = Query(default="all", pattern="^(all|last)$"),
    ) -> dict[str, Any]:
        result = await _project_diff(workdir, path, conversation_id, source, git_scope, engine, session_scope)
        # Each file the diff covers says how many lines it adds and removes (the clients' file lists show it).
        result["files"] = diffstat.annotate(list(result.get("files") or []), str(result.get("diff") or ""))
        if result.get("workdir"):
            result["files"] = await asyncio.to_thread(diffstat.count_untracked, result["files"], str(result["workdir"]))
        # A turn at work: its changes so far are the last turn (the clients call it «Current turn»).
        result["turn_running"] = turn_changes.is_running(conversation_id or "")
        if "session_files" in result:
            result["session_files"] = diffstat.annotate(list(result.get("session_files") or []), str(result.get("session_diff") or ""))
        return result

    async def _project_diff(
        workdir: str | None,
        path: str | None,
        conversation_id: str | None,
        source: str | None,
        git_scope: str,
        engine: str | None = None,
        session_scope: str = "all",
    ) -> dict[str, Any]:
        async with state_lock:
            state = load_state()
        wanted = Path(workdir or state.get("workdir") or cfg_mgr.config.default_workdir)
        imported = False
        try:
            target_dir = await ensure_registered_project(wanted)
        except HTTPException:
            imported = True
            if not conversation_id or not await conversation_worked_in(conversation_id, wanted):
                raise
            target_dir = wanted.expanduser().resolve()
        cid = conversation_id or state.get("conversation_id") or ""
        approved_map = state.get("approved_session_changes") or {}
        approved_set = set(approved_map.get(cid) or [])

        session_res: dict[str, Any] = {"files": [], "diff": ""}
        patch_error = ""
        patch_engine = patch_adapter(adapter_for(state, engine).engine_id)
        if session_scope == "last":
            # The last turn that changed something, whoever wrote each file: the project before and after it.
            session_res = await asyncio.to_thread(
                turn_changes.review, cfg_mgr.data_dir, cid, target_dir, path, approved_set, True) if cid else session_res
        elif cid and patch_engine is not None:
            rejected_set = set((state.get("rejected_codex_changes") or {}).get(cid) or [])
            try:
                patches = await patch_engine.read_session_patches(cfg_mgr.config, cid)
                session_res = patches.review(approved_set, rejected_set, path)
            except (RuntimeError, ValueError) as exc:
                patch_error = str(exc)  # an orchestration has no engine conversation: its turns may still fill it
        elif cid:
            session_res = await asyncio.to_thread(
                get_session_changes, cid, str(target_dir), approved_set, path
            )
        session_files = list(session_res.get("files") or [])
        session_diff = session_res.get("diff") or ""
        if cid and session_scope == "all":
            # What the engine did not report because it was written by commands.
            seen = {str(Path(f["path"]).resolve()) for f in session_files if f.get("path")}
            extra = await asyncio.to_thread(turn_changes.review, cfg_mgr.data_dir, cid, target_dir, path, approved_set)
            missing = [f for f in extra["files"] if str(Path(f["path"]).resolve()) not in seen]
            session_files += missing
            if missing and extra["diff"] and not session_diff:
                session_diff = extra["diff"]
        if patch_error and source == "session" and not session_files:
            raise HTTPException(status_code=502, detail=patch_error)

        if not target_dir.is_dir():
            return {
                "is_git": False,
                "workdir": str(target_dir),
                "files": session_files,
                "diff": session_diff,
                "session_files": session_files,
                "session_diff": session_diff,
                "diff_source": "session",
            }

        rc_root, _, _ = await _run_git_cmd(target_dir, "rev-parse", "--is-inside-work-tree", timeout=10)
        if rc_root == 0:
            toplevel = await _git_toplevel(target_dir)
            # An imported folder must not open up a repository that holds the personal folder or protected data.
            if imported and (is_protected(toplevel.resolve()) or is_home_or_above(toplevel)):
                rc_root = 1
            else:
                target_dir = toplevel
        git_path = path
        if git_path:
            try:
                p_obj = Path(git_path).expanduser()
                if p_obj.is_absolute():
                    git_path = os.path.relpath(str(p_obj.resolve()), str(target_dir.resolve()))
            except Exception:
                pass

        if rc_root != 0 or source == "session":
            return {
                "is_git": rc_root == 0,
                "workdir": str(target_dir),
                "files": session_files,
                "diff": session_diff,
                "session_files": session_files,
                "session_diff": session_diff,
                "diff_source": "session",
            }

        _, status_raw, _ = await _run_git_cmd(
            target_dir, "status", "--porcelain=v1", "-z", "--untracked-files=all", timeout=10,
        )
        files = status_files(status_raw)
        diff_args = [*PLAIN_DIFF]
        if git_scope == "index":
            diff_args.append("--cached")
        elif git_scope == "combined":
            diff_args.append("HEAD")
        if git_path:
            diff_args.extend(["--", git_path])
        rc_diff, diff_text, _ = await _run_git_cmd(target_dir, *diff_args, timeout=10)
        if rc_diff and git_scope == "combined":
            fallback = [*PLAIN_DIFF]
            if git_path:
                fallback.extend(["--", git_path])
            _, diff_text, _ = await _run_git_cmd(target_dir, *fallback, timeout=10)

        if not diff_text.strip() and git_path and git_scope != "index":
            # Check if it's an untracked file and render as added diff
            candidate = (target_dir / git_path).resolve()
            if candidate.is_relative_to(target_dir.resolve()) and candidate.is_file() and any(
                row["path"] == git_path and row["untracked"] for row in files
            ):
                try:
                    # Only the first lines are kept in memory; the rest is just counted (a big file stays cheap).
                    lines: list[str] = []
                    total = 0
                    with candidate.open(encoding="utf-8", errors="replace") as handle:
                        for total, line in enumerate(handle, start=1):
                            if total <= UNTRACKED_PREVIEW_LINES:
                                lines.append(line.rstrip("\r\n"))
                    diff_text = f"--- /dev/null\n+++ b/{git_path}\n@@ -0,0 +1,{len(lines)} @@\n" + "\n".join(
                        f"+{ln}" for ln in lines
                    )
                    if total > len(lines):  # say it is cut, and how much is left out (REV-035)
                        diff_text += "\n" + i18n.t("... [only the first {} of {} lines]", len(lines), total)
                except Exception:
                    pass

        diff_text = truncate_diff(diff_text)

        return {
            "is_git": True,
            "workdir": str(target_dir),
            "files": files,
            "diff": diff_text,
            "session_files": session_files,
            "session_diff": session_diff,
            "diff_source": "git",
        }

    @app.post("/diff/accept")
    async def accept_session_diff(req: SessionDiffActionRequest) -> dict[str, Any]:
        # C-20 (REV-033): the shared lock is held only to read the session and to save the result. The patches
        # and the turns' files are read without it, so /status and the other requests are not held up meanwhile.
        async with state_lock:
            state = load_state()
        cid = req.conversation_id or state.get("conversation_id") or ""
        if not cid:
            raise HTTPException(status_code=400, detail="No active conversation")
        workdir = req.workdir or state.get("workdir") or cfg_mgr.config.default_workdir
        patch_engine = patch_adapter(adapter_for(state, req.engine).engine_id)
        # What commands wrote during the turns: approved as it is now, so a later change asks again.
        project = Path(str(workdir)).expanduser()
        turn_keys = await asyncio.to_thread(turn_changes.approval_keys, cfg_mgr.data_dir, cid, project, req.path)
        # Keys of the engine's patches (or the paths to approve when no engine keeps patches), read unlocked.
        found: set[str] = set()
        if patch_engine is not None:
            try:
                patches = await patch_engine.read_session_patches(cfg_mgr.config, cid)
                found = patches.patch_keys(req.path)
            except (RuntimeError, ValueError) as exc:
                # An orchestration (or a turn the engine did not keep) has no engine conversation: what its
                # turns changed is still approved, so only fail when there is nothing at all.
                if not turn_keys:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
            else:
                if not found and not turn_keys:
                    raise HTTPException(
                        status_code=400,
                        detail=i18n.t("There are no changes of {} to approve.", patch_engine.display_name),
                    )
        elif req.path:
            found = {req.path, str(Path(req.path).expanduser().resolve())}
        else:
            res = await asyncio.to_thread(get_session_changes, cid, workdir)
            found = {f["path"] for f in res.get("files") or []}
        async with state_lock:
            # Read again: another request may have approved or discarded meanwhile. The result is merged into
            # that copy, so neither side's changes are lost or approved twice.
            state = load_state()
            rejected = set((state.get("rejected_codex_changes") or {}).get(cid) or []) if patch_engine is not None else set()
            approved_map = dict(state.get("approved_session_changes") or {})
            approved_list = sorted(set(approved_map.get(cid) or []) | set(turn_keys) | (found - rejected))
            approved_map[cid] = approved_list
            state["approved_session_changes"] = approved_map
            save_state(state)
        return {"ok": True, "approved_count": len(approved_list)}

    @app.post("/diff/reject")
    async def reject_session_diff(req: SessionDiffActionRequest) -> dict[str, Any]:
        if not req.path:
            raise HTTPException(status_code=400, detail="A file path is required to discard")
        async with state_lock:
            folder = str(req.workdir or load_state().get("workdir") or cfg_mgr.config.default_workdir)
        if slots.project_busy(folder):
            raise HTTPException(status_code=409, detail=BUSY_MESSAGE)
        async with slots.maintenance:
            return await reject_idle_session_diff(req, req.path)

    async def reject_idle_session_diff(req: SessionDiffActionRequest, path: str) -> dict[str, Any]:
        # C-20 (REV-033): as with the approval, the lock is held only to read and to save; the patches are read
        # and the file restored without it. The caller holds `slots.maintenance`, so no other discard runs meanwhile.
        async with state_lock:
            state = load_state()
        cid = req.conversation_id or state.get("conversation_id") or ""
        workdir = req.workdir or state.get("workdir") or cfg_mgr.config.default_workdir
        if not cid:
            raise HTTPException(status_code=400, detail="No active conversation")
        patch_engine = patch_adapter(adapter_for(state, req.engine).engine_id)
        if patch_engine is not None:
            approved = set((state.get("approved_session_changes") or {}).get(cid) or [])
            rejected = set((state.get("rejected_codex_changes") or {}).get(cid) or [])
            try:
                patches = await patch_engine.read_session_patches(cfg_mgr.config, cid)
                keys = await asyncio.to_thread(patches.reject, path, approved, rejected)
            except (RuntimeError, ValueError, OSError) as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            async with state_lock:
                # Shared by every patch-based engine; keys are unique per recorded patch. Merged into a fresh read.
                state = load_state()
                rejected_map = state.setdefault("rejected_codex_changes", {})
                rejected_map[cid] = sorted(set(rejected_map.get(cid) or []) | keys)
                save_state(state)
            return {
                "ok": True,
                "output": i18n.t("Changes of {} discarded in {}", patch_engine.display_name, Path(path).name),
            }
        ok, msg = await asyncio.to_thread(revert_session_file_changes, cid, path, workdir)
        if not ok:
            raise HTTPException(status_code=400, detail=msg)
        return {"ok": True, "output": msg}

    @app.post("/git/generate-commit")
    async def git_generate_commit(req: GitWorkdirRequest) -> dict[str, Any]:
        target_dir = await _resolve_git_workdir(req.workdir)
        if not target_dir.is_dir():
            raise HTTPException(status_code=400, detail="Invalid project folder")
        rc_root, _, _ = await _run_git_cmd(target_dir, "rev-parse", "--is-inside-work-tree", timeout=10)
        if rc_root != 0:
            raise HTTPException(status_code=400, detail="The current project is not a Git repository")

        status_raw = await require_git(target_dir, "diff", "--cached", "--name-status")
        if not status_raw.strip():
            raise HTTPException(status_code=400, detail="Stage the changes you want in the commit.")
        diff_raw = await require_git(target_dir, "diff", "--cached", "--stat")
        diff_patch = await require_git(target_dir, "diff", "--cached")

        context_text = f"Status:\n{status_raw.strip()}\n\nSummary:\n{diff_raw.strip()}\n\nDiff:\n{diff_patch[:9000]}"
        ai_prompt = (
            "Analyse these Git changes and answer ONLY with valid JSON with two keys: "
            "\"title\" (short Conventional Commits title, at most 72 characters, no final period) and "
            "\"description\" (concise '- ' bullet list explaining what changed and why). "
            f"Write both in {i18n.tr('Spanish', 'English')}. No markdown blocks or extra text.\n\n"
            + one_shot.data_block(context_text)
        )

        title = ""
        description = ""
        try:
            async with state_lock:
                state = load_state()
            # The conversation's engine and its model, read-only and without tools (REV-031); an engine that
            # cannot run that way is skipped and the default title below is used.
            engine, model = one_shot.session_engine_model(state, cfg_mgr.config)
            if helper is not None:  # the helper engine, when the owner set one and it can work now
                engine, model = await helper.pick(engine, model)
            raw_reply = await one_shot.ask_without_tools(cfg_mgr.config, engine, model, ai_prompt)
            # Strip optional markdown code fences
            if raw_reply.startswith("```"):
                raw_reply = re.sub(r"^```[a-zA-Z]*\n?", "", raw_reply).removesuffix("```").strip()
            start_idx = raw_reply.find("{")
            end_idx = raw_reply.rfind("}")
            if start_idx >= 0 and end_idx > start_idx:
                parsed = json.loads(raw_reply[start_idx : end_idx + 1])
                title = str(parsed.get("title") or "").strip()[:100]
                description = str(parsed.get("description") or "").strip()
        except Exception:
            pass

        if not title:
            # `--name-status` lines are "M\tpath" (or "R100\told\tnew"): the name is the last field.
            changed_names = [ln.split("\t")[-1].split("/")[-1] for ln in status_raw.splitlines() if "\t" in ln]
            preview = ", ".join(changed_names[:3])
            if len(changed_names) > 3:
                title = i18n.t("chore: update {} and {} more", preview, len(changed_names) - 3)[:72]
            else:
                title = i18n.t("chore: update {}", preview)[:72]
            description = "\n".join(f"- {ln.strip()}" for ln in status_raw.splitlines()[:12] if ln.strip())

        return {"ok": True, "title": title, "description": description}

    async def require_git(target: Path, *args: str) -> str:
        code, output, error = await _run_git_cmd(target, *args)
        if code:
            raise HTTPException(status_code=400, detail=(error or output).strip() or i18n.t("Git error."))
        return output

    @app.get("/git/workspace")
    async def git_workspace_status(workdir: str | None = None) -> dict[str, Any]:
        target = await _resolve_git_workdir(workdir)
        status = await require_git(target, "status", "--porcelain=v1", "-z", "--untracked-files=all")
        branch = await require_git(target, "branch", "--show-current")
        branches = await require_git(target, "for-each-ref", "--format=%(refname:short)", "refs/heads")
        _, history, _ = await _run_git_cmd(
            target, "log", "-z", "-20", "--format=%H%x00%an%x00%aI%x00%s"
        )
        return {
            "files": status_files(status), "branch": branch.strip(),
            "branches": branches.splitlines(), "history": commit_rows(history),
            **await asyncio.to_thread(git_extras.overview, target, copy_folders()),
        }

    def copy_folders() -> list[Path]:
        """Where Loro keeps the working copies it manages itself."""
        return [cfg_mgr.data_dir / name for name in ("worktrees", "copies")]

    async def git_change(target: Path, work: Callable[[], Any], moves_files: bool = True) -> Any:
        """Runs a Git change off the loop; one that rewrites files waits for the agent not to be in them."""
        try:
            if not moves_files:
                return await asyncio.to_thread(work)
            if slots.project_busy(str(target)):
                raise HTTPException(status_code=409, detail="Wait for the agent to finish before changing the files.")
            async with slots.maintenance:
                return await asyncio.to_thread(work)
        except git_extras.StaleDiff as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except git_extras.GitError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/git/remote")
    async def git_remote(req: GitRemoteRequest) -> dict[str, Any]:
        target = await _resolve_git_workdir(req.workdir)
        work = git_extras.pull if req.action == "pull" else git_extras.fetch
        return {"ok": True, "output": await git_change(target, lambda: work(target), req.action == "pull")}

    @app.post("/git/stash")
    async def git_stash(req: GitStashRequest) -> dict[str, Any]:
        target = await _resolve_git_workdir(req.workdir)
        output = await git_change(
            target, lambda: git_extras.stash(target, req.action, req.ref, req.id), req.action != "drop")
        return {"ok": True, "output": output}

    @app.post("/git/hunk")
    async def git_hunk(req: GitHunkRequest) -> dict[str, bool]:
        target = (await _resolve_git_workdir(req.workdir)).resolve()
        await workspace_call(workspace.workspace_path, target, req.path, write=req.action == "discard")
        await git_change(target, lambda: git_extras.apply_hunk(target, req.path, req.hunk, req.action),
                         req.action == "discard")
        return {"ok": True}

    @app.post("/git/worktree")
    async def git_worktree(req: GitWorktreeRequest) -> dict[str, Any]:
        target = await _resolve_git_workdir(req.workdir)
        if req.action == "add":
            return {"ok": True, "path": await git_change(
                target, lambda: git_extras.add_worktree(target, req.branch), False)}
        if slots.project_busy(req.path):
            raise HTTPException(status_code=409, detail="Wait for the agent to finish before changing the files.")
        await git_change(target, lambda: git_extras.remove_worktree(target, req.path, copy_folders()), False)
        return {"ok": True, "path": req.path}

    @app.get("/git/commit-files")
    async def git_commit_files(commit: str, workdir: str | None = None) -> dict[str, list[str]]:
        if not re.fullmatch(r"[a-fA-F0-9]{7,64}", commit):
            raise HTTPException(status_code=400, detail="Invalid commit id.")
        target = await _resolve_git_workdir(workdir)
        raw = await require_git(target, "diff-tree", "--root", "--no-commit-id", "--name-only", "-r", "-z", commit)
        return {"paths": [path for path in raw.split("\0") if path]}

    @app.post("/git/stage")
    async def git_stage(req: GitStageRequest) -> dict[str, bool]:
        target = (await _resolve_git_workdir(req.workdir)).resolve()
        await workspace_call(workspace.workspace_path, target, req.path)
        if not req.path or req.path in (".", "./"):
            raise HTTPException(status_code=400, detail="Select a file.")
        if req.staged:
            await require_git(target, "--literal-pathspecs", "add", "--", req.path)
        else:
            has_head, _, _ = await _run_git_cmd(target, "rev-parse", "--verify", "HEAD")
            if has_head == 0:
                await require_git(target, "--literal-pathspecs", "restore", "--staged", "--", req.path)
            else:
                await require_git(target, "--literal-pathspecs", "rm", "--cached", "--", req.path)
        return {"ok": True}

    @app.post("/git/branch")
    async def git_branch(req: GitBranchRequest) -> dict[str, bool]:
        target = await _resolve_git_workdir(req.workdir)
        if not req.branch or req.branch.startswith("-"):
            raise HTTPException(status_code=400, detail="Invalid branch name.")
        await require_git(target, "check-ref-format", "--branch", req.branch)
        if slots.project_busy(str(target)):
            raise HTTPException(status_code=409, detail="Wait for the agent to finish before switching branch.")
        async with slots.maintenance:
            args = ["switch", "-c", req.branch] if req.create else ["switch", req.branch]
            await require_git(target, *args)
        return {"ok": True}

    # ----- «Repository» tab (REPO-2) -----

    async def git_read(work: Callable[[], T]) -> T:
        try:
            return await asyncio.to_thread(work)
        except git_extras.GitError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/git/history")
    async def git_history(workdir: str | None = None, limit: int = Query(default=200, ge=1, le=git_graph.MAX_COMMITS),
                          every_branch: bool = True) -> dict[str, Any]:
        target = await _resolve_git_workdir(workdir)
        return await git_read(lambda: git_graph.history(target, limit, every_branch))

    @app.get("/git/commit")
    async def git_commit_detail(commit: str, workdir: str | None = None) -> dict[str, Any]:
        target = await _resolve_git_workdir(workdir)
        return await git_read(lambda: git_graph.commit_detail(target, commit))

    @app.get("/git/commit-diff")
    async def git_commit_diff(commit: str, workdir: str | None = None, path: str = "") -> dict[str, str]:
        target = await _resolve_git_workdir(workdir)
        return {"diff": await git_read(lambda: git_graph.commit_diff(target, commit, path))}

    @app.get("/git/repository")
    async def git_repository(workdir: str | None = None) -> dict[str, Any]:
        target = await _resolve_git_workdir(workdir)
        return await git_read(lambda: git_graph.overview(target, copy_folders()))

    @app.post("/git/branch/at")
    async def git_branch_at(req: GitBranchAtRequest) -> dict[str, bool]:
        target = await _resolve_git_workdir(req.workdir)
        await git_change(target, lambda: git_graph.create_branch(target, req.name, req.commit, req.switch), req.switch)
        return {"ok": True}

    @app.post("/git/branch/delete")
    async def git_branch_delete(req: GitBranchDeleteRequest) -> dict[str, bool]:
        target = await _resolve_git_workdir(req.workdir)
        await git_change(target, lambda: git_graph.delete_branch(target, req.name), False)
        return {"ok": True}

    @app.post("/git/commit")
    async def git_commit(req: GitCommitRequest) -> dict[str, Any]:
        target_dir = await _resolve_git_workdir(req.workdir)
        title = (req.title or "").strip()
        if not title:
            raise HTTPException(status_code=400, detail="A commit title is required")
        staged = await require_git(target_dir, "diff", "--cached", "--name-only", "-z")
        if not staged:
            raise HTTPException(status_code=400, detail="Stage at least one file before committing.")

        commit_args = ["commit", "-m", title]
        desc = (req.description or "").strip()
        if desc:
            commit_args.extend(["-m", desc])
        rc_c, out_c, err_c = await _run_git_cmd(target_dir, *commit_args, timeout=120)  # FSG-22: a pre-commit hook (lint, tests) takes longer than 20 s
        if rc_c != 0:
            raise HTTPException(status_code=400, detail=(err_c or out_c).strip() or i18n.t("Could not create the commit"))

        _, hash_out, _ = await _run_git_cmd(target_dir, "rev-parse", "--short", "HEAD", timeout=10)
        pushed = False
        push_msg = ""
        if req.push:
            push = await asyncio.to_thread(git_extras.push_args, target_dir)
            rc_p, out_p, err_p = await _run_git_cmd(target_dir, *push, timeout=180)  # FSG-22: a big push or LFS
            pushed = rc_p == 0
            push_msg = (out_p or err_p).strip()
            if rc_p != 0:
                return {
                    "ok": True,
                    "hash": hash_out.strip(),
                    "pushed": False,
                    "push_error": git_extras.readable(push_msg) or i18n.t("Git push failed"),
                    "output": out_c.strip(),
                }
        return {
            "ok": True,
            "hash": hash_out.strip(),
            "pushed": pushed,
            "output": (out_c + ("\n" + push_msg if push_msg else "")).strip(),
        }

    @app.post("/git/push")
    async def git_push(req: GitWorkdirRequest) -> dict[str, Any]:
        target_dir = await _resolve_git_workdir(req.workdir)
        push = await asyncio.to_thread(git_extras.push_args, target_dir)
        rc, out, err = await _run_git_cmd(target_dir, *push, timeout=180)  # FSG-22: a big push or LFS
        if rc != 0:
            raise HTTPException(status_code=400, detail=git_extras.readable((err or out).strip()) or i18n.t("Git push failed"))
        return {"ok": True, "output": (out or err).strip() or i18n.t("Push done")}

    @app.get("/turns/checkpoints")
    async def turn_checkpoints(conversation_id: str, workdir: str | None = Query(default=None)) -> dict[str, Any]:
        """52: the turns of the conversation that changed the project, each a point the project can go back to."""
        target_dir = await _resolve_git_workdir(workdir)
        return {"checkpoints": await asyncio.to_thread(turn_changes.checkpoints, cfg_mgr.data_dir, conversation_id, target_dir),
                "turn_running": turn_changes.is_running(conversation_id)}

    @app.post("/turns/restore")
    async def turn_restore(req: TurnRestoreRequest) -> dict[str, Any]:
        """52: the project as it was before that turn (the state it has now is kept as a turn, so this can be undone)."""
        target_dir = await _resolve_git_workdir(req.workdir)
        try:
            # It rewrites files: not while another conversation or an orchestration works in the same project (FSG-12).
            restored: dict[str, Any] = await git_change(
                target_dir, lambda: turn_changes.restore(cfg_mgr.data_dir, req.conversation_id, target_dir, req.index))
            if restored.get("restored"):
                try:
                    await asyncio.to_thread(ctx.case_bank.mark_outcome, req.conversation_id, "reverted")
                except Exception:  # noqa: BLE001 - the restore is done: the record must not turn it into an error
                    logger.warning("The case bank could not note a restore", exc_info=True)
                ctx.learner.corrected(kind="restored", project=str(target_dir), engine="",
                                      conversation_id=req.conversation_id, reason=req.reason,
                                      files=[str(f) for f in restored.get("files") or []])
            return restored
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/git/pr")
    async def git_pull_request(workdir: str | None = Query(default=None)) -> dict[str, Any]:
        """CAP-16: the open pull request of the branch with its CI checks (reading only)."""
        target_dir = await _resolve_git_workdir(workdir)
        return await asyncio.to_thread(pull_requests.status, target_dir)

    @app.post("/git/pr")
    async def git_create_pull_request(req: PullRequestCreate) -> dict[str, Any]:
        target_dir = await _resolve_git_workdir(req.workdir)
        push = await asyncio.to_thread(git_extras.push_args, target_dir)
        rc, out, err = await _run_git_cmd(target_dir, *push, timeout=180)  # FSG-22: a big push or LFS
        if rc != 0:  # the branch has to be on GitHub first
            raise HTTPException(status_code=400, detail=git_extras.readable((err or out).strip()) or i18n.t("Git push failed"))
        try:
            return await asyncio.to_thread(pull_requests.create, target_dir, req.title, req.body)
        except pull_requests.PullRequestError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/git/pr/merge")
    async def git_merge_pull_request(req: PullRequestMerge) -> dict[str, Any]:
        target_dir = await _resolve_git_workdir(req.workdir)
        try:
            return {"ok": True, "output": await asyncio.to_thread(pull_requests.merge, target_dir, req.method)}
        except pull_requests.PullRequestError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/git/revert")
    async def git_revert(req: GitRevertRequest) -> dict[str, Any]:
        target_dir = await _resolve_git_workdir(req.workdir)
        rel_path = (req.path or "").strip()
        if not rel_path:
            raise HTTPException(status_code=400, detail="A file path is required")
        p_obj = Path(rel_path).expanduser()
        if p_obj.is_absolute():
            rel_path = os.path.relpath(str(p_obj.resolve()), str(target_dir.resolve()))
        target_dir = target_dir.resolve()
        candidate = await workspace_call(workspace.workspace_path, target_dir, rel_path, write=True)
        if not rel_path or rel_path == ".":
            raise HTTPException(status_code=400, detail="Select a file.")
        if slots.project_busy(str(target_dir)):  # it rewrites or deletes a file: not while an agent works in the project
            raise HTTPException(status_code=409, detail="Wait for the agent to finish before changing the files.")
        async with slots.maintenance:
            rc_tracked, _, _ = await _run_git_cmd(
                target_dir, "--literal-pathspecs", "ls-files", "--error-unmatch", "--", rel_path, timeout=10,
            )
            if rc_tracked != 0:
                if candidate.is_file():
                    await workspace_call(candidate.unlink)
                    return {"ok": True, "output": i18n.t("Untracked file removed: {}", rel_path)}
                raise HTTPException(status_code=404, detail="File not found")
            await require_git(target_dir, "--literal-pathspecs", "restore", "--worktree", "--", rel_path)
            return {"ok": True, "output": i18n.t("Unstaged changes discarded in {}", rel_path)}
