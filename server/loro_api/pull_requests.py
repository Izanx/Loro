"""CAP-16: the pull request of a project's branch, its CI checks and the buttons to create and merge it, through GitHub's `gh`."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from . import i18n

GH_SECONDS = 40
MERGE_METHODS = ("squash", "merge", "rebase")
_PASSED = {"SUCCESS", "NEUTRAL", "SKIPPED"}
_FAILED = {"FAILURE", "ERROR", "TIMED_OUT", "CANCELLED", "STARTUP_FAILURE", "ACTION_REQUIRED"}


class PullRequestError(RuntimeError):
    """What went wrong, in words the user can act on."""


def _gh(root: Path, *args: str) -> str:
    gh = shutil.which("gh")
    if gh is None:
        raise PullRequestError(i18n.t("Install GitHub's gh on the computer and sign in with gh auth login to use pull requests."))
    try:
        done = subprocess.run([gh, *args], cwd=root, capture_output=True, timeout=GH_SECONDS, text=True, encoding="utf-8", errors="replace", env=None)
    except subprocess.TimeoutExpired as exc:
        raise PullRequestError(i18n.t("GitHub did not answer in time.")) from exc
    except OSError as exc:
        raise PullRequestError(str(exc)) from exc
    if done.returncode != 0:
        raise PullRequestError((done.stderr or done.stdout).strip()[:500] or i18n.t("GitHub refused the request."))
    return done.stdout


def check_state(check: dict[str, Any]) -> str:
    """«passed», «failed» or «pending» for one entry of `statusCheckRollup` (a check run or a commit status)."""
    result = str(check.get("conclusion") or check.get("state") or "").upper()
    if result in _PASSED:
        return "passed"
    if result in _FAILED:
        return "failed"
    return "pending"


def summarize(raw: dict[str, Any]) -> dict[str, Any]:
    checks = [{"name": str(c.get("name") or c.get("context") or "?"), "state": check_state(c), "url": str(c.get("detailsUrl") or c.get("targetUrl") or "")}
              for c in raw.get("statusCheckRollup") or [] if isinstance(c, dict)]
    states = {c["state"] for c in checks}
    overall = "failed" if "failed" in states else "pending" if "pending" in states else "passed" if checks else "none"
    return {
        "number": raw.get("number"), "title": str(raw.get("title") or ""), "state": str(raw.get("state") or "").lower(),
        "url": str(raw.get("url") or ""), "branch": str(raw.get("headRefName") or ""), "base": str(raw.get("baseRefName") or ""),
        "mergeable": str(raw.get("mergeable") or "").lower(), "draft": bool(raw.get("isDraft")),
        "checks": checks, "checks_state": overall,
    }


def remote_host(root: Path) -> str:
    """The host of the project's remote (`origin`, or the first one): «github.com», «gitlab.com», a Gitea of their own…
    Empty when there is no remote."""
    try:
        names = subprocess.run(["git", "remote"], cwd=root, capture_output=True, timeout=10, text=True, encoding="utf-8", errors="replace").stdout.split()
        if not names:
            return ""
        url = subprocess.run(["git", "remote", "get-url", "origin" if "origin" in names else names[0]],
                             cwd=root, capture_output=True, timeout=10, text=True, encoding="utf-8", errors="replace").stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""
    match = re.match(r"^(?:[a-z+]+://)?(?:[^@/]+@)?([^/:]+)", url, re.IGNORECASE)
    return match.group(1).lower() if match else ""


def _not_supported(host: str) -> dict[str, Any] | None:
    """Pull requests go through GitHub's `gh`. Another server (GitLab, Gitea…) or no remote at all: say so, do not ask to install gh."""
    if not host:
        return {"available": False, "pr": None, "message": i18n.t("This project has no remote repository, so there are no pull requests.")}
    if host != "github.com" and not host.endswith(".github.com"):
        return {"available": False, "pr": None, "message": i18n.t("Pull requests only work with GitHub repositories for now. This project uses {}.", host)}
    return None


def status(root: Path) -> dict[str, Any]:
    """The open pull request of the current branch ({"pr": None} when there is none) or why `gh` cannot say."""
    other = _not_supported(remote_host(root))
    if other is not None:
        return other
    if shutil.which("gh") is None:
        return {"available": False, "pr": None, "message": i18n.t("Install GitHub's gh on the computer and sign in with gh auth login to use pull requests.")}
    fields = "number,title,state,url,headRefName,baseRefName,mergeable,isDraft,statusCheckRollup"
    try:
        return {"available": True, "pr": summarize(json.loads(_gh(root, "pr", "view", "--json", fields) or "{}"))}
    except PullRequestError as exc:
        if "no pull requests found" in str(exc).lower():
            return {"available": True, "pr": None}
        return {"available": True, "pr": None, "message": str(exc)}
    except ValueError:
        return {"available": True, "pr": None}


def create(root: Path, title: str, body: str) -> dict[str, Any]:
    _gh(root, *(["pr", "create", "--title", title.strip(), "--body", body] if title.strip() else ["pr", "create", "--fill"]))
    return status(root)


def merge(root: Path, method: str) -> str:
    if method not in MERGE_METHODS:
        raise PullRequestError(i18n.t("Choose how to merge: squash, merge or rebase."))
    return _gh(root, "pr", "merge", f"--{method}").strip() or i18n.t("Merged")
