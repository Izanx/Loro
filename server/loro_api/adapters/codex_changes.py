"""Review successful file patches recorded by a local agent session (Codex or Claude Code)."""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import stat
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import i18n
from ..diff_limit import truncate_diff
from ..workspace import publish_new_file


def read_rollout_patches(path: Path) -> list[dict[str, Any]]:
    """Translate saved patch events that some Codex versions omit from turn history."""
    completed: dict[str, dict[str, Any]] = {}
    with path.open(encoding="utf-8", errors="replace") as rollout:
        for line in rollout:
            if '"FileChange"' not in line and '"patch_apply_end"' not in line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if record.get("type") != "event_msg":
                continue
            event = record["payload"]
            if event["type"] == "item_completed":
                item = event["item"]
                if item.get("type") != "FileChange" or item.get("status") != "completed":
                    continue
                patch_id = item["id"]
            elif event["type"] == "patch_apply_end" and event.get("success"):
                item = event
                patch_id = event["call_id"]
            else:
                continue
            changes = [
                {
                    "path": file_path,
                    "kind": {"type": change["type"], "movePath": change.get("move_path")},
                    "diff": change.get("unified_diff", change.get("content", "")),
                }
                for file_path, change in item.get("changes", {}).items()
            ]
            if changes:
                completed[patch_id] = {
                    "type": "fileChange",
                    "status": "completed",
                    "id": patch_id,
                    "changes": changes,
                }
    return list(completed.values())


@dataclass(frozen=True)
class CodexPatch:
    key: str
    kind: str
    diff: str
    move_to: str | None

    def display_diff(self, label: str) -> str:
        if self.kind == "update":
            destination = self.move_to or label
            return f"--- a/{label}\n+++ b/{destination}\n{self.diff}"
        added = self.kind == "add"
        lines = self.diff.splitlines()
        return "\n".join(
            difflib.unified_diff(
                [] if added else lines,
                lines if added else [],
                "/dev/null" if added else f"a/{label}",
                f"b/{label}" if added else "/dev/null",
                lineterm="",
            )
        )


