# Loro: Technical Document

*Spanish version: [architecture.es.md](architecture.es.md).*

Complete architecture of Loro: server, engines, orchestrator, shared knowledge, web client, and Android app. Written by reading the actual code (December 2026). Where something could not be confirmed, the chapter notes it under "Pending verification" or "Gotchas".

## Contents

1. [Server: core, startup, security, and persistence](#1-server-core-startup-security-and-persistence)
2. [Engines and turns](#2-engines-and-turns)
3. [The orchestrator](#3-the-orchestrator)
4. [Shared knowledge, MCP server, projects, and automation](#4-shared-knowledge-mcp-server-projects-and-automation)
5. [Web client](#5-web-client-pages-scripts-styles-local-state-and-tests)
6. [Android app](#6-android-app-compose-data-networking-voice-and-tests)

Each chapter has its own table of contents. HTTP routes are described in chapters 1 to 4; the clients (5 and 6) cite them exactly as they call them.



---

# 1. Server: core, startup, security, and persistence

> Technical chapter on the Loro server (`server/loro_api`). Written by reading the actual code; when something is
> not completely clear, it is stated explicitly in the "Gotchas" or "Pending verification" section.
> Routes are cited as registered by FastAPI. Routes with two decorators (e.g., `/config` and
> `/api/setup/config`) are aliases: they return the same response.

### Contents

1. [Scope and general map](#1-scope-and-general-map)
2. [`server.py`: application assembly](#2-serverpy-application-assembly)
3. [`config.py`: settings, token, and data paths](#3-configpy-settings-token-and-data-paths)
4. [`middleware.py`: authentication, origins, and limits](#4-middlewarepy-authentication-origins-and-limits)
5. [`tls.py`: self-signed HTTPS and TLS materials](#5-tlspy-self-signed-https-and-tls-materials)
6. [`tailscale.py`: direct access via Tailscale and Let's Encrypt certificate (DNS-01)](#6-tailscalepy-direct-access-via-tailscale-and-lets-encrypt-certificate-dns-01)
7. [Authentication and pairing](#7-authentication-and-pairing)
8. [Path protection, output guard, and audit](#8-path-protection-output-guard-and-audit)
9. [Index of endpoints from §2 to §9](#9-index-of-endpoints-from-2-to-9)
10. [Sessions and runs](#10-sessions-and-runs): `session_store`, `run_slots`, `run_service`, `live_run`, `run_journal`, `abandoned_runs`, `sends`
11. [Prompt queue](#11-message-queue-prompt_queuepy): `prompt_queue.py` and `/queue` routes
12. [Sockets and streams](#12-sockets-and-streams-routessocketspy-and-routesstreamspy): chat and terminal WebSockets, SSE, and `seq` cursor
13. [Persistence](#13-persistence): inventory, atomic writes, defensive reads, SQLite, encrypted backups, caches
14. [Maintenance and startup](#14-maintenance-and-startup): `cli.py`, tray, autostart, updates, logging, metrics, quotas, language
15. [Repository structure, tests, and workflow](#15-repository-structure-tests-and-workflow)
16. [Checks performed in this review](#16-checks-performed-in-this-review)
17. [Open items and risks in this chapter](#17-pending-items-and-chapter-risks)

---

### 1. Scope and general map

Loro is a local FastAPI server (`server/loro_api`) that the owner uses from the web (`server/loro_api/web`),
the Android app, and the orchestrator. This chapter covers the **core**: how it starts, how it is configured, who can
get in, and how state is stored.

```mermaid
flowchart LR
    subgraph Clientes["Clients"]
        W[Web / PWA]
        A[Android App]
        T[Mac Tray]
    end
    subgraph Servidor["server.py · create_app()"]
        M[BearerAuthMiddleware]
        R["Registered routes/*"]
        S[("JSON and SQLite stores<br/>in the data folder")]
    end
    W -- HTTPS / WS / SSE --> M
    A -- HTTPS + device token --> M
    T -- one-time local session --> M
    M --> R --> S
```

Supporting packages that appear during assembly and have their own chapter: `run_service`, `prompt_queue`,
`orchestrator/`, `adapters/`, `knowledge_*`. Here we only describe what this chapter needs from them.

---

### 2. `server.py`: application assembly

**Purpose.** It is the single place where all services are built and all routes are registered.
The function `create_app(cfg_mgr=None, on_restart_requested=None) -> FastAPI` does not start anything on its own: it returns
the application. Whatever starts it (uvicorn, in `cli.py` and in the tray) is outside the scope of this chapter.

**Files.** `server/loro_api/server.py` (574 lines). It re-exports constants from `server_shared.py` (limits,
upload extensions, `API_LEVEL`, `SERVER_FEATURES`, etc.) for tests and callers.

#### 2.1 Startup order inside `create_app`

Order matters because several steps depend on previous ones:

| Step | What it does | Note |
|---|---|---|
| 1 | `ConfigManager` (or the one passed in) and `ProjectUse` | `project-use.json` in the data folder |
| 2 | `protect_data_dir(data_dir)` | Keeps the data folder (token, databases) out of `[[SEND_FILE]]` |
| 3 | `purge_old_files` | `UPLOAD_PREFIX` attachments older than 30 days; `loro_archive_` zips older than 24 h |
| 4 | `apply_log_settings` and `prune_expired_logs` | Configures logging before touching anything else |
| 5 | `create_registry(data_dir)` | Engine adapters (`adapters/`) |
| 6 | SQLite stores and initialization | `turn-activity.sqlite3`, `knowledge.sqlite3`, `prompts.sqlite3`, `runs.sqlite3`, `orchestrations.sqlite3`, `metrics.sqlite3` |
| 7 | `task_store.interrupt_running_relays()` | On startup, relays left mid-run are marked interrupted |
| 8 | `run_journal.recover()` | Each interrupted turn is counted in metrics as `turno_interrumpido` |
| 9 | `worktrees.discard_orphans(...)` | Deletes orphan worktrees, except those from versions awaiting owner decision |
| 10 | `SessionStore`, `ProjectAccess`, git helpers | Session state (`state.json`) |
| 11 | `UsageService`, `ProbeStore`, `ScheduleStore`, `ResultStore` | Quotas, capability probes, schedules |
| 12 | `lifespan` (background tasks) | See 2.3 |
| 13 | `app.add_middleware(BearerAuthMiddleware, ...)` | Authentication for everything |
| 14 | `PromptQueue` with `QueueStore` | Prompt queue (see §11) |
| 15 | `TeamBoard`, `TeamTalk`, `ActivityService`, `RunService`, `TurnPipeline` | Shared services |
| 16 | `ServerContext` and `routes_*.register(app, ctx)` | All routes, see 2.4 |

#### 2.2 Custom HTTP middleware

In addition to `BearerAuthMiddleware`, `create_app` registers an `@app.middleware("http")` middleware
(`log_slow_requests`) that:

- logs a warning when a request takes longer than `SLOW_REQUEST_SECONDS` (5 s), indicating whether a
  turn is occupying the server (`slots.busy()`) and whether session state is locked (`state_lock.locked()`);
  `/chat/stream` and `/ws/` are excluded;
- records a trace (`API <method> <path> -> <code>`) of audited routes (`AUDITED_PATHS`) when they are
  writes or fail.

There is also an `HTTPException` handler that translates `detail` using `i18n.translate_error`. The
`BUSY_MESSAGE` adds the header `X-Loro-Error: busy`, so clients can react by code rather than by
text, regardless of language.

#### 2.3 `lifespan`: background tasks

When the server starts, `lifespan` launches these asynchronous tasks and cancels them on shutdown:

| Task | Interval | What it does |
|---|---|---|
| `renew_certificate` | 24 h | Only if the certificate is the Tailscale one (see §6): requests renewal via `tailscale cert`. The renewal takes effect on the next restart |
| `scheduled_backups` | 600 s | `backup_if_due(data_dir, backup_every_hours)` from `db_backup.py` (encrypted backups; see §13.5) |
| `warm_up` | once | Fetches engine usage and `describe_engines` so the first screen does not wait |
| `warm_up_voice` | once | Preloads local voice (`local_speech`) in the current language |
| `dispatch_queue` | `QUEUE_POLL_SECONDS` = 15 s | Retries queue dispatch (`prompt_queue.dispatch()`) |
| `daily_log_prune` | 86400 s | Prunes expired logs |
| `follow_terminals` | 1 s | `terminals.tick`; if anything changes, notifies via webhook |
| `follow_schedules` | 30 s | Runs due schedules (`app.state.run_due_tasks`) |

Note: `dispatch_queue` is not the primary mechanism. Most changes to the queue dispatch
immediately; this task covers items that remained waiting while the server was busy.

#### 2.4 Routes: who registers them

`create_app` builds a `ServerContext` (`routes/context.py`) with all services and calls each
`register(app, ctx)` in this order: `auth`, `setup`, `voice`, `projects`, `git`, `terminal`,
`conversation_list`, `relays`, `knowledge`, `activity`, `conversations`, `conversation_notes`,
`conversation_team`, `artifacts`, `chat_runs`, `sandbox`, `tools`, `streams`, `schedules`, `maintenance`,
`orchestrator`, `orchestrator_settings`, `background`, `orchestration_live`, `versions`, `sockets`, `engines`.

Some `register` calls return dependencies that are injected back into the context for subsequent routes:

- `relays` returns `RELAY_SOURCES` and `read_source_messages`;
- `knowledge` returns `_current_workdir`;
- `conversation_list` returns `_list_enriched_conversations`;
- `streams` returns `start_queued`, which `start_queued_item` uses to dispatch queued messages;
- `orchestrator` returns `available_engines`, `orchestration_child_runner`, `orchestration_runs`,
  `parallel_tools_for`, `capability_prober`, `take_probe_notices`, `touched_files`;
- `orchestrator_settings` returns `start_orchestration_turn` and `principal_context_stream`;
- `background` returns `start_background` and `begin_orchestration_turn`.

**Gotcha — registration order:** dependencies are passed via the mutable context after each `register`.
If a route in a module registered earlier uses `ctx.X` before another module assigns it, it fails at runtime
(not at import time). Any change to the order must be verified with the test suite.

**Gotcha — `start_queued_item`:** a queued message with `engine == "orchestrator"` does not take the normal
turn path. It is redirected to `begin_orchestration_turn` (C-105: the server queue also serves the
orchestrator, shared between mobile and web). If the orchestrator profile has changed, the turn does not start and
`RuntimeError` is raised: the owner must resend the message to decide.

#### 2.5 Global state and locks

| Object | Key | Notes |
|---|---|---|
| `state_lock` (from `SessionStore.lock`) | Protects `state.json` | Always `async with state_lock` before `load_state()` |
| `session_update_lock` | Serializes session updates in `RunService` | Distinct from `state_lock` |
| `workspace_write_lock` | Writes to the workspace | Project file operations |
| `slots` (`RunSlots`) | One turn per folder, except shared folders | See §10.3 |
| `background_jobs` | Delegations running autonomously, per orchestration | Read by tests |
| `background_tasks` | Set of live `asyncio.Task` objects | Shared by several routes |

#### 2.6 Endpoints

`server.py` does not define routes of its own: it only registers middleware and each module's `register`. The routes in
this chapter live in `routes/auth.py` (§7), `routes/setup.py` (token, §7.6; settings and logs, §14.7),
`routes/sockets.py`, and `routes/streams.py` (§12). `StaticFiles` is mounted at `/static` when `web/static` exists.

#### 2.7 Gotchas

- `create_app` has side effects when called: it creates folders, opens databases, purges files, and can
  rebuild worktrees. Tests that call it must point to a temporary data directory.
- `AUDITED_PATHS`, `AUDITED_EVENTS`, and `AUDITED_FIELDS` come from `server_shared.py`; adding a sensitive route
  without adding it there leaves that route out of the trace.
- Importing `server_shared` re-exports many names with `# noqa: F401`. Many tests depend on
  them; they cannot be removed without checking `tests/`.

---

### 3. `config.py`: settings, token, and data paths

**Purpose.** It is the single source of server configuration: where the data folder is,
which port and host to use, the owner's access token, per-engine settings, and logging settings. It also
contains file utilities (atomic writes, data folder locking, temporary file cleanup).

**Files.** `config.py` (649 lines). Used by virtually every module via `cfg_mgr`.

#### 3.1 Key functions and classes

| Name | Function |
|---|---|
| `atomic_write_text(path, content, mode=None)` | Writes to a uniquely named sibling temporary file, calls `fsync` and `os.replace`. On failure, deletes the temp file and leaves the original intact |
| `acquire_data_dir_lock(data_dir)` | Non-blocking exclusive lock (`fcntl.flock` on macOS/Linux, `msvcrt.locking` on Windows) on `.loro.lock` **and** `.voxnode.lock`. Writes the PID to the file. Raises `RuntimeError("Another Loro server is already using …")` |
| `env_value(name)` | Reads `LORO_X`; if missing, `VOXNODE_X` (compatibility) |
| `current_tool_name(name)` | Translates legacy `voxnode_x` names to `loro_x` |
| `get_default_data_dir()` | Data folder: `LORO_DATA_DIR`, or the current directory if it has `.env` and `state.json`, or the standard OS path |
| `migrate_default_data_dir()` / `migrate_legacy_data_dir(...)` | Moves the data folder from the old name (`VoxNode`) to the new one (`Loro`) and leaves a symlink under the old name. Returns `none`, `linked`, `moved`, `both`, or `busy` |
| `detect_agy_bin()` | Searches for the `agy` binary in typical Windows, macOS, and Linux locations |
| `default_projects_dirs()` | Default project folders (`~/proyectos`, `~/Projects`, `~/Developer`…) that exist, or the home directory |
| `purge_old_files(directory, prefix, max_age)` | Deletes files matching that prefix older than `max_age`. Does not touch anything else |
| `EngineSettings` | Per-engine preferences: `bin`, `default_model`, `default_effort`, `timeout_seconds` (30–7200, default 900), `permission`, `sandbox`, `knowledge_mcp` |
| `LogSettings` | Level, categories (`http`, `agents`, `orchestrator`, `client`), `privacy_mask`, `max_file_mb` (1–50), `backup_count` (1–20), `retention_days` (0–365) |
| `ServerConfig` | Dataclass with all settings (see 3.2). `to_public_dict()` omits `api_token` |
| `ConfigManager` | Loads, saves, and updates `config.json`. Methods: `_load`, `_save`, `update(patch)`, `reload()`, `regenerate_token()` |

#### 3.2 Main settings (`ServerConfig`)

| Field | Default | Effect |
|---|---|---|
| `api_token` | Generated with `secrets.token_urlsafe(32)` | Owner's master token |
| `host` / `port` | `127.0.0.1` / `8765` | Listen address |
| `public_url` | empty | Public address (proxy or tunnel); used in `Host` validation and in the QR code |
| `default_workdir` | home directory | Default working directory |
| `projects_dirs` | see `default_projects_dirs` | Folders that count as projects |
| `allow_remote_terminal` | `False` | Remote terminal (executes commands on the machine) |
| `allow_cloud_voice` | `False` | Sends response text to Microsoft cloud voices (REV-013) |
| `sandbox_turns` | `False` | Transactional turns in a worktree copy |
| `artifact_kinds` | `["md", "html", "txt"]` | File types sent to the gallery |
| `copy_changes` | `"approve"` | `"approve"` (Loro) or `"branch"` (Git branch) |
| `shared_folders` | `[]` | Folders where multiple projects can work simultaneously |
| `language` | `"es"` | `es`, `en`, or `auto` |
| `backup_every_hours` | `24` | Encrypted database backups; `0` disables (max 720) |
| `mcp_disabled_tools` | `[]` | Disabled MCP tools |
| `context_defaults` | `{}` | What Loro adds to a turn by default (`context_options.py`) |
| `mcp_action_timeout` | `240` | Timeout for MCP actions |
| `update_repository` | empty | Update repository (`updates.py`) |
| `onboarding_completed` | `False` | Initial setup completed |
| `tls_mode` | `"off"` | `off`, `self_signed`, or `custom` |
| `keep_awake` | `False` | Prevents the computer from sleeping due to inactivity while the server runs (§14.4) |
| `behind_proxy` | `False` | There is a proxy or tunnel in front: no request counts as "this machine" |
| `tls_cert_path` / `tls_key_path` | empty | Custom certificate (`custom` mode) |
| `notify_webhook_url` | empty | Alerts the owner when a turn needs attention |
| `logs` | `LogSettings()` | Logging settings |

#### 3.3 Loading and precedence

`ConfigManager._load()` applies this precedence for each value:

1. Value in `config.json` (if it exists and is a JSON object).
2. Environment variable `LORO_*` (or `VOXNODE_*`, compatibility).
3. Default value in code.

Before anything else, it reads `.env` in the data folder and in the current directory, with `override=False`: values already set
in the environment are not replaced.

Other loading rules:

- If `config.json` cannot be read, it is copied to `config.json.bad` and default values are used (SEC-14).
  That way the next save does not overwrite the file without leaving a backup.
- If the token is missing in both the file and the environment, a new one is generated.
- Migration: if the file lacks `engines` or lacks `api_token`, it is saved again on load.
- Engines: if `engines` does not exist, legacy flat keys (`agy_bin`, `codex_bin`,
  `claude_permission_mode`, `agy_timeout_seconds`…) are read and converted to the per-engine format.
- Each engine's `permission` falls back to the first value in the engine manifest if empty.
- `tls_mode` is normalized to lowercase. An unknown value is treated as `off` at startup, and `update()`
  only accepts `off`, `self_signed`, or `custom`.

#### 3.4 Writing

`ConfigManager.update(patch)` applies only recognized keys and validates each one. Then it calls
`_save`, which uses `atomic_write_text` with mode `0600` (it contains the token). Invalid keys are ignored
silently; no validation error is raised.

**Gotcha — `update` fails silently:** an out-of-range value (e.g. `port` outside 1–65535, unknown `tls_mode`,
or `copy_changes` other than `approve`/`branch`) changes nothing and reports nothing. Callers must
reread the config if they need to confirm the value.

**Gotcha — unvalidated `port` in `_load`:** at startup `int(raw.get("port") or ...)` is used with no range check.
A non-numeric value in `config.json` causes loading to fail.

#### 3.5 Data folder and locking

- Default path: `~/Library/Application Support/Loro` (macOS), `%APPDATA%\Loro` (Windows), or
  `~/.config/loro` (Linux). Old names (`VoxNode`, `voxnode`) are migrated with `migrate_default_data_dir`
  when the tray starts and remain as symlinks.
- `acquire_data_dir_lock` sets the folder mode to `0700` and acquires both lock files. Two servers
  cannot share the same state.
- Files in the data folder (token, databases, keys, and logs) are considered private:
  `protected_paths.protect_data_dir` marks it as protected (§8).

**Who calls it:** `cli.py` (step 8 of §14.1), before starting the server or tray.

---

### 4. `middleware.py`: authentication, origins, and limits

**Purpose.** It is a pure ASGI middleware (`BearerAuthMiddleware`) that decides, before any route,
whether an HTTP or WebSocket request may pass. It also applies security headers, upload size limits,
failed-attempt rate limiting, and forced reconnection of sockets and streams when a device is revoked.

**Files.** `middleware.py` (614 lines). Dependencies: `audit`, `i18n`, `config`, `devices`, `secret_compare`.

#### 4.1 Components

| Component | Description |
|---|---|
| `SESSION_COOKIE_NAME = "loro_session"`, `session_cookie_name(host)` | Web session cookie. Includes the server port in its name (`loro_session_8775`) because browsers share cookies across ports on the same host and, without it, a test server on `127.0.0.1:8799` and the real server overwrote each other's session. If `Host` has no port, the name is `loro_session`. Plain `loro_session` and `voxnode_session` (compatibility) are also accepted |
| `WEB_SHELL_PATHS` | `/`, `/app`, `/chat`, `/auth/session`, `/manifest.webmanifest`, `/sw.js`, `/icon-192.png`, `/icon-512.png` plus `/static/*`. They are public: they serve the page shell, not data |
| `CSP` | Page Content-Security-Policy: `default-src 'self'`, no external script origins; `frame-src 'self' https: http:` (the project explorer shows deployed sites); `frame-ancestors 'self'` |
| `SECURITY_HEADERS` | `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer` |
| `_behind_proxy` | Global variable set on each request from `config.behind_proxy` |
| `is_direct_local_scope(scope)` | True only if the peer is loopback, there are no proxy headers, and `behind_proxy` is off |
| `is_loopback_host_header(scope)` | DNS rebinding protection: the `Host` header must be loopback |
| `origin_allowed(scope, extra_hosts)` | Checks `Sec-Fetch-Site` (only `same-origin` or `none`) and `Origin` against `Host`, `X-Forwarded-Host`, and the host from `public_url` |
| `host_allowed(scope, cfg_mgr)` | Accepts loopback, IPs, `.local/.home/.lan/.internal/.ts.net` names, and the host from `public_url`. Any other dotted hostname is rejected with 421 |
| `limiter_key(ip)` | For IPv6, counts per /64 network (SEC-09): someone with a /64 cannot rotate addresses |
| `_client_ip_from_scope` | Uses proxy headers only if the peer is loopback (a local proxy); otherwise, the real peer IP |
| `close_live_connections(subjects, code, reason)` | Closes WebSockets (code 4401) and terminates SSE streams for the given subjects, or all |
| `_limited_receive(receive, limit)` | Cuts off the body when exceeding the limit (also works for chunked bodies with no declared length) |
| `UPLOAD_BODY_LIMITS` | `/upload` 128 MiB, `/workspace/upload` 512 MiB, checked before Starlette copies to disk |
| `_live_sockets`, `_live_streams` | Registries of open connections by subject (device id or `"master"`) |

#### 4.2 Decision flow in `BearerAuthMiddleware.__call__`

```mermaid
flowchart TD
    A[http/ws request] --> B{type http or websocket?}
    B -- no --> Z[pass through]
    B -- yes --> C{WS with disallowed Origin?}
    C -- yes --> R403[403 / close 4403]
    C -- no --> D{POST /auth/session or /pair?}
    D -- yes --> E[Origin OK + per-origin & global limits + 64 KiB size]
    E --> EE[login route]
    D -- no --> F{Web shell, preview, local /mcp/call, or read-only local setup?}
    F -- yes --> G[pass without token]
    F -- no --> H{Per-origin failure limit reached?}
    H -- yes --> R429[429]
    H -- no --> I[Extract token: Bearer or cookie]
    I --> J{Token = active device, session, or master token?}
    J -- no --> K{Global limit reached?}
    K -- yes --> R429
    K -- no --> R401[Record failure + 401]
    J -- yes --> L{No Authorization and not auth: valid host and origin?}
    L -- no --> R421[421 / 403]
    L -- yes --> M[Scope permissions: owner, read-only, logs, updates]
    M --> N{WebSocket?}
    N -- yes --> O[Register socket by subject]
    N -- no --> P[Upload limit + _run_revocable]
```

#### 4.3 Access rules by scope

- **Without a token**, only these pass: the web shell (`WEB_SHELL_PATHS`, `/static/`), previews `/preview/*`
  (which carry their own expiring per-port ticket), `POST /mcp/call` from the same machine (with the
  per-turn secret from Loro's MCP process), and initial setup routes `/setup`, `/ui`, `/welcome`,
  `/favicon.ico`, and `/api/setup/*` **only** if the request is direct local and non-writing.
- **Master or device token**: `auth_info = {"device_id": ..., "scope": ...}`. A device has
  `scope` `full` or `readonly`; the master token has `scope = "master"`.
- **Owner only** (master or the Mac itself): `/devices*`, `/api/setup/*` (writes), `/pair/code`,
  `/audit`; `/logs/config` and `/logs/clear`; `/updates` and `/mcp/config` writes. A paired device
  receives 403 "Only the owner…".
- **Read-only**: blocks WebSockets, any write (except `/auth/logout`), `/terminal*`, `/logs*`, and
  `/maintenance/diagnostics*`.
- **Cookies**: a request authenticated by cookie without an `Authorization` header must have a known `Host`
  (421 otherwise) and, if writing, a valid `Origin` (403 otherwise). `/auth/session` and `/auth/logout` are exempt.

#### 4.4 Failed-attempt rate limiting

- Per limiter key (IP or IPv6 /64 network): max **20 failures in 60 seconds** (`_max_failures`, `_window_seconds`).
- Global limit: **200 failures in 60 seconds** across all addresses (`_max_global_failures`). Never applies
  to loopback addresses.
- On the general API, the middleware checks the per-origin limit **before authenticating** and only checks the
  global limit if authentication fails. On `POST /auth/session` and `POST /pair`, it checks both before entering the route.
- Audit records `access_failed` when an origin opens a new failure window (not on every failure, so
  a flood does not evict real events); upon reaching 20 it records `too_many_failures`, which is sent
  via webhook.
- There is a cap of 10,000 tracked addresses; when exceeded, the oldest entries are pruned.
- `/auth/session` and `/pair` also count any 400, 401, or 403 response as a failure (REV-001).

**Gotcha — the master token can also be rate-limited:** the limit is applied before checking the token.
A machine that has failed 20 times (e.g. with an old key) is blocked for 60 seconds even if it then
supplies the right key.

#### 4.5 Size limits

- `LOGIN_BODY_LIMIT` = 64 KiB for `/auth/session` and `/pair`.
- `UPLOAD_BODY_LIMITS` for `POST /upload` and `POST /workspace/upload` (see table in §4.1). Both the
  `Content-Length` header and the body stream are checked, covering chunked uploads.

#### 4.6 Headers

- All responses receive `SECURITY_HEADERS`.
- Except under `/preview/`, the CSP (`CSP`) is added if the response does not already have one.
- Resources under `/static/` (outside `/vendor/`) receive `Cache-Control: no-cache` (WEB-21): after an
  update the browser revalidates and does not mix old files with a new page.

#### 4.7 Language

Each request sets the response language (`i18n.set_language`) with this priority: `X-Loro-Lang` header
(or legacy `X-VoxNode-Lang`), `loro_lang` cookie (or `voxnode_lang`), `Accept-Language`, and finally the
language from config.

#### 4.8 Hot revocation

- `_run_revocable` runs each request as a task. If the response is `text/event-stream`, the request is
  registered by subject. Revoking a device (`DELETE /devices/{id}`) or closing all sessions
  (`POST /devices/logout-all`) calls `close_live_connections`, which terminates those streams and closes its sockets.
- A WebSocket is registered only after passing all checks: a rejected socket never ends up
  in the list.

#### 4.9 Gotchas

- `_behind_proxy` is a **module-level global variable**, written on every request. With multiple app instances
  in the same process (tests), one instance's value can affect another.
- The master token is compared with `same_secret` (constant time). Devices are looked up by SHA-256 hash
  with `hmac.compare_digest`.
- `WEB_SHELL_PATHS` includes `/auth/session`, but that route is handled separately before reaching it.
- A WebSocket without an `Origin` is allowed (native clients); it is only rejected if `Origin` does not match.
- `_reject` for WebSockets uses close codes 4401, 4403, and 4429 instead of HTTP status codes.

---

### 5. `tls.py`: self-signed HTTPS and TLS materials

**Purpose.** Decides whether the server speaks HTTPS and with which certificate. There are three modes (`tls_mode`):
`off` (plain HTTP), `self_signed` (a self-generated certificate stored in the data folder), and `custom` (certificate
and key provided by the owner).

**Files.** `tls.py` (305 lines). Used by server startup, the tray, and the pairing screen
(`server_shared.pairing_address`).

#### 5.1 Key functions

| Function | What it does |
|---|---|
| `normalize_tls_mode(raw)` | Valid value or `off` |
| `_collect_san_entries(public_url)` | DNS names: `localhost` and the machine hostname. IPs: `127.0.0.1`, `::1`, detected LAN IP (dummy UDP connect to 8.8.8.8, sends no data), and the host from `public_url` |
| `compute_cert_sha256(cert_path)` | Hex SHA-256 of the certificate DER. Uses `cryptography` or, if unavailable, decodes the PEM base64 manually |
| `_generate_with_cryptography(...)` | RSA 2048, 3650-day validity, SAN with DNS and IP, `BasicConstraints ca=False`. The key is written with `_write_private` (mode 0600 on creation) |
| `_generate_with_openssl(...)` | Fallback: `openssl req -x509 -newkey rsa:2048 -nodes -days 3650` with `-addext subjectAltName=…` |
| `_usable_pair(cert, key)` | Loads the pair with `ssl`, checks that they match and do not expire within 30 days |
| `_adopt_legacy_cert(...)` | Renames `voxnode-selfsigned.*` to `loro-selfsigned.*` (phones already pinned that certificate) |
| `ensure_self_signed_cert(data_dir, public_url)` | Returns `(cert, key, sha256)`. **Only regenerates if the pair is unusable**; changing the IP or hostname does not force regeneration |
| `resolve_tls_materials(...)` | Returns `(ssl_certfile, ssl_keyfile, sha256)` for uvicorn. In `custom` mode without valid files, falls back to HTTP with a warning |
| `listen_host(host, tls_mode, certfile)` | If TLS is enabled but there is no certificate and the host is not loopback, **listens only on 127.0.0.1** and records it in `fallback_host()` |

#### 5.2 File locations

- Self-signed: `data_dir/certs/loro-selfsigned.crt`, `loro-selfsigned.key`, and the SAN marker
  `loro-selfsigned.san` (list of names and IPs used when generating it).
- Tailscale (see §6): `data_dir/tls/tailscale.crt` and `tailscale.key`.

#### 5.3 Design decisions to know

- **The self-signed certificate is pinned on the phone.** The Android app checks the fingerprint
  (`cert_sha256`) carried in the QR code, not the hostname. That is why it is not regenerated when the IP changes:
  doing so would break pairing for all phones.
- **If TLS is enabled, the server never listens on the network without a certificate.** `listen_host` prevents it:
  without a certificate, the server only serves 127.0.0.1 and logs that fact in the log, config, and tray.
- The private key is always created with mode 0600 (`O_EXCL`), so there is never a window in which another
  local user can read it.

#### 5.4 Gotchas

- `compute_cert_sha256` assumes the certificate is PEM-encoded. A DER certificate cannot be read.
- `_usable_pair` only checks the expiration date if `cryptography` is installed; without it, an expired
  certificate is accepted.
- `_collect_san_entries` captures the LAN IP of the outbound interface, which may change: the certificate is not
  regenerated, nor is the new IP added. A client validating the hostname (rather than the fingerprint) will fail with
  the new IP.
- `resolve_tls_materials` catches any exception from `ensure_self_signed_cert` and returns `None`; the
  server starts over HTTP with only an error in the log. `listen_host` covers the network case, not this one.
- `_fallback_host` is a module-level global variable. A restart is required after a config change for it to take effect.

---

### 6. `tailscale.py`: direct access via Tailscale and Let's Encrypt certificate (DNS-01)

**Purpose.** Allows reaching the server from outside the local network via Tailscale, using a
private-network DNS name and a public Let's Encrypt certificate issued by Tailscale (DNS-01). Everything
is optional: without Tailscale running, each function reports that and nothing else changes.

**Files.** `tailscale.py` (67 lines). Used by `routes/auth.py` (`pair/code` with `via: "tailscale"`),
`routes/setup.py` (`/api/setup/tailscale*`), and server startup (`renew_certificate`).

#### 6.1 Functions

| Function | What it does |
|---|---|
| `_binary()` | `tailscale` from `PATH` or `/Applications/Tailscale.app/Contents/MacOS/Tailscale` |
| `dns_name()` | Runs `tailscale status --json` (5 s timeout). Returns the machine's `DNSName` without the trailing dot, or `""` if not in `Running` state |
| `answers(host, port)` | TCP connection probe (3 s) to check that the server answers on that hostname |
| `certificate_paths(data_dir)` | `data_dir/tls/tailscale.crt` and `.key` |
| `fetch_certificate(data_dir, name)` | Runs `tailscale cert --cert-file … --key-file … <name>` (90 s). Creates the folder with mode 0700. Raises `RuntimeError` with the text returned by Tailscale |

#### 6.2 Certificate flow

```mermaid
sequenceDiagram
    participant Dueño as Owner
    participant Setup as routes/setup.py
    participant TS as tailscale.py
    participant CLI as tailscale CLI
    participant Srv as lifespan (renew_certificate)
    Dueño->>Setup: POST /api/setup/tailscale/certificate
    Setup->>TS: dns_name()
    TS->>CLI: status --json
    Setup->>TS: fetch_certificate(data_dir, name)
    TS->>CLI: cert --cert-file ... --key-file ... name
    CLI-->>TS: Let's Encrypt certificate (DNS-01 handled by Tailscale)
    Note over Srv: every 24 h, if tls_cert_path points to tailscale.crt
    Srv->>TS: fetch_certificate(...) (renewal)
    Note over Srv: the new certificate takes effect on the next restart
```

Specific points:

- The DNS-01 challenge is handled by Tailscale; Loro does not contact Let's Encrypt or manage DNS records.
- Let's Encrypt issues 90-day certificates. The `renew_certificate` task requests a new one every 24 h
  as long as the config points to `tailscale.crt`. **The renewed certificate is not hot-reloaded:** it
  takes effect on the next restart.
- `POST /pair/code` with `via: "tailscale"` builds the QR address using the Tailscale hostname and the server
  port. First it checks that the server responds on that name; if not, it returns **409**.

#### 6.3 Gotchas

- `dns_name()` returns `""` on any error (missing binary, invalid JSON, timeout). Callers
  must treat `""` as "unavailable", not as a valid hostname.
- `fetch_certificate` does not verify that the hostname belongs to this machine: it passes whatever it receives. Callers obtain it
  from `dns_name()`.
- In `renew_certificate`, the loop stops only if `tls_cert_path` is no longer Tailscale's; it does not check
  expiration. It renews every day without looking at the date.
- On macOS, the CLI may not be on the `PATH` of a background process; the fallback is the path inside the `.app`.

---

### 7. Authentication and pairing

This section covers how clients sign in to Loro and how devices are onboarded: the master token, web
sessions, paired devices with their own tokens, and one-time pairing codes.

**Files.** `routes/auth.py`, `devices.py`, `secret_compare.py`, `request_body.py` (body validation
with `json_model`), `schemas.py` (`AuthSessionReq`, `PairRequest`, `RenameDeviceRequest`), `server_shared.py`
(`pairing_address`, `_make_qr_data_uri`). And `SECURITY.md` at the repo root (summary in §7.7).

#### 7.1 Credential types

| Credential | Who holds it | How it is used | Where it is stored |
|---|---|---|---|
| **Master token** (`api_token`) | The owner | `Authorization: Bearer` or web login | `config.json` (0600). Regenerated by `POST /api/setup/token/regenerate` |
| **Device token** | Each paired phone or client | `Authorization: Bearer` | `devices.json`, only its **SHA-256 hash** |
| **Web session** (`loro_session`) | A browser that logged in | `HttpOnly`, `SameSite=Strict` cookie | `devices.json` (hash of session id), 30 days |
| **Pairing code** | The owner, for a new device | Once, `POST /pair` | In memory only, 120 s |
| **Local ticket** | The Mac tray or console | Once, in `POST /auth/session` | In memory only, 600 s |

#### 7.2 `devices.py`: `DeviceStore`

`DeviceStore(path)` stores two lists in `devices.json` (0600): `devices` and `sessions`.

| Method | What it does |
|---|---|
| `create_pairing_code(scope, name_hint)` | 8 uppercase hex characters (`token_hex(4)`). Expires in 120 s. At most 5 pending |
| `pairing_code_for_setup(scope, min_seconds=30)` | Reuses an active code with at least 30 s left, so reloading the page does not mint new codes |
| `exchange_pairing_code(code, name, ip)` | Looks up the code with constant-time comparison. **Consumes it** (and clears all other pending codes). Creates a device with a 32-byte random token; stores only the hash. Returns `{device_id, name, scope, token}` |
| `authenticate_token(raw, ip)` | Looks up the device by hash. Updates `last_used_at` and `last_ip` at most once per minute, or if the IP changes |
| `create_session(subject_id, scope)` | Generates a 32-byte session id, stores its hash with a 30-day expiry |
| `authenticate_session(sid)` | Validates the session. If the subject is not `master` and its device no longer exists, the session is invalid. Refreshes expiry at most once per hour (sliding expiry) |
| `revoke_session(sid)`, `revoke_sessions_of(subject)` | Deletes sessions |
| `revoke_device(id)`, `revoke_all_sessions()` | Revocation (see §7.4) |
| `acknowledge(id)`, `rename_device(id, name)`, `list_devices()` | List management |

Constants: `PAIRING_TTL_SECONDS = 120`, `MAX_PAIRING_CODES = 5`, `TOUCH_INTERVAL_SECONDS = 60`,
`SESSION_TTL_SECONDS = 30 days`, `SESSION_REFRESH_AFTER_SECONDS = 3600`, `VALID_SCOPES = {full, readonly}`,
`LOCAL_TICKET_TTL_SECONDS = 600`.

**Read protection.** If `devices.json` exists but cannot be read (`StoreUnreadable`), the store sets
`_unreadable`: nobody can authenticate using that file and **nothing is written over it**, to avoid losing paired
devices. Every write checks this flag.

**Local tickets.** `create_local_ticket()` generates a one-time ticket in memory (storing its hash). Created by
the tray and the console. `consume_local_ticket` spends it on first use.

#### 7.3 Pairing a phone (flow)

```mermaid
sequenceDiagram
    participant Dueño as Owner (web or tray)
    participant Srv as routes/auth.py
    participant Dev as devices.py
    participant Tel as Android App
    Dueño->>Srv: POST /api/setup/pair-code {scope, name_hint, via?}
    Srv->>Dev: create_pairing_code(scope, name_hint)
    Srv-->>Dueño: code + QR (JSON: name, url, code, cert_sha256 if self_signed)
    Dueño->>Tel: scans QR
    Tel->>Srv: POST /pair {code, name}
    Srv->>Dev: exchange_pairing_code(code, name, ip)
    Dev-->>Srv: {device_id, token, scope}
    Srv-->>Tel: token (only once)
    Note over Tel: stores the token and checks cert_sha256 on every connection
```

- `POST /pair` consumes the code **and clears all other pending codes** (`self._pairing_codes.clear()`).
- An expired or nonexistent code returns 401. That counts as a failed attempt (§4.4).
- The `device_paired` event is audited and sent via webhook.
- A new device starts with `acknowledged: false`. Clients show an alert until the owner
  taps "it's mine" (`POST /notices/new-device/{id}/ack`).

#### 7.4 Revoking

- `DELETE /devices/{id}`: revokes the device, removes it from `devices`, **disables its schedules**
  (`schedules.disable_of`), and closes its sockets and streams (`close_live_connections([id])`). Only the owner can
  do this.
- `POST /devices/logout-all`: deletes all web sessions and closes all live connections.
- A revoked device cannot authenticate with its token (it is no longer in the list) or with its session (the
  middleware checks that the subject is still active).

#### 7.5 Web login: `POST /auth/session`

1. If the request is direct local and the token is a valid local ticket, the master token is used.
2. Checks the token as a device; if not, compares with the master token (`same_secret`).
3. Creates a session (`master` or the device id) and returns `{ok: true}` with the `loro_session` cookie
   (`HttpOnly`, `SameSite=Strict`, `Secure` if the request is HTTPS, expires with the server session).
4. Invalid token: 401 `Invalid token`. Counts as a failure.

`POST /auth/logout` revokes the cookie's session and clears both cookies (new and legacy).

#### 7.6 Authentication and device endpoints

| Method | Route (alias) | Who | What it does |
|---|---|---|---|
| POST | `/auth/session` | anyone (rate-limited) | Web login with master token, device token, or local ticket. Sets cookie |
| POST | `/auth/logout` | with cookie | Closes the web session |
| POST | `/pair/code`, `/api/setup/pair-code` | owner | Creates pairing code (`scope`, `name_hint`, `via: "tailscale"`). Returns code, `pairing`, and QR |
| POST | `/pair` | anyone (rate-limited) | Exchanges code for device token |
| POST | `/notices/new-device/{device_id}/ack` | authenticated | "It's mine": dismisses the new-device alert |
| GET | `/devices`, `/api/setup/devices` | owner | Lists devices (without hashes) |
| PATCH | `/devices/{id}`, `/api/setup/devices/{id}` | owner | Renames |
| DELETE | `/devices/{id}`, `/api/setup/devices/{id}` | owner | Revokes |
| POST | `/devices/logout-all`, `/api/setup/devices/logout-all` | owner | Closes all web sessions |

The master token is regenerated with `POST /api/setup/token/regenerate` (`routes/setup.py`, ~line 380). It does the following:

1. Records `token_regenerated` in the audit log (with webhook alert).
2. `cfg_mgr.regenerate_token()`: new 32-byte token, saved in `config.json`.
3. `revoke_sessions_of("master")`: cookies from the previous token stop working.
4. **By default** (unless the body includes `"expel_devices": false`): `revoke_all_devices()` expels **all** paired devices and `schedules.disable_of(None)` disables all schedules.
5. `close_live_connections(None)` closes all live connections; with `expel_devices: false` it only closes the owner's.

In other words: regenerating the key is, by default, equivalent to re-pairing all phones.

#### 7.7 What `SECURITY.md` (repo root) states

The public document defines the trust model that this chapter implements:

- **Core rule:** anyone with full access can ask an agent to read, change, delete, or run
  things with the computer user's permissions. The key and paired devices are equivalent to access to the
  computer itself.
- **Roles:** owner (everything, including pairing, revoking, settings, logs, and secrets); full device
  (chat and use projects, no settings or pairing; remote terminal is off unless enabled);
  read-only device.
- **Local processes:** another process running as the same user that reads `config.json` gets the key. Loro does not protect
  against that. Without the key it can only read part of `/api/setup/*`.
- **Connection:** direct, with no Loro relay servers. With a self-signed certificate, the app pins the fingerprint. Plain
  HTTP only on this machine, the local network, or Tailscale. With a proxy or tunnel you must enable "Behind a
  proxy or tunnel"; otherwise traffic looks local and bypasses keys (see `behind_proxy` in §3 and §4).
- **Data:** scheduled backups are encrypted with AES-256-GCM and the key (`backup.key`) lives in the data
  folder. Live databases and pre-migration backups are not encrypted. Per-project secrets
  (`project_secrets.json`) are readable by the user and passed to the agent as environment variables.
- **Custom connectors:** a file in the `connectors` folder runs inside the server with your
  permissions. An agent able to write there could install one.
- **Notices:** the security log records accesses, failures, pairings, and sensitive changes; the sensitive-path
  notice is a hint, not a barrier.
- **If something goes wrong:** revoke the device or regenerate the key, review the log, and rotate secrets
  the agent could have read.

#### 7.8 Gotchas

- Comparing tokens: devices are looked up by hash with `hmac.compare_digest`; the master token with `same_secret`.
  Do not mix the two comparisons.
- `exchange_pairing_code` is synchronous and acquires `self._lock`. A slow `/pair` blocks other callers
  to the store.
- A pairing code can be used only once, but up to 5 can be generated at once; each opening of
  the settings page reuses the current one.
- `AuthSessionReq` and `PairRequest` validate the body with Pydantic; a malformed body counts as an authentication
  failure (REV-001).

---

### 8. Path protection, output guard, and audit

#### 8.1 `secret_compare.py`

A single function, `same_secret(known, given)`, using `hmac.compare_digest` over UTF-8 bytes (with
`surrogatepass`). It exists because `compare_digest` raises `TypeError` on non-ASCII text, and a header may
contain latin-1 (`Authorization: Bearer é`). That way, such a case is a normal mismatch instead of a 500.

#### 8.2 `protected_paths.py`: places Loro never serves

Protects against an agent, under prompt injection, attaching credentials to the chat with
`[[SEND_FILE:…]]`.

- List relative to the home folder (`_HOME_PROTECTED`): `.ssh`, `.aws`, `.gnupg`, `.kube`, `.azure`,
  `.docker`, `.config/gcloud`, `.config/gh`, `.netrc`, `.npmrc`, `.pypirc`, `.git-credentials`, engine CLI
  tokens (`.codex/auth.json`, `.claude/.credentials.json`, `.gemini/oauth_creds.json`…), `Library/Keychains`,
  shell startup files (`.zshrc`, `.bashrc`, `.profile`…), `.claude.json`, `.env`, `.pgpass`,
  `.my.cnf`, `.vault-token`, `.m2/settings.xml`, Hugging Face tokens, `Library/Messages`, and `Library/Cookies`.
- `protect(path)` adds paths (the data folder). `allow(path)` creates exceptions.
- `protect_data_dir(data_dir)` protects the data folder, **except** `worktrees`, `sandbox_worktrees`,
  `skills`, and `copies`, where agents work.
- `is_protected(path)` resolves symlinks and compares path components case-insensitively
  (macOS opens `~/.SSH` as `~/.ssh`).

**Gotcha:** comparison is case-insensitive on every OS. On Linux, where paths are case-sensitive,
it simply over-protects, which fails safe.

#### 8.3 `project_access.py`: which folders a request may use

`ProjectAccess` decides whether a folder is a project opened by the owner.

- `ensure_registered(directory)`: rejects protected folders (403), the home folder or any folder
  above it (403), and unregistered folders (403, "Open the project before accessing its files").
  Valid folders are registered ones (`workdir`, `default_workdir`, `recent_workdirs`), those under
  `projects_dirs`, and Loro working folders (`worktrees/`, `copies/`).
- `ensure_agent_folder(directory)`: for agents. More permissive only for the default folder, which may be the
  home folder. All other cases: same as `ensure_registered`.
- `opened_roots()`: list of opened projects, excluding the home folder.
- `workspace_root(project)`: resolves the project root and returns 404 if it is not a folder.
- `workspace_call(operation, ...)`: runs a workspace operation in a thread and translates its
  exceptions (`WorkspaceForbidden` → 403, `WorkspaceConflict` → 409, `WorkspaceTooLarge` → 413,
  `FileNotFoundError` → 404, `FileExistsError` → 409, `ValueError` → 400, `OSError` → generic 400).

**Gotcha:** `ensure_registered` checks `Path.home().resolve().is_relative_to(root)`. If `root` is the home
folder or any ancestor, it is rejected; therefore a project can never be `~`.

#### 8.4 `output_guard.py`: notices for sensitive paths in responses

It is a notice, not a barrier. It searches the agent's response for `file://…`, `~/…`, or `/Users/…/.…` paths that
point to protected locations and were not mentioned by the owner in the prompt (the filename does not appear
in the text). It returns up to 5 paths and a warning string ("⚠️ Loro notice: …"). The reason is that
instructions hidden in a file or web page often end up pointing to one of those paths.

**Gotcha:** the check uses only the **filename** as proof that the owner asked for it. If the
owner mentions `id_rsa` inside another word, the warning is not triggered.

#### 8.5 `audit.py`: security log

- File `data_dir/audit.jsonl` (mode 0600), rotated to `audit.old.jsonl` when exceeding **512,000 bytes**.
- Each entry: `at` (ISO UTC), `kind`, `detail` (max 200 chars), `ip`, and `alert` (if the kind is an alert).
- `record(kind, detail, ip)` writes the entry; if `kind` is in `ALERTS` and a webhook is configured, it sends the notice via
  `notify_webhook.send` in the background (non-blocking).
- Alert kinds: `device_paired`, `token_regenerated`, `remote_terminal_enabled`, `too_many_failures`,
  `sensitive_output`.
- Other recorded kinds (from call sites seen): `access_failed`, `web_login`, `web_logout`,
  `device_revoked`, `sessions_closed`.
- `recent(limit=100)` reads the current file and, if needed, the rotated one, newest to oldest.
- `GET /audit` (in `routes/setup.py`) exposes it to the owner.

**Gotcha:** `record` writes **without awaiting** the webhook notification and with no retries. If no event loop
is running (`RuntimeError`), the notice is skipped silently.

---

### 9. Index of endpoints from §2 to §9

Endpoints from §10 to §14 are in each section's table.

| Method | Route | Section | What it does |
|---|---|---|---|
| POST | `/auth/session` | §7.5 | Web login |
| POST | `/auth/logout` | §7.5 | Closes web session |
| POST | `/pair/code` · `/api/setup/pair-code` | §7.3 | Creates pairing code |
| POST | `/pair` | §7.3 | Exchanges code for device token |
| POST | `/notices/new-device/{id}/ack` | §7.6 | Acknowledges a new device |
| GET | `/devices` · `/api/setup/devices` | §7.6 | Lists devices |
| PATCH | `/devices/{id}` · `/api/setup/devices/{id}` | §7.6 | Renames device |
| DELETE | `/devices/{id}` · `/api/setup/devices/{id}` | §7.4 | Revokes device |
| POST | `/devices/logout-all` · `/api/setup/devices/logout-all` | §7.4 | Closes all web sessions |
| GET | `/audit` | §8.5 | Security log |

The routes in `routes/setup.py` (settings, certificate, Tailscale, logs, restart, and token) are
described in §14 where they affect startup or maintenance; here they are only mentioned where the core uses them.

---

---

### 10. Sessions and runs

This section covers how a turn is reserved, how it runs independently of the client connection, how what happened
is saved if the server restarts, and how it is stopped. The files are `session_store.py`,
`run_slots.py`, `run_service.py`, `live_run.py`, `run_journal.py`, `abandoned_runs.py`, and `sends.py`.
The turn core (`turn_pipeline.py`, adapters) has its own chapter.

#### 10.1 Component map

```mermaid
flowchart TD
    REQ["Request: WS /ws/chat, POST /chat/stream, queue"] --> RS[RunService.reserve_slot]
    RS -->|free slot| SL[RunSlot in RunSlots]
    RS -->|project busy| BUSY[Error busy / refusal_of]
    SL --> LR["LiveRun: own task consuming the generator"]
    LR --> EV[("Events numbered with seq")]
    EV -->|follow after_seq| CL1[Client WebSocket / SSE]
    SL --> TJ[TrackedRun → RunJournal runs.sqlite3]
    SL --> SV["SessionView: copy of state.json"]
    SV -->|save if still in that chat| SS[(state.json)]
    LR -->|end| REL[release + turn_ended on queue + ENDED]
```

#### 10.2 `session_store.py`: the shared session (`state.json`)

**Purpose.** `state.json` stores the state shared across all devices and tabs: engine,
model, mode, effort, working folder, open conversation, recent folders, titles, pinned chats,
archived chats, and per-conversation model choices.

| Component | Detail |
|---|---|
| `SessionStore.lock` | `asyncio.Lock`. Every read or write to the session from a route runs under `async with state_lock` |
| `load()` | Defaults (`engine: agy`, `mode: auto`, `effort: medium`, `workdir`, `turns: 0`…) merged with saved data. Returns a deep copy |
| Cache | Stores the parsed object in `marshal` form and only re-reads the file if its signature changes (`st_ino`, `st_mtime_ns`, `st_size`) (C-19/REV-018) |
| `save(state)` | Invalidates the cache, writes via `atomic_write_text` (no special mode, 0644 by default) |
| `remember_engine_conversation`, `remember_conversation_choice` | Remember each conversation's folder, model, and effort |
| `add_recent_workdir` | List of up to 12 recent folders; also notifies `ProjectUse` |
| `forget_conversation(state, cid)` | Removes everything belonging to a deleted conversation from the session (REV-034) |

**Gotcha — write without `mode: 0600`.** `state.json` does not contain the token, but it does contain paths and titles. It is written
with default umask permissions, unlike `config.json` and `devices.json`.

**Gotcha — `accept-edits` mode on OpenCode.** On load, if the engine is `opencode` and the mode is `accept-edits`,
it silently switches to `plan`.

#### 10.3 `run_slots.py`: which turns are running

**Core rule.** A turn holds a "slot" for its project folder. Two turns do not write to the same
folder at once, unless the owner has shared that folder (`shared_folders`, and never with
`sandbox_turns`). A project and its subfolders or parent folders count as the same (`same_project`), except
the home folder and filesystem root, which only collide with themselves.

| Class / function | What it does |
|---|---|
| `SessionView` | Snapshot of the session taken when the turn starts. On save, only copies `SESSION_KEYS` (`model`, `mode`, `effort`, `workdir`, `conversation_id`, `turns`, `total_tokens`) back to the shared session **and only if the user is still in that same conversation and folder** (`still_here`). A turn nobody is watching (`detached`) never moves the session |
| `RunSlot` | Slot for a turn: `id`, `project`, `origin` (the folder the user opened), `copy` (worktree copy if any), `engine`, `conversation_id`, `runtime`, `direct` (chat turn), `read_only` (plan mode alongside another turn), `children` (parallel delegations), `cancel_event`, and `live` |
| `RunSlots.reserve(...)` | Checks and adds the slot **with no `await` in between**: two requests cannot claim the same project. Returns `None` if blocked or if maintenance is active (`maintenance`) |
| `RunSlots.blockers(project, cid)` | All turns preventing start: the one for the same conversation and those occupying the folder. Read-only turns do not block (C-32) |
| `RunSlots.pick(...)`, `of_conversation`, `new_in` | Locate the turn a client asks for: by conversation, by folder (new unnamed conversation), or the most recent |
| `RunSlots.maintenance` | `asyncio.Lock`. Acquired by the server when replacing a CLI or switching branches: no turn starts while held |
| `CURRENT_SLOT` | `ContextVar` holding the current turn's slot so turn code can find it without passing it around |
| `folder_key(path)` | Resolved absolute path, or `""` |

**Gotcha — `SessionView.save` requires the session lock.** Its comment states it: it must be called with
`state_lock` held. If a new route calls it without the lock, a write is lost.

**Gotcha — `reserve` with `read_only`.** A read-only turn shares a folder, but there cannot be two
new unnamed read-only turns in the same project (they could not be distinguished). That restriction is
specific to this case.

#### 10.4 `run_service.py`: reserve, launch, follow, and stop

**Purpose.** The service layer used by chat routes, the queue, relays, and the orchestrator.
It does not execute the agent itself: it launches it through `TurnPipeline` and wraps it in a `LiveRun`.

**File.** `run_service.py` (551 lines). Constructor `RunService(...)` takes the dependencies.

##### Reserve (`reserve_slot`)

1. Acquires `session_update_lock` and `session.lock` and copies the state.
2. If switching engines (`switch_engine`), resets conversation, turns, and tokens in the session.
3. Determines the folder (`project` or `workdir` or the session's) and conversation (`conversation_id`; empty = new).
4. If the conversation already has a **worktree copy** (`copies.of_conversation`), the turn runs in that copy.
5. If `sandbox_turns` is enabled, the turn is not in plan mode, and the engine can continue in another folder,
   a new copy is created (`turn_copies.new_copy`).
6. `take(...)` retries reserving the slot up to 40 times with a 50 ms wait **only if the blocker is already
   stopping** (sending right after Stop).
7. If the project is busy, the request allows a copy (`allow_copy`), and it is a new conversation,
   **automatic copy** kicks in (CONV-06): the message starts in a copy instead of waiting.
8. If the project is still busy and the engine supports read-only mode (`read_only_mode`), it starts **in plan mode** as a
   read-only turn (`read_only_when_busy`, C-32).
9. An unnamed conversation that has not been born yet cannot have two turns at once (`unnamed`).

##### Queue and reserving queued messages

- `reserve_queued(item)`: for `engine == "orchestrator"` returns `True` or `None` without reserving (the orchestrator's
  turn is reserved when it starts). For everything else, calls `reserve_slot(..., switch_engine=True)`.
- `queue_blockers(item)`: a message for an orchestration only waits on its own turn (C-105).
- `blocker_kind` and `blocker_reason` feed the explanation the user sees in the queue (UX-12).
- `cancel_blocker(item)` stops all blockers, not just the first (C-32).

##### Launch and follow

- `launch(slot, events, label, refusal)` creates a `LiveRun` over `_slot_events(...)` and assigns it to `slot.live`.
- `_slot_events` wraps every turn. It applies, in this order: hiding project secrets
  (`project_secrets.hide`, and `SplitSecretGuard` for secrets split across two text chunks), recording
  `init` and `done` (the conversation is named only at the end, C-97), sensitive-path notices
  (`output_guard`), audit (`audit_event`), webhook, saving artifacts and new documents
  (`_keep_new_documents`), and finally (`finally`): releases the slot, closes the copy, notifies the board,
  calls `prompt_queue.turn_ended(...)`, and saves the result in `ended` (last 20, C-59).
- If the slot is `None`, the emitted event is `{"type": "error", "error_kind": "busy", ...}` with the text of
  `BUSY_MESSAGE`.

##### Stop

- `cancel_run(slot)`: sets `cancel_event` (an orchestration stops delegating), and stops the processes from
  `runtimes()` (the main one and its children) via `cancel_runtime_proc`.
- `cancel_chat(conversation_id, workdir)`: without a conversation or folder **does nothing** (REV-062: guessing from the
  session could stop another device's chat).
- `abandon_run(slot)`: for turns stuck waiting on a permission; records them in `abandoned-runs.json` and notifies
  via webhook (AVI-08).

**Gotcha — `error` events in turns.** `_with_error_kind` marks login errors as `error_kind: "auth"`,
so the card explains how to fix it (UX-3).

**Gotcha — order in `finally`.** The slot is released **before** notifying the queue (`turn_ended`). That way, when the
queue retries, the project is already free.

#### 10.5 `live_run.py`: the turn does not depend on the client

**Why it exists.** Phones drop connections often. If the agent generator were consumed
directly inside the WebSocket/SSE response, a disconnect would close it mid-turn. `LiveRun` runs
the generator in its own task (`_drive`) and lets any number of listeners follow it. A listener leaving
does not stop anything.

| Element | Detail |
|---|---|
| `_events` and `seq` | Each event gets an increasing `seq` number. Clients reconnect by sending their last `seq` (`after_seq`) |
| `follow(after_seq)` | Generator yielding events with `seq > after_seq` until the turn finishes. Applies `with_tool_label` |
| `_follow` | Uses `bisect` on `seq`; that is why compaction does not break cursors |
| `compact_events` | Above `MAX_RUN_EVENTS` (4000), merges consecutive text deltas while keeping their chunks (`_parts`); then discards old `status` events. **Never discards text, permissions, or the final event** |
| `_unseen` | Trims from a merged event the text the listener already received |
| `push(event)` | Appends an out-of-band event while the turn is active (e.g., MCP progress) |
| `_watch` | Every `WATCHDOG_INTERVAL` (15 s), logs turns without listeners. If the last event is `permission_request` for more than **180 s** with no listeners, cancels the turn (`abandon_if_stuck`). Executor permissions (`agent_role == "executor"`) are not cancelled this way (72) |
| `keep_awake()` | While a turn runs on macOS, spawns `caffeinate -i -w <pid>` to prevent sleep |
| `pending_kind(permission_id, questions)` | `permission`, `question`, or `none` |

**Gotcha — the event number is not an array index.** Compaction changes the list length. Always
use `seq`, not the index. A client storing the index will lose events.

**Gotcha — `_running`.** A module-level set of tasks keeps strong references; without it, the
garbage collector could drop a turn mid-flight.

#### 10.6 `run_journal.py`: durable turn journal (`runs.sqlite3`)

**Purpose.** Every turn is written **before** the CLI starts and closed when it finishes. If the
server crashes, on restart it knows which turns were left mid-run (design §5).

- Schema version 1, table `runs`: `id`, `kind` (`chat`, `relay`…), `engine`, `conversation_id`, `task_id`,
  `workdir`, `prompt` (truncated to 600 chars with secrets hidden), `pid`, `process_started`, `state`,
  `had_effects`, `acknowledged`, `started_at`, `ended_at`.
- Terminal states: `finished`, `failed`, `cancelled`, `interrupted`.
- `attach_process(run_id, pid)` saves the PID **and its start time** (via `psutil`).
- `recover()` (on startup): every `running` row becomes `interrupted`; if the process is still alive **and is the same one**
  (same start time within a 1 s tolerance), its process group is terminated (SIGTERM, then SIGKILL after 3 s,
  ORC-15). Deletes finished turns older than **60 days**.
- `interrupted()` lists unacknowledged interrupted turns (`acknowledged = 0`) so the client can ask the
  owner.
- Nothing is ever resumed automatically: the turn may have modified files.

`TrackedRun` observes the events: sets the PID the first time, records the conversation on `init`, marks
`had_effects` when an effect appears (`had_side_effects`), and picks the final state (`done` → `finished`,
`error` → `failed`, `cancelled`). If the turn ends without a final event, `close()` marks it `interrupted`.

**Gotcha — `process_started` with 1-second tolerance.** A PID reused by another process would have a different start
time; if the difference exceeds 1 s, nothing is killed.

**Gotcha — `RunJournal.finish` only updates `running`.** An already-closed turn is never reopened.

#### 10.7 `abandoned_runs.py`: turns nobody answered

Stores up to **20** turns cancelled for receiving no response to a permission request, in `abandoned-runs.json`
(0600), for the "Waiting on you" tray (AVI-08). Fields: `run_id`, `detail` (120 chars), `conversation_id`,
`engine`, `at`. `dismiss(run_id)` removes it. Written by `RunService.record_abandoned`.

#### 10.8 `sends.py`: already-accepted sends (idempotency)

`SendLedger` remembers the last **500** `client_message_id` values accepted by the server, in memory. A send with a
known id is confirmed as `duplicate: true` and not executed again (CONV-03). It is marked accepted **only
after reservation succeeds**, so a rejected send can be retried. On server restart, memory
is lost, which is acceptable for a few minutes.

#### 10.9 Session and turn endpoints (summary)

Located in `routes/chat_runs.py`, `routes/streams.py`, `routes/sockets.py`, and `routes/conversations.py`. Streaming
ones are in §12. Here are the ones most tied to this module:

| Method | Route | What it does |
|---|---|---|
| GET | `/runs/current/events?after_seq=&conversation_id=` | Reconnects to an active chat turn. **410** if there is no active turn |
| POST | `/chat/stream` | Starts a turn and streams its events as SSE (the turn continues even if HTTP drops) |
| POST | `/tasks/relays/{id}/stream` | Starts an agent relay (`pending` → `claim_relay`); **409** if already started |
| GET | `/tasks/relays/{id}/events?after_seq=` | Reconnects to an active relay; **410** if no longer running |

**Gotcha — two "410" responses with different meanings.** `/runs/current/events` returns 410 when there is no active turn;
`/tasks/relays/{id}/events` returns 410 when the relay is no longer running, in which case the persisted state
(`GET /tasks/relays/{id}`) is the source of truth.

#### 10.10 General gotchas for this section

- A route calling `RunSlots.reserve` without going through `RunService.reserve_slot` bypasses automatic copy,
  read-only plan mode, and the unnamed-conversation check.
- `RunService.ended` is in memory: on restart, disconnected clients lose the outcome of the
  most recent turns.
- A `LiveRun` with no listeners stuck on a permission request is cancelled after 180 s; a client returning late cannot
  approve a permission that no longer exists.

---
### 11. Message Queue (`prompt_queue.py`)

**What it is for.** Stores messages waiting for the agent and sends them as soon as their project becomes free, regardless
of which conversation is on screen. The queue lives on the server, so mobile and web see the same state (CONV-02).
After a Stop or an error, items waiting for that project wait for the user; after a quota cut, they resume automatically
when quota returns (MOT-04).

**Files.** `prompt_queue.py` (501 lines). Parts: `QueueStore` (SQLite), `PromptQueue` (decisions),
`queue_router` (`/queue` routes). Wiring into the server is in `server.py` (see §2.4 and §2.3).

#### 11.1 Storage: `queue.sqlite3`

- Table `queue (id TEXT PK, position INTEGER, item TEXT JSON)`; table `state (key, value)` for pauses.
- Pause key: `paused:` (global) or `paused:<folder>` (per project).
- Schema version 1 with pre-migration backup (`backup_before_migration`).
- `QueueStore.adopt(engine, workdir, cid)` assigns the conversation id to messages that were queued when the
  conversation did not yet have one.

#### 11.2 Message fields

`QueueRequest`: `id` (idempotency: resending the same id does not duplicate), `prompt`, `engine`, `workdir`,
`conversation_id`, `model`, `mode`, `effort`, `attachments`, `voice_mode`, `hold`. On save, `workdir` (default),
`language`, and `created_at` are added. User edits (`QueueChange`): text, `paused`, and the full list of attachments.

#### 11.3 Waiting reasons (`waiting_for`)

Each message shows why it is waiting, in queue order:

| Reason | Meaning |
|---|---|
| `stopped` | The user stopped a turn or it failed; waits for the user |
| `quota` | Out of quota; resumes automatically |
| `restart` | The server restarted with messages in the queue: **nothing goes out automatically** |
| `held` | The user held it when queuing (`hold`) |
| `behind` | Another message for the same folder is ahead of it |
| `own_turn`, `orchestration`, `other_conversation`, `maintenance` | What is occupying the folder (computed by `RunService`) |

#### 11.4 Dispatch (`dispatch`)

- A `_lock` prevents simultaneous dispatches. It walks the queue in order and skips individually paused messages,
  so later ones can go out.
- If `reserve(item)` cannot get a slot, later messages for the same folder wait (`waiting` list). In a shared folder,
  each conversation has its own order (`project|conversation`).
- With a slot, it calls `start(item, slot)`. **The message is deleted from the queue after starting** (ORC-13).
  If starting returns `NotYet`, it keeps the order and schedules another attempt without pausing the queue.
  If it raises another exception, `requeue` puts the message back at the front and pauses its folder with `stopped`.
- Triggered when queuing (`kick()`), when a turn ends, and every `QUEUE_POLL_SECONDS` (15 s) from `lifespan`.

#### 11.5 User actions

| Action | Effect |
|---|---|
| Add (`add`) | Maximum **50** messages (409 "The queue is full"). If the queue was empty, clears pauses. If the message's folder had nothing in the queue, clears its pause. With `hold`, sets global pause `held` |
| Edit (`change`) | Text, individual pause, or attachments. 404 if it already went out |
| Remove (`remove`) / clear (`clear`) | `clear` also removes pauses |
| Resume (`resume`) | Clears all pauses and dispatches |
| Send now (`send_now`) | Moves the message first, clears its pause, stops whatever is blocking it (`cancel`), and dispatches. **If the blocker is an orchestration, without `stop: true` it responds 409 with `X-Loro-Error: stops_orchestration`** |
| Direct send (`sent_directly`) | If the user sent something without queuing it, what was waiting on that folder can continue |

#### 11.6 After a turn

`turn_ended(project, outcome, error_kind)`: if the turn did not finish cleanly and was not chosen via "Send now", pauses
that project's messages with `quota` (if it was due to quota) or `stopped`. If it was quota, it starts
`_wait_for_quota`, which checks the engine's remaining quota every **60 s** and, if it exceeds **5%**, clears the pause.

#### 11.7 Events to clients

`snapshot()` is the full state (`{type: "queue", items, paused}`), with `waiting_for` per message. Every change is sent
to listeners (`_tell`) — the `/ws/chat` WebSockets. `announce(message)` broadcasts any other message to everyone
(used by the board and quota notices).

#### 11.8 Endpoints (`queue_router`, prefix `/queue`)

| Method | Route | What it does |
|---|---|---|
| GET | `/queue` | Current state |
| POST | `/queue` | Adds (for `engine == "orchestrator"` requires the orchestration to exist: 404) |
| DELETE | `/queue` | Clears the queue |
| DELETE | `/queue/{id}` | Removes a message |
| PATCH | `/queue/{id}` | Edits text, pause, or attachments |
| POST | `/queue/resume` | Resumes |
| POST | `/queue/{id}/now` | Sends now (body `{stop: bool}`) |

When queuing with a `workdir`, it is checked with `ensure_agent_folder`: open projects only (§8.3).

#### 11.9 Gotchas

- **`hold` pauses the entire queue**, not just that message: `pause(HELD)` with no project. Lifting the hold requires
  `resume` or removing the message.
- **After a restart**, if there were messages, everything stays paused with `restart`. This is intentional: nothing is resent blindly.
- `dispatch_queue` in `lifespan` is a fallback: most dispatches happen immediately.
- A message for an orchestration is dispatched via `start_queued_item` (`server.py`), not the normal turn path.
- `MAX_QUEUED = 50`; the limit is checked before adding, with no lock between the check and the insert
  (`store.items()` and then `store.add`).

---

### 12. Sockets and Streams (`routes/sockets.py` and `routes/streams.py`)

**What they are for.** Two WebSockets and three SSE streams keep clients up to date. All of them rely on `LiveRun`'s
`seq` numbering (§10.5) to resume after a drop.

#### 12.1 `/ws/chat` (WebSocket)

Client → server (`type` field):

| `type` | What the server does |
|---|---|
| `chat` | Sends a message. With an already-known `client_message_id`, responds `accepted` with `duplicate: true` and does not run it (§10.8). If it enters, responds `accepted` and starts following the turn. If the project is busy, `refusal_of` may offer continuing in a copy |
| `attach` | Resumes following the conversation's turn from `after_seq`. **Only one follower per socket**: a second `attach` cancels the previous one |
| `cancel` | Stops the turn for `conversation_id` or `workdir` |
| `permission_response` | Responds to a permission (`request_id`, `approved`); returns `permission_result` with `ok` |
| `ping` | Responds `pong` |

Server → client: turn events (with `stream_id` = send id, if any), `queue` (queue snapshot),
`queue_started` (a queued message has started), and `accepted`.

Details:

- A turn continues even if the socket closes (`run_chat` does not depend on the socket). On close, only followers and
  the queue listener are cancelled; turns continue.
- Before launching, `ensure_agent_folder` checks the folder (REV-061); if it fails, it responds `error`.
- Queued messages for an orchestration are sent as `queue_started` without following them here: clients follow the
  orchestration events (C-105).
- Registered WebSockets are closed when a device is revoked (§4.8).

#### 12.2 `/ws/terminal` (WebSocket)

- **Disabled by default** (`allow_remote_terminal = false`). When off, the server closes with code **4403**
  "Remote terminal disabled". It can be turned off while the socket is open: it is also checked in `_start`.
- Messages: `exec` (`command`, `workdir`) and `cancel`. Only one command at a time (otherwise responds `error`).
- The command runs via `create_subprocess_shell` in the project folder (`workspace_root`, §8.3), with `agy_env()` and in
  its own process group, so cancelling also stops what it launched.
- Output over `stdout`/`stderr` as `{type, text}`; on finish, `{type: "done", returncode}`.
- A line longer than 64 KiB is replaced with a notice (SEC-06).
- On close, `terminate_process_tree` kills the process.

**Gotcha — it is a full shell.** With the terminal enabled, any device with *full* access can run commands on the Mac.
That is why it is an explicit option and the owner checklist (`SECURITY.md`) calls it out.

#### 12.3 SSE Streams (`routes/streams.py`)

| Method | Route | Body / parameters | Response |
|---|---|---|---|
| POST | `/chat/stream` | `ChatRequest` (prompt, engine, workdir, conversation_id, mode, model, effort, image_ids) | SSE with the turn's events. If the project is busy, the first event is `error` with `error_kind: busy` |
| GET | `/runs/current/events` | `after_seq`, `conversation_id` | SSE from `after_seq`; **410** with no turn |
| POST | `/tasks/relays/{id}/stream` | `copy` (continue in a copy) | SSE for the relay; **409** if it already started |
| GET | `/tasks/relays/{id}/events` | `after_seq` | SSE; **410** if the relay is no longer running |

Each SSE event is `data: <json>\n\n`. `sse(run, after_seq)` is the only formatter.

Relays (`/tasks/relays/...`) are stored in `turn-activity.sqlite3` (§13.4). When finished, they are kept for
`RELAY_RUN_RETENTION_SECONDS` before being removed from `relay_runs`, so a late-returning client receives the result.

#### 12.4 Queue and chained turns

`start_queued` (from `routes/streams.py`) starts a queued message as a normal turn. With `kept_if_not_started`:
if the turn fails **before** the engine accepts the message (no `init` event), the message goes back to the queue
(`requeue`) and the error carries `requeued: true` (C-32). That way a startup failure never loses the message.

#### 12.5 Gotchas

- An `attach` with an `after_seq` greater than the last `seq` returns nothing until a new event arrives.
- Loro does not set a size limit for WebSocket messages; whether Starlette does by default has not been checked.
  The limits in §4.5 protect HTTP uploads only.
- If a client never responds to `permission_request` and is not connected, the turn is cancelled after 180 s.
- A dropped SSE stream does not stop the turn. To stop it, callers must send `cancel` (WebSocket) or hit the stop
  route; closing the connection is not enough.

---

### 13. Persistence

Loro has no database server: everything lives in the data directory (§3.5). This section inventories what is there,
how it is written without corrupting it, how it is read without treating a broken file as empty, and how it is backed up.

#### 13.1 Data directory inventory

Default path: `~/Library/Application Support/Loro` (macOS); `LORO_DATA_DIR` overrides it.
"Sensitive" means it contains secrets or conversation content.

| File or folder | Format | Written by | Permissions | Sensitive |
|---|---|---|---|---|
| `config.json` | JSON | `config.py` (`ConfigManager`) | 0600 | Yes: master token |
| `config.json.bad` | copy | `config.py` if the original cannot be read | — | Yes |
| `state.json` | JSON | `session_store.py` | default (0644) | Yes: paths, titles |
| `devices.json` | JSON | `devices.py` | 0600 | Yes: token and session hashes |
| `audit.jsonl` (+ `audit.old.jsonl`) | JSON Lines | `audit.py` | 0600 | Yes: IPs and events |
| `loro-api.log` (+ rotated) | text | `logging_setup.py` | — | Masked (§14.7) |
| `runs.sqlite3` | SQLite | `run_journal.py` | — | Yes: truncated prompts |
| `turn-activity.sqlite3` | SQLite | `activity.py` and `task_store.py` (same file, different tables) | — | Yes: responses |
| `knowledge.sqlite3` | SQLite | `knowledge_store.py` | — | Yes: memories and skills |
| `prompts.sqlite3` | SQLite | `prompt_store.py` | — | Yes |
| `queue.sqlite3` | SQLite | `prompt_queue.py` | — | Yes: waiting messages |
| `orchestrations.sqlite3` | SQLite | `orchestrator/store.py` | — | Yes |
| `metrics.sqlite3` | SQLite | `metrics.py` | — | No (counters) |
| `abandoned-runs.json` | JSON | `abandoned_runs.py` | 0600 | Yes: truncated prompts |
| `conversation_notes.json`, `artifact_gallery.json` | JSON | notes and gallery | — | Yes |
| `copies.json`, `copies/`, `worktrees/`, `sandbox_worktrees/` | JSON and folders | working copies | — | Yes: project code |
| `project-use.json`, `preview_ports.json`, `capability_probes.json` | JSON | recency, previews, and probes | — | No |
| `project_secrets.json` | JSON | `project_secrets.py` | owner only | **Yes, unencrypted** |
| `external_mcp.json`, `external_mcp_secrets.json`, `mcp/` | JSON | `external_mcp.py`, `mcp_grants.py` | — | Yes (secrets and per-turn grants) |
| `builtin_skills.json`, `skills/` | JSON and folders | `builtin_skills.py` | — | No |
| `schedules.json`, `schedule-results.json` | JSON | `scheduler.py` | — | Yes: scheduled task prompts |
| `orchestrator.json`, `orchestrator-meta.json` | JSON | `orchestrator/profiles.py` | — | No |
| `turn_changes/<cid>.json` | JSON | `turn_changes.py` | — | Yes: per-turn changes |
| `certs/`, `tls/` | PEM | `tls.py`, `tailscale.py` | key 0600 | Yes: private key |
| `backup.key` | 32 bytes | `db_backup.py` | 0600 | **Yes** |
| `db_backups/` | SQLite | pre-migration backups | 0600 | Yes |
| `db_backups/programadas/*.enc` | AES-256-GCM encrypted | `db_backup.backup_all` | 0600 | Encrypted |
| `models/` | voice models | `local_speech.py` | — | No |
| `copies-removed/`, `skill_backups/` | copies | `maintenance.py` | — | Yes |
| `.loro.lock`, `.voxnode.lock` | PID | `config.acquire_data_dir_lock` | — | No |

Outside the data directory, in the system temp folder, live chat attachments (prefix `UPLOAD_PREFIX`, 30 days) and
download zips (`loro_archive_`, 24 hours), per `server.py` startup.

**Gotcha — plaintext secrets.** `project_secrets.json` is not encrypted and is handed to its project's agent as
environment variables. `SECURITY.md` states this plainly.

#### 13.2 Atomic writes (`config.atomic_write_text`)

1. Creates the directory if missing.
2. Writes to a uniquely named sibling temp file (`.name.<pid>.<thread>.<uuid>.tmp`), with the requested mode.
3. `fsync` and `os.replace` over the original.
4. If anything fails, deletes the temp file and leaves the original untouched.

This is the only write method used by the JSON stores. It protects against mid-write cuts, but **does not coordinate
concurrent writers**: two simultaneous writes are still "last writer wins". Coordination is handled by each store's
locks (`threading.Lock` in `DeviceStore`, `asyncio.Lock` in `SessionStore`).

#### 13.3 Defensive reads (`json_store.py`)

- `read_store(path)` returns `None` if the file **does not exist** (a new store) and raises `StoreUnreadable` if it
  exists but cannot be read or is not valid JSON.
- If it is not valid JSON, it saves a `<name>.unreadable` copy (once) so the owner can recover the data.
- `DeviceStore` applies this idea: if the last read failed, it **writes nothing** (`_unreadable`), so it does not wipe
  `devices.json` by accident.

**Gotcha — the general rule.** A store that treats "unreadable" as "empty" and writes over it wipes everything it had.
That is why `read_store` distinguishes both cases. Not every store uses `read_store`: check each one before assuming
that protection.

#### 13.4 SQLite schemas and migrations

Each database uses `PRAGMA user_version` as its schema version:

| Database | Current version | Notes |
|---|---|---|
| `runs.sqlite3` (`run_journal.py`) | 1 | One `runs` table |
| `queue.sqlite3` (`prompt_queue.py`) | 1 | Tables `queue` and `state` |
| `turn-activity.sqlite3` (`task_store.py`) | 3 | Tables `tasks`, `task_conversations`, `task_events`, and `relay_requests`. `ActivityStore` (`activity.py`) creates its `activity` table in the same file and adds `timing` if missing |
| `knowledge.sqlite3` (`knowledge_store.py`) | 3 | Migrations 1, 2, and 3 in the same module |
| `metrics.sqlite3` (`metrics.py`) | unversioned | `CREATE TABLE IF NOT EXISTS` (`metric_events`, `turn_usage`) |

Rules for all migrations:

- If the stored version is **greater** than the code's, startup fails with `RuntimeError` (it does not try to read a
  schema from the future).
- Before migrating, `db_backup.backup_before_migration` copies the database using SQLite's backup API
  (`src.backup(dst)`) to `db_backups/<name>.v<old>-to-v<new>.<timestamp>.sqlite3`, keeping the last **5**.
  It does not copy new, empty databases (version 0 with no tables).
- Write transactions use `BEGIN IMMEDIATE`, so two processes do not write at the same time.

**Gotcha — `turn-activity.sqlite3` is shared.** `ActivityStore` and `TaskStore` open the same file. The comment in
`task_store.py` says the latter "never changes ActivityStore's table". Changing either schema requires reviewing the other.

**Gotcha — `task_store.interrupt_running_relays()`.** Runs on every startup (`server.py`). A relay left in `running`
becomes `interrupted` with an event in `task_events`. **It is never retried automatically**: its external effect is
unknown.

#### 13.5 Encrypted backups (`db_backup.py`)

| Part | Detail |
|---|---|
| Key | `backup.key`: 32 random bytes, created on first use. **Independent of the token**: rotating the access key does not make backups unreadable (SVR-10) |
| Encryption | AES-256-GCM. File format: 12-byte nonce followed by ciphertext |
| What it backs up | Every top-level `*.sqlite3` in the data directory, using SQLite's backup API. The plaintext copy lives in a temp directory deleted when done |
| Where | `db_backups/programadas/<base>.<timestamp>.enc`. Keeps **7** per database |
| When | `backup_if_due(data_dir, backup_every_hours)`: `lifespan` checks every 600 s and only backs up if the latest backup is older than `backup_every_hours` (24 by default; 0 = off) |
| Restore | `python main.py --restore-backup FILE.enc` writes the decrypted database **next to the file** |

**Gotcha — corrupted `backup.key`.** If it is not 32 bytes, `_backup_key` raises `ValueError` and no backup can be
created or read. The message asks not to delete it if there are backups to read.

**Gotcha — the key is the master key to the backups.** Anyone who loses `backup.key` loses the backups, not just
access to them. The documentation advises keeping a separate copy.

**Gotcha — restore filename.** `--restore-backup` computes the destination with `with_suffix(".sqlite3")`. For
`base.sqlite3.20261214-101500-123456.enc`, the result is `base.sqlite3.20261214-101500-123456.sqlite3`: the timestamp
remains in the name. The file must be renamed before using it as the database.

**Gotcha — top-level folder only.** `glob("*.sqlite3")` does not look inside `db_backups/` or subfolders.

**Pending verification:** no real backup was restored during this review; the flow described is from the code and its
tests.

#### 13.6 In-memory caches

| Module | Class | Use | Behavior |
|---|---|---|---|
| `stale_cache.py` | `StaleCache(fresh_seconds)` | `engine_setup.login_cache` (120 s): "is the engine signed in?" | A fresh value is returned immediately; a stale one is returned **and** refreshed in the background. Only the first query waits. A single in-flight query per key |
| `timed_value.py` | `TimedValue[T](seconds)` | `orch_suggestions_cache` (15 s) and the base of `TtlCache` in `server_shared.py` | A value with a monotonic timestamp; `get(now)` returns `None` if expired |

**Gotcha — `StaleCache.put` schedules nothing.** `put` stores a value with no refresh task; the next `get` on an
expired value does launch the refresh.

**Gotcha — no lock.** `TimedValue` has no lock: two threads writing at the same time leave the last value. That is
acceptable for counters; it would not be for state that must be exact.

---

### 14. Maintenance and Startup

#### 14.1 `cli.py`: the entry point

`server/loro_api/cli.py` is the single entry point. Three ways to reach it: `server/main.py` (a three-line wrapper that
PyInstaller bundles via `loro.spec` and that is used from source), `python -m loro_api` (`__main__.py`, the pip-install
form), and the `loro` command (`[project.scripts]` in `pyproject.toml`). `launch.server_command()` decides which one
autostart and the engines use (`mcp_grants.mcp_command`): the bundled executable, `main.py` if present next to the
package, or `-m loro_api`. Steps in `main()`:

0. If the first argument is `setup`, runs the setup wizard (`setup_wizard.run`, §14.13) and exits.
1. If the first argument is `--mcp-stdio <grant>`, **does nothing else** and starts Loro's MCP server over stdio
   (`mcp_server.serve`). Launched by engines; its output is JSON-RPC.
2. Configures the event loop (`ProactorEventLoop` on Windows).
3. Parses arguments (§14.1.1).
4. If neither a data directory nor `LORO_DATA_DIR` is given, migrates the `VoxNode` → `Loro` folder (compatibility). If
   the result is `busy` (the old app is still open on it) **exits without starting**. Autostart migration only runs in
   the bundled app (`sys.frozen`).
5. Creates `ConfigManager` and applies `--host`/`--port` if provided.
6. Handles commands that exit there: `--install-autostart`, `--uninstall-autostart`, `--restore-backup`,
   `--print-token`.
7. Resolves TLS materials (`resolve_tls_materials`) and **prints the setup URL with a one-time local ticket**
   (`/setup#ticket=…`).
8. Acquires the data directory lock (`acquire_data_dir_lock`). If another server is already running, **exits with code 0**:
   macOS launchd restarts failures, and a second copy is not a failure (CAL-08).
9. With `--headless`: `uvicorn.run(create_app(...), host=listen_host(...), port, ssl if certificate)`.
   Without it: `run_tray(cfg_mgr)` (tray).

##### 14.1.1 Arguments

| Argument | Effect |
|---|---|
| `--headless` | No tray icon (Linux servers, systemd) |
| `--host`, `--port` | Override configuration (saved to `config.json`) |
| `--data-dir` | Data directory |
| `--install-autostart`, `--uninstall-autostart` | Manage autostart and exit |
| `--print-token` | Prints the master token and exits |
| `--restore-backup FILE.enc` | Decrypts a scheduled backup (§13.5) |
| `--mcp-stdio <grant>` | Loro's MCP server for engines (outside this chapter) |

**Gotcha — `--print-token` prints the token to stdout.** It does not mask it; whoever runs the command sees it.

**Gotcha — `--host` persists.** `cfg_mgr.update(patch)` saves the change to `config.json`, not just for that run.

#### 14.2 `tray.py`: the Mac menu bar tray

**What it is for.** Shows an icon in the menu bar and starts the server in a background thread (`TrayController`). It
uses `pystray` and `Pillow`; the Retina icon template adapts to the bar.

| Menu item | Action |
|---|---|
| Status | "Running" or "Stopped" and the port |
| Open Loro Web (default action) | Opens `…/#ticket=<local ticket>` in the browser |
| Open settings (`/setup`) and guide (`/welcome`) | Same, with its path |
| Copy token | Copies `api_token` to the clipboard |
| Restart server | `restart_server()` |
| Start automatically | Enables or disables OS autostart (§14.3) |
| Quit | Stops the server and the icon |

Details:

- Each time the web UI is opened, it creates a **local ticket** (`create_local_ticket`), single-use and valid for 10
  minutes (§7.2).
- `_start_server` reloads the configuration before starting and applies TLS the same way as headless mode.
- `_stop_server` waits up to 8 s for shutdown.
- If the data directory is in use by another server, tray startup also exits (§14.1, step 8).

**Gotcha — the token is copied in plaintext to the clipboard.** It is an explicit user action, but the clipboard keeps
it until replaced.

#### 14.3 `autostart.py`: start at login

| OS | Mechanism | Identifier |
|---|---|---|
| macOS | LaunchAgent: `~/Library/LaunchAgents/dev.sergiomoral.loro-api.plist` | `APP_ID` |
| Linux | User systemd: `~/.config/systemd/user/loro-api.service` | `systemctl --user is-enabled` |
| Windows | Key `HKCU\…\Run`, value `LoroServer` | `winreg` |

- `_launch_command_args()` calls `launch.server_command(windowless=True)`: the bundled executable (`sys.frozen`),
  `python main.py` from source, or `python -m loro_api` from a pip install. On Windows it prefers `pythonw.exe` so
  startup does not open a console.
- `enable_autostart` and `disable_autostart` return `(ok, message)`. With `load=True` they load the service.
- `migrate_legacy_autostart()` removes entries under the old name (`VoxNode`) and creates the new ones. Only called by
  the bundled app.

**Gotcha — running from source does not touch the owner's autostart.** The comment in `cli.py` explains it: a server
started from source (tests, emulator, CDP checks) never changes the login item. Renaming the identifier breaks the
existing entry.

#### 14.4 `keep_awake.py`: keeping the Mac awake

`keep_awake()` launches `caffeinate -i -w <server pid>` for the duration of a turn. The `-w` option makes caffeinate
exit if the server dies. It only runs on macOS and, if `caffeinate` does not exist, does nothing.

**Gotcha — only prevents idle sleep.** The display may turn off; the turn keeps running.

**`AwakeHolder` and the `keep_awake` setting.** In addition to the per-turn context, the "Keep computer awake" setting
(`keep_awake`, off by default) keeps the system awake for as long as the server runs, so Loro can be used from a phone
even when no turn is running. It is managed by `AwakeHolder` (`apply(enabled)`, `stop()`, `active()`, and
`available()`), created in `create_app` and shared via `ServerContext.awake`. Each OS uses the equivalent of
`caffeinate -i`: it asks the system not to sleep, never to keep the screen on.

| OS | Mechanism |
|---|---|
| macOS | `caffeinate -i -w <pid>`: exits automatically if the server dies |
| Windows | `SetThreadExecutionState(ES_CONTINUOUS \| ES_SYSTEM_REQUIRED)` on its own thread, because the state belongs to the thread that sets it; on release, `ES_CONTINUOUS` |
| Linux | `systemd-inhibit --what=idle:sleep --mode=block` wrapping a process that watches the server pid |

Without `systemd-inhibit` on Linux, `available()` is false, the setting does nothing, and the settings screens say so.
It is applied on startup, when changing the setting (`PUT /config` and `POST /api/setup/config`, without local owner
permission: it does not lower any protection), and every five seconds in `watch_resources`, which restarts it if the
process died. `GET /config` and the Settings state return `keep_awake`, `keep_awake_available`, and `keep_awake_active`.
Closing the laptop lid or choosing "Sleep" still suspends the machine.

#### 14.5 `updates.py`: engine and Loro versions

**What it is for.** Reports which version of each engine is installed and which is the latest, and lets the app update
an engine.

- **Version repository** (`update_repository`, configurable with `PUT /updates`): read via `git ls-remote --tags`
  (no password prompt: `GIT_TERMINAL_PROMPT=0`, `BatchMode`). The URL must start with `https://` or be
  `git@host:path`; `protocol.ext.allow=never` blocks external transports.
- **Latest version of an engine**: queries Homebrew's API for each `cask` or the engine's own API
  (`latest_engine_version`).
- **Major version jump**: `is_major_jump` and `major_blocked` prevent updating to a major version without `major: true`.
- **Update** (`update_command`): the command is fixed by the server (a client only picks the engine). If the engine is
  installed via Homebrew, `brew upgrade --cask`; OpenCode asks for its exact version; the rest, `<binary> update`.
- **Timeout**: 600 s. Some CLIs print "failed" and exit 0: the text counts the same as the exit code.

Endpoints (`routes/tools.py`):

| Method | Route | What it does |
|---|---|---|
| GET | `/updates` | Version view (installed, latest, and repository) |
| PUT | `/updates` | Changes the repository (400 if the URL is invalid). Owner only (§4.3) |
| POST | `/updates/engines/{id}` | Updates an engine. **409** if a turn is running ("A task is running"); takes `slots.maintenance` so no turn can start |

**Gotcha — `curl` instead of `urllib`.** `_fetch_json` uses `curl` if available because, per its own comment, the same
requests with `urllib` hung connecting for several minutes in the bundled macOS app (root cause not identified).

#### 14.6 `release_notes.py`: release notes

`NOTES` is a list of entries, newest to oldest, each with Spanish (`es`) and English (`en`) text. `latest()` returns
the first entry in the request's language. `GET /news` serves it.

**Rule** (from the module's own comment): every delivery to the owner adds an entry at the top. An entry without
English text does not appear in the English UI.

#### 14.7 `logging_setup.py`: logging

- Format: `%(asctime)s [%(levelname)s] %(name)s: %(message)s`.
- **Masking** (`mask_sensitive_text`): replaces `Bearer` tokens, key values (`token`, `password`, `secret`, `api_key`,
  `authorization`, …), prompt snippets of 24 or more characters (→ `[texto oculto]`), and the home directory (→ `~`).
  Applied when `privacy_mask` is enabled (on by default).
- **Categories** (`classify_log_category`): `http` (uvicorn), `orchestrator` (name or `[Orquestador]` prefix),
  `client` (`Cliente ` prefix), and `agents` (everything else). Each can be turned off in `logs.categories`.
- **In-memory buffer** (`RingBufferHandler`) to show logs in the web UI; and **rotated file** (`RotatingFileHandler`,
  `max_file_mb` 1–50, `backup_count` 1–20).
- `prune_expired_logs` deletes rotated copies older than `retention_days` (0–365; 0 = do not delete by age). Runs at
  startup and every 86 400 s.
- `clear_logs` empties the file and the buffer. `export_logs_text` produces the download text.

Endpoints (`routes/setup.py`): `GET /logs` and `/api/setup/logs` (read, also for paired devices);
`PUT|POST /logs/config` and `/api/setup/logs/config` (owner only, §4.3); `POST /logs/clear`; `GET /logs/download`.

**Gotcha — logging does not replace the audit log.** `audit.jsonl` is a different file with different rules (§8.5).
`logs/clear` does not delete the audit log.

**Gotcha — `privacy_mask` disabled.** With masking off, tokens and prompts appear in plaintext in the file. It is an
owner option, but the default is safe.

#### 14.8 `metrics.py`: usage counters

- Stores **only counters and short labels**: never prompts, responses, or file contents. Its own comment says so and
  `record` only accepts types in `KINDS` (relays, quota rejections, substitutions, proposed or approved memories,
  interrupted turns, task ratings, aptitude adjustments, …).
- `record` is best-effort: if the database fails, the error is ignored so it does not break the reporting feature.
- `record_usage(engine, model, new, processed)` saves tokens for each completed turn in `turn_usage`.
- `summary(days)` returns totals for the last N days; `GET /metrics?days=` (1–365, default 30) is in
  `routes/knowledge.py`.

**Gotcha — unknown types are silently ignored.** A new type not listed in `KINDS` does not appear in stats and raises
no error.

#### 14.9 `usage_service.py`: per-engine quotas and failures

`UsageService` is the only place that asks an engine for its quota and remembers its recent failures:

- `all(refresh)`: quota for all engines, cached for `USAGE_CACHE_SECONDS` (60 s) with timeout `USAGE_TIMEOUT_SECONDS`.
- `quota_remaining(engine, model)`: remaining percentage for the queue (§11.6).
- `describe_failure(engine_id, message, tool_events, model, orchestration_id, conversation_id)`: classifies an error
  (`classify_error`) and describes it to the user. If it is quota-related, leaves a notice (`QuotaNotices`) and notifies
  the owner (`_tell_owner`).
- `record_turn_usage`: feeds `metrics.record_usage`.
- `recent_failure(engine, model)` and `failure_key`: passed to `team_versions` as `recent_failure`, so the orchestrator
  avoids an engine that just failed when assigning a task.

**Gotcha — quota is the engine's estimate.** What each CLI returns is what that CLI says; Loro knows no more.
That is why `quota_errors.py` also classifies by error text.

#### 14.10 `i18n.py` and server strings

- **Per-request language**: `resolve(configured, requested, Accept-Language)`. The client sends `X-Loro-Lang` or the
  `loro_lang` cookie; otherwise the setting (`es`, `en`, or `auto`) decides. With `auto`, any language other than
  Spanish counts as English (§4.7).
- **Strings**: `server_es.txt` (1159 lines) and `errors_es.txt` (221). Format `English => Spanish`, one line per string;
  `{}` is a value and `\n` is a newline. Strings in `errors_es.txt` are translated via `translate_error` (HTTP errors);
  those in `server_es.txt`, via `t()`.
- `t(english, *values)`: if no translation exists, returns the English text as is. `localize` translates nested
  structures. `mark(text)` only marks a string for later translation (tables built at startup).
- `tr(es, en)`: direct form for one-off strings.
- Text written by the **agent** is never translated (module header).

**Gotcha — missing strings fall back to English.** If someone adds a message in code and forgets to add it to
`server_es.txt`, Spanish users see it in English with no warning. Tests do not catch this.

**Gotcha — `mark` does not translate.** Anyone building a table at startup and showing it later must pass its strings
through `localize` on every response.

#### 14.11 `maintenance.py` and `routes/maintenance.py`: storage and diagnostics

**Cleanup categories** (`maintenance.CATEGORIES`): `attachments` (chat attachments in the temp folder), `logs` (logs),
`removed_copies` (`copies-removed/`), and `skill_backups` (`skill_backups/`). Conversations, projects, knowledge,
settings, and copies pending application are never touched.

| Method | Route | What it does |
|---|---|---|
| GET | `/news` | Latest release notes (§14.6) |
| GET | `/maintenance/storage` | Files and bytes per category |
| POST | `/maintenance/clean` | Cleans a category. **409** if a turn is running ("Wait for the agent to finish"). Attachments for queued messages are kept. For `logs`, requires owner or direct access |
| GET | `/maintenance/diagnostics` | Text report to attach to a bug report: version, OS, settings without token, engines, storage, and the last 400 log lines. Redacts the token and replaces the home directory with `~` |

**Gotcha — the report redacts by text.** `diagnostics` uses `redact_secrets` with the token as a known secret. A secret
not in `known_secrets` (e.g., an engine key) is only redacted if the pattern recognizes it.

#### 14.12 General maintenance and startup gotchas

- `cli.py` prints the setup ticket to stdout: anyone looking at the terminal sees it. It is single-use, but it is best
  not to share that output.
- `--headless` has no tray: restarting from the web UI only works if `on_restart_requested` is set
  (`POST /api/setup/restart` responds "Manual restart required in headless mode").
- Changing host, port, TLS mode, certificate, or (with self-signed TLS) the public address requires a restart: the
  settings response includes `restarting`.

#### 14.13 Installation: `install.sh`, `install.ps1`, `setup_wizard.py`, and packaging

Four pieces, so the visuals and logic are written only once:

- **`install.sh` (macOS and Linux) and `install.ps1` (Windows)**, at the repository root. They do the minimum: look for
  Python 3.11 or newer (if missing, explain how to install it and stop), create an isolated venv (`~/.loro/venv`;
  `%LOCALAPPDATA%\Loro\venv`), install Loro with `pip install --upgrade <source>`, link the `loro` command
  (`~/.local/bin/loro`; on Windows the venv's `Scripts` folder is added to the user PATH), and hand off to `loro setup`.
  Same options on both: `--yes --no-autostart --keep-awake --no-open --no-start --source --python --home --uninstall
  --purge --help` (on Windows also via `$env:LORO_ARGS`). The source comes from `--source`, `LORO_SOURCE`, the repo copy
  where the script sits, or `DEFAULT_SOURCE` (empty until published). `install.ps1` is pure ASCII: accents are `\u`
  escapes, because Windows PowerShell reads a file without a BOM as ANSI and a BOM breaks `irm | iex`.
- **`setup_wizard.py` (`loro setup`)**: checks prerequisites (Python, git, agents, port), prompts with a checklist
  controlled by arrow keys, Space, and Enter (`checklist`; `read_key` uses `termios` on macOS and Linux and `msvcrt` on
  Windows; without a terminal it uses defaults), writes autostart (`enable_autostart(load=False)`: the wizard itself
  starts the server), saves `keep_awake`, starts the server detached from the terminal, and reads the `/setup#ticket=…`
  URL from its log (`setup-start.log`), carrying the one-time ticket (tickets live in server memory, so another process
  cannot create one). Checklist rows never exceed terminal width: a wrapped row breaks redrawing. Its strings go
  through `i18n.t`, and the language comes from `LORO_LANG` or the system locale.
- **The terminal parrot** (`scripts/installer/logo.txt`): generated from `branding/loro-cabeza.svg` with
  `scripts/gen_installer_logo.py render` (Chrome and Pillow) and copied into `install.sh`, `install.ps1`, and
  `setup_wizard.py` with `… inject`. `test_installer.py` fails if copies drift. Drawn only with 24-bit color.
- **pip packaging**: `pyproject.toml` declares `setuptools` as the build system, the `loro_api` package (`server/`
  folder), its data (`web`, `builtin_skills`, `*.txt`), the version from `loro_api.__version__`, and dependencies from
  `server/requirements.txt`. The installer uses the wheel itself (`pip wheel` produces `loro_server-<version>`).

**Tested:** real macOS (install, repeat, uninstall, `--purge`, Spanish and English, at 104 and 80 columns, with keyboard
in a pseudoterminal) and `test_installer.py`. **Not yet run on real hardware:** Windows (`install.ps1`, `pythonw.exe`
for autostart, `msvcrt`) and Linux (user systemd, the Linux branch of the script).

---

### 15. Repository Structure, Tests, and Workflow

#### 15.1 Repository map

| Path | Contents |
|---|---|
| `AGENTS.md` | Instructions for AI agents working in the repository (each owner may add their own in local files) |
| `README.md`, `SECURITY.md`, `LICENSE` | Public documentation and security |
| `app/` | Android app (Jetpack Compose), with its own Gradle setup |
| `build.gradle.kts`, `settings.gradle.kts`, `gradle/`, `detekt.yml`, `detekt-baseline.xml` | Android build and static analysis |
| `server/` | Python server (see §15.2) |
| `scripts/` | Check and screenshot utilities (see §15.3) |
| `tools/` | Web build tools: `tailwind-build` and `editor-bundle` (see §15.3) |
| `docs/` | Documentation, sprints, screenshots, and analysis |
| `interno/sprints/` | One directory per sprint (see §15.5). Only on the owner's machine: not pushed to GitHub (in `.gitignore`) |
| `.agents/skills/` | `loro-para-agentes`: guide to what an agent can do inside Loro (published and bundled in the server) |
| `branding/` | Logos and brand icons |

#### 15.2 Inside `server/`

| Path | Contents |
|---|---|
| `main.py` | Entry-point wrapper: calls `loro_api.cli.main` (§14.1) |
| `loro.spec` | PyInstaller spec: bundles `main.py`, reads the version from `loro_api/__init__.py` (SVR-09) |
| `requirements.txt` | Runtime dependencies: FastAPI, uvicorn, python-dotenv, python-multipart, psutil, edge-tts, sherpa-onnx (pinned to 1.13.8), pystray, pillow, qrcode, cryptography |
| `requirements-dev.txt` | Includes `requirements.txt` and adds PyInstaller |
| `loro.icns` | macOS app icon |
| `scripts/` | `build_macos.sh`, `build_linux.sh`, `build_windows.bat` (packaging) |
| `loro_api/` | The application package (§2–§14 and remaining chapters) |
| `tests/` | 290 test files (§15.4) |

`loro_api/` subpackages:

- `routes/` (30 modules): each has `register(app, ctx)` (§2.4).
- `adapters/`: one adapter per engine (`agy.py`, `codex.py`, `claude.py`, `opencode.py`, `acp.py`, …) and `registry.py`.
- `orchestrator/`: orchestrator (`store`, `turns`, `routing`, `profiles`, `usage`, `parallel`, `plan`, …).
- `web/`: `chat.html`, `setup.html`, `welcome.html`, `sw.js`, `manifest.webmanifest`, `static/`.
- `builtin_skills/`: skills bundled with Loro.

#### 15.3 `scripts/` and `tools/`

`scripts/` (repository root). Note: `scripts/__pycache__` is Python cache, not content.

| File | Purpose |
|---|---|
| `isolated_server_config.py` | `config.json` for isolated test servers: each engine points to `fake_engine.sh` |
| `fake_engine.sh` | Drop-in for engine binaries in isolated servers: answers the version check and fails every turn with a clear message |
| `loro-check.sh` | Project actions executed by Loro's MCP tool (`lint`, `test`, `build`), per `.loro.json` |
| `cache_dir.sh`, `cache_paths.py` | Where a cached environment lives (`~/.cache/loro-NAME`, or the previous name if it exists) |
| `build_tailwind.sh` | Regenerates `web/static/vendor/tailwind.css` when web classes change |
| `capturas_anchos.py` | Web screenshots at phone and tablet widths, against an isolated server |
| `verify_web_cdp.py` | Walks web flows in headless Chrome via CDP, against an isolated server (port 8799) |
| `a11y_audit.js`, `layout_audit.js`, `auditoria_maquetacion.py` | Accessibility, layout, and truncated-text audits without inspecting screenshots |
| `brand_icons.py` | Generates app icons from `branding/` |
| `android_emulator.sh` | Starts the Android emulator to test against an isolated server |

`tools/`:

- `tailwind-build/`: `input.css` and `tailwind.config.js`; dependencies are pinned by `package-lock.json`. `scripts/build_tailwind.sh` generates `web/static/vendor/tailwind.css`.
- `editor-bundle/`: npm package (`loro-editor-bundle`) that builds the code editor (CodeMirror) shared by the web UI and Android app; its sources live in `src/` (`editor.js`, `highlight.js`).

#### 15.4 Server tests

**Command** (from `CONTRIBUTING.md`):

```
cd server && ~/.cache/loro-server-venv/bin/python -m unittest discover -s tests -q
```

The virtual environment is `~/.cache/loro-server-venv` (on this machine it is a symlink to the environment created under
the previous name, `voxnode-server-venv`).

**Verified result in this review** (see §16): `Ran 1838 tests`, `OK (skipped=4)`, time 155 s.

Test helpers:

- `tests/asgi_client.py`: minimal ASGI client using real middleware and routes, with no network.
- `tests/fakes.py`: fake engine with scenarios mimicking real adapters, to test relays and chats without spending quota.
  Test-only; not bundled.

**Test gotchas:**

- Pillow `DeprecationWarning` messages in `test_tray_icon.py` are not failures: they appear in output and do not affect
  the result.
- `create_app()` opens databases and prunes files; tests must use temporary data directories.
- In this review, the first background run of the suite finished without writing output (cause not investigated); the
  foreground run with a timeout did produce the result in §16.

#### 15.5 Branch and sprint workflow

Sources: `AGENTS.md` and `CONTRIBUTING.md`. The owner's way of working (sprints, branches, journal) lives in local files
that are not published.

- Each sprint works on its `sprint/NN-name` branch. Never commit to `main`.
- Before starting a sprint: `git merge --ff-only main` on its branch.
- **One commit per task.** Before each commit, check the branch (`git branch --show-current`).
- When closing a sprint, review `docs/loro-readme.html` and merge changes into `main` with the owner's approval.
- Sprints run in order (`interno/sprints/README.md`). All nine are listed there, from 01 (secure foundation) to 09
  (release).
- Sprint documents live in `interno/sprints/NN-name/`. Those for `final`, `base`, `optimizacion`, and `post-optimizacion`
  are earlier and closed.

#### 15.6 Workflow gotchas

- Sprint documentation paths carry earlier branch names (`sprint/07-publicacion`, `sprint/08-post-lanzamiento`) that
  were renamed; the README notes this.
- An agent working on a detached `HEAD` (a task working copy) cannot commit if the sprint branch is checked out in
  another folder; it leaves changes uncommitted.

---

### 16. Checks Performed in This Review

| Check | Result |
|---|---|
| Server suite: `cd server && ~/.cache/loro-server-venv/bin/python -m unittest discover -s tests -q` | `Ran 1838 tests in 155.013s`, `OK (skipped=4)`, exit code 0 |
| Code reading | Core, sessions, queue, sockets, persistence, and maintenance modules read where they define behavior. For some (`tray.py`, `updates.py`, `logging_setup.py`, `autostart.py`, `usage_service.py`, `metrics.py`), the main functions were read, not every line |
| Endpoint verification | List extracted from `@app.*` decorators in `routes/` and `server.py` |

**Not verified in this review:** real restoration of an encrypted backup; deployment of the bundled executable; macOS
tray behavior (code read only); web build. None of these were executed.

---

### 17. Pending Items and Chapter Risks

**Pending verification or documentation in another chapter:**

- `scheduler.py` (schedules), `orchestrator/` (except what the core needs), `adapters/`, and `turn_pipeline.py` have
  their own chapters.
- The exact behavior of `knowledge_store.py` and `prompt_store.py` (migrations) was not read in detail; only their
  schema version and file were noted.
- Whether WebSocket messages have a size limit enforced by Starlette has not been checked (Loro does not set one).

**Risks worth watching:**

1. `project_secrets.json` and `external_mcp_secrets.json` in plaintext (§13.1).
2. `backup.key` with no copy stored elsewhere: without it, scheduled backups cannot be read (§13.5).
3. Untranslated strings appear in English in the Spanish UI with no warning (§14.10).
4. `hold` pauses the entire queue, not just one message (§11.9).
5. The remote terminal, when enabled, gives a full shell to any device with full access (§12.2).
6. `interrupt_running_relays` does not retry, but an interrupted relay may have changed files outside Loro (§13.4).
7. The protection on `devices.json` depends on its last read succeeding; other stores do not always use `read_store`
   (§13.3).

---
# 2. Engines and turns

> Chapter of the Loro technical documentation. Describes the code of `server/loro_api` as it stands on
> `the sprint branch`. Where something could not be confirmed by reading the code, it is explicitly stated
> ("not verified").

### Table of contents

1. [Overview: what an engine and a turn are](#1-overview-what-an-engine-and-a-turn-are)
2. [Full lifecycle of a message](#2-full-lifecycle-of-a-message)
3. [Unified event protocol](#3-unified-event-protocol)
4. [Adapters: contract, registry, and capabilities](#4-adapters-contract-registry-and-capabilities)
   - 4.1 `adapters/base.py`
   - 4.2 `adapters/registry.py`
   - 4.3 `engine_manifests.py` and `engines.py`
5. [Claude Code engine (`adapters/claude.py`, `claude_notices.py`, `claude_subagents.py`)](#5-claude-code-engine)
6. [Codex engine (`adapters/codex.py`, `codex_app.py`, `codex_changes.py`)](#6-codex-engine)
7. [OpenCode engine (`adapters/opencode.py`)](#7-opencode-engine)
8. [Antigravity (`adapters/agy.py` and `agy_*.py`)](#8-antigravity-agy)
9. [Generic connectors: CLI and ACP (`adapters/cli.py`, `adapters/acp.py`, `adapters/acp_sessions.py`)](#9-generic-connectors-cli-and-acp)
10. [Approvals and permissions (`adapters/approvals.py`)](#10-approvals-and-permissions)
11. [Quotas and limits (`adapters/usage.py`, `quota_errors.py`, `quota_notices.py`)](#11-quotas-and-limits)
12. [Engines: catalog, manifests, installation, processes, and projects](#12-engines-catalog-manifests-installation-processes-and-projects)
13. [Engine text: titles, file sends, and cleanup (`engine_messages.py`)](#13-engine-texts-titles-file-sending-and-cleanup)
14. [Capability probe (`capability_probe.py`)](#14-capability-probe)
15. [Loadable connectors (`plugins.py`)](#15-loadable-connectors)
16. [Commands (`commands.py`)](#16-commands)
17. [The turn pipeline](#17-the-turn-pipeline)
18. [HTTP routes for chat, conversations, context, engines, versions, and tools](#18-http-routes)
19. [How a conversation is saved and resumed](#19-how-a-conversation-is-saved-and-resumed)
20. [Known pitfalls](#20-known-pitfalls)
21. [What could not be confirmed](#21-what-could-not-be-confirmed)

---

### 1. Overview: what an engine and a turn are

An **engine** is an AI program that Loro controls on the owner's computer: Antigravity (`agy`), Codex
CLI, Claude Code, OpenCode, or a custom connector. Loro does not implement any model: it launches the engine as a subprocess,
passes the message to it, reads what it writes, and translates it into a single event protocol consumed by the web and Android
apps.

A **turn** is a user request and the engine's complete response to it. A turn has these properties:

- It starts when the user sends a message (chat `POST`, see §18) and ends with a `done`, `error`, or
  `cancelled` event.
- It has no total duration limit. It is only cut off if the engine **writes nothing** for the "maximum wait
  without activity" configured per engine (`timeout_seconds`, in Settings → Engines). It is an idle timeout, not a
  duration limit.
- It runs under an **execution lock** (`exec_lock`) per engine: two turns for the same engine do not run at the same time
  within the same Loro process (except for engines that allow it, see §4.1 `read_only_mode`). Orchestrator tasks
  use the same machinery but in separate working copies.

Main pieces (and where they live):

| Piece | File | Role |
|---|---|---|
| Adapter contract | `adapters/base.py` | `AgentAdapter` protocol, `AgentCapabilities`, `AgentRunContext`, turn instructions |
| Registry | `adapters/registry.py` | Creates and stores one instance per engine; adds loaded connectors |
| Fixed catalog | `engine_manifests.py` | Id, name, default binary, permission modes for each engine |
| Built-in engines | `adapters/claude.py`, `codex.py`, `opencode.py`, `agy.py` | One adapter per CLI |
| Generic connectors | `adapters/cli.py`, `adapters/acp.py` | Base for "one command per message" and for the ACP protocol |
| Turn pipeline | `turn_pipeline.py` and the `turn_*.py` files | What Loro prepends to the message before and what it does with the response after |
| Routes | `routes/chat_runs.py`, `routes/conversations.py`, … | HTTP endpoints that start turns and read conversations |

### 2. Full lifecycle of a message

Diagram of a message's path from when the user sends it until it is saved:

```mermaid
sequenceDiagram
    autonumber
    participant U as Web / Android
    participant R as routes/chat_runs.py
    participant P as turn_pipeline.py (+ turn_*.py)
    participant S as run_service / run_slots
    participant A as Adapter (claude, codex, ...)
    participant M as Engine (CLI process)
    participant D as Disk (state, conversation)

    U->>R: POST message (text, files, engine, mode, model)
    R->>P: prepare turn (context, instructions, memories, files)
    P->>S: request slot (run_slots) and register active turn
    S->>A: stream_prompt(ctx, prompt, ...)
    A->>M: launch CLI (arguments, cwd, project secrets)
    loop while the engine writes
        M-->>A: output lines (JSON / text / ACP)
        A-->>S: normalized events (init, delta, status, ...)
        S-->>U: events over WebSocket / SSE
    end
    A-->>S: done (clean response, attachments, token usage)
    S->>D: save messages, state, and turns
    S-->>U: done
```

The steps, with the module involved:

1. **Arrival** (`routes/chat_runs.py`): receives the message and delegates it to `turn_pipeline`.
2. **Preparation** (`turn_pipeline.py`, `turn_knowledge.py`, `turn_documents.py`, `turn_copies.py`, `context_hints.py`,
   `context_options.py`, `task_hints.py`, `spoken.py`): adds the turn's system instructions
   (`instructions_for_turn`), Loro's knowledge context, attached documents, context hints,
   and decides the working folder (or an isolated copy for tasks).
3. **Execution** (`run_service.py`, `run_slots.py`, `live_run.py`, `run_journal.py`): reserves an execution slot,
   saves the turn state in `runtime`, and records each event in the turn journal.
4. **Engine** (`adapters/<engine>.py`): `stream_prompt` launches the CLI with its arguments, writes the message via standard
   input (or via temporary files), and translates its output.
5. **Events to the client**: each event is forwarded over the chat channel (WebSocket / SSE; see §18). The client
   rebuilds the bubble with `delta`, the steps with `status`, and the completion with `done`.
6. **Closing and saving** (`turn_changes.py`, `handoff.py`, `conversation_notes.py`, `engine_messages.py`): on completion,
   the response is cleaned up (titles, memory blocks, file sends), token usage is calculated,
   conversation state is updated, and `done` is emitted.

Pipeline details are in §17; saving and resuming are in §19.

### 3. Unified event protocol

Every adapter is an **async generator** that yields Python dictionaries with a `type` field. Clients only
know about these types. They are used in the order: `init` → (`status`, `delta`, `checklist`, `subagent`, `retrying`,
`permission_request`, `question`, `artifact`…) → `done` | `error` | `cancelled`.

Table of types (according to the actual code; frequencies refer to how many times they appear in the adapters):

| `type` | Emitted by | Main fields | Meaning |
|---|---|---|---|
| `init` | Claude (upon receiving `system/init`), Codex (`thread.started`), ACP (on start); `cli` does not emit it | `conversation_id`, `model`, `workdir` | Assigned or confirmed conversation and actual folder. |
| `delta` | All streaming adapters | `text` (only the new text) | Visible text appended to the response. |
| `status` | Claude, Codex, ACP, OpenCode, Antigravity | `state` (`thinking` / `tool`), `tool_name`, `detail`, `step_state` (`RUNNING`/`DONE`/`FAILED`), `step_index`, `command`, `output`, `exit_code`, `paths`, `started_at` | An activity step (thinking or tool). |
| `checklist` | Claude (`TodoWrite`), Codex (`todo_list`), ACP (`plan`) | `steps: [{title, status}]` | Agent's plan. |
| `subagent` | Claude (`Task` subagents), Codex (`collab_tool_call`) | Subagent cards with activity and result | Turn's subagent team (see §5). |
| `retrying` | Claude | `active`, `reason`, `attempt`, `max_retries`, `retry_delay_ms`, `error_status` | The engine is retrying an API request. |
| `permission_request` | Claude, Codex (`app-server`), ACP, Approvals | `request_id`, `request_nonce`, `tool_name`, `detail`, `title`, `full`, `reason`, `paths`, `can_explain` | Asks the user for permission before acting (safe mode). |
| `question` | Antigravity (`ask_question`) | `questions`: questions with options and `allow_free_text` | The agent asks the user a question; the user's next message is the answer. |
| `artifact` | Antigravity (`write_file` of an `.md` in `.gemini`) | `path`, `name` | Document produced by the agent; the gallery stores it by reference. |
| `permission_resolved` | Loro (when answering a permission) | `request_id`, `approved`, optional `code` (e.g. `unanswered`) | All clients following the turn learn that the permission was resolved. Not emitted by the engine. |
| `done` | All | `conversation_id`, `response` (clean text), `usage`, `attachments`, `duration_seconds` | Successful end of the turn. |
| `error` | All | `message` (already translated text) | End with failure. Can arrive mid-turn (e.g. Codex `error`). |
| `cancelled` | All | `message` or `response` | The user stopped the turn. |

Notes:

- `done` in `cli` and ACP carries an empty `conversation_id` or Loro's conversation id; in Claude and Codex, the real id.
- `usage` (in `done`) has, when reported by the engine: `input_tokens`, `output_tokens`, `cache_read_input_tokens`,
  `cache_creation_input_tokens`, `new_tokens`, `processed_tokens`, `total_tokens` (= `new_tokens`), `cost_usd`,
  `context_tokens`, `context_window`. Meanings in §5 and §6.
- Non-content events (for example `status` with `state: "thinking"`) are saved in the `steps` field of the
  last assistant message so that a reopened conversation shows the steps.

### 4. Adapters: contract, registry, and capabilities

#### 4.1 `adapters/base.py`

**Purpose.** Defines the contract fulfilled by each engine (`AgentAdapter`, a `runtime_checkable` `Protocol`), the
declared capabilities (`AgentCapabilities`), the execution context (`AgentRunContext`), and the instructions that
Loro prepends to each message.

**Files.** `adapters/base.py`.

**Key pieces.**

- `SYSTEM_WRAPPER` / `SYSTEM_WRAPPER_EN`: text prepended to each prompt. Asks for a direct and concise response, without
  complex tables if it will be read aloud, and the exact line `[[SEND_FILE:/absolute/path]]` to send files.
  Both versions exist because `tr()` chooses based on the server language; both are recognized when reading transcripts.
- `VOICE_STYLE` / `VOICE_STYLE_EN`: added only when the turn is spoken (voice mode, VOZ-06): brief responses,
  a few sentences, no lists or code blocks unless requested.
- `set_voice_mode(enabled)` sets in a `ContextVar` (`loro_voice_mode`) whether the current turn is a voice turn;
  `instructions_for_turn()` returns what is prepended: common instructions + voice style if applicable.
- `strip_wrapper(text)` removes what Loro prepended from a saved prompt (instructions and knowledge context,
  via `knowledge_context.strip_context`). Used when reading transcripts so the scaffolding is not shown.
- `AgentCapabilities` (frozen dataclass), with these flags:

| Capability | Default | Meaning |
|---|---|---|
| `supports_streaming` | `True` | Emits `delta` while writing. |
| `supports_conversations` | `True` | Saves conversations that can be reopened. |
| `supports_models` | `True` | Lists models. |
| `supports_quotas` | `False` | Reports quotas (`get_usage`). |
| `supports_subagents` | `False` | Launches subagents with their own cards. |
| `supports_artifacts` | `False` | Produces artifacts. |
| `supports_diff_revert` | `False` | Allows reviewing and reverting file changes from a turn. |
| `supports_interactive_permissions` | `False` | Asks the user for permission before acting. |
| `native_search` | `False` | Searches its own transcripts when listing with a query. |
| `keeps_workdir` | `False` | The conversation belongs to a folder; opening it moves the session there. |
| `read_only_mode` | `False` | Its plan mode is read-only and enforced by the engine; allows two concurrent turns on the same project (C-32). |
| `hears_while_running` | `False` | Listens for new messages while working (CAP-13). |

- `AgentRunContext` (dataclass): what Loro passes to each `stream_prompt`: `cfg` (server configuration),
  `runtime` (shared dictionary for the active turn: `text`, `status`, `steps`, `checklist`, `subagents`,
  `active_proc`, `active_stdin`, `cancel_requested`, `pending_permission_id`, `unread_cids`…), `download_registry`
  (download paths for sent files), `load_state`/`save_state` (persistent server state),
  `add_recent_workdir`, `exec_lock` and `state_lock` (locks), `system_wrapper` (already-prepared instructions), and `extra`
  (per-turn flags: `detached`, `asks_owner`, `read_only`, `mcp`, `team_listens`, `local_ports`).
- `AgentAdapter` (Protocol): `engine_id`, `display_name`, `capabilities`, and the methods `is_available(cfg)`,
  `stream_prompt(ctx, prompt, model, mode, effort, workdir, conversation_id, file_paths, file_suffix)` (event
  generator), `conversation_workdir`, `list_conversations`, `read_messages`, `search_conversations`, `list_models`,
  `get_usage`, `compact_conversation`, `delete_conversation`.

**Flow.** `stream_prompt` is the single entry point for a turn. Parameters arrive already resolved by the pipeline
(model, mode, effort, folder, conversation id, attached files, and suffix with references to them).

**State on disk.** None of its own: each adapter decides where to store its own state (see their sections).

**Pitfalls.**

- `AgentRunContext.system_wrapper` must contain the prefix already chosen for the language; if left empty, the engine receives no
  instructions.
- `strip_wrapper` recognizes both versions (Spanish and English) so changing the language does not leave instructions visible
  in old transcripts.

#### 4.2 `adapters/registry.py`

**Purpose.** Store one instance per engine and resolve it by id.

**Files.** `adapters/registry.py`.

**Key pieces.**

- `AdapterRegistry(data_dir)`: creates `CodexAdapter`, `ClaudeAdapter`, and `OpenCodeAdapter` with the server's data
  directory, and `AgyAdapter()` with no arguments. Stores an `_adapters` dict keyed by `engine_id`.
- `get_adapter(engine_id)`: lowercases the id and, if it does not exist, **defaults to Antigravity (`agy`)**.
  This is the fallback rule: an unknown id does not fail, it is handled by `agy`.
- `list_engines_info(cfg)`: list of `{id, name, available, capabilities}` for the engines screen.
- `create_registry(data_dir)`: creates a registry **per server**. Adds connectors loaded by `plugins.loaded()` and
  takes from the global registry the Antigravity adapter and connectors registered with `register_adapter`
  (not Codex, Claude, or OpenCode, which are created fresh with the server's data directory).
- A global `_default_registry` with aliases `get_adapter`, `list_adapters`, `list_engines_info`,
  `register_adapter`, for code that does not receive the server's registry.

**Flow.** On startup, `create_registry` is called with the data directory; routes query the adapter with
`get_adapter(engine)` according to the engine chosen in the chat.

**Pitfalls.**

- An engine whose id is not in the registry is silently handled by Antigravity. If a connector does not appear, check that
  `plugins.load()` loaded it (see §15) before looking for another cause.
- `create_registry` reuses adapters from the global registry, but **not** Codex, Claude, and OpenCode (which are
  created fresh with the correct data directory).

#### 4.3 `engine_manifests.py` and `engines.py`

**`engine_manifests.py`** describes what Loro needs to know about each engine **without importing its adapter**:

- `EngineManifest` (frozen dataclass): `id`, `name`, `default_bin` (program searched in PATH if the owner has not
  specified one), `permissions` (allowed values for the permission setting; the first is the default),
  `summary`, `vendor`, `icon`.
- `BUILT_IN`:

| id | name | binary | allowed permissions (first is default) |
|---|---|---|---|
| `agy` | Antigravity | `agy` | `auto`, `ask` |
| `codex` | Codex | `codex` | `workspace-write`, `read-only`, `danger-full-access` |
| `claude` | Claude Code | `claude` | `acceptEdits`, `auto`, `bypassPermissions` |
| `opencode` | OpenCode | `opencode` | `auto`, `plan` |

- `register(manifest)` / `unregister(id)`: connectors add or remove manifests; `unregister` **does not** remove
  built-in ones (`is_built_in`). `NAMES` is a dictionary of names updated in place so modules that
  import it see the change.
- `ids()`, `get(id)` (raises `KeyError` if it does not exist).

**`engines.py`** has no logic: it is the public entry point that re-exports functions from `agy_conversations`,
`agy_session_changes`, `agy_transcripts`, `engine_messages`, `engine_processes`, and `engine_projects` so that routes and
adapters import from a single place (`from ..engines import ...`). Its `__all__` lists the re-exported
functions.

**Pitfalls.**

- Permissions in `EngineManifest.permissions` are **configuration values** that each adapter interprets in its own way
  (e.g. Claude translates `acceptEdits`, `auto`, `bypassPermissions` to its CLI modes); they are not the same as the chat
  mode (`auto`, `plan`, `accept-edits`, see §5).

### 5. Claude Code engine

**Purpose.** Run the `claude` CLI in `-p` mode with `stream-json` output and translate its JSON lines into Loro events.
It reads and writes Claude Code's history (its transcripts), so a Claude conversation can be reopened from
Loro even if it was started in the terminal.

**Files.**

- `adapters/claude.py` (1174 lines): `ClaudeAdapter` and all translation functions.
- `adapters/claude_notices.py`: `<task-notification>` blocks (subagent completion notices).
- `adapters/claude_subagents.py`: reading subagent files and activity.
- `subagents.py` (top level): `SubagentTracker`, subagent cards shared across engines.
- `adapters/codex_changes.py`: reused to review Claude's file changes (`fileChange` format).
- `adapters/usage.py`: quotas (see §11).

#### 5.1 Locating the binary

- `resolve_claude_bin(cfg)`: if the owner has configured a binary (`cfg.engine("claude").bin`) or the
  `LORO_CLAUDE_BIN` environment variable exists, looks it up with `shutil.which`; if not found, returns `None` (does not fall back to auto-detected).
- `detect_claude_bin()`: searches for `claude` in PATH and in `/opt/homebrew/bin`, `/usr/local/bin`, `~/.local/bin`, and
  `~/.claude/local/claude`.
- `ClaudeAdapter.is_available(cfg)` = `resolve_claude_bin(cfg) is not None`.

#### 5.2 Launching the CLI

Base arguments (`_run`):

```
claude -p --output-format stream-json --verbose --include-partial-messages --permission-mode <mode>
```

and, depending on the turn:

| Condition | Added argument |
|---|---|
| Listening safe mode (`asking`) or listening team | `--input-format stream-json` (the message enters as a JSON line and more messages can be written) |
| Safe mode that asks | `--permission-prompt-tool stdio` (Claude asks for permissions on its stdout and Loro replies on stdin) |
| Existing conversation | `--resume <session_id>` |
| Model other than `default` | `--model <alias>` |
| Valid effort | `--effort low\|medium\|high\|xhigh\|max` |
| Attachments | `--add-dir <folder of each attachment>` |
| Read-only turn (`read_only`) | `--tools=Read,Glob,Grep`, `--disallowedTools=Edit,Write,MultiEdit,NotebookEdit,Bash`, `--strict-mcp-config` |
| Loro tools (`mcp`) | `--mcp-config <config>` and `--allowedTools=mcp__loro,...` |

Other launch details:

- The **prompt** is written to a temporary file (or, in listening mode, as a JSON line on standard input) with
  `ctx.system_wrapper` + prompt + `file_suffix`. No shell command line is constructed.
- The process runs in the project directory, with `project_secrets.environment(project)` (project secrets,
  see §12) and in its own process group (`process_group_kwargs`) so the entire group can be terminated.
- Maximum output line size is 16 MiB (`limit`).

#### 5.3 Permission modes

`_permission_mode(chat_mode, safe_mode, configured)`:

| Chat mode | Safe mode | Result (`--permission-mode`) |
|---|---|---|
| `plan` | (any) | `plan` |
| (any) | yes | `manual` (Claude asks before acting) |
| `accept-edits` | no | `acceptEdits` |
| `auto` | no | `bypassPermissions` if the owner configured it that way; otherwise `auto` |
| other | no | configured value if in `PERMISSION_MODES` (`acceptEdits`, `auto`, `bypassPermissions`, `dontAsk`, `plan`); otherwise `acceptEdits` |

Additionally, a **detached** turn that has no owner to ask (the orchestrator main agent, a
capability probe) is treated as `plan` when safe mode is active (`silent`). A task executor can
ask the owner through its orchestration (`asks_owner`).

#### 5.4 Output translation (`_run`)

Each JSON line from Claude is classified by `type` (`_run`):

| Claude line | Loro action |
|---|---|
| `control_request` | `_answer_control`: if `can_use_tool`, creates a permission request (`approvals.ask`) and emits `permission_request`; `AskUserQuestion` is denied with "ask in the response"; others reply with an "unsupported" error. |
| `control_cancel_request` | `approvals.cancel(request_id)`. |
| `system/init` | Saves `conversation_id` (real UUID) and emits `init` with model and folder. |
| `system/api_retry` | Emits `retrying` (`retry_event`) with reason and attempt number. When progress resumes (`stream_event`, `assistant`, `user`, `result`), emits `retrying` with `active: false`. |
| `stream_event` / `text_delta` | Emits `delta` with the new text, after filtering out `<task-notification>` blocks (`NoticeStream`). |
| `stream_event` / `message_stop` | Flushes the rest of the notice filter and emits it as `delta`. |
| `assistant` / `thinking` | Adds a `thought` step and emits `status` with `state: "thinking"`. |
| `assistant` / `tool_use` | `_tool_started`: `TodoWrite` → `checklist`; `Task`/`Agent` → new subagent (`tracker.start`); others → `tool` step and `status` with `state: "tool"`, `step_state: "RUNNING"`. |
| `assistant` with `parent_tool_use_id` | Subagent activity (`_feed_subagent`): its words **do not** enter the response. |
| `assistant` with `error` or `is_api_error_message` | An API error written as a message (plan limit, expired login): its text is kept as `api_error` and does not enter the response; a later normal answer clears it. |
| `user` / `tool_result` | `_tool_finished`: closes the step (`DONE` or `FAILED`), with Bash output (up to 8000 characters). If it is the result of a `Task`, closes the subagent card. If a `SendMessage` woke a subagent up (`resumedAgentId`), opens a card with the id of that call. |
| `user` with a hand-back (`origin.handback`, or the `<agent-message>` text) | Closes the card of that agent with the report it handed back. |
| `rate_limit_event` | Saves the plan limits (`_save_rate_limits`) to serve them between turns. |
| `result` | Saves the final result; if stdin is open, closes it. With subagents still working in the background, opens the `wait_background_subagents` step (`BackgroundWait`): Claude Code stays alive until they end and each end starts a short turn of its own (more messages and more `result` lines). The step counts down and closes with the last one. |

When the process ends:

- If cancelled → `cancelled`.
- If there is no `result`, or `result.is_error`, or no `conversation_id`, or an `api_error` was left → `error` with that
  `api_error`, the result message, `errors`, or the last 2000 bytes of `stderr`, in that order (a plan limit becomes the
  quota card through `classify_error`).
- If the idle timeout expires (`TimeoutError`) → `error` "did not respond in N seconds".
- If the process fails to start (`OSError`, `ValueError`, `KeyError`) → `error` "could not execute".

On successful completion, the adapter:

1. Takes the final response (`response` or `result.result`) and strips internal notices (`split_notices`).
2. If the prompt was `/compact` and there was no text, sets "Conversation compacted".
3. Extracts `[[SEND_FILE:…]]` (`extract_send_files`) and returns the attachments.
4. Calculates usage (see §5.6).
5. If the turn is not `detached`, and the active conversation is still this one, updates the state: `conversation_id`,
   recent folder, `turns`, and `total_tokens`.
6. Adds the id to `runtime["unread_cids"]` (unread marker) and emits `done`.

#### 5.5 Conversations

- **Source of truth**: Claude Code's JSONL transcripts in `~/.claude/projects/*/<uuid>.jsonl` (or in
  `CLAUDE_CONFIG_DIR`). Loro **does not keep its own copy**.
- `_transcript_files()` / `_find_transcript(id)`: only names that are valid UUIDs count.
- `_read_transcript(path, with_subagents)`: converts the JSONL into `{id, title, workdir, updated_at, messages}`:
  - Ignores sidechain entries (`isSidechain`) and `isMeta`; treats `isCompactSummary` as "compacted" (marks the next
    user message with `compacted: true`).
  - Strips system wrappers (`<command-…>`, `<system-reminder>`, `<task-notification>`, `Caveat:`) with `_is_noise`.
  - Groups consecutive text fragments into a single assistant message (Claude writes one line per block).
  - Stores `steps` (thoughts and tools with `started_at`/`ended_at`) and `tokens`/`processed_tokens` per response.
  - Converts UTC timestamps to local time (`_local_minute`, C-15).
  - The title comes from `custom-title`, `ai-title`, or `summary`; if none, from `generate_smart_title` on the first prompt.
- `_hidden()` / `_hide(id)` / `delete_conversation`: "deleting" a Claude conversation only **hides it in Loro**
  (`claude-hidden.json` in the data directory). The transcript is untouched.
- `_recent_sessions(limit)`: sorts by file modification date and parses up to `limit` (200 if there is a query).
- `search_conversations` / `_search_snippet`: searches message text (latest first) and title.
- `conversation_workdir(id)` returns the transcript's `workdir`.
- `read_messages(…, limit)`: applies `strip_title_blocks` and `extract_send_files` to each assistant response.
- `read_session_patches(cfg, id)`: reconstructs file changes (`Edit`, `Write`, `MultiEdit`, `NotebookEdit`
  with `toolUseResult.structuredPatch`) as `fileChange` items and returns them as `CodexChanges`, for review and
  revert (`supports_diff_revert`).

#### 5.6 Token and context usage

- `new_tokens` = `input_tokens` + `cache_creation_input_tokens` + `output_tokens` (what was actually processed
  fresh).
- `processed_tokens` = the above + `cache_read_input_tokens`.
- `total_tokens` = `new_tokens`.
- `context_tokens` = tokens of the last request (`_context_tokens` over the `usage` of the last `assistant`); `context_window`
  = the largest `contextWindow` in `modelUsage`. This is used to calculate the conversation memory percentage.
- `cost_usd` is added only if the result includes `total_cost_usd`.

#### 5.7 Models

`list_models` returns `default` and, for each alias (`opus`, `sonnet`, `haiku`, `fable`), the alias and its variants
`alias@level` for `low`, `medium`, `high`, `xhigh`, `max`. `@level` is split in `_run` and turned into `--effort`.

#### 5.8 Subagents

- A Claude `Task`/`Agent` call opens a **subagent card**. `SubagentTracker` (`subagents.py`) tracks it:
  `start`, `action` (each subagent tool call), `usage` (tokens from its messages), `said` (its words, which do not go
  into the response), `finish` (with the report or `failed`), and `close(failed)` at the end of the turn (a cut-off turn leaves
  subagents marked as failed).
- `due()` returns changes waiting to be emitted (emission throttled by `EMIT_INTERVAL`).
- `<task-notification>` notices (`claude_notices.py`) report how a background subagent finished; its
  `result` and `summary` are used as the report. `notice_failed` decides if it failed based on its `status`.
- `claude_subagents.py`: `subagent_files(session_path)` locates the files for each subagent in the turn;
  `enrich(...)` completes the card with activity read from the file; `activity_of(session, task_id)` returns its
  recent actions (oldest first), used for a subagent's activity tab.
- Subagents in a saved conversation: `_read_transcript(..., with_subagents=True)` adds `subagents` to each
  response.

#### 5.9 Injecting messages while working (CAP-13)

`inject_message(runtime, text)` writes a user message as a JSON line to the active process's standard input
(`runtime["active_stdin"]`). Returns `False` if the process is not listening, has already closed stdin, or the write fails: in
that case the message waits in the executor's inbox. Only works when the turn was launched with `--input-format
stream-json` (safe mode or listening team).

#### 5.10 Asking for permission

In safe mode, `approvals.Approvals` (§10) keeps **one request on screen at a time**. `_answer_control` creates the
request; when the user replies, `reply(approved)` writes a `control_response` with `behavior: allow`
(with the original `updatedInput`) or `deny` (with the rejection message). `AskUserQuestion` cannot be displayed, so it is
denied with instructions to ask in the response.

#### 5.11 Claude Code errors and pitfalls

- Not forwarding an `api_retry` leaves the turn visibly stalled; that is why `retrying` is emitted.
- Transcript timestamps are in UTC and are converted with `_local_minute`.
- User messages that Claude inserts on its own (commands, notices, reminders) are filtered out; if their format changes, the
  history may show noise.
- `compact_conversation` is **not** executed from the API: `/compact` is sent as a message (the adapter launches a normal
  turn and Claude compacts it).
- Deleting a Claude conversation does not delete its transcript; it only hides it in Loro.
- A Claude turn with `read_only` loses Bash and editing, even if the mode is `auto`; the launch uses an allowlist
  of tools, not a denylist (ORC-05).

### 6. Codex engine

**Purpose.** Run Codex CLI in two modes: `codex exec --json` (no questions, approvals disabled) and
`codex app-server` (with permission prompts, safe mode). Keeps its own copy of each conversation in
`codex-sessions/<uuid>.json`, and also reads native Codex conversations through the app-server.

**Files.**

- `adapters/codex.py` (998 lines): `CodexAdapter` and helper functions.
- `adapters/codex_app.py` (123 lines): translates app-server notifications into the same events as `exec --json`
  and resolves approvals.
- `adapters/codex_changes.py` (243 lines): review and revert of file patches (see §6.6).
- `mcp_grants.py` (top level): MCP tool grants for turns (`McpGrants`).

#### 6.1 Locating the binary

`resolve_codex_bin(cfg)` follows the same pattern as Claude (configured or `LORO_CODEX_BIN`, otherwise `detect_codex_bin`
which searches PATH, `/opt/homebrew/bin`, `/usr/local/bin`, and `~/.local/bin`).

#### 6.2 Two ways to launch it

| Mode | When | Command |
|---|---|---|
| `exec` | Default (not safe mode, or plan mode, or task without owner) | `codex exec -c approval_policy="never" -c sandbox_mode="<sandbox>" [resume <id>] --json --skip-git-repo-check [--model=<slug>] [-c model_reasoning_effort="<level>"] [--image …] [MCP…] [<id>] -` |
| `app-server` | Safe mode (`asking`) | `codex app-server --listen stdio://`, with `thread/start` or `thread/resume` and `turn/start` over JSON-RPC |

- `sandbox` = `read-only` if safe or `plan` mode; otherwise the engine setting (`workspace-write`,
  `read-only`, or `danger-full-access`).
- The prompt is written to a temporary file (`exec`) or as text in `turn/start` (app-server), with the turn's images
  as `localImage`.
- `-c sandbox_workspace_write.network_access=true` is added if the executor has `local_ports` (C-76), to allow opening
  local ports.
- Loro's MCP tools are registered **only for that turn** with `-c mcp_servers.loro.*` (without touching
  `~/.codex`); `approval_policy="never"` requires `default_tools_approval_mode="approve"` so MCP calls are not
  rejected.
- `exec` cannot ask anything; that is why safe mode always uses the app-server.

#### 6.3 Translation of `exec --json`

`_exec_events` reads JSON lines and `_run` interprets them:

| Codex event | Action |
|---|---|
| `thread.started` | Saves `conversation_id` (UUID) and emits `init`. |
| `item.completed` with `agent_message` | Emits `delta` with the message (separated by a blank line from the previous one). |
| `item.started` / `item.updated` / `item.completed` | Plan (`todo_list`) → `checklist`. Reasoning (`reasoning`) → `status` with `state: "thinking"` (accumulates the summary). Command, file change, MCP tool, web search, subagent (`collab_tool_call`) → `status` with `state: "tool"`, `step_state` `RUNNING`/`DONE`/`FAILED`, and `output`/`exit_code` for commands. |
| `turn.completed` | Saves `usage`. |
| `error` / `turn.failed` | Saves the error message. |

The `step_index` of each event points into the turn's `steps[]`; each item is identified by `id`
(`step_indexes`), so updates replace the step instead of adding another.

When finished (`exec`):

- Cancelled → `cancelled`.
- Non-zero exit code, no `usage`, or no `conversation_id` → `error` with `error`, or the last 2000
  bytes of `stderr`, or "Codex ended without completing the turn (code)".
- Success → saves the session (see §6.5), updates state (unless `detached`), and emits `done`.

#### 6.4 Token usage

`codex_usage_totals(usage)`: Codex reports `input_tokens` **including** the cached portion; therefore
`new_tokens = input − cached + output` and `processed_tokens = input + output`. `total_tokens = new_tokens`.
If `exec` does not include context size, `_rollout_context` reads it from the last `token_count` entry in the Codex session
file (`~/.codex/sessions/*/*/*/rollout-*<id>.jsonl`), reading only the last 200 KB.

#### 6.5 Conversations and local copy

- **Local copy**: `codex-sessions/<uuid>.json` (atomic write with temp file and `replace`). Contains
  `id`, `workdir`, `title`, `updated_at`, `messages`, and if deleted in Loro, `hidden: true`.
- **Native conversations**: `_resolve_session` and `list_conversations` query `thread/read` and `thread/list` on the
  app-server (no fixed limit: paginates with `nextCursor` until `limit` visible ones). A native conversation (`external: true`)
  is read with `thread/turns/list` (`read_messages`), falling back to `thread/read` if the engine is old.
- If the conversation has a local copy and is not external, `read_messages` uses only the copy.
- `_thread_session` extracts title (`name` or first clean prompt), folder (`cwd`), and `updatedAt`.
- `delete_conversation`: writes `{id, hidden: true}` to the local copy. Does not delete the Codex thread.
- `conversation_workdir`: the conversation's folder (`workdir`).

#### 6.6 File changes (`codex_changes.py`)

- `read_rollout_patches(path)`: reads completed `FileChange` items and successful `patch_apply_end` events from the Codex
  session file, and converts them into `fileChange` items (by patch id, deduplicated). The caller
  (`read_session_patches`) only passes files under `~/.codex/sessions` or `archived_sessions`.
- `CodexChanges(workdir, turns)`: computes the before/after diff per file and allows **reverting** (`_reverse_update`
  applies the reverse diff; `_replace_file` writes safely). Used for the changes view of both Claude and Codex.
- `read_session_patches` (in `CodexAdapter`): tries the session file first; if none, reconstructs with
  `thread/turns/list`, and if the engine is old, with `thread/read`.

#### 6.7 Compacting and quotas

- `/compact` with a conversation: `_compact_thread` opens an app-server, resumes the thread (`thread/resume`), starts
  `thread/compact/start`, and waits for `turn/completed` (300 s maximum). Emits `init`, `delta` "Conversation compacted.", and
  `done` with no usage.
- `get_usage`: `account/rateLimits/read`; if it does not exist (older engines), reads `rate_limits` from the last 5
  session files (`_latest_rollout_quotas`). Windows are named with `window_label` (e.g. "5h").

#### 6.8 Codex pitfalls

- `exec` does not prompt: in safe mode the app-server **must** be used; changing that condition breaks approvals.
- Codex's `input_tokens` includes cached tokens: summing it as-is inflates usage.
- `CODEX_HOME` changes where it looks for session files (`~/.codex` by default).
- `delete_conversation` deletes nothing in Codex: it only hides it in Loro.
- In the app-server, an error with `willRetry` is ignored (it is an internal retry), so it does not appear as a failure.

### 7. OpenCode engine

**Purpose.** Run `opencode run --format json` and read its JSON events; list and read sessions with the `opencode` CLI
(`session list`, `export`, `db`, `api`).

**Files.** `adapters/opencode.py` (1088 lines): `OpenCodeAdapter` and helper functions, plus the OpenRouter quota query
(`_read_openrouter_key`, `_fetch_openrouter_usage`).

#### 7.1 Binary and versions

- `resolve_opencode_bin(cfg)`: configured or `LORO_OPENCODE_BIN`, otherwise `detect_opencode_bin` (PATH, `~/.opencode/bin`,
  `/opt/homebrew/bin`, `/usr/local/bin`, `~/.local/bin`).
- `run_flags(binary)`: reads once (and caches by binary modification date) the long options accepted by
  `opencode run --help`. Versions differ: v2 removed `--dir` and `--variant` (the model becomes
  `provider/model#variant`). If help cannot be read, uses `--dir` and `--variant`.
- `_run_capture` writes output to a temporary file (not a pipe), because a specific version truncates large
  output over a pipe (code comment: 1.19.6).

#### 7.2 Launch

```
opencode run --format json --thinking [--dir <project>] [--session <id>]
  [--model <model> [--variant <variant>] | --model <model#variant>]
  (--agent plan | --agent build --auto) [-f <attachment>]...
```

- The prompt is written to a temporary file passed on standard input (`stdin`).
- **Safe or plan** mode → `--agent plan` (read-only). **Auto** mode → `--agent build --auto`.
- Only `auto` and `plan` modes are accepted; `accept-edits` returns the error "OpenCode supports Auto and Plan modes".
- With Loro MCP, the `OPENCODE_CONFIG` variable points to a config that **merges** with the user's
  (only for that turn).
- `/compact` as a message with a conversation is handled by `compact_conversation` (`api POST
  /api/session/<id>/compact`), without launching a turn.

#### 7.3 Event translation

Each JSON line from `opencode run` has `type` and `part`:

| Event | Action |
|---|---|
| First `sessionID` without a conversation | `init` with session id and folder. |
| `text` (non-synthetic) | `delta`; separates with a blank line when `messageID` changes. |
| `reasoning` | `thought` step and `status` with `state: "thinking"`. |
| `tool_use` | `_tool_step` normalizes the name (`bash`/`shell` → `run_command`, `edit`/`write`/`patch`/`multiedit` → `edit_file`, `read` → `view_file`, `glob` → `find_files`, `grep` → `grep_search`, `webfetch` → `read_url`, `websearch` → `search_web`, `task` → `invoke_subagent`, `todowrite` → `update_checklist`). The same call id replaces its step. Emits `status` (and `checklist`, `subagent` according to `_activity_events`). |
| `step_finish` | Accumulates tokens: `input` + cache write → new; cache read separate; `output` + `reasoning` → output; `cost` if present. |
| `error` | Saves the message and breaks the loop. |

On finish: if there is an error, non-zero exit code, or no session → `error` (message, or last 2000 bytes of `stderr`).
If there is malformed JSON → `error` "incomplete response". If there is no text → `error` "no response". If all went well,
`done` with `usage` (`new_tokens` = new input + output; `processed_tokens` = the above + cache read;
`cost_usd` only if reported by the engine).

#### 7.4 Conversations

- **Source of truth**: OpenCode itself. Sessions are listed with `api GET /api/session` (version 2), or with
  `db "select … from session"`, or with `session list --format json` as a last resort. Archived and child
  sessions (`parent_id`) are excluded.
- `_session_info` looks up a session by id (SQL with escaped quotes; code comment warns not to remove the
  escaping). If the database does not respond, falls back to `session export`.
- `read_messages` always uses `session export` (full JSON, up to 90 s); `_export_messages` converts text parts,
  tools, and attachments.
- `search_native_conversations` searches part text with an SQL query on `part` (5 s), and if that fails,
  searches the title.
- `delete_conversation`: `session delete <id>` **deletes the session in OpenCode**, unlike Claude and Codex.
- `conversation_workdir`: the session's `directory`.
- `list_models`: `models --verbose`, falling back to `models`.

#### 7.5 Quota

`get_usage` reads the OpenRouter key from `~/.local/share/opencode/auth.json` (or `XDG_DATA_HOME`) or from the
`OPENROUTER_API_KEY` variable, and queries `https://openrouter.ai/api/v1/key` (6 s). **This is an external network call** that
sends the owner's key to OpenRouter; there are no other OpenCode quota queries. If there is no key, there is no quota.

#### 7.6 OpenCode pitfalls

- Deleting from Loro actually deletes the OpenCode session.
- Only two modes; any other produces an error before launching anything.
- CLI options change across versions: do not add flags without checking `run_flags`.
- An `error` inside the stream stops reading, but the process is still waited on until it exits or hits the idle timeout.

### 8. Antigravity (`agy`)

**Purpose.** Google's engine (`agy` CLI). It is the **default** engine and the registry fallback (§4.2). It reads its
conversations from the Antigravity CLI and desktop app folders.

**Files.**

- `adapters/agy.py` (1057 lines): `AgyAdapter`, usage decoding (protobuf), subagents, and turn loop.
- `agy_conversations.py`: desktop and CLI conversation listings, working folder, titles.
- `agy_transcripts.py`: transcript reading and search; `agy_question_items` converts questions.
- `agy_session_changes.py`: turn file changes reconstructed from `transcript_full.jsonl`, and revert.
- `engine_processes.agy_env()`: environment for `agy` (without PyInstaller variables).

#### 8.1 Data paths (not owned by Loro)

| Path | Content |
|---|---|
| `~/.gemini/antigravity-cli/conversations/<id>.pb` or `.db` | CLI conversations |
| `~/.gemini/antigravity-cli/brain/<id>/.system_generated/logs/transcript.jsonl` (and `transcript_full.jsonl`) | Transcript; the full version stores edits |
| `~/.gemini/antigravity-cli/conversation_summaries.db` | Summaries and parent-child subagent relationships |
| `~/.gemini/antigravity-cli/conversations/<id>.db` | Tokens per conversation (`_decode_gen_metadata_usage`) |
| `~/.gemini/antigravity/conversation_summaries.db`, `~/.gemini/antigravity/brain/…` | Desktop app |

#### 8.2 Launch

```
agy -p "<instructions + context + prompt + attachments>" --output-format stream-json --model <model>
    --print-timeout <7 days>s
    [--input-format stream-json]            (safe mode)
    [--dangerously-skip-permissions]        (if not safe mode and permission is not "ask")
    [--mode auto|plan|accept-edits] [--effort <level>] [--sandbox] [--conversation <id>]
```

- `--print-timeout` is intentionally set very far out: the real limit is **inactivity** (`timeout_seconds + 15`).
- `--effort` is omitted if the model carries the effort in its id (`…-low`) or is `orchestrator`
  (`model_accepts_effort`), because `agy` rejects the combination.
- If the conversation does not exist in the CLI but does exist in the desktop app, Loro **does not resume it**: it prepends to the
  first request a summary of the last 8 messages ("Previous context from the conversation in Antigravity
  Desktop") and starts a new conversation.
- stderr goes to a temporary file, not a pipe, so a chatty `agy` cannot block the process.
- A launch error (missing binary or prompt too long for `argv`, ORC-12) → `error` "Could not
  start agy".

#### 8.3 Output translation

JSON lines with an `event` field:

| `event` | Action |
|---|---|
| `init` | `init` with `conversation_id` (and model and folder). |
| `permission_request` | Marks the pending permission and emits `permission_request` with nonce. |
| `step_update` | By `step_type`: `agent_response` with `text_delta` → `delta`. Other steps → `status` (with `step_state`, `tool_name`, `detail`, `output` up to 8000 characters, `command`, `paths`, `exit_code`). Also: `update_steps` → `checklist`; `ask_question` → `question`; `invoke_subagent` → `subagent` (id `step:<index>`); `write_file` of an `.md` inside `.gemini` → `artifact`. The types `user_input`, `system_message`, `ephemeral_message`, `checkpoint`, `planner_response` are not shown. |
| `result` | End of turn: saves model, mode, effort, and folder (unless `detached`), the conversation, the proposed title (`custom_titles`, falling back to the first prompt), usage (difference of the database before and after, `_decode_…`), and emits `done` with updated subagents. If the result is `ERROR` with no text, or with text but its error is a plan limit or an expired login (`classify_error`) → `error`. |

If the process ends without `result`: non-zero exit code → `error` with stderr; zero exit code → `done` with accumulated
text. If inactivity exceeds the limit → the process tree is terminated and `error` "Timed out (N s)".

While the turn runs, every 1.4 s subagents are polled in `conversation_summaries.db` (`_read_agy_subagents`,
`_sync_subagents`); if they change, `subagent` and a `status` with `state: "subagents"` are emitted, and that counts as
activity (no idle timeout).

#### 8.4 Usage, context, and quota

- `read_agy_conversation_usage(id)` sums tokens from the conversation and its children (BFS over
  `conversation_summaries.db`), reading `conversations/<id>.db`. One reading is taken before and another after the turn,
  and `d_in`, `d_out`, `d_cache` are the difference.
- `new_tokens` = `d_in + d_out`; `processed_tokens` = `new + d_cache`.
- `read_agy_context_tokens(id)` reads the context size carried by the conversation (`context_tokens`).
- Quota: `agy usage` (tab-separated lines: group, window, % remaining, reset date).
- `list_models`: `agy models` (id and name separated by tab or space).

#### 8.5 Questions, permissions, and approvals

- Safe mode (or `permission == "ask"`): `--input-format stream-json` and stdin open; approvals go through
  the phone (`permission_request`). `pending_permission_id` **pauses the inactivity clock**: the user may
  take time to respond.
- Without safe mode: `--dangerously-skip-permissions`. Execution does not prompt for anything.
- `ask_question`: the question is shown as a card; the user's answer is their next message (CAP-10).

#### 8.6 Conversations, listing, and revert

- `list_recent_conversations(cfg, limit)`: combines CLI conversations (`.pb`/`.db` files or `brain` folders) and
  `conversation_summaries.db`; ignores known internal prompts (backend inference, summary
  transcripts…).
- `read_conversation_messages(id, registry, limit)`: reads `transcript.jsonl` (or the full version); strips wrappers
  (`_clean_user_transcript_content`), extracts user attachments and `[[SEND_FILE:…]]`, and separates questions.
- `search_conversations_content`: searches transcripts.
- `get_session_changes(id, workdir)`: reconstructs per-file `edit_file`/`write_file` operations from
  `transcript_full.jsonl` (`Target`/`Replacement`, `CodeEdit` fields…) and generates the diff. Works without Git.
- `revert_session_file_changes(id, path)`: reverts edits to a file by undoing its operations; if there are no
  changes, returns "No changes found in this session to revert".
- `compact_conversation`: `agy conversations compact --yes [id]`. `delete_conversation`: `agy conversations clean
  --yes <id>` (using the basename of the id, so it cannot escape the folder).

#### 8.7 Antigravity pitfalls

- Loro does not resume desktop-only conversations: it copies them as context and starts a new one.
- `--effort` with `…-low` models or `orchestrator` breaks the turn; this is already handled, do not remove it.
- The inactivity clock pauses during a pending permission, but **not** during subagent polling: if
  subagents change, they count as activity.
- Token counts depend on reading Antigravity's databases before and after the turn: if the process
  writes late, the difference may come out zero and usage is not shown.
### 9. Generic connectors: CLI and ACP

#### 9.1 `adapters/cli.py` — "one command per message"

**Purpose.** Base class for a connector that runs one command per message and displays what it prints. It is the simplest
way to add an agent.

**How to use.** Subclass with `manifest` (an `EngineManifest`), implement `command(binary, prompt, model, mode)` which
returns the argument list (never a shell line), and expose the class as `ADAPTER` in
`<data>/connectors/<file>.py`.

**Flow (`stream_prompt`).**

1. Resolves the binary (`binary(cfg)`: configured or `default_bin` in PATH). If missing, `error`.
2. Under the execution lock: computes the folder (`workdir`, state, or `default_workdir`), sets the state to running, and
   launches the process with `project_secrets.environment(folder)`, stdin closed (`DEVNULL`), and stdout and stderr merged.
3. Reads output in 4096-byte chunks and emits `delta` for each chunk. The limit is on **silence**
   (`timeout_seconds`, 900 by default).
4. At the end: if cancelled → `cancelled` with the response; non-zero exit code → `error` "finished with code N";
   otherwise → `done` with `conversation_id: ""`.
5. Timeout → `error` "exceeded the time limit"; fails to start → `error`; always terminates the process tree.

**Capabilities.** By default `supports_conversations=False` and `supports_models=False`: it does not store conversations,
nor list models or quotas. All queries (`list_conversations`, `read_messages`…) return empty;
`compact_conversation` and `delete_conversation` raise an error.

**Pitfall.** Since there is no conversation, each message is independent: context does not survive between turns unless
the connector stores it on its own.

#### 9.2 `adapters/acp.py` — Agent Client Protocol

**Purpose.** Connect any agent that speaks ACP (JSON-RPC, one line per message, protocol version 1). The example
classes are in `docs/conectores/` (`acp_antigravity.py`, `acp_opencode.py`, `ejemplo_acp.py`).

**Pieces.**

- `AcpAgentAdapter(CliAgentAdapter)`: subclass with `command(binary, "", model, mode)` that returns the command to
  start the agent in ACP mode (e.g. `[binary, "--acp"]`). `extra_environment(ask)` allows adding variables that
  tell the agent to ask.
- `_Permissions`: translates the owner's decision (`approved`) into the agent's option: first `allow_once`
  (or `reject_once`), and only then the "always" options, so nothing is granted forever by accident.
- `acp_sessions.SessionStore` (`<data>/acp_sessions/<engine>/`): stores its own copy of each conversation
  (`id`, `session`, `workdir`, `title`, `messages`), with a 32-hex id (`fullmatch`). Since ACP has no standard way to
  read history, Loro stores its own. `recap()` summarizes the history (12,000-character limit) to pass it to the
  agent when it cannot resume.

**Flow of a turn (`stream_prompt`).** JSON-RPC messages over the agent's standard input:

1. `initialize` (id 0), with `protocolVersion: 1`. If the agent's version does not match → `error`.
2. If there is a saved session and the agent advertises `resume` or `loadSession`, requests `session/resume` or `session/load`
   (id 1). If it fails, requests `session/new` and sends the summarized history.
3. `session/prompt` (id 2) with the text (instructions + history + prompt + attachments).
4. During the turn: `session/update` with `agent_message_chunk` → `delta`; `tool_call`/`tool_call_update` → `status`
   (with `_TOOL_NAMES`: `read` → `view_file`, `edit` → `replace_file_content`, `execute` → `run_command`, `search` →
   `grep_search`, `fetch` → `read_url_content`); `plan` → `checklist`.
5. `session/request_permission` → `permission_request` (if the mode is `plan` it is denied; if it does not need to ask it is
   granted). An unknown method from the agent is answered with "Method not found".
6. Response to `session/prompt`: the exchange is saved (`remember`), and `done` (or `cancelled` if the engine reports
   `stopReason: cancelled`). If the agent wrote nothing, it outputs "The agent finished without writing a response".

**Folder.** The conversation stays in the folder where it started (`keeps_workdir=True`).

**Capabilities.** `supports_models=False`, `keeps_workdir=True`, `supports_interactive_permissions=True`. Access to
Loro's files, terminal, or MCP servers is not offered (`mcpServers: []`).

**Pitfalls.**

- ACP does not forward updates the agent emits while **replaying** history: `prompting` is only
  enabled when sending the prompt.
- A `session/resume` error (id 1) is not fatal: it is replaced by `session/new`.
- `ask` is computed from safe mode **or** the setting `permission != auto`.

#### 9.3 Connectors: how they are loaded

See §15.

### 10. Approvals and permissions

**File.** `adapters/approvals.py` (84 lines): class `Approvals`, used by Claude, Codex (app-server), Antigravity
(in safe mode), and ACP when applicable.

**Core rule: one request on screen at a time.** An agent may ask for several permissions in a row; `Approvals`
keeps them in a queue (`deque`). Only the first one is shown (`pending_permission_id` in the turn state). The
others wait until the previous one is answered.

**Pieces.**

- `ask(request_id, tool, detail, title, reply, extra)`: enqueues the request with its data (`detail` up to 300
  characters; `extra` adds `full`, `reason`, `paths`, `can_explain`). Returns the event only if it can show it right away.
- `next()`: pops the next one, assigns it a random **nonce** (`request_nonce`), and emits `permission_request`.
- `cancel(request_id)`: the engine no longer needs the answer; removes the request from the queue.
- `lines(stream, silence)`: reads the engine's lines and, at the same time, waits for the `answered` event. When the user
  responds, it shows the next one. **Silence only counts while the engine is working**: while a permission is
  pending there is no timeout.

**User response.** Arrives via `WS` (`{"type": "permission_response", request_id, approved}`) or via
`POST /chat/permission` (`approved`, `request_id`, `explanation`). Both call
`send_permission_decision(runtimes, approved, request_id, explanation, code)` (`server_shared.py`):

1. If `request_id` starts with `loro-`, it is a card from a Loro tool (`answer_tool_permission`), not from the engine.
2. Otherwise, it finds the runtime whose `pending_permission_id` matches, writes the reply in the engine's format
   (`permission_reply`), clears the pending entry, and leaves `permission_resolution` so all clients know it was
   resolved (`permission_resolved`, with `code` if the response was automatic, e.g. `unanswered`).

**Permissions and modes.** With safe mode (`safe_mode`), the engine asks before acting (each adapter does it through its
own path: Claude via `control_request`, Codex via the app-server, Antigravity via `permission_request`, ACP via
`session/request_permission`). Without safe mode, each engine applies its own permission mode (§5.3, §8.2). The `plan`
mode is read-only on engines that declare `read_only_mode`.

**Abandonment.** A `permission_request` unanswered for `ABANDONED_PERMISSION_SECONDS` (180 s) cancels the turn
when no one is watching it (`LiveRun.abandon_if_stuck`), and saves the notice in the abandoned inbox. An orchestration
executor skips this cancellation: its request is denied automatically by the orchestrator.

**Pitfalls.**

- `permission_request` is emitted once per request, not on reconnect: a returning client retrieves it from
  `/status` (`pending_kind`) or from `/runs/current/events`.
- Approving by voice requires an explicit word (project rule).

### 11. Quotas and limits

**Files.** `adapters/usage.py` (utilities), `quota_errors.py` (error classification), `quota_notices.py`
(C-59 notices), `usage_service.py` (failure and notice recording), and each adapter's `get_usage`.

#### 11.1 Shape of a quota

All quotas use the same schema (`usage.quota_item`):

```json
{"group": "Claude", "window": "5h", "remaining_percent": 42, "reset_at": "2026-12-14T18:00:00+00:00", "model_scope": ""}
```

- `window_label(minutes)` formats the window legibly (`5h`, `Weekly`, `30d`…).
- `expire_elapsed_windows(quotas)`: if a window has already passed its `reset_at`, it resets to 100% available.
- `read_json` / `write_json`: atomic read and write to save the latest values reported by the engine.

| Engine | Quota source | Storage |
|---|---|---|
| Claude | `rate_limit_event` event during a turn (`unifiedWindows`: `five_hour`, `seven_day`, `seven_day_opus`, `seven_day_sonnet`) | `claude-rate-limits.json` (Opus and Sonnet windows only limit their family: `model_scope`) |
| Codex | RPC `account/rateLimits/read`; if absent, `rate_limits` from the last 5 session files | none (read on demand) |
| Antigravity | `agy usage` | none |
| OpenCode | OpenRouter (`/api/v1/key`) if a key is set | none |
| CLI and ACP connectors | none (`get_usage` empty) | — |

`GET /usage` returns the quotas for one engine; `GET /usage/all` returns those of all installed engines, to display them
side by side. The project guide mentions a 60 s server cache for this query; I did not find it in
`routes/engines.py`, so I do not treat it as verified.

#### 11.2 Classifying a failure (`quota_errors.py`)

`classify_error(message, quota_snapshot, engine, model)` returns `ErrorKind = "quota" | "auth" | "other" | "unknown"`:

1. **First the error text** (regular expressions for each CLI: limits, quotas, expired session…).
2. If the text says nothing specific, the **quota snapshot**: if the window applying to the model has 0% remaining,
   it is a quota error. `remaining_quota_percent(…)` picks the tightest window that applies to that model; single-family
   windows (`opus`) only count when that family is used (`_in_scope`).
3. `effective_quota_percent` and `limiting_quota` are what the orchestrator uses to sort and filter executors;
   `exhausted_reset` says when it will become available again (C-59).

`had_side_effects(tool_events)` tells whether the turn ran commands or edited files before failing: this decides
whether a relay can be safely retried.

#### 11.3 Recording a failure (`UsageService.describe_failure`)

Every turn `error` passes through `_failed` (turn_pipeline) → `describe_failure`:

- Classifies the error. If it is `quota` or `auth`, it logs it in metrics (`rechazo_cuota` / `sesion_caducada`) and blocks
  the engine (or only the model family, in the case of quota) for **30 min** (quota) or **15 min** (session).
- If it is `quota`, `_tell_owner` publishes an "out of quota" notice (`QuotaNotices`) to all connected clients
  (`owner_notice` over the WebSocket) and keeps it for 30 minutes, so a client that was away sees it in `/status`.
- Returns `{error_kind, had_effects}`, which is added to the `error` event.

`reset_from_text(message)` parses from the error itself when the quota returns, if the engine says so, in ISO 8601.

**Queue.** A queued message for a project without quota waits and **is re-sent automatically** when quota returns (MOT-04).

#### 11.4 Token usage per turn

`usage_service.record_turn_usage(engine, model, usage)` adds the usage to the engine and model counter. The figures that
arrive in `done.usage` are those described in §5.6 (Claude), §6.4 (Codex), §7.3 (OpenCode), and §8.4 (Antigravity).

#### 11.5 Quota pitfalls

- Claude only reports its limits **inside a turn**; between turns the last saved values are served.
- A quota failure for one model family does not block the others (Antigravity: Gemini vs. Claude/GPT).
- OpenCode's quota query sends the key to OpenRouter: it is the only outbound network call for quotas.
- `classify_error` prefers the text: if the text says "session expired", it is not treated as quota even if the window is empty.

### 12. Engines: catalog, manifests, installation, processes, and projects

#### 12.1 `engine_setup.py` — catalog and checks

- `CATALOG`: per engine (`agy`, `codex`, `claude`, `opencode`, and the generic one for connectors) describes what it is,
  how to install it (`install.command`, `url`, `explain`), and how to log in (`login.command`), with Spanish and English texts.
  Used by the settings page (`/api/setup/engines`) and the welcome wizard; `engines-ui.js` renders the
  pages from this data.
- `resolve_engine_bin(id, cfg)` / `detect_engine_bin(id)`: finds the binary (configured, or in the usual paths).
- `engine_status(id, cfg)`: `{installed, path, version, logged_in, account}`. Login state is checked with
  `claude auth status` (JSON: `loggedIn`, `authMethod`), `codex login status`, `opencode auth list`, or `agy usage`;
  the result is cached for 120 s (`login_cache`).
- `test_engine(id, cfg)`: sends a **minimal read-only prompt** in an empty temporary directory (Claude in
  `--permission-mode plan`, Codex in `sandbox_mode="read-only"`, OpenCode in `--agent plan`), and measures the time.
  Connectors are not tested here ("Connectors are tested from the chat").
- `describe_engines(…)`: list for the engines screen.

Route: `POST /api/setup/engines/{id}/detect` and `POST /api/setup/engines/{id}/test`; `GET /api/setup/engines`.

#### 12.2 `engine_manifests.py`

See §4.3.

#### 12.3 `engine_processes.py` — subprocesses

| Function | What it does |
|---|---|
| `subprocess_kwargs()` | On Windows, no console window; on other systems, nothing. |
| `process_group_kwargs()` | On POSIX, `start_new_session=True` (the process and its children form their own group); on Windows, new group without window. |
| `read_run_lines(stream, silence)` | Lines from an engine **until it exits**; stops only if `silence` seconds pass with no output. |
| `read_limited(stream, limit, tail)` | Reads at most `limit` bytes (the tail if `tail`). |
| `terminate_process_tree(proc, grace=3 s)` | `SIGTERM` to the **group** (not just the leader), waits 3 s, then `SIGKILL` (ORC-15). On Windows, `terminate`/`kill`. |
| `option_value(v)` | A value starting with `-` is treated as an option and rejected. |
| `agy_env()` | Environment for `agy`: without PyInstaller variables; default `HOME`; `SSH_CONNECTION=1` on POSIX. |
| `get_docker_containers()` | Lists containers (used by the diagnostics section). |

**Pitfall.** An engine tied to the client connection gets cut off when the phone locks. That is why processes belong to
the server (`LiveRun`), not the connection (§17).

#### 12.4 `engine_projects.py` — projects

`discover_projects(state, cfg)` searches for project folders: those in the server's `projects_dirs`, the default
folder, and the projects open in **Antigravity** from its workspace database
(the IDE's `state.vscdb`, `_ide_vscdb_candidates`). Skips system names (`Library`, `Applications`, `Movies`…).
It is the "projects" list on the home screen.

#### 12.5 `engine_messages.py` — engine texts

See §13.

### 13. Engine texts: titles, file sending, and cleanup

**File.** `engine_messages.py` (234 lines). Used when reading transcripts and at the end of each turn.

| Function | What it does |
|---|---|
| `generate_smart_title(prompt, max_words=4)` | Short title from the first prompt: strips leading filler (`_FILLER_PREFIX_RE`) and trailing stopwords (`_TRAILING_STOPWORDS`), maximum 80 characters (`TITLE_MAX_CHARS`). |
| `_clean_user_transcript_content(raw)` | Cleans user text from a transcript: removes the instruction wrapper (`WRAPPER_STARTS`, in Spanish and English) and the knowledge context. |
| `extract_send_files(text, registry)` | Extracts `[[SEND_FILE:/path]]` lines **outside code blocks** from the response and, if the file exists and the registry allows it, adds it to `attachments` with its download link. Returns the text without those lines. |
| `strip_title_blocks(text)` | Removes the `[[LORO:title …]]` block from an old response when re-reading it (the name was already applied). |
| `strip_proposal_blocks(text)` | Removes memory and skill proposals (`[[LORO:memory …]]`, `[[LORO:skill …]]`) at the end, which are read separately when the turn finishes. |
| `_is_own_upload(path)` | Only files that Loro stored as uploads (upload prefix in the temp folder) are offered for download. |
| `_extract_user_attachments` / `with_user_attachments` | Converts the "Files attached on the server…" note of a user message into attachments (thumbnails in clients). |

**Security pitfall.** `[[SEND_FILE:…]]` is a command from the agent: the server only sends files that the agent itself
requested on its own line and not inside a code block; nothing is sent from a mention in prose.

### 14. Capability probe

**File.** `capability_probe.py` (175 lines). Rule **C-55**: a capability no one has confirmed is tested **before**
the first task that needs it, instead of blocking it.

- Only a "No" blocks. If the capability is neither "Yes" nor "No", Loro asks the executor for a **minimal probe**: in an
  empty temporary folder, with no memories or skills, one turn and a one-word answer, changing nothing.
- `probe_command(capability, workdir)` and `probe_prompt(…)` provide the command; `build_commands(workdir)` detects from
  the project files which build tools to test (`package.json` → `node --version && npm --version`,
  `composer.json` → `php --version`…).
- `passed(answer)`: only a reply with a clear "OK" and no "FAIL" counts as passed.
- If it passes, the task continues and Loro **proposes** to the owner to mark the capability as "Yes" (orchestrator
  suggestions channel, `/orchestrator/suggestions`). It never changes on its own.
- It repeats at most once a day until the owner accepts, and again if the engine, model, or mode changes.
- `OWNER_ONLY = ("install_and_deploy", "publish_changes")`: installing and publishing are **never** probed; only the
  owner confirms them.
- `ProbeStore` saves the results in `capability_probes.json` (one per executor, project, and capability).

### 15. Loadable connectors

**File.** `plugins.py` (76 lines). A connector is a Python file in `<data>/connectors/*.py`.

**Loading (`load(data_dir)`).**

1. If the folder does not exist or **is writable by another user**, nothing is loaded (`_writable_by_others`, SVR-16).
2. For each `*.py` that does not start with `_` and that no one else can write (nor is a symlink elsewhere):
   - it is imported with `importlib` under the name `loro_connector_<name>`;
   - `module.ADAPTER()` is instantiated; its `engine_id` must match `^[a-z][a-z0-9_-]{1,30}$` and not be built-in;
   - its `manifest` must have the same id and non-empty `permissions`; it is registered with `engine_manifests.register`;
   - it is stored in `_loaded` and assigned `data_dir`.
3. Any failure **only discards that connector** (a warning is logged); the server keeps running.

`legacy_imports.install()` allows connectors written before the rename to import the package under its old name.
`loaded()` returns the connectors; `reset()` removes them all.

**How to add a new agent (summary).**

- Copy `docs/conectores/ejemplo_eco.py` (CLI) or `ejemplo_acp.py` (ACP) to `<data>/connectors/`.
- Define `manifest = EngineManifest(id=…, name=…, default_bin=…, permissions=(…))` and `ADAPTER = MyConnector`.
- Restart the server. It appears in the engine list and in the chat selector.
- A connector is **not** tested from the engines screen (only from the chat).

**Pitfall.** A connector runs with the owner's permissions. That is why write permissions are required for the user only.

### 16. Commands

**File.** `commands.py` (239 lines). There are three families of "slashes" (`/`):

1. **Engine commands** (`ENGINE_SLASH_COMMANDS`): the ones provided by each CLI and sent as a message.

| Engine | Commands |
|---|---|
| Antigravity | `/plan`, `/compact`, `/grill-me`, `/boost`, `/learn`, `/goal`, `/teamwork`, `/browser` |
| Claude Code | `/compact`, `/context`, `/cost`, `/mcp`, `/review`, `/security-review`, `/init` |
| OpenCode | `/compact` |
| Codex | `/compact` |

2. **Loro commands** (`GENERIC_SLASH_COMMANDS`), without spending a turn:
   - `/estado` (Git branch and changes, in `execute_local_command`);
   - `/tests`, `/lint`, `/run` (run the project actions: `.loro.json`, `package.json`, or the saved terminal ones;
     unconfirmed ones are not run);
   - `/ayuda` (list of engine commands);
   - `/diffs` and `/prompts` (only open a screen: `kind: "ui"`).
3. **Saved prompts** (`prompt_store`): `/<slug>` generated from the title (`_prompt_command`, without colliding with the previous ones).

**Routes.** `GET /commands?engine=&project=` (list), `POST /commands/run` (runs a local command; with `/tests`,
`/lint`, or `/run` from a device requires the remote terminal enabled on the computer, REV-045), `POST /commands/cancel`
(kills the shell and whatever it started).

**How an engine command reaches the turn.** `is_engine_command(engine, prompt)` checks the first word. In
`turn_knowledge.prepare`, an engine command **does not receive Loro's context** (`ctx.system_wrapper = ""`): it only
works if nothing precedes it. `/compact` with a conversation forgets the knowledge summary
(`knowledge.forget`), so that it is sent again on the next turn.

**Local execution (`execute_local_command`).** Maximum time 600 s and 8000 characters of output (the tail, where the
failure usually is). A new or changed `.loro.json` command **is not executed** the first time: it is shown to the owner
and they are asked to repeat it (`trust`, SVR-20). Actions marked for confirmation do not run without confirmation.
`spoken.check_summary` generates a sentence for voice (how many tests passed and where it failed).

**Pitfalls.**

- An engine command with text in front is treated as normal text and the engine reads it as prose.
- `/tests` and `/lint` run **project commands**: an agent can edit `.loro.json` or `package.json`; that is why
  a new command is confirmed beforehand.

### 17. The turn pipeline

This section follows the turn from `POST /chat/stream` or `WS chat` to `done`.

#### 17.1 Reserving and launching: `RunService` and `RunSlots`

1. **Reservation (`RunService.reserve_slot`).** Decides where the turn runs:
   - If there is a conversation, checks if it already has a turn (`slots.of_conversation`) or a **working copy**
     (`copies.of_conversation`).
   - With `sandbox_turns` enabled and a new conversation (or one that cannot change folders), the turn goes to a **copy**
     (`turn_copies.new_copy`, a `git worktree`); if the project is busy, too (CONV-06).
   - `slots.reserve(folder, …)`: **one turn per folder** (except shared folders, `shared_folders`). If the folder
     is busy and the engine can run read-only (`read_only_mode`), the turn enters **plan mode** (C-32), as
     `read_only`.
   - If there is no slot, it returns `None` and the client receives `busy` (and `refusal_of` explains why, or that it can continue in
     a copy).
2. **Launch (`RunService.launch`).** Creates a `LiveRun` with `_slot_events(slot, events)` as the event source.
   - `_slot_events` sets the `RunSlot` as `CURRENT_SLOT` (contextvar), publishes activity, hides project
     secrets (`project_secrets.hide`, even when a secret arrives split across two chunks), flags responses
     with sensitive-output risk (`output_guard`), saves new documents (`turn_documents`), sends the notification webhook,
     and, at the end, **releases the slot** and notifies the queue (`prompt_queue.turn_ended`).
3. **`LiveRun`** (`live_run.py`) runs the generator in **its own task**. Clients are listeners that
   attach with `follow(after_seq)`. If the client disconnects, the turn continues. Keeps up to `MAX_RUN_EVENTS = 4000`
   events (compacts contiguous `delta` events). A watchdog (every 15 s) cancels turns with no listeners stuck on a
   permission for more than 180 s.

```mermaid
flowchart LR
    C[Client] -->|POST /chat/stream or WS chat| R[routes/streams.py and sockets.py]
    R --> RS[RunService.reserve_slot]
    RS -->|slot| L[RunService.launch → LiveRun]
    L --> SE[_slot_events]
    SE --> TP[TurnPipeline.stream_turn_events]
    TP --> AD[adapter.stream_prompt]
    AD --> M[(Engine)]
    AD -->|events| TP -->|stamped events| SE -->|listeners| C
    SE -->|end| RL[slots.release + queue + board]
```

#### 17.2 `TurnPipeline.stream_turn_events` (`turn_pipeline.py`)

For each event produced by the adapter, it goes through these stages (`Turn` carries the state: `turn_id`, `sequence`,
accumulated response, tools used):

1. **Preparation.**
   - Resolves attachments (`resolve_attached_files`: only those from the uploads folder) and the
     "Files attached on the server…" line.
   - Reads the turn's session state (`SessionView`). If the turn is read-only, forces `mode = plan`.
   - If the conversation's folder cannot change and sandbox is active, returns `sandbox_fixed` (can
     continue in a new conversation in a copy).
   - `knowledge.prepare` (§17.5): opens the MCP grant and adds the knowledge context to the instructions.
   - Opens the **turn journal** (`RunJournal.start`, with `TrackedRun`).
2. **Execution.** `turn_changes.watched(adapter.stream_prompt(...), data_dir, workdir)` wraps the generator
   to add file tracking (§17.3).
3. **For each event** (`_observe`, `_started`, `_failed`, `_finished`):
   - `_observe`: logs the event in the in-memory activity journal (`TurnActivity`), in the persistent journal
     (`tracked.observe`), accumulates text (`delta`) and tools (`status` with `state: tool`).
   - `init` → `_started`: sets the `conversation_id` on the MCP grant and notifies the queue (`conversation_started`).
   - `error` → `_failed`: adds `error_kind` and `had_effects` (`UsageService.describe_failure`).
   - `done` → `_finished`:
     - `usage.record_turn_usage`;
     - `_conversation_finished`: extracts the **title** proposed by the agent (`take_title`); `_settle_session` saves in
       a single write the model and effort of the conversation (`conversation_choices`), the context options
       chosen for a new conversation, and the title; `knowledge.collect` (memory or
       skill proposals, left for the owner); saves the response journal (`TurnHistory`); computes the long-conversation
       hint (`context_hints`) and the context meter (`context_hints.measure`); and, if applicable, the
       suggestion to turn the conversation into a task (`task_hints`, never automatic);
     - with a copy: `turn_copies.with_draft` (what needs to be applied or discarded);
     - with read-only: `read_only_outcome` (if the agent asks for changes, options for what to do are offered).
   - `_start_notices`: upon receiving `init`, emits "read-only" or "working in a copy" notices (and links the copy
     to the newly named conversation).
4. **End.** Releases the unused copy (`drop_unused`), closes the MCP grant (`knowledge.close`), and closes the journal.

**Every event carries** `turn_id` and `sequence` (`Turn.stamped`).

#### 17.3 Turn file changes (`turn_changes.py`)

- **Problem.** Engines only report the files they touch with their editing tools. A shell command or script writes
  into the project without anyone announcing it.
- **Solution.** `snapshot(root)` computes a Git tree of the project **without touching the real index** (temporary index
  copied from the real one). It is compared before and after the turn (`changed`).
- `watched(events, data_dir, workdir, conversation_id, also)`: while the turn is working, when a command or
  subagent finishes (and again before the end), it emits a `status` step naming the files changed without an
  editing tool. It checks at most every 2 s (`LIVE_LOOK_SECONDS`).
- Stored per conversation in `turn_changes/<conversation>.json` (maximum 60 turns, `MAX_TURNS`). `checkpoints`,
  `restore(index)`, and `review` let you see what each turn changed and **restore the project** to how it was before
  a turn (which also undoes subsequent ones).
- Content-based approvals: `content_key(path)` (the approved content; if it changes again, it asks again).

#### 17.4 Working copies (`conversation_copies.py`, `turn_copies.py`)

- A **copy** is a `git worktree` of the project folder. It is created when the project is already busy or when
  sandbox is active. The conversation stays in its copy across all its turns (Claude, Codex, and OpenCode tie the
  conversation to its folder). What it changes **does not reach the project until the owner applies it** (`copy_changes =
  "approve"`), or stays on a Git branch for review (`"branch"`).
- `CopyStore` keeps `copies.json` and folders under `copies/`. Operations: `create`, `of_conversation`, `project_of`
  (a project's folder, even if given a copy), `draft` (what is shown to apply), `refresh` (brings the
  copy up to date with the project), `to_branch`, `apply`, `discard`, `drop` (anything no one applied is saved as a patch,
  never lost).
- `.worktreeinclude` and `copy.shared` bring ignored files that are needed into the copy (`included_lines`).
- Without Git there are no copies: `new_copy` returns `None`.

#### 17.5 Loro knowledge (`turn_knowledge.py`, `knowledge_context.py`)

`TurnKnowledge.prepare(...)`:

1. **Context options** (`context_options.py`): four layers, from most general to most specific: the global defaults
   (`config.context_defaults`), the profile's, the conversation's (`conversation_choices`), and the
   next new conversation's (`next_context`). Each layer is a partial dictionary; the last one that defines a key wins.
   Fields: `knowledge` (`all`, `memories`, `titles`, `none`), `tools` (`all`, `read`, `none`), `title`, `proposals`,
   `progress`.
2. **MCP grant** (`McpGrants.open`) only for `claude`, `codex`, and `opencode` (`MCP_ENGINES`), if the engine has
   `knowledge_mcp` enabled and `tools != none`. Antigravity does not use MCP: it receives context as text.
   - `mode_permissions(mode, safe_mode)`: plan mode is read-only; publishing (push, deploy) only in auto mode
     outside safe mode; `asks_first` if the mode is `accept-edits` or safe mode is on.
   - With `tools = read`, writing tools (`WRITING_TOOLS`) are removed.
   - The grant has a random token in a mode-0600 file inside the data folder, and expires in 6 h
     (`GRANT_TTL_SECONDS`) as a safety net.
3. **Context text**: `knowledge.context_for_turn` adds the applicable memories and skills (with
   `[[LORO:…]]`), the conversation's **owner notes** if they asked to send them (`notes_block`), the request for
   progress notices (`progress_request`), and, on a new conversation, the request for a **title** (`title_request`:
   a name of up to 8 words in a hidden block).
4. **Engine commands**: do not receive any of this (§16).

At the end (`collect`): the response is separated from the `[[LORO:title…]]`, `[[LORO:memory…]]`, and
`[[LORO:skill…]]` blocks (`extract_title`, `strip_proposal_blocks`); proposals remain pending for the owner (they are not
saved automatically).

#### 17.6 Other pipeline modules

| Module | What it does in the turn |
|---|---|
| `subagents.py` | A single contract for subagents across all engines (`id`, `role`, `type_name`, `done`, `detail`, `step_count`, `activity`…). `SubagentTracker` emits `subagent` events at most every 0.5 s (`EMIT_INTERVAL`). |
| `tool_labels.py` | Groups each engine's tool names under common labels (e.g. `run_command`, `bash`, `PowerShell` → "Running"), in the server's language. `with_tool_label` adds the label to every step leaving `LiveRun`. A tool without a label is shown under its own name. |
| `task_hints.py` | Suggests turning the conversation into a **task** after three turns or an edit confirmed by the adapter (a `git status` does not count). Only suggests. |
| `spoken.py` | Voice phrases: how long a long turn took (over a minute), how tests and lint went (`check_summary`), what the owner is waiting on (`waiting_summary`). Built without spending tokens. |
| `handoff.py` | Handoff package (`build_handoff_package`): user's goal and corrections first; redacts secrets (`redact_secrets`); the owner reviews the final package. Does not ask another model to summarize. |
| `branching.py` | "Branch from here" (CONV-08): the history up to a message as an `.md` file (`branch_context`), without secrets; if too long, the oldest messages are dropped first. |
| `context_hints.py` | Long-conversation warning: `RECOMMEND_PERCENT = 70` of context or `RECOMMEND_TOKENS = 200_000`; repeats only when it grows `REMIND_AFTER_PERCENT = 15` points. `measure(model, usage)` gives the percentage for the meter; if the engine does not report the window, `window_of(model)` estimates a conservative one (1 M for Gemini, 128 k for gpt-oss, 200 k by default). |
| `diff_limit.py` | Truncates a diff to its limit (`truncate_diff`) with a note that it was cut (REV-032). |
| `diffstat.py` | Counts lines added and removed per file (`parse`, `annotate`), also for new untracked files (`count_untracked`). |
| `conversation_notes.py` | Owner's notes, summary, and title for the conversation (`conversation_notes.json`, owner permissions). The summary is built **without a model** (`local_summary`: what was first asked and where it ended) unless requested with a model (`summary_request`). `heuristic_title` sets a title from the first message. |
| `prompt_queue.py` | Server message queue (CONV-02): a message goes out as soon as its project is free; after "Stop" or an error it waits for the user; for quota it is re-sent automatically. |
| `artifact_gallery`, `turn_documents.py` | Documents created by the turn (`md`, `html`, `txt`): on Antigravity the engine itself reports them; on the others, Loro compares the folder before and after (bounded in time and entry count). Only the reference is stored. |
| `run_journal.py` | Persistent turn journal in `runs.sqlite3`: each turn has `run_id`, engine, conversation, folder, prompt (600 characters), process, and state (`finished`, `failed`, `cancelled`, `interrupted`). On startup, `recover()` marks turns left mid-way as `interrupted` and kills their orphan processes (if the PID and start time match). 60-day retention. |
| `abandoned_runs.py` | Inbox of turns cancelled because no one was there to respond (abandoned permission, or server shutdown). |

#### 17.7 Events sent to the client

In addition to the engine's events (§3), the pipeline and server add their own fields or events:

- `turn_id`, `sequence`, `stream_id` (WS, to distinguish chats), `seq` (event number in `LiveRun`).
- `error` with `error_kind` (`busy`, `quota`, `auth`, `sandbox_fixed`, `abandoned_permission`…), `can_copy`,
  `requeued`, `engine`.
- `done` with `conversation_title`, `task_suggestion`, `compact_hint`, `context_usage`, `spoken_took`, `sandbox`, `draft`.
- `queue_started` and `accepted` / `duplicate` (WS): queue and deduplication by `client_message_id` (CONV-03).
- `permission_resolved`, `owner_notice` (WS), `activity` (changes to the activity board).

### 18. HTTP routes

Methods and routes for the engines and turns part (according to the decorators in `routes/`). The `/api/setup/...` routes are
the setup equivalents.

**Chat and turns**

| Method | Route | File | Purpose |
|---|---|---|---|
| POST | `/chat/stream` | `routes/streams.py` | Send a message; responds with SSE (`data: {…}`). The turn continues even if the connection drops. |
| WS | `/ws/chat` | `routes/sockets.py` | WebSocket chat: messages `chat`, `cancel`, `attach` (with `after_seq`), `permission_response`, `ping`. Responds with the events (stamped with `stream_id`), `accepted`, `queue_started`, `permission_result`. |
| GET | `/runs/current/events` | `routes/streams.py` | Re-follow a running turn (`after_seq`, `conversation_id`); 410 if none. |
| POST | `/chat/cancel` | `routes/background.py` | Stop the turn for a conversation or folder. |
| POST | `/chat/permission` | `routes/background.py` | Answer a permission (`approved`, `request_id`, `explanation`). |
| POST | `/upload` | `routes/chat_runs.py` | Upload files for the chat (limited types and sizes; 0600). |
| GET | `/files/{file_id}` | `routes/voice.py` | Download a file the agent sent. |
| GET | `/status` | `routes/engines.py` | Session and active turn state (`active_run`, optional `conversation_id`; `pending_kind`; recently finished turns, `ENDED_KEPT = 20`). |
| POST | `/session` | `routes/conversations.py` | Change engine, folder, model, mode, effort, conversation, or safe mode; `new_session` starts a new conversation. |
| POST | `/session/compact` | `routes/conversations.py` | Compact a conversation outside a turn (409 if running). Claude does not support it here (500). |
| POST | `/conversations/branch` | `routes/conversations.py` | Create the branch file from a message. |

**Conversations**

| Method | Route | File | Purpose |
|---|---|---|---|
| GET | `/conversations` | `routes/conversation_list.py` | List conversations of the engine (and the others), with `query` search. |
| GET | `/conversations/search` | `routes/conversations.py` | Search inside content. |
| GET | `/conversations/desktop` | `routes/conversations.py` | Conversations from the Antigravity desktop app. |
| POST | `/conversations/import` | `routes/conversations.py` | Import an Antigravity desktop conversation: takes its last 8 messages as context and requires the active engine to be `agy` (409 if not). |
| GET | `/conversations/{id}/messages` | `routes/conversations.py` | History messages (with attachments and steps). |
| PATCH | `/conversations/{id}` | `routes/conversations.py` | Change title. |
| POST | `/conversations/{id}/seen` | `routes/conversations.py` | Mark as read (`unread_cids`). |
| DELETE | `/conversations/{id}` | `routes/conversations.py` | Delete (Claude and Codex only hide; OpenCode deletes; 409 if a turn is running). |
| GET/PUT | `/conversations/{id}/notes` | `routes/conversation_notes.py` | Owner's notes. |
| POST | `/conversations/{id}/summary` | `routes/conversation_notes.py` | Summary (local, or with a model if the owner asks). |
| POST | `/conversations/{id}/title/regenerate` | `routes/conversation_notes.py` | New title requested by the owner. |
| GET | `/models` | `routes/conversation_list.py` | Engine models. |

**Engines, quotas, and context**

| Method | Route | File | Purpose |
|---|---|---|---|
| GET | `/engines` | `routes/engines.py` | Installed engines and their capabilities (`list_engines_info`). |
| GET | `/usage` | `routes/engines.py` | Quotas for one engine. |
| GET | `/usage/all` | `routes/engines.py` | Quotas for all engines (60 s cache). |
| GET/PUT | `/projects/sharing` | `routes/engines.py` | Whether a project's conversations can work in the same folder at the same time. |
| GET/PUT | `/context-options` | `routes/tools.py` | Context options: global, conversation, or "new". |
| GET/PUT | `/mcp/config` | `routes/tools.py` | Disabled tools, action timeout, and project recipes. |
| POST | `/mcp/call` | `routes/tools.py` | Calls from Loro's own MCP tool (with the grant token). |
| GET/PUT | `/updates`, POST `/updates/engines/{id}` | `routes/tools.py` | Engine updates. |
| GET | `/commands`, POST `/commands/run`, POST `/commands/cancel` | `routes/knowledge.py` | Commands (§16). |
| GET/POST/PUT/DELETE | `/prompts`, `/knowledge/…` | `routes/knowledge.py` | Prompt, memory, and skill library. |
| GET | `/orchestrator/versions/preview` | `routes/versions.py` | Preview of versions for a job (who and how much quota). |
| POST | `/orchestrations/{id}/versions/{set}/apply` / `discard` | `routes/versions.py` | Apply one version or discard them all. |

**Engine setup** (`routes/setup.py`): `GET /api/setup/engines`, `POST /api/setup/engines/{id}/detect`,
`POST /api/setup/engines/{id}/test`, and `GET/PUT /config` (with its aliases `/api/setup/config`).

**Relays and tasks** (`routes/relays.py`, `routes/streams.py`): `POST /tasks/handoff-preview`, `POST /tasks/relays`,
`GET /tasks/relays/{id}`, `POST /tasks/relays/{id}/stream`, `GET /tasks/relays/{id}/events`.

**Turn and task history** (`routes/activity.py`): `GET /activity`, `GET /runs/interrupted`,
`POST /runs/{id}/acknowledge`, `GET /tasks/by-conversation`, `GET /tasks/{id}`, `GET /tasks/{id}/export.md`.

The **orchestration** routes (`/orchestrations/…`, `/orchestrator/…`) are in the orchestration chapter, not here.

### 19. How a conversation is saved and resumed

**Where each thing lives** (in the server's data folder, unless stated otherwise):

| What | Where | Written by |
|---|---|---|
| Shared session: engine, model, mode, effort, folder, active conversation, recent folders, `conversation_choices`, `engine_conversations` | `state.json` | `SessionStore` / `SessionView` |
| Claude transcript | `~/.claude/projects/<project>/<uuid>.jsonl` (Claude Code's) | Claude Code; Loro only reads |
| Codex threads | Codex (app-server); Loro keeps a copy in `codex-sessions/<uuid>.json` | Codex and Loro |
| OpenCode sessions | OpenCode database (queried with its CLI, `opencode db`) | OpenCode |
| Antigravity conversations | `~/.gemini/antigravity-cli/…` and desktop | Antigravity |
| ACP connector conversations | `acp_sessions/<engine>/` | Loro |
| Activity journal per conversation and tasks | `turn-activity.sqlite3` | `ActivityStore` / `TaskStore` |
| Turn journal (process, state) | `runs.sqlite3` | `RunJournal` |
| File changes per turn | `turn_changes/<conversation>.json` | `turn_changes` |
| Working copies | `copies.json` and `copies/` | `CopyStore` |
| Single-turn MCP grants | `mcp/` folder (0600, deleted when done) | `McpGrants` |
| Owner notes and summaries | `conversation_notes.json` | `ConversationNotes` |
| Message queue | `queue.sqlite3` | `PromptQueue` |
| Saved Claude quotas | `claude-rate-limits.json` | `ClaudeAdapter` |
| Hidden in Loro (Claude) | `claude-hidden.json` | `ClaudeAdapter` |
| Chat uploads | temp folder with upload prefix (0600) | `/upload` |

**How it is resumed.**

1. **When picking a conversation** (`POST /session`): the server stores `conversation_id` in `state.json`. If the engine
   stores the conversation's folder (`keeps_workdir`), the folder is taken from there (`conversation_workdir`). If the
   conversation has `conversation_choices`, the model and effort used with it are restored.
2. **When sending the next message**, the adapter receives `conversation_id` and:
   - Claude: `--resume <uuid>`; Claude's transcript holds the history.
   - Codex: `exec resume <id>`, or `thread/resume` in the app-server.
   - OpenCode: `--session <id>`.
   - Antigravity: `--conversation <id>`; if it only exists on desktop, starts a new one with a summary (§8.2).
   - ACP: `session/resume` or `session/load`; otherwise `session/new` with the summarized history.
   - Generic CLI: no resuming.
3. **On completion** (`done`): the conversation is saved in the engine (Claude and Antigravity already save it themselves;
   Loro saves its copy for Codex and ACP), the session is updated (`turns`, `total_tokens`, recent folder) **only if the
   active conversation is still the same** (`SessionView.save`: if the user switched chats, the turn does not move the
   shared session), and the journal and turn changes are saved.
4. **On reopen**: `GET /conversations/{id}/messages` reads the engine's history (without Loro's internal blocks,
   `strip_title_blocks`, `strip_wrapper`, memories) and combines it with the activity journal to show the steps.
   A turn left mid-way appears as interrupted (`RunJournal.recover`).

**Turns that do not move the session.** A `detached` turn (the main one of an orchestrator, a capability probe, an
executor) does not change the user's active conversation.

### 20. Known pitfalls

1. **Unknown engine = Antigravity.** `get_adapter` returns `agy` if the id does not exist. A connector that failed to load
   looks like an Antigravity failure. Check `plugins.load()` first.
2. **One turn per folder.** Two chats in the same folder do not run at the same time; the second waits, enters plan mode
   (if the engine allows it), or goes to a copy. With `shared_folders` concurrent execution is allowed, at the risk of overwriting each other.
3. **Silence, not duration.** The time limit (`timeout_seconds`) is on silence. An engine that keeps writing never
   gets cut off; one that stays silent for 15 minutes does.
4. **`/compact` via two paths.** As a message (normal turn) or via `POST /session/compact` (outside a turn). Claude
   only supports the first.
5. **Delete does not always delete.** Claude and Codex only hide in Loro; OpenCode deletes the session from the engine; Antigravity
   runs `conversations clean`.
6. **An engine command breaks with text in front.** `/compact` must stand alone; otherwise the engine treats it as prose.
7. **OpenCode mode.** Only `auto` and `plan`; `accept-edits` is an error.
8. **Safe mode switches Codex's engine.** With safe mode, Codex uses the app-server; without it, `exec`. They are two
   different protocols.
9. **Codex tokens.** `input_tokens` includes cache: do not add cache twice.
10. **Claude timestamps.** Transcripts are in UTC; `_local_minute` converts them to local time.
11. **`[[SEND_FILE:…]]` only outside code.** An example inside a code block sends nothing.
12. **Instructions in two languages.** `strip_wrapper` recognizes Spanish and English; if you change the text of the
    instructions, also change both lists (`SYSTEM_WRAPPER`, `SYSTEM_WRAPPER_EN`).
13. **An error with `willRetry` in Codex** is not a failure; a Claude `api_retry` must not go unemitted.
14. **Permissions with a single request on screen.** If a client does not answer, the turn stays waiting; abandonment
    cancels it after 180 s.
15. **Copies on detached HEAD.** In orchestrator jobs, you cannot commit to the sprint branch if that branch is
    open in another folder.
16. **Quota per family.** A quota block for one model does not imply other models on the same engine are blocked
    (Antigravity). And the block lasts 30 minutes even if the window resets sooner.
17. **Antigravity subagents.** Detected by polling every 1.4 s; a subagent that finishes between two polls
    appears as finished on the next one.
18. **Connectors.** Loaded only if no one else can write them; a connector with wrong permissions is silently ignored
    (with a warning in the log).

### 21. What could not be confirmed

- **Exact quota failures per engine.** The regexes in `quota_errors.py` were learned from real failures
  cited in the code; every text has not been verified against the current versions of each CLI.
- **30-minute and 15-minute quota or session block windows** (`usage_service.describe_failure`): read from the
  code; their effect in the UI has not been verified.
- **Exact order of Antigravity subagent events** relative to `done`: the code syncs subagents
  before `done`, but it has not been tested with a real turn whose subagents finish late.
- **60-turn limit per conversation** in `turn_changes` (`MAX_TURNS`): that is what the code says; what happens to the
  copies of those turns when they are deleted has not been checked.
- **`copy_changes = "branch"`**: the Git branch flow has not been walked end to end in this chapter.
- **Orchestrator** (`orchestrator/`, `routes/orchestrator*.py`, `background.py`, `orchestration_live.py`): mentioned
  only at the boundary (the `orchestrator` engine is not an adapter; its turns reuse `RunSlot` and `TurnPipeline`).
  Its detail belongs to another chapter.
- **Relays** (`routes/relays.py`, `handoff.py` in real use): their construction is described, not their full flow.
- **`git_*`, `project_actions.py`, `project_secrets.py`, `output_guard.py`** are used here only for their turn-facing
  functions; they have not been described in depth.



---
# 3. The Orchestrator

> Technical chapter of Loro. Describes the `server/loro_api/orchestrator/` package and the modules around it (`team_*`, `worktrees*`, `orchestration_*`, `aptitude`, `executor_permissions`, `task_*`, `conversation_team`) and their routes. Written by reading the actual code; where something could not be confirmed, it is noted in section 41.

### Table of Contents

- [1. Overview](#1-overview)
- [2. Data model](#2-data-model-orchestratormodelspy)
- [3. The cycle of a turn](#3-the-cycle-of-a-turn-orchestratorlooppy)
- [4. Choosing an executor](#4-choosing-an-executor-orchestratorroutingpy)
- [5. Parallel batches](#5-parallel-batches-orchestratorparallelpy)
- [6. Texts sent to agents](#6-texts-sent-to-agents-orchestratorpromptspy)
- [7. Principal markers](#7-principal-markers-orchestratormarkerspy)
- [8. Executor reports](#8-executor-reports-orchestratorreportspy)
- [9. Chained tasks: after](#9-chained-tasks-after-orchestratorchainspy-task-74)
- [10. Final review](#10-final-review-orq-d)
- [11. Check after merging](#11-check-after-merging)
- [12. SQLite store](#12-sqlite-store-orchestratorstorepy)
- [13. Profiles on disk](#13-profiles-on-disk-orchestratorprofilespy)
- [14. Principal continuity](#14-principal-continuity-orchestratorcontextpy-c-48)
- [15. Advance plan](#15-advance-plan-orchestratorplanpy-task-73)
- [16. Touched files](#16-touched-files-orchestratorworkspacepy)
- [17. Token usage](#17-token-usage-orchestratorusagepy)
- [18. Simple setup](#18-simple-setup-orchestratorrolespy-and-simple_setuppy-cap-29)
- [19. Visible quota](#19-visible-quota-orchestratorquota_viewpy-cap-28)
- [20. Team board and questions](#20-team-board-and-questions-team_talkpy-cap-13)
- [21. Live team view](#21-live-team-view-team_boardpy-task-64)
- [22. Executor permissions](#22-executor-permissions-executor_permissionspy-task-72)
- [23. Stopping a task](#23-stopping-a-task-task_stopspy-c-64)
- [24. Multiple versions](#24-multiple-versions-team_versionspy-task-67)
- [25. Second opinion and committee](#25-second-opinion-and-committee-team_reviewspy-orq-13)
- [26. Background work and report delivery](#26-background-work-and-report-delivery-routesbackgroundpy-orq-04-and-rev-066)
- [27. Shared queue](#27-shared-queue-prompt_queuepy-c-105)
- [28. Live events](#28-live-events-and-tracking)
- [29. Relay between engines](#29-task-relay-between-engines-routesrelayspy)
- [30. Worktrees](#30-worktrees-worktreespy)
- [31. What a worktree needs to build](#31-what-a-worktree-needs-to-build-worktree_includepy-task-63)
- [32. Costs and quotas](#32-costs-and-quotas-orchestration_costpy-task-71-orchestration_summarypy-c-51)
- [33. Export](#33-export-orchestration_exportpy-task-58)
- [34. Skills and suggestions](#34-skills-and-suggestions-aptitudepy-task-70)
- [35. Profiles, versions, and settings](#35-profiles-versions-and-settings-routesorchestrator_settingspy)
- [36. Endpoint map](#36-orchestrator-endpoint-map)
- [37. MCP tools](#37-how-mcp-tools-reach-the-orchestrator)
- [38. Lifecycle of a task](#38-lifecycle-of-a-task)
- [39. User view](#39-user-view-of-an-orchestration)
- [40. Consolidated pitfalls](#40-consolidated-pitfalls)
- [41. What I could not fully verify](#41-what-i-could-not-fully-verify)
- [42. Glossary](#42-glossary)
- [43. Cited codes](#43-index-of-cited-tasks-and-decisions)
- [44. Status of this document](#44-status-of-this-document)

### 1. Overview

The orchestrator is a loop of **agents passing work to each other** inside the Loro server. There are three roles:

- **Principal**: the agent the owner talks to. It answers, decides what to delegate, and, at the end, summarizes the result. It never writes to the repository via delegation; it can do so itself if the profile allows it.
- **Executor**: an agent from the team roster (`Executor`) to which the principal assigns a concrete task (`Delegation`). It works in the repository or in an isolated worktree, and returns a **report**.
- **Final reviewer** (ORQ-D): a read-only agent, preferably from another engine, that reads the change against the goal when closing a turn that touched files. It runs via `review_final` in `loop.py`.

The principal requests work with a **validated decision**: the MCP tool `loro_delegate` or, alternatively, a text block `[[LORO:delegate …]]`. The server checks every decision against the profile and only then launches the executor. Nothing that appears in a transcript is executed merely by being there.

Children run "detached" (`ChildTurn`): they never change the owner's active session and their internal conversations do not appear in normal lists.

#### 1.1 File map

| File | What it does |
|---|---|
| `orchestrator/__init__.py` | Re-exports the package's public names. Contains no logic. |
| `orchestrator/models.py` | Limits, areas, capabilities, `Delegation`, `Participant`, `Executor`, `OrchestratorProfile`, and their validations. |
| `orchestrator/profiles.py` | `ProfileStore`: named profiles in `orchestrator.json`, versions, and detection of edits made outside Loro. |
| `orchestrator/markers.py` | Reads `[[LORO:delegate]]` blocks, ratings, and cleans the principal's visible response. |
| `orchestrator/prompts.py` | Texts Loro gives to each agent: principal context, executor task, reviewer assignment. |
| `orchestrator/reports.py` | Executor report: status, summary for the principal, Loro's own check (`run_check`). |
| `orchestrator/store.py` | `OrchestrationStore`: SQLite store for messages, executor sessions, ratings, and proposals. |
| `orchestrator/routing.py` | `choose_executor` (hard filter and scoring) and `next_fallback_engine` (fallback engine). |
| `orchestrator/turns.py` | Shared types: `ChildTurn`, `MergeOutcome`, `ParallelTools`, and the `Callable`s provided by the server. |
| `orchestrator/parallel.py` | Parallel batches: one worktree per task, merging, and forwarding reports. |
| `orchestrator/chains.py` | Chained tasks with `after` (task 74). |
| `orchestrator/plan.py` | Advance plan before delegation for owner approval (task 73, `plan_first`). |
| `orchestrator/context.py` | Continuity of the principal's conversation: relay, fresh start with summary, compaction (C-48). |
| `orchestrator/workspace.py` | Which files a turn touched in the working tree and its Git summary. |
| `orchestrator/usage.py` | Unified token counts saved alongside each message. |
| `orchestrator/roles.py` | Fixed tables for simple setup (CAP-29): role, skills, cost, and reserves. |
| `orchestrator/simple_setup.py` | Starter templates, automatic fallback engines, and `simple_settings`. |
| `orchestrator/quota_view.py` | Quota shown for each participant in the profile (CAP-28). |
| `orchestrator/loop.py` | `run_orchestration`: the turn loop. This is the central file. |

Modules outside the package that the orchestrator uses directly are described in section 14.

### 2. Data model (`orchestrator/models.py`)

#### 2.1 Limits and constants

| Constant | Value | Meaning |
|---|---|---|
| `MAX_ROUNDS_LIMIT` | 6 | Maximum rounds per owner turn. `max_rounds` is clamped to 1–6. |
| `MAX_EXECUTORS` | 6 | Executors in the team. |
| `MAX_PARALLEL` | 5 | Simultaneous tasks in a batch. `max_parallel` is clamped to 1–5. |
| `MAX_INSTRUCTION` | 8000 | Characters in a task's instruction. |
| `MAX_REPORT_TO_PRINCIPAL` | 8000 | Total budget for reports returned to the principal. |
| `REPORT_SECTION_LIMIT` | 1900 | Share of each report section. |
| `MAX_AFTER` | 10 | Tasks that a single task may depend on (`after`). |
| `MAX_PROFILE_VERSIONS` | 10 | Stored versions of a profile. |
| `DIFFICULTIES` | `baja`, `media`, `alta` | Difficulty of the task. |
| `AREAS` | 9 areas | `interfaz`, `codigo-complejo`, `codigo-sencillo`, `comandos`, `revision`, `pruebas`, `documentacion`, `investigacion`, `refactor`. |
| `CAPABILITIES` | 7 | `run_commands`, `build_and_test`, `use_local_tools`, `use_browser`, `network_access`, `install_and_deploy`, `publish_changes`. Short forms are used in instructions to the principal: `run`, `build`, `local`, `browser`, `net`, `deploy`, `publish`. |
| `DECISION_MODES` | `quality`, `balanced`, `economy` | How scoring weights skill versus cost. |
| `EXECUTOR_COSTS` | `low`, `normal`, `high` | Relative cost of an executor. |

`Delegation.from_dict` accepts Spanish aliases (`dificultad`, `escribe`, `comprobacion`, `restricciones`, `espera`, `titulo`) and the identifier in `id` or `local_id`.

#### 2.2 `Delegation` (the task)

Main fields:

- `instruction`: what the executor must do (required, ≤ 8000 characters).
- `executor_id`: requested executor. It is a preference, not a command; see §4.
- `area` (default `codigo-sencillo`) and `difficulty` (default `media`): factored into scoring.
- `writes` (default `true`): whether the task may modify files. With `false`, the executor runs in read-only mode.
- `required_capabilities`: capabilities the executor must have confirmed.
- `scope`: relative paths of the files the task may touch. No absolute paths, no `..`, no backslashes, maximum 20 entries of 300 characters. Used to detect overlaps between parallel tasks and to warn about out-of-scope changes.
- `continues`: identifier of a previous task it continues. Grants 4 extra points to the executor that performed it (in `routing.py`).
- `verification` (Check) and `constraints` (Constraints): maximum 600 characters each. The executor reads them in its task; Loro runs the check on its own after the report (§10).
- `local_id` and `after`: chaining (§9).
- `title`: short title for the views ("C-56 · states that do not refresh"). If missing, it is inferred.
- Fields set only by Loro (`planned_id`, `after_titles`) and `late_headers` (C-102: headers written after the first text, which do not count as headers).

`full_instruction()` is what the executor reads: the instruction plus the `Comprobación:` and `Restricciones:` lines.

#### 2.3 `Participant`, `Executor`, and `OrchestratorProfile`

- **`Participant`**: engine (`engine`), model, effort, and `mode` (`auto` or `plan`). `plan` is read-only: it can inspect files but cannot run anything that writes.
- **`Executor`** (inherits from `Participant`): in addition,
  - `id` (lowercase, hyphens; unique in the team),
  - `cost` (`low`, `normal`, or `high`; default `normal`),
  - `aptitudes`: an integer from 1 to 5 per area (default 3 in all),
  - `role` (`simple`, `all`, or `complex`; see `roles.py`),
  - `tags` (up to 8 tags), `notes` (300 characters maximum),
  - `default` (only one executor may have this set),
  - `min_remaining_percent`: the executor's own quota threshold (`None` = use the profile's),
  - `capabilities` (per executor) and `project_capabilities` (per-folder overrides, with normalized absolute path).
- **`OrchestratorProfile`**: the full profile. Fields with their default values:

| Field | Default | Effect |
|---|---|---|
| `principal` | required | Principal participant. |
| `executor` | `None` | Active participant for legacy clients and quota fallback. A new profile omits it; it is inferred from the default executor. |
| `executors` | `[]` | The team roster. If missing, one is created (`<engine>-1`) from the legacy `executor`. |
| `max_rounds` | 3 | Rounds per turn (1–6). |
| `max_parallel` | 1 | Simultaneous tasks per batch (1–5). 1 = never in parallel. |
| `quota_policy` | `offer` | `offer` notifies the owner; `auto` continues with another executor or fallback engine. |
| `fallback_engines` / `fallback_auto` | `[]` / automatic if no list | Fallback engines. With `fallback_auto`, they are the installed engines with quota, from cheapest to most expensive. |
| `min_executor_remaining_percent` / `min_principal_remaining_percent` | 0 / 0 | Quota reserve: below this threshold (when data is known) the agent does not start. |
| `quota_reserve` | empty | "none", "some", or "plenty" (simple setup): sets both reserves and overrides each executor's own reserve. |
| `decision_mode` | `balanced` | Scoring (§4). |
| `max_executor_mode` | `auto` | Team permission ceiling: `auto` (each its own), `principal` (never higher than the principal), or `plan` (read-only). |
| `background` | `false` | Tasks run in the background and the principal stays free (ORQ-04). |
| `final_review` | `false` | Final review by a reviewer (ORQ-D). |
| `principal_context` / `executor_context` | `{}` | What Loro adds to each agent's turn (`context_options.py`). |
| `team_detail` | `true` | The principal receives team skills and notes. |
| `compact_after_batch` | `false` | When a batch finishes with no background work, the principal's next turn starts with a summary (C-48). |
| `max_task_quota_percent` | 0 | Quota cap per task, as % of the engine window. 0 = off (71). |
| `max_orchestration_quota_percent` | 0 | Quota cap per orchestration and engine (71). 0 = off. |
| `plan_first` | `false` | Every new request first goes through a plan approved by the owner (73). |
| `route_by_skill` | `true` | If turned off, the principal chooses the executor and Loro does not filter by skill or score. |
| `check_capabilities` | `true` | If turned off, it does not filter by capabilities; only "deploy" and "publish" remain protected. |
| `name` | empty | Profile name (maximum 60 characters). |

"Free" mode is the `free` template (§18): it is equivalent to turning off `route_by_skill` and `check_capabilities`. With them off, the principal picks the executor and Loro only checks that it is available and has quota; even so, "deploy" and "publish" remain protected and require a confirmed "yes".

Validation rules applied by `from_dict`:

- The principal is required.
- Executor IDs are unique and there can be only one `default`.
- A `quota_reserve` overrides the `min_remaining_percent` of every executor ("one reserve for all").
- Skills range from 1 to 5 and override paths must be absolute and normalized.
- `validate(engines)` then checks that the principal's engine is installed. Fallback engines are checked when used, because they may be installed later.

`strip_proposed_capabilities` is applied to profiles proposed by an agent: all capabilities become "unknown", except "no". Only the owner can confirm a "yes".

`capability_status` resolves a capability in this order: folder override, executor setting, and if both are "unknown", what the mode infers (`deduced_capability` in `roles.py`).

### 3. The cycle of a turn (`orchestrator/loop.py`)

`run_orchestration` is an async generator. It receives the profile, the store, and three callables provided by the server (`run_child`, `files_changed`, `save`), and emits events (`orchestration`, `delegation`, `report`, `done`, …) that the server forwards to web and Android.

#### 3.1 Important parameters

- `run_child(turn)`: runs a `ChildTurn` with the engine adapter.
- `files_changed(tool_events)`: files touched by the executor according to its tool events.
- `save(fn, *args)`: runs a store operation on a thread.
- `snapshot()`: snapshot of the working tree before and after. The executor always uses it when passed, to detect changes made outside its tools; the principal only uses it with `final_review` (C-46).
- `quota_remaining(engine, model)`: remaining quota (`None` = unknown; never blocks).
- `available()`: currently installed engines.
- `recent_failure(engine, model)`: recent failure (auth or quota) of that engine.
- `parallel`: `ParallelTools` (create, finish, remove worktrees, and check). Without it there are no batches.
- `cancel_event`: owner stop; `hand_off`: hands off background work.
- `record_prompt`, `start_round`, `note`: for reports arriving in a later turn, without counting them as an owner request.
- `plan_turn`: read-only plan turn (§7.5).

#### 3.2 Turn diagram

```mermaid
flowchart TD
    A[Owner request] --> B[Save owner message]
    B --> C{Prior relay?<br/>recent principal failure}
    C -- yes --> C2[substitute principal]
    C -- no --> D{Principal quota<br/>below reserve?}
    D -- yes --> D2[substitute or quota_guard]
    D -- no --> E[Principal turn]
    C2 --> E
    D2 --> E
    E -- quota or session error --> E2[substitute principal<br/>and retry with relay]
    E2 --> E
    E -- ok --> F[Read ratings and delegate blocks]
    F --> G{Are there tasks<br/>and can delegate?}
    G -- no --> H[Final review if there were changes]
    H --> I{Asks for fix?}
    I -- yes and rounds left --> E
    I -- no --> Z[Final answer and done event]
    G -- yes --> J{Advance plan?}
    J -- yes --> J2[plan event and end]
    J -- no --> K{Background?}
    K -- yes --> K2[Background batch<br/>and end of turn]
    K -- no --> L{Multiple tasks<br/>and parallel?}
    L -- yes --> M[Parallel batch + end_link]
    L -- no --> N[One task: choose executor<br/>and launch it]
    M --> O[Report to principal]
    N --> O
    O --> E
```

#### 3.3 What each step does

1. **Before the first turn** (`first_turn`):
   - If the principal's engine had a recent authentication or quota failure, it is relayed before starting (`substitute("principal", …)`). If there is no replacement, it emits `error` with `error_kind` `auth` or `quota` and finishes.
   - If the principal's quota is below `min_principal_remaining_percent`, it attempts a relay; if none is available, it emits `quota_guard` and `error`.
   - If `fresh_start_pending` indicates that the principal's conversation is starting fresh after a summary, the prompt is built with `fresh_conversation_prompt`.
2. **Principal turn**: `ChildTurn("principal", …)`. Events are forwarded with `agent_role = principal`. If a quota or session error arrives, the engine is added to `exhausted`, a relay is performed, and the turn is retried with `takeover_prompt`. Any other error ends the turn.
3. **Reading the response**:
   - File markers (`[[SEND_FILE:…]]`) and internal Loro blocks are stripped (`clean_principal_answer`).
   - Ratings are read (`extract_ratings`) and saved with `store.rate_delegation`.
   - Text `[[LORO:delegate]]` blocks and MCP decisions (`turn.mcp_delegations`) are read.
   - If tasks carry `after`, they are validated (`chains.dependency_error`). An error (unknown id or cycle) rejects all of them, explains it to the principal, and lets it retry once (`chain_retry_done`).
   - An unreadable `[[LORO:delegate` block is flagged once (`MALFORMED_DELEGATION_NOTICE`). A late header (C-102) is also flagged once.
4. **Advance plan** (`plan_turn` with tasks): `draft_plan` calculates for each task the executor Loro would choose, saves the message with `plan`, and emits `plan` and `done`. Nothing is executed.
5. **No delegation possible** (no tasks, rounds exhausted, `executor_blocked`, or no executors): the response is returned. If the profile has `final_review` and the turn touched files, final review runs (§10). If the reviewer asks for a fix and rounds remain, the turn continues. Then C-48 compaction is checked (`after_batch`) and `done` is emitted with accumulated usage.
6. **Background delegation** (`profile.background` and `hand_off` is present): the batch is planned (`plan_for`), the first tasks are emitted, the batch is handed off via `hand_off`, and the turn finishes with `done` and `background = n`. The report will arrive in a later turn.
7. **Multiple tasks at once** (`len(requests) > 1`): if `max_parallel > 1` and `parallel` is present, `plan_for` splits the tasks and `run_batch` executes them. When finished, `end_link` decides whether to start the next link in a chain. If it cannot parallelize, only the first task is launched and the principal's report explains why.
8. **One task**:
   - `choose_executor` selects an executor. If the requested one is blocked, it warns and `executor_blocked` prevents delegating on the next turn (C-75).
   - If there is no executor: with `quota_policy = auto` and no required capabilities, `substitute("executor", …)`; otherwise it reports with `executor_unavailable` or `quota_guard` and the principal must answer with the real state.
   - If the executor's quota is below its threshold, relay or warning.
   - `round_no` is incremented, the `delegation` message is saved, and the event is emitted.
   - Attempt loop: the executor runs; on quota or session error with `quota_policy = auto`, it switches executors (`attempt` + 1). If the failure touched files, the new task warns to check the actual state before repeating.
   - With the report: status (`report_status`), changed files (tools and tree diff), scope warning, and check (`parallel.check`) are computed if the task writes and files changed.
   - The report prompt (`report_prompt`) goes back to the principal and the loop continues.

Rounds are controlled with `can_delegate = profile.delegates and round_no < profile.max_rounds and not executor_blocked`. When `can_delegate` is false, the principal must answer.

#### 3.4 State saved to disk

Every important step goes through `save(...)` into `OrchestrationStore` (§12): messages with their role (`user`, `principal`, `delegation`, `report`, `error`, `scope_warning`, `waiting`…), `set_conversation` for principal and executor conversations, `register_worker` and `activate_worker` for executors, and `rate_delegation` for ratings. That is why an interrupted turn can be reattached (§13).

### 4. Choosing an executor (`orchestrator/routing.py`)

`choose_executor(profile, request, workdir, quota_remaining, available, excluded, history, recent_failure, probe, budget)` returns `(executor | None, candidates, reason)`. Each candidate carries its `rejection` (reason for rejection), score, skill, and quota.

**Hard filter** (any of these reasons excludes the executor):

1. Excluded, or engine not installed (`not available`).
2. Recent failure of its engine (`recent_failure`).
3. The task writes and the executor is `plan` (`read only`), or the whole team is read-only.
4. Required capabilities: blocked if the capability is "no" (with `check_capabilities` active), or if it is one that only the owner can approve (`OWNER_ONLY`: deploy and publish) and is not "yes".
5. Quota below the executor's or profile's threshold (when data is known; "0" also blocks).
6. Quota cap per orchestration (`budget`, task 71).

**Scoring** (only if `route_by_skill`):

- `quality`: `3 × skill`.
- `economy`: `3 × skill − 2 × cost_weight × difficulty_weight`.
- `balanced` (default): `3 × skill − cost_weight × difficulty_weight`.
- Cost weights: low 1, normal 2, high 3. Difficulty weights: low (`baja`) 3, medium (`media`) 1.5, high (`alta`) 0.5.
- +4 if it is the executor continuing the task (`continues`); −3 if it already failed in that same area during the current turn.
- +1 if it has at least 50% quota left; −2 if it has less than 25% left.

**Minimum skill**: difficulty requires skill 2 (`baja`), 3 (`media`), or 4 (`alta`) in the area. Only candidates meeting it count. If none meet it, the minimum is relaxed and the reason notes it ("The minimum skill was relaxed").

**Selection**: sorted by score. If the principal requested a specific executor, it wins as long as its score is within **2 points** of the best (with `route_by_skill` off, the requested one always wins). If it requested an id that does not exist, the default is used. With no request, the default is used if eligible; otherwise the best one.

**Capability probe (C-55)**: if the task requires a capability still marked "unknown", `probe` tests it before assigning the task to the executor. If the probe fails, the rejection is marked and selection runs again without that executor.

`requested_blocked` (C-75): if the requested executor cannot run and Loro would swap it for another, it does not swap silently. It returns a text for the principal: the owner picks another executor, waits, or does it directly. `executor_unavailable` notifies the UI.

`next_fallback_engine` finds the first engine in the fallback list (`fallback_engines`, or installed engines if `fallback_auto`) that is not excluded, has not failed recently, and has quota. It only acts with `quota_policy = auto`. It returns a `Participant` without a model, because the model is chosen at launch time.

`FailureReason` is a `str` with a `kind` attribute (`auth` or `quota`). Logic compares that `kind`, not the visible text.

### 5. Parallel batches (`orchestrator/parallel.py`)

A **batch** runs one or more tasks, each in its own worktree. It requires
`ParallelTools` and a Git repository. In the background, a single-task batch can be launched with
`max_parallel = 1`. In the foreground, a batch is formed if there are at least two eligible tasks and
`max_parallel > 1`. The foreground serial path uses the project folder.

#### 5.1 Lifecycle of a batch

1. **Create worktrees**: for each task, `tools.create("<oid>-<delegation_id>")` is called. Each worktree is registered as a child executor with id `<executor>-p<delegation_id>`, because CLI sessions are tied to their folder. For each task, the `delegation` message and `delegation` event are saved with `parallel: true`.
2. **Declared scopes**: `_RUNNING_SCOPES` (in memory, keyed by project folder) stores the `scope` of each running task. This is process state, not stored on disk.
3. **Admission**: `admit(worker)` re-reads quota right before starting, under an `asyncio.Lock`. Below the threshold it returns `error` with `error_kind = quota`. If the task cap (71) blocks it, it returns `error_kind = budget`.
4. **Windows per engine** (`_QuotaWindow`): uncapped attempts share their engine's window. A quota-capped attempt (`max_task_quota_percent`) waits to run alone so its spend does not count against a sibling.
5. **Attempts** (`drive_attempts`): each task runs a `ChildTurn` with `workdir` = its worktree, `isolated = True`. If it fails due to quota or session and `quota_policy = auto`, `replacement_for` looks for another team executor and, if none is available, a fallback engine. An `error` message is saved with `substitution: true` and the `substitution` event is emitted (with `attempt` + 1). If the failure touched files, the new task warns to check the actual state. Any other failure goes straight to the report.
6. **Event queue**: an `asyncio.Queue` carries events from all tasks simultaneously. `delta` events accumulate in the report; `done` events save the result; `error` events become `executor_error`. Executor events are emitted with `agent_role`, `delegation_id`, `attempt`, and `executor_id`.
7. **Merge** (`tools.finish(tree, did, apply=…, scope=…, busy=…, cancel_event=…)`), in order, one worktree at a time:
   - `apply` is false if the task failed or was cancelled: its changes are saved as a patch for review without touching the project.
   - `busy` are the paths declared by other tasks or already merged. An out-of-scope change that collides with another task is not applied (C-34).
   - The result is a `MergeOutcome` (or a legacy tuple).
8. **Pending patch and status**:
   - `not_applied` are the files that did not go in. `patch_pending` is true if anything was left out and failure was not the cause.
   - `conflict_only` is true if everything left out consists of merge conflicts (`clashes`). In that case, the status is **`done_with_patch_pending`** (C-94 A): the executor finished, and only conflicts saved in a patch remain. This status unblocks `after` (§9).
   - The note text includes the exact command to apply the patch (`git apply --include=… -- <patch>`, with escaped paths) and the files that did go in.
9. **Check**: if the task has `verification` and there was no interruption, `tools.check` runs it after merging. If there is a pending patch, the result is marked **provisional**.
10. **Per-task report**: a `report` message is saved with `status`, `files`, `applied`, `not_applied`, `patch`, `conflicts`, `conflicts_dir`, `commits`, `usage`, and the model used. The `report` event is emitted.
11. **Final prompt**: with all sections (budget `max(8000 / n, 1500)` per task), `_principal_prompt` is emitted. That prompt goes back to the turn loop, or to the chain (§9) if there is one.
12. **Cleanup** (`finally`): tasks still alive are cancelled, their scopes are removed from `_RUNNING_SCOPES`, and the worktrees are removed (`tools.remove`).

#### 5.2 Pitfalls

- A pending patch is not applied. Until someone applies it, the rest of the project does not have that change.
- Conflicts leave three versions (`base`, `executor`, `current`) in `conflicts_dir` to resolve manually or delegate again.
- Scopes only work if the task declares them. A task without `scope` cannot run at the same time as another that declares one (`plan_for` rejects it with a warning).

### 6. Texts sent to agents (`orchestrator/prompts.py`)

- `principal_instructions`: the principal's context block (team, skills if `team_detail`, delegation rules, `[[LORO:delegate turn=… executor=…]]` format, and report format).
- `executor_prompt(instruction, round_no)`: the executor's task.
- `review_prompt(...)`: the final reviewer's read-only assignment.
- `owner_stopped_note(reason)`: the text when the owner stops a task from its card (C-64).
- `REVIEW_FIX`: the expression that decides whether the reviewer's verdict asks to fix something.
- `executor_time_note`: time note for the executor.

Visible texts go through `i18n.t`. Identifiers (`bien`, `regular`, `mal`, `delegate`, `rate`) are not translated.

### 7. Principal markers (`orchestrator/markers.py`)

#### 7.1 Text delegation block

Exact form, at the end of the response:

```
[[LORO:delegate turn=<id> executor=<id>]]
Motivo: …
Área: …
…
Instrucción del encargo
[[/LORO]]
```

- `turn=<id>` must match the one Loro put in this turn's prompt. A block from another turn is treated as text.
- Both `[[/LORO]]` and `[[/LORO:delegate]]` closings are accepted. If there is an unclosed code fence (```) before the block, the block does not count.
- Headers (`Área`, `Dificultad`, `Escribe`, `Capacidades`, `Ámbito`, `Continúa`, `Comprobación`, `Restricciones`, `Espera`, `Id`, `Título`, `Motivo`) are read at the start of the block, accent-insensitive and case-insensitive. A header that appears after the first body text is not applied: it is left as text and the principal receives `LATE_HEADERS_NOTICE` (C-102).
- `Escribe` only accepts "sí", "si", or "no"; any other value invalidates the entire block.

`extract_delegation_requests` scans the trailing blocks of this turn and returns the list in the order written. An unreadable block is left visible. If the principal attempted one, it is warned once (`MALFORMED_DELEGATION_NOTICE`).

#### 7.2 Ratings

`extract_ratings` reads full lines `[[LORO:rate <id> bien|regular|mal]] reason` outside code fences. The id is 6 to 32 hex characters. They are saved with `store.rate_delegation`. An owner rating (`rating_by = usuario`) is never overwritten by the principal's.

#### 7.3 Response cleanup

`clean_principal_answer` strips the title block (`extract_title`, `strip_title_blocks`) and proposal blocks (`strip_proposal_blocks`). The remaining text is what appears in the chat.

### 8. Executor reports (`orchestrator/reports.py`)

#### 8.1 Format

The executor writes a report with `## Informe` (or `## Report`) and the fields `Cambios`, `Comandos`, `Pendiente`, `Riesgos`, and `Estado`. Labels are accepted in Spanish and English and normalized.

`parse_report` keeps only those fields. If the report is unformatted, it is trimmed in the middle (`clip_middle`) up to 6000 characters and indicates how to read it in full with `loro_read_report`. `Comandos` shows at most 10 lines.

#### 8.2 Status (`report_status`)

Fixed codes (`TASK_STATUSES`): `done`, `done_with_problems`, `not_done`. The executor puts `Estado:` in its report; Loro reads it:

- If the task failed (`failed`), the status is `not_done`.
- If it says "done" but a check was requested and there is not a single "command → result" line with real output, the status drops to `done_with_problems`. This is a safeguard, not an accusation.

`done_with_patch_pending` (C-94 A) is **not** in `TASK_STATUSES`. It is set only by the parallel batch when the task finished and only conflicts saved in a patch remain. The text the principal sees is `status_text` in `chains.py`.

#### 8.3 Loro's check (`run_check`, C-49)

Loro does **not** execute the "Check" text written by the principal. It only accepts `test`, `lint`, or `build`, and resolves the command using the project's own auto-detection (`resolve_action`, `autodetect_suite`), never `.loro.json` recipes. It may name suites (`test servidor`, `test android + web`, C-103). If the text does not match, `not_run_note` states so. The command runs with `/bin/sh -c` in the project folder, with a timeout (`VERIFICATION_TIMEOUT_SECONDS` = 600 s), and the result stores the status and the last 35 lines of output.

#### 8.4 Report prompt (`report_prompt`)

Returns to the principal with: header `[Executor report — round n of max]`, status in words, the report, `Files it touched`, the Git summary (`diff_stat`), the scope warning, the check (`checked_note`: "trust this, not the report"), the closing instruction (if it was the last round, it says so), and the request to rate.

### 9. Chained tasks: `after` (`orchestrator/chains.py`, task 74)

The principal gives each task a short `id` and, on those that wait, `after: [ids]`.

- **Start**: `Chain.split` separates tasks without `after` (they start immediately) from those waiting. Waiting tasks are announced with `delegation_waiting` and saved with role `waiting`.
- **Validation** (`dependency_error`): rejects the entire turn if there are duplicate ids, `after` pointing to a nonexistent id, a task waiting on itself, or a cycle (`_cycle`). The principal receives the reason (`rejection_notice`) and may retry once.
- **Unblocking**: a task in a later link starts when all its `after` dependencies finished in a `COMPLETED` status (`done` or `done_with_patch_pending`).
- **Blocking**: if an `after` finishes with any other status (`not_done`, `done_with_problems`, `not_started`), the dependent task does **not** start and is reported with `not_started` ("ended as …"). This cascades.
- **Links**: each link consumes a round (`round_no`). `max_rounds` bounds the chain. If the limit is reached, `give_up` marks remaining tasks as not started.
- **Final delivery**: the principal receives the reports of all links together, once nothing else can start (`principal_prompt`). If there are unstarted tasks, they appear in a separate block for the principal to decide.
- **View**: `title`, `local_id`, `after`, and `after_titles` travel in events (`chain_fields`); `verification` and `constraints` only in the delegation event.

A background task (`background`) follows the chain within the handed-off job (`background_links`): each link starts when the previous one finishes, and the principal reads everything in the turn that carries the reports.

**Pitfall**: `dependency_error` validates ids across the entire turn. A task without an `id` cannot be waited on by another.

### 10. Final review (ORQ-D)

If the profile has `final_review = true`, when closing a turn with file changes (from writing tasks or from the principal itself, C-46), `review_final`:

1. Picks a read-only reviewer (`mode = plan`), **preferably from a different engine** than the one that wrote (`writer_engine`). If no other is available, it uses any available engine.
2. Registers it as executor `review-<id>`.
3. Passes it the goal, the final response, and the change summary (`review_prompt`).
4. Saves the verdict as a `report` message with `review: true` and emits it.

If the verdict matches `REVIEW_FIX` and rounds remain, the principal receives the verdict and must fix or justify. Otherwise, the final answer ends with the notice "Final review (not fixed)". A failing reviewer **does not block** the response.

### 11. Check after merging

There are two separate checks:

- **In a parallel batch**: `tools.check(verification)` runs after merging each task, in the project folder, if changes went in or there is a pending patch. Its result is `checked_note`, or `provisional` if there is a pending patch.
- **In serial**: `parallel.check` runs after the executor's report if the task writes and files changed.

If the task requested a check but there is no real output, the principal receives the notice "if the report does not show its real output, do not consider the task done".

### 12. SQLite store (`orchestrator/store.py`)

#### 12.1 Location

`OrchestrationStore(path)` uses a SQLite file. Each orchestration's patches go in `<db folder>/orchestrations/<id>/parches/`. Every write runs in a `BEGIN IMMEDIATE` transaction. Before migrating, a backup is created (`backup_before_migration`).

#### 12.2 Tables

| Table | Contents |
|---|---|
| `orchestrations` | id, title, working directory, `profile_json`, engine and conversation of the principal and reference executor, `pending_report_json` (background reports the principal has not received yet). |
| `orchestration_messages` | `(orchestration_id, seq)`, role (`user`, `principal`, `delegation`, `report`, `error`, `scope_warning`, `waiting`, `team`…), text, and `meta_json`. |
| `orchestration_workers` | Each executor (or parallel child) per orchestration: id, engine, model, and conversation. |
| `aptitude_dismissals` | Skill suggestions dismissed by the owner (by executor, model, and area). |
| `profile_proposals` | Profile proposals from an agent awaiting acceptance. Stored without "yes" capabilities. |

Schema version: **5**. History: v2 adds `orchestration_workers`; v3, `aptitude_dismissals`; v4, `profile_proposals`; v5, `pending_report_json`.

#### 12.3 Key operations

- `create` saves the profile and one row per executor. `refresh_profile` moves an existing orchestration to a new profile. An executor that keeps its id keeps its conversation unless its engine changes.
- `replace_participant` after a relay. Updates the engine, the role's conversation, and the profile.
- `rate_delegation`, `rate_last_request`: ratings from the principal and the owner (thumbs up or down).
- `set_plan_status`, `set_versions`: plan status (task 73) and versions status (task 67), stored in the principal response's meta.
- `add_pending_report`, `update_pending_report`, `remove_pending_report`: background reports that survive a restart (REV-066).
- `team_owner_entries`: team messages with pending questions for the owner (CAP-13).
- `internal_conversations`: internal conversation ids. Normal lists hide them.
- `project_delegations`, `all_messages_since`: data for team history and skill statistics.
- `offer_sent_files` (C-47): files sent by the principal can be downloaded again after a restart. The path is never exposed to the client, and it is verified not to be a protected path.

#### 12.4 Pitfalls

- `meta_json` fields are free-form JSON. Clients read certain keys (`status`, `delegation_id`, `executor_id`, `local_id`, `after`…). Renaming a key breaks the views.
- `rate_delegation` applies the rating to **all** reports with that `delegation_id`.
- The `team` role (`team_talk.TEAM_ROLE`) is the team board: its messages live in this same table and are read via `team_talk` (§20).

### 13. Profiles on disk (`orchestrator/profiles.py`)

#### 13.1 Files

- `orchestrator.json`: document with `active_id` and the list of profiles (`id`, `name`, `profile`). If the file is a legacy standalone profile (without `profiles`), it is wrapped as the `default` profile when read.
- `orchestrator-meta.json` (same name with `-meta`): sha256 and text of Loro's last write, stored versions, save timestamp, and **`model_presets`** (each engine and model remembers its cost, skills, capabilities, notes, and reserve to reuse when adding an executor).

#### 13.2 Operations

`ProfileStore` serializes all operations with an `RLock` (`_locked` decorator, ORC-08). Every write:

1. Saves a **version** of the previous document (`_save_doc`), up to 10 (`MAX_PROFILE_VERSIONS`).
2. Writes `orchestrator.json` atomically: first to a per-thread temporary file, then `replace`.
3. Updates `model_presets` and the sha256 of the file as written to disk.

Public operations: `load_state`, `active_profile`, `save_active_profile`, `create_profile`, `update_profile`, `activate_profile`, `delete_profile` (at least one must remain), `set_decision_mode`, `restore_version` (restores a version, and restoration also creates a new version), and `acknowledge_external_change`.

#### 13.3 Edits made outside Loro

`_detect_external_change` compares the file's sha256 with the last one saved by Loro. If they do not match, `load_state` returns `external_change` with a unified diff (maximum 6000 characters) against the saved text. That diff reformats the JSON first so a formatting change does not appear as "everything changed". The warning is recorded once per hash. The owner confirms with `acknowledge_external_change`.

**Pitfall**: a profile edited by hand and saved with different formatting causes the sha not to match. Until the owner confirms the change, Loro warns about it but continues using it.

### 14. Principal continuity (`orchestrator/context.py`, C-48)

When the principal switches engines, or its conversation grows too large, Loro ensures the relay does not lose the thread:

- `history_text`: the last 14 messages of the orchestration, each trimmed to 1500 characters, with its translated role. Used for the relay.
- `takeover_prompt(previous, reason, history, current)`: prompt for a principal replacing another. It tells it that it has not seen the previous conversation, to check the real state of the folder before asserting anything, and gives it the history.
- `fresh_start_pending` and `fresh_conversation_prompt`: the turn following a "fresh start" with summary. `tasks_text` adds the last 8 tasks and whether their report has arrived.
- `principal_context`: the principal's context meter and the "long conversation" warning, taken from the principal's last response. A compaction or fresh-conversation notice clears them until the next response.
- `compact_principal`: on-demand compaction. Sends `/compact` to the principal's conversation using the same mechanism as chat. Only for engines that support it (`context_hints.CAN_COMPACT`). When finished, saves a `COMPACTED` notice.
- `context_notice`: saves a message with role `notice` and `context = fresh | compacted`, so the notice also appears when reopening the orchestration.

The automatic C-48 flow is decided by `after_batch` in `loop.py`: if `compact_after_batch` is active, the meter passed the threshold (`compact_hint`), and there is no background work, the next turn starts in a new conversation (`forget_principal_conversation`).

### 15. Advance plan (`orchestrator/plan.py`, task 73)

With `plan_first = true`, every new owner request first receives a **read-only turn** from the principal. Its delegations are not executed: they become a plan.

#### 15.1 Plan states

`pending` (awaiting owner), `approved` (the owner said "Go ahead"), `replaced` (asked for changes, or wrote something else), and `cancelled`. The plan lives in `meta.plan` of the principal's response (`store.set_plan_status`).

#### 15.2 How each step is decided

- `steps_for`: assigns a **step** to each task. A task joins the previous step if it can run simultaneously with all tasks in that step (non-overlapping scopes, and `max_parallel` allows it). A task with `after` always goes in a later step than all its prerequisites.
- `build_plan`: for each task, stores the executor Loro would choose **right now** (`draft_plan` in `loop.py`, without probing capabilities or launching anything), the reason if none can (`unavailable`), the instruction (4000 characters maximum), and the estimated number of rounds.
- `pending_plan`: the latest pending plan, provided there is no owner message after it.

#### 15.3 Owner responses

- **"Go ahead"** (`plan_action: "approve"` in `/orchestrations/stream`): `approved_note` tells the principal to execute the plan as-is, without adding or removing tasks. If there are `after` dependencies, it runs them all together with their ids. Otherwise, it launches step 1 and the rest after their reports.
- **"Change"**: a normal message. The principal receives it with `replan_note` and remakes the plan.
- **"Cancel"** (`POST /orchestrations/{id}/plans/{plan_id}/cancel`): changes the status to `cancelled`.

**Pitfall**: a plan approved twice executes only once (`set_plan_status` with `only_from = pending`).

### 16. Touched files (`orchestrator/workspace.py`)

- `workdir_snapshot(workdir)`: snapshot of the Git tree (`git status --porcelain -z --untracked-files=all`, maximum 3000 paths), with `(mtime_ns, size)` of each file. Comparing two snapshots lets Loro know what a turn touched **regardless of the tool** (editor, shell redirect, script). Outside Git it returns `{}` and only tool events count.
- `changed_file_context(workdir, files, scope)`: bounded `git diff --stat` (1000 characters, 40 files) and the list of files outside the declared scope (maximum 20). Informational only; the decision to apply or not belongs to `worktrees.py`.

In a serial executor turn, the files are the union of what its tools report (`files_changed`) and the difference between the before and after snapshots.

### 17. Token usage (`orchestrator/usage.py`)

`usage_meta(raw)` normalizes counts from each engine: `input_tokens`, `output_tokens`, `cache_read…`, `new_tokens`, `processed_tokens`, `total_tokens`, and `subagents`. Stored alongside each message, and `_accumulate_usage` sums the turn totals sent in the `done` event.

### 18. Simple setup (`orchestrator/roles.py` and `simple_setup.py`, CAP-29)

The owner chooses a **role** (`simple`, `all`, or `complex`) for each executor and a **quota reserve** level (`none`, `some`, `plenty`). Loro fills in the rest from fixed tables:

| Role | Cost | Starting skills (sample) |
|---|---|---|
| `simple` | `low` | `codigo-sencillo` 4, `comandos` 4, `documentacion` 4, `codigo-complejo` 1, `revision` 2 |
| `all` | `normal` | 3 in all areas |
| `complex` | `high` | `codigo-complejo` 5, `revision` 5, `refactor` 5, `codigo-sencillo` 3 |

- Quota reserves: `none` = 0%, `some` = 15%, `plenty` = 30%. They set the principal and executor thresholds and override per-executor thresholds.
- Skills deduced from mode: an executor in `plan` mode is set to "no" for building, installing, or publishing (`READ_ONLY_CANNOT`). Everything else remains "unknown".
- `PARALLEL_WHEN_ON = 2`: the "Work in parallel" toggle sets `max_parallel = 2`.

These numbers are provisional: each one is marked "(to be decided)" and the sprint lists them as pending owner review.

`simple_setup.py` adds:

- **Templates** (`templates`): "Fast and cheap" (`fast_cheap`), "Claude only" (`only_claude`, only if Claude is installed), "Mixed engines" (`mixed`), "Maximum quality" (`max_quality`, with final review), and "Free" (`free`, no skills or permissions: the principal chooses). Templates are built from installed engines.
- **Default principal**: the first installed from `claude`, `codex`, `agy`, `opencode`.
- **Automatic fallback engines** (`auto_fallbacks`): installed engines, from cheapest to most expensive. An engine costs what its cheapest executor in the team costs; if not in the team, it counts as "normal".
- `simple_settings`: what the UI needs for the simple setup screen (roles, skills, reserves, capabilities deduced by mode, and templates).

### 19. Visible quota (`orchestrator/quota_view.py`, CAP-28)

`participant_quotas(profile, counting)` returns each participant's quota, with its limiting window, reserve, and `below_reserve`. If an executor is below its reserve, `falls_to` indicates the first other executor that is not. An unknown percentage never counts as "below reserve".

### 20. Team board and questions (`team_talk.py`, CAP-13)

While executors work, the orchestration has a **board** and a question channel. Everything is stored as orchestration messages with role `team` (`TEAM_ROLE`), append-only. Its state is computed by folding those messages (`TeamState.fold`). Therefore it survives a restart and appears in the executor conversation, in the "Live" view, and in the exported report.

#### 20.1 Message types

- **Board note** (`note`, `loro_team_note`): a notice affecting others ("I changed this signature", "do not touch this file"). Nobody stops for it; others read it with `loro_team_inbox`.
- **Question to the principal** (`question`, `loro_ask_principal`): only for a blocking decision. Requires a reason from `WHY_CODES` (`scope`, `design`, `destructive`, `ambiguous`). Accepts up to 4 options. The executor continues with another part.
- **Answer** (`answer`), **principal message** (`message`, `loro_team_message`), and **decision** (`decision`, `loro_team_decision`).
- **Card for the owner** (`owner_question`): when the principal cannot decide (irreversible, much more quota than expected, product decision).

#### 20.2 Flow of a question

```mermaid
sequenceDiagram
    participant E as Executor
    participant T as TeamTalk
    participant P as Principal (consult)
    participant D as Owner
    E->>T: loro_ask_principal(reason, options)
    T-->>E: "Continue with another part; check loro_team_inbox"
    T->>P: read-only consult (role consult, max 180 s)
    alt principal answers
        P-->>T: answer
        T-->>E: "[Loro · principal answers…]"
    else principal cannot decide
        P-->>T: owner (card)
        T->>D: "Waiting on you" (max 600 s)
        D-->>T: owner_answer or owner_dismiss
    else no answer
        T-->>E: pick the safest option and record it with loro_team_decision
    end
```

- The **consult** is a separate call to the principal's engine, with its own quota usage (role `consult`). Its text is parsed with `parse_consult`: `("answer", text, [])`, `("owner", question, options)`, or `("none", "", [])`.
- Timeouts: **180 s** without answer (`ANSWER_WAIT_SECONDS`) → the executor decides. **600 s** without owner answer (`OWNER_WAIT_SECONDS`) → that part is left undone and stated in the report.
- Per-task limits: **5** questions (`MAX_QUESTIONS_PER_TASK`), **5** principal writes (answers and messages, `MAX_PRINCIPAL_WRITES_PER_TASK`), **5** notes (`MAX_NOTES_PER_TASK`), and **1** card for the owner (`MAX_OWNER_CARDS_PER_TASK`). Text: 500 characters for the question, 300 for the answer and note.
- Per-round limit: **20** messages (`MAX_MESSAGES_PER_ROUND`). When exhausted, the board closes for that round (`board_closed_text`) and each executor decides on its own.

#### 20.3 Unanswered decisions

When an executor decides without an answer, it records it with `loro_team_decision` (question, choice, files, and lines). When the task finishes, `leave()` returns a block placed **at the start of the report** (`report_header`): the principal reviews each decision against the code and closes it with `loro_close_decision`. Until closed, the "Live" view shows it as "pending review" (`principal_reminder` on the principal's next turn).

#### 20.4 How it reaches the executor

- `join()` on start: the task receives `executor_rules` (what it may ask and when, and the last 10 board notes from the request) and marks whether it can **hear** while running (`hears_while_running`; currently Claude Code). If the engine can hear, the message is injected into the running session (`_deliver` → `injected`). Otherwise, it waits in its inbox (`inbox`).
- Messages carry the `[Loro · …]` prefix.
- `leave()` on finish: stops listening and closes any questions that remained open.

#### 20.5 Pitfalls

- Each task has its own question quota, even if they share a batch.
- A question without a valid reason is rejected with a tool error (`TalkError`), so the executor rewrites it.
- `ask` returns immediately: the answer is decided in the background (`_handle`), so the executor does not wait for the consult.

### 21. Live team view (`team_board.py`, task 64)

`TeamBoard` shows what each executor in a background job is doing. It lives **only in memory**: it is fed by the same events that go to the audit log, and when the job ends what remains is its report.

- `apply(oid, ev)`: processes each event (delegation, step, report, question).
- `progress(oid, did, text)`: progress text for a task (used by `team_progress` in `routes/orchestrator.py`).
- `drop(oid, tasks)`: removes tasks that ended without a report (stops or failures).
- `children(oid)`: tasks as children of their row in the conversation list (CAP-2), most recent first, maximum 20.
- `describe_action` and `action_line`: an executor action for the client, for example "Editing orchestrator-live.js" or "Running: npm test". Limits: 120 recent actions per task, 200 notes, 40 displayed actions, and 1500 characters per text.
- `STALL_SECONDS = 600`: with no activity for ten minutes, the task is marked stalled.

The board is announced via the `team` socket event. Foreground "Live" views use `orchestration_live`.

### 22. Executor permissions (`executor_permissions.py`, task 72)

In **safe mode**, an executor that can act does not decide on its own: its permission requests go **to the owner** (never to the principal). This is defined by `asks_owner` in `run_child`: true if the turn is an executor turn, is not read-only, and mode is not `plan`.

- Each request is tagged with the engine and task (`tag`) and enters the orchestration events: chat card, board row, and "Waiting on you" item (`inbox_item`).
- Only owner clients answer, through the same endpoint as any chat permission (`POST /chat/permission`).
- If nobody answers within **180 s** (`ABANDONED_PERMISSION_SECONDS`), `deny_when_unanswered` **denies** the request and the executor receives the reason (`UNANSWERED`). That way the task continues without that action instead of hanging.
- In background work, an unanswered **principal** permission after 180 s cancels the job: it remains in "Waiting on you" and frees the project (`abandon_if_unanswered`).

### 23. Stopping a task (`task_stops.py`, C-64)

The owner stops **one** task from its card, with an optional reason (500 characters maximum):

- `TaskStops.track(oid, did, runtime)` associates the executor process with its task. `requested` checks whether a stop was requested; `untrack`, `forget`.
- The executor process is terminated and its turn ends as `cancelled` with `stopped_by_owner`. `stopped_event` produces that event. It never triggers a relay.
- The batch treats the task as cancelled: if parallel, its changes are saved as a **patch**, not applied. The principal receives the reason (`owner_stopped_note`) so it does not relaunch the same thing.
- `IntegrationStarted` marks the point after which merging can no longer be stopped.
- Lives in memory: a restart terminates jobs anyway.

Endpoint: `POST /orchestrations/{id}/delegations/{did}/stop` (`routes/orchestrator.py`, line 599). Body may carry `reason`. Returns `{"ok": true, "stopped": bool}`; `404` if the orchestration or task does not exist, and `409` if the task already has a report or is no longer running.

### 24. Multiple versions (`team_versions.py`, task 67)

"Multiple versions" asks **two or three executors from different engines** for the **same task**. Each version runs in its own worktree with its own branch, and **never merges on its own**: versions do not see each other, so the scope rule does not apply.

#### 24.1 Flow

1. `team_reviews.prepare_versions(prompt, profile, count)`: `count` is 2 or 3. Executors from at least two engines capable of writing (`version_engines`) are required. If there are fewer engines than requested versions, as many as engines are run (minimum 2).
2. `pick_versions`: picks one executor per engine like any task (quota reserves, session, and skill). After each choice, it excludes all executors of that engine.
3. `run_versions`: runs the versions concurrently, in `tools_for` (worktrees with a temporary branch so the executor can commit).
4. `_compare`: a **read-only reviewer** (same as final review, from a different engine than the writers if possible) reads each diff against the goal and recommends one (`recommended`: 1-based number, 0 = none).
5. The set remains **pending** in the principal response's meta (`versions`), awaiting the owner's decision.

#### 24.2 Set states

- `pending`: worktrees are still there. The owner can apply one or discard all.
- `applied`: the chosen one goes in via the same mechanism as a task (`worktrees.merge`). The others become patches. All worktrees are deleted.
- `discarded`: nothing goes in; all versions are kept as patches and the worktrees are deleted.

#### 24.3 Endpoints

- `GET /orchestrator/versions/preview`: who would do each version right now and how much quota each engine has left, for the confirmation dialog.
- `POST /orchestrations/{id}/versions/{set_id}/apply`: "Apply this"; body with the chosen version.
- `POST /orchestrations/{id}/versions/{set_id}/discard`: "Discard all".

#### 24.4 Pitfalls

- `resolve()` keeps worktrees until the result is recorded (`remove_copies=False`, then `discard_copies`). If the process fails in between, the set stays "pending" and no work is lost (SGF-01).
- Before deleting an orchestration, its pending versions are converted into patch files (`keep_pending_as_patches`, SGF-02).

### 25. Second opinion and committee (`team_reviews.py`, ORQ-13)

These are **read-only** turns of the principal with other engines:

- **Second opinion** (`second_opinion`): the principal delegates **once**, with `writes = false`, to an executor of a **different engine** from the principal. Needs at least one.
- **Committee** (`committee`): delegates to **two** executors of different engines, with the same question and without seeing each other's opinion. Needs executors from at least two engines.

`prepare(kind, prompt, profile)` returns the text the owner sees ("Second opinion: …", "Committee: …"), the instruction for the principal, and a copy of the profile with `max_executor_mode = plan`, `principal.mode = plan`, and `background = false`. Nobody edits anything. Second opinion raises `max_rounds` to at least 2; committee, to at least 3.

They are requested via `POST /orchestrations/stream` with `kind` = `second_opinion` or `committee`. `kind` = `versions` goes through the path in section 24.

### 26. Background work and report delivery (`routes/background.py`, ORQ-04 and REV-066)

With `profile.background = true`, once the batch is handed off the principal's turn **ends** and the work continues on its own:

1. `begin_orchestration_turn` reserves the folder and launches the first turn. If the batch can be handed off (`hand_off`), the turn responds with `done` and `background = n`.
2. `start_background` registers the turn slot as a background job (`background_jobs`), announces the tasks to the board, and launches `drive_background`.
3. `drive_background` consumes the batch, saves each event in the audit log, and upon finishing collects the final report (`_principal_prompt`) and changed files (`changed`, for final review, C-46).
4. The report is **saved to disk** as pending (`add_pending_report`, column `pending_report_json`) and delivery to the principal is attempted via `hand_over_report`:
   - If the project is busy (`BUSY`), it retries for **30 minutes** (`REPORT_BUSY_WAIT_SECONDS`), every **3 s** (`BACKGROUND_RETRY_SECONDS`).
   - If the principal does not start, it tries **3** times (`REPORT_START_ATTEMPTS`).
   - If it cannot be delivered, the report stays in **"Waiting on you"** with its reason, to be delivered manually.
5. `POST /orchestrations/{id}/reports/{report_id}/deliver` ("Deliver now") makes a single attempt and explains why it could not.

The turn carrying the report does **not** count as an owner request (`record_prompt = false`) and continues counting rounds (`start_round`), so reports do not chain delegations indefinitely.

#### 26.1 Reattaching after a restart

- Pending reports survive (column `pending_report_json`).
- Pending versions survive as worktrees, and `discard_orphans` deletes worktrees that nobody will claim (`keep` protects those of pending versions).
- Running jobs do **not** resume: a restart terminates them (`task_stops`, `TeamBoard`, and `RunSlot` live in memory). What remained on disk appears as "Waiting on you" or as an undelivered report.
- A reconnecting client reattaches via `GET /orchestrations/{id}/events?after_seq=N`, which replays events from that sequence. If there is no running turn, it returns `410`.

### 27. Shared queue (`prompt_queue.py`, C-105)

Since C-105, the orchestrator uses the **same queue** as chats (`prompt_queue.py`). A message for an orchestration carries `conversation_id` = orchestration id and type `ORCHESTRATOR`. It leaves as soon as its folder is free, regardless of the screen it was sent from: mobile and web see the same queue.

- A message for an orchestration that does not exist is **not** queued: a new message starts the orchestration with its first turn.
- If what blocks the message is a running orchestration, clearing the block requires confirmation: `Send now` returns `409` with `stops_orchestration` until the client sends `stop = true` (C-32).
- After "Stop" or an error, anything waiting in that folder waits for the owner. For quota, the queue resumes automatically when quota returns (MOT-04).

### 28. Live events and tracking

- The **stream** of a turn is `POST /orchestrations/stream` (`routes/background.py`). Returns a `text/event-stream` with the turn events (`orchestration`, `delegation`, `delegation_waiting`, `report`, `scope_warning`, `substitution`, `executor_unavailable`, `quota_guard`, `plan`, `done`, `error`…). Accepts `plan_action = approve` (§15) and `kind` (§25, §24).
- **Change notifications** arrive over the app socket: `orchestration_live` (something changed in a foreground turn task) or `orchestration_update` (a background report, a turn starting or ending). The `team` event notifies changes on the background job board.
- **Web** (`orchestrator-live.js`) and **Android** (`LoroApiClient`) do not receive full state over the socket: they **re-read** `GET /orchestrations/{id}/live` whenever the notification says something changed. Both do the same for the report and the executor's conversation.
- `GET /orchestrations/{id}/live` (`routes/orchestration_live.py`) builds the view from existing stores (`build_live`): messages, tasks, run log (`ChildRunLog`), timings, tokens, quota, and status of each task. It saves nothing new. Team questions arrive as cards.
- `GET /orchestrations/{id}/messages/{seq}`: full text of a line that the view truncated (`truncated`).
- Normal (non-orchestrated) conversations show their subagents with `GET /conversations/{cid}/team` and `GET /conversations/{cid}/team/tasks/{tid}/activity`. It is read-only: history is reconstructed from the engine transcript.
- Pending permission notifications are sent via webhook (`notify_webhook`) when background work needs them.

### 29. Task relay between engines (`routes/relays.py`)

A task can be **handed off to another engine** (the "Continue with another agent" feature):

- `POST /tasks/handoff-preview` prepares a **redacted** bundle from the source conversation. It does not create a task or send a turn.
- `POST /tasks/relays` saves the reviewed relay. Executing it is a separate, idempotent step.
- `GET /tasks/relays/{request_id}` returns the relay status.
- If the bundle contains sensitive data, `POST /orchestrations/stream` rejects starting with `409`: a new preview must be generated.
- When entering the orchestrator from a relay, the conversation is linked to its task (`task_store.link_conversation`).

### 30. Worktrees (`worktrees.py`)

Each parallel task runs in a Git **worktree** (`git worktree`), created from the project's current state: HEAD plus uncommitted changes and untracked files.

#### 30.1 Creation

- `worktrees.create(…, branch=…)`: in an **executor worktree**, the worktree is placed on a new temporary branch from the project's real HEAD. Thus the executor can commit and its commits sit on the real history. Uncommitted changes from the project are copied uncommitted, and the baseline is a tree (not a commit).
- `_bring_included`: copies what `.worktreeinclude` (§31) requests for building (`.env`, `node_modules`…). It never fails creation.

#### 30.2 Collection and merge

- `collect(tree)`: the executor's change as a **binary patch** against the baseline. Tool artifacts (`__pycache__`, `node_modules`, `.DS_Store`) are stripped from the patch and do not reach the project.
- `merge(tree, did, apply, scope, busy, cancel_event)`:
  1. What is inside scope is applied if the patch applies cleanly (`apply`).
  2. What is **outside** scope is applied if it does not collide with another running task (`busy`) or uncommitted project changes. If it collides, it stays in the saved patch.
  3. Executor commits arrive on the branch as commits if there are no collisions (`_bring_commits`). If there are, they come in as uncommitted changes and `commits_note` explains why.
  4. If the patch does not apply cleanly, a **three-way merge** per file is attempted (`_merge_three_way`, C-43). What still conflicts is **not forced**: it is saved in `conflicts_dir` with its three versions (`base`, `executor`, `current`).
  5. With `apply = False` (failed or cancelled task), nothing is touched and the entire patch is saved.
- `discard_orphans`: removes orphaned worktrees from a restart, with `worktree remove` and `prune`. The branch is deleted only if it has no unmerged work.
- Nothing is ever pushed (`push`).

#### 30.3 Scopes

- `scopes_overlap(a, b)`: two tasks only run simultaneously if their scopes are declared and do not overlap.
- `overlapping_paths`: the warning the principal sees ("web ↔ web/static").
- `files_outside_scope`: files changed outside all declared scopes (ignores noise files).
- `broad_scope` (C-52): scopes covering entire folders, with the tracked files they contain.

#### 30.4 Pitfalls

- The patch of a **partially** merged task can leave another task without its changes: that is why the report states which files went in and which files depend on the missing ones.
- A detached-HEAD worktree cannot commit to the sprint branch if that branch is open in another folder. The executor leaves the changes uncommitted.

### 31. What a worktree needs to build (`worktree_include.py`, task 63)

A fresh Git worktree has no ignored files (`.env`, `local.properties`, `node_modules`, `.venv`). The project declares what its worktrees need:

- In `.worktreeinclude` (one literal path per line; blank lines and comments are ignored).
- In the `copy` key of `.loro.json` (or `.voxnode.json`, for compatibility): `copy.shared` lists what is **symlinked** instead of copied (for example, shared `node_modules`); `copy.max_size_mb` and `copy.max_entries` set the copy budget.

`bring(...)` copies (or clones with APFS on macOS, `_clone`, if the volume supports it) each entry into the worktree. Rules:

- Only paths **inside** the project (`_inside`): a symlink or path escaping outside is skipped with its reason.
- Protected: `_measure` flags whether an entry contains something protected, and those entries are not copied.
- `only_missing`: in an existing worktree, does not overwrite what is already there.
- Never fails worktree creation.

### 32. Costs and quotas (`orchestration_cost.py`, task 71; `orchestration_summary.py`, C-51)

#### 32.1 Turn log

`ChildRunLog` (`orchestration_summary.py`) records every turn of every agent (principal, executor, and consult) with its start and end time, task (`delegation_id`), engine and model, and quota reading before and after (`quota_before`, `quota_after`). Its table is created on first use, so the orchestration schema does not change. Old rows lack these fields.

#### 32.2 Cost

`build_cost(orchestration, runs, ...)` returns tokens and **approximate** quota for:

- Totals, principal, each executor, and each task.
- `other_tokens`: turns without a task (final review).
- `team_tokens`: principal consults to the team, separately.
- `budget`: configured caps and the windows that have already reached them.

Quota is measured as the percentage **drop** between two readings of the same window (`drop`). If readings are not comparable (unknown or from another window), it is not counted.

#### 32.3 Caps (task 71)

- `max_task_quota_percent`: cap **per task**. `task_over_cap` indicates when a running task has spent that percentage of its window. Checked every `BUDGET_CHECK_SECONDS` = 60 s. If reached, Loro closes the engine process and the task ends with a `budget` error marked `stopped_by_budget`. That error does not trigger a relay: the principal receives the failure.
- `max_orchestration_quota_percent`: cap **per orchestration and engine**. `orchestration_block` prevents assigning new tasks to that engine once reached. The block counts as a quota block in `choose_executor`.
- 0 = off. Both are off by default.

#### 32.4 Per-batch summary (C-51)

`batches()` summarizes each batch (one owner message and everything it triggered): duration, how many agents worked simultaneously (`_max_simultaneous`), tokens, and quota. `principal_note` writes a line for the principal's next turn so it can recommend with data when the orchestrator pays off and when direct chat with subagents suffices.

### 33. Export (`orchestration_export.py`, task 58)

`GET /orchestrations/{id}/export?format=html|svg` (`routes/orchestration_live.py`):

- `html`: a self-contained, PDF-printable report (`build_report`). Uses the same "Live" view with wide limits and the full text of each task and report. Includes cost, timeline, unanswered decisions, and diagram.
- `svg`: only the execution diagram (`diagram_file`, `build_svg`). One row per event, with a participant legend. Tasks are numbered in delegation order (`#1`, `#2`…), and `after` appears as "waits for #2".
- `_Scrubber` hides secrets, the API token, and the home folder across all texts, and strips characters disallowed by XML.
- The file arrives with the download header (`attachment`) and the filename comes from `slug`.

### 34. Skills and suggestions (`aptitude.py`, task 70)

Loro **proposes** raising or lowering a skill based on real outcomes. It never changes the profile on its own.

- `outcomes_from_history`: one outcome per rated task. Signal priority: **user > principal > failure > fix**.
- Score: `bien` = 1, `regular` = 0.5, `mal` = 0. Owner ratings count double.
- Failures due to **quota, session, or budget** (`ENVIRONMENT_ERRORS`) do not count against the executor's skill.
- At least **5** ratings (`MIN_RATED`) are required. If weighted success reaches **0.85** (`RAISE_AT`), it proposes raising; if it drops below **0.50** (`LOWER_AT`), it proposes lowering.
- `suggestions` ignores history from a different model on the same engine.
- `team_history` gives the principal the last **30** ratings of the project (`HISTORY_WINDOW`), per executor, in the team block of its turn.

Endpoints (`routes/orchestrator_settings.py`): `GET /orchestrator/suggestions`; `POST /orchestrator/suggestions/apply` and `…/dismiss` (a skill suggestion); `POST /orchestrator/suggestions/capability/apply` and `…/capability/dismiss` (a confirmed or dismissed capability, C-55); `POST /orchestrations/{id}/rating` (owner rating).

Dismissing stores the evidence in `aptitude_dismissals`: the suggestion does not reappear until there is more evidence.

### 35. Profiles, versions, and settings (`routes/orchestrator_settings.py`)

Main routes (all in `routes/orchestrator_settings.py`):

| Method and path | What it does |
|---|---|
| `GET /orchestrator` | Profiles, active profile, external changes, and stored versions. |
| `POST /orchestrator/profiles` | Creates a named profile. |
| `PUT /orchestrator/profiles/{id}` | Changes name or contents of a profile. |
| `POST /orchestrator/profiles/{id}/activate` | Activates it. |
| `DELETE /orchestrator/profiles/{id}` | Deletes it (at least one must remain). |
| `PUT /orchestrator/profile` | Saves the active profile. |
| `POST /orchestrator/decision-mode` | Changes `quality`, `balanced`, or `economy`. |
| `POST /orchestrator/versions/{id}/restore` | Restores a stored version. |
| `POST /orchestrator/external-change/ack` | Confirms an edit made outside Loro. |
| `POST /orchestrator/proposals/{id}/accept` and `…/dismiss` | Accepts or dismisses a profile proposal from an agent. Proposed capabilities arrive as "unknown". |
| `GET /orchestrator/models/{engine}` | Available models for the engine. |
| `GET /orchestrations` | List of orchestrations. |
| `GET /orchestrations/{id}` | One orchestration with its messages. |
| `GET /orchestrations/{id}/delegations/{did}` | One task with its full report. |
| `POST /orchestrations/{id}/compact` | Compacts the principal's conversation (§14). |
| `POST /orchestrations/{id}/new-conversation` | Starts a new principal conversation with summary. |
| `POST /orchestrations/{id}/plans/{plan_id}/cancel` | Cancels a pending plan (§15). |
| `DELETE /orchestrations/{id}` | Deletes the orchestration and its messages (pending versions become patches). |

An orchestration **does not freeze its profile**: a profile changed in settings applies on the next turn (`refresh_profile`). If the principal's engine changes, the client must confirm it (`409 principal_changed`).

`PUT /orchestrator/profile` and `POST /orchestrator/profiles` validate with `OrchestratorProfile.from_dict` and reject an invalid profile.

### 36. Orchestrator endpoint map

What the endpoints from section 35 and each module return:

| Method and path | Module | What it does |
|---|---|---|
| `POST /orchestrations/stream` | `routes/background.py` | One owner turn (creates the orchestration if needed). Accepts `kind` and `plan_action`. |
| `GET /orchestrations/{id}/events?after_seq=N` | `routes/background.py` | Reattach to a running turn from a sequence number. |
| `GET /orchestrations/{id}/attachments/{name}` | `routes/background.py` | File sent by the owner or the principal. |
| `POST /orchestrations/{id}/reports/{rid}/deliver` | `routes/background.py` | Deliver a pending report now. |
| `POST /orchestrations/{id}/delegations/{did}/stop` | `routes/orchestrator.py` | Stop a task (§23). |
| `GET /orchestrations/{id}/live` | `routes/orchestration_live.py` | Full "Live" view. |
| `GET /orchestrations/{id}/messages/{seq}` | `routes/orchestration_live.py` | Full text of a line. |
| `POST /orchestrations/{id}/team/questions/{qid}/answer` | `routes/orchestration_live.py` | Owner answers a team card. |
| `GET /orchestrations/{id}/export?format=html\|svg` | `routes/orchestration_live.py` | Export (§33). |
| `GET /conversations/{cid}/team` | `routes/conversation_team.py` | Subagents of a chat (read-only). |
| `GET /conversations/{cid}/team/tasks/{tid}/activity` | `routes/conversation_team.py` | Activity of a subagent. |
| `GET /orchestrator/versions/preview` | `routes/versions.py` | Preview for "multiple versions". |
| `POST /orchestrations/{id}/versions/{set}/apply` | `routes/versions.py` | Apply a version. |
| `POST /orchestrations/{id}/versions/{set}/discard` | `routes/versions.py` | Discard all versions. |
| `POST /tasks/handoff-preview`, `POST /tasks/relays`, `GET /tasks/relays/{rid}` | `routes/relays.py` | Relay between engines (§29). |
| `POST /chat/permission`, `POST /chat/cancel` | `routes/background.py` | Permissions and stop, also for the orchestrator. |
| `POST /client/log` | `routes/background.py` | Client log (sanitized lines). |

Routes called from MCP tools (`loro_delegate`, `loro_ask_principal`, `loro_team_*`, `loro_rate_delegation`, `loro_read_report`, `loro_propose_orchestrator_profile`) do not go over HTTP: the server reads them from the current turn (`mcp_grants`, §37).

### 37. How MCP tools reach the orchestrator

The `loro_*` tools used by agents are not HTTP calls. They are an MCP server that Loro starts for each turn (`mcp_grants`, `mcp_server.py`). The grant (`grant`) is prepared in `run_child` and filled as the agent calls tools:

- **Principal**: `mcp_grants.make_principal(grant)` puts into the turn `mcp_delegations` (from `loro_delegate`), `mcp_ratings` (from `loro_rate_delegation`), `mcp_questions` (from `loro_ask_user`), `mcp_attachments` (from `loro_send_file`), and valid executor ids. With `plan_only`, delegations are plan-only.
- **Executor**: `mcp_grants.make_executor(grant, oid, did)` binds its calls to its task. That is why `loro_ask_principal`, `loro_team_inbox`, `loro_team_note`, and `loro_team_decision` know which task they belong to.
- `loro_read_report` reads a full report by `delegation_id` when the text the principal saw was truncated.
- `loro_propose_orchestrator_profile` proposes a profile. Proposed capabilities arrive as "unknown" (`strip_proposed_capabilities`); only the owner confirms a "yes".

Summary of tools the principal can call:

| Tool | Who uses it | Effect |
|---|---|---|
| `loro_delegate` | principal | Proposes a task (validated like a text block). |
| `loro_rate_delegation` | principal | Rates a task: `bien`, `regular`, or `mal`. |
| `loro_team_status` | principal | Open questions, decisions to review, owner answers, and recent notes. |
| `loro_team_message` | principal | Writes to a running executor (max 5 writes per task). |
| `loro_close_decision` | principal | Closes a decision made without an answer, after reviewing it. |
| `loro_ask_user` | principal | Question card for the owner, with buttons. |
| `loro_read_report` | principal | Full report by `delegation_id`. |
| `loro_send_file` | principal | File for the owner (`[[SEND_FILE:…]]`). |
| `loro_propose_orchestrator_profile` | principal | Profile proposal for approval. |

Executor tools (`loro_ask_principal`, `loro_team_inbox`, `loro_team_note`, `loro_team_decision`) are described in §20.

### 38. Lifecycle of a task

```mermaid
stateDiagram-v2
    [*] --> Proposed: loro_delegate or text block
    Proposed --> Waiting: has unfinished after
    Proposed --> Plan: plan_first (display only)
    Plan --> Proposed: "Go ahead"
    Waiting --> Proposed: its after finished well
    Waiting --> NotStarted: an after did not finish well
    Proposed --> Rejected: no executor can (executor_unavailable)
    Proposed --> Launched: executor chosen, worktree created
    Launched --> Substituted: quota or session (quota_policy auto)
    Substituted --> Launched: new attempt (attempt + 1)
    Launched --> Stopped: owner stops it (stopped_by_owner)
    Launched --> Report: executor finishes
    Report --> Done: status done
    Report --> DoneProblems: done_with_problems
    Report --> NotDone: not_done
    Report --> PatchPending: conflicts saved (done_with_patch_pending)
    Launched --> Budget: exceeds quota cap (error budget)
    Done --> [*]
    PatchPending --> [*]: chaining continues; someone applies the patch
    NotDone --> [*]
    DoneProblems --> [*]
    Stopped --> [*]
    Budget --> [*]
    Rejected --> [*]
    NotStarted --> [*]
```

Notes on the diagram:

- `Launched → Report` goes through merging (batches) or directly (serial). In batches, merging decides whether the result is `done_with_patch_pending`.
- `Budget` does not lead to a relay: it is reported to the principal as a failure.
- `PatchPending` unblocks waiting tasks (`COMPLETED`), but the patch remains unapplied until someone applies it.

### 39. User view of an orchestration

What the owner sees on web and Android, in order:

1. **Principal's turn**: its response and the notice for each task it launched.
2. **Tasks**: each with its executor, engine, model, area and difficulty, whether it writes, its scope, selection reason, and status.
3. **Reports**: executor text, touched files, whether they went in or are in a patch, Loro's check, and scope warning.
4. **Waiting on you**: team question cards, executor permissions, undelivered reports, and decisions to review.
5. **Costs**: tokens and quota per agent and per task (§32).
6. **Versions**, if any: comparison and decision (§24).
7. **Export**: HTML report or SVG diagram (§33).

### 40. Consolidated pitfalls

1. **A pending patch is not applied.** Until someone applies it, the project does not have that change.
2. **A delegation block with `turn=` from another turn** is treated as text. Only the id Loro put in this turn's prompt counts.
3. **`Escribe` with any value other than "sí" or "no"** invalidates the entire block (it remains visible as text).
4. **A header after the body text** is not applied: it is warned once and the principal must rewrite the block (C-102).
5. **A task without `scope` does not run concurrently with another** that declares one (`plan_for` rejects it with a warning).
6. **Two tasks with the same `id`** reject the entire turn (`dependency_error`).
7. **`after` pointing to an id without a task** rejects the entire turn.
8. **An `after` cycle** rejects all tasks in the turn, not just those in the cycle.
9. **An executor's worktree cannot commit** to a sprint branch open in another folder.
10. **A merge conflict does not resolve itself.** It is left in `conflicts_dir` and the report says so.
11. **The check is not executed as text.** Only `test`, `lint`, or `build`, using the command detected by Loro.
12. **A failing reviewer does not block** the final response.
13. **An orchestration does not freeze its profile**: a settings change applies starting on the next turn.
14. **A manually edited profile** is flagged as an external change until the owner confirms it.
15. **A restart terminates running jobs.** Pending reports and versions survive; tasks do not resume.
16. **Unanswered decisions** do not count as resolved until the principal closes them.
17. **A quota or session failure** swaps executors only with `quota_policy = auto`. With `offer`, the owner decides.
18. **A per-task quota cap** stops the engine process and does not trigger a relay: the principal receives the failure with its cause.

### 41. What I could not fully verify

- **`_measure` and protected files** (`worktree_include.py`): I read the signature and docstring, not the full body of the protected check. This document says "protected" without listing the exact items.
- **Constants in `routes/orchestrator.py` (`stops`, `ctx.copies`, `foreground_board`)**: the names are there, but I did not read how they are populated in the foreground.
- **Capability check modules** (`capability_probe.py`, `OWNER_ONLY`): I only read how the orchestrator uses them (probe before a task), not their test suite.
- **Android clients in detail**: I confirmed the endpoints and the "re-read on notification" pattern in `LoroApiClient.kt`, not every screen.
- **`orchestration_export.py` and `orchestration_live.py`** (large size): I read docstrings, constants, and public function shapes, not the body of every report section.
- **`prompts.principal_instructions`**: I read the team and chain texts, not the full function (which builds the context block according to the profile).
- **`context_options.py`, `knowledge_context.py`, `engines.py`** (on which `principal_context`, `strip_title_blocks`, and internal Loro blocks depend): only names and usage from the orchestrator.

### 42. Glossary

- **Principal**: agent the owner talks to; decides and summarizes. See §3.
- **Executor**: agent from the roster that performs a task. See §2.3.
- **Task / delegation**: a concrete request from the principal to an executor (`Delegation`). See §2.2.
- **Round** (`round_no`): each loop iteration, including each link in a chain. Bounded by `max_rounds`.
- **Link**: batch of tasks in a chain (`after`) that starts when the previous one finishes. See §9.
- **Batch**: independent tasks executed concurrently in separate worktrees. See §5.
- **Worktree**: isolated Git folder for a task. See §30.
- **Pending patch**: changes from a task that did not enter the project and were saved for review. See §30.2.
- **Scope** (`scope`): file paths a task declares as its own. See §30.3.
- **Check** (`verification`): the command the principal asks to verify, which Loro runs on its own. See §8.3.
- **Final review** (ORQ-D): read-only reading of the change when closing the turn. See §10.
- **Relay**: replacing an agent (principal or executor) with another engine when the first runs out of quota or session. See §3.3.
- **Team board**: notes and questions among agents in an orchestration. See §20.
- **"Waiting on you" card**: something needing the owner (question, permission, or undelivered report).
- **Second opinion / committee / multiple versions**: review or comparison turns. See §24 and §25.
- **Plan** (task 73): list of tasks the owner approves before execution. See §15.
- **Quota cap** (task 71): quota limit per task or per orchestration. See §32.3.
- **Skill**: value from 1 to 5 for an executor in an area. See §2.3 and §34.

### 43. Index of cited tasks and decisions

Codes appearing in the code and in this document, with the topic they cover. Useful for locating the origin of each rule:

| Code | Topic | Section |
|---|---|---|
| ORQ-01 | Team permission ceiling | §2.3 |
| ORQ-04 | Background work | §26 |
| ORQ-05 | Executor time limit | §3.3 |
| ORQ-13 | Second opinion and committee | §25 |
| ORQ-D | Final review | §10 |
| ORQ-VISTA, ORQ-VISTA-2 | "Live" view and titles | §28 |
| C-34 | Scopes between running tasks | §5.1 |
| C-43 | Three-way merge | §30.2 |
| C-44 | Owner question cards | §3.3 |
| C-46 | Principal changes in review | §10 |
| C-47 | Files sent by the principal | §12.3 |
| C-48 | Principal continuity and compaction | §14 |
| C-49 | Loro check | §8.3 |
| C-51 | Per-batch summary | §32.4 |
| C-52 | Broad scopes | §30.3 |
| C-53 | Read-only principal | §23 and §37 |
| C-55 | Capability probe | §4 |
| task 58 | Export | §33 |
| C-64 | Stopping a task | §23 |
| task 68 | Task status | §8.2 |
| task 71 | Quota budget | §32.3 |
| C-75 | Requested executor blocked | §4 |
| C-76 | Network and browser for tests | §3.3 |
| C-94 A | Pending patch status | §5.1, §8.2 |
| C-102 | Late headers | §7.1 |
| C-103 | Suites in the check | §8.3 |
| C-105 | Shared queue | §27 |
| CAP-2, CAP-8, CAP-9, CAP-13, CAP-26, CAP-28, CAP-29 | Conversation list, view, team, quota, and simple setup | §18, §19, §20 |
| REV-043, REV-066 | Report header and pending delivery | §8.4, §26 |
| SUB-1 | Chat subagents | §28 |
| 70, 72, 73, 74 | Team history, permissions, plan, and chaining | §34, §22, §15, §9 |

### 44. Status of this document

Document written by reading the orchestrator code. Most statements come from docstrings and function bodies; what could not be confirmed, or was only partially read, is listed in section 41. No tests were run: this is a reading document.



---
# 4. Shared knowledge, MCP server, projects, and automation

Technical chapter on Loro (formerly VoxNode). Describes the code as it exists in `server/loro_api` as of the writing date (2026-12-14). Each section cites the real files; when something could not be verified in the code, it is explicitly stated.

Conventions: file paths are relative to `server/loro_api/` unless stated otherwise. `data_dir` is Loro's data folder (`~/Library/Application Support/Loro` on macOS).

### Table of Contents

1. [Scope and chapter map](#1-scope-and-chapter-map)
2. [Shared memory](#2-shared-memory) — `knowledge_store.py`, `knowledge_service.py`, `knowledge_context.py`
3. [Skills: discovery and reading](#3-skills-discovery-and-reading) — `skills.py`, `skill_discovery.py`
4. [Built-in skills](#4-built-in-skills) — `builtin_skills.py`, `builtin_skills/`
5. [Saved prompts](#5-saved-prompts) — `prompt_store.py`
6. [Memory, skills, and prompts routes](#6-memory-skills-and-prompts-routes) — `routes/knowledge.py`
7. [Built-in MCP server](#7-built-in-mcp-server) — `mcp_server.py`
8. [`loro_*` tools: full catalog](#8-loro_-tools-full-catalog) — `mcp_server.py`, `mcp_tools.py`
9. [Per-turn grants, scopes, and permissions](#9-per-turn-grants-scopes-and-permissions) — `mcp_grants.py`
10. [Tool configuration and project actions](#10-tool-configuration-and-project-actions) — `mcp_config.py`
11. [Tools and updates routes](#11-tools-and-updates-routes) — `routes/tools.py`
12. [Third-party MCP servers](#12-third-party-mcp-servers) — `mcp_discovery.py`, `external_mcp.py`
13. [Projects and workspace](#13-projects-and-workspace)
14. [Git](#14-git)
15. [Automation: scheduled tasks](#15-automation-scheduled-tasks)
16. [Owner notifications](#16-owner-notices)
17. [Activity](#17-activity)
18. [Voice](#18-voice)
19. [Initial setup and diagnostics](#19-initial-setup-and-diagnostics)
20. [Subagents, copies, and modules without their own chapter](#20-subagents-copies-and-modules-without-their-own-chapter)
21. [What remained unclear](#21-what-remained-unclear)

---

### 1. Scope and chapter map

This chapter covers how Loro stores and delivers knowledge to agents (memory, skills, prompts), how it exposes its own tools over MCP, how it manages projects and their workspace, and how it automates tasks and notifies the owner.

```mermaid
flowchart LR
    subgraph Owner
      W[Web / Android]
    end
    subgraph Loro Server
      R[routes/*.py] --> KS[KnowledgeService]
      KS --> KST[(knowledge.sqlite3)]
      KS --> SK[skills.py / skill_discovery.py]
      KS --> KC[knowledge_context.py]
      R --> MG[McpGrants]
      MG --> MT[mcp_tools.run_tool]
      MT --> KS
      MT --> OR[orchestrator / team_talk]
    end
    subgraph Agent in turn
      E[Engine: Claude, Codex, OpenCode] --> MCP[mcp_server.py<br/>stdio process]
    end
    KC -- context block --> E
    MCP -- POST /mcp/call + turn token --> R
    W --> R
```

Flow of an MCP tool call:

```mermaid
sequenceDiagram
    participant A as Agent (engine)
    participant M as Loro MCP (mcp_server.py)
    participant S as Server (routes/tools.py)
    participant T as mcp_tools.run_tool
    A->>M: tools/call (JSON-RPC over stdin)
    M->>S: POST /mcp/call + X-Loro-Run (turn token)
    S->>S: mcp_grants.get(token) → turn grant
    S->>S: tool disabled? (mcp_disabled_tools / grant.disabled_tools)
    S->>T: run_tool(grant, tool, args, ...)
    T-->>S: text or ToolError
    S-->>M: {text, is_error}
    M-->>A: result.content (JSON-RPC)
```

---

### 2. Shared memory

Memory is a collection of short statements ("how to restart X", "the owner prefers Y") shared across all engines. It lives in `data_dir/knowledge.sqlite3` (the path is set in `server.py:215`), never in the repository. Agents can only **propose**; a proposal stays pending until the owner approves it.

#### 2.1 `knowledge_store.py`

**Purpose:** SQLite store for memories, memory proposals, skill settings, skill sources, and skill proposals.

**Key constants**

| Constant | Value | Meaning |
|---|---|---|
| `SCHEMA_VERSION` | 3 | schema version (`PRAGMA user_version`) |
| `SCOPES` | `general`, `project` | scope of a memory |
| `CATEGORIES` | `entorno`, `trampa`, `preferencia`, `decision`, `ubicacion`, `otro` | required category when proposing |
| `STATUSES` | `active`, `pending`, `discarded` | status of a memory |
| `MAX_TEXT` | 2000 | maximum characters for a memory |
| `MAX_TITLE` | 120 | maximum characters for a title |
| `MAX_SKILL_CONTENT` | 50,000 | maximum characters for a skill |
| `SIMILAR_THRESHOLD` | 0.6 | similarity threshold (see `similarity`) |
| `DISMISSED_MEMORY_DAYS` | 14 | days a dismissed memory remains blocked for new proposals |
| `TURN_MEMORY_LIMIT` | 12 | maximum memories considered for a turn, before the character budget |

**Key functions and classes**

- `similarity(a, b)`: maximum of word overlap (Jaccard) and `difflib` ratio over the first 1,500 characters. No embeddings.
- `words(text)`: words of 3 or more letters excluding stop words.
- `default_title(text)`: first line trimmed to 80 characters.
- `project_key(path)`: normalizes a folder to the repository root (walks up looking for `.git`). That way a subfolder shares memory with its project.
- `_refuse_links(path, boundary)`: refuses to write a skill if the folder or file is a symlink (even a broken one) or if it lies outside its allowed folder.
- `KnowledgeStore`: main class. Methods:
  - `initialize()`: creates or migrates the schema (see below). Before migrating, it calls `db_backup.backup_before_migration`. If the database has a schema newer than `SCHEMA_VERSION`, it raises `RuntimeError`.
  - `_validate(text, scope, project, category, title)`: rejects empty values, overly long texts, invalid scope or category, missing project for project scope, and **any text that looks like a secret** (uses `handoff.redact_secrets`).
  - `entries(status, project)`: memories visible to a project (general plus those of that project, or all if `project` is `None`).
  - `applicable(project, query, limit)`: memories for a turn, ordered by overlap with the query, then project-scoped ones, then most recent.
  - `similar(text, project, exclude)`: active memories with similarity ≥ 0.6.
  - `add(text, scope, ..., pending=False)`: inserts; if `pending`, calls `_check_not_repeated` first.
  - `_check_not_repeated`: rejects a proposal similar to a pending one, or to one dismissed within the last 14 days.
  - `update(entry_id, **changes)`: edits and bumps `version`. If the title was the automatic one, recalculates it from the new text.
  - `approve(entry_id, keep_both, **changes)`: activates a proposal. If `replaces_id` points to an active memory and `keep_both` was not requested, it **updates that memory** and discards the proposal (no silent duplicates are created).
  - `discard(entry_id)`: marks `discarded`.
  - `pending_counts(project)`: counts pending memories and skills with `COUNT(*)`, without reading rows (used by the activity badge, C-71).
  - Skill settings and sources: `skill_enabled`, `set_skill_enabled`, `skill_sources`, `add_skill_source`, `remove_skill_source`.
  - Skill proposals: `propose_skill`, `get_skill_proposal`, `skill_proposals`, `discard_skill_proposal`, `approve_skill_proposal`.
  - `skill_path(name, scope, project, general_dir)`: path of the skill. Project: `<root>/.agents/skills/<name>/SKILL.md`. General: `data_dir/skills/<name>/SKILL.md`.
  - `import_memories(memories, project)`: adds those that do not exist (compares exact text against active ones).
- `KnowledgeError(ValueError)`: validation error with a safe message to display (in Spanish, via `i18n.t`).

**SQLite schema** (`knowledge.sqlite3`)

| Version | What it adds |
|---|---|
| 0 → 1 | tables `entries` (id, scope, project, category, title, text, status, origin, source_engine, source_conversation_id, replaces_id, version, created_at, updated_at), index `entries_scope`, `skill_settings` (skill_id, enabled), `skill_sources` (path) |
| 1 → 2 | table `skill_proposals` (id, name, description, content, scope, project, origin, source_memory_id, status pending/created/discarded, path, timestamps) |
| 2 → 3 | `skill_proposals.retire_ids` (IDs of memories to retire when creating the skill) and `overwrite` (0/1) |

`skill_backups/` folder next to the database: backup of the previous `SKILL.md` when a proposal overwrites an existing skill.

**Flow of an agent-proposed memory**

```mermaid
flowchart TD
    A[Agent: loro_propose_memory or ASCII marker] --> V{Valid?<br/>text, scope, category, no secrets}
    V -- no --> X[Rejected: ToolError or marker ignored]
    V -- yes --> D{Similar to pending<br/>or dismissed within 14 days?}
    D -- yes --> X
    D -- no --> P[(entries, status=pending)]
    P --> U[Owner reviews on web or Android]
    U -- approve --> S{replaces_id active?}
    S -- yes --> UP[Existing memory is updated]
    S -- no --> AC[status=active]
    U -- discard --> DC[status=discarded]
```

#### 2.2 `knowledge_service.py`

**Purpose:** facade used by chat and relay runs. Decides whether a turn receives the full context block or just a reminder, collects proposals from the agent's response, and handles export and import.

**Class `KnowledgeService(store, data_dir)`** (instance in `server.py:221`):

- `general_skill_dirs()`: `data_dir/skills` plus any folders registered by the owner.
- `skills(project)`: `skill_discovery.discover(...)` with the enabled settings.
- `find_skill(skill_id, project)`: looks up by ID.
- `memory_budget(project)`: how much of the shared budget is used by a project's memories. Returns `budget` (1500), `total`, `used`, `fits`, `left`.
- `context_for_turn(engine, conversation_id, workdir, query, turn_id, mcp, knowledge, proposals)`: returns `(block, key)`.
  - Builds a template with a placeholder turn ID (`"0"*16`) and computes its SHA-256 hash.
  - If that conversation already received **the exact same** template (`_delivered`), returns only a one-line reminder with the current turn ID. That way turns do not repeat the whole block.
  - If anything changed, or it is new, returns the full block with the turn ID.
  - Any exception returns `("", "")` ("knowledge must never break a turn").
- `delivered(engine, conversation_id, key)`: confirms delivery after a successful turn.
- `forget(engine, conversation_id)`: forgets delivery (the next turn receives the full block).
- `take_proposals(...)`: reads `[[LORO:memory …]]` markers from the response, saves them as pending, and returns the saved ones along with their similar entries.
- `take_skill_proposals(...)`: same for `[[LORO:skill …]]`.
- `export(project)`: active memories (text, title, category, scope, without project) and skills with the body without front matter, with secrets redacted (`redact_secrets`).
- `import_file(memories, skills, project)`: memories are added directly (`import_memories`); **skills arrive as proposals** ("agents follow what a skill says"). Counts added, proposed, and skipped.

#### 2.3 `knowledge_context.py`

**Purpose:** build the context block prepended to the user's message, and read proposals back from the agent's response.

**Delimiters:** `[[LORO:contexto]]` … `[[/LORO:contexto]]`. The block goes after the system wrapper and before the message; histories hide it with `strip_context`.

**Budget:** `DEFAULT_BUDGET = 1500` characters of memories per turn. `fit_memories` takes memories in priority order; one that does not fit is **skipped, not truncated**, and subsequent ones can still fit.

**Key functions**

- `memory_text(entry)`: single-line text without double spaces (what the budget counts).
- `build_context(entries, skills, turn_id, budget, mcp, knowledge, proposals)`: assembles the block. Depending on the mode:
  - With **MCP**: memories that do not fit are listed as title and ID, to be read with `loro_read_memory`; skills as `name (id): description` for `loro_read_skill`; the invitation to propose mentions `loro_propose_memory` and `loro_propose_skill`.
  - **Without MCP** (e.g., Antigravity, or when MCP failed): full memories within the budget; skills by name, description, and **file path**; proposing is done with text markers at the end.
  - `knowledge` = `all` | `memories` (no skills) | `titles` (titles only) | `none`. `proposals=False` removes the invitation.
  - Always includes the invitation to propose, "even if there is no knowledge", because otherwise no one would ever start filling the memory.
- `extract_all_proposals(response, turn_id)`: reads the trailing markers from the response. Only accepts blocks whose `turn` matches the current turn; discards blocks containing `[[LORO` inside or inside an unclosed code block. Returns `(clean response, memories, skills)`.
- `extract_proposals(...)`: legacy wrapper that only returns memories.
- `strip_context(text)`: strips context blocks, the title request, and legacy markers (`legacy_markers.normalize`) from a saved message.
- `title_request(turn_id)` and `extract_title(response, turn_id)`: in a new conversation, the agent is asked for a title of up to 8 words at the end of the response; it is parsed and removed from the visible response. Maximum 80 characters.
- `progress_request()`: asks to narrate during long tasks (one line every few steps).
- `read_only_request(turn_id)` and `extract_needs_write(response, turn_id)`: in a read-only turn (C-32, project busy with another job), the agent must state whether it needs to modify files, using the `[[LORO:needs_write turn=…]]` marker.

**Pitfalls**

- If the block does not change, the agent **does not receive it again**: only the reminder with the turn ID. That is why proposal markers must carry the turn ID from the reminder, not a made-up one.
- Delivery tracking lives **in memory**. After a server restart, each conversation receives the full block once (the safe side).
- A proposal marker with a `turn` different from the turn's ID is silently discarded.

#### 2.4 Related tests

Memory and context tests live in `server/tests/` (they were not read in this chapter; the exact list has not been verified).

---

### 3. Skills: discovery and reading

A skill is a folder containing a `SKILL.md` whose YAML-like front matter has `name` and `description`. Loro **does not copy or install** skills when discovering them: it only lists and delivers them.

#### 3.1 `skills.py`

**Purpose:** find existing skills without copying anything (design section 4.5, according to the docstring).

**Constants:** `PROJECT_SKILL_DIRS = (".agents/skills", ".claude/skills")`; `MAX_SKILL_BYTES = 200_000` (larger files are ignored).

**Classes and functions**

- `Skill` (immutable dataclass): `id`, `name`, `description`, `path`, `scope` (`project` | `general`), `enabled`. `as_dict()` for the API.
- `skill_id(path)`: the first 12 characters of the SHA-256 of the **real** path. An ID changes if the file is moved.
- `parse_front_matter(text)`: reads `key: value` from the front matter; supports indented continuation lines. Strips quotes.
- `body(text)`: the content without front matter.
- `_scan(root, scope, seen, out)`: looks for `root/SKILL.md` or `root/*/SKILL.md`. Resolves symlinks (`resolve()`) and avoids duplicates by real path.
- `discover(project, general_dirs, enabled)`:
  1. Scans the project (`.agents/skills`, `.claude/skills`).
  2. Scans the general folders. **A project skill overrides a general one with the same name.**
  3. Applies the enabled setting by ID.
- `read_skill(skill)`: reads the text.

**Pitfalls**

- The default name is the folder name if the front matter has no `name`.
- A `SKILL.md` larger than 200 KB is ignored without warning.
- The ID depends on the path: if the owner moves a skill's folder, the enabled setting and any saved link stop matching.

#### 3.2 `skill_discovery.py`

**Purpose (C-99):** search for skills made by others across public sources, display a detail view with local analysis, and turn the chosen one into a skill **proposal**. Nothing is installed here.

**Sources** (verified, according to the docstring, on 2026-12-13):

- `claudeskills.info` (`/api/v1/search?q=…&limit=15`).
- GitHub repository search with `topic:claude-skills`, sorted by stars.
- skills.sh **was discarded**: its official API requires a Vercel token and its `robots.txt` requests not using `/api/`.

**Key functions**

- `default_fetch(url)`: `urllib` with a 10 s timeout and a 200 KB cap. It is the only function that performs network I/O; tests replace it.
- `search(query, fetch, sources)`: queries the sources **in parallel** (one thread per source). A failing source does not hide the others: it appears in `failed`. Sorted by stars.
- `analyze(text)`: only **reads the text** and flags: `shell` (terminal commands), `deletes` (deletions), `reads_secrets` (key env vars, `~/.ssh`, `.env`…), `injection` (phrases like "ignore previous instructions", in English and Spanish), `hosts` (referenced domains), `allowed_tools`, `scripts`.
- `detail(candidate, fetch)`: downloads `SKILL.md` **only** from `raw.githubusercontent.com` (`_check_raw_url` rejects other hosts), checks the size, and attaches repository health.
- `repo_facts(owner, repo, fetch)`: queries `api.github.com/repos/{owner}/{repo}` and warns with `warnings`: `archived`, `no_license`, `fork`, `stale` (no changes in over 365 days). Validates that owner and repo are safe names.
- `install_proposal(candidate, content)`: derives name (normalized to lowercase and hyphens), description, and origin tag `community:<source>:<ref>`.

**Flow of a third-party skill**

```mermaid
sequenceDiagram
    participant D as Owner (web/Android)
    participant S as routes/knowledge.py
    participant SD as skill_discovery
    participant ST as KnowledgeStore
    D->>S: GET /knowledge/discover?q=...
    S->>SD: search (sources in parallel)
    D->>S: POST /knowledge/discover/detail
    S->>SD: detail → SKILL.md + analyze + repo_facts
    D->>S: POST /knowledge/discover/install
    S->>SD: detail again (does not trust what the client sent)
    S->>ST: propose_skill (pending, origin community:…)
    D->>S: POST /knowledge/skill-proposals/{id}/approve
```

**Pitfalls**

- The detail view downloads the text again when installing (does not trust the client).
- The analysis is heuristic: a `false` does not guarantee that the skill is safe.

---

### 4. Built-in skills

#### 4.1 `builtin_skills.py`

**Purpose:** writes into the general skills folder the ones bundled inside the app. Today there is only one: `loro-para-agentes`, which explains how an agent works inside Loro.

**Function `install(data_dir, source=BUILTIN_DIR)`** (called in `server.py:222` on startup):

- For each `builtin_skills/*/SKILL.md`:
  - If the destination is a symlink, skips it.
  - If the destination exists and its hash **matches the one the app wrote last time** (state in `data_dir/builtin_skills.json`), it **updates** it with the new text.
  - If the destination exists and was **edited by the owner** (hash differs from the last write), it **leaves it as is**.
  - If the destination does not exist but the name is in the state, the owner **deleted it on purpose**: it is not recreated.
  - If it does not exist and there is no state, it creates it.
- Never raises exceptions: each failure is logged as a warning.

**Pitfall:** if the owner deletes the file and a later version of the app changes the skill, it **does not** come back. To restore it, delete the entry from the state in `builtin_skills.json`.

#### 4.2 `builtin_skills/loro-para-agentes/SKILL.md`

A single 94-line file (about 16 KB). Explains to an agent how Loro is used: `loro_*` tools, delegation, scopes, memories and skills, text markers without MCP, permissions, and known pitfalls. Its full content was not read in this chapter: this summary is based on its name and the description used to list it.

---

### 5. Saved prompts

#### 5.1 `prompt_store.py`

**Purpose:** reusable prompts shared by the web client and Android. Lives in `data_dir/prompts.sqlite3` (`server.py:217`).

**Table `prompts`:** `id` (16 hex characters), `title`, `content`, `project` (empty string = global), `created_at`, `updated_at`.

**Rules**

- Content required, maximum 20,000 characters. Title optional (if missing, derived from the first line), maximum 120 characters. Project maximum 300 characters.
- `list(project)`: global ones plus those of that project (project ones first); without a project, all.
- `update(id, title, content, project)`: if `project` is `None`, keeps the previous project.
- `delete(id)`: hard delete.

**Pitfall:** the client always sends the full title and content; there is no partial update.

---

### 6. Memory, skills, and prompts routes

File: `routes/knowledge.py` (445 lines). Registered with `register(app, ctx)`.

**Internal helpers worth knowing**

- `_existing_or_default(project)` (C-79): if the folder no longer exists (copy from an old task, deleted project), knowledge **reads** use the default folder; writes keep the requested folder.
- `_checked_project(project)`: a project sent by the client must be **opened by the owner** (`ensure_registered_project`), so that a skill never ends up in another project's folder (ORC-11).
- `_may_install(request)`: installing a third-party MCP server from a device requires the same switch as the remote terminal.

#### 6.1 Endpoints

| Method | Route | What it does |
|---|---|---|
| GET | `/commands` | Slash commands available for an engine (includes saved prompts). |
| POST | `/commands/cancel` | Cancels running local commands (kills the shell and what it spawned). |
| POST | `/commands/run` | Runs a local slash command. `/tests`, `/lint`, and `/run` from a device require the remote terminal (REV-045). Saves recipe trust. |
| GET | `/prompts?project=` | Lists saved prompts for a project. |
| POST | `/prompts` | Creates a prompt. |
| PUT | `/prompts/{prompt_id}` | Updates title, content, and project. 404 if not found. |
| DELETE | `/prompts/{prompt_id}` | Deletes a prompt. 404 if not found. |
| GET | `/knowledge?project=` | Full view: active memories, proposals, skills, skill proposals, sources, budget. |
| GET | `/knowledge/export?project=` | Exports memories and skills (with secrets redacted) as JSON `loro_knowledge: 1`. |
| POST | `/knowledge/import` | Imports memories (added directly) and skills (arrive as proposals). |
| POST | `/knowledge/memories` | Creates a memory. Without `force`, if similar ones exist returns `{created: false, similar}` so the client can offer to update. |
| PATCH | `/knowledge/memories/{entry_id}` | Edits text, title, category, scope, or project. |
| POST | `/knowledge/memories/{entry_id}/approve` | Approves a proposal. Accepts changes and `keep_both`. Records the `memoria_aprobada` metric. |
| DELETE | `/knowledge/memories/{entry_id}` | Discards. If it was pending, records `memoria_descartada`. |
| GET | `/metrics?days=` | Counts of relays, quota rejections, delegations, and proposals (without content). `days` between 1 and 365. |
| GET | `/knowledge/discover?q=` | Searches third-party skills in public sources. Nothing is installed. |
| POST | `/knowledge/discover/detail` | Skill detail: full text, front matter, analysis, and repository health. |
| POST | `/knowledge/discover/install` | Re-downloads the skill and leaves it as a pending **proposal**. |
| GET | `/knowledge/mcp/discover?q=` | Searches MCP servers in the official registry. Read-only. |
| POST | `/knowledge/mcp/detail` | MCP server detail (what it runs, keys it asks for, repository health). |
| GET | `/knowledge/mcp/installed` | Installed third-party servers, with which keys are set (never their values). |
| POST | `/knowledge/mcp/install` | Installs a server **disabled**. Requires `confirmed` and install permission. Logs audit event `mcp_install`. |
| POST | `/knowledge/mcp/{server_id}/enable` | Enables or disables a server for a project or for all. |
| POST | `/knowledge/mcp/{server_id}/keys` | Saves or deletes key values. |
| DELETE | `/knowledge/mcp/{server_id}` | Uninstalls a server and its keys. |
| POST | `/knowledge/skill-proposals` | Proposes a skill (from a memory or manually). |
| POST | `/knowledge/skill-proposals/{proposal_id}/approve` | Writes the approved `SKILL.md`. Records `skill_creada`. |
| DELETE | `/knowledge/skill-proposals/{proposal_id}` | Discards a skill proposal. |
| GET | `/knowledge/skills/{skill_id}?project=` | Reads a skill with its content. |
| PUT | `/knowledge/skills/{skill_id}` | Enables or disables a skill. |
| POST | `/knowledge/skill-sources` | Registers an additional general skills folder (must exist). |
| DELETE | `/knowledge/skill-sources?path=` | Removes a registered folder. |

**Pitfalls in these routes**

- `/commands/run` lives in this file even though it is not knowledge: it is the bridge for slash commands.
- `POST /knowledge/memories` can return **200 with `created: false`** instead of creating. The client must check that field.
- `approve` on a memory without an active `replaces_id` returns the newly activated memory; with an active `replaces_id`, it returns the **updated** memory and the proposal is discarded.
- `PUT /knowledge/skills/{id}` only toggles whether it is enabled; it does not create anything.

---

### 7. Built-in MCP server

#### 7.1 `mcp_server.py`

**Purpose:** Loro's MCP server. An engine starts it **for each turn** as a `stdio` process with `Loro --mcp-stdio <grant.json>` (in dev, `python main.py --mcp-stdio …`; with pip, `python -m loro_api --mcp-stdio …`; see `mcp_grants.mcp_command` and `launch.server_command`).

**Design:** dependency-free, newline-delimited JSON-RPC 2.0 over stdin/stdout. **It stores no data and writes nothing**: each call is forwarded to `POST /mcp/call` on the server with the turn token. Nothing other than JSON-RPC may be written to stdout.

**Constants:** `PROTOCOL_VERSION = "2025-06-18"`. `TOOLS`: list of 24 definitions.

**Key functions**

- `load_grant(path)`: reads the grant (local URL and token). If anything is missing, raises `GrantError`.
- `call_server(grant, tool, arguments)`: `POST {url}/mcp/call` with header `X-Loro-Run`. Timeout: **920 s** for `loro_project_action` (actions can take minutes) and **20 s** for everything else. With local HTTPS it uses an unverified context (expected self-signed certificate).
- `handle(message, grant)`: handles `initialize` (returns `serverInfo.name = "loro"`), `ping`, `tools/list` (removes tools disabled by the grant and language), and `tools/call`. Messages without `id` are notifications and receive no reply.
- `serve(grant_path)`: stdin read loop. A line that is not JSON returns error `-32700`.

**Pitfalls**

- A network error returns text ("Loro is not responding") with `isError` instead of crashing: the agent sees it as a tool failure.
- `tools/list` depends on `grant["disabled"]`, which the server writes **before** starting the engine (see section 9). A role change after startup is not reflected.

---

### 8. `loro_*` tools: full catalog

There are **24 tools**. Their definitions (name, description, and parameters) are in `mcp_server.TOOLS`; their execution in `mcp_tools.run_tool`; their titles in `mcp_config.TOOL_TITLES` (Spanish, and English in `TOOL_TITLES_EN`).

"Who" indicates who sees them. Tools hidden by the grant (`PRINCIPAL_ONLY_TOOLS`, `EXECUTOR_ONLY_TOOLS`, `NOT_FOR_EXECUTORS`) **do not appear** in `tools/list`, and the server also rejects them if called anyway.

#### 8.1 Knowledge (all turns)

| Tool | Parameters | What it does | Scope and permissions |
|---|---|---|---|
| `loro_list_knowledge` | `query` (opt.) | Searches memories (up to 20) and enabled skills for the project. Returns **IDs**, not content. | Memories for that project and general ones. |
| `loro_read_memory` | `id` (req.) | Reads a full memory. | Only active memories visible to the project. |
| `loro_read_skill` | `id` (req.) | Reads a full skill (max 30,000 characters; warns if truncated). | Only enabled project or general skills. |
| `loro_propose_memory` | `text` (≤2000), `scope` (`project`/`general`), `category` (req.), `replaces_id` (opt.) | Proposes a memory. Stays **pending** until the owner approves it. If `replaces_id` is visible, the proposal aims to replace it. | Propose only; modifies nothing. |
| `loro_propose_skill` | `name`, `description`, `content`, `scope` (req.); `memory_ids` (list), `update_existing` (bool) | Proposes creating a skill. Nothing is created: the owner reviews content, scope, and path. `memory_ids` are memories to retire if the owner creates the skill; `update_existing` allows overwriting one with the same name (with a backup). | Propose only. |
| `loro_propose_orchestrator_profile` | `name` (req.), `summary`, `profile` (object) | Proposes an orchestrator profile (principal, team, decision mode, fallbacks). Never overwrites the active profile or confirms capabilities. Triggers an owner notification. | **Hidden from executors.** |

#### 8.2 Orchestration: principal only

| Tool | Parameters | What it does |
|---|---|---|
| `loro_delegate` | `instruction` (req., ≤8000), `title` (≤80), `executor`, `reason` (≤300), `area` (enum: interfaz, codigo-complejo, codigo-sencillo, comandos, revision, pruebas, documentacion, investigacion, refactor), `difficulty` (baja/media/alta), `writes` (bool), `required_capabilities`, `scope` (list of paths), `continues`, `verification` (≤600), `constraints` (≤600), `id` (≤32), `after` (IDs, ≤10) | Assigns work to an executor. Loro launches it when the principal's response finishes. `after` makes the task wait for others from the same turn (no cycles: only IDs of earlier tasks are allowed). In plan mode it is added to the plan without running. Warns if `scope` covers entire folders. |
| `loro_read_report` | `delegation_id` (req.), `from` (integer ≥0) | Reads an executor's full report, in chunks of 8,000 characters. |
| `loro_team_status` | — | Status of each background executor, open questions, notes, and decisions pending review (read-only). |
| `loro_team_message` | `delegation_id`, `text` (≤300) | Messages a running executor. The principal has 5 sends per delegation, counting both messages and answers to executor questions. |
| `loro_close_decision` | `decision_id` (req.), `note` (≤300) | Closes a decision made by an executor without a reply. |
| `loro_rate_delegation` | `delegation_id`, `rating` (`bien`, `regular`, `mal`) (req.), `reason` (≤200) | Rates a reviewed task. The owner does not see this. |
| `loro_ask_user` | `question` (req., ≤300), `options` (≤8, ≤120 chars each), `multi_select`, `recommended` (must match an option exactly), `allow_free_text` | Asks the owner with a card (web, phone, and live mode). Maximum **4 questions per turn**. The turn must end afterwards. |

#### 8.3 Orchestration: executors only

| Tool | Parameters | What it does |
|---|---|---|
| `loro_ask_principal` | `question` (req., ≤500), `options` (≤4, ≤120 chars), `why` (req.: `scope`, `design`, `destructive`, `ambiguous`) | Asks the principal only for a blocking decision. Non-blocking: the executor continues and reads the answer with `loro_team_inbox`. Maximum 5 per task (per description). |
| `loro_team_note` | `text` (req., ≤300) | Leaves a note on the team board (changed signature, file not to touch). Maximum 5 per task. |
| `loro_team_inbox` | — | Everything received since the last read: answers, messages from the principal, notes from others. Non-blocking. |
| `loro_team_decision` | `question_id`, `chosen` (req., ≤300), `files` (≤10) | Records the option chosen for an unanswered question, along with the touched files. |

Team tools go through `_team_tool`, which takes **who is speaking and for which task from the grant**, never from the arguments. An executor cannot write into another orchestration or impersonate another task.

#### 8.4 Git, project, relay, and utilities

| Tool | Parameters | What it does | Permissions |
|---|---|---|---|
| `loro_git` | `action` (req.: `status`, `diff`, `commit`, `branch`, `merge`, `push`), `message` (commit, ≤500), `files` (relative paths), `branch`, `confirm_risky` | Safe Git in the turn's repository. Blocks secrets and temp files (`.env`, keys, `__pycache__`…). `merge` and `push` require `confirm_risky=true`. | Writes not allowed in read-only turns. `push` only if the mode allows publishing. With "ask first", prompts the owner with a card. |
| `loro_project_action` | `action` (req.: `lint`, `test`, `build`, `deploy`), `confirm_risky` | Runs the project's official action (recipe from `.loro.json` or autodetection). Returns the last 35 lines. | Blocked in read-only. `deploy` requires publish permission and `confirm_risky`. With "ask first", prompts with a card. |
| `loro_previous_conversation` | `cursor` (integer ≥0) | On a relay, reads the previous conversation in pages of 6 messages, with secrets redacted. | Only if the turn continues a previous conversation. |
| `loro_send_file` | `path` (req.) | Attaches a server file to the turn's result (phone or web). Relative paths resolve from the turn's folder. | Goes through the download rules (`extract_send_files`). |
| `loro_search_conversations` | `query` (req.), `limit` (1–10) | Searches conversations **in the same project** by keyword. | Never from another project. |
| `loro_server_status` | — | Available engines and remaining quota for those that have quotas. | Read-only. |
| `loro_report_progress` | `message` (req., ≤180), `level` (`milestone` or `warning`) | Sends a plain-language milestone to be read aloud in live mode. Milestones are rate-limited to **one every 10 s**; warnings are not. | Only visible in live mode; no paths or code. |

#### 8.5 Notes on the catalog

- The 24 tools match across `mcp_server.TOOLS`, `mcp_config.TOOL_TITLES`, and `mcp_config.TOOL_TITLES_EN`. If a tool is added, all three must be updated (the titles are what the tools screen displays).
- Team and orchestration tools enforce their limits with description text; the exact numeric limits are enforced in `team_talk.py` and `orchestrator/`, which were not read in this chapter.
- `loro_propose_skill` exposes `memory_ids` and `update_existing` to the client; internally they are mapped to `source_memory_ids` and `overwrite`.

---

### 9. Per-turn grants, scopes, and permissions

#### 9.1 `mcp_grants.py`

**Purpose:** each engine turn receives a **grant** that binds every MCP call to its engine, conversation, project, task, and role. The token is random and lives in a 0600 file, never on the command line.

**Key constants**

| Constant | Value | Meaning |
|---|---|---|
| `GRANT_TTL_SECONDS` | 6 h | safety net if a turn never reports finishing |
| `ENGINE_TOOL_WAIT_SECONDS` | 930 s | how long the engine waits for a tool (longer than the longest action, 900 s) |
| `TURN_MARGIN_SECONDS` | 60 s | margin for a tool to finish before the turn is cut off |
| `PRINCIPAL_ONLY_TOOLS` | 7 tools | `loro_ask_user`, `loro_team_message`, `loro_close_decision`, `loro_delegate`, `loro_rate_delegation`, `loro_read_report`, `loro_team_status` |
| `EXECUTOR_ONLY_TOOLS` | 4 tools | `loro_ask_principal`, `loro_team_note`, `loro_team_inbox`, `loro_team_decision` |
| `NOT_FOR_EXECUTORS` | 1 tool | `loro_propose_orchestrator_profile` |

**Permission modes** (`mode_permissions`, `asks_first`)

- `mode == "plan"`: **read-only** (`read_only=True`); cannot publish.
- `mode == "auto"` and not safe mode: can **publish** (`allow_publish=True`): `push` and `deploy`.
- `asks_first`: `accept-edits` mode or safe mode (and not plan). Tools that write or execute prompt the owner with a card first (`owner_permission`).

**Class `McpGrant`** (dataclass): token, engine, `workdir`, `turn_id`, file paths, `task_id`, `previous` (relay), `conversation_id`, proposals, notes, `role` (`principal` | `executor`), `delegations`, `ratings`, `questions`, `executor_ids`, `orchestration_id`, `delegation_id`, `plan_only`, `attachments`, `read_only`, `allow_publish`, `ask_first`, `deadline`, `disabled_tools`, `api_url`, `external` (third-party servers enabled for this project). Property `command`.

**Class `McpGrants(directory, external)`**

- `open(...)`: creates the grant and writes **three 0600 files** in `data_dir/mcp/`: `run-<turn12>.json` (grant), `run-<turn12>-claude.json` (config for Claude Code), and `run-<turn12>-opencode.json` (config for OpenCode). The folder is kept at 0700. First expires grants older than 6 h.
  - Third-party servers are added **only if the turn is not read-only** (`external`).
  - `deadline` = now + `turn_seconds` − 60 s.
- `_write_grant(grant)`: writes the `disabled` list = disabled in config + hidden by role + language.
- `make_principal(grant)` and `make_executor(grant, orchestration_id, delegation_id)`: change the role **and rewrite** the grant. Must be called **before starting the engine**, because the MCP process reads the file on startup.
- `get(token)`: looks up the grant by token using constant-time comparison (`secret_compare.same_secret`).
- `close(grant)`: removes the grant from memory and deletes its three files.
- `clean_stale_files()`: deletes `run-*.json` files left behind by a previous process.
- `codex_arguments(grant)`: `-c` options to register third-party servers in Codex. **Key values do not go here**: only their names (`env_vars`).
- `external_environment(grant)`: keys for `stdio` servers as the Codex process environment.

**Pitfalls**

- Hiding tools is only one layer: `routes/tools.py` also rejects disabled tools when called (`/mcp/call`).
- A read-only turn **does not receive** third-party servers: Loro cannot tell which tools write.
- Antigravity (`agy`) does not have MCP in the mode Loro uses; it does not receive third-party servers either.
- Grant files contain a token valid for the duration of the turn. If the process dies without calling `close`, they remain until the next startup (`clean_stale_files`) or the 6 h expiration.
- `clean_stale_files()` is called on server startup (`server.py:224`).

---

### 10. Tool configuration and project actions

#### 10.1 `mcp_config.py`

**Purpose:** which tools are offered, the maximum duration for actions, and which commands run `lint`, `test`, `build`, and `deploy` in each project.

**Constants:** `ACTIONS = (lint, test, build, deploy)`; `RECIPE_FILE = ".loro.json"`; `LEGACY_RECIPE_FILE = ".voxnode.json"` (read if `.loro.json` is absent). Timeouts: minimum 30 s, maximum 900 s, default 240 s.

**Recipes** (`.loro.json` in the repository root)

- Format: `{"actions": {"test": "command"}}` or `{"actions": {"deploy": {"command": "…", "confirm": true}}}`, or a list of objects with `name`.
- Action names support aliases: `tests` → `test`, `compilar` → `build`, `desplegar` → `deploy`.
- `write_recipes(folder, changes)`: updates only the specified actions; an empty command deletes the action. Always writes `.loro.json`; if only the legacy file existed, copies its contents and leaves it.

**Autodetection** (`autodetect`): without a recipe, based on present files.

| File | lint | test | build |
|---|---|---|---|
| `gradlew` | — | `./gradlew --console=plain -q testPlayDebugUnitTest` | `./gradlew --console=plain -q assemblePlayDebug` |
| `pyproject.toml` or `tests/` | `ruff check .` | `python3 -m unittest discover -s tests` | — |
| `package.json` | `npm run lint` | `npm test` | `npm run build` |
| `Makefile` | `make lint` | `make test` | `make build` |

`deploy` is never autodetected.

**Suites (C-103)**: `suite_names(text)` turns "servidor y android" into `["server", "android"]` (names `android`, `servidor`/`server`/`backend`, `web`/`frontend`). If a word is not a suite, it returns `None` and Loro runs nothing. `autodetect_suite` looks for each suite in its folders (`server/`, `backend/`, or root; `web/`, `frontend/`, or root) and runs the command with `cd` into the folder.

**Resolution** (`resolve_action(workdir, action)`): first the **recipe** in the active folder, then the one in the repository root; then **autodetection** in the same order. Returns `(command, folder, "receta" | "autodetectado")`.

**Function `project_root(workdir)`**: the repository root containing the folder, never walking up to the home folder or `/`.

**`describe_project(workdir)`**: view for the tools screen: per action, the saved command, the effective command, and its origin.

**Pitfalls**

- If a recipe stops existing, the action falls back to autodetection silently.
- `deploy` only runs with an explicit recipe, plus `confirm_risky` and publish permission (see `mcp_tools.py`).
- A recipe in `.loro.json` is a shell command. That is why it can only be written from the computer itself (REV-058).

---

### 11. Tools and updates routes

File: `routes/tools.py` (288 lines). Registered with `register(app, ctx)`. Brings together per-turn context preferences, MCP tool configuration, engine version checks, and the **internal** endpoint called by the MCP process.

#### 11.1 Endpoints

| Method | Route | What it does |
|---|---|---|
| GET | `/context-options?conversation_id=` | Context options: global defaults, conversation overrides, and effective values. |
| PUT | `/context-options` | `scope` = `general` (defaults), `conversation` (requires a valid `conversation_id`), or `new` (next new conversation). Empty `options` clears the choice. |
| GET | `/mcp/config` | Tools (with title, description, enabled flag), action timeout, and the recipe view for the open project. |
| PUT | `/mcp/config` | Enables or disables tools (`disabled_tools`), changes the timeout (`action_timeout`), and writes recipes (`actions`). Recipes only from the computer itself (403) and require that the root has not changed (409). |
| GET | `/updates` | Versions of the server, app, and engines; update repository; local voice. |
| PUT | `/updates` | Changes the update repository (must be `https://` or `git@host:path`). |
| POST | `/updates/engines/{engine_id}` | Updates an engine. Rejects with 409 if a turn is running, if the version cannot be checked, or if the major version is untested. |
| POST | `/mcp/call` | **Internal**: called only by Loro's MCP process. Authenticated via the `X-Loro-Run` header (grant token). |

#### 11.2 Flow of `POST /mcp/call`

1. Looks up the grant by token. If missing or expired: 403.
2. If the tool is disabled in config or in the grant: replies "This tool is disabled" with `is_error`.
3. Runs `mcp_tools.run_tool(...)` with injected services: conversation search (project-only), engine status with quotas, progress notifications (to live run or team board), action timeout, and the board.
4. `ToolError` exceptions are returned as text with `is_error`. `RuntimeError`, `ValueError`, or `OSError` are logged and return "Loro could not complete the tool" (no details leaked to the agent).
5. If the turn belongs to a task (`task_id`), logs an `mcp_call` event with the tool name, engine, and whether it succeeded. The last 300 per task are kept.

**Pitfalls**

- "Hidden" is not "forbidden": the disabled check is repeated in `/mcp/call`.
- A programming error inside a tool that is not one of those three exception types propagates as a server error (not as text to the agent).
- `PUT /mcp/config` with an empty `actions` does nothing: to delete a recipe you must send an empty command inside a non-empty dictionary.

---

### 12. Third-party MCP servers

Loro can install MCP servers that are not its own (official MCP registry), **disabled by default**. They run as processes on the computer, which is why installing requires confirmation and the same permission as the remote terminal.

#### 12.1 `mcp_discovery.py`

**Purpose (C-100):** search the official registry (`registry.modelcontextprotocol.io/v0/servers`) and display a detail card showing what the server would do on the computer. **Does not install or run anything.**

**Key functions**

- `search(query, fetch)`: requests up to 60 results with `version=latest`, discards inactive and duplicate ones, and ranks (`_rank`): exact short-name match first, then substring match, then has a runnable package, then has a repository. Returns 30.
- `_item(entry)`: name, title, description, version, website, `owner/repo` repository, types (`npm`, `pypi`, `oci`, `remote`…).
- `analyze(server)`: for each package, the command that would be displayed (`npx -y …`, `uvx …`, `docker run -i --rm …`), transport, and environment variables (flagging those containing KEY, TOKEN, SECRET, PASSWORD… as secrets). Indicates whether it runs code, is remote, and asks for secrets.
- `fetch_server(name, fetch)`: reads the entry **by name** from the registry (never trusts what the client sends) and checks that the name matches.
- `detail(candidate, fetch)`: full detail card with analysis and repository health (uses `skill_discovery.repo_facts`).
- `REGISTRY`, `RUNNERS`: `npm`→`npx`, `pypi`→`uvx`, `nuget`→`dnx`, `oci`→`docker`, `mcpb`→no runner.

#### 12.2 `external_mcp.py`

**Purpose (C-100):** stores installed servers. The **cards** file (`data_dir/external_mcp.json`) holds the command, arguments, and variable **names**. Key **values** go to `data_dir/external_mcp_secrets.json` (0600). Neither file is shown in full to a client.

**Classes and functions**

- `ExternalMcpError(ValueError)`: message for the owner.
- `Resolved` (dataclass): server ready for an engine (`stdio` with command, arguments, and environment; or `remote` with URL and headers).
- `server_id(name)`: `io.github.acme/weather-mcp` → `ext_weather_mcp`. The `ext_` prefix avoids collisions with Loro's own tools.
- `plan(server, package_index, remote_index)`: what running the server would mean (command, arguments, variable and header names, which ones are required). Only accepts `stdio` transport (packages) or a fixed `https://` URL (remote). Rejects `mcpb`, unusual variable names, and required arguments without values.
- `ExternalMcpStore(directory)`: store protected by a lock (`threading.Lock`).
  - `listing()`: servers with which keys are set (`set: true/false`), never their values.
  - `install(server, values, package_index, remote_index, confirmed)`: requires `confirmed=True`. Saves the card **disabled** (`all: false`, no projects). If the key already exists under another name, appends a numeric suffix. A reinstall preserves where it was enabled.
  - `set_keys(key, values)`: only accepts names declared by the card; an empty value deletes the key.
  - `set_enabled(key, on, folder, everywhere)`: enables or disables for a project (`projects` list) or for all (`all`).
  - `remove(key)`: deletes card and keys.
  - `for_workdir(workdir)`: servers enabled for that folder. **A server missing a required key is skipped** instead of starting half-configured.

**Pitfalls**

- A server missing a required key is not offered to any turn, and there is no warning in the turn's response.
- A `remote` server with headers cannot be passed to Codex on the command line (`codex_arguments` skips it).
- A read-only turn receives none (see section 9).

---

### 13. Projects and workspace

A **project** is a folder the owner has opened in Loro (normally a Git repository). The workspace is the set of file operations shared by both the web client and Android: browse, read, edit, upload, download, search, move, and delete. Git modules have their own section (14).

```mermaid
flowchart TD
    C[Web / Android client] --> RP[routes/projects.py]
    RP -->|workspace_call| WS[workspace.py]
    WS --> PP[protected_paths.is_protected]
    RP --> PA[project_actions.py]
    RP --> PC[project_changes.py]
    RP --> AG[artifact_gallery.py]
    WS --> GIT[(git -C folder)]
    PA --> MC[mcp_config.py<br/>.loro.json]
```

#### 13.1 `workspace.py`

**Purpose:** file operations shared by the Android and web workspaces. They are synchronous functions; routes run them in a thread via `project_access.workspace_call`, which also translates exceptions to HTTP (see below).

**Limits**

| Constant | Value | Use |
|---|---|---|
| `MAX_TEXT_BYTES` | 2 MB | reading and saving in the editor |
| `MAX_UPLOAD_BYTES` | 100 MB | a single uploaded file (the route may use `max_upload_bytes_for`) |
| `MAX_ARCHIVE_BYTES` | 1 GB | total for a zip download |
| `MAX_ARCHIVE_ENTRIES` | 20,000 | entries in a zip download |
| `SEARCH_LIMIT` | 100 | search results |
| `SEARCH_MAX_FILES` | 20,000 | files scanned by search |
| `SEARCH_MAX_FILE_BYTES` | 1 MB | max size for searching inside a file (non-Git search only) |
| `SEARCH_SECONDS` | 15 | timeout for each Git search command |

**Custom exceptions:** `WorkspaceConflict` (409: the file changed on disk), `WorkspaceTooLarge` (413), `WorkspaceForbidden` (403: credentials or internal Loro data).

**Key functions**

- `workspace_path(root, relative, write)`: resolves a relative path inside the project. Rejects absolute paths, `..`, paths escaping the root (including symlinks), protected paths (`is_protected`), and Git secret files (`.git/config`, `.git/credentials`, `.git/hooks`). With `write=True` it also rejects symlinks, anything inside a `.git` folder, and the root itself.
- `list_entries(root, relative, query, show_hidden, offset, limit, sort)`: lists a folder. Hides symlinks, protected paths, and hidden files (unless requested). Folders first; sort by name, date, or size; paginated (`next_offset`).
- `revision_of(path)` and `save_text(path, content, revision)`: optimistic concurrency control using SHA-256. When saving, the server compares the revision **twice** (before and right before replacing the file) and writes to a temp file that replaces the original via `os.replace`. On mismatch, raises `WorkspaceConflict`: "The file changed on the server. Copy your draft before reloading."
- `read_text(path)`: UTF-8 only. Binaries or files over 2 MB are rejected; other encodings are rejected with a message offering to download it.
- `git_marks(root)`: marks each changed file as `new` (untracked or added) or `modified`, and also folders containing changes. Uses `git status --porcelain -z`.
- `open_on_computer(path, how)`: reveals the file in Finder or Explorer (`reveal`), or opens it as text (`text`: `open -t` on macOS, `notepad` on Windows). **Never executes it**: opening a script the normal way would let a remote client execute code.
- `search(root, query, in_text)`: searches by name (`git ls-files` list) or by content (`git grep --fixed-strings --ignore-case --untracked`). If Git is absent, falls back to a Python walk that skips binaries and files over 1 MB.
- `create_folder(parent, name, git_init)`: creates a folder; with `git_init`, runs `git init` with hooks disabled (`core.hooksPath` pointing to `/dev/null`). The name cannot start with a dot or contain slashes.
- `make_archive(root, paths, output)`: zip with size and entry limits. Skips symlinks, `.git`, and protected paths.
- `free_name(path, label)`: the first free name: "a (2).txt", or "a copia.txt", "a copia 2.txt" when duplicating.
- `duplicate(path)`: copies next to the original. Symlinks are copied as symlinks, never their targets.
- `delete(path)`: **to the macOS Trash** (via `Foundation`, `trashItemAtURL`), from where it can be recovered. If there is no trash (another OS or import failure), only deletes files and **empty** folders, permanently. Returns `True` if moved to the trash; the client displays this (FSG-19).
- `upload_file(path, source, replace)`: writes in 1 MB chunks to a temp file. Without `replace`, `publish_new_file` creates the destination with a hard link (`os.link`), which **never overwrites**; if the volume does not support hard links (exFAT, FAT, some network shares), copies in `xb` mode.
- `publish_new_file(temporary, path)`: same principle without overwriting.

**Pitfalls**

- Upload size limits depend on the file type (`max_upload_bytes_for` in `server_shared.py`, not read in this chapter).
- `workspace_path` always resolves the path (`resolve()`) and checks that it stays inside the root, with or without `write`. A symlink pointing outside is rejected; `list_entries` also hides it.
- Deleting on systems without a trash **is permanent**, and only works for files or empty folders. Callers must check the `trashed` field.

#### 13.2 `project_actions.py`

**Purpose:** quick actions for a project (`lint`, `test`, `build`, `deploy`, `run`) for the actions button and the `/tests` and `/lint` commands. Combines three sources: commands saved from the app, the `.loro.json` recipe (the same one "MCP Tools" edits, see section 10), and **detected suggestions** from the repository's files.

**Confirmation:** an action is marked `confirm` if its name or command contains `deploy`, `desplegar`, `publish`, `publicar`, `release`, `push`, `swap`, or `prod`, or always if it is `deploy` from the recipe. That way the app asks for confirmation before running anything that publishes.

**Detection** (`detect_project_actions`), by present files:

| Signal | Suggestions |
|---|---|
| `gradlew` and `app/build.gradle.kts` with `create("play")` | `Tests Android` (`testPlayDebugUnitTest`), `APK Play` (`assemblePlayDebug`) |
| `gradlew` without `play` flavor | `Tests Gradle`, `Compilar` (`assembleDebug`) |
| `detekt.yml` | `Detekt` |
| `pyproject.toml` / `requirements.txt` (in root or `server/`) | `Tests Python` (with `.venv` if present), `Lint` (`ruff check .`) |
| `server/scripts/build_macos.sh` | `Build Mac` (always with confirmation) |
| `package.json` with `scripts` | `lint`, `test`, `build`, `deploy` (with confirmation), and `run` (`dev` or `start`) |

**Merging** (`merged_project_actions`): saved first, then recipe, then detected ones not covered by the previous two. Duplicates by name (case-insensitive) or command are discarded. If the active folder has no `.loro.json`, it uses the one in the repository root.

**`actions_of_kind(root, saved, kind)`**: what `/tests` and `/lint` execute: the saved command, or the recipe, or everything detected of that kind.

**Pitfalls**

- A suggestion from `package.json` runs as `npm run <action>`; the `body` field shows the actual script.
- Aliased action names (`tests` → `test`) are only recognized in the recipe and in `/tests`.

#### 13.3 `project_changes.py`

**Purpose (CAP-3/CAP-4):** summary of what changed in a project: branch, files, lines added and removed. It is cheap and **cached for 20 seconds**, because the conversation list requests each project's summary on every refresh.

**Functions**

- `compute(workdir)`: branch (`rev-parse --abbrev-ref HEAD`), `diff HEAD --numstat` (or `diff --numstat` without `HEAD`), untracked files (counted with `diffstat.count_untracked`). Returns `None` if not a repository.
- `parse_numstat(text)`: counts files and lines; a binary ("-") counts as a file with zero lines.
- `of(workdir)`: the cached version.

**Pitfall:** `compute` passes `-c core.fsmonitor=false` to `git` commands: a repository's file monitor could execute a command chosen by the repository (see `git_safe.py`, section 14).

#### 13.4 `project_secrets.py`

**Purpose:** per-project secrets (API keys, service passwords) that **do not pass through chat**. The agent receives them as process **environment variables**; clients never receive them back.

**Store:** `data_dir/project_secrets.json` (mode 0600; `configure` registers it with `protect()`, so the file browser does not show or serve it). Shape: `{project_root: {NAME: value}}`.

**Rules**

- Name: uppercase letters, digits, and underscore, 2 to 64 characters (`^[A-Z][A-Z0-9_]{1,63}$`).
- Reserved prefixes that are rejected: `DYLD_`, `LD_`, `PYTHON`, `NODE_OPTIONS`, `PATH`, `HOME`, `SHELL`, `LORO_`, `VOXNODE_`. These variables alter how programs are loaded.
- Value of at least **6 characters**: shorter values cannot be safely redacted if the agent prints them. An empty value deletes the secret.
- Project key: `_key(project)` normalizes the path. A **temporary worktree** uses its origin repository's secrets, but only if the back-link (`gitdir`) confirms the worktree belongs to that repository (ORC-16). That way a hostile repository cannot claim another's secrets.
- `alias(copy_root, project_root)`: a conversation's working copy inherits its project's secrets.
- `values_for(project)`: merges those from folders containing the path, from outermost to innermost (innermost wins).
- `environment(project, base)`: the process environment with those values overlaid.
- `hide(value, secrets)` and `SplitSecretGuard`: replace each value with `«NOMBRE»` in any text or event reaching the screen or voice. The guard also buffers the tail of a stream that **might** be the start of a secret (a fragment split across two text chunks) and releases it once it no longer matches.
- `names()`: names only, per project. `every_value()` and `known_with(token)`: what an export or relay must never contain in plaintext.

**Pitfalls**

- If the file is corrupted, reads return empty, but `set_secret` **will not overwrite it**: it raises an error asking to inspect the file. That way a read failure does not wipe saved secrets.
- Redaction works by exact text match. A transformed secret (base64-encoded or split across a newline) is not redacted.

#### 13.5 `artifact_gallery.py`

**Purpose (CAP-23):** **artifact** gallery: files an agent named via an `artifact` event. Only the **reference** is stored (path, name, project, conversation, engine, date), never the content; the content is read via `/fs/artifact` (see 13.7).

**Store:** `data_dir/artifact_gallery.json` (0600, max 200 per project; most recent kept). Identifier: SHA-256 of project and path, 16 characters.

**Methods:** `record(project, path, name, conversation_id, engine, at)` (if the same path already exists, moves it to the top with the new date), `get`, `listing(project)` (with `exists` and `size` read from disk at that moment), `remove(id)` (removes from the list; **the file stays**).

#### 13.6 `legacy_imports.py` and `legacy_markers.py`

**Compatibility with the old name (VoxNode → Loro, C-72).**

- `legacy_imports.py`: installs a module finder that makes `voxnode_api.*` an **alias** of `loro_api.*` (the same module, not a copy). That way a connector written before the rename receives the same classes as the server. Only installed when loading connectors (`install()`).
- `legacy_markers.py`: converts legacy markers `[[VOXNODE:` and `[[/VOXNODE` into `[[LORO:` and `[[/LORO`. Readers normalize them before searching for markers; Loro only writes the new ones.

#### 13.7 `preview.py`: local port preview

**Purpose:** display on the web or Android a dev service listening on `127.0.0.1` (for example, a Vite server). It is **read-only** and **limited to a chosen port**.

**Components**

- `PreviewStore`: 30-minute "tickets", each bound to a port. `DENIED_PORTS` blocks opening sensitive ports: browser debugging (9222, 9229), the engine server (4096), and common databases (MySQL 3306, PostgreSQL 5432, Redis 6379, memcached 11211, Ollama 11434, MongoDB 27017).
- `PortHistory`: the last 8 ports seen per project, in `data_dir/preview_ports.json`.
- `fetch(port, ticket, path, query)`: sends the request to `127.0.0.1:<port>` with an 8 s timeout and a 16 MB limit. Rewrites absolute paths in HTML, CSS, and JavaScript so they go through `/preview/<ticket>/…`. Adds security headers: `Content-Security-Policy: sandbox allow-scripts`, `X-Frame-Options: SAMEORIGIN`, `Cache-Control: no-store`. Redirects are only accepted to the same port.

**Endpoints:** served by `routes/terminal.py` (the caller of `preview.fetch` is in that file, line 68). See section 20.

**Pitfalls**

- An app that redirects to another port or server is cut off: if the target is another port, the preview responds with the error "The preview received a redirect outside the allowed port"; if the scheme is not `http`, with "The redirect does not belong to the preview".
- Absolute paths are rewritten with a regex over HTML, CSS, and JavaScript; a script that builds the path from strings is not rewritten.

#### 13.8 `terminal_workspace.py`: consoles

**Purpose:** interactive consoles (a real shell in a pseudo-terminal) that survive client disconnection. POSIX systems only.

**Limits:** 8 consoles per project, 24 total. The output buffer (`scrollback`) holds 300,000 characters per console. A console whose shell exited is kept for 600 s so its last output can still be read.

**Classes**

- `TerminalSession`: opens the pseudo-terminal with `pty.openpty()` and starts `/bin/sh -c 'cd -- "$1" && exec "$2" -i'` with `posix_spawn` and `setsid`. A thread reads output and saves it into a buffer with a cursor. Methods: `read(cursor)` (text since the cursor, with `reset` if the cursor predates the buffer), `write(text)` (returns whether it went to the prompt, i.e., whether it was a command), `resize`, `busy()` (whether a foreground command is running: compares the terminal's process group with the shell's), `tick(now)` (notifies once when a command lasting **10 s or more** finishes), `stop()`.
- `stop()`: sends SIGHUP to the process group; three seconds later, SIGKILL if the shell ignores it.
- `TerminalWorkspace`: locked registry of consoles. `start`, `list`, `get` (only from its project), `tick`, `close`, `shutdown`.

**Pitfalls**

- `write` raises `ValueError` if the console has already exited.
- `busy()` relies on `tcgetpgrp`; if that call fails, it reports "not busy", and the long-command-finished notification will not fire.

#### 13.9 `routes/projects.py`: endpoints

411-line file. The table lists the routes in this file. Across the five route files in this group (`projects`, `artifacts`, `terminal`, `sandbox`, `maintenance`) there are 42 `@app.*` decorators in total; the remaining files are described in section 20.

| Method | Route | What it does |
|---|---|---|
| GET | `/projects` | Discovered projects (4 s timeout) with the active project and last-used date. |
| POST | `/projects/add` | Opens a project (`path`). Rejects the disk root, home folder, and protected folders (403). Records it as recent. |
| GET | `/workspace/files` | Lists a project folder (`path`, `q`, `hidden`, `offset`, `limit` 1–200, `sort` name/date/size) with each entry's Git mark. |
| GET | `/workspace/revision` | Revision (SHA-256) of a file, to detect changes on disk. |
| POST | `/workspace/open` | Reveals or opens a file on the computer (`how`: `reveal` or `text`). Never executes it. |
| GET | `/workspace/search` | Searches by name or, with `text=true`, inside file contents. Minimum 2 characters. |
| GET | `/workspace/text` | Reads a text file along with its revision. |
| PUT | `/workspace/text` | Saves a file (`content`, `revision`). On conflict, 409. Under the write lock. |
| GET | `/workspace/download` | Downloads a file as-is. |
| POST | `/workspace/archive` | Downloads multiple paths as a temporary zip deleted when finished. |
| POST | `/workspace/attach` | Copies a project file to the uploads store to attach to a message. Only extensions accepted in chat (images, PDF, text, and code). Returns `url` `/files/<id>`. |
| POST | `/workspace/create` | Creates an empty file or a folder (`directory`). |
| POST | `/workspace/upload` | Uploads one or more files. `conflict`: `fail`, `replace`, or `rename`. `parents` creates intermediate folders. |
| POST | `/workspace/move` | Moves or renames. If destination exists, 409; case-only renames on case-insensitive disks are allowed. |
| POST | `/workspace/duplicate` | Copies next to the original; returns the new name. |
| POST | `/workspace/delete` | Deletes (to the trash if available). Returns `trashed`. |
| GET | `/fs/browse?path=` | Folder browser for picking a project. Only inside the home folder, configured project folders, or open projects; hides dotfiles and protected folders. A read-only device receives 403. |
| POST | `/fs/folder` | Creates a new folder from the browser, with optional `git init`. Only where browsing is allowed. |
| GET | `/fs/files?workdir=&q=` | Searches files by name for autocomplete (limit 40, timeout 3 s). Skips `node_modules`, `build`, `dist`, `.gradle`, `.venv`, `.idea`, and hidden files. |
| GET | `/fs/artifact?path=` | Returns the text (up to 80,000 characters) of a file named by an agent. Only from agent folders (`~/.gemini/antigravity…/brain`), `worktrees`, `copies`, and open projects. |
| GET | `/fs/image?path=&project=` | Image for the full-screen viewer: only from open projects, agent folders, `worktrees`, `copies`, uploads, and `/tmp` (images only). |

**Pitfalls in these routes**

- `/fs/browse` is the only route in this file that checks for a read-only device (`loro_auth.scope == "readonly"`). The `/workspace/*` routes rely on `workspace_root` (in `routes/context.py`, not read in this chapter) for that check.
- A project named by the client is validated with `ensure_registered_project` in `/workspace/search`; in the other routes the root comes from `workspace_root(project)`.
- `/fs/artifact` and `/fs/image` accept **absolute** paths outside the project folder if they fall inside an allowed directory. A file inside another project's `copies/` can be read.
### 14. Git

Loro uses several Git runners. The `pull` from web and Android goes through `POST /git/remote` and
`git_extras.pull`, which disables fsmonitor and keeps the hooks configuration. The `loro_git` runner
(MCP) disables both with `NO_SCRIPTS`. Route operations that move files are coordinated with the
agent and `pull` uses `--ff-only`.

```mermaid
flowchart LR
    R[routes/git.py<br/>26 endpoints] --> RG[git_runner.run_git]
    R --> GE[git_extras<br/>remote, stash, hunks, worktrees]
    R --> GG[git_graph<br/>history, branches, commits]
    R --> PR[pull_requests<br/>GitHub gh]
    R --> GW[git_workspace<br/>output parsing]
    R --> PA[turn_changes / session diff]
    RG --> SAFE[git_safe.NO_FSMONITOR]
    GE --> SAFE
    MCP[mcp_tools._git_exec] --> NOSCRIPTS[git_safe.NO_SCRIPTS]
    GG --> GE
```

#### 14.1 `git_safe.py`: safety options

Two lists of `-c` options for Git commands:

- `NO_FSMONITOR = ["-c", "core.fsmonitor=false"]`: never run the repository's file monitor.
- `NO_SCRIPTS = [NO_FSMONITOR, "-c", "core.hooksPath=/dev/null"]`: in addition, no hooks.

**Reason (according to the docstring):** `.git/config` and `.git/hooks` live inside the folder that an agent can edit. An agent in a sandbox could plant `core.fsmonitor = /path/script`, and the next `git status`, which Loro runs outside that sandbox as the server user, would execute it. A `commit` hook would do the same.

#### 14.2 `git_runner.py`: running a command

- `run_git(target_dir, *args, timeout=15)` returns `(code, stdout, stderr)`. It launches `git` with `NO_FSMONITOR` and `-C <folder>`, in **its own process group** (`process_group_kwargs`), so that an `ssh` or credential helper terminates with it when the timeout expires.
- Custom codes: `127` if Git does not start (`GIT_NOT_STARTED`) and `124` if it times out (`GIT_TIMED_OUT`). Any other code is Git's.
- `git_toplevel(directory)`: repository root via `rev-parse --show-toplevel`; if it fails, returns the folder itself.

#### 14.3 `git_extras.py`: remote, stash, hunks, and worktrees

**Purpose (COD-09, COD-10):** what goes beyond status and commit. 60 s timeout per command. `GIT_TERMINAL_PROMPT=0` ensures Git **never prompts for a password** on the server console.

- `readable(message)`: if the remote asks for username and password (`could not read Username`, `Authentication failed`, `Permission denied (publickey)`…), replaces Git's text with an explanation: open Terminal on the computer, go to the project, and run `git push` once to save the token in the keychain.
- `overview(root, managed)`: commits ahead (`ahead`) and behind (`behind`) the remote branch, stashes (`stash`), and worktrees.
- `push_args(root)`: normal `git push` if the branch has a tracking remote. If not, adds `--set-upstream <remote> HEAD`. The remote is chosen in this order: `branch.<branch>.pushRemote`, `remote.pushDefault`, `origin`, or the only remote that exists. **Never forces**: `--force` does not appear anywhere.
- `fetch(root)`: `git fetch --prune`.
- `pull(root)`: `git pull --ff-only`. A `pull` from web or Android **never** creates a merge that the user would have to resolve.
- `stash(root, action, ref, commit)`: `push --include-untracked` to save. Any other action requires that the stash `stash@{n}` be **the same commit** that the user saw (otherwise, `StaleDiff`), because numbers shift when stashes are created or deleted.
- `split_hunks(diff)` and `apply_hunk(root, path, hunk, action)`: split a file's diff into hunks (`@@`). `action` is `stage` (`--cached`), `unstage` (`--cached --reverse`), or `discard` (`--reverse`). Only applies if the hunk is still **exactly** the same as the one shown; otherwise, `StaleDiff`: "That hunk changed since it was shown. Reload the changes."
- `worktree_list(root, managed)`: worktrees (`git worktree list --porcelain -z`). Marks the main one, the current one, and the ones managed by Loro (inside `data_dir/worktrees` or `data_dir/copies`).
- `add_worktree(root, branch)`: creates a copy in a sibling folder, named `<folder>-<branch>` (with `/` replaced by `-`), with `NO_SCRIPTS`. If the branch exists, uses it; otherwise, creates it.
- `remove_worktree(root, path, managed)`: **never forced**. Does not remove the main one, the current one, or one managed by Loro. Git refuses if there are uncommitted changes; the branch keeps its commits.

**Pitfall:** `add_worktree` puts the copy in the **sibling** folder of the project, outside the tree shown by the explorer.

#### 14.4 `git_graph.py`: history, branches, and commits

**Purpose (REPO-2):** the "Repository" tab: history with lanes, a commit in detail, and the repository overview. **Lanes are computed here**, once: web (SVG) and Android (Canvas) only draw what each row says.

- `MAX_COMMITS = 1000`, `COLORS = 8`: clients cycle through eight colors, and each lane keeps its own from top to bottom.
- `history(root, limit, every_branch)`: `git log --date-order -n<limit+1>` with `\x1f` and `\x1e` separators. Requests one extra to know if there are more. With `every_branch` it uses `--all` minus `refs/stash`.
- `lanes(commits)`: assigns each commit (from newest to oldest) its lane, its color, the lines above (`up`) and below (`down`), and returns the width. Reuses free lanes so the graph stays narrow; a merge parent opens a new lane.
- `parse_refs(decoration)`: converts `%D` into `head`, `branch`, `remote`, or `tag` labels, and omits `origin/HEAD`.
- `commit_detail(root, commit)`: author, committer, dates, refs, subject, body, and files. Compares against the **first parent** (or against nothing if it is the first commit: `--root`) and detects renames (`-M`).
- `commit_diff(root, commit, path)`: diff of a commit or a file, truncated by `truncate_diff`.
- `overview(root, managed)`: local branches (ahead, behind, and `gone` if the remote was deleted), remotes with their branches (ahead and behind against the local branch of the same name), tags (the 100 most recent), date of the last fetch (`FETCH_HEAD`), number of uncommitted changes, and what `git_extras.overview` adds. **The remote URL is returned without credentials** (`//user@` is stripped).
- `create_branch(root, name, commit, switch)`: creates a branch at a commit, and switches to it with `switch -c` if requested. Switching branches moves files: the caller protects it.
- `delete_branch(root, name)`: only `git branch -d`; Git refuses a branch with unmerged commits. The current branch cannot be deleted.

**Pitfall:** `history` uses `--all`, so remote branches that do not exist locally appear, and the graph can show commits that are not on the working branch.

#### 14.5 `git_workspace.py`: output parsing

- `status_files(raw)`: parses `git status --porcelain=v1 -z`. Marks `staged`, `unstaged`, and `untracked`, and keeps the origin of a rename (`previous_path`).
- `commit_rows(raw)`: parses `git log -z` with four fields per commit.

#### 14.6 `pull_requests.py`: pull requests (CAP-16)

**Purpose:** the pull request for the current branch, its CI checks, and the create and merge buttons. **GitHub only**, through `gh`.

- `remote_host(root)`: host of the `origin` remote (or the first one).
- `_not_supported(host)`: without a remote, or with a server that is not GitHub (GitLab, Gitea), responds "Pull requests only work with GitHub repositories for now. This project uses …", **without asking to install `gh`**.
- `status(root)`: `gh pr view --json number,title,state,url,headRefName,baseRefName,mergeable,isDraft,statusCheckRollup`. If there is no open PR, `{pr: null}`.
- `summarize(raw)` and `check_state`: each check ends up as `passed`, `failed`, or `pending`. `SUCCESS`, `NEUTRAL`, and `SKIPPED` count as passed; `FAILURE`, `ERROR`, `TIMED_OUT`, `CANCELLED`, `STARTUP_FAILURE`, and `ACTION_REQUIRED` as failed.
- `create(root, title, body)`: `gh pr create` with title and body, or `--fill` without a title.
- `merge(root, method)`: `gh pr merge --squash`, `--merge`, or `--rebase`; any other value is rejected.
- `GH_SECONDS = 40`: timeout for each call to `gh`.

#### 14.7 `routes/git.py`: endpoints

666-line file with **26 endpoints**, grouped by function. The client treats `409` as "wait for the agent to finish" and `400` as an error that can be shown.

**Change diffs (session)**

| Method | Path | What it does |
|---|---|---|
| GET | `/diff` | Diffs of the project or conversation. Parameters: `workdir`, `path`, `conversation_id`, `source`, `git_scope` (`combined`, `index`, `worktree`), `engine`, `session_scope` (`all` or `last`). Each file carries `additions` and `deletions`; indicates `turn_running`. |
| POST | `/diff/accept` | Approves the session changes of a file (or all). Does not touch disk: stores the approval in the conversation state. |
| POST | `/diff/reject` | Discards the session changes of a file and restores its content. **409 if an agent is working in the project**. Takes the maintenance lock. |

**Commit message**

| Method | Path | What it does |
|---|---|---|
| POST | `/git/generate-commit` | Asks the conversation's engine, without tools and in read-only mode, for a title in Conventional Commits format and a description of the **staged** changes. If the engine fails or does not return JSON, uses a default title ("chore: update …") with the file names. Never responds with an error because of the engine. |

**Status and branches**

| Method | Path | What it does |
|---|---|---|
| GET | `/git/workspace` | Status, branch, local branches, last 20 commits, and the summary from `git_extras.overview`. |
| POST | `/git/remote` | `action`: `pull` (`--ff-only` only); any other value does `fetch`. |
| POST | `/git/stash` | Saves (`push`) or operates on a stash (`ref` and `id`, the latter being the expected commit). |
| POST | `/git/hunk` | `action`: `stage`, `unstage`, or `discard` of a hunk in a file. |
| POST | `/git/worktree` | `action`: `add` (new worktree on a branch) or `remove`. `remove` responds 409 if the path is busy. |
| GET | `/git/commit-files?commit=` | Lists the paths in a commit. |
| POST | `/git/stage` | Stages (`staged: true`) or unstages a file. Rejects `.` and `./`. |
| POST | `/git/branch` | Switches branch, or creates it with `create: true`. 409 if the project is busy. |

**"Repository" tab (REPO-2)**

| Method | Path | What it does |
|---|---|---|
| GET | `/git/history?limit=&every_branch=` | History with lanes (limit from 1 to 1000). |
| GET | `/git/commit?commit=` | Detail of a commit. |
| GET | `/git/commit-diff?commit=&path=` | Diff of a commit or a file. |
| GET | `/git/repository` | Summary: branches, remotes, tags, stashes, and worktrees. |
| POST | `/git/branch/at` | Creates a branch at a commit (with `switch`, switches to it). |
| POST | `/git/branch/delete` | Deletes a merged branch (`-d`). |

**Commit, push, and pull requests**

| Method | Path | What it does |
|---|---|---|
| POST | `/git/commit` | Commits what is staged (`title` required, `description`). With `push: true`, pushes afterward. |
| POST | `/git/push` | Pushes the current branch (with `--set-upstream` if it has no tracking remote). |
| GET | `/git/pr?workdir=` | Pull request for the branch and its checks (read-only). |
| POST | `/git/pr` | Pushes the branch and creates the pull request. |
| POST | `/git/pr/merge` | Merges the pull request (`method`: `squash`, `merge`, or `rebase`). |

**Turn changes and reverts**

| Method | Path | What it does |
|---|---|---|
| GET | `/turns/checkpoints?conversation_id=` | Turns in the conversation that changed the project; each one is a point to roll back to. |
| POST | `/turns/restore` | Restores the project to how it was **before** a turn. The current state is saved as a new turn, so it can be undone. 409 if there is a conflict. |
| POST | `/git/revert` | Discards uncommitted changes to a file. If the file is not in Git and exists, **it deletes it from disk**. |

**Reading `/diff`**

- A conversation can read its changes even if its folder is not open in Loro (`conversation_worked_in`, SEG-04), unless it is the home folder or a protected one.
- An imported folder never opens a repository that contains the home folder or protected data: it is treated as if it were not a repository.

**Pitfalls**

- `POST /git/commit` responds **200 with `ok: true`** even if the `push` fails: then `pushed` is `false` and `push_error` carries the reason. A client that only checks `ok` will show success.
- `POST /git/revert` **deletes** an untracked file without going through the trash (`unlink`). It is the only Git operation that does this; all other project deletions go to the trash (section 13.1).
- `POST /git/stash` does not validate `action` against an allowlist: any value other than `push` is passed to `git stash <action> <ref>`. It only proceeds if `ref` and the expected commit match, but that route should not be widened without validating it.
- `POST /git/generate-commit` sends the text of the staged changes (up to 9000 characters of diff) to a conversation engine. It leaves the server toward that engine.
- `GET /git/commit` and `POST /git/commit` are distinct routes: the first queries a commit; the second creates one.
- `POST /git/worktree` with `remove` checks that the path is not busy, but Git can still refuse the worktree if it has uncommitted changes; that refusal arrives as 400 with Git's message.
- `POST /git/hunk` with `discard` writes to disk. It does check that the project is free, because it goes through `git_change` with `moves_files=True`; `stage` and `unstage` do not move files and do not check it.

### 15. Automation: scheduled tasks

A scheduled task is a **recurring assignment**: once, every day, every week, or every few hours. Each run works in **a copy of the project** (unless the task continues a conversation), so that whatever it changes waits for the owner's approval. Only Git projects are supported.

```mermaid
flowchart TD
    L[Loop server.py:340<br/>every 30 s] --> D[ScheduleStore.due]
    D --> RS[run_scheduled]
    RS --> FP{only if changed?<br/>project_fingerprint}
    FP -- unchanged --> UN[state 'unchanged']
    FP -- changed or N/A --> SL[reserve_slot<br/>isolated copy]
    SL --> ST[stream_turn_events<br/>with quiet_request]
    ST --> FT[follow_task]
    FT -- normal reply --> RES[(schedule-results.json<br/>"Waiting for you")]
    FT -- "No news" --> Q[does not bother]
    FT -- error --> RES
    FT --> WH[notify_webhook<br/>only "finished"]
```

**State files** (`data_dir`): `schedules.json` (tasks, 0600) and `schedule-results.json` (results pending review, 0600). Created by `server.py:279-280`.

#### 15.1 `scheduler.py`

**Purpose (AUT-01):** task types, next-run calculation, validation, and stores.

**Types** (`KINDS`): `once` (a date and time), `daily` (`HH:MM` time), `weekly` (time and weekday 0–6), `hours` (every N hours, from 1 to 743). **Maximum 50 tasks** (`MAX_TASKS`).

**Key functions**

- `next_run(task, now)`: the next time after `now`. For a `once` task already in the past, `None`.
- `validate(task, now)`: valid type, non-empty text, time format, weekday, interval, and that there is a next run. Common message: "Check the date, time, or interval of the task."
- `project_fingerprint(project)`: short hash of `HEAD`, Git status, and `diff HEAD`. Used for the `only_if_changed` option: if the project is the same as on the last run, the task is skipped without calling the engine ("unchanged"). Returns an empty string if Git cannot answer.
- `ScheduleStore`: all read and write operations use an `RLock` (`_locked`), because each change rewrites the entire list (ORC-08).
  - `add(fields, now)`, `update(id, **changes)`, `replace(id, fields, now)`: replacement **keeps** `id`, whether it is enabled, the last run and status, and the conversation only if the engine and project did not change (`same_conversation`).
  - `delete(id)`, `disable_of(device)`: disables tasks created by a paired device (or by all of them, if `None`); the owner's (`master`) are untouched.
  - `set_enabled(id, enabled, now)`: when re-enabling, recalculates the next run from now.
  - `due(now)`: enabled tasks whose run time has arrived.
  - `ran(id, status, now)`: advances to the next run; a `once` task is disabled.
- `ResultStore`: results waiting for the owner (maximum 30). A task that continues a conversation leaves **only one** note, the latest one.
- `is_quiet(answer)`: a reply that only says "Sin novedades" (or "No news") does **not** generate a note. If the phrase is followed by something else ("Sin novedades, pero el build falla") or has multiple lines, it does notify.
- `quiet_request()`: hidden block appended to **every** task: if there is nothing to report, reply exactly "Sin novedades".
- `first_line(text, limit)`: first non-empty line, without Markdown formatting.

**Pitfalls**

- A `once` task whose date has already passed cannot be saved (400), but a `once` task that comes due while the computer is asleep runs **only once** on wake, not once for each missed hour (stated by the docstring and enforced by `ran`).
- Changing the engine or project **breaks** the conversation that the task was keeping.

#### 15.2 `routes/schedules.py`: execution and CRUD

201-line file, with **7 endpoints**.

**Execution** (`run_scheduled` → `_run_scheduled`)

1. Prevents launching the same task twice (`starting` set): "Run now" and the loop cannot start the same one at the same time.
2. If it is not a resumption (`resume`), requires a Git repository in the project; if there is none, marks the status `no_git` and does not start.
3. With `only_if_changed`, computes the fingerprint. If it has not changed since the last run, marks `unchanged` and does not call the engine. The fingerprint is saved **only when the run actually started**.
4. If the task continues a conversation (`same_conversation`) and its copy no longer exists (it was applied or discarded), starts a new conversation.
5. Reserves a slot (`reserve_slot`) with `isolate` when there is no conversation, that is, in an **isolated copy**. If no slot is available, returns `False` and the loop retries in 30 s.
6. Launches the turn with `quiet_request()` in front of the assignment (or only the assignment, on `resume`), with the task's model, mode, and effort, and with `journal_kind="scheduled"`.
7. When finished: `done` without "Sin novedades" → pending result and, if there is a webhook, notification "Scheduled task finished: …"; `error` → failure result.

**Endpoints**

| Method | Path | What it does |
|---|---|---|
| GET | `/schedules` | Lists all tasks. |
| POST | `/schedules` | Creates a task. Requires a project with Git (400) and a known engine. Records the device that created it. |
| PUT | `/schedules/{task_id}` | Edits what it asks and when. Keeps history and whether it is paused. 404 if it does not exist. |
| PATCH | `/schedules/{task_id}` | Pauses (`enabled: false`) or resumes. 400 if the date has passed. |
| DELETE | `/schedules/{task_id}` | Deletes the task. |
| POST | `/schedules/resume` | Continues a conversation **one minute after the engine's quota resets** (`reset_at`). Creates a `once` task with `resume=true`. Only accepts dates between 1 day ago and 30 days from now. |
| POST | `/schedules/{task_id}/run` | Runs now, without checking the fingerprint. 409 if no slot is available. |

**Pitfalls**

- `POST /schedules/resume` validates the date with `SVR-04`: a past date would run immediately, and a very far-off one never would.
- `PUT` calls `replace` on the store and **not** `update`: the `enabled` field is kept, but `next_run` is recalculated, and a `once` task whose date has passed responds 400.
- Tasks created from a paired phone are stopped when the owner revokes that device (`disable_of`).

### 16. Owner notices

Loro notifies the owner about things an agent leaves waiting for a decision, through two channels: **inside the app** (a notice in each turn's `done` message) and **outside** (an optional webhook, e.g., ntfy, Telegram, or Home Assistant). In addition, when an MCP tool needs approval, it asks with the permission card.

#### 16.1 `owner_notices.py`: in-app notices (C-54)

**Purpose:** a generic notice `{kind, title, id}` that travels inside the `done` event (`owner_notices` field). Clients write the sentence according to the type and open the screen where it is reviewed; activity counts pending ones.

- `ORCHESTRATOR_PROFILE = "orchestrator_profile"`: an orchestrator profile proposed by an agent. Reviewed in Settings → orchestrator, "Pending proposals".
- `owner_notice(kind, title, ref)`: title truncated to 120 characters.
- `merge_notices(*groups)`: removes duplicates (same type and id, or same title if there is no id) in order, because one turn can repeat what another said.

Proposed **memories and skills** do not go through here: they arrive in the chat with the turn's `done` (section 2).

#### 16.2 `owner_permission.py`: asking the owner for permission from a tool

**Purpose:** when the mode is "ask first" or safe mode, the engine asks permission before running commands, but Loro's MCP tools are **pre-approved** in the engine (otherwise, the engine could not call them). That is why the **tool itself** asks.

**Flow of `ask_owner(grant, tool, title, detail)`**

1. Without a live turn or runtime (`runtime`/`live_run`), **rejects**: "Nobody can answer in this turn."
2. Shows only **one card at a time** (`pending_permission_id`); if there is another, waits up to 600 s and, if still present, rejects.
3. Publishes a `permission_request` event with an identifier and a random verification value (`nonce`).
4. Waits up to **600 s** for the answer. Without an answer: rejects with code `unanswered`.
5. Publishes `permission_resolved` and returns `(approved, reason)`.

The answer arrives via `POST /chat/permission` (`routes/background.py:545`), which calls `answer_tool_permission`; that function wakes only the tool waiting on that identifier.

**Pitfalls**

- A tool stays blocked for up to 10 minutes waiting for the owner. The engine waits for tools up to 930 s (`ENGINE_TOOL_WAIT_SECONDS`, section 9), so the wait fits.
- There can only be one permission card on screen. Two tools at the same time take turns.

#### 16.3 `notify_webhook.py`: out-of-app notice (AVI-12)

**Purpose:** a single webhook configured by the owner (`notify_webhook_url` in config, `config.py:401`). It receives **only a short text**: never the conversation or the agent's reply.

**Messages** (`NOTICES`, translatable): `permission_request` ("Loro needs your approval…"), `question`, `error`, `done`, `terminal` ("a terminal command has finished"), `changes` ("there are changes pending approval"). `notice_for(event)` chooses one based on the event; a `done` from an isolated copy without a branch counts as `changes`.

**Delivery:** `send(url, message)` makes a plain-text POST with the `X-Title: Loro` header, with a 5 s timeout, **in the background** (`asyncio.to_thread`). A slow or down receiver does not hold up the turn: if it fails, only a warning is written to the log.

**Validation:** `valid_webhook(url)` accepts `http` or `https` with a host, up to 300 characters.

**Who calls it**

| Source | Event |
|---|---|
| `run_service.py:444` | events of each turn (permission, question, error, done) |
| `run_service.py:513` | turn error |
| `server.py:338` | terminal command finished (`terminal`, checked every second) |
| `routes/background.py:160` | background run events |
| `audit.py:58` | security alerts: device paired, token regenerated, remote terminal enabled, many failed attempts, sensitive paths mentioned |
| `scheduler`/`routes/schedules.py` | scheduled task finished |

**Pitfalls**

- The webhook **leaves the computer's network** toward the owner's URL. `routes/setup.py:222` hides it in the configuration sent to devices (`notify_webhook_hidden`), but the server stores it in plain text.
- Audit alerts (`audit.py`) use the same webhook: an owner who configures it also receives security alerts.
- Notices are not retried: if the webhook is down, the notification is lost; there is no retry queue.

### 17. Activity

"Activity" answers two questions for the owner: **what is working right now and what is waiting for a decision** ("Waiting for you"), and **what has happened** (turn history, with security alerts). Part of the information is in memory (lost on restart) and part is on disk.

```mermaid
flowchart LR
    subgraph In memory
      SL[RunSlots: active turns] --> AS[ActivityService]
      BJ[background_jobs: orchestration] --> AS
      BD[ActivityBoard: 'done', 'failed', 'changes']
      AS --> INB[/GET /inbox/]
      AS --> CNT[/GET /inbox/count/]
    end
    subgraph On disk
      RJ[(run_journal: interrupted turns)]
      TA[(turn-activity.sqlite3<br/>steps and timings)]
      SR[(schedule-results.json)]
      CP[(conversation copies)]
      AU[(audit: alerts)]
    end
    AS --> RJ
    AS --> SR
    AS --> CP
    HIS[/GET /activity/] --> RJ
    HIS --> AU
```

#### 17.1 `activity.py`: steps and timings of each turn

**Purpose:** store what a completed turn did (its steps, tools, and timings), so it can be shown again when reopening the conversation. **Timings are measured by the server**, not the engine.

**Classes**

- `TurnActivity`: during the turn, records `status` events that carry `tool_name`. Each step is identified by `step_index` (or by position) and accumulates `detail`, `output`, `paths`, `command`, `exit_code`, and `step_state`. `timing()` returns start, end, and duration (minimum 0.1 s). Created by `routes/streams.py:69`.
- `ActivityStore(path)`: `activity` table (id, engine, conversation_id, reply, steps, timing) in `data_dir/turn-activity.sqlite3`.
  - `save(engine, conversation_id, reply, activity)`: stores **the SHA-256 hash of the reply** (not the text) along with the steps and timings. Without a reply, stores nothing.
  - `enrich(engine, conversation_id, messages)`: iterates through assistant messages from back to front, finds the row with the same hash, and **attaches** to each message its steps (before the thought), its timings, and `created_at`. Uses an increasing index, so repeated replies match in order.

**Pitfalls**

- Steps are matched by **hash of the text**: if the engine changes a single character of the reply when reopening it, the steps are not shown.
- `server.py:211-212` opens **the same file** `turn-activity.sqlite3` for `ActivityStore` and for `TaskStore`. Each has its own tables, but they share the file: any schema change in one affects the other. It was not verified in this chapter that `TaskStore` uses separate tables (see `task_store.py`, outside the list).

#### 17.2 `activity_board.py`: state of each conversation

**Purpose:** the badge next to each conversation and each engine: "waiting", "running", "changes", "failed", or "done". In memory only.

- `STATES = ("waiting", "running", "changes", "failed", "done")`, from most to least urgent.
- `finished(conversation_id, engine, outcome, changes)`: a turn finished. `changes` takes priority over the outcome. **Stopping a turn leaves no badge**: the owner did it themselves.
- `seen(conversation_id)`: viewing the conversation clears the unread state, unless changes remain pending approval.
- `resolved(conversation_id)`: removes the badge.
- `items(working)`: combines what remains unseen with running turns (`waiting` if waiting on the owner, `running` otherwise). A conversation without an id is marked by its engine (`new:<engine>`).

#### 17.3 `activity_service.py`: what is working and what is waiting

**Purpose (REV-068):** facade that gathers the sources for "Waiting for you", the live activity notice, and badge counts. Built in `server.py:448` with the server's components.

**What is working** (`working()`): the turns in `RunSlots` and the background delegations of each orchestration.

**What is waiting for the owner** (`inbox_items()`), by type:

| `kind` | Source | What it means |
|---|---|---|
| `permission` / `question` | running turns with a pending permission or question | An agent is asking for permission or an answer. Orchestration executors have their own row (`executor_permissions`). |
| `background` | background delegations | An orchestration is working on its own; dismissing the row cancels it. |
| `changes` | conversation copies with files pending approval | Changes waiting for approval (C-21: Git is only checked if the files could have changed since the last check). |
| `scheduled` | `schedule-results.json` | Result of a scheduled task (section 15). |
| `undelivered` | executor reports that did not reach the lead | Because "the project stayed busy", "the lead could not start", or "the server restarted". |
| (team) | `team_talk.owner_items` | A team question that only the owner can answer (CAP-13). |
| `abandoned` | `abandoned_runs` | Canceled because nobody answered the permission. |
| `interrupted` | `run_journal.interrupted` | Turn that the server did not finish because it restarted. |

**Counters** (`inbox_count()`): counts the rows of `inbox_items` with a **5 s cache** and a lock (SVR-15), because `/status` is requested frequently.

**Pending proposals** (`pending_proposals(workdir)`): pending memories and skills (`COUNT(*)` in SQLite, section 2.1), plus orchestrator suggestions. The latter are computed from the results of the last **90 days**, discarding the ones the owner rejected (`aptitude.suggestions`), plus capabilities still open (`capability_probes`) and pending proposed teams. 15 s cache (`orch_suggestions_cache = TimedValue[int](15.0)`, `server.py:278`).

**Live message:** `message()` returns the `activity` event with the board items. `publish()` sends it through the notice queue. Clients receive it on every change.

**Pitfalls**

- Rows for running work (permissions, questions, turns) live in memory: when the server restarts, they disappear. What the turn journal does keep reappears as `interrupted`.
- `forget_count()` resets the cache to zero; `inbox_count()` recomputes it on the next call.

#### 17.4 `routes/activity.py`: endpoints

238-line file with **9 endpoints**.

| Method | Path | What it does |
|---|---|---|
| GET | `/inbox` | What is waiting for the owner (all rows from `inbox_items`), plus a row for proposals to review (memories and skills → knowledge screen; orchestrator → its settings). Includes a spoken phrase (`spoken.waiting_summary`). |
| GET | `/inbox/count` | Badge numbers: `count` and `pending_proposals`. Clients fetch it on every `activity` event. |
| POST | `/inbox/dismiss` | Removes a row. Depending on the `run_id` prefix: `background:` **cancels** the run; `undelivered:` discards the report; `team:` leaves it for later; `scheduled:` removes the result; the rest goes to abandoned turns or the journal. |
| GET | `/activity?limit=&before=` | History, newest to oldest (limit 1–100, paginated with `before`). Mixes journal turns and **security alerts** (only their text). Adds each orchestration's cost (`orchestration_costs`). |
| GET | `/runs/interrupted` | Interrupted turns that the user has not dismissed. |
| POST | `/runs/{run_id}/acknowledge` | Marks an interrupted turn as seen. 404 if it does not exist. |
| GET | `/tasks/by-conversation?engine=&conversation_id=` | Task that a conversation belongs to, with its linked conversations. `task: null` when there is none, without a 404 error. |
| GET | `/tasks/{task_id}` | Task and its conversations. 404 if it does not exist. |
| GET | `/tasks/{task_id}/export.md` | The full task in Markdown: each conversation with its messages (orchestrations with their assignments), with the project's secrets redacted. |

**Pitfalls**

- `/inbox/dismiss` with `background:` **stops** the run: removing a row for running work is not just hiding it.
- `/activity` sorts by date **after** combining turns and alerts; an unencoded `+` in `before` arrives as a space, and the code fixes it.
- `/inbox/count` counts without proposals, which are counted separately; a client that adds both must not double-count them.

### 18. Voice

Voice has three parts: **dictation** (speech-to-text with Whisper), **read aloud** (text-to-speech), and **spoken phrases** about work status. The first two can work **offline**, with models that are downloaded once. Microsoft online voices are used only if the owner allows it.

```mermaid
flowchart TD
    subgraph Dictation
      A[WAV audio] --> T[local_speech.transcribe]
      T --> W[28 s windows<br/>cut at silence]
      W --> WH[Whisper turbo<br/>sherpa-onnx]
    end
    subgraph Read aloud
      X[Text] --> TTS[POST /tts]
      TTS -->|online voice and allowed| MS[edge_tts / Microsoft]
      TTS -->|local voice or offline| LS[local_speech.speak]
      LS --> K[Kokoro int8 v1.0<br/>espeak-ng inside the model]
    end
    subgraph Phrases
      SP[spoken.py] --> FR["Waiting for you: …"]
    end
```

**Where the models live:** in `data_dir/models` (`server.py:206`, `LocalSpeech(cfg_mgr.data_dir / "models")`). Models are not bundled with the app: they are downloaded **only when the owner asks**.

#### 18.1 `local_speech.py`: offline dictation and voice

**Purpose:** local models with `sherpa-onnx`. Downloads from fixed URLs (GitHub, `k2-fsa/sherpa-onnx`), **with a fixed SHA-256 checksum**, and dictation audio is **never written to disk**.

**Models** (`MODELS`):

| Name | Model folder | Downloaded size | Use |
|---|---|---|---|
| `dictation` | `sherpa-onnx-whisper-turbo` | 563.8 MB | Whisper turbo (speech-to-text), one language in memory at a time (about 1 GB according to the code). |
| `voice` | `kokoro-int8-multi-lang-v1_0` | 132.4 MB | Kokoro int8 v1.0 (text-to-speech). |

**Voices** (`VOICES`): 3 in Spanish (`ef_dora`, `em_alex` → "Álex", `em_santa`), 20 in US English, and 8 in British English. Default: `ef_dora` for Spanish and `af_heart` for English. If the requested voice is not for the active language, the language's default is used (a voice from another accent would read with the wrong accent).

**`espeak-ng`:** there is no separately installed `espeak-ng`. Kokoro uses its own `espeak-ng-data` folder and dictionaries, which come **inside the model archive** `kokoro-int8-multi-lang-v1_0`.

**Key functions and classes**

- `LocalSpeech(folder, opener)`: manages downloads, loaded models, and cached phrases. One lock (`_lock`) because the models do not support two concurrent calls.
- `download(name)` and `_fetch(archive, state)`: downloads in 1 MB chunks to a temporary folder. Aborts if the file exceeds the announced size by **more than 5%** (SVR-03) or if the checksum does not match. Only at the end is it moved into place: an interrupted download leaves nothing half-done. When finished, deletes previous versions (`replaces`).
- `start_download(name)`: in the background; returns `False` if already installed or downloading.
- `newer_published()`: checks every 6 hours if a newer version (`v1_1`, `v2_0`) exists at the same location. A network failure says nothing.
- `remove(name)`: deletes the model folder and unloads the loaded models.
- `transcribe(wav, language)`: reads the WAV (16-bit, between 8 kHz and 192 kHz, first channel only), discards near-silent audio (peak below 0.01, so Whisper does not hallucinate words), and splits it into **28 s windows** at the quietest point of the last 5 s (`windows`).
- `speak(text, language, speed, voice, pitch)`: generates audio with Kokoro. Pitch is changed by **resampling** (a higher-pitched voice is the same recording played faster, so it is requested slower so the duration stays unchanged). Then it boosts the volume (`louder`: average level around −18 dBFS, peak capped at 0.95 and maximum gain ×4) and returns a WAV.
- Cached phrases: up to **64**, only texts of **120 characters or fewer**. Short phrases repeat often, so they are synthesized once.
- `warm_up(language)` and `warm_up_dictation(language)`: load the model on startup, so the first reply does not pay the loading cost (the first transcription took about 2.7 s, versus 1 s afterward, according to the code).

**Pitfalls**

- `read_wav` **only accepts 16-bit**. Another format gives "That is not a WAV recording" (400).
- A model that is not installed or whose library is missing raises `SpeechUnavailableError`: dictation responds 409, voice 502.
- Changing the dictation language **unloads** the other model from memory (only one at a time).
- `_forget_old_voices` deletes `vits-piper-*` folders on startup, from the voice before Kokoro.

#### 18.2 `spoken.py`: spoken phrases

**Purpose:** short phrases to read aloud the result of checks and what is waiting for the owner. They are built from data the server already has: **they spend no tokens** from any engine.

**Key functions**

- `check_summary(kind, output, exit_code)`: a sentence for a test or lint run. The shape is "<name>: all N passed", "<name>: F failed. P passed. First in <file> line N." (the exact sentences come from `server_es.txt`). Recognizes `unittest`, Gradle, `pytest` (`passed`/`failed`), `ruff`/`mypy` ("Found N errors"), and `eslint`/`tsc` by success text.
- `report_checks(reports)`: reads the `Comandos` (or `Commands`) lines from executor reports, with `→` or `->` arrows, and summarizes test, lint, and build checks (up to 4). The last run of each type counts.
- `took(seconds)`: "Took 3 minutes." for turns of one minute or more; empty string if less.
- `waiting_summary(items, proposals, unseen)`: the "Waiting for you" sentence (in English, "Waiting for you: …"; in Spanish it starts with "Te esperan: …") plus unseen finished turns and background jobs.

**Pitfalls**

- Phrases go through `i18n.t` with the key **in English**; the Spanish version is in `server_es.txt` in `English=>Spanish` format. A new phrase without that line is spoken in English (see the strings section of the development doc).
- `spoken.py` uses `from loro_api import i18n`, with the absolute package name, unlike the other modules (which use `from . import i18n`). It works because the package has the same name, but it is a special case to keep in mind if the package is renamed.
- Parsing test results is heuristic: an output format it does not know yields "no data" (`None`) and the phrase only says whether it exited with an error or not.

#### 18.3 `routes/voice.py`: endpoints

162-line file with **8 endpoints**.

| Method | Path | What it does |
|---|---|---|
| GET | `/health` | Fixed response `{status: ok, service: loro-api}`. No authentication in this file's code (the access check is done by the middleware; not reviewed here). |
| GET | `/tts/voices` | Voices available for the active language: local (only if the model is installed and the library exists) and online. |
| POST | `/tts` | Reads text aloud. Returns MP3 (online voice) or WAV (local). |
| GET | `/speech` | Status of voice and dictation: installed, downloading, bytes received, error. |
| POST | `/speech/models/{name}` | Starts downloading `dictation` or `voice` in the background. 409 if the library is missing. |
| DELETE | `/speech/models/{name}` | Deletes a model. 409 if it is downloading. |
| POST | `/speech/transcribe` | Receives the WAV in the request body and returns `{text}`. Size limit `MAX_CHAT_UPLOAD_BYTES`. |
| GET | `/files/{file_id}` | Downloads a registered file (one an agent attached or one uploaded by `/workspace/attach`). |

**Flow of `POST /tts`**

1. Strips any project secret or the access token from the sentence (`VOZ-04`): the text may be sent to Microsoft.
2. If the voice is not local and the owner allows online voices (`allow_cloud_voice`, REV-013), requests the first chunk from `edge_tts`. If that first chunk fails, **falls back to the local voice**. If it arrives, streams the response.
3. Local voice: speed from `rate` (`+10%` → ×1.1, between 0.5 and 2), pitch from `pitch` (`+10Hz` → ×1.2, between 0.7 and 1.4). A semaphore (`tts_gate`) allowing **one** synthesis at a time; if the client already left (`is_disconnected`), responds 499 without synthesizing.
4. Text longer than 1800 characters: truncated.

**Pitfalls**

- With online voice enabled, the text **leaves the computer** toward Microsoft (limit of 1800 characters per request).
- `POST /tts` with a local voice without the model installed responds **502** ("there is no internet and the local voice is not downloaded"), even if the user has internet but has not enabled online voice.
- `GET /files/{file_id}` looks first in the downloads registry and then in the temporary uploads folder (with prefix). A registered path that now points to a protected file responds 404.

### 19. Initial setup and diagnostics

Groups two things: the **server's own pages and settings** (macOS permissions, engines, TLS, token, logs) and the **step-by-step help** that accompanies the setup screens (`setup_help.py`). Both are served from the server so web and Android explain the same thing.

```mermaid
flowchart LR
    W[Web /setup] --> S[routes/setup.py]
    A[Android Settings] --> S
    S --> CFG[(config.py<br/>cfg_mgr)]
    S --> AU[audit.py]
    S --> ENG[engine_setup<br/>detect and test engines]
    S --> TLS[tls / tailscale]
    S --> SH[setup_help.repository_help]
    MW[middleware.py] -. decides who can .-> S
```

#### 19.1 Who can do what (`middleware.py`)

The middleware enforces the general access rules. Some routes in `routes/setup.py` add their own checks, such as the proxy mode check in `POST /api/setup/config`.

- `/devices`, `/pair/code`, `/audit`, and `/api/setup/*` reject devices that are not the master token when the request **does not come from the local network**, and writes to `/api/setup/*` reject them **also** from the local network.
- `/logs/config` and `/logs/clear` reject devices that are not the master token **outside the local network**. Paired phones can read `/logs`.
- `/updates` and `/mcp/config` (write) reject non-masters **outside the local network**.
- A **read-only** device cannot make any write (POST, PUT, PATCH, DELETE, except logging out), open WebSockets, or use `/terminal`, `/logs`, or `/maintenance/diagnostics`.
- Some routes also check `is_direct_local_scope`: detecting an engine, changing engines, remote terminal, or isolated copies require being **at the computer**.

#### 19.2 `setup_help.py`: step-by-step help

**Purpose:** steps with text and, when needed, the **command to run on the server computer**. Serves the update repository setup screens (section 11).

- `classify_git_error(stderr)`: classifies the Git error into `auth`, `network`, `not_found`, `certificate`, or `other`.
- `repository_help(repository, kind, system)`: depending on the problem:
  - `""`: there is no problem and returns nothing.
  - `empty`: access works but there are no releases; teaches how to publish them with tags (`git tag server-v…`, `app-v…`).
  - `missing` or `invalid`: teaches how to enter the repository URL (with `git remote get-url origin`).
  - `network`, `not_found`, `certificate`: explanations and, for network, `git ls-remote --tags`.
  - SSH URL (`git@…`): create an `ed25519` key, copy it to the Git server, and test with `ssh -T`.
  - HTTPS URL (default): enable the credential helper for the OS (`osxkeychain` on macOS, `manager` on Windows, `store` on Linux, with a warning that it stores the key unencrypted), create an access token, and query the repository once.

**Localization pitfall:** some strings in this file **do not go through `i18n.t`** and would show up in Spanish in any language: "Servidor", "Vale https://servidor/usuario/Loro.git o git@servidor:usuario/Loro.git." and "Prueba desde ese equipo". This contradicts the strings rule in section 7 of the development doc ("no visible text without both versions"). Commands are not translated, which is expected.

#### 19.3 `routes/setup.py`: endpoints

459-line file. It has about **thirty registered routes**, with several aliases. They are grouped as follows.

**Web pages and files** (`web_files`, REV-006): `/`, `/app`, and `/chat` (chat), `/setup` and `/ui` (settings), `/welcome`, `/manifest.webmanifest`, `/sw.js`, `/icon-192.png`, and `/icon-512.png`. The files come from the package's `web/` folder. If the file is missing, 404.

**Status and macOS permissions**

| Method | Path | What it does |
|---|---|---|
| GET | `/api/setup/permissions` | Server status: OS, hostname, data folder, config, autostart, TLS, local address, disk access (`disk_access_ok`), external volumes, and local network access (`local_network_ok`). Each check has at most 1.5 s. |
| POST | `/api/setup/open-privacy?area=` | On macOS, opens the privacy panel (`all_files` or `local_network`). On other systems responds `ok: false`. |
| POST | `/api/setup/onboarding-complete` | Marks the first-run wizard as finished. |
| GET | `/api/setup/state` | Setup state. The owner's token is returned only to someone who already has it (master session or `Bearer` header). The webhook URL is hidden from everyone else. |

**Engines**

| Method | Path | What it does |
|---|---|---|
| GET | `/api/setup/engines` | Catalog, settings, and live status of each engine. |
| POST | `/api/setup/engines/{engine_id}/detect` | Finds the engine executable and saves it. Only from the computer itself (403). |
| POST | `/api/setup/engines/{engine_id}/test` | Tests the engine. |

**TLS, Tailscale, and token**

| Method | Path | What it does |
|---|---|---|
| GET | `/api/setup/tls-cert` | Downloads Loro's certificate (`loro.crt`) to install on the device. 404 if there is no active certificate. |
| GET | `/api/setup/tailscale` | Name of the computer's Tailscale network, if any. |
| POST | `/api/setup/tailscale/certificate` | Requests a certificate from Tailscale, sets it as "custom" TLS, and sets the public address. 409 if it fails. |
| POST | `/api/setup/token/regenerate` | Generates a new token. By default **expels all devices** and stops the scheduled tasks they created (`disable_of(None)`); with `expel_devices: false` it does not. Closes open connections. |

**Settings**

| Method | Path | What it does |
|---|---|---|
| GET | `/config` | Settings a paired phone can read: isolated copies, language, how changes are handled (`approve` or `branch`), and file types. |
| PUT | `/config` | Changes those same settings. Disabling isolated copies is allowed only from the computer (403, REV-011). |
| POST | `/api/setup/config` | Full server settings (host, port, TLS, remote terminal, online voice, webhook…). Requires direct access from the computer to send engine settings or change remote terminal, online voice, or proxy mode. With proxy active, the master token allows turning it off remotely if that is the only setting sent. If host, port, or TLS changes, **restarts the server** 0.25 s later. An invalid webhook responds 400. |
| GET | `/api/setup/secrets` | Only the **names** of secrets per project. |
| POST | `/api/setup/secrets` | Saves or deletes a secret for an open project. Logs to audit without the value. |

**Audit and logs**

| Method | Path | What it does |
|---|---|---|
| GET | `/audit` | Recent security events, without values. Owner only outside the local network. |
| GET | `/api/setup/logs` and `/logs` | Recent lines, log configuration, statistics, and whether the caller can manage them (`can_manage`). |
| PUT or POST | `/api/setup/logs/config` and `/logs/config` | Changes log configuration (owner only outside the local network). |
| POST | `/api/setup/logs/clear` and `/logs/clear` | Clears logs (owner only). |
| GET | `/api/setup/logs/download` and `/logs/download` | Downloads logs as `loro-logs.txt`. |

**Startup**

| Method | Path | What it does |
|---|---|---|
| POST | `/api/setup/autostart` | Enables or disables autostart with the OS. Error 500 if the OS refuses. |
| POST | `/api/setup/restart` | Requests a server restart. In headless mode, replies that it must be restarted manually. |

**Pitfalls**

- `/api/setup/config` requires direct access when sending `engines` and when changing the value of
  `allow_remote_terminal`, `allow_cloud_voice`, or `behind_proxy`. To turn off an active proxy remotely,
  the route checks that the request is authenticated as `master` and that the only setting is `behind_proxy: false`.
- Changing the host to an address other than `127.0.0.1` enables self-signed HTTPS **by default** if TLS mode was off (SEG-03).
- `POST /api/setup/token/regenerate` without a body expels all devices. Anyone who wants to keep paired ones must send `expel_devices: false`.
- Each log route has two names, the web one and the API one (`/logs…` and `/api/setup/logs…`), and both lead to the same code.

### 20. Subagents, copies, and modules without their own chapter

#### 20.1 `subagents.py`: subagents of a turn

**Purpose:** a subagent is the helper launched by an agent (Claude's `Task`/`Agent` tool, Antigravity's `invoke_subagent`, OpenCode's `task`). This module fixes **a single contract** for all engines, so web and Android draw the same thing.

**Public shape of a subagent** (a dictionary): `id`, `role` (what it was asked to do), `type_name` (`general-purpose`, `Explore`…), `done`, `state` (`running`, `done`, or `failed`), `started_at`, `ended_at`, `last_action` (`label`, `detail`, `tool_name`), `tool_count`, `tokens` (new tokens: input, cache write, and output), `report`, and `report_truncated` (only on finish, truncated to **4000** characters). The old fields `detail` and `step_count` are kept for compatibility (`refresh_compat`).

**Class `SubagentTracker(runtime)`**: live state of the subagents of **one turn**, stored in `runtime["subagents"]` and their activity in `runtime["subagent_activity"]`.

- `start`, `action` (counts tools, keeps the last one and its activity log, maximum 60 lines), `action_done`, `usage` (tokens per API response, without double-counting the same response), `said` (the last thing it said, used as fallback for the report), `finish`, `due`, `close`.
- **Rate limit:** at most one event per subagent every **0.5 s**; start and finish are always sent. What is held back goes out via `due()` or when closing the turn (`close`), and whatever was still running when the turn closed ends as `failed` if the turn was cut off.
- The report is taken in this order: what the subagent delivered, the last thing it said, or the default value.

**Pitfall:** a subagent that finishes without a report and without text leaves the `report` field empty; clients must tolerate it.

#### 20.2 `routes/terminal.py`: remote terminal, consoles, preview, and execution

202-line file with **13 endpoints**. Almost everything requires the owner to have enabled **remote terminal** (`allow_remote_terminal`, changed from the computer): otherwise, 403.

**Preview of the project's application** (see 13.7)

| Method | Path | What it does |
|---|---|---|
| POST | `/preview` | Creates a 30-minute ticket for a local port. Rejects Loro's port (400) and denied ports (`DENIED_PORTS`, 400), and saves the port in the project history. Returns `path: /preview/<ticket>/`. |
| GET | `/preview-ports?project=` | Ports seen previously in the project. |
| GET | `/preview/{ticket}/{path}` | Serves the app on that port. **No token**: the ticket is the only control (the middleware lets `/preview/…` through, `middleware.py:470`). `GET` only. 404 if the ticket expired or the terminal was turned off; 502 if the service does not respond. |

**Command profiles** (saved in state, per project)

| Method | Path | What it does |
|---|---|---|
| GET | `/terminal/profiles?project=` | Project commands: saved, recipe, and detected (`merged_project_actions`, section 13.2). |
| POST | `/terminal/profiles` | Saves a command with name and confirmation. |
| DELETE | `/terminal/profiles?project=&name=` | Deletes a saved command. |

**Interactive consoles** (section 13.8)

| Method | Path | What it does |
|---|---|---|
| GET | `/terminal/sessions?project=` | Project consoles and whether the OS supports PTY. |
| POST | `/terminal/sessions` | Opens a console. 501 if the OS has no PTY (Windows); 409 if too many are already open. |
| GET | `/terminal/sessions/{session_id}?cursor=` | Reads output from a cursor. `reset: true` if the cursor is older than the buffer. |
| POST | `/terminal/sessions/{session_id}/input` | Sends text. Returns `at_prompt`: whether it went to the shell prompt or to a running program. |
| POST | `/terminal/sessions/{session_id}/resize` | Resizes (rows and columns). |
| DELETE | `/terminal/sessions/{session_id}` | Closes the console (SIGHUP and, after 3 s, SIGKILL). |

**Running a one-off command**

| Method | Path | What it does |
|---|---|---|
| POST | `/terminal/exec` | Runs a shell command **once** and requires an open project. Returns 403 if remote terminal is off and 400 if the command is empty. Closes `stdin`. Timeout of 120 s (default 30). Maximum output of 40,000 characters (stdout) and 20,000 (stderr). If it times out, terminates the process group. The run result is returned in HTTP 200 with `ok`, `returncode`, and the output. System errors use `returncode: -1`. |

**Pitfalls**

- The middleware rejects read-only devices with 403 before reaching `/terminal/exec` (section 19.1). Execution uses the server user's permissions.
- `/preview/{ticket}/…` does not require a token. Anyone with a ticket sees the app on that port for 30 minutes. That is why the ticket is random and `DENIED_PORTS` blocks sensitive services.
- `POST /terminal/exec` does not return an HTTP error when the command fails: you must check `ok`.

#### 20.3 `routes/artifacts.py`: artifacts gallery

36-line file, **2 endpoints**: `GET /artifacts?workdir=` (list of project artifacts, including whether the file still exists and its size) and `DELETE /artifacts/{artifact_id}`. Deletion only **removes it from the list**: the file stays on disk (section 13.5).

#### 20.4 `routes/sandbox.py`: apply or discard copies

48-line file, **2 endpoints**. "Copies" (or "drafts") are the working copies where a turn changes files before the owner approves them. This file only **applies** or **discards** them; copy management (`CopyStore`) is in `conversation_copies.py`, which was not read in this chapter.

| Method | Path | What it does |
|---|---|---|
| POST | `/sandbox/{sandbox_id}/apply` | Brings into the project folder what the conversation changed in its copy. If there is a conflict, **touches nothing** and responds 409 with the message. On apply, marks the conversation as seen and publishes activity. |
| POST | `/sandbox/{sandbox_id}/discard` | Discards the copy. |

Both check first (`idle_copy`) that the copy exists (404) and that neither the project nor the conversation is busy (409).

#### 20.5 `routes/maintenance.py`: news, storage, and diagnostics

69-line file, **4 endpoints**.

| Method | Path | What it does |
|---|---|---|
| GET | `/news` | Release notes for the current version (`release_notes.latest`). |
| GET | `/maintenance/storage` | Space used by each Loro data category (`maintenance.storage`). |
| POST | `/maintenance/clean` | Frees a category (`category`). Responds 409 if an agent is working. Does not delete what is waiting in the message queue (pending attachments). Returns what was freed. |
| GET | `/maintenance/diagnostics` | Plain-text diagnostic report: version, main settings, engines, storage, and logs, with the token redacted. Downloaded as `loro-diagnostics.txt`. |

**Pitfalls**

- `/maintenance/clean` with `category: "logs"` requires being the owner or at the computer (403). For the other categories, the middleware does **not** have an owner rule for `/maintenance/…`: a paired device with full control (not read-only) can clean them from outside the computer. A read-only device is blocked, because the read-only rule covers all writes.
- `/maintenance/clean` measures size before and after: if another process writes to that category, the "freed" number can be misleading.
- The diagnostic report includes logs. Only the access token (`config.api_token`) is passed as a value to redact; per-project secrets are **not** redacted in the report, so if a log contains them, they appear as is.

#### 20.6 Working copies and encrypted backups

There is no "encrypted backups" module on the server: searching for `cifr` and `encrypt` in `server/loro_api` finds none. Working copies do exist (`conversation_copies.py`, `turn_copies.py`, and the `data_dir/copies` folder used by `/fs/image`, `/fs/artifact`, and the Git routes to recognize managed copies). Their logic was not read in this chapter. What is confirmed in the files read: copy isolation is decided in `scheduler` (`reserve_slot` with `isolate`) and apply or discard in `routes/sandbox.py`.

### 21. What remained unclear

This chapter was written by reading the code. These are the parts that were **not** checked or fall outside the assignment, so whoever reviews it knows where to look.

1. **Modules outside the list** that appear in this chapter's code and were not read: `team_talk.py` and `orchestrator/` (exact team message limits, e.g., "5 per task"), `conversation_copies.py` and `turn_copies.py` (working copies), `task_store.py` (tables it shares with `ActivityStore`, see 17.1), `engines.py` (`discover_projects`, `process_group_kwargs`), `context.py` (`workspace_root`, `ensure_registered_project`), `project_access.py` (except `workspace_call`), `server_shared.py` (`max_upload_bytes_for`, `ALLOWED_UPLOAD_EXTS`), `commands.py`, `one_shot.py`, `diff_limit.py`, `diffstat.py`, `turn_changes.py`, `executor_permissions.py`, `abandoned_runs.py`, `run_journal.py`, and `prompt_queue.py`.
2. **`middleware.py`** was only read on the lines that set permissions for setup, logs, terminal, and preview. Full authentication was not reviewed.
3. **`builtin_skills/loro-para-agentes/SKILL.md`** (94 lines) was not read in full; its description in this chapter is based on its name and the code that installs it.
4. **Tests** (`server/tests/`) were neither read nor run. This chapter is documentation: no code was changed.
5. **`routes/sprint`** does not exist in the repository; there is nothing to document.
6. **Timeout of `POST /git/generate-commit`:** the chapter does not verify how long the engine takes to answer; `one_shot.ask_without_tools` is treated as a black box.
7. **Scheduled task watcher service:** the 30 s frequency is taken from `server.py:340`; it was not verified that the loop stops cleanly on server shutdown beyond task cancellation.
8. **Untranslated strings** found in `setup_help.py` (section 19.2). They were not fixed: the assignment is to document, not change code.
9. **Phrases from `spoken.py`**: the Spanish form of the phrases (section 18.2) was not verified phrase by phrase against `server_es.txt`.

**Findings for the team to review** (not fixed, because the assignment was to document):

- `POST /git/commit` returns 200 even if the `push` fails (section 14.7).
- `POST /git/revert` deletes an untracked file without going through the trash (section 14.7).
- `POST /git/stash` does not validate `action` against a fixed list (section 14.7).
- `server.py:211-212` opens the same `turn-activity.sqlite3` for `ActivityStore` and `TaskStore` (section 17.1).
- `POST /terminal/exec` runs any shell command when the remote terminal is enabled (section 20.2).
- `/maintenance/clean` applies the owner check only to `logs`; the other categories remain open to any device with full control, from outside the computer (section 20.5).
- Strings in `setup_help.py` without `i18n.t` (section 19.2).

This list collects what showed up while reading; it is not a full security review, which the assignment did not ask for.



---
# 5. Web client: pages, scripts, styles, local state, and tests

> Technical chapter on the Loro web client (`server/loro_api/web`). It is written by reading the actual code as of the
> writing date (2026-12-14). Wherever something could not be verified, it is stated explicitly under “Pending verification”
> or “Pitfalls”. The server is not described here: routes are cited as the client calls them; their implementation is in
> chapters 01 to 04.

### Table of contents

1. [Scope and map](#1-scope-and-map)
2. [Pages and startup](#2-pages-and-startup)
3. [Architecture: classic scripts and globals](#3-architecture-classic-scripts-and-globals)
4. [Load order](#4-load-order)
5. [Styles: Tailwind, daisyUI, `--lo-*` variables, and themes](#5-styles-tailwind-daisyui---lo--variables-and-themes)
6. [JS file inventory](#6-js-file-inventory)
7. [Networking, session, and real time](#7-networking-session-and-real-time)
8. [The chat: `chat/01` to `chat/12`](#8-the-chat-chat01-to-chat12)
9. [Orchestrator on the web: `LoroOrch`, `LoroOrchLive`](#9-orchestrator-on-the-web-loroorch-loroorchlive)
10. [Team view and subagents](#10-team-and-subagents-view)
11. [Knowledge, skills, prompts, MCP, relays, and notices](#11-knowledge-skills-prompts-mcp-relays-and-notices)
12. [Project](#12-project)
13. [Terminal](#13-terminal)
14. [Voice and Live mode](#14-voice-and-live-mode)
15. [Settings (`setup.html`) and welcome (`welcome.html`)](#15-settings-setuphtml-and-welcome-welcomehtml)
16. [Shared components](#16-shared-components)
17. [Preferences and local storage](#17-preferences-and-local-storage)
18. [Internationalization](#18-internationalization)
19. [Web client tests](#19-web-client-tests)
20. [Checking syntax and running without Node](#20-checking-syntax-and-running-without-node)
21. [Known pitfalls](#21-known-pitfalls)
22. [Pending verification and risks](#22-pending-verification-and-risks)
23. [Checks performed in this review](#23-checks-performed-in-this-review)

---

### 1. Scope and map

The web client is what the owner sees in the browser: the conversation with the agents, the orchestrator, the project
workspace (explorer, editor, Git, terminal), and settings. It has no compiler or framework: they are HTML pages with
**classic scripts** (no `import` or `type="module"`) that share globals with one another.

```mermaid
flowchart LR
    subgraph Pages
        C[chat.html<br/>the app]
        S[setup.html<br/>Settings]
        B[welcome.html<br/>Welcome]
    end
    subgraph Scripts
        G[static/*.js<br/>feature modules]
        K[static/chat/01..12<br/>chat parts]
    end
    subgraph Server
        API[REST /conversations, /git, /workspace…]
        WS[/ws/chat and /ws/terminal]
        SSE[SSE: /orchestrations/stream,<br/>/tasks/relays/…/stream]
    end
    C --> G
    C --> K
    S --> G
    B --> G
    K --> API
    G --> API
    K --> WS
    G --> SSE
```

Code location (relative to `server/loro_api/web/`):

| Path | Contents |
|---|---|
| `chat.html` (≈110 KB) | The main page: inline CSS in `<style>`, markup, and the scripts in order. |
| `setup.html` (≈54 KB) | Settings. Loads `static/setup-*.js`. |
| `welcome.html` (≈28 KB) | First run (welcome and permissions). |
| `sw.js`, `manifest.webmanifest` | PWA service worker and installation manifest. |
| `icon-192.png`, `icon-512.png` | App icons (generated by `scripts/brand_icons.py`; not edited by hand). |
| `static/*.js` | 64 classic feature scripts (§6). |
| `static/chat/01..12-*.js` | 12 chat parts, loaded by `chat.html` (§8). |
| `static/*.css` | `theme.css`, `fonts.css`, `presentation.css`, `dialog.css`, `material-symbols.css`. |
| `static/vendor/` | Third-party libraries (§5.4). |
| `static/fonts/` | 13 `.ttf` fonts and the Material Symbols icon font in `.woff2`. |
| `static/*.svg` | `loro-cabeza.svg` (tab icon) and `loro-silueta.svg` (mask icon). |

No script is served from a CDN: `test_web12_no_google_fonts.py` (WEB-12) checks that pages do not load Google styles
or fonts, and icons come from `/static`.

### 2. Pages and startup

- **`chat.html`** is the app. It opens at `/`. The `<html>` element has `class="dark"` by default; `themes.js` and `presentation.js` apply the saved palette and mode. After that it loads the libraries and page scripts.
- **`setup.html`** is the Settings page. Its sections come from a list in `setup-core.js`: overview, connection,
  security, engines, projects, chat, voice, appearance, limits, MCP, and diagnostics. Navigation is handled by
  `setup-nav.js` and the last line of `setup-start.js` calls `init()`.
- **`welcome.html`** is the first run: it loads `engines-ui.js` (the engine cards) and calls
  `/api/setup/state`, `/api/setup/config`, `/api/setup/permissions`, `/api/setup/pair-code`, and
  `/api/setup/onboarding-complete`. It does not load `chat/*.js`.
- **`sw.js`** caches only the app shell (`SHELL_URLS`: the root, the manifest, the icons, `api.js`, and `ws.js`).
  Navigations that are not the shell go straight to the network. The cache version is `loro-shell-v6`; bumping it
  changes the cache and `activate` deletes the others.

#### Web session

`api.js` exchanges the one-time token from the link for an HttpOnly cookie (`POST /auth/session`). The token can
come in the URL fragment (`#token=…`): `consumeHashToken()` reads it, removes it from the address bar with `replaceState`,
and returns the string. If the server responds 401, `apiFetch` calls `onUnauthorized`; in the chat that opens the
token dialog (`askToken`) only once while it is open.

### 3. Architecture: classic scripts and globals

The entire client is written as **classic scripts**. There are three ways to expose something, and it is worth recognizing
them because the tests look for them:

1. **Global named `Loro*` on `window`**, in an IIFE: `window.LoroApi = (() => { … return {…} })();`. This is the most
   common form (e.g. `LoroWs`, `LoroDialog`, `LoroI18n`, `LoroSafe`, `LoroOrch`, `LoroKnowledge`, `LoroThemes`).
2. **`const LoroX = (() => …)()`** at script level. Like a classic-script `const`, it also lives in the shared
   global scope, but it is not a property on `window`. Used by, among others, `LoroGit`, `LoroDiff`,
   `LoroWorkspace`, `LoroRepo`, `LoroTerminal`, `LoroPreview`, `LoroSchedules`, `LoroPalette`, and `LoroCheckpoints`.
3. **Standalone functions and variables in `chat.html` and `static/chat/*.js`**: `let activeWorkdir`, `function
   executePrompt(…)`, `messages`, `ws`, `isStreaming`… They are the page's global state. The `chat/NN-*.js` parts
   are not modules: they are fragments of the same scope as `chat.html`, and they depend on one another by name.

Dependencies between modules: those that render or call the API use **`apiFetch`** (a global function on the page
with the same name; see §7), **`LoroI18n.t()`** for text (§18), **`LoroSafe.esc`** for escaping (§16), and
**`LoroDialog`** for prompting or alerting (§16). A script loaded before its dependencies fails at startup
with a `ReferenceError`; that is why order matters (§4).

**Globals written from two places** (pitfall): `window.voxInboxCount` is assigned in `chat/04-server-status.js` and in
`chat/05-conversations.js`; `window.activeSafeMode` in `chat/03-run-events.js` and in `chat/12-console-folders-commands.js`;
`window.__mermaidInited` in `chat/08-messages.js` and in `presentation.js`. The last one to execute wins. It has not been
verified whether this double write is intentional.

### 4. Load order

Actual order in `chat.html` (top to bottom). It matches the order in the code: each script can use everything from the previous ones.

```mermaid
flowchart TB
    A[legacy-storage.js<br/>migrates voxnode_ keys to loro_] --> B[wheel-latch.js]
    B --> C[i18n.js]
    C --> D[mermaid, defer]
    D --> E[loading.js<br/>wraps window.fetch]
    E --> F[themes.js · fonts.css · brand.js · presentation.js]
    F --> G[safe.js · rich-blocks.js · subagents.js · api.js · client-log.js · ws.js · engine-icons.js]
    G --> H[chat/01 → chat/12]
    H --> I[dialog.js · device-alert.js · tooltip.js · code-color.js · relay.js · knowledge.js · prompts.js · context-options.js · orchestrator.js · orchestrator-live.js · metrics.js · mcp.js · live.js]
    I --> J[xterm.js and addons · preview.js · templates.js · voice-input.js · image-editor.js · context-menu.js · artifacts.js · tools-tabs.js · chat-tabs.js]
    J --> K[recency.js · actions.js · command-palette.js]
    K --> L[schedules.js · terminal-view.js · terminal-screen.js · split.js · chat-split.js]
    L --> M[workspace.js · diff-view.js · git-workspace.js · pull-request.js · checkpoints.js · chat-states.js · repository.js · terminal-workspace.js]
```

Notes on the order, as they appear in `chat.html`:

- `legacy-storage.js` goes **first of all** so keys from previous versions are under their new name before
  anyone reads them (§17).
- `i18n.js` goes before almost everything else, because most modules call `LoroI18n.t` when loading (e.g.
  `live.js`, `knowledge.js`, `metrics.js`). Its `t` message depends on the saved preference (§18).
- `loading.js` goes early because it **replaces `window.fetch`** to show the loading bar (§7.3). Everything after it
  that calls `fetch` goes through that replacement.
- `split.js` goes before `chat-split.js` (which uses it) and `LoroSplit.attach(...)` is called on an inline line right
  after `workspace.js` for the width of the diff file list.
- `chat/01` to `chat/12` go **after** `api.js` and `ws.js` (they call them) and **before** `orchestrator.js` and
  `knowledge.js`, which in turn are invoked from the chat. This is a soft circular dependency: modules are
  defined first and called at runtime.
- The inline lines in `chat.html` (around lines 1383, 1410, and 1536) wire modules to the page:
  `LoroChatSplit.init({ workdir: () => activeWorkdir, … })` is one example.

There is an important **ordering pitfall**: `chat-split.js` loads after `chat/*`, yet `chat/*` calls
`LoroChatSplit` only at runtime. If it is moved, it breaks with no syntax error.

### 5. Styles: Tailwind, daisyUI, `--lo-*` variables, and themes

#### 5.1 Layers

| Layer | File | What it provides |
|---|---|---|
| Tailwind base and daisyUI components | `static/vendor/tailwind.css` | **Pre-built** CSS (≈175 KB, minified). The browser compiles nothing. |
| Loro CSS source | `tools/tailwind-build/input.css` | The `@tailwind base/components/utilities` layers and Loro's own rules (fonts, button outline, touch minimum…). |
| Configuration | `tools/tailwind-build/tailwind.config.js` | Scans `web/*.html` and `web/static/**/*.js` (excluding `vendor/`) to decide which classes to generate. Class-based dark theme (`darkMode: 'class'`). |
| Dependencies | `tools/tailwind-build/package.json` | `tailwindcss` 3.4.17, `daisyui` ^4.12.24, `@tailwindcss/forms`, and `@tailwindcss/container-queries`. |
| Build | `scripts/build_tailwind.sh` | Installs with `npm ci` if `node_modules` is missing and runs `npm run build`, which writes `static/vendor/tailwind.css` with `--minify`. |
| Loro variables | `static/theme.css` | `--lo-*` tokens and the default palette, with precomputed daisyUI colors. |

After changing a Tailwind class in `web/*.html` or `static/**/*.js`, you must re-run
`scripts/build_tailwind.sh`. **If it is not regenerated, the class does not exist in the CSS** and the element renders unstyled, with no
console error.

#### 5.2 `--lo-*` variables

Loro's colors are `--lo-*` variables in **RGB triplet** format (“138 180 248”), used as
`rgb(var(--lo-primary))`. The string `--lo-` appears 73 times in `theme.css`, 123 in `chat.html`, and 46 in `themes.js` (text occurrences, not declarations).

**Note to correct:** the project rules summary mentions
`--vn-*` tokens and `theme.css` with `html.light`. In the current code **there are no `--vn-*` variables**; the current prefix
is `--lo-*`. `html.light` does exist (see §5.3).

The daisyUI variables (`--p`, `--b1`, `--bc`…) are different: daisyUI v4 reads them as **OKLCH triplets**
(“76.61% 0.1083 259.79”). `theme.css` provides the ones for the default palette under the `html:root` selector (which beats
daisyUI's `:root`), and `themes.js` **recomputes** them from the active palette when it changes.

#### 5.3 Themes and palettes

- `themes.js` (`window.LoroThemes`) defines the palettes. Each has a dark and a light variant. The ids are:
  `loro`, `dracula`, `one`, `nord`, `tokyo`, `catppuccin`, `gruvbox`, `solarized`, `rosepine`, `monokai`, `retro`.
  Its `apply(themeId, light)` function writes the `--lo-*` and daisyUI variables onto `document.documentElement`.
- Light mode is the `html.light` class. Dark mode is `class="dark"` on `<html>` (the default in
  `presentation.js` is `theme: 'dark'`).
- `presentation.js` (`window.LoroPresentation`, `const`) stores appearance preferences in `localStorage` under
  the key `loro_<name>` (e.g. `loro_palette`, `loro_font`, `loro_brand`, `loro_chat_size`, `loro_chat_width`) and
  supplies the default value if missing. It applies font size and chat width as CSS variables.
- `brand.js` (`window.LoroStyle`) gathers **fonts, styles, and the assistant icon**, with the same ids as the
  Android app. Fonts are named `'lo-<name>'` (`@font-face` in `fonts.css`). The parrot paths
  (`PARROT`) must match those of Android and the tray (project rule; checked by
  `test_c72f_parrot_icon.py`).
- `fonts.css` declares 13 local fonts in `static/fonts/`: Fira Code, Geologica, IBM Plex Mono, IBM Plex Sans,
  Inter, JetBrains Mono, Literata, Plus Jakarta Sans, Roboto Mono, Source Code Pro, Space Grotesk, Ubuntu, and VT323.
  The Material Symbols icon font is `material-symbols-outlined.woff2`, loaded by `material-symbols.css`.

#### 5.4 Third-party libraries (`static/vendor/`)

| File | Use | How it is loaded |
|---|---|---|
| `tailwind.css` | Generated CSS (§5.1). | `<link>` in `chat.html`, `setup.html`, and `welcome.html`. |
| `mermaid-11.17.2.min.js` (≈3.5 MB) | Diagrams in responses. | `<script defer>` in `chat.html`. |
| `highlight.js` (≈1.2 MB) | Code block syntax colors. | Lazy-loaded from `code-color.js` only when a block with a known language appears. |
| `editor/codemirror.js`, `editor.css` | Workspace code editor (CodeMirror). | `editor.css` in `chat.html`; `codemirror.js` loads when opening the first file (§12.1). |
| `editor/editor.html` | Editor page for the **Android app**; the web client does not use it. | — |
| `xterm/` (`xterm.js`, `addon-fit`, `addon-search`, `addon-unicode11`, `xterm.css`, LICENSE) | Terminal. | Scripts in `chat.html`; see §13. |
| `README.md` | Origin and licenses of each library. | — |

#### 5.5 Style rules enforced by tests

- **Tailwind classes written in full.** Never build them with `${}` or from fragments: Tailwind 3 scans for classes as
  literal text in the sources, so a concatenated class never enters the generated CSS.
- **Controls = daisyUI components** (`btn`, `input`, `select`, `toggle`, `tab`, `modal`…) with their native shape.
  Loro only sets **color** (`--lo-*`) and **typography**. `input.css` does not write geometry (sizes, radii, shadows,
  margins), except for the **44 px touch minimum** inside `@media (pointer: coarse)`. `test_web_daisyui.py` checks this.
- **Density:** bars and panels use `btn-sm`.
- **Button animation:** `input.css` sets `--animation-btn: 0s` to remove the daisyUI “pop”, which jittered when
  re-rendering the chat.

Screenshots for visual review are produced with `scripts/capturas_anchos.py`.

### 6. JS file inventory

There are **76 scripts** in the client: 64 in `static/` and 12 in `static/chat/`. Libraries in `vendor/` are not counted.
The table in this section covers the 64 in `static/`; the 12 in `chat/` are in §8. Each row says how it is exposed and
what it does. The areas in the following sections expand on the more important rows.

| File | Global exported | Area | What it does |
|---|---|---|---|
| `legacy-storage.js` | (none; IIFE) | Compatibility | Copies `voxnode_*` keys to `loro_*` (§17). |
| `wheel-latch.js` | (none) | UI | Keeps wheel scrolling latched to the panel where the gesture started (§16.6). |
| `i18n.js` | `LoroI18n` | Languages | `ES` dictionary and `t()`; translates static markup (§18). |
| `loading.js` | `LoroLoading`; wraps `window.fetch` | Networking | Loading bar and “loading” blocks (§7.3). |
| `themes.js` | `LoroThemes` | Styles | Palettes and `--lo-*` and daisyUI variables (§5.3). |
| `brand.js` | `LoroStyle` | Styles | Fonts, styles, and the assistant icon. |
| `presentation.js` | `LoroPresentation` (`const`) | Styles | Appearance preferences in `loro_*` (§5.3). |
| `safe.js` | `LoroSafe`; `voxHelp` | Security | Text and attribute escaping (§16.1). |
| `rich-blocks.js` | `LoroRich` | Chat | `loro-chart` and `loro-actions` blocks in responses (§8.6). |
| `subagents.js` | `LoroSubagents` | Chat | “Subagents · N” chip, subagents card, and “N in parallel” groups (§10). |
| `api.js` | `LoroApi` | Networking | Cookie session and base `apiFetch` (§7.1). |
| `client-log.js` | `LoroReport` | Diagnostics | Sends client errors to `/client/log` (§7.4). |
| `ws.js` | `LoroWs` | Real time | Socket with reconnection and exponential backoff (§7.2). |
| `engine-icons.js` | `LoroEngineIcons` | Engines | SVG brand marks for the engines. |
| `engines-ui.js` | `LoroEngines` | Engines | Engine cards in Settings and welcome (§15). |
| `dialog.js` | `LoroDialog`, `LoroToast`, `LoroOwner` | UI | Prompt, confirm, and notify (§16.2 and §16.3). |
| `device-alert.js` | (IIFE) | Security | Notice for a newly paired device (§16.5). |
| `tooltip.js` | (IIFE; `#lo-tooltip`) | UI | A single tooltip for the whole page (§16.7). |
| `code-color.js` | (IIFE) | Chat | Lazy-loads `highlight.js` and colors code blocks. |
| `context-menu.js` | `LoroMenu` | UI | Single floating menu (⋮ and right-click) (§16.4). |
| `context-options.js` | `LoroContext` | Orchestration & chat | What Loro adds to each turn and how to trim it (`/context-options`). |
| `actions.js` | `LoroActions` | Shortcuts | Single list of actions and shortcuts (`Mod+K`, `Alt+…`). |
| `command-palette.js` | `LoroPalette` (`const`) | UI | Cmd+K / Ctrl+K: actions, projects, conversations, and files. |
| `recency.js` | `LoroRecency` | Lists | “5m”, “4h”, “1d” and list ordering. |
| `split.js` | `LoroSplit` | UI | Draggable splitters (“VoxSplit”) (§16.8). |
| `chat-split.js` | `LoroChatSplit` | Chat | Second conversation in a column (§8.9). |
| `chat-tabs.js` | `LoroTabs` | Chat | Open conversation tabs (§8.10). |
| `chat-states.js` | (IIFE; only with `?states=1`) | Visual testing | Shows sample states using the real renderer (§19). |
| `artifacts.js` | `LoroArtifacts` | Project | Project artifacts to reopen from any conversation (§12.3). |
| `image-editor.js` | `LoroImageEditor` (`const`) | Attachments | Crop and draw on a screenshot before sending (§12.4). |
| `preview.js` | `LoroPreview` (`const`) | Project | Preview browser with tabs and sizes (§12.5). |
| `templates.js` | `LoroTemplates` (`const`) | Prompts | Prompts with `{{variables}}` (§11.2). |
| `prompts.js` | `LoroPrompts` | Prompts | Saved prompt library (§11.2). |
| `knowledge.js` | `LoroKnowledge` | Knowledge | Memories, skill proposals, skills, and MCP (§11.1). |
| `mcp.js` | `LoroMcp` | Tools | Which `loro_*` tools agents receive and project actions (§11.4). |
| `relay.js` | `LoroRelay` | Relays | Continue the conversation with another engine (§11.5). |
| `metrics.js` | `LoroMetrics` | Statistics | Usage charts per engine (`/metrics`) (§11.6). |
| `updates.js` | `LoroUpdates` | Settings | Server, Android, and CLI versions (`/updates`) (§15). |
| `schedules.js` | `LoroSchedules` (`const`) | Automation | Scheduled tasks (§11.7). |
| `live.js` | `LoroLive`, `openLiveModal`, `closeLiveModal`, `toggleLiveListening` | Voice | Live mode: hands-free (§14). |
| `voice-input.js` | `LoroVoiceInput` | Voice | Dictation with the server's Whisper (§14.1). |
| `orchestrator.js` | `LoroOrch` | Orchestrator | Orchestration as another engine in the chat (§9). |
| `orchestrator-live.js` | `LoroOrchLive` | Orchestrator | “Worktree” tab and “Live” view (§9.4). |
| `workspace.js` | `LoroWorkspace` (`const`) | Project | Project file explorer, search, and editing (§12.1). |
| `diff-view.js` | `LoroDiff` (`const`) | Git | Changed parts of each line and hunk jumps (§12.6). |
| `git-workspace.js` | `LoroGit` (`const`) | Git | Project changes: status, stage, revert (§12.6). |
| `pull-request.js` | `LoroPullRequest` (`const`) | Git | Branch pull request: checks, create, and merge (§12.6). |
| `repository.js` | `LoroRepo` (`const`) | Git | “Repository” tab: branches, history, and detail (§12.6). |
| `checkpoints.js` | `LoroCheckpoints` (`const`) | Git | Checkpoints “Restore before this turn” (§12.7). |
| `terminal-workspace.js` | `LoroTerminal` (`const`) | Terminal | Project terminal sessions (§13). |
| `terminal-screen.js` | `LoroTerminalScreen` (`const`) | Terminal | xterm.js with colors, links, and search (§13). |
| `terminal-view.js` | `LoroTerminalText` (`const`) | Terminal | File links and line types (§13). |
| `tools-tabs.js` | `LoroToolsTabs` | Tools panel | Session context, scheduled tasks, and usage (§8.8). |
| `setup-core.js` | (Settings page globals; no `window.`) | Settings | Sections, constants, and helpers (§15). |
| `setup-nav.js` | `window.apiFetch` (fallback) | Settings | Settings search and section navigation (§15). |
| `setup-overview.js` | (Settings) | Settings | Overview, quotas, projects, and connection (§15). |
| `setup-appearance.js` | (Settings) | Settings | Appearance, presentation, and browser notices (§15). |
| `setup-permissions.js` | (Settings) | Settings | macOS permissions (§15). |
| `setup-diagnostics.js` | (Settings) | Settings | Diagnostics, RAM and CPU, logs (§15). |
| `setup-voice.js` | (Settings) | Settings | Browser voice and server voice models (§15). |
| `setup-state.js` | (Settings) | Settings | Page state and connection/options events (§15). |
| `setup-security.js` | (Settings) | Settings | Sharing, devices, codes, secrets, token, and startup (§15). |
| `setup-maintenance.js` | (Settings) | Settings | Storage, logs, restart, and voice (§15). |
| `setup-start.js` | (Settings) | Settings | Startup: calls `init()` once everything is loaded (§15). |

The `setup-*.js` files are fragments of the Settings page: they do not use `window.` for their functions, which share the
scope of `setup.html`. Their header states they are “classic scripts sharing globals with the other `setup-*.js`,
loaded in order from `setup.html`”.

Pending verification in detail: the contents of `setup-overview.js`, `setup-security.js`, and `setup-state.js`
were only reviewed by their header and API calls (§7.1 and §15); each function was not read line by line.

---

### 7. Networking, session, and real time

#### 7.1 `api.js` (`LoroApi`) and `apiFetch`

- `exchangeSessionCookie(token)` → `POST /auth/session` with `{ token }`. That way the one-time token is exchanged for an
  HttpOnly cookie and never stays in `localStorage`.
- `hasActiveSession()` → `/engines` with the cookie: if it responds, there is a session.
- `consumeHashToken()` → reads `#token=…`, decodes it, and strips the fragment from the URL.
- `apiFetch(path, apiToken, opts, onUnauthorized)` adds `Authorization: Bearer` if there is a token and `credentials: 'same-origin'`.
  On 401 it calls `onUnauthorized` and throws “Token no válido (401)”.

There are **two `apiFetch` functions** in the chat and one fallback:

| Where | What it does |
|---|---|
| `chat/02-voice-token-socket.js` (internal function) | Delegates to `LoroApi.apiFetch` with the page's token; if `LoroApi` does not exist, calls `fetch` directly and calls `sessionLost()` on 401. |
| `setup-nav.js` | Defines `window.apiFetch` **only if it does not exist** (`window.apiFetch || …`): a simple `fetch` for Settings. |
| `api.js` | The base `apiFetch` used by the other two. |

Almost all modules call `apiFetch(path, opts)` with the `chat/02` signature, so they depend on that
function being in the page's global scope. Modules used outside the chat (`dialog.js`, `live.js`…)
call `fetch` directly or `LoroApi`.

#### 7.2 `ws.js` (`LoroWs`) and sockets

`createReconnectingSocket({ getUrl, onOpen, onClose, onMessage, baseDelayMs = 1500, maxDelayMs = 15000 })` returns
`{ connect, forceReconnect, check, close, getSocket }`:

- **Exponential backoff** between `baseDelayMs` and `maxDelayMs` after each close.
- **`check()`** sends `{ type: 'ping' }` and waits for any response. Used when returning to the tab
  (`visibilitychange`) so it does not wait for the backoff.
- **`forceReconnect()`** is called on the browser's `online` event.
- `getUrl()` is evaluated on each connection; if it returns an empty string, it does not connect (waiting for the session).

Sockets used by the web client:

| Socket | Opened by | What it sends / receives |
|---|---|---|
| `wss?://<host>/ws/chat` | `chat/02` (with `LoroWs`; if absent, `new WebSocket` with a 2.5 s retry) and `chat-split.js` | Sends `chat` (a turn), `cancel`, `ping`. Receives the events in §8.3. |
| `/ws/terminal` | `chat/12-console-folders-commands.js` (chat console) | Sends `exec` with `command` and `workdir`. |

When `/ws/chat` opens, `chat/02` runs in order: `resumeAfterReconnect(sock)`, `flushOutbox()` (§8.13), `renderQueue()`,
`flushQueue()`, and `refreshAfterActivity()`, because nobody announced what changed while the socket was down.

#### 7.3 `loading.js` (`LoroLoading`)

Replaces `window.fetch` with a version that counts in-flight requests and shows a thin bar at the top after
250 ms (`SHOW_AFTER_MS`). Requests matching this list (`QUIET`) **do not count**: `/status`, `/health`,
`/chat/stream`, `/orchestrations/stream`, `/terminal/sessions/{id}`, `/tts`, `/auth/session`, `/conversations`,
`/workspace/revision`, and `/speech`, because they are background polls that would keep the bar constantly on.

`LoroLoading.block(text)` renders a loading text in areas that are still empty.

Consequence: any `fetch` called with a new route goes through this wrapper. If a polling route is
missing from `QUIET`, the bar will not turn off between polls.

#### 7.4 `client-log.js` (`LoroReport`)

`LoroReport.report(area, message)` sends `/client/log` (without waiting for a response) with a maximum of **40 notices per
page load**. It lets manual tests leave a trail in the server log. It never throws
exceptions.

#### 7.5 What is polled and what arrives over the socket

The client has **several timers**. The rule in `REV-069` (`test_web_polling.py`) is that the page requests
data from the server when the socket announces a change, not on short timers. The remaining timers:

| Timer | Where | Period |
|---|---|---|
| Active turn poll (`pollActiveRun`) | `chat/05` | 1.5 s while a turn is in progress |
| Conversation sync (`syncActiveChat`) | `chat/05` | `FALLBACK_REFRESH_MS` (fallback) |
| Pending badge count (`refreshInboxBadge`) | `chat/04` | 60 s (fallback) |
| Remember open chat (`rememberMyChat`) | `chat/03` | 1.5 s |
| Step timers (`data-elapsed-from`) | `chat/09` | 1 s |
| New device notice (`check`) | `device-alert.js` | 15 s (`POLL_MS`) |
| Editor disk check (`checkDisk`) | `workspace.js` | 3 s, only with a file open |
| Running tasks probe (`drawRunning`) | `orchestrator.js` | 1 s |
| Task stopwatch (`tick`) | `orchestrator.js` | 1 s |
| Live mode waiting phrases | `live.js` | every few seconds while there is no response |

Pending verification: the exact period of `FALLBACK_REFRESH_MS` (its value was not looked up).

### 8. The chat: `chat/01` to `chat/12`

The twelve parts are **a single scope** of `chat.html`. Their header is the same across all of them: “Classic script: it shares the
page's globals with the other parts, loaded in order (tarea 19)”. They are numbered in reading order, not by
execution dependencies: `chat/02` defines functions that `chat/03` calls, and vice versa.

#### 8.0 Flow of a turn

```mermaid
sequenceDiagram
    participant U as Owner
    participant C as chat/06 · executePrompt
    participant WS as /ws/chat
    participant R as chat/03 · handleWsEvent
    participant M as chat/08 · renderMessages
    U->>C: types and sends
    C->>M: appends user message and “Thinking…”
    C->>WS: { type: 'chat', prompt, client_message_id, engine, workdir, conversation_id, image_ids }
    WS-->>R: accepted (same client_message_id)
    WS-->>R: init, status, activity, delta…
    R->>M: updates the in-progress message
    WS-->>R: done | error | cancelled
    R->>M: closes the turn (turnOutcome, errorKind)
```

Send details (`chat/06`):

- `executePrompt(prompt, atts)` resets `runSeqShown = 0`, creates a `shownStream` (send id), appends two messages
  (user and streaming assistant), and **if the orchestrator is active** calls `LoroOrch.execute(…)` and returns
  (§9). Otherwise, it records the send in `sentTurns` (max 40) and sends the `chat` payload over the socket.
- `unackedSend` holds the last send until `accepted` (or `done`, `error`, `cancelled`) arrives. If the socket drops
  before that, the send is retried.
- `transportReady()` decides whether sending is possible; if not, `sendOrQueue` leaves it in the queue.

#### 8.1 `01-preferences.js` — UI preferences

- **Per-device** preferences (`getUiPreference(key, default)` / `setUiPreference`) and **per-project** preferences
  (`getProjectPreference` / `setProjectPreference`, keyed by the project). Both use `localStorage` (§17).
- `toggleTheme()` toggles between light and dark (`html.light`); `activityDetail` and `activityExpandedByDefault` decide
  how much of each response's activity is shown.
- `syncVisualViewport()` measures the visible area on mobile so the keyboard does not cover the composer.
- On load, closes `<dialog closedby="any">` on outside click if the browser does not support `closedby` (fallback).

#### 8.2 `02-voice-token-socket.js` — saved queue, voice, token, and socket

- **Queue:** `storedQueue()` reads `loro_queue` (`localStorage`). The server stores and dispatches the queue (`serverQueue`);
  `queuedPrompts` only holds what the server does not have (messages written offline and orchestrator messages). What
  survives a reload **waits** for the owner to act: it never sends itself.
- **Voice output:** `speakText`, `fetchSpeech` (`/tts`), `sentencesOf` (splits into sentences), `stopLiveAudio`,
  `toggleAutoTts` (`loro_auto_tts`).
- **Token:** `ensureToken`, `askToken`, and `submitTokenModal` manage the token dialog; `sessionLost()` marks the
  session as expired (only one dialog at a time).
  After losing it, `watchForSession()` checks silently every 15 s, when returning to the tab, and when closing the dialog without a key
  (`recoverSession()` → `hasActiveSession()`); if the cookie is valid again, it reconnects the socket, reloads the context, and
  flushes the outbox (`flushOutbox()`), so queued messages go out without forcing them.
- **Socket:** `connectWs()` (§7.2), `wsIsOpen()`.

#### 8.3 `03-run-events.js` — run events

`handleWsEvent(ev)` is the **dispatcher** for everything arriving on `/ws/chat`. Event types it handles, in the order they
appear in the code:

| Event (`type`) | What it does |
|---|---|
| `accepted` | Confirms the send if `client_message_id` matches `shownStream`; if `duplicate`, follows the turn with `replayActiveRun()`. |
| `queue`, `queue_started` | Updates `serverQueue` and renders the queue (§8.13). |
| `activity` | Activity steps; re-sent on each `/conversations/{id}/messages`. |
| `orchestration_update`, `orchestration_live`, `team` | Orchestrator and team changes (§9, §10). |
| `owner_notice` | Notice to the owner (e.g. engine out of quota), for any open chat. |
| `init`, `status`, `retrying`, `checklist` | Turn start, status, retries, and checklist. |
| `question`, `permission_request`, `permission_resolved` | Agent questions and permissions (§8.7 and §8.13). |
| `progress_voice` | Short progress phrase for voice. |
| `subagent` | Subagents (§10). |
| `artifact` | Artifact named by the agent (§12.3). |
| `delta` | Streaming text chunks. |
| `done`, `error`, `cancelled` | Close the turn: `turnOutcome` (`cancelled`, `quota`, `error`), `errorKind`, and if quota is exhausted, `LoroRelay.offerAfterQuota(ev)` (§11.5). |

Subtle details:

- `error_kind === 'busy'` with `stream_id` is discarded if the send was refused (`refusedSend`).
- A `done` with `sandbox` and no branch opens the changes review offer (`offerChangesReview`, §8.11).
- `replayActiveRun()` rebuilds the in-progress response from the **first** event after a drop (CONV-05), without
  duplicating or dropping chunks.
- `retryStatus` shows the wait for a server retry.

The globals written by this part (`activeSafeMode`, `voxEngineNames`, `voxNewsChecked`, `voxResumedChat`,
`voxInboxCount`, `voxPendingProposals`) are in §3.

#### 8.4 `04-server-status.js` — connection, engines, and quota

- **Connection:** `setConnectionStatus(text, tone)` renders the status. `BRIEF_DISCONNECT_MS = 3000`: a brief drop
  shows nothing; after that the icon turns amber and a notice with “Retry” appears
  (`watchConnection`, `retryConnection`, `showConnectionHelp`). The threshold is still to be decided with the owner (code comment).
- **Server card:** `paintServerStatus`, `updateServerCard`, `openServerAppearanceDialog` (server name and icon,
  `loro_server_name`, `loro_server_icon`).
- **Badges:** `refreshInboxBadge` and `updatePendingProposalsBadge` (pending badges; the server supplies the counts).
- **Engines:** `renderEngineSwitcher`, `selectEngine(eid, …)` (switches engine; leaves the orchestrator if it was
  open), `engineState`, `statusMark`, `enterOrchestrator` (orchestrator chip).
- **Quota:** `loadUsageSummary` (`/usage?engine=…`), `drawQuotaRing`, `quotaTone`, `quotaResetLabel`,
  `syncComposerQuota`, `applyCountedQuota`. The numbers come from the server; the client only renders them.
- **Sidebar:** `renderProjectsSection`, `renderEnginesSection`, `loadConversations`
  (`/conversations?limit=40`, or `/conversations/search?q=…&limit=30` when searching), `renderSidebarLists`
  (with its immediate version `renderSidebarListsNow`).

#### 8.5 `05-conversations.js` — list, opening, and tracking

- **Grouping:** by project (`group_by_project`) with collapsible sections (`collapsed_groups`); child conversations
  (`toggleConversationChildren`, `openConversationChild`); archived (`toggleArchivedList`).
- **Opening:** `openConversation(cid)` fetches `/conversations/{id}/messages?limit=60&engine=…`. Remembers per conversation
  where the reader left off (`readConversationViews` / `saveConversationView` / `resumeConversationView`).
- **Active turn:** `attachToActiveRun` and `pollActiveRun` (every 1.5 s) check `/status?conversation_id=…`
  if there is an `active_run`; `offerToFollowRun` alerts when there is a turn to follow. `refreshAfterActivity` decides what to re-render.
- **Orchestration from the list:** `openOrchestration`, `orchestrationTurnMoved`, `teamChanged`, `syncActiveChat`.
- **Actions:** `newConversation`, `renameConversation`, `editConversationNotes`, `summariseConversation`,
  `regenerateTitle`, `resolveSandbox`, `patchConversation`. Menus are built by `conversationItems(cid)` and
  `headerMoreItems()`.
- `openInbox` and `statusPath` navigate to the pending inbox.

#### 8.6 `08-messages.js` and `rich-blocks.js` — message rendering

- `renderMessages(autoScroll)` renders the list. It carries “Jump to bottom” (`jump-end`, counting messages that arrived while
  the reader was scrolled up: UX-7).
- **Diagrams:** `renderMermaidBlocks` draws `mermaid` blocks using the library loaded in `chat.html`.
- **Artifacts:** `openArtifactModal`. File paths from the agent open via `/fs/artifact?path=…`.
- **Agent questions:** `pendingQuestions`, `pickQuestionOption`, `sendQuestionAnswers`, `replyToQuestion`,
  `renderReplyTo`, `sendQuickReply`. Answers are sent as normal text.
- **Retries:** `retryPromptFrom`, `retryAssistantMsg`, `retryAssistantWithModel`, `errorCardHtml`, `copyErrorDetail`.
- **Suggested replies:** `suggestedReplies`, `useSuggestedReply` (`suggested_replies`).
- **Turn changes:** `loadTurnChanges`, `diffOfFile`, `toggleTurnDiff`: list of files touched in the response with their diff.
- **Steps:** `toggleSteps`, `stepBlock`, `stepMark`, `showFullStep`, `eventLinesHtml`, `taskStatusChip`. An in-progress step
  shows a spinning circle, a finished one a green check, and a failed one a red mark (project rule).
- `messageParrotState` and `steadyPose` pick the avatar parrot's pose according to the turn (`test_web_parrot_states.py`, C-73).

`rich-blocks.js` (`LoroRich`) renders ```` ```loro-chart ```` and ```` ```loro-actions ```` blocks. It receives the code, the
language, and a translation function, and returns HTML or `null` if the block is invalid (in which case it renders as
plain code). It never executes anything from the agent or inserts its HTML: every text goes through `LoroSafe.esc` and numbers
are checked with `isFinite`. Tested by `test_web_rich_blocks.py` running it with Node.

#### 8.7 `09-message-format.js` — formatting, times, and models

- `formatDuration(seconds)`, `messageTime`, `stepClock`, `withStepTime`. A 1 s `setInterval` updates elements with
  `data-elapsed-from`.
- `formatStepEvent(rawTitle, rawDetail, label, icon)`: the server sends `label` and `icon` (a single list for web and
  Android); the local table is only a fallback.
- `formatSimpleMd`: the Markdown renderer for responses (tested by `test_web_markdown.py`, which runs it with JavaScriptCore).
- `withoutInternalBlocks` strips Loro's internal blocks before showing text (project rule).
- Copy: `copyMsg`, `copyCodeBlock`, `copyPlain` (in `chat/06`). Read aloud: `speakMsg`.
- **Composer pickers:** `openModelModal`, `selectBaseModel`, `selectEffort`, `selectEffortVariant`, `selectMode`.
- **Dictation and voice commands:** `initSpeechRecognition`, `toggleDictation`, `handleVoiceCommand`, `sayWhatIsWaiting`.
- `syncToolsLayout` and `toggleToolsExpanded` adapt the tools panel to the chat width.

#### 8.8 `10-tools-panel.js` and `tools-tabs.js` — tools panel

- `applyProjectPanel()`: each project remembers its width (`rp_width`) and active tab.
- Tabs (`switchRightTab`, `openTool`, `setTabBadge`): files, changes, orchestration, and those opened from
  the menu. `openFileInRightPanel` opens a text file (`isTextPreviewableName`).
- Changes: `loadRightDiff`, `setDiffSource`, `setSessionScope` (session or whole project), `applyDiffWrap`,
  `toggleDiffSplit`, `returnToDiffFiles`, `refreshDiffSoon`.
- `showOrchestrationSettings` opens orchestrator settings (§9).
- `tools-tabs.js` (`LoroToolsTabs`) renders tabs that used to be dialogs (ESC-15): session context,
  scheduled tasks, and usage. It saves the last `gauge` for each conversation (`noteGauge`) to display the context window.

#### 8.9 `chat-split.js` — second conversation

`LoroChatSplit` opens a **second column** with its own conversation on wide screens. It is a lightweight,
independent chat: **its own socket** (`LoroWs.createReconnectingSocket`), its own messages, composer, and queue.
Events are separated by `stream id` and by conversation. “Make primary” swaps the two conversations.
Both columns use the page's engine (the server has a single session engine). It stores its state under
`loro_chat_split@<project>` and `loro_chat_split_width@…`. It receives `workdir`, `api`, and other data from the page via
`LoroChatSplit.init({…})` in `chat.html`. Its pure logic (which event belongs to it, swap, remembered state) is tested by
`test_web_chat_split.py`.

#### 8.10 `chat-tabs.js` — conversation tabs

`LoroTabs` displays the project's open conversations (up to **12**, `MAX_TABS`) as tabs beneath the header.
A tab only remembers which conversation it is; the page shows one at a time. They are reordered by dragging
(`test_web_chat_tabs_order.py`, CAP-19). It receives `active()`, `workdir()`, `engine()`, `title(id)`,
`state(id)`, and `open(id, engine)` from the page.

#### 8.11 `11-diffs-git.js` — review, session changes, and chat Git

- **Review comments (COD-01):** `onReviewLineClick`, `renderReviewBar`, `renderReviewNotes`,
  `sendReviewComments`. Comments are scoped to the project and conversation (`reviewScopeNow`,
  `dropForeignReview`): they do not mix across projects.
- **Session changes:** `acceptSessionDiff`, `rejectSessionDiff` (approve or discard what the agent touched).
- **Git from the chat:** `openAiCommitBox`, `generateAiCommitMessage` (`/git/generate-commit`),
  `submitGitCommit` (`/git/commit`), `runGitPush` (`/git/push`), `runGitRevert` (`/git/revert`).
  Git terms are shown in English (`fetch`, `pull`, `push`, `stash`).
- **Console:** `submitConsoleInput`, `clearConsole`.
- `offerCompaction`, `runCompaction`, `hideCompaction`: offers to compact the conversation when it fills up.
- `offerChangesReview` offers to review changes when a sandboxed turn finishes.
- `orchestrationUpdated(ev)` handles `orchestration_update`.

#### 8.12 `12-console-folders-commands.js` — console, folders, commands, and startup

This is the largest part (≈900 lines). It groups:

- **System notifications** (`maybeNotifyDone`): only when the page is not visible; cleared on return.
- **Chat terminal console:** `ensureTermWs` opens `/ws/terminal` and `runConsoleCommand` sends `exec`.
- **Import and folders:** `openImportModal`, `importDesktopConv` (`/conversations/desktop?limit=30`,
  `/conversations/import`), `openFolderPicker`, `browseFolder` (`/fs/browse`), `newProjectFolder`,
  `confirmFolderSelection` (`/projects/add`).
- **Slash commands** (`/…`): `refreshSlashCommands`, `runLocalSlashCommand`, `toggleSlashTrigger`,
  `applyComposerSuggest`, `suggestItems`, `highlightSuggest`. Non-local commands go to the server.
- **Attachment menu:** `toggleAttachMenu`, `closeAttachMenu`.
- **Templates in the composer:** `insertTemplate` (§11.2).
- **Send history:** `sentPromptsNewestFirst`, `recallPrompt` (up arrow).
- **Per-conversation drafts:** `saveDraftForConversation`, `restoreDraftForConversation`, `clearDraftForConversation`,
  key `_draftKey`.
- **Permissions:** `respondPermission` (`/chat/permission`).
- **Safe mode:** `toggleSafeMode`, `updateSafeModeBtn` (`activeSafeMode`).
- **In-chat search:** `toggleChatSearch`, `runChatSearch`, `stepChatSearch`, `_highlightChatMatch`.
- **Export:** `exportChatMarkdown`.
- **PWA:** `installPwaApp` (the install prompt from `manifest.webmanifest`).
- **Folded actions on mobile:** `foldedActionItems`, `openMobileActionsSheet`.
- `editAndResendPrompt`: resends an edited message.

#### 8.13 `06-composer.js` and `07-queue-images.js` — composer, sending, queue, and images

**Composer (06):**

- Header menu (`openHeaderMore`) and per-conversation menu (`openConversationMenu`), using `LoroMenu` (§16.4).
- Session settings (`updateSession`) and `explainTokens` (the response token breakdown).
- **Attachments:** `pickFiles`, `uploadSelectedFiles` (`/upload`), `renderAttachments`, `editAttachment` (opens the image
  editor, §12.4), `removeAttachment`. Images are sent via `image_ids`.
- **Send or queue:** `sendOrQueue()` sends if `transportReady()` and there is no active turn; otherwise it queues.
- **Server queue:** `/queue`, `/queue/{id}/now` (send now), `/queue/resume`,
  `editQueued`, `removeQueued`, `toggleQueuedPause`, `clearQueue`, `flushQueue`, `resumeQueue`.
- **Browser queue:** `flushOutbox()` (`/queue`) sends what the server does not have yet. `queuedChat` and
  `showQueuedTurn` show which chat each item belongs to.
- `queueWhatWasRefused`, `giveBackPrompt`, `sendInCopy`, `continueQueuedInCopy`: if a send is refused, the text
  returns to the composer or is sent to a copy (`/conversations/branch`).
- `offerAfterReadOnly`: offers to continue in another copy when the project is read-only.
- `leaveRunningChat`: warns when switching away from a conversation with a turn in progress.

**Queue, interrupts, and images (07):**

- `sendQueuedNow(item)` sends a queue item if its conversation is active, no turn is running, and transport is ready.
- `interruptAndSend`: cancels (`/chat/cancel?…` or `cancel` over socket) and sends the new message **when the server confirms**
  (`cancelled`), not after a fixed delay (CONV-15). If confirmation never arrives, it sends after a short limit.
- `confirmStopOrchestration`: stops an orchestrator before sending.
- `renderQueue`, `toggleQueueFold` (`loro_queue_folded`), `queueWaitText`.
- `updateButtons()` sets the buttons according to state: send, stop, queue.
- **Images:** `getAttUrl`, `isImagePath`, `openServerImage` (`/fs/image?…`), `openImageLightbox`. Images under
  `/tmp` are also allowed (project rule).
- **Quotes:** `quoteReply`, `renderQuote`, `selectedMessageText`, `appendPromptContext`.
- **Branches:** `branchFrom` creates a new conversation from a message (`/conversations/branch`).
- **Steps and permissions:** `stepState`, `renderRunBar` (bar above the input: only shown when the agent is waiting for something),
  `permissionButtons`, `permissionExtraHtml`, `sendPermissionNote`, `renderPlanBar`.
- `messageAction` dispatches actions for each bubble.
### 9. Orchestrator on the web: `LoroOrch`, `LoroOrchLive`

#### 9.1 Overview

On the web, the orchestrator is **just another chat engine**: it appears as a chip in the engine selector, uses the same
bubbles and steps, and its activity is displayed like any other tool. `orchestrator.js` (2,281 lines) contains its
logic; `chat.html` only calls it in a few places (engine switch, lists, open, new, delete, send, cancel).

`LoroOrch` exports (in its `return`): `rate`, `checkSuggestions`, `onOwnerNotices`, `openSettings`, `ID`, `isActive`,
`remembered`, `enter`, `leave`, `lastConversation`, `loadProfile`, `summary`, `principalLabel`, `participants`,
`openConversation`, `execute`, `follow`, `rewind`, `resumeOnReconnect`, `review`, `showDelegation`, `stopFollowing`,
`cancel`, `compactPrincipal`, `principalCanCompact`, `freshPrincipal`, `contextMenu`, `planCard`, `versionsCard`,
`openVersions`, `approvePlan`, `changePlan`, `cancelPlan`, `answerPermission`, `teamRows`, `quotasPanel`,
`listConversations`, `teamUpdated`, `batchesPanel` (the last two appear in the code, not in the `return`).

Callers in `chat/` and `chat.html`: `executePrompt` (`LoroOrch.execute`), `selectEngine`
(`LoroOrch.isActive`, `enter`, `leave`), `loadConversations` (`listConversations`), `openConversation`
and `teamUpdated` (`chat/05`), `cancelChat` and `confirmStopOrchestration` (`chat/07`).

#### 9.2 Sending, following, and resuming

- **`execute(prompt, extra)`** sends the owner's message to the server (the concrete route is in `orchestrator.js`).
  `executePrompt` has already rendered the owner bubble and the "Thinking…" bubble.
- **`follow(id)`** opens the event stream: `stream('/orchestrations/stream', …)` for a new turn, or
  `stream('/orchestrations/{id}/events?after_seq=N')` to follow an existing one from its last sequence number.
  The stream is a `fetch` with `AbortController` (manually parsed SSE), not an `EventSource`.
- **`stream(path, options, confirmedPrincipal, resuming)`** keeps a single follower: a new stream stops the previous one
  (`aborter`). If the server asks for confirmation of the principal, it resends the request with `confirm: true`.
- **`rewind()`** sets `lastSeq = 0`: "a turn started by the server numbers its events from the beginning". It is the
  way to reset the cursor when a new turn begins; it is unrelated to project checkpoints
  (`checkpoints.js`, §12.7).
- **Reconnection:** `reopenOnReconnect`, `reattachStep` / `reattachDelay` (retries with backoff), `afterDrop`,
  `scheduleRetry`, `retryOnce`, `reloadAfterDrop`, `resumeOnReconnect`. A dropped stream re-attaches to the same turn
  instead of failing immediately (C-81).
- **Cancel:** `cancel()` → `/chat/cancel?conversation_id=…&workdir=…`; `stopFollowing()` stops only the local following.

#### 9.3 Quotas, batches, and summary

- **`quotasPanel()`** displays the quotas of each engine and the principal (`/usage/all`, using the server's 60 s cache).
- **`batchesPanel()`** lists the orchestration's work batches.
- **`summary`**, `participants`, `principalLabel`, `quotaLine`, `usageShort`, and `costLine`: short texts for cost and participants.
- **Profile:** `loadProfile()` (`/orchestrations/…` and the saved profile); `openSettings` opens settings (§9.5).
- **Rating:** `rate` (`/orchestrations/{id}/rating`); `checkSuggestions` and `onOwnerNotices` handle owner notices.

#### 9.4 "Worktree" view (`orchestrator-live.js`)

`LoroOrchLive` (`window.LoroOrchLive`, 1,361 lines) is the **"Worktree"** tab of the tools panel, alongside
its settings (ORQ-VISTA). It has two subtabs:

- **"Current run"** (always first): shows one run (that of an owner message and what it triggered).
  If several are running, chips at the top let you switch (defaulting to the newest); if none are running, it shows the latest with
  "Last run · finished at HH:MM".
- **"History"**: everything earlier.

It draws a **Git-style graph** (CAP-26): one line per participant and one dot per task; the line branches off the principal
when it delegates. For each task: cost, team, activity (`/orchestrations/{id}/messages/{…}`,
`/team/tasks/{task}/activity`), and the conversation team (`/conversations/{id}/team`). The tab shows a badge
when something is waiting for the owner (`setBadge`, `loadBadge`, `watchSuggestions`).

When `orchestration_live` arrives over the socket, `LoroOrchLive.onSocket(ev)` updates only the task that changed.
Team questions are answered with `/orchestrations/{id}/team/questions/{q}/answer`.

Pending verification: not every function in `orchestrator-live.js` was read; endpoint names were taken from
the call strings.

#### 9.5 Plans, versions, and permissions

- **Plan:** `planCard`, `approvePlan`, `changePlan`, `cancelPlan` (`/orchestrations/{id}/plans/{plan}/cancel`).
  The plan is displayed with its three buttons and the planned tasks in "Live" (`test_web_orchestrator_plan.py`).
- **Versions:** `versionsCard`, `openVersions`, `versionColumn`, `severalVersions` (`/versions/{v}/{…}`): compare
  versions of the same task.
- **Principal permissions:** `permissionCard`, `answerPermission` (`/chat/permission`).
- **Team:** `teamRow`, `setTeam`, `teamUpdated`, `stopTask` (`/orchestrations/{id}/delegations/{d}/stop`),
  `drawRunning` (elapsed runtime).
- **Review:** `review`, `showDelegation`.
- **Status:** `setStatus`, `renderStatus`, `trackStatus`.
- **Compact:** `compactPrincipal`, `principalCanCompact` (`/orchestrations/{id}/compact`), `freshPrincipal`
  (start with a clean principal: `/orchestrations/{id}/new-conversation`).
- **Export:** `/orchestrations/{id}/export?format=…` (in `orchestrator-live.js`).
- **Orchestration list:** `/orchestrations?limit=60`.

Orchestrator texts come from `/orchestrations/…`; the client does not decide its state: it only renders it.

---

### 10. Team and subagents view

`subagents.js` (`LoroSubagents`, 362 lines) shows **subagents and tools that ran concurrently** in a
normal conversation (SUB-WEB). It has three layers:

1. **"Subagents · N" chip** above the composer, with a short list that updates automatically (`chipHtml`, `sync`).
2. **Collapsible card "N subagents · 1 m 5 s"** in the reply, with each one's report (`cardHtml`,
   `reportHtml`, `toggleCard`). It also remains in the history.
3. **"N in parallel" groups** for tools that overlap in time, with a mini timeline (`parallelGroups`,
   `ganttHtml`).

The **"Team" tab** (layer 2 of the design) is `LoroOrchLive` in "conversation" mode (§9.4). The pure parts
(`merge`, `mergeAll`, `duration`, `seconds`, `summary`, `stateOf`) do not touch the DOM: `test_web_subagents.py` runs them
standalone. Data arrives via the `subagent` event (§8.3) and via `team` (the row for each background executor).

Background executor rows (`teamRows`, `teamRow`, `setTeam`) are rendered by `orchestrator.js`; the `team` socket
event refreshes only that part (64; `test_web_team.py`). The phrase for a task waiting on another ("Waiting on: …") comes from
`waitsFor` / `waitingLine` (74; `test_web_chains.py`).

### 11. Knowledge, skills, prompts, MCP, relays, and notices

#### 11.1 `knowledge.js` (`LoroKnowledge`): shared memory and skills

Panel with **three tabs**: memories, proposals left by agents at the end of a turn, and skills. From any
message, "Save as memory" (`LoroI18n.t('Save as memory')`). Uses globals from `chat.html`: `apiFetch`,
`activeWorkdir`, `activeEngine`, `activeConversationId`, `openOrchestrationWorkdir`, and `LoroDialog`.

Endpoints (`/knowledge/…`, per the calls):

- Memories: `/knowledge/memories` (with `pending`), `/knowledge/memories/{id}/approve`, edit and delete at `/knowledge/memories/{id}`.
- Proposals: `/knowledge/skill-proposals`, `POST …/{id}/approve`, `…/{id}` to edit or discard.
- Skills: `/knowledge/skills/{x}`, edit and delete; `/knowledge/skill-sources?path=…`; export `/knowledge/export…`; import `/knowledge/import`.
- Discover skills: `/knowledge/discover`, `/knowledge/discover/detail`, `/knowledge/discover/install`.
- MCP: `/knowledge/mcp/discover`, `/knowledge/mcp/detail`, `/knowledge/mcp/install`, `/knowledge/mcp/installed`,
  `/knowledge/mcp/{x}/enable`.

Memory categories: `entorno`, `trampa`, `preferencia`, `decision`, `ubicacion` (their labels are shown translated;
the stored value is the original, see §18). There is a budget notice (`budgetNotice`) when memory
approaches the limit.

Pending verification: the logic of each tab (`healthView`, `installedView`, `skillEditor`) was not read line by line.

#### 11.2 Saved prompts and templates: `prompts.js`, `templates.js`

- **`prompts.js` (`LoroPrompts`)**: reusable prompt library shared with Android. `/prompts`,
  `/prompts`, `/prompts/{id}`. Opened by the prompts shortcut and the command menu.
- **`templates.js` (`LoroTemplates`, `const`)**: prompts with `{{variable}}`. Variables Loro already knows are filled in
  automatically: `project`/`proyecto`, `branch`/`rama` (Git branch, via `/git/workspace?…`), and `clipboard`/`portapapeles`.
  The rest are prompted when the template is used. Variable words are identifiers, not UI text.

#### 11.3 `context-options.js` (`LoroContext`)

Shows **what Loro adds to each turn** and lets you trim it: `/context-options` and `/context-options?conversation_id=…`
for the current or next new conversation, and `PUT`/`POST` to save the global setting. Used by the context
panel in `tools-tabs.js` (§8.8).

#### 11.4 `mcp.js` (`LoroMcp`): project tools and actions

- `/mcp/config` and `/mcp/config`: which `loro_*` tools agents receive, and the project commands
  (**lint**, **test**, **build**, **deploy**). Each one is a command string typed as in a terminal inside the
  project folder (`HELP` includes examples, e.g. `ruff check .`).
- Opened from settings ("MCP tools", `setup.html`) and the project tab.

#### 11.5 `relay.js` (`LoroRelay`): continue the conversation with another engine

"Continue with another agent" hands the conversation over to another engine. Flow (per the file header):

1. If needed, the current turn is stopped (`/chat/cancel?…`).
2. The **mechanical package** to be sent is previewed, editable (`/tasks/handoff-preview`).
3. The relay is created with a stable `request_id` (`/tasks/relays`); the `request_id` prevents duplicates on retry.
4. The turn is followed over **SSE** (`/tasks/relays/{id}/stream`, or `?copy=true` if it is a copy). If it drops, it resumes
   following with `/tasks/relays/{id}/events?after_seq=N`.
5. When finished, the new conversation is opened.

The pending relay is saved in `localStorage` under the key `loro_pending_relay`, so it can be resumed after a reload.
Conversations with a task are looked up with `/tasks/by-conversation?engine=…&conversation_id=…`. The task can be exported
as Markdown (`/tasks/{id}/export.md`). After an exhausted quota, `offerAfterQuota(ev)` offers a relay.

Provider names (`PROVIDERS`): Google (Antigravity), OpenAI (Codex), Anthropic (Claude Code), and "the provider
configured in OpenCode".

#### 11.6 `metrics.js` (`LoroMetrics`): usage statistics

`/metrics?days=N` (30 by default; the `stats_days` preference in Settings > Chat). Counts usage of relays, knowledge, and
orchestrator per engine. Each engine has a fixed color (`NAMES` with the commercial names). It only counts; it is used to
tune configuration (exhausted quotas, who gets the work).

#### 11.7 `schedules.js` (`LoroSchedules`): scheduled tasks

Tasks (prompts) that run automatically, each in a copy of the project:

- `/schedules`, `/schedules`, `PUT`/`/schedules/{id}`, `/schedules/{id}/run` (run now).
- Days of the week and last-run states: `started` ("Started"), `error` ("Could not start"), `no_git`
  ("The project no longer has Git"), `unchanged` ("Skipped: project has not changed").

#### 11.8 Knowledge notices

When an agent proposes something at the end of a turn, `knowledge.js` announces it with a notice (`onProposals`) and
`chat/04` updates the pending badge (`updatePendingProposalsBadge`).

### 12. Project

#### 12.1 `workspace.js` (`LoroWorkspace`): explorer and editor

Remote workspace: chat, explorer, and editor all use the same project paths (file header).

- **Explorer:** `/workspace/files?…` (open folders remembered per project, `readOpenFolders`/`saveExpanded`).
  Operations: `attach`, `upload` (`/workspace/upload`), `download` (`/workspace/download?…`), `fileAction`,
  `archive`, `openOnComputer`.
- **Editor:** opens text files. **CodeMirror is loaded only when the first file is opened** (`vendor/editor/codemirror.js` and
  `editor.css`, appended to `<head>`). Options come from `loro_editor` (word wrap, folding, suggestions,
  read-only, vim).
- **Save:** `/workspace/text` with `revision`: if the file changed on disk since it was opened, the server
  responds with a conflict and the client warns (`checkDisk`, every 3 s while a file is open, `/workspace/revision`).
  Drafts are preserved (`keepDraft`, `dropDraft`) and `markDirty` marks unsaved changes.
- **Search:** `/workspace/search?project=…&q=…&text=…`; `searchProject` and `foundRows`.
- **Reading text:** `/workspace/text?…`.

`LoroWorkspace` does not use the socket: everything is request/response.

#### 12.2 Search and shortcuts

`command-palette.js` (Cmd+K / Ctrl+K) searches **actions, projects, conversations, and files** in a single list.
Files come from `/workspace/search?project=…&q=…`. Actions come from `actions.js` (§16.9).

#### 12.3 `artifacts.js` (`LoroArtifacts`): project artifacts

Files named by agents ("artifacts"), so they can be reopened from any conversation: `/artifacts?workdir=…`
and `/artifacts/{id}`. Delivered by the `artifact` event (§8.3).

#### 12.4 `image-editor.js` (`LoroImageEditor`): crop and draw

Crops and draws on a screenshot before sending: pencil, arrow, box, text, and **opaque patches** to hide
something ("Hide" tool). Fixed colors (`COLOURS`); the image is capped at 4096 px on its longest side (`LONGEST`).
Opened from `editAttachment` (`chat/06`) and the attachment is sent in `chat/07`.

#### 12.5 `preview.js` (`LoroPreview`): project preview

A small browser with tabs, address bar, and screen sizes (Mobile 390, Tablet 820, Desktop).
- **`localhost`**, `127.0.0.1`, `0.0.0.0`, and `[::1]` addresses (or just a port) are pages on the Mac: they go through
  **preview tickets** (`/preview` and `/preview-ports?…`), so any device can view them.
- Any other address is opened by **the device itself**, never the server: Loro does not proxy the internet.
- Tabs are remembered per project (`loro_preview_tabs@<project>`).

#### 12.6 Git: `repository.js`, `git-workspace.js`, `diff-view.js`, `pull-request.js`

- **`repository.js` (`LoroRepo`, "Repository"):** Git client with three areas (on wide screens): sidebar list of branches,
  remotes, tags, *stash*, and worktrees; history with its lane graph; and commit details.
  On narrow screens, a single column with sections as pills. The server computes the lanes
  (`/git/history?…`); the web client only draws them. Other endpoints: `/git/repository?…`, `/git/commit?…`,
  `/git/commit-diff?…`, `/git/branch`, `/git/branch/at`, `/git/branch/delete`,
  `/git/push`, `/git/remote`, `/git/stash`, `/git/worktree`, `/projects/add`.
- **`git-workspace.js` (`LoroGit`):** "Changes" panel in the project tab: `/git/workspace?workdir=…`,
  `/git/stage`, `/git/hunk` (stage a hunk), `/git/revert`. Shows the sync badge
  (`syncBadge`) and groups by folder (`byFolder`).
- **`diff-view.js` (`LoroDiff`):** for each removed/added line, highlights **only the part that changed** (`changedRanges`,
  common prefix and suffix) and lets you **jump between hunks** (COD-03). Strings are measured by code points, not
  UTF-16 code units.
- **`pull-request.js` (`LoroPullRequest`, CAP-16):** in the Git actions of the changes panel: checks status
  (`/git/pr?…`), "Create" (`/git/pr`), and "Merge" (`/git/pr/merge`). Uses `asked` to avoid
  repeating the same question.

Git terms are not translated (`fetch`, `pull`, `push`, `stash`), per the project rule.

#### 12.7 `checkpoints.js` (`LoroCheckpoints`): checkpoints

Every turn that modified the project leaves a **point to return to** ("Restore before this turn", 52). Calls the
server with `apiFetch` (`POST` with the payload). It is independent of the orchestrator's `rewind` (§9.2).

### 13. Terminal

There are three parts and two protocols:

| Part | File | What it does | Protocol |
|---|---|---|---|
| Project terminal sessions | `terminal-workspace.js` (`LoroTerminal`) | Lists, creates, and closes sessions; polls their state; saves history per project (`loro_term_history:<project>`). | REST: `/terminal/sessions?project=…`, `/terminal/sessions/{id}`, polling and sending keystrokes. |
| xterm screen | `terminal-screen.js` (`LoroTerminalScreen`) | xterm.js with Loro colors (read from CSS variables), links, error highlighting (`loro_term_highlight`), search, and sizing. | No network: receives bytes and requests size. |
| Text and links | `terminal-view.js` (`LoroTerminalText`) | Links to URLs and files (`file.ext:line`, `File "…", line N`), and classifies each line as error, warning, or success. "Nothing to report" patterns ("0 errors") do not count as errors. | No network. |
| Chat console | `chat/12` (`runConsoleCommand`) | Runs a one-off command in the project. | WebSocket `/ws/terminal` with `{type: 'exec', command, workdir}`. |

The size requested by the screen is clamped to what the server accepts: rows 8 to 300 and columns 20 to 500
(`LIMITS`). Only the last **400 lines** are scanned for highlighting (`MAX_SCAN`), so long output does not block the page.

`test_web_terminal_screen.py` checks Loro's layer around xterm (theme, size, links, and highlighting) and how it is served.

### 14. Voice and Live mode

#### 14.1 `voice-input.js` (`LoroVoiceInput`): dictation with the server's Whisper

Records **in the browser** and sends the audio to the server (`/speech/transcribe`), where Whisper transcribes it. It has the
same shape as the browser's `SpeechRecognition`, so dictation and Live mode can use either one.
Implementation details: `getUserMedia` for the microphone and `AudioContext` with `createScriptProcessor` to measure level.

- `RATE = 16000`: sample rate of sent audio.
- `MIN_LEVEL = 0.015`: below this level it is never treated as speech.
- `MAX_FLOOR = 0.06`: room noise is never treated as louder than this.
- `DEFAULT_PAUSE_SECONDS = 4`: a pause of this length ends the utterance (configurable from 1 to 8 s in Settings and Live).

#### 14.2 `chat/09` and `chat/02`: browser dictation and speech output

- **Browser dictation** (`initSpeechRecognition`, `toggleDictation`): uses `SpeechRecognition` or
  `webkitSpeechRecognition` if available. Voice commands (`handleVoiceCommand`) are recognized in both languages.
- **Speech output:** `speakText` and `fetchSpeech` (`/tts`) read replies aloud; `sentencesOf` splits them into
  sentences; `toggleAutoTts` (`loro_auto_tts`) controls whether they are read automatically. `loro_tts_voice` and `loro_tts_rate` store the voice and speed.
  Mac voices start with `local` (`setup-voice.js`).

#### 14.3 `live.js` (`LoroLive`): hands-free mode

Live mode: talk without touching anything.

- Continuous listening, **send pause with countdown** (`showCountdown`, `cancelSend`, `sendAfterCountdown`): the
  message is sent after the pause unless the owner cancels it. `showTone`/`beep` notify.
- **Spoken progress:** every few seconds, if there is no reply, it says a waiting phrase (`PHRASES`:
  "Still working on it, give me a moment", etc.). Texts are in `LoroI18n.t`.
- **Keep screen awake** (`keepAwake`, Wake Lock) while the mode is active.
- `readAloud` reads the reply; `caption` shows subtitles; `showFiles` lists the turn's files.
- Global mode functions: `openLiveModal`, `closeLiveModal`, `toggleLiveListening`.

Live shares the variables `isLiveOpen`, `isLiveListening`, `recognition`, `isStreaming`, and `messages` with `chat.html`.

Pending verification: the exact timings for the countdown and spoken progress were not read.

### 15. Settings (`setup.html`) and welcome (`welcome.html`)

#### 15.1 Settings

`setup.html` is a standalone page with its own markup. Its scripts load in this order (from `setup.html`):
`legacy-storage.js`, `wheel-latch.js`, `loading.js`, `themes.js`, `brand.js`, `presentation.js`, `i18n.js`, `dialog.js`,
`device-alert.js`, `safe.js`, `updates.js`, `mcp.js`, `actions.js`, `engines-ui.js`, `client-log.js`, and the `setup-*.js` files
in this order: `setup-core`, `setup-nav`, `setup-overview`, `setup-appearance`, `setup-permissions`,
`setup-diagnostics`, `setup-voice`, `setup-state`, `setup-security`, `setup-maintenance`, and, **last**, `setup-start`.

Each `setup-*.js` is a fragment sharing the page scope; **`setup-start.js` calls `init()` and must come
last**, because `init` exists once the others have loaded.

Sections (list from `setup-core.js`, with icon and name): **Overview**, **Connection**, **Security**, **Engines**,
**Projects and work**, **Chat**, **Voice**, **Appearance**, **Limits**, **MCP**, and **Diagnostics**. Each section is a
`[data-section]`; navigation (`setup-nav.js`) shows one at a time, and search (UX-14) shows only the cards that
match the text across all sections. Keyboard shortcuts are also in `setup-nav.js`.

What each fragment does:

| Fragment | Section or topic | Main endpoints |
|---|---|---|
| `setup-overview.js` | Overview: health checks, quotas, projects, and connection. | `/api/setup/config`, `/usage/all` (`?refresh=1` to force), `/projects` |
| `setup-appearance.js` | Appearance: palette (`LoroThemes` grid), font, brand, chat sizes and width, presentation preferences, and browser notifications. | No network except `/engines` for the engine list. |
| `setup-permissions.js` | macOS permissions (with link to the system preference pane). | `/api/setup/permissions`, `/api/setup/open-privacy?area=…` |
| `setup-diagnostics.js` | RAM, CPU, server status, and logs. | `/status`, `/api/setup/logs/config`, `/api/setup/logs` |
| `setup-voice.js` | Browser voice (`loro_tts_voice`, with Mac voices marked `local…`) and server voice models. | `/tts/voices`, `/speech`, `/speech/models/{id}` |
| `setup-state.js` | Page state and connection/option events; the "TLS without certificate" warning (SEC-04). | `/api/setup/state`, `/projects/sharing` |
| `setup-security.js` | Project sharing, paired devices, pairing codes, secrets, token, Tailscale, and autostart. | `/api/setup/devices`, `…/logout-all`, `/api/setup/pair-code`, `/api/setup/secrets`, `/api/setup/token/regenerate`, `/api/setup/tailscale`, `/api/setup/tailscale/certificate`, `/api/setup/autostart`, `/projects/sharing` |
| `setup-maintenance.js` | Storage (attachments, logs, changes from retired copies, old skill versions), log clearing, download, and restart. | `/api/setup/logs/clear`, `/api/setup/logs/download`, `/api/setup/restart` |
| `updates.js` (`LoroUpdates`) | Server, Android, and CLI versions (`/updates`, `/updates/engines/{id}`). | — |
| `mcp.js` | MCP tools and project actions (§11.4). | `/mcp/config` |
| `engines-ui.js` (`LoroEngines`) | Engine cards (status, risk "Safe/Balanced/…", detect, and test). | `/api/setup/engines`, `/api/setup/engines/{id}/detect`, `/api/setup/engines/{id}/test`, `/api/setup/config` |

`setup.html` also has a `/api/setup/tls-cert` link (page certificate).

The routes the web calls as `/api/setup/…` and those it calls without that prefix (`/status`, `/usage/all`, `/engines`) are
**distinct routes on the same server**; the client uses both. Which route serves what is decided by the server
(chapters 01 and 04).

#### 15.2 Welcome (`welcome.html`)

First run. Steps: engines (`engines-ui.js`), macOS permissions, pairing a device (`POST
/api/setup/pair-code`), and marking setup complete (`/api/setup/onboarding-complete`). Reads and saves
its state with `/api/setup/state` and `/api/setup/config`. It does not load `chat/*.js`, `presentation.css`, or
daisyUI CSS: it uses `theme.css` and `vendor/tailwind.css`.

Pending verification: the exact order of steps in `welcome.html` and its copy were not fully reviewed; the
content of its inline `<script>` (line 67 onward) was not read.

### 16. Shared components

#### 16.1 `safe.js` (`LoroSafe`): escaping

The **only** escaping helper on the web. Two functions (per its header):

- `esc(value)`: text or attribute value inside double or single quotes.
- `jsArg(value)`: JavaScript literal for an inline handler: `onclick="open(${jsArg(path)})"`. It goes through JSON and then HTML. **Escaping only the quote (`&#39;`) is not enough**: the browser decodes the attribute and the quote closes the string again.

`safe.js` also defines `window.voxHelp` (legacy shortcuts help). Every module that renders server data must use `esc`
(enforced by `test_web_escape.py`, which runs `safe.js` with node).

#### 16.2 `dialog.js` (`LoroDialog`): asking, confirming, and showing panels

**Mandatory** replacement for `prompt`, `confirm`, and `alert`, which are not used in Loro. Exposes (per its `return`):

- `ask`, `form`, `confirm`, `choose`, `alert`: response dialogs (`danger: true` marks destructive actions).
- `create`, `panel({title, icon, subtitle, width})`: custom panels built on `<dialog>`; `ui` gathers the style pieces.
- `readable`, `dock`, `dockView`: long text and docked panels.

Widths (`BOX_WIDTH`) are layout-only; the box follows daisyUI's shape (`modal-box`). Classes are
written in full so Tailwind does not purge them. `chat.html` makes the background of every `<dialog>` transparent: do not
style `<dialog>` in individual module CSS. `test_web_prompts.py` checks that only these pieces are used.

#### 16.3 `LoroToast` and `LoroOwner`

- `LoroToast` (in `dialog.js`): toast notifications stacked at the top right.
- `LoroOwner` (in `dialog.js`): log of owner notices (`show`, `record`, `clear`), per its `return`.

Pending verification: the exact relationship between `LoroOwner` and server notices (`owner_notice`, §8.3) was not
traced to the end. The notification bell mentioned in the project rules (`openNotificationsCenter`) **does not
exist in the current web code**; no reference was found.

#### 16.4 `context-menu.js` (`LoroMenu`): single menu

A single floating menu for the whole page. Both ⋮ buttons and right-click open the same menu
(`LoroMenu.open({ anchor, items, key, label })`). Each item: `{ icon, label, run, danger?, divider?, hint? }`. On
touch screens (`hover: none` and `pointer: coarse`), the menu is a **bottom sheet**.

#### 16.5 `device-alert.js`: new device

Every 15 s (`POLL_MS`) it checks `/status` and `/devices/…`. If there is an undecided paired device, it shows a
pinned notice with "It's mine" and "Revoke" until the owner decides. Shown once per key (`shownKey`).

#### 16.6 `wheel-latch.js`: the wheel stays where it started

While the wheel is turning (`LATCH_MS = 400`), scrolling stays in the panel where the gesture started. Elements
that should receive the wheel as-is (`FREE_TARGETS`: editor, terminal, `textarea`, `input`, and `[data-wheel-free]`) are
excluded. Tested by `test_web_wheel_latch.py`.

#### 16.7 `tooltip.js`: single tooltip

A single `#lo-tooltip` for the whole page. With a mouse, it appears after 350 ms (`SHOW_DELAY_MS`). On touch, a long press
of half a second shows the button's name. A `data-shortcut` adds the key badge.

#### 16.8 `split.js` (`LoroSplit`): draggable dividers

`LoroSplit.attach(container, { name, label, min, minRest, edge, target })` adds a divider to a two-column
grid. By default it sizes the first column; with `edge: 'end'` it sizes the `target` column from the right edge. The
width is saved as `loro_split_<name>`. It is keyboard-accessible. **Project rule:** every divider between
columns can be dragged; `chat-split.js` uses it for the second conversation.

#### 16.9 Shortcuts, palette, and list ordering

- **`actions.js` (`LoroActions`)**: single list of actions. Each has a shortcut string (`"Alt+N"`, `"Mod+K"`:
  Cmd on Mac, Ctrl elsewhere). Letters are matched by `event.code` (physical key), because Option+letter produces
  a different character on Mac. Custom shortcuts are saved in `loro_shortcuts`. The palette, tooltips, and help all read
  this same list.
- **`command-palette.js` (`LoroPalette`)**: Cmd+K / Ctrl+K (§12.2).
- **`recency.js` (`LoroRecency`)**: "last used" as short text ("5m", "4h", "1d", "2mo") and list sorting:
  `recent`, `oldest`, `name-asc`, `name-desc` (`loro_sort_<list>`).

#### 16.10 Remembered state

Folds, widths, and tabs remember what the user left in `localStorage`, across refreshes as well
(`test_web_remembered_state.py`, sprint 7). Examples: `loro_queue_folded`, `loro_repo_collapsed`, `loro_updates_help_open`,
`collapsed_groups`, `rp_width` per project.

### 17. Preferences and local storage

Everything the browser stores goes in `localStorage` with the `loro_` prefix (and `getUiPreference` / `getProjectPreference` for
chat preferences). What follows is the inventory of what I found in the code. Where a key carries a suffix, it is indicated.

| Key | Written by | Purpose |
|---|---|---|
| `loro_theme`, `loro_palette`, `loro_font`, `loro_brand`, `loro_chat_size`, `loro_chat_density`, `loro_chat_width`, `loro_activity_display`, `loro_show_tokens`, `loro_show_quota`, `loro_review_images`, `loro_compact_notice`, `loro_suggested_replies`, `loro_queue_start_folded`, `loro_stats_days` | `presentation.js` (`loro_<key>`) | Appearance and behavior (§5.3). |
| `loro_lang` | `i18n.js` | Language (`es`, `en`, or `auto`). Copied to a `loro_lang` cookie for the server. |
| `loro_lang_server` | `i18n.js` | Last language the server had, as seen by this browser. If the server changes language, the browser adopts it, unless the owner picked another on this device. |
| `loro_queue`, `loro_queue_folded` | `chat/02`, `chat/07` | Browser message queue and its folded state. |
| `loro_pending_relay` | `relay.js` | Relay in progress (§11.5). |
| `loro_tts_voice`, `loro_tts_rate`, `loro_auto_tts`, `loro_barge_in`, `loro_speech_detail`, `loro_pause_seconds`, `loro_send_countdown`, `loro_send_tone`, `loro_dictation` | `chat/02`, `live.js`, `setup-voice.js`, `voice-input.js` | Voice (§14). |
| `loro_notifs`, `loro_notif_text` | `chat/12` | System notifications. |
| `loro_news_seen` | `chat/03` | News already seen. |
| `loro_inbox_badge` | `chat/04` | Inbox badge. |
| `loro_server_name`, `loro_server_icon` | `chat/04` | Server name and icon in the header. |
| `loro_editor` | `workspace.js` | Editor options (§12.1). |
| `loro_term_history:<project>`, `loro_term_highlight` | `terminal-workspace.js`, `terminal-screen.js` | Terminal history and highlighting (§13). |
| `loro_preview_tabs@<project>` | `preview.js` | Preview tabs (§12.5). |
| `loro_repo_collapsed` | `repository.js` | Collapsed repository sections. |
| `loro_split_<name>` | `split.js` | Width of each divider (§16.8). |
| `loro_chat_split@<project>`, `loro_chat_split_width@<project>` | `chat-split.js` | Second conversation (§8.9). |
| `loro_updates_help_open` | `updates.js` | Whether "How to fix it" is open. |
| `loro_shortcuts` | `actions.js` | Custom shortcuts (§16.9). |
| `loro_<key>` of `OPEN_KEY` (sidebar folds) | `chat/05`, `chat/04` | Collapsed sidebar sections. |
| `loro_sort_<list>` | `recency.js` | Sort order for each list. |

Keys that **are deleted** and not stored: `loro_token` (`chat/01` deletes it; the token lives in the session cookie).

**Migration (`legacy-storage.js`):** the previous version was called VoxNode and stored its keys with the prefix
`voxnode_`. This script loads first. For each old key (`IDS`: `loro_palette`, `loro_font`, `loro_brand`, and
every key starting with `voxnode_`), it copies the value to the new name **if the new one does not exist** and deletes the old one. It does not
overwrite anything the owner already had. Tested by `test_web_remembered_state.py` with node.

The `vox*` keys remaining in the code (`voxInboxCount`, `voxEngineNames`, `voxHelp`…) are **`window` globals**, not
`localStorage` keys.

The cookies are: `loro_lang` (language, in `i18n.js`) and the session cookie (`/auth/session`, HttpOnly, set by the server).

### 18. Internationalization

- `i18n.js` (`window.LoroI18n`, 2,582 lines) is a **Spanish dictionary**: the key is the English text (the one in the
  code) and the value is the translation (`const ES = { 'Save as memory': 'Guardar como memoria', … }`).
- **`LoroI18n.t(text)`** chooses the language using `loro_lang` (`es` by default; `en`, or `auto` to follow the browser):
  - If the language is English, it returns the text as-is.
  - If it is Spanish, it looks up the exact key in `ES`; otherwise it tries **templates with placeholders** (`COMPILED`, for text with values), and finally **replacement patterns** (`PATTERNS`).
  - It preserves leading and trailing whitespace.
- **Static markup:** `translate(root)` walks text nodes, `title`, `aria-label`, and `placeholder` on load, and
  a `MutationObserver` translates anything added later. It **skips** anything matching `CONTENT` (user or agent
  text) as well as `script`, `style`, and Material icons.
- The language is applied to `<html lang>`. Changing the language **requires reloading** the page (as noted in its header).
- The server receives the language via the `loro_lang` cookie, because the socket and images do not carry headers.

Rules enforced by `test_web_i18n.py` (T21): **every static text on translated pages has its English version**
(i.e. its key in `ES`), so a new phrase is never left untranslated. What the agent or user writes is
never translated. Identifiers (categories, ratings, states) are not either.

What is **not** translated, per project rule: Git's fetch, pull, push, and stash; and engine names.

### 19. Web client tests

There are **27 tests** `server/tests/test_web*.py`. They are run from `server/` (`python -m unittest discover -s tests -p 'test_web_x.py'`,
as stated in the project's testing rules). None opens a browser. Two ways of running JavaScript inside a test:

- **`node`**, if present: searched via `shutil.which("node")` and, if missing, in `/opt/homebrew/bin/node` and `/usr/local/bin/node`.
  Used by, among others, `test_web_escape.py`, `test_web_rich_blocks.py`, and `test_web_remembered_state.py`.
- **`osascript -l JavaScript`** (macOS JavaScriptCore): writes a temporary script and reads its JSON output. Used by, among
  others, `test_web_queue.py`, `test_web_markdown.py`, `test_web_polling.py`, and `test_web_team.py`. Skipped if `osascript` is missing.

Grouped by what they check:

**Security, copy, and styles**

- `test_web_escape.py`: escaping of data in inline handlers (`jsArg`, "optimization" sprint, A1).
- `test_web12_no_google_fonts.py`: WEB-12, no page loads styles or fonts from Google.
- `test_web_i18n.py`: T21, every translated static text has its English version.
- `test_web_prompts.py`: the prompt library only uses dialog pieces and styles that exist.
- `test_web_daisyui.py`: static daisyUI rules (controls as components, full class names, no custom geometry).

**Chat, queue, and events**

- `test_web_queue.py`: browser queue rules (restoring and when a message may leave).
- `test_web_polling.py`: REV-069, the page requests data from the server when the socket notifies of a change, not on short timers.
- `test_web_markdown.py`: the chat Markdown formatter, with tricky agent replies.
- `test_web_rich_blocks.py`: CAP-22, `loro-chart` and `loro-actions` blocks.
- `test_web_live_markdown.py`: C-67, Worktree tab Markdown escaped like the chat.
- `test_web_parrot_states.py`: C-73, the chat avatar and its posture depending on the turn.
- `test_web_task_status.py`: 68, how each executor report ends (fixed server code).
- `test_web_chat_split.py`: pure logic of the second column (which event belongs to it, swap, remembered state).
- `test_web_chat_tabs_order.py`: CAP-19, reordering tabs without losing any.
- `test_web_remembered_state.py`: sprint 7, five controls remember what the user left.
- `test_web_wheel_latch.py`: the wheel stays on the element where it started.
- `test_web_terminal_screen.py`: Loro's layer around xterm.js.

**Orchestrator, team, and subagents**

- `test_web_orchestration_live.py`: ORQ-VISTA, the "Worktree" tab and the team view above the chat.
- `test_web_worktree_runs.py`: ORQ-VISTA-2, "Current run", running executions, badge, and task rows.
- `test_web_orchestrator_plan.py`: task 73, profile option, plan card, and planned tasks.
- `test_web_orchestrator_reattach.py`: C-81, a dropped stream re-attaches to the same turn.
- `test_web_orchestrator_sent_files.py`: C-82, a file sent again by the principal replaces the previous card.
- `test_web_team.py`: 64, the row for each background executor and the event that refreshes it.
- `test_web_team_talk.py`: CAP-13, team lines in the Live view and in the chat.
- `test_web_chains.py`: 74, "Waiting on: …" for tasks waiting on others.
- `test_web_subagents.py`: SUB-WEB, chip, card, Team tab, and parallel tools.
- `test_web_knowledge_project.py`: C-79, with the orchestrator open, Knowledge requests the orchestration's project.

What these tests **do not** cover: actual visual appearance (that belongs in screenshots and manual tests in
`interno/sprints/`), page loading in Chrome (`scripts/verify_web_cdp.py`, with an isolated server),
and `static/` files without their own test (most of `setup-*.js` and `chat/0x`).

Pending verification: it was not checked how many functions in `static/` are covered by tests, only what each header states.

### 20. Checking syntax and running without Node

- **Syntax with Node:** `/opt/homebrew/bin/node --check path.js`. `node` **is not on the PATH** of this environment (`which node`
  returns nothing); the binary is `/opt/homebrew/bin/node` (symlink to Cellar). Without that binary, `node` tests are
  skipped or use the fallback from §19. `node --check` only parses the file, it does not execute it.
- **Without Node:** the repository has no syntax checker of its own. The path that exists is **JavaScriptCore**
  with `osascript -l JavaScript file.js` (§19), but that command **executes** the file, so it is only suitable for
  test scripts, not for checking a web source file. No other alternative was found in the repository; none is
  invented.
- **Checking without looking at each file's code:** `node --check` on every `static/*.js` and `static/chat/*.js`
  (excluding `vendor/`).
- **What `--check` does not catch:** **load-order** errors (a global used before it exists), Tailwind
  classes missing from the generated CSS, and untranslated text. For those there are the tests in §19 and page
  screenshots.

### 21. Known pitfalls

1. **Chrome cache.** Chrome caches JS files that do not carry `Cache-Control`. When testing in Chrome over CDP, disable the
   cache with `Network.setCacheDisabled` **in every session** (project rule).
2. **Service worker.** `sw.js` caches the app shell (`api.js`, `ws.js`…). If one of those files changes and
   `CACHE_NAME` (`loro-shell-v6`) is not bumped, the installed PWA may serve the old version.
3. **Tailwind classes built from parts** (`'bg-' + color`) are not included in the generated CSS. Write them in full and
   **regenerate** `vendor/tailwind.css` with `scripts/build_tailwind.sh` after every class change.
4. **Globals written from two places** (§3): `voxInboxCount`, `activeSafeMode`, `__mermaidInited`. Anyone reading one must
   know which runs last.
5. **Load order.** A script calling another before it has loaded fails with `ReferenceError` and the rest of the
   page is left half-initialized. Moving a `<script>` in `chat.html` requires reviewing §4.
6. **Wrapped `fetch`.** `loading.js` wraps `window.fetch`. A new polling route not listed in `QUIET`
   keeps the loading bar on.
7. **New orchestrator stream.** A stream started outside `executePrompt` must set `runSeqShown = 0`, or
   `handleWsEvent` discards its events and the bubble stays stuck on "Thinking…" (project rule).
8. **`activity` event.** It is forwarded on every `/conversations/{id}/messages`. Refreshing on every one wakes up
   two open pages in a loop: refresh only if the items changed.
9. **Agent content in HTML.** Never insert it without `LoroSafe.esc`; in inline handlers, use `LoroSafe.jsArg`.
10. **Native dialogs.** Never `prompt`, `confirm`, or `alert`: use `LoroDialog`.
11. **Language change.** Requires reloading the page; `LoroI18n.t` does not re-translate what is already rendered.
12. **`editor.html` is not for the web.** It sits in `static/vendor/editor/` but is the page shown by the editor in the
    **Android app** (per its header). The web loads `codemirror.js` directly (§12.1).
13. **Orchestrator `rewind`** only resets the event cursor; it does not undo anything (§9.2). Project
    checkpoints are a different thing (§12.7).
14. **Two chat sockets.** `chat/02` and `chat-split.js` each open their own `/ws/chat`. Events from one must not be
    applied to the other: `chat-split.js` separates them by `stream id` and conversation.
15. **Session expiration.** A 401 on any `apiFetch` triggers `sessionLost()` (chat) or `onUnauthorized` (api.js).
    Do not retry in a loop with the key; the silent session check (`recoverSession`, 15 s) does not ask for it.
16. **Theme variable names.** Project documentation mentions `--vn-*`; the code uses `--lo-*` (§5.2).
    Searching for `--vn-` will find nothing.

### 22. Pending verification and risks

**Pending verification** (the code was not read in the required detail, or could not be confirmed):

- `orchestrator.js` (2,281 lines) and `orchestrator-live.js` (1,361): documented by their functions and endpoints, not
  function by function. The HTTP methods of some calls were not checked (only the paths are cited).
- `knowledge.js` (734 lines), `repository.js` (558), `workspace.js` (863), `chat/08` (974), `chat/12` (894), and
  `i18n.js` (2,582 lines, mostly the dictionary): only by header, functions, and calls.
- `setup-overview.js`, `setup-security.js`, and `setup-state.js`: by header and API calls.
- `welcome.html`: its inline `<script>` was not read.
- Value of `FALLBACK_REFRESH_MS` and the Live mode countdown timers.
- Whether the double write to the globals in §3 is intentional.
- `presentation.js` and `chat.html` may apply theme classes at different times; the exact startup sequence was not checked.
- Whether `test_c72f_parrot_icon.py` exists and covers the parrot drawing (cited in project documentation).

**Risks:**

- **No compiler or reference checking:** a misspelled global only fails at runtime, in the
  browser. Tests cover certain pieces, not the whole client.
- **Dependency on `<script>` order:** moving a file breaks the page without a syntax error.
- **Generated Tailwind:** a class change without regenerating leaves an element unstyled, silently.
- **`loading.js` wraps `fetch`** for the entire client: a bug in that wrapper affects every request.
- **Browser and service worker caches:** can serve stale code after an update.
- **Very large files** (`i18n.js`, `orchestrator.js`, `chat.html` with its `<style>`): hard to review in a single pass.
- **No tests for `setup-*.js` and `chat/0x`:** most of their behavior is only checked manually.

### 23. Checks performed in this review

Code reading and read-only checks. No code was modified.

- **Syntax of all 76 scripts** (`static/*.js` and `static/chat/*.js`, excluding `vendor/`) with `/opt/homebrew/bin/node --check`: 76 passed, 0 errors (Node v25.4.0).
- **Inventory coverage:** each of the 76 files is named in the chapter (searched by filename; none missing).
- **Web tests:** 27 files `server/tests/test_web*.py` (counted with `ls`). Their headers were read; **they were not run** (the chapter does not change code).
- **Theme variables:** `--lo-` appears in `theme.css`, `chat.html`, and `themes.js`; `--vn-` does not appear in any web file.
- **Endpoints:** taken from the call strings in each script; HTTP methods are only cited where the code or file header indicates them.
- **Node in PATH:** `which node` returns nothing; the binary exists at `/opt/homebrew/bin/node`.




---
# 6. Android App: Compose, Data, Networking, Voice, and Tests

> Technical chapter on the Loro Android app (`app/`). It is written by reading the actual code in
> `app/src/main/java/dev/sergiomoral/loro/` (≈54,000 lines in `main`), the resources, the manifest, the flavors,
> `detekt.yml`, `app/build.gradle.kts`, the tests in `app/src/test`, and the CI workflow. When something is not
> completely clear, it is stated explicitly in "To Verify" or in "Pitfalls". HTTP routes are cited as
> used by `LoroApiClient`; the endpoints are described in chapters 01 to 04.

### Table of Contents

1. [Scope, sources, and conventions](#1-scope-sources-and-conventions)
2. [Build, flavors, and Gradle configuration](#2-build-flavors-and-gradle-configuration)
3. [Quality: detekt, CI, `checkVoxControls`, and `loro-check.sh`](#3-quality-detekt-ci-checkvoxcontrols-and-loro-checksh)
4. [Manifest, Android components, and permissions](#4-manifest-android-components-and-permissions)
5. [General architecture](#5-general-architecture)
6. [`MainViewModel` and its extensions](#6-mainviewmodel-and-its-extensions)
7. [Data layer (`data/`)](#7-data-layer-data)
8. [Networking (`network/`) and connection](#8-networking-network-and-connection)
9. [Pairing and QR (`qr/`)](#9-pairing-and-qr-qr)
10. [Server synchronization](#10-server-synchronization)
11. [Screens and components by function](#11-screens-and-components-by-function)
12. [Voice (`voice/`)](#12-voice-voice)
13. [Notifications, foreground service, and shortcuts (`util/`)](#13-notifications-foreground-service-and-shortcuts-util)
14. [Themes, icons, and the animated parrot](#14-themes-icons-and-the-animated-parrot)
15. [Internationalization](#15-internationalization)
16. [Unit tests](#16-unit-tests)
17. [Signing and distribution](#17-signing-and-distribution)
18. [Known pitfalls](#18-known-gotchas)
19. [To verify and risks](#19-to-verify-and-risks)
20. [Checks performed in this write-up](#20-checks-performed-while-writing-this-chapter)

---

### 1. Scope, sources, and conventions

The Android app is a native client for the `server/loro_api` server. It does not run agents: it talks to the server over
HTTPS (REST and SSE) and WebSocket, keeps an encrypted copy of recent conversations for offline reading, and
has a local message queue that survives app restarts. It shares the code editor with the web client
(`server/loro_api/web/static/vendor/editor`, included as assets). The parrot drawing is described in §14.3.

**Conventions in this chapter**

- Class and function names are those from the code. Numbers in parentheses in the tables are line counts
  (`wc -l`) at the time of writing.
- "ViewModel" = `MainViewModel` (`ui/MainViewModel.kt`). Its "extensions" are
  `fun MainViewModel.something()` functions in `ui/MainViewModel*.kt` files; they share private state via `internal`.
- "Controller" = an `internal` class that receives the ViewModel in its constructor (`ConnectionController`,
  `OrchestratorController`, etc.). Each owns a slice of state; visible state lives in a single
  `StateFlow<MainUiState>`.
- Anything that could not be confirmed by reading the code is marked as **To verify**.

**What it does not cover**: the server (chapters 01 to 04), the web client (`server/loro_api/web`), and branding in
`branding/`. Endpoints are named here only from the client side.

---

### 2. Build, flavors, and Gradle configuration

Source: `app/build.gradle.kts`, `gradle/libs.versions.toml`, `gradle.properties`, `settings.gradle.kts`.

| Item | Value | Notes |
|---|---|---|
| Android Gradle Plugin | 8.7.3 | `libs.versions.toml` |
| Kotlin | 2.0.21 | with the Kotlin Compose plugin (`kotlin.compose`) |
| `namespace` / `applicationId` | `dev.sergiomoral.loro` | the `foss` flavor appends `.foss` |
| `compileSdk` / `targetSdk` | 35 / 35 | mandatory edge-to-edge (see §18) |
| `minSdk` | 26 | Android 8.0 |
| `versionCode` / `versionName` | see `app/build.gradle.kts` | hardcoded in the file; no automatic calculation |
| Java / JVM target | 17 | `compileOptions` and `kotlinOptions` |
| Compose BOM | 2024.10.01 | Material 3 and `material-icons-extended` |
| OkHttp | 4.12.0 | all networking (REST, SSE, and WebSocket) |
| kotlinx.serialization | 1.7.3 | JSON; `ignoreUnknownKeys` on almost all instances |
| kotlinx.coroutines | 1.9.0 | |
| DataStore Preferences | 1.1.1 | device settings (`loro_settings`) |
| Lifecycle / Activity Compose | 2.8.7 / 1.9.3 | |
| CameraX | 1.4.0 | `foss` flavor only (QR scanner) |
| ZXing core | 3.5.3 | `foss` flavor only |
| Play Services Code Scanner | 16.1.0 | `play` flavor only |
| Detekt | 1.23.7 | plugin `io.gitlab.arturbosch.detekt` |
| Tests | JUnit 4.13.2 | `testImplementation` only |

**Flavors.** There is a single dimension, `distribution`:

| Flavor | `applicationIdSuffix` | `versionNameSuffix` | Display name | QR scanner |
|---|---|---|---|---|
| `play` | — | — | "Loro" | Google Code Scanner (`src/play/.../QrScannerBridge.kt`) |
| `foss` | `.foss` | `-foss` | "Loro FOSS" | CameraX + ZXing (`src/foss/.../FossQrScannerActivity.kt` and `QrScannerBridge.kt`) |

The `QrScannerBridge` interface is the same in both flavors (`launch(...)`), and the QR code parsing logic
(`parseQrPairing`) lives in `main`, so both flavors share everything except the camera reader.
Gradle tests run against `playDebug` (`testPlayDebugUnitTest`, `assemblePlayDebug`).

**Source sets.** `src/main` (shared code), `src/play` and `src/foss` (QR scanner only), `src/test` (unit tests).
**`src/androidTest` does not exist**: there are no instrumented tests in the repository.

**Assets shared with the web client.** `build.gradle.kts` adds `server/loro_api/web/static/vendor/editor` as an
assets folder. The code editor is built once for the web (`tools/editor-bundle`) and the app uses it
as-is, without manual copying.

**Useful tasks**

```text
./gradlew --console=plain -q testPlayDebugUnitTest     # unit tests (play flavor)
./gradlew --console=plain -q detekt                    # static analysis
./gradlew --console=plain -q assemblePlayDebug         # debug APK
```

The APK lands at `~/.gradle/builds/Loro/app/outputs/apk/play/debug/app-play-debug.apk`
(the build directory is outside the repository; it is not in `app/build`).

**`preBuild` behavior.** The `checkVoxControls` task (§3) is added as a dependency of `preBuild`; any
Android build runs it first. If it fails, the build stops before reaching Kotlin.

**Release.** `buildTypes.release` has `isMinifyEnabled = false` and references `proguard-rules.pro`, which **does not exist**
in `app/` (see §17).

---

### 3. Quality: detekt, CI, `checkVoxControls`, and `loro-check.sh`

#### 3.1 Detekt

Source: `detekt.yml` (root), `detekt-baseline.xml` (root), `app/build.gradle.kts` (`detekt` block).

- `buildUponDefaultConfig = true`, `allRules = false`, and `ignoreFailures = false`: analysis fails the build if
  there are any new issues.
- `build.maxIssues: 0`: no issue is allowed that is not in the baseline.
- The baseline (`detekt-baseline.xml`) has **99 recorded issues**. The most frequent are
  `LongMethod` (23), `CyclomaticComplexMethod` (21), `ComplexCondition` (13), `MatchingDeclarationName` (10),
  `NestedBlockDepth` (9), `LoopWithTooManyJumpStatements` (6), `UnusedParameter` (5), and `UnusedPrivateProperty` (3).
  These are accepted debt: **do not add new issues**; fix them or justify them in the baseline with
  context.

Relevant thresholds in `detekt.yml` (Compose screens are large; the file says so explicitly):

| Rule | Status | Threshold | Note |
|---|---|---|---|
| `LongMethod` | active | 120 lines | |
| `CyclomaticComplexMethod` | active | 25 | `ignoreSimpleWhenEntries: true` |
| `LongParameterList` | **inactive** | — | |
| `TooManyFunctions` | active | 40 per file, class, interface, and object; 20 per enum; `ignorePrivate: false` | see below |
| `MaxLineLength` | **inactive** | — | |
| `WildcardImport` | **inactive** | — | |
| `FunctionNaming` | **inactive** | — | |
| `TooGenericExceptionCaught` | **inactive** | — | |

**`TooManyFunctions`** also counts private functions (`ignorePrivate: false`). That is why controllers and
large screens (`MainViewModel.kt` with 1,825 lines, `NavigationDrawerContent.kt` with 1,196,
`SettingsAndStatusScreen.kt` with 1,229) are split into extension files or subcomponents. When creating a
new function in a large file, check first whether it fits in a `MainViewModel*.kt` file or a separate
component.

#### 3.2 CI (`.github/workflows/ci.yml`)

- Runs on every `push` and `pull_request`, on `ubuntu-latest`, with Temurin 17, Python 3.12, Node 20, and `oxlint`.
- Two steps: `./scripts/loro-check.sh lint` (ruff, mypy, oxlint on the web client, and detekt) and
  `./scripts/loro-check.sh test` (server unittest and `testPlayDebugUnitTest`).
- The workflow itself notes that it is Linux for now; tests that depend on macOS would need a separate job.

`scripts/loro-check.sh` is the source of truth: the workflow and manual usage call the same script.

| Action | Actual commands |
|---|---|
| `lint` | `ruff check`, `mypy server/loro_api`, `oxlint`, `./gradlew -q detekt` |
| `test` | `python -m unittest discover -s server/tests`, `./gradlew -q testPlayDebugUnitTest` |
| `build` | `./gradlew -q assemblePlayDebug` |

#### 3.3 `checkVoxControls`: the control-design guardian

The task in `app/build.gradle.kts` reads all `.kt` files under `src/main/java` except `LoroComponents.kt` and looks for
calls to the Material controls that Loro replaces:

`Switch(`, `Slider(`, `RangeSlider(`, `FilterChip(`, `Checkbox(`, `RadioButton(`, `SegmentedButton(`

If it finds any, it fails with the `file:line` list and the message "Use the Loro controls from LoroComponents.kt
instead of the Material ones." The task name keeps `Vox` for compatibility.

In practice: a new control is created or taken from `ui/components/LoroComponents.kt` and
`LoroSheets.kt`; the Material one is never used in a screen.

---

### 4. Manifest, Android components, and permissions

Source: `app/src/main/AndroidManifest.xml`, `app/src/foss/AndroidManifest.xml`, `res/xml/*.xml`.

#### 4.1 Permissions

| Permission | Purpose |
|---|---|
| `INTERNET`, `ACCESS_NETWORK_STATE` | networking and network state (`NetworkMonitor`, `CarNetwork`) |
| `USE_BIOMETRIC` | biometric confirmation for risky actions (`util/StepUp.kt`, optional and off by default) |
| `RECORD_AUDIO` | dictation and Live mode (`voice/`) |
| `CAMERA` | QR scanner in the `foss` flavor (CameraX); `uses-feature camera` with `required=false` |
| `POST_NOTIFICATIONS` | notifications for finished tasks and pending decisions |
| `POST_PROMOTED_NOTIFICATIONS` | Android 16: the ongoing notification of a task can be promoted to a "Live Update" (status bar chip) |
| `FOREGROUND_SERVICE`, `FOREGROUND_SERVICE_DATA_SYNC` | `TaskMonitorService` while a task runs with the app in the background |
| `REQUEST_INSTALL_PACKAGES` | install a downloaded update (related to `UpdatesScreen`; exact flow is to be verified) |

`<queries>` declares the speech recognition (`android.speech.RecognitionService`) and speech synthesis
(`TTS_SERVICE`) services, required since Android 11 to discover them.

#### 4.2 Activities, services, and receivers

| Component | Exported | Role |
|---|---|---|
| `MainActivity` | yes (launcher) | single activity. `launchMode="singleTop"`, `windowSoftInputMode="adjustResize"`. `SEND` (text, image, `*/*`) and `SEND_MULTIPLE` filters for sharing from other apps |
| `StartLive` (`activity-alias`) | no | shortcut to `MainActivity` that opens Live; used only by the tile and the app shortcut |
| `LiveTileService` | yes, protected by `BIND_QUICK_SETTINGS_TILE` | "Speak" Quick Settings tile (opens Live) |
| `PermissionActionReceiver` | no | "Allow" and "Deny" buttons on the permission notification |
| `TaskMonitorService` | no | foreground service of type `dataSync` (§13) |
| `FileProvider` (`androidx.core`) | no | file sharing with `res/xml/file_paths.xml` |
| `FossQrScannerActivity` | no (`foss` only) | camera scanner |

`LoroApp` (the `Application` class) starts a thread that reads the UI preferences at startup
(`loro_ui`, `loro_drafts`, `loro_my_chat`, `loro_conversation_views`, `loro_sort`, `loro_relay`, `loro_queue`,
`loro_orchestrator`). That way the first frame does not wait on disk.

#### 4.3 Other attributes

- `allowBackup="false"`: data does not leave via Android backup (tokens and conversations).
- `enableOnBackInvokedCallback="true"`: the Android 14+ back gesture goes through `MainBack.kt`.
- `networkSecurityConfig`: allows cleartext HTTP (see §8.4); actual HTTP filtering is done by `CleartextGuard`.
- `res/values/themes.xml` defines `@style/Theme.Loro` referenced by the manifest; the Compose theme is set by `ui/theme/Theme.kt`.

---

### 5. General architecture

#### 5.1 Layers

```mermaid
flowchart TB
    subgraph UI["ui/ · Jetpack Compose"]
        MS[MainScreen / MainChatLayout / MainBottomBar]
        SH[Sheets and dialogs<br/>MainScreenOverlays, LoroSheets]
        COMP[ui/components/ · 87 files]
    end
    subgraph VM["ui/MainViewModel + extensions"]
        VMC[MainViewModel<br/>_uiState: MutableStateFlow&lt;MainUiState&gt;]
        CTRL[Controllers<br/>Connection, Knowledge, Files,<br/>Orchestrator*, ConversationTeam, ...]
        EXT[Extensions MainViewModel*.kt]
    end
    subgraph DATA["data/"]
        REPO[SettingsRepository<br/>DataStore loro_settings]
        CRYPTO[TokenCrypto · Keystore]
        QUEUE[QueueStore · loro_queue]
        OFFL[OfflineChatStore · encrypted]
        MODELS[@Serializable models]
    end
    subgraph NET["network/"]
        API[LoroApiClient<br/>OkHttp REST · SSE · WS]
        MON[NetworkMonitor · CarNetwork]
    end
    subgraph VOICE["voice/"]
        VM2[VoiceManager]
        DICT[VoiceDictation]
        PLAY[SpeechPlayback]
    end
    subgraph UTIL["util/"]
        TMS[TaskMonitorService]
        NOTIF[NotificationHelper]
    end
    SRV[(Loro Server<br/>HTTPS · WSS)]

    MS --> VMC
    SH --> VMC
    COMP --> VMC
    VMC --> CTRL
    VMC --> EXT
    VMC --> REPO
    VMC --> QUEUE
    VMC --> OFFL
    VMC --> API
    VMC --> VM2
    VMC --> MON
    API --> SRV
    REPO --> CRYPTO
    OFFL --> CRYPTO
    TMS --> API
    TMS --> NOTIF
    VM2 --> DICT
    VM2 --> PLAY
```

**Golden rule.** The UI reads `uiState` (a `StateFlow`) and sends intents to the ViewModel; it does not call the network.
Screens that need specific data (an editor, a diff) request it from the ViewModel or a controller and keep
their own local state only if it does not affect other screens.

#### 5.2 Threads

- **Main:** Compose, `MainViewModel` (`viewModelScope`), and state.
- **OkHttp:** WebSocket and SSE callbacks arrive on its thread. `MainViewModel.openLiveConnection`
  forwards them with `eventsOnMain.post { handleWsEvent(ev) }` so that event ordering is preserved on the main
  thread (ADV-03).
- **IO:** file reads and writes run with `withContext(Dispatchers.IO)` (queue, offline copies).

#### 5.3 State: `MainUiState`

`MainUiState` (`ui/MainViewModel.kt`, lines 87–283) is a `data class` with **around 140 fields**. Grouped
by function:

| Group | Representative fields | Written by |
|---|---|---|
| Settings and connection | `settings`, `isConnected`, `connectionDrop`, `connectionError`, `readOnlyDevice` | `ConnectionController`, `reconnectAndLoadContext` |
| Chat | `messages`, `isStreaming`, `activeConversationId`, `activeWorkdir`, `inputText`, `replyTo`, `quote`, `pendingAttachments` | `MainViewModelQueue`, `MainViewModelEvents` |
| Engine, project, and model | `engines`, `activeEngine`, `projects`, `models`, `activeModel`, `activeMode`, `activeEffort`, `safeMode` | `MainViewModelSession`, `MainViewModelConversations` |
| Queue | `queuedPrompts` (local), `queuePaused`, `serverQueue` (server-side), `serverQueuePaused` | `MainViewModelQueue`, `queue` event |
| Orchestrator | `orchestrator`, `orchestratorStatus`, `orchestratorBatches`, `orchestratorTeam`, `orchestrationLive`, `conversationTeam`, `principalGauge`, `versionsPreview` | `OrchestratorController` and related controllers |
| Voice | `isDictating`, `isVoiceTurnActive`, `isLiveMode`, `liveTranscript`, `liveSendSeconds`, `livePaused` | `MainViewModelVoice` |
| Diffs and Git | `diffViewerOpen`, `diffData`, `turnChanges`, `gitCommitTitle`, `gitBusy`, `workspaceToolTab` | `ProjectFilesController`, `MainViewModelGit` |
| Knowledge | `knowledge`, `memoryEditor`, `skillEditor`, `proposalHint` | `KnowledgeController`, `MainViewModelKnowledge` |
| Settings and utilities | `mcpConfig`, `updates`, `metrics`, `serverLogs`, `savedPrompts`, `slashCommands`, `terminalOutput` | their `MainViewModel*` files |
| Notices | `bannerMessage`, `taskHint`, `compactHint`, `quotaOffer`, `ownerNotices`, `interruptedRun`, `inboxCount` | various |

Helper types (`RelaySheetState`, `CopyOffer`, `KnowledgeState`, `MemoryEditorState`, `SkillEditorState`,
`OrchestratorUiState`, `QuotaOffer`, `ContextEditor`) live in the same file. `MainUiState` has many
fields because it is the single source of truth: there is no duplicated state in screens except what is marked as
"local" in the component (for example, text currently being typed that has not reached the ViewModel yet).

**UI state persistence.** Whatever the user collapses, expands, or resizes is saved in
preferences (`ui/RememberedState.kt`, `PrefsRememberedStore`; in tests, `MemoryRememberedStore`). That way it is
remembered across sessions (project rule).

#### 5.4 Controllers

Each controller receives the ViewModel (or its `scope` and `state`) and does not know about the screens.

| Controller | File | Responsibility |
|---|---|---|
| `ConnectionController` | `ui/ConnectionController.kt` | reconnection with backoff, brief and long disconnect notices, socket probing on resume |
| `KnowledgeController` | `ui/KnowledgeController.kt` | memory, skills, proposals, and the project they belong to |
| `ProjectFilesController` | `ui/ProjectFilesController.kt` | open diffs and re-reading them while a turn is working (throttled) |
| `OrchestratorController` | `ui/OrchestratorController.kt` (684 lines) | follow an orchestration: events, messages, plans, principal profiles, handoffs |
| `OrchestratorConfigController` | `ui/OrchestratorConfigController.kt` | orchestrator settings: profiles, context, aptitude suggestions |
| `OrchestrationVersionsController` | `ui/OrchestrationVersionsController.kt` | versions of an orchestration (compare and apply one) |
| `OrchestrationLiveController` | `ui/OrchestrationLiveController.kt` | the "Live" view of an orchestration and the team above the chat |
| `ConversationTeamController` | `ui/ConversationTeamController.kt` | the team of a conversation (its subagents and their activity) |
| `NotesActions` | `ui/components/NotesActions.kt` | notes, summary, and title of a conversation (one function per action) |
| `RememberedChoices` | `ui/RememberedState.kt` | remember recent choices |
| `ListIdentity` | `ui/ListIdentity.kt` | identity of list rows (the class has no documentation of its own; see the code) |
| `ConversationViews` | `ui/ConversationViews.kt` | where each conversation was left in the list (MOV-11) |
| `StepUp` | `util/StepUp.kt` | biometric or screen-lock confirmation |

---

### 6. `MainViewModel` and its extensions

`ui/MainViewModel.kt` (1,825 lines) contains the class, `MainUiState`, and the helper types. Responsibilities
are split across `MainViewModel*.kt` files that add extension functions. Each extension
uses the ViewModel's `internal` properties.

| File | Lines | Responsibility | Entry functions (examples) |
|---|---:|---|---|
| `MainViewModel.kt` | 1,825 | class, state, `init`, initial connection, settings, attachments, permissions, Live | `reconnectAndLoadContext`, `loadContext`, `sendCurrentMessage`, `respondPermission`, `setAppForeground` |
| `MainViewModelQueue.kt` | 625 | message sending, local and server queue, `executePromptNow`, response watchdog | `sendPrompt`, `flushOutbox`, `tryFlushNextQueuedPrompt`, `executePromptNow`, `startStreamWatchdog` |
| `MainViewModelEvents.kt` | 826 | events for a running turn, continuing in a copy, failures, and background notices | `handleWsEvent`, `followRemoteTurn`, `offerCopy`, `offerAfterReadOnly` |
| `MainViewModelConversations.kt` | 582 | picking engine, project, and conversation; opening one; reattaching to a turn; folder browser | `selectEngine`, `selectProject`, `selectConversation`, `openConversation`, `resumeAfterReconnect` |
| `MainViewModelGit.kt` | 420 | commits, `push`, step labels, terminal, and conversation actions | `submitGitCommit`, `runGitPush`, `generateAiCommitMessage` |
| `MainViewModelRelay.kt` | 359 | handoffs to another agent, metrics, MCP, updates, and exporting a task | `openRelay`, `continueRelayInCopy`, `loadRelayPreview`, `closeRelay` |
| `MainViewModelSession.kt` | 357 | model, mode, and effort; saved prompts; slash commands; server logs | `selectModel`, `selectMode`, `applyMode`, `selectEffort`, `onPromptsOpened` |
| `MainViewModelVoice.kt` | 295 | dictation, Live mode, and the sandbox and sharing toggles | `toggleDictation`, `onSystemSpeechResult`, `startLiveMode`, `startLiveWhenReady` |
| `MainViewModelKnowledge.kt` | 243 | quota and task hints, context options, interrupted runs, and stopping tasks | `dismissQuotaOffer`, `resumeAfterQuota`, `offerTaskHint`, `dismissCompactHint` |
| `MainViewModelTools.kt` | 190 | shared content, artifacts, retries, and importing desktop conversations | `addSharedContent`, `openArtifact`, `retryPrompt`, `refreshQuota` |
| `MainViewModelOrchestrator.kt` | 42 | what the rest of the chat asks about the orchestrator | `isOrchestrating`, `markSeenOnScreen`, `ownerNoticeText`, `proposalRows` |
| `MainViewModelOffline.kt` | 101 | encrypted copy of the latest conversations (UX-8) | `watchOfflineCopy`, `showLastChatFromCopy`, `forgetOfflineCopy` |
| `MainViewModelDevices.kt` | 60 | notice for a newly paired device: confirm or revoke | `watchNewDevices`, `confirmNewDevice`, `revokeNewDevice` |
| `MainViewModelArtifacts.kt` | 57 | project artifact gallery (CAP-23) | `refreshArtifacts`, `removeArtifact` |
| `MainViewModelNotes.kt` | 31 | conversation notes, summary, and title (the calling logic is in `NotesActions`) | — |

How to read the code for a flow: start at the intent in `MainViewModel` or the extension, follow the
call to `api.*` in `LoroApiClient`, and return to the `_uiState.update { … }` that updates the screen.

**Send flow** (simplified from `sendPrompt`, `MainViewModelQueue.kt:26`):

```mermaid
sequenceDiagram
    participant U as Screen (composer)
    participant VM as MainViewModel.sendPrompt
    participant Q as Local queue (QueueStore)
    participant WS as WebSocket /ws/chat
    participant S as Server
    U->>VM: sendCurrentMessage()
    alt local command (/estado, /tests, /lint, /run, /ayuda, /diffs)
        VM->>VM: runLocalSlashCommand (no agent turn)
    else phone is busy or offline
        VM->>Q: enqueues QueuedPrompt (without sending)
    else connected and idle
        VM->>WS: sendChat(prompt, model, mode, effort, ...)
        WS-->>VM: accepted → init → status → delta → done
    end
    Note over Q,S: on reconnect, flushOutbox uploads the queue to POST /queue
```

**Response watchdog.** `startStreamWatchdog` (`MainViewModelQueue.kt:595`) checks every 4 s; if no
WebSocket event has arrived in 4 s, it queries `GET /status`. If the server says the turn is still
running, it reattaches (`attachToActiveRun`) and, if the socket is down, reconnects. Otherwise, it clears `isStreaming`.
The constant `LONG_TURN_MS = 120 000` (`MainViewModelQueue.kt:278`) decides whether interrupting a long turn to send a message asks for confirmation, when the `confirmInterrupt` setting is enabled.

**Background execution polling.** `setAppForeground(false)` starts `TaskMonitorService` if a turn is
running (§13); on return, it cancels the service and, if the app was away for at least `awayReloadSeconds`, reloads the
open orchestration.

---

### 7. Data layer (`data/`)

Twenty-three `.kt` files (≈3,900 lines). The models are `@Serializable` and are used to decode server
responses; local persistence uses DataStore, SharedPreferences, and files in `filesDir`.

#### 7.1 File table

| File (lines) | Purpose | Key classes |
|---|---|---|
| `ArtifactModels.kt` (27) | artifacts left by an agent in the project (plans, reports) | `ProjectArtifact`, `ProjectArtifactsResponse` |
| `ChatModels.kt` (382) | messages, steps, questions, subagents, attachments, WebSocket events, and queue | `ChatMessage`, `AgentStep`, `WsEvent`, `QueuedPrompt`, `PendingAttachment`, `QuestionItem`, `ChecklistStep`, `SubagentBadge`, `UploadedImage` |
| `ClientPreferences.kt` (151) | client preferences that belong to the app, not the server | `ClientPreferences`, `ChatStartup`, `ActivityDisplay`, `SpeechDetail`, `PillDetail`, `SpeechKind`; constant `MAX_SEND_COUNTDOWN_SECONDS = 3` |
| `ConversationModels.kt` (215) | conversation lists, children, desktop/import conversations, transcripts | `ConversationItem`, `ConversationChild`, `DesktopConversationItem`, `ConversationsResponse`, `TranscriptMessage` |
| `EngineModels.kt` (144) | engines, models, quotas, RAM and CPU, sessions | `EngineItem`, `EnginesResponse`, `ModelItem`, `ModelsResponse`, `SessionInfo`, `RamInfo`, `CpuInfo` |
| `EngineNames.kt` (21) | short engine names in one place; connector engines take the name sent by the server | `object EngineNames` |
| `GitModels.kt` (168) | Git status, history, `stash`, worktrees, and commits | `GitWorkspaceStatus`, `GitWorkspaceFile`, `GitHistoryItem`, `GitStash`, `GitWorktree`, `GitActionResponse`, `GitGenerateCommitResponse` |
| `InboxModels.kt` (95) | "Waiting for you" and recent activity | `InboxItem`, `InboxResponse`, `OwnerNotice`, `EndedRun`, `ActivityItem`, `ActivityEntry` |
| `KnowledgeModels.kt` (252) | memory, skills, proposals, cross-engine handoffs, and linked tasks | `KnowledgeOverview`, `MemoryEntry`, `SkillInfo`, `HandoffPreview`, `RelayState`, `TaskLinks`, `TaskInfo` |
| `OfflineChatCipher.kt` (36) | AES-GCM byte encryption for the offline copy; key comes from a provider (Keystore) | `OfflineChatCipher` |
| `OfflineChatCodec.kt` (85) | serializes the offline copy and trims it (last messages and max output size) | `OFFLINE_MAX_MESSAGES`, `OfflineChat`, `OfflineMessage`, `OfflineStep` |
| `OfflineChatStore.kt` (90) | offline copy files per node and conversation; max conversations per node | `OfflineChatStore`, `OFFLINE_MAX_CONVERSATIONS = 20` |
| `OrchestrationLive.kt` (427) | live state of an orchestration: tasks, team, decisions, and owner questions | `OrchestrationLiveView`, `LiveRun`, `LiveTeam`, `LiveDecision`, `LiveOwnerQuestion`, `LiveLastAction` |
| `OrchestrationModels.kt` (271) | orchestrations, messages, plans, and detail | `OrchestrationItem`, `OrchestrationList`, `OrchestrationPlan`, `OrchestrationMessage`, `OrchestrationDetail` |
| `OrchestrationVersions.kt` (79) | versions of an orchestration for comparison | `OrchestrationVersions`, `OrchestrationVersion`, `VersionsPreview`, `VersionsResolved` |
| `OrchestratorModels.kt` (262) | orchestrator profile, participants, executors, context options | `OrchestratorProfile`, `OrchestratorParticipant`, `OrchestratorExecutor`, `ContextChoice`, `ContextOptionsResponse` |
| `ProjectModels.kt` (179) | projects, changes, files, containers, and folder browser | `ProjectItem`, `ProjectChanges`, `FsBrowseResponse`, `FsFilesResponse`, `DockerContainer` |
| `QueueStore.kt` (92) | persisted local queue (SharedPreferences and attachment files) | `QueueStore`, `StoredPrompt`, `StoredAttachment`, `encodeQueue`, `decodeQueue` |
| `ServerModels.kt` (215) | server status, scheduled tasks, storage, news, and metrics | `ScheduledTask`, `StorageUse`, `News`, `MetricItem`, `TokenRow` |
| `SettingsRepository.kt` (222) | app and per-node settings; token encryption | `SettingsRepository`, `AppSettings`, `ServerNode`, `DEFAULT_SPEECH_SILENCE_SECONDS` |
| `SharedLanguage.kt` (12) | the server language is shared across clients; the phone calls "system" `auto` | `followSharedLanguage`, `sharedLanguageOf` |
| `TerminalModels.kt` (50) | named terminals, profiles, and output | `NamedTerminal`, `TerminalInventory`, `TerminalOutput`, `TerminalProfile` |
| `TokenCrypto.kt` (78) | encryption of the token and offline copies with an Android Keystore key | `TokenCrypto` |

#### 7.2 Preferences: DataStore `loro_settings`

`SettingsRepository` (`data/SettingsRepository.kt`) stores settings using **Preferences DataStore** under the name
`loro_settings`. There are two groups:

**Per node** (`ServerNode`, serialized as JSON under the `server_nodes_json` key):

| Field | Storage | Notes |
|---|---|---|
| `id`, `name`, `primaryUrl`, `icon` | plaintext | `primaryUrl` is normalized: trimmed and without trailing `/` |
| `apiToken` | **encrypted** (`enc:` + AES-GCM, §7.3) | never plaintext; if Keystore fails, saving fails (SEG-09) |
| `certSha256` | plaintext, lowercase | pinned certificate fingerprint (§8.3). Not secret |

The `active_node_id` key identifies the active node. There is a migration: if `server_nodes_json` does not exist, a
`default-node` is created from the legacy `server_url` and `api_token` keys. When saving, those legacy keys
are deleted (ADR-13), and the old token is never written back in plaintext.

**Device settings** (flat keys, `writeDeviceSettings`):

| Group | Keys | Default values |
|---|---|---|
| Network | `require_https` | `false` |
| Voice | `use_neural_voice`, `neural_voice_id`, `local_voice_name`, `auto_speak_on_voice`, `live_send_tone`, `auto_read_tts`, `tts_rate`, `tts_pitch`, `speech_silence_seconds`, `hands_free_live`, `keep_screen_on_live` | voice `es-ES-AlvaroNeural`; rate 1.05; pitch 0.98; silence 1.5 s (range 1–8 s) |
| Theme | `theme_mode`, `theme_palette`, `theme_font`, `theme_icon` | `dark`, `loro`, `loro`, `auto` |
| Client preferences | `client_preferences` (JSON of `ClientPreferences`) | `ClientPreferences()` |

Inside `ClientPreferences`, if a value is not understood (an enum from a newer version), `clientJson` uses
`coerceInputValues = true` and that field falls back to its default; the rest is not lost (ADR-31).

**SharedPreferences files** (not DataStore), by purpose:

| File | Key(s) | Content |
|---|---|---|
| `loro_drafts` | `draft_<conversation or __new__>` | composer draft per conversation |
| `loro_my_chat` | `engine`, `conversation` | last opened chat ("my chat") to reopen on startup |
| `loro_queue` | `queue` | local queue (JSON), §7.4 |
| `loro_relay` | — | cross-engine handoff state |
| `loro_orchestrator` | `mode_<node>`, `last_<node>` | whether the user was in the orchestrator and which orchestration was last open |
| `loro_conversation_views`, `loro_sort` | — | list scroll position (MOV-11) and list sorting (`RememberedState.kt`) |
| `loro_dns` | — | last known good server addresses (§8.6) |

#### 7.3 Encryption: Keystore, `TokenCrypto`, and `OfflineChatCipher`

`TokenCrypto` (`data/TokenCrypto.kt`) is the only place that encrypts tokens:

- **Key:** 256-bit AES in the **Android Keystore** (`AndroidKeyStore`), alias `loro_token_aes_key`,
  purpose encrypt and decrypt, GCM mode, no padding. The key is non-exportable. Creation is guarded with
  `@Synchronized` (ADR-14) so two threads do not create two keys.
- **Format:** `enc:` + Base64 (`NO_WRAP`) of `IV (12 bytes) + ciphertext + tag`. The GCM tag is 128 bits.
- **`encrypt(plain)`**: if the value already starts with `enc:`, leaves it as-is (does not double-encrypt). If it fails,
  returns an empty string, and `updateSettings` turns it into a visible error ("The phone could not encrypt the key").
- **`decrypt(stored)`**: if it does not start with `enc:`, returns the value as-is (migration of legacy plaintext
  values). If it fails, returns an empty string.
- **`isUnreadable(stored)`**: distinguishes "no token" from "an encrypted token that can no longer be read" (the key was
  lost, e.g., after restoring the phone or changing the lock screen). On save, an unreadable token is not overwritten
  with empty unless the user enters a new one (ADR-14).

`OfflineChatCipher` (`data/OfflineChatCipher.kt`) applies AES-GCM to bytes for the offline copy. The key comes from
an injected provider (in production, the Keystore). The IV is chosen by the cipher itself: a randomized Keystore
key rejects a caller-supplied IV.

#### 7.4 Local queue (outbox): `QueueStore`

`QueueStore` (`data/QueueStore.kt`) stores messages the user wrote that have not been sent yet.

- **Where:** SharedPreferences `loro_queue`, key `queue` (JSON of `StoredPrompt`). Unsent attachments
  are **copied** to `filesDir/queue/<promptId>-<index>`, because permission to read a picked file expires with the
  process. On save, files no longer referenced are deleted.
- **What is saved per message:** `prompt`, `conversationId`, `engine`, `nodeId`, `workdir`, `wasVoice`, `id`,
  and attachments (`uri` of the copy, `filename`, `isImage`, `serverId`).
- **How it returns:** `load()` returns messages with `held = true`: **they are not sent automatically**. The user decides
  (or the server queue receives them held with `hold`, see §10.3).
- **Where it is written:** `MainViewModel.init` observes `queuedPrompts` and saves it on `Dispatchers.IO` whenever it
  changes.

`QueuedPrompt` (in `ChatModels.kt`) also has `paused` (pause of a specific message) and `held` (held after
restart). `nodeId` prevents sending a message from one server to another when switching nodes.

#### 7.5 Offline conversation copy: `OfflineChatStore`

For offline reading, the latest conversations are stored encrypted (UX-8):

- **Where:** `filesDir/offline_chat/<hash(nodeId)>/<hash(conversationId)>.bin`. Names are hashes, not IDs.
- **How many:** `OFFLINE_MAX_CONVERSATIONS = 20` per node; the oldest are deleted (`prune`).
- **What:** only the last messages (`OFFLINE_MAX_MESSAGES`), and each step's output is trimmed
  (`OFFLINE_MAX_OUTPUT_CHARS`).
- **How:** `OfflineChatCodec` serializes; `OfflineChatCipher` encrypts; writes go to a `.tmp` file and are then renamed
  (atomic write).
- **When used:** when the connection drops, `onConnectionChanged(false)` calls `showLastChatFromCopy()`, and the
  screen shows the copy flagged as such (`offlineCopyShown`). When switching/deleting a node, `deleteNode` removes its
  folder.

`OfflineChatStore.of(context)` returns a shared instance (`synchronized`).

#### 7.6 Server models

The `@Serializable` models are the mapping of JSON responses. They are read with `ignoreUnknownKeys = true` and
`coerceInputValues = true`, so a new server field does not break the app, and a `null` where the model
has a default value takes that default.

Two rules for models:

1. Optional fields are `String?` or have a default value; a missing field is not an error.
2. JSON names are mapped with `@SerialName("snake_case")` when the server uses underscores
   (`conversation_id`, `step_index`, `tool_name`).

---

### 8. Networking (`network/`) and connection

Eight files (≈1,900 lines excluding `LoroApiClient`) and the ViewModel. `LoroApiClient` has **2,193 lines** and
about **246 functions** `fun`/`suspend fun`: it is the largest file in the client and is best read by
sections (`// --- Knowledge ---`, `// --- Terminal ---`, etc.).

#### 8.1 File table

| File (lines) | Purpose | Key classes |
|---|---|---|
| `LoroApiClient.kt` (2,193) | all HTTP, SSE, and WebSocket communication with the server | `LoroApiClient`, `PrincipalChangedException`, `OrchestrationWorkingException` |
| `LoroHeaders.kt` (21) | custom headers: response language and error code | `LANG_HEADER = "X-Loro-Lang"`, `ERROR_HEADER = "X-Loro-Error"`, `withLoroLanguage()`, `loroErrorCode()` |
| `CarNetwork.kt` (126) | car network (wireless Android Auto): DNS and connections over the internet-capable network | `CarNetwork`, `isPublicAddress` |
| `NetworkMonitor.kt` (107) | watches the default network and emits "network restored" | `NetworkMonitor`, `shouldEmitOnCapabilitiesChanged` |
| `RequestActivity.kt` (27) | counts in-flight requests for the loading bar; excludes background ones | `RequestActivity`, `isQuietRequest` |
| `ServerFeatures.kt` (27) | which features the connected server supports (utility object; see the code) | `ServerFeatures` |
| `UrlSafety.kt` (131) | validation of addresses, certificate fingerprints, and headers | `isValidCertPin`, `isWellFormedNodeUrl`, `checkNodeFields`, `previewCertificateTrusted` |
| `ContentUriBody.kt` (36) | request body to upload a file arriving as a phone `content://` URI (by name and class) | `ContentUriBody` |

#### 8.2 OkHttp client

`LoroApiClient` creates a base `OkHttpClient` with these parameters:

| Parameter | Value | Why |
|---|---|---|
| `connectTimeout` | 15 s | |
| `readTimeout` | 120 s | slow requests and streams raise it on their own |
| `writeTimeout` | 30 s | |
| `pingInterval` | 20 s | a "half-open" socket (Wi-Fi to cellular, sleeping Mac) fails instead of hanging |
| `retryOnConnectionFailure` | `true` | |
| `dispatcher.maxRequests` / `maxRequestsPerHost` | 24 / 12 | |
| DNS | `CarNetwork.dns` | §8.6 |
| `SocketFactory` | `CarNetwork.socketFactory` | routes over the internet-capable network when needed |

**Interceptors, in order:**

1. `CleartextGuard(CarNetwork::vpnActive)` as both application and network interceptor: blocks cleartext HTTP except on
   a local network or with an active VPN (§8.4).
2. Language: `withLoroLanguage()` adds `X-Loro-Lang` so the server replies and instructs agents
   in the phone's language.
3. Tracking: `activity.track(path)` feeds the loading bar (`RequestActivity`). Background routes
   (`isQuietRequest`) are excluded so the bar does not stay stuck on.

Calls use `executeCancellable()`: cancelling the coroutine also cancels the HTTP call. Without this, a
blocking `execute()` would keep receiving events from an abandoned stream.

**Errors.** An invalid response throws `IOException` with `HTTP <code>: <body truncated to 600 chars>`
(`MAX_ERROR_BODY`, ADR-21). The server sets an error code in `X-Loro-Error`; `loroErrorCode()` reads it (the legacy
`X-VoxNode-Error` header is accepted for compatibility). Logic compares codes, never text (project
rule).

**Download limits:** `MAX_DOWNLOAD_BYTES = 256 MB` for what the user opens or exports; `MAX_TTS_BYTES = 8 MB`
for a voice phrase (a phrase of a few seconds does not weigh more).

#### 8.3 TLS: self-signed certificates and pinned fingerprint

The server can serve HTTPS with a **self-signed** certificate (chapter 01, §5). The app does not trust the
system chain in that case: it pins the fingerprint.

- **Fingerprint:** node `certSha256` = SHA-256 of the leaf certificate (DER) in lowercase hex, 64 characters
  (`isValidCertPin`). It is stored in `ServerNode.certSha256` and comes from the pairing QR (§9).
- **`configureTlsPinning(sha256)`:** if the fingerprint is empty, it uses the base client (system trust). If
  properly formatted, it creates a client with a custom `X509TrustManager` that:
  1. checks that the certificate has not expired (`checkValidity`), with message "The server certificate has
     expired. Create a new one and pair again";
  2. compares the fingerprint to the pinned one; if it does not match, "The server certificate has changed. Pair
     the device again".
  In addition, the `HostnameVerifier` checks the session certificate's fingerprint again.
- **Malformed fingerprint:** it does not fall back to "trust the system". It creates a `TrustManager` that **always rejects**
  (`configureTlsPinning` with invalid format). This is an explicit security decision.
- **Pairing:** `pairWithCode` uses its own client (`buildPinnedClient(cleanPin)`), **never** the active node's
  client (ADR-07), because the active node's fingerprint belongs to a different server.
- **Certificate changes:** if the server regenerates its certificate, the app stops connecting with the
  "pair again" message. The code has no automatic renewal: it only offers re-pairing.

`previewCertificateTrusted` (in `UrlSafety.kt`) decides whether a certificate preview is trusted; its exact use is in the pairing flow (see the code).

#### 8.4 HTTP, required HTTPS, and local network

- `network_security_config.xml` allows cleartext traffic in the base configuration. Its comment explains why:
  a domain config cannot express IP ranges (LAN, Tailscale), so the rule lives
  in code (`isCleartextAllowed` / `isPlainHttpBlocked` in `network/UrlSafety.kt`).
- The actual OkHttp filter is `CleartextGuard`: HTTP is accepted only if the address is on a local network or a VPN is active
  (Tailscale). Outside of that, HTTP is blocked. The code, preview, and Mermaid WebViews load local content
  without networking.
- `isHttpsBlocked(settings)`: if `require_https` is enabled, any `http://` is blocked; otherwise, HTTP is blocked
  outside the local network or VPN. In both cases the ViewModel shows a message ("HTTPS is required:
  use https:// or disable it in Settings") and **does not retry** in a loop.

#### 8.5 Chat WebSocket (`/ws/chat`)

`connectWebSocket(baseUrl, token, onEvent, onConnectionChanged)`:

- The URL is built with `buildWsUrl` (`http` → `ws`, `https` → `wss`). Auth goes in the
  `Authorization: Bearer <token>` header. A malformed URL does not throw: it is reported as "Invalid address or
  key" (a bad saved key must not crash the app at startup).
- **Socket generation** (`socketGeneration`, ADR-11): each socket has a number. Callbacks from an old
  socket are ignored, so a late close does not drop the new socket.
- **Messages:** each text frame is decoded as `WsEvent`. An unrecognized message is logged in
  diagnostics and discarded; an error in the handler is **not** swallowed (only deserialization errors are
  caught).
- **Sending:** `sendChat(prompt, model, mode, effort, workdir, conversationId, imageIds, engine, voiceMode,
  clientMessageId)` sends `{"type":"chat", …}`. `clientMessageId` prevents the server from running the same
  submission twice (CONV-03). `voiceMode` asks for brief replies for voice (VOZ-06).
- **Cancellation:** `sendCancel(conversationId, workdir)` sends `{"type":"cancel", …}`.
- **Heartbeat:** `sendPing()` sends `{"type":"ping"}`; the server responds `{"type":"pong"}`. `lastSocketMessageAtMs`
  is used to decide whether the socket is still alive (§8.7).
- **Permissions:** a permission decision does not go over the socket, it goes to `POST /chat/permission` (with
  `request_id`, `approved`, `explanation`). If the server responds `ok: false`, nobody is waiting for that decision anymore and it
  warns "The permission request is no longer pending".

**Other sockets:**

- `connectTerminal` opens `ws(s)://<host>/ws/terminal` for the interactive terminal.
- Orchestrations and turns followed after reattaching use **SSE** (`text/event-stream`), not WebSocket:
  `streamOrchestration` (`/orchestrations/stream`), `streamCurrentRun` (`/runs/current/events?after_seq=0`),
  reattaching to an orchestration (`/orchestrations/{id}/events?after_seq=N`), and `streamRelay`. The
  `after_seq` cursor is the last received event number: on reconnect, the server replays only what was missed.

#### 8.6 Network: DNS, `CarNetwork`, and the car

`CarNetwork` (`network/CarNetwork.kt`) exists for one specific case: **wireless Android Auto**. The phone
joins a car Wi-Fi that has no internet; resolving the server hostname may fail even though mobile data
works.

- **Custom DNS (`dns`):** a name that only resolves on a local network is **not** looked up over mobile data or from
  cache (ADR-09: the answer could belong to anyone). For everything else, if the active network fails to resolve, it tries
  the network that does have internet and, if that also fails, uses the last good addresses saved in `loro_dns`.
- **Connections (`socketFactory`):** public addresses go out over the internet-capable network when the active one lacks
  internet (`detour()`), unless the active network is a VPN.
- **Security:** TLS still verifies the certificate, so a stale address cannot impersonate the
  server.
- **`isPublicAddress`:** "reachable from anywhere" = not loopback, not link-local, not LAN, and not
  Tailscale (100.64.0.0/10).

#### 8.7 `NetworkMonitor` and `ConnectionController`: reconnection

**`NetworkMonitor`** registers `registerDefaultNetworkCallback` (only the default Internet network, ignoring
links without internet). It emits a `networkRestored` event when the network returns, changes, or a VPN
appears. `shouldEmitOnCapabilitiesChanged` decides when to emit: this function is tested
(`NetworkMonitorTest`).

**`ConnectionController`** (`ui/ConnectionController.kt`) manages reconnection. Its constants are:

| Constant | Value | Role |
|---|---|---|
| `BRIEF_DISCONNECT_MS` | 3 s | a shorter drop shows nothing |
| `AWAY_RELOAD_MS` | 10 s | after being away this long, the open orchestration is reloaded |
| `SOCKET_PROBE_TIMEOUT_MS` | 2.5 s | on return, a `ping` without a reply in this time = dead socket |
| Backoff | `1,500 ms × 2^min(attempt, 4)`, max 15 s, with ±20% jitter | AVI-11: not all phones retry at once |

Drop states (`ConnectionDrop`): `None` (connected or never was), `Brief` (dropped less than 3 s ago, no
visible notice), and `Long` (notice with a "Retry" button). `retry()` reconnects immediately and resets backoff.

**Sequence on returning to the foreground** (`setAppForeground(true)`):

```mermaid
flowchart TD
    A[App returns to foreground] --> B{connected or turn running?}
    B -- no --> C[reconnectAndLoadContext]
    B -- yes --> D[probeSocket: ping]
    D --> E{pong arrives in 2.5 s?}
    E -- no --> C
    E -- yes --> F[refreshContext]
    C --> G{GET /status: deviceScope}
    G -- readonly --> H[enterReadOnly: HTTP read-only]
    G -- other --> I[openLiveConnection: WebSocket]
    I --> J{onConnectionChanged}
    J -- connected --> K[refreshContext · resumeAfterReconnect · flushOutbox · tryFlushNextQueuedPrompt]
    J -- dropped --> L[showLastChatFromCopy · scheduleReconnect except 401]
```

**Read-only device.** If `GET /status` says `deviceScope == "readonly"`, the app does not open a socket: it enters
`enterReadOnly`, which loads context over HTTP and refreshes it every `READ_ONLY_REFRESH_MS` while in the
foreground. A device paired this way can view, not send (`readOnlyDevice`).

**401 error.** If the socket fails with 401 it does not retry (the token is no longer valid); it shows "Invalid token".

#### 8.8 Response watchdog without a socket

If the socket drops during a turn, the watchdog from §6 queries `GET /status`. If the turn is still running on the
server, it reattaches and reconnects. That way, a network drop mid-response does not leave the bubble stuck on
"Thinking…" forever.

---

### 9. Pairing and QR (`qr/`)

Three files: `qr/QrPairingParser.kt` (61 lines), `qr/ScannedNode.kt` (36 lines), and the scanners in
`src/play` and `src/foss`.

**QR format.** `parseQrPairing(raw)` accepts two forms:

- JSON with the fields `name`, `url`, `token`, `code`, and `cert_sha256`.
- A `loro://…` link (and `voxnode://…` for compatibility with servers from before the rename,
  `PAIRING_SCHEMES`).

Result: a `ServerNode` with `primaryUrl`, `apiToken` (if the QR includes a token), `certSha256` (the pinned fingerprint), and
`name`. If the QR carries a one-time `code` instead of a token, the app exchanges it with `POST /pair` (§8.3) and saves the
token returned by the server.

**`ScannedNode.kt`:** `mergeScannedNode` looks for a saved node with the same address (case-insensitive).
If found, it updates name, token, and fingerprint, but **does not erase a fingerprint missing from the QR** (so a QR cannot silently
disable pinning; ADR-06). `confirmationFor` prepares what the user is asked to confirm: whether it is new, whether it uses a fingerprint, and whether
the fingerprint changed (ADR-05).

**Scanners.** `QrScannerBridge.launch(context, onResult)` exists in both flavors with the same signature. In `play`
it uses `GmsBarcodeScanning` (Google's scanner, no camera permission of its own); in `foss`, `FossQrScannerActivity`
uses CameraX and ZXing. Both call `parseQrPairing`. `SettingsAndStatusScreen` has two scan entry points
(`QrScannerBridge.launch` at lines 315 and 887).

**New and read-only devices.** A newly paired device shows up in the `NewDeviceAlert` notice,
where it can be confirmed or revoked from `MainViewModelDevices`. A device with read-only scope does not open a socket
or send messages (§8.7).

**Tests:** `QrPairingLinkTest`, `ScannedNodeTest` (in `app/src/test/…/qr`).

---
### 10. Server synchronization

This section describes how the phone and the server stay in sync: turn events, shared queue,
run tracking, and the copy of what the user sees.

#### 10.1 WebSocket events

`handleWsEvent(ev: WsEvent)` (`ui/MainViewModelEvents.kt`) dispatches on `ev.type`. These are the types handled by
the app (the exact line numbers are in the file):

| `type` | Effect in the app |
|---|---|
| `accepted` | the server accepted the submission; it is no longer awaiting confirmation. If it arrives as `duplicate`, the app resumes following the turn that is already running |
| `init` | initial turn state (active conversation, and whatever the server reports about the model and workdir) |
| `status` | step in progress or finished (`step_state`, `step_index`, `tool_name`, `label`, `detail`) |
| `retrying` | the engine is waiting to retry (rate limit or overload, UX-5); shows a retry hint that clears when the reply arrives |
| `checklist` | agent plan (list of steps) |
| `question` | the agent asks a question; shows the card with answers |
| `permission_request` / `permission_resolved` | pending permission and its resolution (also in notifications) |
| `progress_voice` | short text progress hint; displayed and, depending on the voice setting, spoken |
| `subagent` | subagent launched or finished (`SubagentBadge`) |
| `artifact` | file produced in the project (gallery) |
| `delta` | chunk of reply text; feeds streaming speech (`SpeechStreamBuffer`) |
| `done` | end of turn. If the turn could not write and the event indicates so, the app offers to continue in a copy (`offerAfterReadOnly`) |
| `cancelled` | turn cancelled |
| `error` | failure; translated with `readableError` and shown with what to do |
| `queue` | **full snapshot** of the server queue (`items`, `paused`) |
| `activity` | **full snapshot** of recent activity (`items`) |

Two design details:

- `queue` and `activity` replace the entire state rather than merging into it. The server queue is the source of truth
  for the shared queue (§10.3).

#### 10.2 Reconstructing an in-progress turn

Opening a conversation with a turn already running fetches `GET /status` with `active_run`, containing the steps
(`step_state`, global `step_index`, and the output of each step). After a socket drop, `resumeAfterReconnect`
(`MainViewModelConversations.kt:461`) resumes the running turn.

If the app was in the background with a turn running, `TaskMonitorService` watches the server (§13) and shows
progress in the notification. On return, state is taken from `/status`.

#### 10.3 Shared queue (local outbox and server queue)

There are **two queues** with similar names. It is worth not confusing them:

| Queue | Where it lives | Who drains it | When |
|---|---|---|---|
| **Local queue** (`queuedPrompts`, `QueueStore`) | phone, persisted | `flushOutbox()` uploads it to the server | when connected |
| **Server queue** (`serverQueue`, `queue` event) | server | the server itself | when the engine is idle |

`flushOutbox` (`MainViewModelQueue.kt:183`) walks the local queue: for each message, it uploads its images
(`uploadImages`) and calls `POST /queue` with the message and its attachments. If the submission succeeds, it removes the message from
the local queue. If it fails, it **stops** and retries on the next connection. An orchestrator message waits until it has
its orchestration (`conversationId`) before uploading (C-105).

A message with `held = true` (recovered after a restart) is uploaded with `hold` and the server does not run it until the
user releases it (`PATCH /queue/{id}` with `paused` on the server queue, or `POST /queue/resume` to resume the paused queue).

Actions on the server queue (`queueAction`) use these routes: `PATCH /queue/{id}` with `{"paused": …}` or
`{"prompt": …}` (pause or edit a message), `DELETE /queue/{id}` (remove one), `POST /queue/resume` (resume the
paused queue), and `DELETE /queue` (clear it). `sendServerQueuedNow(itemId, stop)` sends a queued message immediately and, if
needed, stops the running turn (with confirmation if it is an orchestration).

`isServerItemInActiveChat(item)` decides whether a queued message belongs to the open conversation, so it can be shown
in the bar (`QueuedPromptsBar`) or only in the general queue.

#### 10.4 Following a run

Four cases, with their mechanism:

1. **Own turn in this app:** the `/ws/chat` WebSocket (§8.5).
2. **App turn after a restart or on another screen:** `GET /runs/current/events?after_seq=0` over SSE
   (`streamCurrentRun`) or `GET /status`.
3. **Orchestration:** `POST /orchestrations/stream` with the turn body opens the live SSE. Reattaching uses
   `GET /orchestrations/{id}/events?after_seq=N`. `OrchestratorReattach.kt` decides when to reattach (`reattachStep`,
   `reattachDelayMs`, `reopenOnReconnect`) with tests in `OrchestratorReattachTest`.
4. **Relay to another engine:** SSE from `streamRelay`, with its progress in `RelaySheetState`.

The `seq` cursor (`after_seq`) is what keeps reconnecting from duplicating or losing events. `StreamSeen` stores the
last processed number.

#### 10.5 Orchestration and team events

`OrchestratorEvents.kt` turns orchestrator events into **text lines** for the bubble
(`OrchestratorEventLines`), not into steps. `OrchestratorEventRows.kt` renders them as rows. `OrchestratorStatus.kt`
says who is working (`TaskTone`, `taskStatusLook`). `SubagentTeam.kt` and `SubagentsCard.kt` handle the subagent
team.

The report states the app already handles are `done_with_problems` (`OrchestratorStatus.kt`, `OrchestrationLiveLayout.kt`)
and the live orchestration ones (`done`, `failed`, `stopped`). **The `done_with_patch_pending` state (C-94 A, announced on
the team board) does not appear in `app/` yet**: if the server emits it, the app will show it with the generic
handling. Pending until C-94 reaches the app.

---

### 11. Screens and components by function

This section groups the 87 files in `ui/components/` and the 90 in `ui/` by function. Each table lists **every
file** in the group. Function names that help locate the entry point appear in the
"Entry" column.

#### 11.1 Chat: messages, bubbles, and composer

Files in `ui/`:

| File (lines) | Purpose | Entry |
|---|---|---|
| `ChatMessageList.kt` (560) | message list, in-chat search, follow-the-end | `ChatMessageList`, `ChatMessageSearch`, `FollowChatEnd` |
| `ChatMessageRow.kt` (318) | a message row with its steps, attachments, permission, and actions | `ChatMessageRow`, `TaskStatusChip`, `splitQuote` |
| `ChatMessageActions.kt` (73) | actions on a message (copy, quote, read aloud) | `ChatMessageActions` |
| `ChatPlaceholder.kt` (19) | what occupies the chat area (skeleton, welcome, list) | `ChatContent`, `chatContent` |
| `ChatComposerBar.kt` (389) | composer card: text box, "+", model and mode, dictation, send/stop/Live | `ChatComposerBar`, `ModelModePill`, `ComposerVoiceButtons` |
| `ChatComposerInput.kt` (200) | the text box with its dictation handling | `ChatComposerInput`, `ChatDictationWave` |
| `UserMessageBubble.kt` (146) | user bubble with images, text, and actions | `UserMessageBubble` |
| `AssistantTextBody.kt` (45) | reply text, with the "stopped" notice | `AssistantTextBody` |
| `AssistantMessageParts.kt` (229) | bubble parts: avatar, plan, subagents, stop notice | `AssistantAvatar`, `ChecklistCard`, `StoppedNotice`, `ArtifactChips` |
| `AssistantActionsRow.kt` (153) | row below a reply: time, listen, copy, regenerate, tokens | `AssistantActionsRow` |
| `AssistantFollowUps.kt` (44) | what follows a reply: edited files, suggested replies, plan | `AssistantFollowUps` |
| `AgentStepsBlock.kt` (428) | the step "pill" for a turn and the expandable list | `AgentStepsBlock`, `AgentStepRow`, `StepDetailPanel` |
| `StepEntry.kt` (48) | a step list entry: one step or a parallel tool group | `StepEntry`, `groupParallelSteps` |
| `StepsSummary.kt` (35) | what the steps did (UX-2), in pill order | `StepsSummary`, `stepBreakdown` |
| `ParallelStepsGroup.kt` (110) | group of tools that ran at the same time | `ParallelStepsGroup`, `parallelTitle` |
| `MessageExtras.kt` (468) | message attachments and images, interrupted-run card, thumbnails | `UriThumbnail`, `RemoteThumbnail`, `FullScreenImageDialog` |
| `MessageCards.kt` (294) | cards inside a reply: Git change proposal, permission, downloadable files | `SandboxDraftCard`, `PermissionCard`, `DownloadableFilesList` |
| `MessageTime.kt` (86) | message and step timestamps; the voice "aurora" | `MessageTimeLabel`, `formatElapsed`, `AuroraFollowingVoice` |
| `ConversationMeters.kt` (159) | tokens, context meter and its dialogs; links between relayed conversations | `TokenBar`, `TokenDetailDialog`, `TaskLinksBar` |
| `EditedFilesCard.kt` (220) | which files a turn changed and the card listing them | `EditedFilesCard`, `extractEditedPaths`, `turnStat` |
| `BatchSummaryLine.kt` (56) | the summary line for an orchestrator batch (C-51) | `batchLine` |
| `ErrorText.kt` (36) | translates a technical error into what happened and what to do | `readableError` |
| `RunningTurn.kt` (25) | whether a message already on screen is the running turn (to avoid duplicating it) | `isSamePrompt`, `messagesBeforeRunningTurn` |
| `FoldIcon.kt` (12) | fold and unfold icon | `foldIcon` |
| `ImageFiles.kt` (13) | which paths are images the viewer can draw | `isImagePath`, `imageSampleSize` |
| `ListIdentity.kt` (21) | stable identity for a list row | `ListIdentity` |
| `LiveFoldRules.kt` (34) | fold rules for the "Worktree" view (same as web) | `liveFoldDefault`, `liveNewestFirst` |
| `RememberedState.kt` (218) | remembered state (folds, widths) with a preferences or in-memory store | `RememberedStore`, `PrefsRememberedStore`, `RememberedChoices` |

**Gotcha in this group** (see §18): the composer does not show context memory; it goes in the reply footer (`ConversationMeters`).

#### 11.2 Bars, notices, and queues above the composer

| File (lines) | Purpose | Entry |
|---|---|---|
| `MainBottomBar.kt` (169) | everything below the chat: queue, attachments, suggestions, notices, status bars, and composer | `MainBottomBar` |
| `ComposerNotices.kt` (190) | notices above the composer: proposals, owner notices, long conversation, task hint | `ProposalHintBar`, `OwnerNoticeBar`, `CompactHintBar`, `TaskHintBar`, `BackgroundRunBar` |
| `RunStatusBar.kt` (537) | bar above the input when the agent is waiting for something: questions, permissions, and diff viewers | `QuestionCard`, `ReplyToBar`, `QuoteBar` |
| `QueuedPromptsBar.kt` (146) | waiting messages, with pause, edit, send now, and remove | `QueuedPromptsBar` |
| `QueuedMessageEditor.kt` (165) | editor for a waiting message (text and attachments) | `QueuedMessageEditor` |
| `PendingAttachmentsRow.kt` (145) | thumbnails and chips for what is about to be attached | `PendingAttachmentsRow` |
| `AttachmentSheet.kt` (258) | "+" sheet with attachment sources (camera, gallery, file, project folder) | `AttachmentSheet` |
| `SlashMentionMenu.kt` (165) | suggestions for slash commands, saved prompts, and `@file` | `SlashMentionMenu` |
| `SuggestedReplies.kt` (55) | suggested reply chips (if enabled in settings) | `SuggestedReplyChips`, `suggestedReplies` |
| `PlanBar.kt` (96) | agent plan bar (done and pending steps) | `PlanBar`, `planPending` |
| `QuestionAnswers.kt` (33) | how answers to multiple questions are combined | `combinedAnswers`, `questionReplyText` |
| `QuotaNotice.kt` (41) | quota-exhausted notice text (C-59) | `quotaNoticeText`, `endedOutOfQuota` |
| `QuotaBarEntry.kt` (145) | an orchestrator participant with its quota | `quotaBarEntries` |
| `QuotaFormatting.kt` (83) | the quota that counts for the active model and its window | `countedQuotaOf`, `quotaColor` |
| `ConversationBucket.kt` (21) | conversation list groups (CAP-1) | `conversationBucket` |
| `PermissionQueue.kt` (40) | queue of permission requests, to show them one by one (the class has no documentation of its own; see the code) | `PermissionQueue` |

#### 11.3 Header, menus, and navigation

| File (lines) | Purpose | Entry |
|---|---|---|
| `MainScreen.kt` (219) | main screen and `MainScreenBody`; a message's "more" menu | `MainScreen`, `MessageMoreMenu` |
| `MainChatLayout.kt` (157) | the chat with its drawer: top bar, message area, bottom bar, and notices | `MainChatLayout` |
| `MainChatArea.kt` (184) | message area: skeleton, welcome, or list with search and scroll-to-bottom button | `MainChatArea` |
| `MainTopBar.kt` (250) | chat top bar: menu, connection chip, project tools, audio, and actions | `MainTopBar`, `TopBarConnectionChip` |
| `MainTopStrip.kt` (110) | strip of floating notices over the chat | `MainTopStrip` |
| `MainDrawer.kt` (93) | conversation drawer | `MainDrawer` |
| `components/NavigationDrawerContent.kt` (1 196) | drawer content: engines, projects, and conversations grouped by status; each engine's mark | `NavigationDrawerContent`, `engineMark` |
| `MainScreenEffects.kt` (162) | Compose effects for the screen (initial load, connection notices, list) | `MainScreenEffects`, `rememberChatList`, `ConnectionSnackbars` |
| `MainScreenOverlays.kt` (1 005) | sheets, dialogs, and full-screen layers of the main screen | `MainScreenOverlays`, `MainExitConfirmation` |
| `MainScreenUi.kt` (76) | transient state of chat controls, each property with its own read scope | `MainScreenUi` |
| `MainBack.kt` (22) | what the "back" gesture closes when no sheet or layer is on top | `mainBackTarget`, `MainBackTarget` |
| `MainLiveOverlay.kt` (81) | the Live voice screen over the chat | `MainLiveOverlay` |
| `WelcomeState.kt` (290) | empty conversation: welcome, quick actions, and the composer quota outline | `EmptyWelcomeState`, `QuickActionChip`, `quotaOutline` |
| `LoroSnackbar.kt` (97) | the app's own snackbar with the parrot and optional action | `LoroSnackbar`, `loroClipboard` |
| `NewDeviceAlert.kt` (69) | notice of a newly paired device | `NewDeviceAlert` |
| `FreshShare.kt` (11, at the package root) | is this a "freshly shared" submission? | `isFreshShare` |

#### 11.4 Orchestrator

| File (lines) | Purpose | Entry |
|---|---|---|
| `OrchestratorController.kt` (684) | follow an orchestration in the chat: events, messages, plans, relays, principal | `OrchestratorController` |
| `OrchestratorEvents.kt` (135) | orchestrator events as bubble lines | `OrchestratorEventLines`, `ReportFacts` |
| `OrchestratorEventRows.kt` (215) | event rows and their detail | `OrchestratorEventRows` |
| `OrchestratorQueued.kt` (28) | follow an orchestrator message that was in the server queue | `followQueuedOrchestration` |
| `OrchestratorReattach.kt` (254) | when and how to reattach an orchestration (SSE and `after_seq`) | `ReattachStep`, `reattachStep`, `StreamSeen` |
| `OrchestratorStatus.kt` (109) | who is working in the orchestration (A1) | `OrchestratorStatus`, `TaskTone`, `taskStatusLook` |
| `OrchestratorSimpleSetup.kt` (74) | the simple orchestrator setup wizard | `OrchestratorSimpleSetup` |
| `OrchestrationLiveController.kt` (282) | the "Live" view of an orchestration and the team card above the chat (CAP-12) | `OrchestrationLiveController`, `liveBadgeCount` |
| `OrchestrationLiveGraph.kt` (98) | task lane graph: rows, lines, and columns | `liveGraphRows`, `LiveGraphRow` |
| `OrchestrationLiveLayout.kt` (361) | task states, their color, and their words | `liveState`, `LiveStateInfo`, `liveTaskStateWords` |
| `OrchestrationVersionsController.kt` (56) | orchestration versions: preview and apply | `OrchestrationVersionsController` |
| `OrchestratorConfigController.kt` (191) | orchestrator settings: profiles, context, and suggestions | `OrchestratorConfigController` |
| `OrchestratorBarSection.kt` (34) | orchestrator strip above the composer: team, context, and versions | `OrchestratorBarSection` |
| `ConversationTeamController.kt` (100) | a conversation's team | `ConversationTeamController` |
| `components/OrchestratorBar.kt` (468) | orchestrator bar: who is working, how full the principal is, batches | `OrchestratorBar`, `BatchesButton` |
| `components/OrchestratorScreen.kt` (543) | orchestrator settings (simple screen, CAP-29) | `OrchestratorConfigScreen`, `ProfileChips` |
| `components/OrchestratorSimpleSections.kt` (349) | parts of simple settings: templates, "How it works", "Advanced" | `TemplateChoices`, `HowItWorksSection`, `EffortChoices` |
| `components/OrchestrationLiveScreen.kt` (959) | full-screen live orchestration view | `OrchestrationLiveScreen`, `LiveSelection` |
| `components/OrchestrationLiveCards.kt` (464) | live view cards: pane, header, section, and body | `LiveCardPane`, `LiveSection` |
| `components/OrchestrationPlanCard.kt` (138) | plan awaiting response: approve, change, or cancel | `PlanCardHost`, `PlanAction` |
| `components/OrchestrationVersions.kt` (304) | versions cards: who, what is applied, and what is discarded | `VersionsCardHost`, `versionsStatusText` |
| `components/OrchestrationCostViews.kt` (104) | cost and quota of an orchestration | `LiveCostBlock`, `quotaText` |
| `components/TeamTalkViews.kt` (129) | answer to a team question and decisions | `TeamAnswerDialog`, `LiveDecisionItem` |
| `components/BatchCards.kt` (102) | the "Batches" sheet: one card per batch | `BatchCards`, `OutcomeBar` |
| `ui/SubagentsCard.kt` (188) | a turn's subagents card | `SubagentsCard`, `subagentsTitle` |
| `ui/SubagentsChip.kt` (91) | subagents chip and sheet | `SubagentsChip`, `SubagentsSheet` |
| `ui/SubagentTeam.kt` (81) | merging subagents arriving in events | `subagentFromEvent`, `mergeSubagents` |
| `components/PullRequestCard.kt` (117) | branch pull request with its checks and buttons to create and merge (CAP-16) | `PullRequestCard` |
| `components/ModelAgentSheet.kt` (632) | pick model and agent for the orchestrator or a chat; groups variants of the same model | `ModelAgentSheet`, `groupBaseModels` |
| `ui/MainViewModelOrchestrator.kt` (42) | what the rest of the chat asks the orchestrator | `isOrchestrating` |

**Orchestrator state in the ViewModel.** `OrchestratorUiState` (in `MainViewModel.kt`) holds the open
orchestration: `currentId`, `messages`, `activity`, `running`, `permission`, `advice` (fitness suggestions). The
orchestrator is one more engine in the selector chip; its bubbles and steps are those of the chat. Specific orchestrator
events are lines, not steps (CAP-11).

#### 11.5 Diffs, files, and Git

| File (lines) | Purpose | Entry |
|---|---|---|
| `ProjectFilesController.kt` (224) (ui) | open diffs and re-reading them during a turn | `ProjectFilesController` |
| `components/DiffViewerSheet.kt` (870) | diff viewer: changed files, review comments (COD-01), and sending them to the agent | `DiffViewerSheet`, `ChangedFileList`, `StatText` |
| `components/UnifiedDiffView.kt` (466) | a unified diff drawn row by row, with intraline | `UnifiedDiffView`, `gitPath` |
| `components/GitHunkDiff.kt` (84) | diff with "stage", "unstage", or "discard" per hunk | `GitHunkDiff`, `ConfirmGitDialog` |
| `components/GitWorkspacePanel.kt` (496) | Git panel: status, history, branches, and actions | `GitWorkspacePanel`, `GitSection` |
| `components/GitSyncSection.kt` (119) | remote, stashed changes, and worktrees (COD-09, COD-10) | `GitSyncSection` |
| `components/RepositoryPanel.kt` (918) | repository panel: branch lanes and commits, with their lane colors | `RepositoryPanel`, `laneColor` |
| `components/FolderGroup.kt` (17) | folder of changed files, with its lines (CAP-14) | `FolderGroup`, `folderGroups` |
| `components/CheckpointsDialog.kt` (95) | turns that changed the project with "revert to before this turn" | `CheckpointsDialog` |
| `components/ArtifactsPanel.kt` (161) | project artifacts gallery (CAP-23) | `ArtifactsPanel` |
| `components/PreviewAddress.kt` (53) | address for a local web preview | `PreviewAddress`, `address`, `title` |
| `components/WebPreviewScreen.kt` (371) | preview of a project web app at screen sizes | `WebPreviewScreen`, `initialTabs` |
| `components/PathText.kt` (59) | file path: segments and start-ellipsis | `StartEllipsisText`, `StatusText`, `looksLikePath` |
| `components/NewProjectFolderDialog.kt` (53) | folder name for a new project, with Git initialized unless disabled | `NewProjectFolderDialog` |

#### 11.6 Editor, workspace, and terminal

| File (lines) | Purpose | Entry |
|---|---|---|
| `components/WorkspaceScreen.kt` (1 034) | workspace: file tree, tabs, search, and editing | `WorkspaceScreen`, `WorkspaceTab`, `WorkspaceFilesState`, `SearchScope` |
| `components/WorkspaceUploads.kt` (45) | files uploaded to the project from the phone | `PendingUpload`, `uploadFolder` |
| `components/CodeEditorView.kt` (209) | code editor (WebView with the editor shared with web) | `CodeEditorView`, `CodeEditorController`, `StaticPreview` |
| `components/CodeFileViewerDialog.kt` (238) | full-screen code file viewer, with two-finger zoom | `CodeFileViewerDialog`, `pinchZoomWithoutStealingScroll` |
| `components/CodeHighlighter.kt` (476) | highlights code for the chat viewer (no WebView) | `CodeHighlighter`, `CodeKind`, `CodeToken` |
| `components/EditorExtras.kt` (110) | editor toggles (`EditorOptions`) | `EditorOptionsDialog`, `keepsDraft` |
| `components/ImageEditorScreen.kt` (244) | crop and draw on a draft image | `ImageEditorScreen`, `loadBitmap` |
| `components/ImageMarks.kt` (87) | marks on an image (point, area, tool) | `Mark`, `Point`, `Area`, `MarkTool` |
| `components/ImageReviewScreen.kt` (154) | review images before attaching them | `ImageReviewScreen` |
| `components/ZoomableImage.kt` (119) | image with zoom and pan clamped to the edge | `ZoomableImage`, `clampPan` |
| `components/TerminalScreen.kt` (212) | full-screen terminal | `TerminalScreen` |
| `components/TerminalWorkspacePanel.kt` (656) | terminal panel: tabs, profiles, commands, and "file:line" opening the editor | `TerminalWorkspacePanel`, `TerminalTab` |
| `components/TerminalControls.kt` (135) | key bar (Ctrl, Esc, arrows) and terminal search | `TerminalToolbar`, `TerminalKeys`, `TerminalSearchBar` |
| `components/TerminalText.kt` (135) | terminal colors and links | `TerminalTheme`, `terminalTheme`, `terminalLinks` |
| `components/MermaidDiagramCard.kt` (423) | Mermaid diagram in a WebView with its bridge | `MermaidDiagramCard`, `buildMermaidHtml`, `MermaidJsBridge` |
| `components/RichBlockHost.kt` (250) | rich blocks in a reply (`loro-actions`) and their host | `RichBlockHost`, `RichBlockView` |
| `components/RichBlocks.kt` (155) | `loro-chart` and `loro-actions` blocks (CAP-22): model and JSON parsing | `ChartSpec`, `RichActionKind` |
| `components/MarkdownText.kt` (510) | chat Markdown: paragraphs, lists, tables, and code | `MarkdownText`, `parseTableRow` |
| `components/LiveLongText.kt` (97) | long text in Live with "show more" | `LiveLongText` |

#### 11.7 Knowledge, memory, and skills

| File (lines) | Purpose | Entry |
|---|---|---|
| `KnowledgeController.kt` (335) (ui) | which project uses memory and how each answer is saved | `knowledgeProjectFor`, `knowledgeAnswerFate` |
| `components/KnowledgeScreen.kt` (579) | knowledge screen: memories, proposals, skills, and discover | `KnowledgeScreen`, `MemoryBudgetNotice` |
| `components/SkillDiscovery.kt` (284) | discover skills and MCP in the catalog; install | `SkillDiscoveryTab`, `SkillCard` |
| `components/McpInstaller.kt` (315) | MCP server installer (C-100) | `McpInstaller`, `McpDiscoveryTab` |
| `components/McpScreen.kt` (130) | MCP tools and project commands (lint, tests, build, deploy) | `McpScreen` |
| `components/PromptTemplateDialog.kt` (87) | prompt templates with automatic variables | `PromptTemplateDialog`, `fillTemplate` |
| `components/PromptsSheet.kt` (373) | saved prompts: list, edit, and use | `PromptsSheet`, `PromptEditorDialog` |
| `components/RelaySheet.kt` (248) | hand off the task to another engine (relay) | `RelaySheet`, `RelayForm` |
| `components/ScheduledTasksScreen.kt` (285) | scheduled tasks: create, edit, enable, and run | `ScheduledTasksScreen`, `scheduleText` |
| `components/NotesActions.kt` (94) | notes, summary, and title of a conversation | `NotesActions`, `ConversationNotesDialog` |
| `ui/MainViewModelKnowledge.kt` (243) | quotas, hints, and interrupted runs | `dismissQuotaOffer`, `resumeAfterQuota` |

#### 11.8 Settings, status, metrics, and maintenance

| File (lines) | Purpose | Entry |
|---|---|---|
| `components/ClientSettingsPages.kt` (905) | client settings: two-column tile overview (`DashboardTile`), pages, switches | `ClientSettingsPage`, `SettingsSection` |
| `components/SettingsAndStatusScreen.kt` (1 229) | pages with their own screen (Updates, MCP, Storage), servers, and logs | `SettingsAndStatusScreen`, `NodeEditorDialog`, `SwitchRow` |
| `components/SettingsHit.kt` (54) | Settings search: which page each result opens (UX-14) | `searchSettings`, `SettingsHit` |
| `components/UpdatesScreen.kt` (185) | updates: the app, the server, and engine CLIs | `UpdatesScreen` |
| `components/MaintenanceScreen.kt` (143) | server storage and diagnostics | `MaintenanceScreen`, `sizeText` |
| `components/MetricsScreen.kt` (260) | statistics: relays, quota rejections, delegations, and proposals (counts only) | `MetricsScreen` |
| `components/ServerNodeIcon.kt` (92) | node icons (Server, laptop, cloud…) | `ServerNodeIcon`, `serverIconVector` |
| `components/NotConnectingSheet.kt` (46) | what to check when the server is unreachable, with a summary to ask for help | `NotConnectingSheet` |
| `components/StatusMark.kt` (80) | status mark (from most attention needed to least) | `StatusMark`, `engineState`, `SquaresLoader` |
| `components/HelpBox.kt` (52) | collapsible step-by-step help; commands can be copied to run on the server | `HelpBox` |
| `components/NotificationPrimer.kt` (46) | before requesting notification permission, explain what notifications are and show one (UX-18) | `NotificationPrimer` |
| `components/VoiceSettings.kt` (382) | voice settings: reading voice, speed, pitch, silence, and server voices | `VoiceSettingsPage`, `VoiceCard` |
| `components/SpeechOnMac.kt` (112) | neural voices downloaded on the server, shared across settings rows | `SpeechModelsState`, `SpeechModelRow` |
| `components/Recency.kt` (141) | list ordering (recent, name…) and its last-used label | `SortMode`, `sortedBy`, `lastUseLabel`, `SortPrefs` |
| `ui/MainSettingsPage.kt` (137) | the Settings page with its subpages opened from the overview | `MainSettingsPage` |

#### 11.9 Live and on-screen voice

| File (lines) | Purpose | Entry |
|---|---|---|
| `components/LiveVoiceOverlay.kt` (606) | Live screen: phase, transcript, pause, and countdown send | `LiveVoiceOverlay`, `LivePhase`, `PauseStepper` |
| `components/LiveFolds.kt` (153) | Live folds (remembered) | `LiveFolds`, `rememberLiveFolds`, `LiveFoldHeader` |
| `components/LiveTaskTools.kt` (202) | task clock in Live and the stop button | `LiveTaskTools`, `rememberLiveClock`, `LiveStopIcon` |
| `components/TeamTalkViews.kt` (129) | answer to a team question | `TeamAnswerDialog` |
| `ui/LiveFoldRules.kt` (34) | fold rules (same as web) | `liveFoldDefault` |
| `ui/MainViewModelVoice.kt` (295) | dictation, Live mode, pauses, and sending from voice | `toggleDictation`, `startLiveMode` |
| `ui/ParrotState.kt` (112) | parrot states (poses) according to the turn | `ParrotState`, `parrotLoops`, `parrotMoves` |

#### 11.10 Icons, branding, and visual utilities

| File (lines) | Purpose | Entry |
|---|---|---|
| `components/ColorParrot.kt` (572) | the color parrot: layers and marks (`ParrotShape`, `ParrotPart`) | `ParrotLayer`, `MarkPart` |
| `components/ParrotPaths.kt` (47) | SVG parrot paths converted to `Path` | `ParrotPaths` |
| `components/LoroLoadingBar.kt` (59) | app loading bar; hidden for short waits | `LoroLoadingBar` |
| `components/Skeletons.kt` (93) | loading skeletons | `ListSkeleton`, `ChatSkeleton` |
| `components/GeminiAuroraBackground.kt` (171) | aurora background | `GeminiAuroraBackground` |
| `components/SwipeAway.kt` (46) | notice that can be swiped away | `Modifier.swipeAway` |
| `components/FullScreenLayer.kt` (87) | full-screen layer owned by the activity (not `Dialog`) | `FullScreenHost`, `FullScreenLayer` |
| `components/LoroSheets.kt` (713) | Loro sheets: `LoroBottomSheet` and the chat actions sheet | `LoroBottomSheet`, `ChatActionsSheet` |
| `components/LoroComponents.kt` (659) | custom controls: buttons, fields, switches, sliders, segmented controls, checkboxes | `LoroTextButton`, `LoroTextField`, `LoroSwitch`, `LoroSlider`, `LoroSegmented`, `LoroCheckbox` |
| `components/LoroIcons.kt` (45) | Loro icons (those not from Material) | — |

**Custom controls.** Loro's controls live in `LoroComponents.kt` (§3.3 and §14). `LoroSegmented` does not split the
pill across two lines: if the options do not fit, each becomes a standalone pill (project rule).

#### 11.11 Notifications and on-screen notices

See §13 for the service, channels, and permission actions. On screen:
`ComposerNotices.kt`, `NotificationPrimer.kt`, `LoroSnackbar.kt`, and `MainTopStrip.kt` (notice chips).

---

### 12. Voice (`voice/`)

Fourteen files (≈2 200 lines). Voice has three parts: **dictation** (user audio is turned into
text), **playback** (agent text is spoken), and **interruption** (the user speaks while the agent is speaking and
it stops). **Live mode** combines them into a conversation.

#### 12.1 File table

| File (lines) | Purpose | Key classes |
|---|---|---|
| `VoiceManager.kt` (178) | single facade for the UI: dictation, playback, interruption, and voice settings | `VoiceManager` |
| `VoiceDictation.kt` (415) | dictation: system recognizer or WAV recording sent to the server; stops at end of utterance | `VoiceDictation`, `TRANSCRIBE_TIMEOUT_MS` |
| `DictationSession.kt` (82) | a dictation session: grace period to start, silence that closes the phrase, and unfinished sentences | `DictationSession`, `START_GRACE_MS`, `unfinishedExtraMs` |
| `MacRecording.kt` (129) | microphone recording in chunks to detect end of speech (`SpeechEndDetector`); keeps a bit of silence | `SpeechEndDetector` |
| `SpeechPlayback.kt` (391) | reading aloud: system `TextToSpeech` or `MediaPlayer` with server audio; sentence queue | `SpeechPlayback`, `LocalVoiceOption` |
| `SpeechStreamBuffer.kt` (136) | splits the streaming reply into sentences to read them as they arrive | `SpeechStreamBuffer` |
| `SpeechText.kt` (79) | strips what should not be read (internal Loro blocks, proposals, file tags) | `withoutInternalBlocks`, `proposalStart` |
| `SpeechAudioFocus.kt` (65) | requests and releases audio focus (other apps quiet down while Loro speaks) | `SpeechAudioFocus` |
| `BargeInDetector.kt` (37) | detects user speech over playing audio (interruption) | `BargeInDetector` |
| `VoiceBargeInMonitor.kt` (182) | watches the mic during playback to interrupt; disabled on outputs that feed back echo | `VoiceBargeInMonitor`, `isEchoingOutput`, `interruptionNeedsCare` |
| `VoiceCommand.kt` (94) | spoken commands handled by the app without an agent turn (repeat, skip, navigate) | `VoiceCommand`, `parseVoiceCommand`, `spokenLocalSummary` |
| `PermissionVoice.kt` (50) | what a spoken reply means for a pending permission | `VoiceDecision`, `voicePermissionDecision` |
| `VoiceDictionary.kt` (26) | corrections for words the recognizer commonly misses | `VoiceDictionary` |
| `VoiceTimeline.kt` (34) | timestamps across the voice pipeline (latency diagnostics) | `VoiceTimeline` |

#### 12.2 Flows

**Dictation.** User taps the mic → `VoiceManager.startDictation` → `VoiceDictation` opens
`SpeechRecognizer` (if the system provides it) or records WAV and sends it to `POST /speech/transcribe`
(`api.transcribe`, `audio/wav`, with `TRANSCRIBE_TIMEOUT_MS`). The result arrives at `applyDictationResult`. If the
auto-send setting is enabled, the text is sent after the countdown (`MAX_SEND_COUNTDOWN_SECONDS = 3`).

**Playback.** `speakNext` and `speakOneShot` queue sentences in `SpeechPlayback`. There are two engines:

- System `TextToSpeech` (the local voice chosen in Settings, `localVoiceName`; if the language is missing, a
  Castilian Spanish voice is preferred).
- Server neural voice (`useNeuralVoice`): `api.fetchTtsAudioBytes` downloads the audio (max 8 MB per sentence)
  and `MediaPlayer` plays it; the next sentence is prefetched.

Each stop increments a counter: anything started before the stop is discarded and not played late (ADR-04).

**Interruption.** While playback is active, `startBargeInMonitor` listens to the mic. If it detects speech, it stops
playback. However, if the audio output feeds sound back to the mic (Bluetooth, car, external speaker), the app does not
interrupt, because it would hear itself (`isEchoingOutput`).

**Live.** `startLiveMode` enables continuous conversation: dictation with configurable silence (`speech_silence_seconds`,
default 1 s with the value `DEFAULT_SPEECH_SILENCE_SECONDS = 1.5 f`, range 1–8 s), countdown send,
reply playback, and mic resumption (`resumeLiveListeningIfIdle`). `handsFreeLive` keeps the
mic when returning to the app; `keepScreenOnLive` keeps the screen on.

**Voice permission.** `voicePermissionDecision` accepts only explicit words to approve or deny; a bare "sí"
does not approve (see `TranslationTest`). `answerExecutorPermission` and `respondPermission` send the decision via
`POST /chat/permission`.

#### 12.3 Voice gotchas

- Silence in Settings is stored as a `Float` in DataStore, clamped to 1–8 s (`coerceIn`). `VoiceDictation` starts at
  4 s (`speechSilenceSeconds = 4.0f`), but the Settings value replaces it once applied; the Settings default is
  1.5 s.
- Live replies are brief: the client requests `voice_mode` on send (VOZ-06); it must not be removed.
- Text with internal blocks (`[[LORO:…]]`, memory proposals, `[[SEND_FILE:…]]` tags) is not spoken: `SpeechText` filters it out.

---

### 13. Notifications, foreground service, and shortcuts (`util/`)

Ten files (≈900 lines).

#### 13.1 File table

| File (lines) | Purpose | Key classes |
|---|---|---|
| `TaskMonitorService.kt` (304) | foreground service that follows a task while the app is backgrounded and notifies on completion, permissions, and quotas | `TaskMonitorService` |
| `NotificationHelper.kt` (161) | channels and alerts for finished tasks and pending decisions; dismisses seen alerts | `NotificationHelper`, `isSeen` |
| `PermissionActionReceiver.kt` (68) | "Allow" and "Deny" buttons on the permission notification | `PermissionActionReceiver` |
| `LiveTileService.kt` (39) | "Talk" Quick Settings tile | `LiveTileService` |
| `LiveShortcuts.kt` (34) | app shortcuts into Live (see the code) | `LiveShortcuts` |
| `StepUp.kt` (47) | biometric or lock-screen confirmation for risky actions (optional) | `StepUp` |
| `LocalDiagnostics.kt` (27) | local app diagnostics log | `LocalDiagnostics` |
| `CatchingNonCancellation.kt` (20) | `runCatching` that does not swallow coroutine cancellation | `catchingNonCancellation` |
| `SharedUriGuard.kt` (13) | only shared URIs of allowed types are accepted | `isSharedUriAllowed`, `allowedShared` |
| `ThumbnailCache.kt` (27) | thumbnail cache with sample size | `ThumbnailCache`, `sampleSizeFor` |

#### 13.2 Monitoring service (`TaskMonitorService`)

- **When it starts:** `setAppForeground(false)` calls `TaskMonitorService.start(...)` if `isStreaming` is
  true. It passes the URL, token, fingerprint, node, turn, and notification options.
- **What it does:** every 3 s it polls `GET /status` (`api.fetchStatus`) and updates an ongoing notification
  (`ONGOING_ID = 2001`). With `POST_PROMOTED_NOTIFICATIONS` it can promote to a "Live Update" on Android 16
  (`android.requestPromotedOngoing`); the owner can disable the pill.
- **When it stops:** when returning to the foreground (`stop`), when the turn finishes, or on limits:
  `MAX_WATCH_MS = 2 h`, and `MAX_FAILED_CHECKS = 40` (about two minutes without reaching the server).
- **Service type:** `dataSync`, declared in the manifest (`foregroundServiceType="dataSync"`). Android 14+
  requires the type; without it, `startForeground` fails.
- **Notifications by state:** `pendingNotice(pendingKind, status)` decides which notification is shown: pending permission, question,
  or finished. `isPermissionWait` distinguishes waiting for permission.

**Gotcha:** `TaskMonitorService.start` is called when the app moves to the background (`setAppForeground(false)`), and
Android 12 and later restrict starting a foreground service from the background. If the system rejects it,
the task is not tracked while the app is away. **Pending verification on device** (no instrumented test covers this).

#### 13.3 Channels and notifications (`NotificationHelper`)

| Channel | Identifier | Purpose |
|---|---|---|
| Tasks | `loro_tasks` ("Loro tasks") | finished-task alert (`TASK_NOTICE_ID = 3002`) and ongoing status |
| Decisions | `loro_decisions` ("Decision requests") | pending permissions and questions (`DECISION_NOTICE_ID = 3001`) |

The tasks channel keeps its legacy identifier so users who already configured alerts do not lose their
settings. `ensureChannel` creates the channels.

`notifyTaskFinished` notifies when a task finishes, unless the conversation is on screen (`isSeen`). Opening
a conversation calls `dismissSeen` to clear its alerts.

**Permission actions.** A permission notification has two buttons: `ACTION_ALLOW` and `ACTION_DENY`
(`dev.sergiomoral.loro.PERMISSION_ALLOW` / `…_DENY`). `PermissionActionReceiver` reads `request_id` and `node_id` from the
intent, looks up the node, and calls `postPermissionDecision`. If the node no longer exists, it does nothing.

#### 13.4 Tile and shortcuts

- `LiveTileService` (`TileService`): Quick Settings tile. Tapping it opens Live on the last project, after
  unlocking the phone (IDEA-09).
- `LiveShortcuts`: app shortcuts to Live; the `StartLive` manifest alias opens `MainActivity` into Live.

#### 13.5 Security step (`StepUp`)

`StepUp.attach(activity)` is called in `MainActivity.onCreate`. `StepUp.ask(reason, onConfirmed)` opens a
`BiometricPrompt` with `BIOMETRIC_WEAK` or `DEVICE_CREDENTIAL` (fingerprint, face, or screen lock). `MainViewModel` uses it
before risky actions if `confirmRisky` is enabled in client settings. **It is
off by default** (S3, see `ClientSettingsPages.kt:573`).

---

### 14. Themes, icons, and the animated parrot

#### 14.1 Themes (`ui/theme/Theme.kt`, 829 lines)

A single file containing:

- **Tokens** `Gemini*` (surface, text, outline, accent blue, error colors). `LoroPalette` groups
  a palette's tokens; `DarkLoroPalette` and `LightLoroPalette` are the default palette.
- **Palettes** (`LoroColorThemes`, 10 light/dark palettes): Loro, Dracula, One Dark, Nord, Tokyo Night, Catppuccin,
  Gruvbox, Solarized, Terminal Retro, and Monokai Pro. `paletteId` selects one; if missing, it falls back to the first.
- **Fonts** (`LoroFontThemes`, 10 families bundled in `res/font/`, 15 files): `LoroSans` and `LoroMono`.
  **Never** `FontFamily.Monospace` or `SansSerif`: the app uses its own fonts.
- **Presets** (`LoroStylePresets`, 6): combine palette, font, and shape.
- **App icons** (`LoroBrandIcons`, 10 options; `"auto"` follows the palette).
- **Other colors:** `LiveOrbIdleColors` (the idle Live orb) and `BranchLaneColors` (branch lanes).
- **`LoroParrotGlyph`**, `LoroParrotBrandIcon`, and `LoroLiveParrotIcon`: the parrot as an `ImageVector` (§14.3).

The tests `PaletteContrastTest` (minimum text contrast over surfaces) and `ThemeCatalogTest` (catalog
consistency) guard the palette.

#### 14.2 Theme preferences

`theme_mode` (`dark` | `light`, default `dark`), `theme_palette` (`loro` default), `theme_font`
(`loro` default), `theme_icon` (`auto`). `MainViewModel.setThemeMode` and `toggleLightDarkTheme` switch the mode.
Settings are per-device (DataStore).

#### 14.3 The parrot

The chat avatar uses the color parrot from `branding/loro-cabeza.svg`. It is drawn by `ColorParrot.kt` on Android
and `COLOR_PARROT` in `brand.js` on the web. `ParrotPaths.kt` uses the single-ink silhouette of `LoroParrotGlyph`
(`Theme.kt`), whose paths are shared with the monochrome web icon and the Mac menu bar icon.
`ParrotState.kt` defines the poses based on the turn state (`ParrotState`, `parrotLoops`, `parrotMoves`),
using the same `data-state` scheme as the web (C-73).

`ServerNodeIcon.kt` has the node icons. `LoroIcons.kt` has the custom icons.
Material icons are used as `Icons.Rounded.*` and `Icons.AutoMirrored.Rounded.*`, from 16 to 22 dp.

#### 14.4 Animation

`LoroLoadingBar` shows the loading bar only if the wait exceeds a threshold (a short wait does not flicker).
`GeminiAuroraBackground` is the aurora background (`components/GeminiAuroraBackground.kt`). `MessageTime.kt` has the
"aurora" that follows voice (`AuroraFollowingVoice`).

---

### 15. Internationalization

#### 15.1 How it works

- **Code language:** English. **UI language:** Spanish by default, English if the user chooses it. Both
  languages are committed together (project rule).
- **Catalog:** `app/src/main/resources/loro_es.txt`, 2 201 lines, with **2 186 entries** `English=>Spanish`.
  Entries with `~` are patterns with placeholders (`{}` is filled in). It is read once at startup
  (`ui/i18n/Dictionary.kt`, `getResourceAsStream("/loro_es.txt")`).
- **`AppLanguage`** (`ui/i18n/AppLanguage.kt`): `choose(valor)` with `system`, which uses Spanish if the phone language is
  `es` and English otherwise. `SharedLanguage.kt` links it with the language shared by server clients.
  Where the choice is stored exactly: **pending verification**.
- **`tr(text)`** (`AppLanguage.kt:33`): returns the translation if the language is Spanish; the text as-is if
  English or if there is no entry. Uses a 2 000-entry LRU cache for patterns.
- **`Text`** (`ui/i18n/Text.kt`): the Material `Text` wrapper that translates. Screens import it; outside Compose
  `tr()` is used.
- **Exception:** user-owned names (project names, file names) are drawn with Material's `Text`
  so they are not translated.

#### 15.2 Language tests

| Test | What it verifies |
|---|---|
| `CoverageTest.fixedScreenTextsAreTranslated` | every fixed screen text has its translation (fails if one is missing) |
| `CoverageTest.screensWriteNoSpanishLiterals` | screens do not write Spanish literals (they must go through `tr`) |
| `TranslationTest` | Spanish is the default language; `tr("Cancel")` returns «Cancelar»; there are over 800 entries; voice commands work in both languages; a bare "sí" does not approve a permission |

#### 15.3 What stays in Spanish on purpose

As on the server and web: brand texts and voice commands (`VoiceCommand`, `PermissionVoice`), translation tables in
`voice/`, and saved identifiers. Logic **never** compares visible phrases: it compares
codes (`X-Loro-Error`, `pendingKind`, `error_kind`).

---

### 16. Unit tests

There are only unit tests, in `app/src/test/java/dev/sergiomoral/loro/`. **115** `.kt` files, JUnit 4, and
resources in `app/src/test/resources/` (`conversation_team.json`, `orchestration_live.json`,
`orchestration_live_runs.json`). There is no `src/androidTest`.

| Test package | Files | What they cover |
|---|---:|---|
| `data/` | 9 | client preferences, engines, queue, offline copy, orchestrator settings, PR, shared language, agent questions, files sent by the principal |
| `network/` | 10 | headers, cancellable client, cleartext HTTP check (`CleartextGuard`), car network, WebSocket reconnect race, download to disk, `ServerFeatures`, `NetworkMonitor`, `RequestActivity`, safe URLs (`UrlSafety`) |
| `qr/` | 2 | pairing links and scanned nodes |
| `ui/` | 54 | chat state, queue and pause, reconnect, orchestrator commands (chains, events, reattach, simple setup, costs, versions), diffs, translation, voice, permissions, steps, bars, quotas, notices |
| `ui/components/` | 21 | file and Git paths, code blocks and contrast, viewer zoom, parrot colors, conversation and folder groups, Mermaid diagrams, orchestrator plans and versions, quotas, questions, list ordering, and settings index |
| `ui/i18n/` | 2 | coverage and translations |
| `ui/theme/` | 2 | palette contrast, theme catalog |
| `util/` | 5 | `catchingNonCancellation`, local diagnostics, `SharedUriGuard`, task notices, thumbnail cache |
| `voice/` | 10 | barge-in, dictation, output echo, internal blocks, recording, voice permissions, speech detail, speech text, commands, dictionary |

**Where the highest-value tests live:** `ui/MainScreenUiSavedTest` (screen state), `ui/QueuePauseTest` and
`ui/PermissionQueueTest` (queue and permissions), `ui/OrchestratorReattachTest` (orchestration reattach),
`network/CleartextGuardTest` (cleartext HTTP), `network/UrlSafetyTest` (fingerprints and URLs), and
`network/WebSocketRaceTest` (socket race).

#### 16.1 Test file inventory

All `.kt` files in `app/src/test` by package (name without extension; each test function is in its file):

| Package (under `dev.sergiomoral.loro`) | Files (no.) | Names |
|---|---:|---|
| `data` | 9 | `AskUserQuestionTest`, `ClientPreferencesTest`, `EngineNamesTest`, `OfflineChatStoreTest`, `OrchestratorSettingsTest`, `PrincipalSentFilesTest`, `PullRequestMergeTest`, `QueueStoreTest`, `SharedLanguageTest` |
| `network` | 10 | `CancellableCallTest`, `CarNetworkTest`, `CleartextGuardTest`, `DownloadToDiskTest`, `LoroHeadersTest`, `NetworkMonitorTest`, `RequestActivityTest`, `ServerFeaturesTest`, `UrlSafetyTest`, `WebSocketRaceTest` |
| `qr` | 2 | `QrPairingLinkTest`, `ScannedNodeTest` |
| `ui` | 54 | `BatchSummaryLineTest`, `ChatPlaceholderTest`, `ChatScrollEndCountTest`, `ConnectionControllerTest`, `DraftStoreTest`, `EditedFilesExtractionTest`, `ErrorTextTest`, `FreshShareTest`, `ImageFilesTest`, `ImageMarksTest`, `IntralineDiffTest`, `KnowledgeProjectTest`, `ListIdentityTest`, `LoroSenderTest`, `MainBackTest`, `MainScreenUiSavedTest`, `OrchestrationCostTest`, `OrchestrationLiveTest`, `OrchestrationRunsTest`, `OrchestratorChainsTest`, `OrchestratorEventsTest`, `OrchestratorReattachTest`, `OrchestratorSimpleSetupTest`, `OrchestratorStatusTest`, `OwnerNoticeTest`, `ParrotStateTest`, `PathTextTest`, `PermissionQueueTest`, `PermissionReplayTest`, `PlanBarTest`, `PreviewAddressTest`, `PromptTemplateTest`, `QueuePauseTest`, `QuotaNoticeTest`, `RememberedStateTest`, `RetryStatusTest`, `ReviewFixesTest`, `RunningTurnTest`, `SendNowOrchestrationTest`, `SentFilesTest`, `SplitQuoteTest`, `StepEntryTest`, `StepTimeTest`, `StepsSummaryTest`, `SubagentTeamTest`, `SuggestedRepliesTest`, `TeamTalkTest`, `TerminalTextTest`, `ToolbarAudioStateTest`, `TrPatternTest`, `TranslatedTextImportTest`, `TurnChangesStatTest`, `UploadFolderTest`, `ZoomableImageTest` |
| `ui.components` | 21 | `CodeBlockContrastTest`, `CodeHighlighterTest`, `CodeViewerZoomTest`, `ColorParrotTest`, `ConversationBucketsTest`, `FileLinkTest`, `FolderGroupsTest`, `GitPathTest`, `MermaidDiagramTest`, `MisleadingLinkTest`, `ModelAgentSheetGroupTest`, `OrchestrationPlanCardTest`, `OrchestrationVersionsTest`, `OrchestratorQuotaBarsTest`, `PreviewNavigationTest`, `QuestionAnswersTest`, `QuotaScopeTest`, `RecencyTest`, `ReviewMessageTest`, `RichBlocksTest`, `SettingsIndexTest` |
| `ui.i18n` | 2 | `CoverageTest`, `TranslationTest` |
| `ui.theme` | 2 | `PaletteContrastTest`, `ThemeCatalogTest` |
| `util` | 5 | `CatchingNonCancellationTest`, `LocalDiagnosticsTest`, `SharedUriGuardTest`, `TaskNoticeTest`, `ThumbnailCacheTest` |
| `voice` | 10 | `BargeInDetectorTest`, `DictationSessionTest`, `EchoingOutputTest`, `InternalBlocksTest`, `MacRecordingTest`, `PermissionVoiceTest`, `SpeechDetailTest`, `SpeechTextTest`, `VoiceCommandsTest`, `VoiceDictionaryTest` |

Total: 115 test `.kt` files.


**How to run them:** `./gradlew --console=plain -q testPlayDebugUnitTest` (what `loro-check.sh test` runs). These are
JVM tests (JUnit 4); the repository has no instrumented tests. Visual UI is checked manually on
the emulator or phone.

---

### 17. Signing and distribution

- **Release signing:** the repository **does not define** `signingConfigs` and contains neither a keystore nor `keystore.properties`
  (verified with `grep` across `app/build.gradle.kts`, `build.gradle.kts`, and `settings.gradle.kts`). The release APK
  signing workflow happens outside the repository. **Pending verification:** where the keystore lives
  and who manages it.
- **Debug build:** `assemblePlayDebug` is signed with the default Android debug key.
- **`release`:** `isMinifyEnabled = false` and `proguardFiles(getDefaultProguardFile(…), "proguard-rules.pro")`.
  **`app/proguard-rules.pro` does not exist.** While minification is off, the file is unused, but
  any attempt to enable it will fail or lack rules. Risk logged in §19.
- **Version:** `versionCode` and `versionName` hardcoded in `app/build.gradle.kts`. The `foss` flavor appends `-foss` to the name.
- **Updates:** `UpdatesScreen` shows the version of the app, the server, and the engine CLIs; the `REQUEST_INSTALL_PACKAGES` permission is declared. Pending verification of the full download and install flow (`UpdatesScreen`
  and the update server have not been read in detail).
- **Owner distribution:** the `playDebug` APK is delivered manually to the owner's phone.

---

### 18. Known gotchas
Each gotcha is listed with its symptom and fix. Those coming from the code have references.
1. **Two nested scrolls.** A `LazyColumn` inside `verticalScroll` has no height and breaks layout. A
   `verticalScroll` inside `LoroBottomSheet` (which already scrolls) crashes the app when opening the sheet. Constrain height
   (`heightIn(max = …)`) or remove the extra scroll.
2. **Full-screen dialogs.** `Dialog` draws under the navigation bar on Android 15. Use
   `FullScreenLayer` / `FullScreenHost` (a layer inside the activity).
3. **`detectTransformGestures` over a scroll.** It consumes all single-finger drags. Use an
   `awaitEachGesture` that consumes only with two fingers (`pinchZoomWithoutStealingScroll`).
4. **Material controls.** Build fails due to `checkVoxControls`. Use `LoroComponents.kt`.
5. **Crash on rotation.** Rotation stops and restarts the activity; it must not reconnect or replay the last event (ADV-13).
   Orientation is applied in real time from `MainActivity` (`allowRotation`).
6. **Processes tied to the connection.** A turn must not die because the phone locks: the server keeps running the turn and
   `TaskMonitorService` watches it; reattaching recovers it (`/status`).
7. **Orchestrator message too early.** An orchestrator message waits until it has its orchestration
   (`conversationId`) before uploading to the server queue (C-105).
8. **Unreadable encrypted token.** If the Keystore loses the key, `isUnreadable` distinguishes "no token" from "lost
   token". When saving Settings, an unreadable token is not silently cleared (ADR-14).
9. **Pinned fingerprint changes.** If the server regenerates its certificate, the app will not connect until re-paired.
   This is not an app bug: it is the protection.
10. **HTTP outside the local network.** `CleartextGuard` blocks HTTP outside the local network and VPN, even if the
    network config allows it.
11. **Socket that looks alive.** After sleep, a socket can be dead silently. `probeSocket` sends a ping and
    reconnects if no response arrives within 2.5 s.
12. **Socket race.** A late `onClosing` from an old socket must not cut off the new one (ADR-11): each socket
    has its own generation number.
13. **Permission no longer pending.** If the server replies `ok: false` to `POST /chat/permission`, the decision arrived
    late: it warns rather than retrying.
14. **Permission notification with deleted node.** `PermissionActionReceiver` does nothing if the node no longer exists.
15. **Optional camera.** `CAMERA` has `uses-feature required=false`: the app installs on devices without a camera. The `foss` flavor scanner needs the permission; `play` uses Google's scanner.
16. **Sharing from another app.** URIs arriving via `ACTION_SEND` pass through `SharedUriGuard` (`isSharedUriAllowed`) before being attached. The manifest accepts `*/*`, so the filter is what decides.
17. **Offline copy of another node's conversations.** The folder depends on the hash of `nodeId`; deleting a node via
    `deleteNode` deletes its folder.
18. **Server queue vs. local queue.** They are two queues with the same name in the UI. A message can be in the
    local queue (not uploaded yet) or the server queue (held or waiting). Check `queuePaused` and `serverQueuePaused` before
    saying "it wasn't sent".
19. **Language.** A new string without an entry in `loro_es.txt` fails `CoverageTest`. A Spanish literal in a screen
    fails `screensWriteNoSpanishLiterals`.
20. **No `FontFamily.Monospace`.** Use `LoroMono` (design rule).

---

### 19. To verify and risks

**To verify**

- **Release signing:** where the keystore lives and how the release APK is signed (§17). The repository does not
  contain it.
- **Missing `proguard-rules.pro`:** `release` references it and it does not exist. While `isMinifyEnabled` is `false` it does not
  affect the build; if someone enables it, it will fail or lack rules. Low risk, real debt.
- **`done_with_patch_pending` (C-94):** the report state announced on the board does not appear in `app/`. When the
  server emits it, it will need to be treated as "pending" rather than as a failure.
- **`UpdatesScreen` and the update flow:** download, package verification, and installation have not been read in
  detail.
- **`StepUp` and settings:** it has not been checked which actions ask for biometric confirmation besides those at
  `MainViewModel.kt:1571`.
- **`MacRecording.kt`:** the name suggests recording "for the Mac", but the file records on the phone with
  `AudioRecord` and detects end of speech. It is described by what it does, not by its name.
- **`TooManyFunctions` ratio:** `MainViewModel.kt` and other large classes are in the baseline; how many new private
  functions were added since the last baseline has not been measured.
- **`MainUiState`:** has about 140 fields. It has not been reviewed whether any are redundant with controller
  states (risk of two sources of truth).

**Risks**

| Risk | Impact | Current mitigation |
|---|---|---|
| Single 2 193-line file (`LoroApiClient`) with 246 functions | changes hard to review and test | `detekt` and network tests; splitting by domain is recommended |
| `MainViewModel` over 1 800 lines and ~140 state fields | regressions in cross-cutting flows (queue, reconnect, voice) | extensions by topic, state and queue tests |
| Unit tests only, no instrumented tests | a rendering or system permission bug is not caught in CI | manual testing on the emulator |
| CI on Linux; tests depending on real Android do not run there | a macOS- or device-specific failure shows up late | `testPlayDebugUnitTest` in CI on JVM |
| Voice settings with two different defaults (1.5 s silence in Settings; 4 s in `VoiceDictation`) | subtle behavior if the Settings value is not applied | the Settings value is used; review when touching voice |

---

### 20. Checks performed while writing this chapter

This section describes what was done to write the chapter. The results of each check are summarized here.

- **File inventory:** `find app/src -name "*.kt"` and count per folder (115 test files; 54 000 lines of
  `main`; 5 742 of `test`).
- **Top-level declarations:** classes, objects, and functions were extracted from each file with `grep` to
  describe their purpose. Each file's description is based on its header, declarations, and the code read
  at key points (ViewModel, network client, encryption, queue, reconnect, service, voice, i18n).
- **Files read in detail:** `network/LoroApiClient.kt` (configuration, TLS, pairing, WebSocket, and terminal),
  `network/CarNetwork.kt`, `network/NetworkMonitor.kt`, `ui/ConnectionController.kt`, `ui/MainViewModel.kt` (state,
  `init`, `setAppForeground`, `reconnectAndLoadContext`), `ui/MainViewModelQueue.kt` (`sendPrompt`, `flushOutbox`,
  `startStreamWatchdog`), `ui/MainViewModelEvents.kt` (event types), `data/SettingsRepository.kt`,
  `data/TokenCrypto.kt`, `data/QueueStore.kt`, `data/ChatModels.kt` (`QueuedPrompt`, `WsEvent`), `util/TaskMonitorService.kt`,
  `util/NotificationHelper.kt`, `util/PermissionActionReceiver.kt`, `util/StepUp.kt`, `voice/VoiceManager.kt`,
  `voice/SpeechPlayback.kt`, `voice/VoiceDictation.kt`, `qr/QrPairingParser.kt`, `ui/i18n/AppLanguage.kt`,
  `ui/i18n/Dictionary.kt`, `LoroApp.kt`, `MainActivity.kt` (intents, `onCreate`, orientation),
  `app/build.gradle.kts`, `gradle/libs.versions.toml`, `detekt.yml`, `detekt-baseline.xml`, `app/src/main/AndroidManifest.xml`,
  `app/src/foss/AndroidManifest.xml`, `.github/workflows/ci.yml`, `scripts/loro-check.sh`.
- **Specific checks:** `grep` for `signingConfig` and `keystore` (no hits in the gradle files); existence of
  `app/proguard-rules.pro` (does not exist) and `app/src/androidTest` (does not exist); count of `loro_es.txt` entries
  (2 201 lines, 2 186 with `=>`); count of detekt baseline entries (99 `<ID>`).
- **Other checks:** `grep` for `done_with_patch` in `app/` (no hits: only `done_with_problems` appears);
  count of `MainUiState` fields (142 `val` lines between lines 87 and 283); queue routes in `queueAction`
  (`PATCH`/`DELETE /queue/{id}`, `POST /queue/resume`, `DELETE /queue`); `network_security_config.xml` (cleartext
  base config and comment pointing to `UrlSafety.kt`); `qr/ScannedNode.kt` (`mergeScannedNode`, `confirmationFor`).
- **Nothing was compiled or executed.** This chapter changes no code and does not run Gradle.
