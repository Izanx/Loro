"""Comparing models with the owner's own tasks (block 11): «does this model serve me better than the one I use?».

A comparison replays real tasks from the case bank: each one starts from the project as it was before the task, in a
copy, and each model gets the same request. What decides is the acceptance check of the case: the checks the project
declares (lint, tests, build) that the original turn ran and passed. A case without one is left out and counted; a
case whose check does not pass even on the original result is left out too (the copy cannot run it).

- **Calibration first.** The first comparison of an installation runs few cases (two, two repetitions) only to learn
  what one costs; it draws no conclusion.
- **Repetitions.** Each case runs twice per model. If a model does not get the same result twice, the comparison is
  «orientative» and proposes nothing.
- **A new model.** With the switch on (off by default), Loro remembers the models each engine lists; when one
  appears that it did not know, that night it compares it with the one in use, within a quota cap, and the morning
  report says how it went. If it won, it proposes it for the posts that use the old one: the owner confirms.

Nothing here changes the owner's project: every run happens in a copy that is thrown away afterwards.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import uuid
from collections import Counter
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from . import i18n
from .case_bank import _same_command
from .config import AutomationSettings
from .json_store import DictFile

logger = logging.getLogger(__name__)

MAX_CASES = 6  # asked by the owner
NIGHT_CASES = 3  # a new model, at night: 3 cases × 2 models × 2 repetitions = 12 runs at most
CALIBRATION_CASES = 2
REPETITIONS = 2
RUN_MINUTES = 20  # one replay that goes on longer is stopped and counts as a failure
MIN_QUOTA_PERCENT = 20  # below this, the comparison stops and says what it could not measure
NIGHT_HOURS = (2, 6)  # the default night window, [from, to) in local time (the owner's own is `AutomationSettings`)
LIST_EVERY_SECONDS = 6 * 3600  # how often the model lists are read for new models
MAX_KEPT = 30  # reports kept
WEAK_OUTCOMES = ("rejected", "reverted", "redone")  # the owner did not keep the original: not a reference

# What a report concludes.
CALIBRATION, ORIENTATIVE, NOTHING, WINS, TIE, STOPPED = "calibration", "orientative", "nothing", "wins", "tie", "stopped"


@dataclass
class Side:
    engine: str
    model: str = ""

    def key(self) -> str:
        return f"{self.engine}:{self.model}"


@dataclass
class Replay:
    """What one run of one case with one model left."""
    ok: bool
    files: int = 0
    seconds: float = 0.0
    tokens: int = 0
    failed_checks: list[str] = field(default_factory=list)
    error: str = ""


# ----- choosing the cases -----

def acceptance(case: dict[str, Any], checks: list[dict[str, str]]) -> list[dict[str, str]]:
    """The project's declared checks that the original turn ran and passed: what the replay must pass too."""
    try:
        records = json.loads(case.get("commands") or "[]")
    except ValueError:
        return []
    passed = [str(r.get("command") or "") for r in records if isinstance(r, dict) and r.get("declared") and r.get("ok")]
    return [check for check in checks if any(_same_command(shown, check["command"]) for shown in passed)]


def choose(cases: list[dict[str, Any]], checks: list[dict[str, str]], wanted: int) -> tuple[list[dict[str, Any]], int]:
    """The newest `wanted` cases with an acceptance check, and how many were left out for lack of one."""
    chosen: list[dict[str, Any]] = []
    left_out = 0
    for case in sorted(cases, key=lambda c: str(c.get("created_at") or ""), reverse=True):
        if str(case.get("outcome") or "") in WEAK_OUTCOMES or not acceptance(case, checks):
            left_out += 1
            continue
        if len(chosen) < wanted:
            chosen.append(case)
    return chosen, left_out


def replay_prompt(case: dict[str, Any]) -> str:
    """The owner's request as it was, with a line saying it is a rehearsal: no questions, no publishing."""
    return i18n.t("This is a rehearsal in a copy of the project to compare models: do the task as well as you can, "
                  "without asking questions, and do not commit or push.") + "\n\n" + str(case.get("prompt") or "")


