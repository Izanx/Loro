"""FastAPI + WebSocket/SSE server for Loro (cross-platform)."""

from __future__ import annotations

import asyncio
import errno
import mimetypes
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import (
    FastAPI,
    HTTPException,
    Request,
)
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import (
    Response,
)
from fastapi.staticfiles import StaticFiles

from . import (
    __version__,
    app_update,
    audit,
    builtin_skills,
    engine_manifests,
    i18n,
    maintenance,
    model_names,
    preview,
    project_secrets,
    system_limits,
    tailscale,
    team_posts,
    worktrees,
)
from .abandoned_runs import AbandonedRuns
from .acp_engines import AcpEngines
from .activity import ActivityStore
from .activity_board import ActivityBoard
from .activity_service import ActivityService
from .adapters.base import AgentAdapter
from .adapters.claude import ClaudeAdapter
from .adapters.codex import CodexAdapter
from .adapters.registry import create_registry
from .artifact_gallery import ArtifactGallery
from .capability_probe import ProbeStore
from .case_bank import CaseBank, build_baseline
from .config import ConfigManager, get_temp_dir, purge_old_files
from .context_hints import ContextHints
from .conversation_copies import CopyStore
from .conversation_notes import ConversationNotes
from .corrections import CorrectionStore, Learner
from .db_backup import backup_if_due
from .devices import DeviceStore
from .egress_proxy import EgressProxy
from .engine_setup import (
    describe_engines,
)
from .external_mcp import ExternalMcpStore
from .git_runner import git_toplevel, run_git
from .helper_engine import HelperEngine
from .keep_awake import AwakeHolder
from .knowledge_service import KnowledgeService
from .knowledge_store import KnowledgeStore
from .live_run import LiveRun
from .local_speech import LocalSpeech
from .logging_setup import (
    apply_log_settings,
    prune_expired_logs,
)
from .mcp_grants import McpGrants
from .metrics import MetricsStore
from .middleware import (
    BearerAuthMiddleware,
)
from .notify_webhook import notify_event
from .orchestrator.profiles import load_profile
from .orchestrator.store import OrchestrationStore
from .performance import EngineProcesses
from .project_access import ProjectAccess
from .prompt_queue import NotYet, PromptQueue, QueueStore, queue_router
from .prompt_store import PromptStore
from .protected_paths import is_home_or_above, is_protected, protect_data_dir
from .quota_notices import QuotaNotices
from .recency import ProjectUse
from .routes import acp_engines as routes_acp_engines
from .routes import activity as routes_activity
from .routes import artifacts as routes_artifacts
from .routes import auth as routes_auth
from .routes import background as routes_background
from .routes import cases as routes_cases
from .routes import chat_runs as routes_chat_runs
from .routes import comparisons as routes_comparisons
from .routes import contracts as routes_contracts
from .routes import conversation_list as routes_conversation_list
from .routes import conversation_notes as routes_conversation_notes
from .routes import conversation_team as routes_conversation_team
from .routes import conversations as routes_conversations
from .routes import engines as routes_engines
from .routes import git as routes_git
from .routes import knowledge as routes_knowledge
from .routes import loops as routes_loops
from .routes import maintenance as routes_maintenance
from .routes import orchestration_live as routes_orchestration_live
from .routes import orchestrator as routes_orchestrator
from .routes import orchestrator_settings as routes_orchestrator_settings
from .routes import performance as routes_performance
from .routes import projects as routes_projects
from .routes import relays as routes_relays
from .routes import sandbox as routes_sandbox
from .routes import schedules as routes_schedules
from .routes import setup as routes_setup
from .routes import sockets as routes_sockets
from .routes import streams as routes_streams
from .routes import system_limits as routes_system_limits
from .routes import terminal as routes_terminal
from .routes import tools as routes_tools
from .routes import versions as routes_versions
from .routes import voice as routes_voice
from .routes.context import ServerContext
from .run_journal import RunJournal
from .run_service import RunService
from .run_slots import RunSlot, RunSlots, folder_key
from .scheduler import ResultStore, ScheduleStore
from .sends import SendLedger
from .server_shared import (  # noqa: F401 - several are re-exported for tests and callers
    ALLOWED_UPLOAD_EXTS,
    API_LEVEL,
    AUDITED_EVENTS,
    AUDITED_FIELDS,
    AUDITED_PATHS,
    BACKGROUND_RETRY_SECONDS,
    BUSY_MESSAGE,
    DOC_UPLOAD_EXTS,
    IMAGE_UPLOAD_EXTS,
    MAX_CHAT_UPLOAD_BYTES,
    MAX_TEXT_UPLOAD_BYTES,
    ORCH_QUOTA_PROBE_SECONDS,
    ORCH_QUOTA_STALE_SECONDS,
    QUEUE_POLL_SECONDS,
    RELAY_RUN_RETENTION_SECONDS,
    SERVER_FEATURES,
    SLOW_REQUEST_SECONDS,
    SPEECH_LABELS,
    TEXT_UPLOAD_EXTS,
    UPLOAD_PREFIX,
    USAGE_CACHE_SECONDS,
    USAGE_TIMEOUT_SECONDS,
    VALID_EFFORTS,
    VALID_MODES,
    VIEWABLE_IMAGES,
    DownloadRegistry,
    P,
    T,
    _detect_lan_ip,
    _log_buffer,
    _make_qr_data_uri,
    _resolve_pairing_url,
    _resource_path,
    cancel_runtime_proc,
    logger,
    max_upload_bytes_for,
    preferred_conversation_workdir,
    send_permission_decision,
)
from .session_store import SessionStore
from .task_contract import ContractStore
from .task_state import TaskStateStore
from .task_store import TaskStore
from .team_board import TeamBoard
from .team_history import TeamHistory
from .team_talk import TeamTalk
from .team_triggers import Triggers
from .terminal_workspace import TerminalWorkspace
from .timed_value import TimedValue
from .turn_copies import TurnCopies
from .turn_knowledge import TurnKnowledge
from .turn_pipeline import TurnPipeline
from .usage_service import UsageService


