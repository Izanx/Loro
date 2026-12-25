"""«Bots»: the three histories of each post, kept in `<data_dir>/team-history.json`.

- **Experience:** what each run did and what the owner did with it (applied, discarded and why, applied by itself).
  It is the post's, not its model's: a new model inherits it, and the post is reminded of it.
- **Performance by model:** runs, changes applied and discarded, failures and verified proofs, per model.
- **Authorised autonomy:** every change of where the post may apply by itself, who made it and for which model.

And the proposal: after `STREAK` runs in a row whose changes the owner applied in a folder, without discarding
any there, Loro proposes letting the post apply by itself in that folder. It only proposes; the owner decides.
"""

from __future__ import annotations

import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from . import team_posts
from .json_store import DictFile

STREAK = 5
KEEP_EXPERIENCE = 30
KEEP_AUTONOMY = 30
KEEP_SUMMARY = 160
BRIEF_RUNS = 5

# What happened to a run. «waiting»: its changes wait for the owner; «reported»: it only reported.
# «stopped»: its time limit; «cancelled»: the owner stopped it (it counts as a failure of nobody).
OUTCOMES = ("waiting", "applied", "applied_alone", "discarded", "reported", "failed", "stopped", "beyond", "cancelled")


def folder_of(path: str) -> str:
    """The zone of a changed file: its folder in the project ("" for a file at the top)."""
    return team_posts.zone(path.rsplit("/", 1)[0]) if "/" in path else ""


def _waiting(data: dict[str, Any], copy_id: str) -> tuple[str, dict[str, Any]] | None:
    """(post id, run) of the run that left this copy waiting for the owner."""
    for post_id, post in data.items():
        for run in reversed(post.get("experience") or []):
            if copy_id and run.get("copy") == copy_id and run.get("outcome") == "waiting":
                return str(post_id), run
    return None


def _now() -> str:
    return datetime.now().isoformat(timespec="minutes")



def used_tokens(usage: Any) -> int:
    """What a turn spent, from its `done` usage (engines name it differently; nothing known is 0)."""
    if not isinstance(usage, dict):
        return 0
    total = usage.get("total_tokens")
    if isinstance(total, (int, float)) and total > 0:
        return int(total)
    return sum(int(usage.get(key) or 0) for key in ("input_tokens", "output_tokens")
               if isinstance(usage.get(key), (int, float)))