# ----- the verdict -----

def verdict(report: dict[str, Any]) -> dict[str, Any]:
    """Figures per model and what they allow to say. Reads only `report["runs"]` and `report["calibration"]`."""
    sides = report["sides"]
    figures: dict[str, dict[str, Any]] = {}
    outcomes: dict[tuple[str, str], set[bool]] = {}
    for run in report.get("runs") or []:
        f = figures.setdefault(run["side"], {"runs": 0, "passed": 0, "seconds": 0.0, "tokens": 0})
        f["runs"] += 1
        f["passed"] += bool(run["ok"])
        f["seconds"] += float(run.get("seconds") or 0)
        f["tokens"] += int(run.get("tokens") or 0)
        outcomes.setdefault((run["side"], run["case"]), set()).add(bool(run["ok"]))
    for f in figures.values():
        f["minutes_each"] = round(f["seconds"] / 60 / max(1, f["runs"]), 1)
        f["tokens_each"] = round(f["tokens"] / max(1, f["runs"]))
        f["seconds"] = round(f["seconds"])
    stable = all(len(found) == 1 for found in outcomes.values())
    if not report.get("runs"):
        conclusion, winner = (STOPPED if report.get("stopped") else NOTHING), ""
    elif report.get("stopped"):
        conclusion, winner = STOPPED, ""
    elif report.get("calibration"):
        conclusion, winner = CALIBRATION, ""
    elif not stable:
        conclusion, winner = ORIENTATIVE, ""
    else:
        a, b = (figures.get(side["key"], {}).get("passed", 0) for side in sides)
        conclusion = TIE if a == b else WINS
        winner = "" if a == b else sides[0 if a > b else 1]["key"]
    return {"figures": figures, "stable": stable, "conclusion": conclusion, "winner": winner}


def headline(report: dict[str, Any]) -> str:
    """One line for «Waiting for you» and the morning report."""
    names = {side["key"]: side["label"] for side in report["sides"]}
    v = report.get("verdict") or {}
    figures = v.get("figures") or {}
    cases = len(report.get("cases") or [])
    if v.get("conclusion") == CALIBRATION:
        each = max((f.get("minutes_each", 0) for f in figures.values()), default=0)
        if each < 1:
            return i18n.t("Comparison calibrated: under a minute per task and model. Ask again to compare.")
        return i18n.t("Comparison calibrated: about {} minutes per task and model. Ask again to compare.", each)
    if v.get("conclusion") == WINS:
        win = v["winner"]
        lose = next(key for key in names if key != win)
        return i18n.t("{} beat {} with your tasks: {} of {} passed against {}.", names[win], names[lose],
                      figures[win]["passed"], figures[win]["runs"], figures.get(lose, {}).get("passed", 0))
    if v.get("conclusion") == TIE:
        return i18n.t("{} and {} tied with your tasks ({} cases).", *names.values(), cases)
    if v.get("conclusion") == ORIENTATIVE:
        return i18n.t("Comparison only orientative: repeating gave different results.")
    if v.get("conclusion") == STOPPED:
        return i18n.t("Comparison stopped before the end: {}", report.get("stopped") or "")
    return i18n.t("Nothing to compare: no recent task of this project has a check Loro can repeat.")


# ----- what is kept -----

