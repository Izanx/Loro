"""Orchestrator data model: limits, areas and capabilities, the delegation request, the team
participants and the profile, with their validation."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .. import engine_manifests, i18n
from ..context_options import clean_override
from ..delegation_title import clip as clip_title
from .roles import (
    QUOTA_RESERVE_PERCENT,
    QUOTA_RESERVES,
    ROLE_APTITUDES,
    ROLE_COSTS,
    ROLES,
    deduced_capability,
)

MAX_ROUNDS_LIMIT = 6
MAX_EXECUTORS = 6
MAX_PARALLEL = 5
MAX_INSTRUCTION = 8000
MAX_REPORT_TO_PRINCIPAL = 8000
# Each of the four report sections gets this share, so none of them is cut off before the principal reads it.
REPORT_SECTION_LIMIT = 1900
ENGINE_NAMES = engine_manifests.NAMES  # includes the connectors
AREAS = ("interfaz", "codigo-complejo", "codigo-sencillo", "comandos", "revision", "pruebas",
         "documentacion", "investigacion", "refactor")
CAPABILITIES = ("run_commands", "build_and_test", "use_local_tools", "use_browser",
                "network_access", "install_and_deploy", "publish_changes")
CAPABILITY_SHORT = dict(zip(CAPABILITIES, ("run", "build", "local", "browser", "net", "deploy", "publish"), strict=True))
CAPABILITY_STATUSES = {"yes", "no", "unknown"}
EXECUTOR_COSTS = {"low", "normal", "high"}
DECISION_MODES = {"quality", "balanced", "economy"}
MAX_PROFILE_VERSIONS = 10


DIFFICULTIES = ("baja", "media", "alta")
# Task 74: the id a task gets within its turn and how many tasks it may wait for.
LOCAL_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
MAX_AFTER = 10


@dataclass
class Delegation:
    instruction: str
    executor_id: str = ""
    reason: str = ""
    area: str = "codigo-sencillo"
    difficulty: str = "media"
    writes: bool = True
    required_capabilities: list[str] = field(default_factory=list)
    scope: list[str] = field(default_factory=list)
    continues: str = ""
    # What the executor must run to prove it works (its real output goes in the report) and what it must not touch.
    verification: str = ""
    constraints: str = ""
    # Task 74: a short id of this task within the turn, and the ids of the tasks of the same turn it waits for.
    local_id: str = ""
    after: list[str] = field(default_factory=list)
    # ORQ-VISTA-2: a short title for the task views («C-56 · states that do not refresh»); empty = deduced.
    title: str = ""
    # Set by Loro, never read from the principal: the delegation id the waiting task was announced with, and the
    # titles of the tasks it waits for (shown as «Waits for: …»).
    planned_id: str = ""
    after_titles: list[str] = field(default_factory=list)
    # C-102: headers (`Ámbito:`, `Comprobación:`…) the principal wrote AFTER the first line of text, where they are not
    # read as headers. Set by the reader of the text blocks, never by the principal.
    late_headers: list[str] = field(default_factory=list)

    def full_instruction(self) -> str:
        """What the executor reads: the instruction plus its verification and constraints, in labelled lines."""
        extra = []
        if self.verification:
            extra.append(f"Comprobación: {self.verification}")
        if self.constraints:
            extra.append(f"Restricciones: {self.constraints}")
        return self.instruction + ("\n\n" + "\n".join(extra) if extra else "")

    @classmethod
    def from_dict(cls, raw: dict[str, Any], *, allow_unknown_area: bool = False) -> Delegation:
        instruction = str(raw.get("instruction") or "").strip()
        if not instruction or len(instruction) > MAX_INSTRUCTION:
            raise ValueError(i18n.t("The instruction is empty or too long"))
        executor_id = str(raw.get("executor") or raw.get("executor_id") or "").strip()
        if executor_id and not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", executor_id):
            raise ValueError(i18n.t("Invalid executor id"))
        raw_area = raw.get("area", "codigo-sencillo")
        area = str(raw_area).strip().lower()
        if area not in AREAS:
            if not allow_unknown_area:
                raise ValueError(i18n.t("Invalid area {}. Allowed values: {}.", repr(raw_area), ", ".join(AREAS)))
            area = "codigo-sencillo"
        raw_difficulty = raw.get("difficulty", raw.get("dificultad", "media"))
        difficulty = str(raw_difficulty)
        if difficulty not in DIFFICULTIES:
            raise ValueError(i18n.t("Invalid difficulty {}. Allowed values: {}.", repr(raw_difficulty), ", ".join(DIFFICULTIES)))
        writes = raw.get("writes", raw.get("escribe", True))
        if not isinstance(writes, bool):
            raise ValueError(i18n.t("Invalid writes {}. Use a boolean (true or false).", repr(writes)))
        required = raw.get("required_capabilities") or []
        if isinstance(required, str):
            required = [item.strip() for item in required.split(",") if item.strip()]
        # The principal sees short codes (run, build…) in its instructions: accept both forms.
        if isinstance(required, list):
            full = {short: name for name, short in CAPABILITY_SHORT.items()}
            required = [full.get(str(item).strip(), str(item).strip()) for item in required]
        scope = raw.get("scope") or []
        if not isinstance(required, list) or any(not isinstance(item, str) or item not in CAPABILITIES for item in required):
            raise ValueError(i18n.t("Invalid required capabilities"))
        if (not isinstance(scope, list) or len(scope) > 20 or any(
            not isinstance(p, str) or not p.strip() or len(p) > 300 or Path(p).is_absolute()
            or p.strip().startswith(("/", "~"))  # on Windows `/etc` is not "absolute" (it has no drive) but it leaves the project
            or "\\" in p or re.match(r"[A-Za-z]:", p) or ".." in Path(p).parts for p in scope
        )):
            raise ValueError(i18n.t("Invalid file scope"))
        reason = str(raw.get("reason") or "").strip()
        continues = str(raw.get("continues") or "").strip()
        if len(reason) > 300 or len(continues) > 80:
            raise ValueError("The reason or the reference is too long")
        verification = str(raw.get("verification") or raw.get("comprobacion") or "").strip()
        constraints = str(raw.get("constraints") or raw.get("restricciones") or "").strip()
        if len(verification) > 600 or len(constraints) > 600:
            raise ValueError(i18n.t("The verification or the constraints are too long"))
        local_id = str(raw.get("id") or raw.get("local_id") or "").strip().lower()
        after = raw.get("after") or raw.get("espera") or []
        if isinstance(after, str):
            after = [item.strip() for item in after.split(",") if item.strip()]
        if local_id and not LOCAL_ID.fullmatch(local_id):
            raise ValueError(i18n.t("Invalid task id: use up to 32 lowercase letters, digits, - or _"))
        if not isinstance(after, list) or len(after) > MAX_AFTER or any(
                not isinstance(item, str) or not LOCAL_ID.fullmatch(item.strip().lower()) for item in after):
            raise ValueError(i18n.t("Invalid «after»: a list of up to {} task ids of this turn", MAX_AFTER))
        # ORQ-VISTA-2: a missing or long title never rejects the task (the views deduce or clip it).
        title = clip_title(str(raw.get("title") or raw.get("titulo") or ""))
        return cls(instruction, executor_id, reason, area, difficulty, writes, list(dict.fromkeys(required)), scope, continues,
                   verification, constraints, local_id, list(dict.fromkeys(item.strip().lower() for item in after)),
                   title=title)


PARTICIPANT_MODES = ("auto", "plan")  # plan = read-only: may inspect files and run nothing that writes
QUOTA_POLICIES = ("offer", "auto")


@dataclass
class Participant:
    engine: str
    model: str = ""
    effort: str = ""
    mode: str = "auto"

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> Participant | None:
        if not raw or not str(raw.get("engine") or "").strip():
            return None
        mode = str(raw.get("mode") or "auto").strip()
        if mode not in PARTICIPANT_MODES:
            raise ValueError(i18n.t("Invalid permission: choose «auto» or «plan» (read only)"))
        return cls(str(raw["engine"]).strip(), str(raw.get("model") or "").strip(), str(raw.get("effort") or "").strip(), mode)


@dataclass
class CapabilitySetting:
    status: str = "unknown"
    reason: str = ""

    @classmethod
    def from_dict(cls, raw: Any) -> CapabilitySetting:
        if not isinstance(raw, dict):
            raise ValueError(i18n.t("A capability needs a status and a reason"))
        status = str(raw.get("status") or "unknown")
        reason = str(raw.get("reason") or "").strip()
        if status not in CAPABILITY_STATUSES or len(reason) > 200:
            raise ValueError(i18n.t("Invalid capability status or reason"))
        return cls(status, reason)


def _capabilities(raw: Any) -> dict[str, CapabilitySetting]:
    if not isinstance(raw, dict):
        raise ValueError(i18n.t("Capabilities must be an object"))
    if set(raw) - set(CAPABILITIES):
        raise ValueError("Unknown capability")
    return {key: CapabilitySetting.from_dict(value) for key, value in raw.items()}


@dataclass
class Executor(Participant):
    id: str = ""
    cost: str = "normal"
    aptitudes: dict[str, int] = field(default_factory=lambda: dict.fromkeys(AREAS, 3))
    tags: list[str] = field(default_factory=list)
    notes: str = ""
    default: bool = False
    min_remaining_percent: int | None = None
    capabilities: dict[str, CapabilitySetting] = field(default_factory=dict)
    project_capabilities: dict[str, dict[str, CapabilitySetting]] = field(default_factory=dict)
    # CAP-29: «simple», «all» or «complex»; it sets the starting aptitudes and the cost. Empty: set by hand.
    role: str = ""

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> Executor:
        participant = Participant.from_dict(raw)
        if participant is None or raw is None:
            raise ValueError(i18n.t("Each executor needs an engine"))
        executor_id = str(raw.get("id") or "").strip()
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", executor_id):
            raise ValueError(i18n.t("Invalid executor id"))
        role = str(raw.get("role") or "").strip()
        if role and role not in ROLES:
            raise ValueError(i18n.t("Invalid executor role (simple, all or complex)"))
        # The role gives the starting cost only when none was sent; a cost the owner set is kept.
        cost = str(raw.get("cost") or (ROLE_COSTS[role] if role else "normal"))
        if cost not in EXECUTOR_COSTS:
            raise ValueError(i18n.t("Invalid executor cost"))
        supplied = raw.get("aptitudes") or {}
        if not isinstance(supplied, dict) or set(supplied) - set(AREAS):
            raise ValueError(i18n.t("Invalid skill area"))
        # With a role, areas not sent take the role's starting value; the ones sent were adjusted (ratings, owner).
        aptitudes = dict(ROLE_APTITUDES[role]) if role else dict.fromkeys(AREAS, 3)
        for area, score in supplied.items():
            if type(score) is not int or not 1 <= score <= 5:
                raise ValueError(i18n.t("Aptitudes go from 1 to 5"))
            aptitudes[area] = score
        raw_tags = raw.get("tags") or []
        if not isinstance(raw_tags, list) or len(raw_tags) > 8:
            raise ValueError("Too many tags")
        tags = [str(tag).strip().lower() for tag in raw_tags]
        if any(not re.fullmatch(r"[a-z0-9-]{1,24}", tag) for tag in tags) or len(set(tags)) != len(tags):
            raise ValueError(i18n.t("Invalid executor label"))
        notes = str(raw.get("notes") or "").strip()
        if len(notes) > 300:
            raise ValueError(i18n.t("The executor notes are too long"))
        if type(raw.get("default", False)) is not bool:
            raise ValueError(i18n.t("The default executor must be yes or no"))
        minimum = raw.get("min_remaining_percent")
        if minimum is not None and (type(minimum) is not int or not 0 <= minimum <= 100):
            raise ValueError(i18n.t("The quota threshold must be between 0 and 100"))
        project_raw = raw.get("project_capabilities") or {}
        if not isinstance(project_raw, dict):
            raise ValueError(i18n.t("Invalid project exceptions"))
        projects = {}
        for path, values in project_raw.items():
            if not isinstance(path, str) or not Path(path).is_absolute() or path != str(Path(path).resolve()):
                raise ValueError(i18n.t("The project folder must be absolute and normalised"))
            projects[path] = _capabilities(values)
        return cls(participant.engine, participant.model, participant.effort, participant.mode,
                   executor_id, cost, aptitudes, tags, notes, bool(raw.get("default", False)),
                   minimum, _capabilities(raw.get("capabilities") or {}), projects, role)


# 71, budget by quota: caps in percent of an engine's counting window, 0 = off. Off by default for new profiles
# (owner, 2026-12-11: 10 % and 30 % stopped big tasks and left long conversations without executors); each profile can set them.
DEFAULT_TASK_QUOTA_CAP_PERCENT = 0  # a task that used this much of its quota is stopped
DEFAULT_ORCHESTRATION_QUOTA_CAP_PERCENT = 0  # no new task to an engine this orchestration used this much of


@dataclass
class OrchestratorProfile:
    principal: Participant
    executor: Participant | None = None
    max_rounds: int = 3
    min_executor_remaining_percent: int = 0
    # Keep the principal's quota for coordinating: below this (known) value it is not started.
    min_principal_remaining_percent: int = 0
    # After a real quota rejection: "offer" tells the user; "auto" continues with the next engine.
    quota_policy: str = "offer"
    fallback_engines: list[str] = field(default_factory=list)
    executors: list[Executor] = field(default_factory=list)
    # Independent delegations of one principal turn that may run at the same time (1 = never).
    max_parallel: int = 1
    decision_mode: str = "balanced"
    name: str = ""
    # Team ceiling (ORQ-01): "auto" = each executor's own, "principal" = never above the principal, "plan" = read only.
    max_executor_mode: str = "auto"
    # Delegations work apart while the principal stays free; their report reaches it in a later turn (ORQ-04).
    background: bool = False
    # At the end of a turn that changed files, a read-only reviewer reads the change against the goal (ORQ-D).
    final_review: bool = False
    # What Loro adds to each agent's turn, trimmed for this profile (partial overrides, see context_options.py),
    # and whether the principal gets the team's aptitudes and notes.
    principal_context: dict[str, Any] = field(default_factory=dict)
    executor_context: dict[str, Any] = field(default_factory=dict)
    team_detail: bool = True
    # C-48: when a turn ends with nothing working in the background and the principal's conversation is long,
    # its next turn starts a new conversation with a summary (off: the user is only told).
    compact_after_batch: bool = False
    # 71: budget by quota (see orchestration_cost.py). 0 = off.
    max_task_quota_percent: int = DEFAULT_TASK_QUOTA_CAP_PERCENT
    max_orchestration_quota_percent: int = DEFAULT_ORCHESTRATION_QUOTA_CAP_PERCENT
    # Task 73: each new request first gets a read-only turn whose delegations become a plan the owner approves.
    plan_first: bool = False
    # CAP-29: «Guardar cuota para mí» (none, some, plenty) sets both reserves above; empty: the numbers set by hand.
    quota_reserve: str = ""
    # CAP-29: the backup engines are the installed ones with quota, cheapest first (`simple_setup.auto_fallbacks`).
    fallback_auto: bool = False
    # Who takes a task: «route_by_skill» off = the principal chooses the executor (else the default one) and Loro
    # neither filters by aptitude nor scores; «check_capabilities» off = no filter by capabilities, no test before the
    # task (only deploy and publish stay protected: they cannot be undone).
    route_by_skill: bool = True
    check_capabilities: bool = True

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> OrchestratorProfile:
        principal = Participant.from_dict(raw.get("principal"))
        if principal is None:
            raise ValueError(i18n.t("Choose the principal agent"))
        try:
            rounds = int(raw.get("max_rounds", 3))
        except (TypeError, ValueError):
            rounds = 3
        def percent(key: str, default: int = 0) -> int:
            try:
                value = int(raw.get(key, default) or 0)
            except (TypeError, ValueError) as exc:
                raise ValueError(i18n.t("The quota threshold must be a percentage")) from exc
            if not 0 <= value <= 100:
                raise ValueError(i18n.t("The quota threshold must be between 0 and 100"))
            return value

        policy = str(raw.get("quota_policy") or "offer")
        if policy not in QUOTA_POLICIES:
            raise ValueError(i18n.t("Invalid quota policy"))
        fallbacks = []
        for engine in raw.get("fallback_engines") or []:
            engine = str(engine).strip()
            if engine and engine not in fallbacks:
                fallbacks.append(engine)
        try:
            parallel = max(1, min(MAX_PARALLEL, int(raw.get("max_parallel", 1) or 1)))
        except (TypeError, ValueError):
            parallel = 1
        decision_mode = str(raw.get("decision_mode") or "balanced").strip().lower()
        if decision_mode not in DECISION_MODES:
            raise ValueError(i18n.t("Invalid decision mode (use quality, balanced or economy)"))
        name = str(raw.get("name") or "").strip()[:60]
        max_mode = str(raw.get("max_executor_mode") or "auto").strip().lower()
        if max_mode not in (*PARTICIPANT_MODES, "principal"):
            raise ValueError(i18n.t("Invalid permission ceiling (auto, principal or plan)"))
        legacy = Participant.from_dict(raw.get("executor"))
        supplied = raw.get("executors")
        if supplied is None:
            executors = ([Executor(legacy.engine, legacy.model, legacy.effort, legacy.mode,
                                   f"{legacy.engine}-1", default=True)] if legacy else [])
        elif isinstance(supplied, list) and len(supplied) <= MAX_EXECUTORS:
            executors = [Executor.from_dict(item if isinstance(item, dict) else None) for item in supplied]
            if not executors and legacy is not None:
                executors = [Executor(legacy.engine, legacy.model, legacy.effort, legacy.mode,
                                      f"{legacy.engine}-1", default=True)]
        else:
            raise ValueError(i18n.t("The team takes at most six executors"))
        quota_reserve = str(raw.get("quota_reserve") or "").strip()
        if quota_reserve and quota_reserve not in QUOTA_RESERVES:
            raise ValueError(i18n.t("Invalid quota reserve (none, some or plenty)"))
        if quota_reserve:
            # One reserve for everybody: an executor's own number would contradict it.
            for worker in executors:
                worker.min_remaining_percent = None
        # A profile saved before CAP-29 with no backup engines chosen gets the automatic ones.
        fallback_auto = raw.get("fallback_auto", not fallbacks)
        ids = [worker.id for worker in executors]
        if len(set(ids)) != len(ids) or sum(worker.default for worker in executors) > 1:
            raise ValueError(i18n.t("Executors need unique ids and a single default"))
        default = next((worker for worker in executors if worker.default), executors[0] if executors else None)
        # `executor` remains the active participant for old clients and quota substitution.
        # A new team profile omits it; an existing orchestration may retain a substituted one.
        active = legacy or (Participant(default.engine, default.model, default.effort, default.mode) if default else None)
        reserve_percent = QUOTA_RESERVE_PERCENT.get(quota_reserve)
        executor_reserve = percent("min_executor_remaining_percent") if reserve_percent is None else reserve_percent
        principal_reserve = percent("min_principal_remaining_percent") if reserve_percent is None else reserve_percent
        return cls(
            principal, active, max(1, min(MAX_ROUNDS_LIMIT, rounds)),
            executor_reserve, principal_reserve, policy, fallbacks,
            executors, parallel, decision_mode, name, max_mode, bool(raw.get("background", False)),
            bool(raw.get("final_review", False)),
            clean_override(raw.get("principal_context")), clean_override(raw.get("executor_context")),
            bool(raw.get("team_detail", True)), bool(raw.get("compact_after_batch", False)),
            max_task_quota_percent=percent("max_task_quota_percent", DEFAULT_TASK_QUOTA_CAP_PERCENT),
            max_orchestration_quota_percent=percent("max_orchestration_quota_percent",
                                                    DEFAULT_ORCHESTRATION_QUOTA_CAP_PERCENT),
            plan_first=bool(raw.get("plan_first", False)),
            quota_reserve=quota_reserve, fallback_auto=bool(fallback_auto),
            route_by_skill=bool(raw.get("route_by_skill", True)),
            check_capabilities=bool(raw.get("check_capabilities", True)),
        )

    def read_only_team(self) -> bool:
        return self.max_executor_mode == "plan" or (
            self.max_executor_mode == "principal" and self.principal.mode == "plan"
        )

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

    def validate(self, engines: set[str]) -> None:
        if self.principal.engine not in engines:
            raise ValueError(i18n.t("Principal engine not available: {}", self.principal.engine))
        for p in (self.executor, *self.executors):
            if p is not None and p.engine not in engines and p.engine not in ENGINE_NAMES:
                raise ValueError(i18n.t("Unknown engine: {}", p.engine))
        # Fallbacks are checked when used (an engine may be installed later); unknown ids are refused.
        for engine in self.fallback_engines:
            if engine not in ENGINE_NAMES:
                raise ValueError(i18n.t("Unknown backup engine: {}", engine))

    def copy(self) -> OrchestratorProfile:
        return OrchestratorProfile.from_dict(self.as_dict())

    @property
    def delegates(self) -> bool:
        return self.executor is not None


def strip_proposed_capabilities(profile: OrchestratorProfile) -> OrchestratorProfile:
    """Force all capabilities on an agent-proposed profile to 'unknown' (only the user confirms 'yes')."""
    copied = profile.copy()
    for worker in copied.executors:
        worker.capabilities = {
            k: CapabilitySetting("no" if v.status == "no" else "unknown", v.reason)
            for k, v in worker.capabilities.items()
        }
        for proj_caps in worker.project_capabilities.values():
            for k, v in list(proj_caps.items()):
                proj_caps[k] = CapabilitySetting("no" if v.status == "no" else "unknown", v.reason)
    return copied


def capability_status(worker: Executor, workdir: str, capability: str) -> str:
    project = worker.project_capabilities.get(str(Path(workdir).resolve()), {})
    setting = project.get(capability) or worker.capabilities.get(capability)
    if setting and setting.status != "unknown":
        return setting.status
    return deduced_capability(worker.mode, capability)  # CAP-29: what the mode rules out, else «no se sabe»


def capability_still_open(profile: OrchestratorProfile, entry: dict[str, Any]) -> bool:
    """A capability that passed Loro's test (C-55) is still to be proposed: same executor, engine and model, and
    still neither «Yes» nor «No»."""
    worker = next((w for w in profile.executors if w.id == entry.get("executor_id")), None)
    return (worker is not None and (worker.engine, worker.model) == (entry.get("engine"), entry.get("model"))
            and capability_status(worker, str(entry.get("project")), str(entry.get("capability"))) == "unknown")


# Names the owner sees in Set up → Team → executor → Can do.
CAPABILITY_LABELS = {
    "run_commands": "Run commands", "build_and_test": "Build and test", "use_local_tools": "Use local tools",
    "use_browser": "Use the browser", "network_access": "Network access", "install_and_deploy": "Install and deploy",
    "publish_changes": "Publish changes",
}


def missing_capabilities_text(worker: Executor, workdir: str, missing: list[str]) -> str:
    """Which capabilities of this executor are missing, as they stand, and where the owner confirms them."""
    project = worker.project_capabilities.get(str(Path(workdir).resolve()), {})
    parts = []
    for name in missing:
        state = i18n.t("not checked")
        if capability_status(worker, workdir, name) == "no":
            state = i18n.t("read only") if deduced_capability(worker.mode, name) == "no" else i18n.t("marked No")
        if name in project:
            state = i18n.t("{} in this project's exceptions", state)
        parts.append(f"«{i18n.t(CAPABILITY_LABELS.get(name, name))}» ({state})")
    return i18n.t("capabilities not confirmed: {}. Confirm them in Set up → Team → {} → Can do", ", ".join(parts), worker.id)