def register_static_types() -> None:
    """The browser refuses a script served as text/plain (the server sends `nosniff`), and Python takes the type of a
    file from the Windows registry, where some programs leave `.js` as text/plain. Say the types we serve ourselves."""
    for extension, kind in (
        (".js", "text/javascript"), (".mjs", "text/javascript"), (".css", "text/css"), (".html", "text/html"),
        (".json", "application/json"), (".svg", "image/svg+xml"), (".webmanifest", "application/manifest+json"),
        (".woff2", "font/woff2"), (".ttf", "font/ttf"), (".png", "image/png"), (".jpg", "image/jpeg"),
    ):
        mimetypes.add_type(kind, extension)


register_static_types()


def _learner(cfg_mgr: ConfigManager, store: CorrectionStore, knowledge_store: Any, adapters: Any, usage: Any,
             helper: HelperEngine) -> Learner:
    """From the owner's similar corrections to one pending rule, worded by a cheap engine read only and without tools
    (the helper engine when set; else the same choice as the review of big changes)."""
    from .day_after import pick_engine, pick_model
    from .one_shot import ask_without_tools

    def engine() -> tuple[str, str]:
        helper_engine, helper_model = helper.chosen()  # the helper engine, when the owner set one
        if helper_engine:
            return helper_engine, helper_model
        automation = cfg_mgr.config.automation
        available = {a.engine_id for a in adapters.list_adapters() if a.is_available(cfg_mgr.config)}
        chosen = pick_engine(chosen=automation.day_after_engine, changed_by="", available=available)
        return chosen, pick_model(chosen, automation.day_after_model) if chosen else ""

    async def quota_ok(engine_id: str, model: str) -> bool:
        left = await usage.quota_remaining(engine_id, model)
        return left is None or left >= cfg_mgr.config.automation.quota_floor

    async def ask(engine_id: str, model: str, prompt: str) -> str:
        return await ask_without_tools(cfg_mgr.config, engine_id, model, prompt)

    return Learner(store=store, knowledge=knowledge_store, ask=ask, engine=engine, quota_ok=quota_ok)


def _case_baseline(cfg_mgr: ConfigManager, knowledge: KnowledgeService, profile_path: Path, adapters: Any) -> dict[str, Any]:
    """What the case bank freezes the first time it is on: the engines, the team, the automation, the memories and skills."""
    config = cfg_mgr.config
    return build_baseline(
        config, version=__version__,
        engines=[a.engine_id for a in adapters.list_adapters() if a.is_available(config)],
        profile=load_profile(profile_path),
        entries=knowledge.store.entries(status="active"),
        skills=[skill.as_dict() for skill in knowledge.skills(None)],
    )


