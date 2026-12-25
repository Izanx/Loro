# Architecture overview

A short tour for people who want to read or change the code. The complete technical document is [architecture.md](architecture.md) (also in [Spanish](architecture.es.md)); this page is the map.

## The big picture

```mermaid
flowchart LR
    A[Android app<br/>Jetpack Compose] -->|HTTP + WebSocket/SSE<br/>access key or device token| S
    W[Web client<br/>PWA] --> S
    S[Loro server<br/>FastAPI, server/loro_api] --> C[adapters/claude.py<br/>Claude Code]
    S --> X[adapters/codex.py<br/>Codex CLI]
    S --> G[adapters/agy.py<br/>Antigravity]
    S --> O[adapters/opencode.py<br/>OpenCode]
    S --> P[connectors/<br/>your own agents]
    C & X & G & O & P --> R[(Your projects)]
```

Loro is a bridge. It does not run models: it starts the agents' own command-line programs on your computer, with your accounts, and relays what they do. There is no Loro cloud: the phone talks directly to the server.

## Repository map

| Path | What is there |
|---|---|
| `server/loro_api/` | The server (Python 3.11+, FastAPI, Uvicorn). `server.py` builds the app; `routes/` holds the endpoints; `adapters/` one adapter per agent; `orchestrator/` the team logic. |
| `server/loro_api/web/` | The web client: `chat.html` (main), `setup.html` (settings), `welcome.html` (first-run guide), shared scripts and styles in `static/`. No framework build step: plain scripts, Tailwind and daisyUI compiled to one CSS file. |
| `app/` | The Android app (Kotlin, Jetpack Compose): one activity, a `MainViewModel` with a `MainUiState`, `network/LoroApiClient.kt`. Two flavors: `foss` (no Google services) and `play` (it uses the Google Play QR scanner). |
| `server/tests/`, `app/src/test/` | Unit tests (`unittest` for the server, JUnit for Android). |
| `install.sh`, `install.ps1` | The installers; they hand over to `loro setup`. |
| `scripts/` | Packaging, the smoke test, test helpers, icon generation. |
| `docs/` | Guides and this overview. |

## How a turn works

1. A client sends a message to the server with the access key or a device token.
2. The server picks the **adapter** of the chosen engine. Each adapter implements one protocol (`AgentAdapter` in `adapters/base.py`) and turns the agent's output into a common stream of events: `init`, `delta`, `status`, `checklist`, `question`, `subagent`, `artifact`, `permission_request`, `done`, `error`, `cancelled`.
3. The run lives in a `LiveRun` task that is **independent of the connection**. WebSocket and SSE clients only follow it, so closing the app or locking the phone never kills the work. A permission that nobody answers is cancelled after 3 minutes.
4. A client that reconnects asks `/status` and re-attaches to the run that is still going.
5. When the agent needs something from you (a question, a permission), the client shows it and the answer goes back through the adapter. **Activity** gathers everything that waits for you.

## Engines and connectors

The four built-in engines are declared in `engine_manifests.py` and `adapters/registry.py`. Thirteen more come through ACP, from the fixed list in `acp_engines.py`; Loro never installs them. A third-party engine is one Python file in the `connectors` folder of the data directory (`adapters/cli.py` for command-line agents, `adapters/acp.py` for agents that speak [ACP](https://agentclientprotocol.com)); see [connectors](conectores/README.md). Code never hard-codes the list of engines: it asks `engine_manifests.ids()` or the `/engines` endpoint.

## The orchestrator

A principal agent plans and delegates; executors do the work. The pieces:

- **Profile** (`OrchestratorProfile`): who is principal, which executors exist, their aptitudes and capabilities, quota ceilings, rounds, parallelism. Profiles can be proposed by an agent but only become active when the owner accepts them.
- **Delegation:** an instruction with an area, difficulty, scope (paths), a verification command whose real output the executor must paste, and constraints. Scopes that overlap are not run at the same time.
- **Working copies:** each executor works in its own Git worktree on a temporary branch; results are merged back, and what falls outside the delegation's scope is kept as a patch for you to review.
- **Reports and review:** executors report to the principal; if files were written, an optional read-only reviewer gives a verdict before the principal answers you.
- **Team talk:** executors can ask the principal, and both can ask you. Aptitude and capability suggestions come from real results and are decided by you (in Settings or in Activity).

## Bots and trust

Posts are scheduled tasks with a mandate (`team_posts.py`), woken by a time or an event (`team_triggers.py`); each one works in its own copy. The proof book (`proof_book.py`), the task contract (`task_contract.py`) and the loop detective (`loop_watch.py`) check what an agent says against what it ran. Chapter 7 of [architecture.md](architecture.md) has the details.

## Security model in one paragraph

Three kinds of caller: the **owner** (access key, or the web opened from the tray icon), **paired devices** (per-device revocable tokens; full or read-only), and everything else (refused, with rate limiting). Agents run as your user: engine permissions and the team ceiling limit them, and the system limits (`system_limits.py`: `sandbox-exec` on macOS, bubblewrap on Linux; by default for the posts in Bots) hold the folders they write, the secrets they read and, if asked, their network. Paths are checked against the folders you opened and a protected list (credentials, Loro's own data). The remote terminal is off by default. Updates only download a version tag from the configured GitHub repository. Details and limits: [SECURITY.md](../SECURITY.md).

## Data on disk

All state is in one folder (`~/Library/Application Support/Loro`, `~/.config/loro` or `%APPDATA%\Loro`): `config.json`, SQLite databases for activity, orchestrations and tasks, the knowledge store (memories and skills), per-device tokens, logs, and encrypted backups. A lock file makes sure two servers never share one folder.

## Packaging and updates

Two ways to install: the installer (an isolated virtual environment updated with `pip`) and the packaged app (`Loro.app`, `Loro.exe`, `loro-api`, built by PyInstaller in `.github/workflows/release.yml`). The packaged app updates itself by downloading its zip from a GitHub release, checking the SHA-256 sum and swapping the program with a backup it can put back.

## Internationalization

Code, comments, logs and identifiers are in English. Texts the user sees exist in English and Spanish: `static/i18n.js` for the web, `server_es.txt` and `errors_es.txt` for the server, `loro_es.txt` for Android. Tests fail if a text lacks its translation.

## Testing

- Server: `cd server && python -m unittest discover -s tests` (about 2,800 tests; several minutes in one process).
- Android: `./gradlew testPlayDebugUnitTest`.
- First start, end to end: `scripts/smoke_test.py` starts a real server with a fake Claude and holds a conversation. It runs in CI after each installer on macOS, Linux and Windows.
- Windows: `scripts/windows_tests.py` runs the server suite skipping the tests listed in `server/tests/windows_known_failures.txt` (a list that is meant to shrink).
