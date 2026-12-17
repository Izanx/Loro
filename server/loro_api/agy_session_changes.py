"""Antigravity session edits, diffs and file restoration."""

from __future__ import annotations

import difflib
import json
import os
import subprocess
from pathlib import Path
from typing import Any

from . import i18n
from .agy_transcripts import _find_transcript_path
from .diff_limit import truncate_diff
from .protected_paths import is_protected, is_within
from .workspace import move_to_trash


def _collect_session_edits(conversation_id: str) -> dict[str, list[dict[str, Any]]]:
    """Collect chronological edit_file/write_file operations per file path from transcript_full.jsonl."""
    transcript = _find_transcript_path(conversation_id, full=True)
    if transcript is None:
        return {}

    per_file: dict[str, list[dict[str, Any]]] = {}
    try:
        for raw_line in transcript.read_text(encoding="utf-8", errors="replace").splitlines():
            raw_line = raw_line.strip()
            if not raw_line or ('"edit_file"' not in raw_line and '"write_file"' not in raw_line):
                continue
            try:
                entry = json.loads(raw_line)
            except json.JSONDecodeError:
                continue
            for tc in entry.get("tool_calls") or []:
                name = (tc.get("name") or "").strip()
                args = tc.get("args") or {}
                if not isinstance(args, dict):
                    continue
                fpath = str(args.get("Path") or "").strip()
                if not fpath:
                    continue
                if name == "edit_file":
                    edits_raw = args.get("Edits")
                    if isinstance(edits_raw, str):
                        try:
                            edits_raw = json.loads(edits_raw)
                        except json.JSONDecodeError:
                            edits_raw = None
                    if isinstance(edits_raw, list) and edits_raw:
                        for ed in edits_raw:
                            if isinstance(ed, dict) and "Target" in ed and "Replacement" in ed:
                                per_file.setdefault(fpath, []).append({
                                    "op": "edit",
                                    "target": str(ed["Target"]),
                                    "replacement": str(ed["Replacement"]),
                                })
                    elif "Target" in args and "Replacement" in args:
                        per_file.setdefault(fpath, []).append({
                            "op": "edit",
                            "target": str(args["Target"]),
                            "replacement": str(args["Replacement"]),
                        })
                elif name == "write_file":
                    per_file.setdefault(fpath, []).append({
                        "op": "write",
                        "content": str(args.get("Content") or ""),
                    })
    except Exception:
        pass
    return per_file


def _head_text(path: Path, workdir: str | None) -> str | None:
    """The committed content of `path` when Git knows it, else None (a new file, or no repository).

    The transcript cannot tell a file agy created from one it rewrote with `write_file`: a file Git has
    committed existed before the session.
    """
    cwd = Path(workdir).expanduser().resolve() if workdir else path.parent
    try:
        rel = os.path.relpath(path.resolve(), cwd)
        done = subprocess.run(
            ["git", "-C", str(cwd), "-c", "core.fsmonitor=false", "show", f"HEAD:./{rel}"],
            capture_output=True, timeout=15,
        )
        if done.returncode == 0:
            return done.stdout.decode("utf-8")
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def _reconstruct_before_content(
    current_text: str, ops: list[dict[str, Any]], head_text: str | None = None,
) -> tuple[str, bool]:
    """Reconstruct file content before session ops. Returns (before_text, is_new_file).

    `head_text` is what Git has committed for the file, when it has anything: a first `write_file` then
    rewrote an existing file instead of creating one.
    """
    if not ops:
        return current_text, False
    if ops[0]["op"] == "write" and len(ops) == 1:
        return (head_text, False) if head_text is not None else ("", True)
    text = current_text
    created_in_session = ops[0]["op"] == "write" and head_text is None
    for op in reversed(ops):
        if op["op"] == "edit":
            repl = op["replacement"]
            tgt = op["target"]
            if repl and text.count(repl) == 1:  # not at the first occurrence of a text that may be elsewhere too
                text = text.replace(repl, tgt, 1)
        elif op["op"] == "write":
            return (head_text, False) if head_text is not None else ("", True)
    return text, created_in_session