def create_app(
    cfg_mgr: ConfigManager | None = None,
    on_restart_requested: Callable[[], None] | None = None,
) -> FastAPI:
    cfg_mgr = cfg_mgr or ConfigManager()
    project_use = ProjectUse(cfg_mgr.data_dir / "project-use.json")
    protect_data_dir(cfg_mgr.data_dir)  # holds the API token and the databases: never a [[SEND_FILE]] target
    # Attachments stay after the turn (the chat keeps showing them) but not forever: 30 days.
    purge_old_files(get_temp_dir(), UPLOAD_PREFIX, 30 * 24 * 3600)
    purge_old_files(get_temp_dir(), "loro_archive_", 24 * 3600)  # FSG-18: zips of cut downloads
    apply_log_settings(cfg_mgr.log_file, cfg_mgr.config.logs, _log_buffer)
    prune_expired_logs(cfg_mgr.log_file, cfg_mgr.config.logs.retention_days)
    adapters = create_registry(cfg_mgr.data_dir)
    acp_engines = AcpEngines(cfg_mgr.data_dir)  # block 12: ACP agents from the catalogue the owner added
    for acp_adapter in acp_engines.adapters({a.engine_id for a in adapters.list_adapters()}) if acp_engines.added() else []:
        adapters.register_adapter(acp_adapter)  # type: ignore[arg-type]
    # Block 13: what the system itself imposes on the engines, and their only way out when the network is limited.
    egress = EgressProxy(lambda: cfg_mgr.config.allowed_hosts)
    system_limits.configure(lambda: (cfg_mgr.config.system_limits, cfg_mgr.config.limit_network),
                            team_posts.is_sealed, cfg_mgr.data_dir, lambda: egress.port, team_posts.sealed_by,
                            team_posts.network_free)

    def patch_adapter(engine_id: str | None) -> CodexAdapter | ClaudeAdapter | None:
        """Engines whose session changes come from recorded patches rather than agy transcripts."""
        if engine_id == "codex":
            return adapters.codex
        if engine_id == "claude":
            return adapters.claude
        return None
    get_adapter = adapters.get_adapter

    def adapter_for(state: dict[str, Any], engine: str | None) -> AgentAdapter:
        """The engine a request names, or the server's current one. The session is shared by every device and tab,
        so a client that knows which engine it is looking at says so instead of trusting what another one chose."""
        wanted = engine.strip().lower() if isinstance(engine, str) else ""  # not a str when a test calls the route itself
        if not wanted:
            return get_adapter(state.get("engine"))
        adapter = get_adapter(wanted)
        if adapter.engine_id != wanted:
            raise HTTPException(status_code=400, detail="Unknown engine")
        return adapter

    session_update_lock = asyncio.Lock()
    def shares_folder(folder: str) -> bool:
        """The owner chose to let that project's conversations work in its folder at once (never with the sandbox)."""
        if cfg_mgr.config.sandbox_turns:
            return False
        path = Path(folder_key(folder))
        return any(path.is_relative_to(shared) for shared in cfg_mgr.config.shared_folders)

    slots = RunSlots(shares_folder)  # the turns working right now: one per folder, unless it is shared
    engine_processes = EngineProcesses()
    awake = AwakeHolder()
    slots.record_engine_process = engine_processes.record
    background_jobs: dict[str, list[RunSlot]] = {}  # delegations working on their own, by orchestration
    board = ActivityBoard()
    local_speech = LocalSpeech(cfg_mgr.data_dir / "models")
    context_hints = ContextHints()
    copies = CopyStore(cfg_mgr.data_dir / "copies.json", cfg_mgr.data_dir / "copies")
    workspace_write_lock = asyncio.Lock()
    terminals = TerminalWorkspace()
    turn_history = ActivityStore(cfg_mgr.data_dir / "turn-activity.sqlite3")
    task_store = TaskStore(cfg_mgr.data_dir / "turn-activity.sqlite3")
    task_store.initialize()
    task_store.interrupt_running_relays()
    knowledge_store = KnowledgeStore(cfg_mgr.data_dir / "knowledge.sqlite3")
    knowledge_store.initialize()
    prompt_store = PromptStore(cfg_mgr.data_dir / "prompts.sqlite3")
    conversation_notes = ConversationNotes(cfg_mgr.data_dir / "conversation_notes.json")
    artifact_gallery = ArtifactGallery(cfg_mgr.data_dir / "artifact_gallery.json")
    prompt_store.initialize()
    knowledge = KnowledgeService(knowledge_store, cfg_mgr.data_dir)
    builtin_skills.install(cfg_mgr.data_dir)
    mcp_grants = McpGrants(cfg_mgr.data_dir / "mcp", ExternalMcpStore(cfg_mgr.data_dir))
    mcp_grants.clean_stale_files()
    case_bank = CaseBank(cfg_mgr.data_dir, lambda: cfg_mgr.config.automation.case_bank,
                         lambda: _case_baseline(cfg_mgr, knowledge, orchestrator_profile_path, adapters))
    run_journal = RunJournal(cfg_mgr.data_dir / "runs.sqlite3")
    run_journal.initialize()
    task_state = TaskStateStore(cfg_mgr.data_dir)
    task_state.enabled = lambda: cfg_mgr.config.automation.task_state
    corrections = CorrectionStore(cfg_mgr.data_dir, lambda: cfg_mgr.config.automation.learn_corrections)
    abandoned_runs = AbandonedRuns(cfg_mgr.data_dir / "abandoned-runs.json")
    metrics = MetricsStore(cfg_mgr.data_dir / "metrics.sqlite3")

    metrics.initialize()
    for interrupted in run_journal.recover():
        metrics.record("turno_interrumpido", str(interrupted.get("engine") or ""))
    orchestrations = OrchestrationStore(cfg_mgr.data_dir / "orchestrations.sqlite3")
    orchestrations.initialize()
    orchestrator_profile_path = cfg_mgr.data_dir / "orchestrator.json"
    # Working copies of parallel delegations never survive a restart (their run is gone); those of versions
    # still waiting for the owner's choice do, and their `resolve` needs them.
    worktrees.discard_orphans(cfg_mgr.data_dir / "worktrees", orchestrations.pending_version_roots(),
                              rescue_dir=cfg_mgr.data_dir / "interrupted-tasks")
    previews = preview.PreviewStore()
    preview_ports = preview.PortHistory(cfg_mgr.data_dir / "preview_ports.json")
    download_registry: dict[str, Path] = DownloadRegistry()
    session = SessionStore(cfg_mgr, project_use)
    state_lock = session.lock
    load_state = session.load
    save_state = session.save
    remember_engine_conversation = session.remember_engine_conversation
    remember_conversation_choice = session.remember_conversation_choice
    add_recent_workdir = session.add_recent_workdir
    project_access = ProjectAccess(cfg_mgr, session)
    ensure_registered_project = project_access.ensure_registered
    workspace_root = project_access.workspace_root
    _run_git_cmd = run_git
    _git_toplevel = git_toplevel

    async def _resolve_git_workdir(workdir: str | None) -> Path:
        async with state_lock:
            state = load_state()
        directory = await ensure_registered_project(
            Path(workdir or state.get("workdir") or cfg_mgr.config.default_workdir)
        )
        # Projects can be a subfolder of a repository: run Git from the root so the paths
        # reported by status, diff, stage and revert all mean the same file.
        if not directory.is_dir():
            return directory
        top = await _git_toplevel(directory)
        # FSG-21: a project inside a repository that starts at the home folder (dotfiles) or at a protected folder must not
        # make stage, revert, commit or stash act on all of it.
        home = Path.home().resolve()
        if top != directory and (top.resolve() == home or is_home_or_above(top) or is_protected(top)):
            raise HTTPException(status_code=403, detail="Open a project: the home folder and disk root are not browsed.")
        return top

    # Shared by several route modules.
    background_tasks: set[asyncio.Task[None]] = set()
    usage = UsageService(cfg_mgr, adapters, metrics, background_tasks)  # quota and failures of each engine
    capability_probes = ProbeStore(cfg_mgr.data_dir / "capability_probes.json")
    # How many orchestrator suggestions wait (slow to count), kept 15 s; the orchestrator settings empty it.
    orch_suggestions_cache = TimedValue[int](15.0)
    schedules = ScheduleStore(cfg_mgr.data_dir / "schedules.json")
    schedule_results = ResultStore(cfg_mgr.data_dir / "schedule-results.json")
    team_triggers = Triggers(cfg_mgr.data_dir / "team-triggers.json", schedules.all)
    team_history = TeamHistory(cfg_mgr.data_dir / "team-history.json")
    contracts = ContractStore(cfg_mgr.data_dir / "contracts.json")  # executable task contracts (block 10)
    helper = HelperEngine(  # who does Loro's small jobs (block 9): none by default
        settings=lambda: cfg_mgr.config.automation,
        available=lambda: {a.engine_id for a in adapters.list_adapters() if a.is_available(cfg_mgr.config)},
        quota=usage.quota_remaining,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        # uvicorn installs its own logging config at startup; re-apply our file & filter config afterwards.
        apply_log_settings(cfg_mgr.log_file, cfg_mgr.config.logs, _log_buffer)
        prune_expired_logs(cfg_mgr.log_file, cfg_mgr.config.logs.retention_days)
        logger.info("Loro server started (data dir: %s)", cfg_mgr.data_dir)
        async def confirm_when_listening() -> None:
            """An update counts as started only once Loro itself answers on its port: the lifespan runs before uvicorn
            binds it, and another program holding the port must not count."""
            for _ in range(240):
                if await asyncio.to_thread(app_update.answers_as_loro, cfg_mgr.config.port):
                    break
                await asyncio.sleep(0.5)
            else:
                return  # never listened: the waiter brings the old program back
            app_update.confirm_started()  # after an update: it worked, the waiter keeps the new program
            if app_update.is_packaged():
                rolled_back = await asyncio.to_thread(app_update.settle_attempt, cfg_mgr.data_dir, __version__)
                if rolled_back:
                    logger.warning("The update to %s did not start and was rolled back; it is not tried again by itself", rolled_back)

        confirming = asyncio.create_task(confirm_when_listening())
        await asyncio.to_thread(awake.apply, cfg_mgr.config.keep_awake)
        async def warm_up() -> None:
            # Ask the slow questions once now, so the first screen that needs them does not wait.
            try:
                await asyncio.gather(usage.all(), describe_engines(cfg_mgr.config))
            except Exception:
                logger.warning("Could not warm up the engine data", exc_info=True)

        async def warm_up_voice() -> None:
            await asyncio.to_thread(local_speech.warm_up, i18n.language())
            await asyncio.to_thread(local_speech.warm_up_dictation, i18n.language())

        async def dispatch_queue() -> None:
            # Most changes dispatch at once; this covers whatever else held the server for a while.
            while True:
                await asyncio.sleep(QUEUE_POLL_SECONDS)
                try:
                    await app.state.prompt_queue.dispatch()
                except Exception:
                    logger.warning("The queue check failed", exc_info=True)

        async def follow_auto_update() -> None:
            # The owner turned it on: look for a new version a few minutes after the start and then every six hours.
            await asyncio.sleep(300)
            while True:
                try:
                    await app.state.auto_update_once()
                except Exception:
                    logger.warning("The automatic update check failed", exc_info=True)
                await asyncio.sleep(6 * 3600)

        async def daily_log_prune() -> None:
            while True:
                await asyncio.sleep(86400)
                prune_expired_logs(cfg_mgr.log_file, cfg_mgr.config.logs.retention_days)
                try:
                    await asyncio.to_thread(corrections.prune)  # the owner's reasons: 90 days
                except Exception:
                    logger.warning("The corrections could not be pruned", exc_info=True)
                try:
                    await asyncio.to_thread(turn_history.prune)
                except Exception:
                    logger.warning("The activity of old turns could not be pruned", exc_info=True)
                try:
                    await asyncio.to_thread(maintenance.prune_case_bank, case_bank)
                except Exception:
                    logger.warning("The case bank could not be pruned", exc_info=True)
                try:
                    await asyncio.to_thread(maintenance.prune_task_state, task_state)
                except Exception:
                    logger.warning("The saved task states could not be pruned", exc_info=True)

        async def scheduled_backups() -> None:
            while True:
                try:
                    await asyncio.to_thread(backup_if_due, cfg_mgr.data_dir, cfg_mgr.config.backup_every_hours)
                except Exception:
                    logger.warning("The scheduled backup failed", exc_info=True)
                await asyncio.sleep(600)

        async def renew_certificate() -> None:
            # Let's Encrypt certificates last 90 days; the renewed file is picked up on the next restart.
            while cfg_mgr.config.tls_cert_path == str(tailscale.certificate_paths(cfg_mgr.data_dir)[0]):
                try:
                    name = await asyncio.to_thread(tailscale.dns_name)
                    await asyncio.to_thread(tailscale.fetch_certificate, cfg_mgr.data_dir, name)
                except RuntimeError as exc:
                    logger.warning("Could not renew the certificate: %s", exc)
                await asyncio.sleep(86400)

        renewal = asyncio.create_task(renew_certificate())
        backups = asyncio.create_task(scheduled_backups())
        warming = asyncio.create_task(warm_up())
        voice_warming = asyncio.create_task(warm_up_voice())
        pruner = asyncio.create_task(daily_log_prune())

        async def follow_terminals() -> None:
            while True:
                await asyncio.sleep(1)
                try:
                    if await asyncio.to_thread(terminals.tick, time.monotonic()):
                        notify_event(cfg_mgr.config.notify_webhook_url, {"type": "terminal"})
                except Exception:  # one bad pass must not end the watch for the rest of the run
                    logger.warning("The terminal watch failed", exc_info=True)

        terminal_watch = asyncio.create_task(follow_terminals())

        async def follow_schedules() -> None:
            while True:
                await asyncio.sleep(30)
                try:
                    if app.state.run_due_tasks is not None:
                        await app.state.run_due_tasks()
                except Exception:  # a malformed task must not stop every scheduled task until the next restart
                    logger.warning("Checking the scheduled tasks failed", exc_info=True)

        async def watch_resources() -> None:
            ticks = 0
            while True:
                await asyncio.sleep(5)
                try:
                    engine_processes.refresh()
                    if cfg_mgr.config.keep_awake and not awake.active():
                        await asyncio.to_thread(awake.apply, True)
                    ticks += 1
                    if ticks == 6:
                        ticks = 0
                        await asyncio.to_thread(local_speech.unload_idle)
                except Exception:
                    logger.warning("The resource watch failed", exc_info=True)

        schedule_watch = asyncio.create_task(follow_schedules())
        resource_watch = asyncio.create_task(watch_resources())
        queue_watch = asyncio.create_task(dispatch_queue())
        update_watch = asyncio.create_task(follow_auto_update())
        if system_limits.platform_kind() == "macos":
            await egress.start()
        try:
            yield
        finally:
            await egress.stop()
            queue_watch.cancel()
            update_watch.cancel()
            confirming.cancel()
            resource_watch.cancel()
            schedule_watch.cancel()
            terminal_watch.cancel()
            warming.cancel()
            voice_warming.cancel()
            pruner.cancel()
            backups.cancel()
            renewal.cancel()
            await asyncio.to_thread(terminals.shutdown)
            await asyncio.to_thread(awake.stop)

    app = FastAPI(title="loro-api", version=__version__, lifespan=lifespan)
    @app.exception_handler(HTTPException)
    async def translated_error(request: Request, exc: HTTPException) -> Response:
        if isinstance(exc.detail, str):
            headers = dict(exc.headers or {})
            if exc.detail == BUSY_MESSAGE:
                headers["X-Loro-Error"] = "busy"  # clients react to the code, whatever the language
            exc = HTTPException(exc.status_code, i18n.translate_error(exc.detail), headers)
        return await http_exception_handler(request, exc)

    async def unusable_path(request: Request, exc: Exception) -> Response:
        """A path with a NUL or an endless name is a bad request, wherever it was opened; anything else is still ours."""
        if "null byte" in str(exc) or "null character" in str(exc) or getattr(exc, "errno", None) == errno.ENAMETOOLONG:
            return await http_exception_handler(request, HTTPException(400, i18n.translate_error("Invalid path")))
        raise exc

    app.add_exception_handler(ValueError, unusable_path)
    app.add_exception_handler(OSError, unusable_path)

    audit.configure(cfg_mgr.data_dir, lambda: cfg_mgr.config.notify_webhook_url)
    project_secrets.configure(cfg_mgr.data_dir)
    model_names.configure(cfg_mgr.data_dir / "model-names.json")

    @app.middleware("http")
    async def log_slow_requests(request: Request, call_next: Any) -> Any:
        """Leave a trace of requests that hang, with the lock state that usually explains why."""
        started = time.monotonic()
        response = await call_next(request)
        elapsed = time.monotonic() - started
        if elapsed > SLOW_REQUEST_SECONDS and not request.url.path.startswith(("/chat/stream", "/ws/")):
            logger.warning(
                "Slow request %s %s: %.1fs (agent running: %s, session state locked: %s)",
                request.method, request.url.path, elapsed, slots.busy(), state_lock.locked(),
            )
        # Trace of the relay / knowledge / orchestrator features: every change, and every failure.
        path = request.url.path
        if path.startswith(AUDITED_PATHS) and (request.method != "GET" or response.status_code >= 400):
            logger.info("API %s %s -> %d (%.0f ms)", request.method, path, response.status_code, elapsed * 1000)
        return response
    device_store = DeviceStore(cfg_mgr.data_dir / "devices.json")
    send_ledger = SendLedger()
    app.add_middleware(BearerAuthMiddleware, cfg_mgr=cfg_mgr, device_store=device_store)

    static_dir = _resource_path("web/static")
    if static_dir.is_dir():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
















    # ----- Scheduled tasks (AUT-01) -----




    prompt_queue = PromptQueue(
        QueueStore(cfg_mgr.data_dir / "queue.sqlite3"), default_workdir=lambda: cfg_mgr.config.default_workdir,
        # The runs and the turns need the queue: they are built below, and looked up when called.
        reserve=lambda item: runs.reserve_queued(item), start=lambda item, slot: start_queued_item(item, slot),
        cancel=lambda item: runs.cancel_blocker(item), folder_of=lambda item: runs.folder_of(item),
        shares=shares_folder, blocker_kind=lambda item: runs.blocker_kind(item),
        blocker_reason=lambda item: runs.blocker_reason(item),
        quota_remaining=usage.quota_remaining,
        release=lambda slot: slots.release(slot) if isinstance(slot, RunSlot) else None,
    )
    prompt_queue.initialize()
    app.state.prompt_queue = prompt_queue
    team_board = TeamBoard(announce=prompt_queue.announce)  # 64: background executors, live
    usage.notices = QuotaNotices(announce=prompt_queue.announce)  # C-59: «out of quota», to every client
    app.state.team_board = team_board
    # ORQ-VISTA: the tasks of a turn in the foreground, for the «Live» tab (its notes stay on the board above).
    foreground_board = TeamBoard(announce=prompt_queue.announce, event="orchestration_live", keep_notes=False)
    app.state.foreground_board = foreground_board
    # CAP-13: the team's board, questions and decisions of every orchestration.
    team_talk = TeamTalk(orchestrations, announce=prompt_queue.announce)
    app.state.team_talk = team_talk
    app.state.background_jobs = background_jobs  # read by the tests
    def orchestration_folder(orchestration_id: str) -> str | None:
        orch = orchestrations.get(orchestration_id) if orchestration_id else None
        return str(orch["workdir"]) if orch else None

    app.include_router(queue_router(prompt_queue, lambda: set(engine_manifests.ids()),
                                    check_folder=project_access.ensure_agent_folder,
                                    orchestration_folder=orchestration_folder))

    # Shared services (REV-068): typed objects instead of helpers looked up late by name.
    activity = ActivityService(
        slots=slots, background_jobs=background_jobs, board=board, prompt_queue=prompt_queue, copies=copies,
        schedule_results=schedule_results, abandoned_runs=abandoned_runs, run_journal=run_journal,
        orchestrations=orchestrations, knowledge_store=knowledge_store,
        orchestrator_profile_path=orchestrator_profile_path, orch_suggestions_cache=orch_suggestions_cache,
        capability_probes=capability_probes,
    )
    activity.team_talk = team_talk
    knowledge.stale_enabled = lambda: cfg_mgr.config.automation.stale_memories

    async def stale_memories_row() -> dict[str, Any] | None:
        if not cfg_mgr.config.automation.stale_memories:
            return None
        async with state_lock:
            workdir = str(load_state().get("workdir") or "")
        return await asyncio.to_thread(knowledge.stale_summary, workdir) if workdir else None

    activity.stale_memories = stale_memories_row
    activity.team_board = team_board

    def _team_owner_changed() -> None:
        activity.forget_count()
        activity.publish()

    team_talk.owner_changed = _team_owner_changed
    turn_copies = TurnCopies(cfg_mgr, copies)
    turn_knowledge = TurnKnowledge(cfg_mgr, session, knowledge, mcp_grants, copies, conversation_notes)
    turn_knowledge.task_state = task_state
    turn_knowledge.run_journal = run_journal
    runs = RunService(
        cfg_mgr=cfg_mgr, session=session, session_update_lock=session_update_lock, slots=slots,
        background_jobs=background_jobs, board=board, prompt_queue=prompt_queue, copies=copies,
        turn_copies=turn_copies, get_adapter=get_adapter, abandoned_runs=abandoned_runs, metrics=metrics,
        download_registry=download_registry, activity=activity, usage=usage, artifacts=artifact_gallery,
    )
    turns = TurnPipeline(
        cfg_mgr=cfg_mgr, session=session, copies=copies, turn_copies=turn_copies, knowledge=turn_knowledge,
        get_adapter=get_adapter, run_journal=run_journal, project_use=project_use, prompt_queue=prompt_queue,
        turn_history=turn_history, context_hints=context_hints, task_store=task_store, runs=runs, usage=usage,
        case_bank=case_bank, team_triggers=team_triggers, contracts=contracts,
    )





    # --- route modules (tarea 19) ---
    ctx = ServerContext(
        _git_toplevel=_git_toplevel, _resolve_git_workdir=_resolve_git_workdir,
        _run_git_cmd=_run_git_cmd, abandoned_runs=abandoned_runs, adapter_for=adapter_for,
        adapters=adapters, add_recent_workdir=add_recent_workdir, background_jobs=background_jobs,
        background_tasks=background_tasks, board=board, capability_probes=capability_probes, cfg_mgr=cfg_mgr,
        context_hints=context_hints, copies=copies, device_store=device_store,
        download_registry=download_registry, ensure_registered_project=ensure_registered_project,
        ensure_agent_folder=project_access.ensure_agent_folder, opened_roots=project_access.opened_roots,
        get_adapter=get_adapter, knowledge=knowledge, knowledge_store=knowledge_store,
        load_state=load_state, local_speech=local_speech, mcp_grants=mcp_grants, metrics=metrics,
        on_restart_requested=on_restart_requested, orch_suggestions_cache=orch_suggestions_cache,
        orchestrations=orchestrations, orchestrator_profile_path=orchestrator_profile_path,
        patch_adapter=patch_adapter, preview_ports=preview_ports, previews=previews,
        project_use=project_use, prompt_queue=prompt_queue, prompt_store=prompt_store,
        remember_conversation_choice=remember_conversation_choice,
        remember_engine_conversation=remember_engine_conversation, run_journal=run_journal, session=session,
        save_state=save_state, schedule_results=schedule_results, schedules=schedules, team_triggers=team_triggers,
        team_history=team_history, contracts=contracts,
        send_ledger=send_ledger, session_update_lock=session_update_lock, slots=slots,
        state_lock=state_lock, task_store=task_store, team_board=team_board, foreground_board=foreground_board,
        team_talk=team_talk, terminals=terminals,
        turn_history=turn_history, workspace_root=workspace_root, workspace_write_lock=workspace_write_lock,
        # the shared services (REV-068)
        task_state=task_state, case_bank=case_bank, conversation_notes=conversation_notes, artifact_gallery=artifact_gallery, activity=activity, runs=runs, turns=turns, turn_copies=turn_copies, turn_knowledge=turn_knowledge,
        usage=usage, awake=awake,
    )
    ctx.corrections = corrections
    ctx.helper = helper
    ctx.learner = _learner(cfg_mgr, corrections, knowledge_store, adapters, usage, helper)
    routes_auth.register(app, ctx)
    routes_setup.register(app, ctx)
    routes_voice.register(app, ctx)
    routes_performance.register(app, engine_processes, slots)
    routes_projects.register(app, ctx)
    routes_git.register(app, ctx)
    routes_terminal.register(app, ctx)
    _x_conversation_list = routes_conversation_list.register(app, ctx)
    _list_enriched_conversations: Any = _x_conversation_list["_list_enriched_conversations"]
    ctx._list_enriched_conversations = _list_enriched_conversations
    _x_relays = routes_relays.register(app, ctx)
    RELAY_SOURCES: Any = _x_relays["RELAY_SOURCES"]
    ctx.RELAY_SOURCES = RELAY_SOURCES
    read_source_messages: Any = _x_relays["read_source_messages"]
    ctx.read_source_messages = read_source_messages
    _x_knowledge = routes_knowledge.register(app, ctx)
    _current_workdir: Any = _x_knowledge["_current_workdir"]
    ctx._current_workdir = _current_workdir
    routes_activity.register(app, ctx)
    routes_conversations.register(app, ctx)
    routes_conversation_notes.register(app, ctx)
    routes_contracts.register(app, ctx)
    routes_conversation_team.register(app, ctx)
    routes_artifacts.register(app, ctx)
    routes_chat_runs.register(app, ctx)
    routes_sandbox.register(app, ctx)
    routes_tools.register(app, ctx)
    start_queued: Callable[[dict[str, Any], RunSlot], Awaitable[LiveRun]] = (
        routes_streams.register(app, ctx)["start_queued"])
    routes_schedules.register(app, ctx)
    routes_maintenance.register(app, ctx)
    routes_cases.register(app, ctx)
    routes_comparisons.register(app, ctx)
    routes_acp_engines.register(app, ctx, acp_engines)
    routes_system_limits.register(app, ctx, egress)
    routes_loops.register(app, ctx)
    _x_orchestrator = routes_orchestrator.register(app, ctx)
    available_engines: Any = _x_orchestrator["available_engines"]
    ctx.available_engines = available_engines
    orchestration_child_runner: Any = _x_orchestrator["orchestration_child_runner"]
    ctx.orchestration_child_runner = orchestration_child_runner
    orchestration_runs: Any = _x_orchestrator["orchestration_runs"]
    ctx.orchestration_runs = orchestration_runs
    parallel_tools_for: Any = _x_orchestrator["parallel_tools_for"]
    ctx.parallel_tools_for = parallel_tools_for
    ctx.capability_prober = _x_orchestrator["capability_prober"]
    ctx.take_probe_notices = _x_orchestrator["take_probe_notices"]
    touched_files: Any = _x_orchestrator["touched_files"]
    ctx.touched_files = touched_files
    _x_orchestrator_settings = routes_orchestrator_settings.register(app, ctx)
    start_orchestration_turn: Any = _x_orchestrator_settings["start_orchestration_turn"]
    ctx.start_orchestration_turn = start_orchestration_turn
    ctx.principal_context_stream = _x_orchestrator_settings["principal_context_stream"]
    _x_background = routes_background.register(app, ctx)
    start_background: Any = _x_background["start_background"]
    ctx.start_background = start_background
    begin_orchestration_turn: Any = _x_background["begin_orchestration_turn"]

    async def start_queued_item(item: dict[str, Any], slot: Any) -> LiveRun:
        """A queued message goes out as a normal turn, or (C-105) as a turn of the orchestration it is for: the
        clients then follow it with the orchestration's own events."""
        if item["engine"] != "orchestrator":
            return await start_queued(item, slot)
        i18n.set_language(item["language"])
        try:
            started = await begin_orchestration_turn(
                {"orchestration_id": item["conversation_id"], "image_ids": [a["id"] for a in item["attachments"]]},
                str(item["prompt"]).strip(), "", "")
        except HTTPException as exc:
            if (exc.headers or {}).get("X-Loro-Error") == "orchestration_working":
                raise NotYet from exc  # its previous turn is still closing, or a report took the principal
            raise
        if not isinstance(started, LiveRun):  # the profile changed and the owner has to decide first
            raise RuntimeError(i18n.t("The principal of the orchestrator changed: send this message again to choose."))
        return started
    routes_orchestration_live.register(app, ctx)
    routes_versions.register(app, ctx)
    routes_sockets.register(app, ctx)
    routes_engines.register(app, ctx)
    # --- end of route modules ---
    return app