class ComparisonStore:
    """`<data dir>/model-comparisons.json`: the reports, whether calibration was done, and the models already known."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._file = DictFile(path)
        self._lock = threading.Lock()

    def _load(self) -> dict[str, Any]:
        return self._file.load()

    def _write(self, data: dict[str, Any]) -> None:
        self._file.save(data, mode=0o600)

    def reports(self) -> list[dict[str, Any]]:
        return list(reversed(self._load().get("reports") or []))

    def get(self, report_id: str) -> dict[str, Any] | None:
        return next((r for r in self._load().get("reports") or [] if r.get("id") == report_id), None)

    def save(self, report: dict[str, Any]) -> None:
        with self._lock:
            data = self._load()
            kept = [r for r in data.get("reports") or [] if r.get("id") != report["id"]]
            data["reports"] = [*kept, report][-MAX_KEPT:]
            self._write(data)

    def close_interrupted(self) -> None:
        """At start: a comparison Loro was cut in the middle of is over, or it would look at work for ever."""
        with self._lock:
            data = self._load()
            cut = [r for r in data.get("reports") or [] if not r.get("ended")]
            for report in cut:
                report["ended"] = report.get("started") or datetime.now().isoformat(timespec="minutes")
                report["stopped"] = report.get("stopped") or i18n.t("Loro was restarted while it ran")
                report["verdict"] = verdict(report)
            if cut:
                self._write(data)

    def calibrated(self) -> bool:
        return bool(self._load().get("calibrated"))

    def set_calibrated(self) -> None:
        with self._lock:
            data = self._load()
            data["calibrated"] = True
            self._write(data)

    def known(self) -> dict[str, list[str]]:
        known = self._load().get("known") or {}
        return {str(k): [str(m) for m in v] for k, v in known.items() if isinstance(v, list)}

    def pending(self) -> list[dict[str, str]]:
        return list(self._load().get("pending") or [])

    def learn(self, engine: str, listed: set[str]) -> list[str]:
        """Remembers what `engine` lists; returns the models it did not know (none the first time it is read)."""
        with self._lock:
            data = self._load()
            known = data.setdefault("known", {})
            first = engine not in known
            new = [] if first else sorted(listed - set(known[engine]))
            known[engine] = sorted(set(known.get(engine) or []) | listed)
            pending = data.setdefault("pending", [])
            for model in new:
                if not any(p.get("engine") == engine and p.get("model") == model for p in pending):
                    pending.append({"engine": engine, "model": model, "found": datetime.now().isoformat(timespec="minutes")})
            self._write(data)
        return new

    def take_pending(self) -> dict[str, str] | None:
        with self._lock:
            data = self._load()
            pending = data.get("pending") or []
            if not pending:
                return None
            first = pending.pop(0)
            self._write(data)
        return dict(first)


# ----- the comparison -----

class ModelComparer:
    """Runs one comparison at a time. `replay(case, side, project, checks)` does one run in a copy and says how it went;
    `reference(case, project, checks)` says whether the case's checks pass on the original result."""

    def __init__(
        self, *, store: ComparisonStore, cases: Callable[[str], list[dict[str, Any]]],
        projects: Callable[[], list[str]], checks: Callable[[str], list[dict[str, str]]],
        replay: Callable[[dict[str, Any], Side, str, list[dict[str, str]]], Awaitable[Replay]],
        reference: Callable[[dict[str, Any], str, list[dict[str, str]]], Awaitable[bool]],
        quota_remaining: Callable[[str, str], Awaitable[int | None]],
        label: Callable[[Side], str],
        finished: Callable[[dict[str, Any]], Awaitable[None]],
        enabled: Callable[[], bool],
        settings: Callable[[], AutomationSettings],
        list_models: Callable[[str], Awaitable[set[str]]],
        live_engines: Callable[[], list[str]],
        model_in_use: Callable[[str], str],
        abort: Callable[[], Coroutine[Any, Any, None]] | None = None,
    ) -> None:
        self.abort = abort  # stops the replay that is running right now (its engine turn), for «Stop»
        self.store, self.cases, self.projects, self.checks = store, cases, projects, checks
        self.replay, self.reference, self.quota_remaining, self.label = replay, reference, quota_remaining, label
        self.finished, self.enabled, self.list_models = finished, enabled, list_models
        self.settings = settings  # the owner's automation settings: the quota floor and the night window
        self.live_engines, self.model_in_use = live_engines, model_in_use
        self.running: dict[str, Any] | None = None
        self._stop = False
        self._task: asyncio.Task[None] | None = None
        self._aborting: asyncio.Task[None] | None = None
        self._last_listed = float("-inf")  # never listed (not 0: `monotonic()` counts from boot)

    def status(self) -> dict[str, Any]:
        return {"running": self.running, "calibrated": self.store.calibrated(), "enabled": self.enabled(),
                "pending": self.store.pending()}

    @property
    def stopping(self) -> bool:
        return self._stop

    def stop(self) -> bool:
        """Stops for real: the replay that is running ends now, and no winner comes out of a stopped comparison."""
        if self.running is None:
            return False
        self._stop = True
        if self.abort is not None:
            job: asyncio.Task[None] = asyncio.get_running_loop().create_task(self.abort())
            self._aborting = job  # held, or the loop may drop it
        return True

    def start(self, project: str, a: Side, b: Side, wanted: int, origin: str = "owner") -> dict[str, Any]:
        """Starts a comparison in the background and returns its report as it begins. Raises ValueError with the
        reason a client shows."""
        if self.running is not None:
            raise ValueError("A comparison is already running.")
        if a.key() == b.key():
            raise ValueError("Choose two different models.")
        calibration = not self.store.calibrated()
        wanted = CALIBRATION_CASES if calibration else max(1, min(MAX_CASES, wanted))
        report: dict[str, Any] = {
            "id": uuid.uuid4().hex[:12], "project": project, "origin": origin, "calibration": calibration,
            "started": datetime.now().isoformat(timespec="minutes"), "ended": "", "repetitions": REPETITIONS,
            "sides": [{"key": s.key(), "engine": s.engine, "model": s.model, "label": self.label(s)} for s in (a, b)],
            "cases": [], "left_out": 0, "not_reproducible": 0, "runs": [], "stopped": "", "verdict": {},
            "proposal": None,
        }
        self.running = {"id": report["id"], "done": 0, "total": 0}
        self._stop = False
        self._task = asyncio.create_task(self._run(report, a, b, wanted))
        return report

    async def _run(self, report: dict[str, Any], a: Side, b: Side, wanted: int) -> None:
        try:
            await self._compare(report, a, b, wanted)
        except Exception as error:  # noqa: BLE001 - the report says it, the server goes on
            logger.warning("A model comparison failed", exc_info=True)
            report["stopped"] = report["stopped"] or str(error)[:200]
        finally:
            if self._stop and not report["stopped"]:
                report["stopped"] = i18n.t("you stopped it")  # the last replay may have ended after «Stop»
            report["ended"] = datetime.now().isoformat(timespec="minutes")
            report["verdict"] = verdict(report)
            try:
                if report["verdict"]["conclusion"] == CALIBRATION:
                    await asyncio.to_thread(self.store.set_calibrated)
                await asyncio.to_thread(self.store.save, report)
            except Exception:  # noqa: BLE001 - a full disk must not leave the comparer taken until a restart
                logger.warning("The report of a model comparison could not be saved", exc_info=True)
                report["stopped"] = report["stopped"] or i18n.t("its report could not be saved")
            finally:
                self.running = None
            try:
                await self.finished(report)
            except Exception:  # noqa: BLE001
                logger.warning("The end of a model comparison could not be told", exc_info=True)

    async def _compare(self, report: dict[str, Any], a: Side, b: Side, wanted: int) -> None:
        project = report["project"]
        checks = await asyncio.to_thread(self.checks, project)
        rows = await asyncio.to_thread(self.cases, project)
        candidates, report["left_out"] = choose(rows, checks, len(rows))
        chosen: list[tuple[dict[str, Any], list[dict[str, str]]]] = []
        for case in candidates:  # newest first; each must pass its own check on the original result
            if len(chosen) >= wanted or self._stop:
                break
            needed = acceptance(case, checks)
            if await self.reference(case, project, needed):
                chosen.append((case, needed))
            else:
                report["not_reproducible"] += 1
        report["cases"] = [{"id": c["id"], "request": " ".join(str(c.get("prompt") or "").split())[:160],
                            "checks": [x["name"] for x in needed], "engine": c.get("engine") or "",
                            "model": c.get("model") or ""} for c, needed in chosen]
        assert self.running is not None
        self.running["total"] = len(chosen) * 2 * REPETITIONS
        await asyncio.to_thread(self.store.save, report)
        for repetition in range(REPETITIONS):
            for case, needed in chosen:
                for side in (a, b):
                    if self._stop:
                        report["stopped"] = i18n.t("you stopped it")
                        return
                    remaining = await self.quota_remaining(side.engine, side.model)
                    if remaining is not None and remaining < self.settings().quota_floor:
                        report["stopped"] = i18n.t("{} has little quota left", self.label(side))
                        return
                    result = await self.replay(case, side, project, needed)
                    if self._stop:  # stopped during this replay: it does not count
                        report["stopped"] = i18n.t("you stopped it")
                        return
                    report["runs"].append({"case": case["id"], "side": side.key(), "repetition": repetition + 1,
                                           "ok": result.ok, "files": result.files, "seconds": round(result.seconds),
                                           "tokens": result.tokens, "failed_checks": result.failed_checks,
                                           "error": result.error[:200]})
                    self.running["done"] += 1
                    await asyncio.to_thread(self.store.save, report)

    # ----- new models -----

    async def watch(self, now: float, local: datetime) -> None:
        """Called every few minutes. With the switch off it does nothing; on, it reads the model lists now and then
        and, at night, compares the first new model found."""
        if not self.enabled():
            return
        if now - self._last_listed >= LIST_EVERY_SECONDS:
            self._last_listed = now
            for engine in self.live_engines():
                try:
                    listed = await self.list_models(engine)
                except Exception:  # noqa: BLE001 - a list that cannot be read says nothing
                    continue
                if len(listed) > 1:  # only the default: the catalogue could not be read
                    new = await asyncio.to_thread(self.store.learn, engine, listed)
                    if new:
                        logger.info("New models of %s: %s", engine, ", ".join(new))
        if self.running is None and self.settings().is_night(local.hour):
            await self.night()

    async def night(self) -> dict[str, Any] | None:
        found = await asyncio.to_thread(self.store.take_pending)
        if found is None:
            return None
        engine, model = found["engine"], found["model"]
        old = Side(engine, self.model_in_use(engine))
        project = await asyncio.to_thread(self._busiest_project)
        if not project:
            logger.info("New model %s not compared: no project has tasks with a check", model)
            return None
        return self.start(project, Side(engine, model), old, NIGHT_CASES, origin="new_model")

    def _busiest_project(self) -> str:
        best, most = "", 0
        for project in self.projects():
            chosen, _ = choose(self.cases(project), self.checks(project), MAX_CASES)
            if len(chosen) > most:
                best, most = project, len(chosen)
        return best


def proposal_for(report: dict[str, Any], posts: list[dict[str, Any]]) -> dict[str, Any] | None:
    """When one model won cleanly, the posts that use the other one with the same engine: Loro proposes the change."""
    v = report.get("verdict") or {}
    if v.get("conclusion") != WINS:
        return None
    sides = {side["key"]: side for side in report["sides"]}
    win = sides[v["winner"]]
    lose = next(side for key, side in sides.items() if key != v["winner"])
    if win["engine"] != lose["engine"]:
        return None
    chosen = [{"id": str(p["id"]), "name": str(p.get("name") or "")} for p in posts
              if (p.get("name") or "").strip() and p.get("engine") == lose["engine"]
              and str(p.get("model") or "") == lose["model"]]
    return {"model": win["model"], "engine": win["engine"], "posts": chosen, "state": "open"} if chosen else None


def most_used(cases: list[dict[str, Any]], engine: str) -> str:
    """The model an engine's recent cases used most ("" = its default)."""
    found = Counter(str(c.get("model") or "") for c in cases if c.get("engine") == engine)
    return found.most_common(1)[0][0] if found else ""