def get_session_changes(
    conversation_id: str,
    workdir: str | None = None,
    approved_paths: set[str] | None = None,
    target_path: str | None = None,
) -> dict[str, Any]:
    """Build session-level file list and unified diffs from Antigravity transcript (works without Git)."""
    if not conversation_id:
        return {"files": [], "diff": ""}
    per_file = _collect_session_edits(conversation_id)
    if not per_file:
        return {"files": [], "diff": ""}

    approved_set = approved_paths or set()
    base_dir = Path(workdir).expanduser().resolve() if workdir else None
    files: list[dict[str, Any]] = []
    diffs: list[str] = []

    norm_target: str | None = None
    if target_path:
        try:
            tp = Path(target_path).expanduser()
            if not tp.is_absolute() and base_dir is not None:
                tp = base_dir / tp
            norm_target = str(tp.resolve())
        except Exception:
            norm_target = target_path

    for fpath, ops in per_file.items():
        p_obj = Path(fpath).expanduser()
        try:
            resolved = str(p_obj.resolve())
        except Exception:
            resolved = fpath
        rel_label = fpath
        if base_dir is not None:
            try:
                rel_label = os.path.relpath(resolved, str(base_dir))
                if rel_label.startswith(".."):
                    rel_label = p_obj.name
            except Exception:
                rel_label = p_obj.name
        else:
            rel_label = p_obj.name

        is_approved = (fpath in approved_set) or (resolved in approved_set)
        current_text = ""
        if p_obj.is_file():
            try:
                current_text = p_obj.read_text(encoding="utf-8", errors="replace")
            except Exception:
                current_text = ""

        head_text = _head_text(p_obj, workdir) if ops[0]["op"] == "write" else None
        before_text, is_new = _reconstruct_before_content(current_text, ops, head_text)

        # Skip files whose content currently matches before_text (already reverted)
        if current_text == before_text and not is_new:
            continue
        if is_new and not p_obj.is_file():
            continue

        files.append({
            "path": resolved,
            "display_path": rel_label,
            "status": "A" if is_new else "M",
            "approved": is_approved,
            "source": "session",
        })

        should_include = (norm_target is None and not is_approved) or (
            norm_target is not None and (resolved == norm_target or fpath == target_path or rel_label == target_path)
        )
        if should_include:
            from_name = "/dev/null" if is_new else f"a/{rel_label}"
            to_name = f"b/{rel_label}"
            udiff = list(
                difflib.unified_diff(
                    before_text.splitlines(),
                    current_text.splitlines(),
                    fromfile=from_name,
                    tofile=to_name,
                    lineterm="",
                )
            )
            if udiff:
                diffs.append("\n".join(udiff))

    combined = "\n\n".join(diffs)
    return {"files": files, "diff": truncate_diff(combined)}


def revert_session_file_changes(conversation_id: str, target_path: str, workdir: str | None = None) -> tuple[bool, str]:
    """Revert AI edits on a file using transcript_full.jsonl (works without Git)."""
    per_file = _collect_session_edits(conversation_id)
    if not per_file:
        return False, i18n.t("No changes of this session were found to revert")

    base_dir = Path(workdir).expanduser().resolve() if workdir else None
    tp = Path(target_path).expanduser()
    if not tp.is_absolute() and base_dir is not None:
        tp = base_dir / tp
    try:
        norm_target = str(tp.resolve())
    except Exception:
        norm_target = target_path

    matched_key = None
    for fpath in per_file:
        try:
            res = str(Path(fpath).expanduser().resolve())
        except Exception:
            res = fpath
        if res == norm_target or fpath == target_path:
            matched_key = fpath
            break

    if not matched_key:
        return False, i18n.t("That file has no changes recorded in this conversation")

    ops = per_file[matched_key]
    p_obj = Path(matched_key).expanduser()
    if not p_obj.is_absolute() and base_dir is not None:
        p_obj = base_dir / p_obj
    # The transcript names any path: only a file inside the project and not a protected one is touched.
    if base_dir is None or not is_within(p_obj.resolve(), base_dir) or is_protected(p_obj):
        return False, i18n.t("That file is outside the project, so Loro does not change it")
    head_text = _head_text(p_obj, workdir) if ops[0]["op"] == "write" else None
    if ops[0]["op"] == "write":
        if not p_obj.is_file():
            return False, i18n.t("The file no longer exists")
        if head_text is not None:  # agy rewrote a file that was already there: back to what is committed
            p_obj.write_bytes(head_text.encode("utf-8"))
            return True, i18n.t("Session changes reverted in {}", p_obj.name)
        if not move_to_trash(p_obj):  # created in the session, as far as the transcript says: never a hard delete
            return False, i18n.t("Loro could not move {} to the Trash. Remove it by hand if you do not want it.", p_obj.name)
        return True, i18n.t("File created in the session moved to the Trash: {}", p_obj.name)

    if not p_obj.is_file():
        return False, i18n.t("The file does not exist on disk")

    try:
        current_text = p_obj.read_bytes().decode("utf-8")  # bytes, so line endings and content survive
    except UnicodeDecodeError:
        return False, i18n.t("The changes could not be reverted automatically (the file was changed by hand)")
    before_text, _ = _reconstruct_before_content(current_text, ops)
    if before_text == current_text:
        return False, i18n.t("The changes could not be reverted automatically (the file was changed by hand)")

    p_obj.write_bytes(before_text.encode("utf-8"))
    return True, i18n.t("Session changes reverted in {}", p_obj.name)