class CodexChanges:
    def __init__(self, workdir: str, turns: list[dict[str, Any]]) -> None:
        self.workdir = Path(workdir)
        self.root = self.workdir.resolve()
        self.files: dict[Path, list[CodexPatch]] = {}
        self.moves: set[Path] = set()
        for turn in turns:
            for item in turn.get("items", []):
                if item.get("type") != "fileChange" or item.get("status") != "completed":
                    continue
                for change in item["changes"]:
                    path = self._project_path(change["path"])
                    if path is None:
                        continue
                    kind = change["kind"]
                    move_to = kind.get("movePath")
                    digest = hashlib.sha256(
                        json.dumps([item["id"], change], sort_keys=True).encode()
                    ).hexdigest()
                    self.files.setdefault(path, []).append(
                        CodexPatch(f"codex:{digest}", kind["type"], change["diff"], move_to)
                    )
                    if move_to:
                        self.moves.add(path)
                        destination = self._project_path(move_to)
                        if destination is not None:
                            self.moves.add(destination)

    def _project_path(self, value: str) -> Path | None:
        candidate = Path(value)
        if candidate.is_absolute() and candidate.is_relative_to(self.workdir):
            candidate = candidate.relative_to(self.workdir)
        path = Path(os.path.abspath(self.root / candidate))
        if path == self.root or not path.is_relative_to(self.root):
            return None
        return path

    def review(self, approved: set[str], rejected: set[str], target: str | None) -> dict[str, Any]:
        target_path = self._project_path(target) if target else None
        files = []
        diffs: list[str] = []
        for path, patches in self.files.items():
            visible = [patch for patch in patches if patch.key not in rejected]
            if not visible:
                continue
            pending = [patch for patch in visible if patch.key not in approved]
            label = path.relative_to(self.root).as_posix()
            status = "M"
            if any(patch.move_to for patch in visible):
                status = "R"
            elif visible[-1].kind == "delete":
                status = "D"
            elif visible[0].kind == "add":
                status = "A"
            files.append(
                {
                    "path": str(path),
                    "display_path": label,
                    "status": status,
                    "source": "session",
                    "approved": not pending,
                    "can_reject": bool(pending) and path not in self.moves,
                }
            )
            if target_path == path or not target:
                diffs.extend(
                    patch.display_diff(label) for patch in (pending or (visible if target else []))
                )
        diff = "\n\n".join(filter(None, diffs))
        return {"files": files, "diff": truncate_diff(diff)}

    def patch_keys(self, target: str | None) -> set[str]:
        if target:
            path = self._project_path(target)
            return {patch.key for patch in self.files.get(path, [])} if path else set()
        return {patch.key for patches in self.files.values() for patch in patches}

    def reject(self, target: str, approved: set[str], rejected: set[str]) -> set[str]:
        path = self._project_path(target)
        if path is None:
            raise ValueError(i18n.t("The file is outside this conversation's project."))
        pending = [
            patch for patch in self.files.get(path, []) if patch.key not in approved | rejected
        ]
        if not pending or path in self.moves:
            raise ValueError(i18n.t("That file has no pending changes that can be discarded."))

        before = _read_regular_file(path)
        # A file with only Windows line endings is reverted as if it had Unix ones (the agent's patch has them) and gets them back.
        # Only when every line has them: in a file with both kinds, converting would change lines nobody asked to revert.
        windows_endings = before is not None and b"\r\n" in before and b"\n" not in before.replace(b"\r\n", b"")
        after = before.replace(b"\r\n", b"\n") if windows_endings and before is not None else before
        for patch in reversed(pending):
            content = patch.diff.encode()
            if patch.kind == "update" and after is not None:
                after = _reverse_update(after, patch.diff)
            elif patch.kind == "add" and after == content:
                after = None
            elif patch.kind == "delete" and after is None:
                after = content
            else:
                raise ValueError(i18n.t("The file no longer matches the changes recorded by the agent."))

        if windows_endings and after is not None:
            after = after.replace(b"\n", b"\r\n")
        _replace_file(path, before, after)
        return {patch.key for patch in pending}


def _read_regular_file(path: Path) -> bytes | None:
    if path.resolve() != path or (path.exists() and not path.is_file()):
        raise ValueError(i18n.t("The file is no longer a regular project file."))
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def _reverse_update(content: bytes, diff: str) -> bytes:
    if not diff.startswith("@@ "):
        raise ValueError(i18n.t("The agent did not keep a patch that can be reverted for this file."))
    # Apply the recorded hunks to an isolated copy before touching the real file.
    patch = ("--- a/content\n+++ b/content\n" + diff.rstrip("\n") + "\n").encode()
    with tempfile.TemporaryDirectory(prefix="loro-codex-patch-") as directory:
        copy = Path(directory) / "content"
        copy.write_bytes(content)
        try:
            result = subprocess.run(
                ["git", "-c", "core.autocrlf=false", "apply", "--reverse", "--whitespace=nowarn", "--include=content"],  # Windows Git would turn LF into CRLF here
                cwd=directory,
                input=patch,
                capture_output=True,
                timeout=10,
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError(i18n.t("Could not revert the patch in time.")) from exc
        if result.returncode:
            raise ValueError(i18n.t("The patch conflicts with the current content of the file."))
        return copy.read_bytes()


def _replace_file(path: Path, before: bytes | None, after: bytes | None) -> None:
    if _read_regular_file(path) != before:
        raise ValueError(i18n.t("The file changed during the review. Load the changes again."))
    if after == before:
        return
    if after is None:
        path.unlink()
        return
    path.parent.mkdir(parents=True, exist_ok=True)  # the agent may have removed the folder too
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(after)
            handle.close()
            if before is not None:
                temp.chmod(stat.S_IMODE(path.stat().st_mode))
                os.replace(temp, path)
            else:
                publish_new_file(temp, path)
        finally:
            temp.unlink(missing_ok=True)