class TeamHistory:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._file = DictFile(path)
        self._lock = threading.Lock()

    # ----- storage -----

    def _load(self) -> dict[str, Any]:
        return self._file.load()  # one bad reading must not stop the history until a restart

    def _save(self, data: dict[str, Any]) -> None:
        self._file.save(data, mode=0o600)

    @staticmethod
    def _post(data: dict[str, Any], post_id: str) -> dict[str, Any]:
        post: dict[str, Any] = data.setdefault(post_id, {})
        post.setdefault("experience", [])
        post.setdefault("models", {})
        post.setdefault("autonomy", [])
        post.setdefault("streaks", {})
        return post

    def of(self, post_id: str) -> dict[str, Any]:
        """The three histories of a post and its open proposal, newest first."""
        with self._lock:
            post = self._post(self._load(), post_id)
        return {"experience": list(reversed(post["experience"])), "models": post["models"],
                "autonomy": list(reversed(post["autonomy"])), "proposal": post.get("proposal")}

    def recent(self, limit: int = 10) -> dict[str, list[dict[str, Any]]]:
        """The last runs of every post, oldest first, in short: for the team's cards (a dot per run, today's spend)."""
        with self._lock:
            data = self._load()
        keys = ("at", "outcome", "tokens", "minutes", "files")
        return {str(post_id): [{key: run.get(key) for key in keys} for run in (post.get("experience") or [])[-limit:]]
                for post_id, post in data.items() if isinstance(post, dict)}

    def proposals(self) -> dict[str, dict[str, Any]]:
        """The open proposal of each post that has one."""
        with self._lock:
            data = self._load()
        return {str(post_id): post["proposal"] for post_id, post in data.items()
                if isinstance(post, dict) and post.get("proposal")}

    def forget(self, post_id: str) -> None:
        with self._lock:
            data = self._load()
            if data.pop(post_id, None) is not None:
                self._save(data)

    # ----- runs -----

    def ran(self, post_id: str, *, model: str, outcome: str, copy_id: str = "", conversation_id: str = "",
            files: list[str] | None = None, proof: dict[str, Any] | None = None, minutes: float = 0.0,
            summary: str = "", tokens: int = 0) -> None:
        """A run ended: its line of experience and its count for the model."""
        files = list(files or [])
        claims = (proof or {}).get("claims") or []
        verified = bool(claims) and all(c.get("state") == "verified" for c in claims) and not (proof or {}).get("warnings")
        with self._lock:
            data = self._load()
            post = self._post(data, post_id)
            post["experience"].append({
                "at": _now(), "model": model, "outcome": outcome if outcome in OUTCOMES else "failed",
                "copy": copy_id, "conversation": conversation_id, "files": len(files),
                "zones": sorted({folder_of(path) for path in files} - {""})[:team_posts.MAX_ZONES],
                "verified": verified, "summary": summary.strip()[:KEEP_SUMMARY], "reason": "",
                "minutes": round(max(0.0, minutes), 1), "tokens": max(0, int(tokens)),
            })
            del post["experience"][:-KEEP_EXPERIENCE]
            stats = post["models"].setdefault(model or "", {"runs": 0, "applied": 0, "discarded": 0, "failed": 0,
                                                            "verified": 0, "minutes": 0.0})
            stats["runs"] += 1
            stats["failed"] += outcome in ("failed", "stopped", "beyond")
            stats["verified"] += verified
            stats["minutes"] = round(stats["minutes"] + max(0.0, minutes), 1)
            stats["tokens"] = int(stats.get("tokens") or 0) + max(0, int(tokens))
            self._save(data)

    def measured(self, post_id: str, model: str, passed: int, runs: int) -> None:
        """A model comparison (block 11) measured this model with the post's project: its count goes to «By model»."""
        with self._lock:
            data = self._load()
            stats = self._post(data, post_id)["models"].setdefault(
                model or "", {"runs": 0, "applied": 0, "discarded": 0, "failed": 0, "verified": 0, "minutes": 0.0})
            stats["compared"] = int(stats.get("compared") or 0) + max(0, runs)
            stats["compared_passed"] = int(stats.get("compared_passed") or 0) + max(0, passed)
            self._save(data)

    def post_of_copy(self, copy_id: str) -> str:
        """The post whose run left this copy waiting, or ""."""
        with self._lock:
            found = _waiting(self._load(), copy_id)
        return found[0] if found else ""

    def resolved(self, copy_id: str, applied: bool, files: list[str], reason: str = "",
                 granted: list[str] | None = None) -> tuple[str, str] | None:
        """The owner applied or discarded what a post left in a copy. Returns (post id, folder) when that makes a
        proposal: STREAK applied runs in a row touching a folder, none discarded there, not granted, not declined
        since. The proposal is kept until the owner answers it."""
        with self._lock:
            data = self._load()
            found = _waiting(data, copy_id)
            if found is None:
                return None
            post_id, run = found
            post = self._post(data, post_id)
            run["outcome"] = "applied" if applied else "discarded"
            run["reason"] = reason.strip()[:KEEP_SUMMARY]
            folders = sorted({folder_of(path) for path in files} - {""}) or list(run.get("zones") or [])
            run["zones"] = folders[:team_posts.MAX_ZONES]
            stats = post["models"].setdefault(str(run.get("model") or ""), {"runs": 0, "applied": 0, "discarded": 0,
                                                                          "failed": 0, "verified": 0, "minutes": 0.0})
            stats["applied" if applied else "discarded"] += 1
            proposal = None
            for folder in folders:
                streak = post["streaks"].get(folder, 0) + 1 if applied else 0
                post["streaks"][folder] = streak
                if (applied and streak >= STREAK and proposal is None and not post.get("proposal")
                        and folder not in (granted or [])):
                    proposal = folder
            if proposal:
                post["proposal"] = {"zone": proposal, "at": _now(), "runs": post["streaks"][proposal],
                                    "model": str(run.get("model") or "")}
            self._save(data)
        return (post_id, proposal) if proposal else None

    def applied_alone(self, copy_id: str, files: list[str]) -> None:
        """The post applied what it left in its copy by itself, as the owner allowed."""
        with self._lock:
            data = self._load()
            found = _waiting(data, copy_id)
            if found is None:
                return
            post_id, run = found
            run["outcome"] = "applied_alone"
            run["zones"] = sorted({folder_of(path) for path in files} - {""})[:team_posts.MAX_ZONES] or run["zones"]
            stats = self._post(data, post_id)["models"].get(str(run.get("model") or ""))
            if stats is not None:
                stats["applied"] += 1
            self._save(data)

    def audited(self, copy_id: str, state: str, engine: str, maker: str, same_maker: bool, conversation: str) -> None:
        """What the auditor of another maker said about the changes a post left in this copy (block 14)."""
        with self._lock:
            data = self._load()
            found = _waiting(data, copy_id)
            if found is None:
                return
            found[1]["audit"] = {"state": state, "engine": engine, "maker": maker, "same_maker": same_maker,
                                 "conversation": conversation}
            self._save(data)

    # ----- autonomy -----

    def answered(self, post_id: str, accept: bool) -> dict[str, Any] | None:
        """The owner answered the proposal. Declined, that folder is not proposed again until another STREAK runs."""
        with self._lock:
            data = self._load()
            post = self._post(data, post_id)
            proposal: dict[str, Any] | None = post.pop("proposal", None)
            if proposal and not accept:
                post["streaks"][proposal["zone"]] = 0
            self._save(data)
        return proposal

    def autonomy_changed(self, post_id: str, before: list[str], after: list[str], model: str, by: str) -> None:
        """A line of authorised autonomy: what changed, for which model, and who did it (owner, proposal, model_gone)."""
        if before == after and by == "owner":
            return
        with self._lock:
            data = self._load()
            post = self._post(data, post_id)
            post["autonomy"].append({"at": _now(), "added": [z for z in after if z not in before],
                                     "removed": [z for z in before if z not in after], "zones": after,
                                     "model": model, "by": by})
            del post["autonomy"][:-KEEP_AUTONOMY]
            if post.get("proposal") and post["proposal"]["zone"] in after:
                post.pop("proposal")
            self._save(data)

    # ----- what the post is reminded of -----

    def brief(self, post_id: str) -> list[tuple[str, str, str]]:
        """(outcome, summary, reason) of the last finished runs, oldest first: the experience the post is given."""
        with self._lock:
            post = self._post(self._load(), post_id)
        done = [r for r in post["experience"] if r.get("outcome") in ("applied", "applied_alone", "discarded")]
        return [(str(r["outcome"]), str(r.get("summary") or ""), str(r.get("reason") or ""))
                for r in done[-BRIEF_RUNS:]]
