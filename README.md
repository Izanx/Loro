<div align="center">

<img src="server/loro_api/web/icon-192.png" width="96" alt="Loro" />

# Loro

**Your coding agents, in your pocket. And working as a team.**

Drive Claude Code, Codex CLI, Antigravity and OpenCode from your phone or browser, by voice if you like,
while they run on your own computer, with your projects and your accounts.

**Self-hosted · Uses your own subscriptions, at no extra cost · No Loro cloud, no telemetry**

<p><b>English</b> | <a href="README.es.md">Español</a></p>

[![CI](https://github.com/Izanx/Loro/actions/workflows/ci.yml/badge.svg)](https://github.com/Izanx/Loro/actions/workflows/ci.yml)
![Version](https://img.shields.io/badge/version-0.8.5%20pre--release-orange)
![License: MIT](https://img.shields.io/badge/license-MIT-blue)
![Android](https://img.shields.io/badge/Android-Jetpack%20Compose-3ddc84)
![Web](https://img.shields.io/badge/web-PWA-5a67d8)
![Server](https://img.shields.io/badge/server-Python%20%2F%20FastAPI-009688)

**🦜 [The Future of Loro — AI teams that evolve with you →](../../discussions/8)**

<img src="docs/screenshots/01-hero.png" width="900" alt="The same conversation on desktop and phone" />

> **Version 0.8, pre-release.** Loro is used every day on macOS and has been through a full review, but it is not 1.0 yet: you may still find small layout glitches and rough edges in the interface and in some behaviours, most of all on Windows and Linux (the installers and the tests run on real Windows, macOS and Linux machines in CI, but day-to-day use has been on macOS) and on some screen sizes. If you find one, please [open an issue](../../issues).

[Quick start](#quick-start) · [Features](#what-you-can-do) · [Requirements](#requirements) · [Get the app](#get-the-android-app) · [Security](#your-machine-your-rules) · [Community](#community) · [The future](../../discussions/8)

</div>

## Why Loro

Coding agents are powerful, but they live in a terminal on your desk.

- **Step away and the work stops.** With Loro you ask, review and follow along from anywhere. If your phone drops the connection, the agent keeps going and you reattach.
- **One agent runs out of quota halfway through.** Hand the task to another one, with the goal, your corrections and the real state of the work.
- **Each agent forgets what the others learned.** Memories and skills are shared by all of them, and only saved when you approve.

## What you can do

### Talk to your code

Dictate, have answers read aloud, or use **Live mode** for a hands-free loop with barge-in.

<div align="center"><img src="docs/screenshots/02-live.png" width="270" alt="Live mode listening, hands-free" /></div>

### Follow and review from your phone

<div align="center">
<img src="docs/screenshots/03-working.png" width="240" alt="Agent steps and edited files, live" />
&nbsp;
<img src="docs/screenshots/04-diff.png" width="240" alt="Reviewing a Git diff" />
&nbsp;
<img src="docs/screenshots/05-terminal.png" width="240" alt="Project terminal and quick actions" />
</div>

Live steps and edited files, Git diffs with per-file accept or undo, commits, a file browser, a code viewer with offline Mermaid diagrams, and a terminal with per-project actions.

### Never get stuck on one agent

<div align="center">
<img src="docs/screenshots/06-handoff.png" width="240" alt="Continuing a task with another agent" />
&nbsp;
<img src="docs/screenshots/07-usage.png" width="240" alt="Usage limits of every engine" />
</div>

Four engines behind one interface, their usage limits side by side, and a **handoff** you can read before sending, with secrets redacted.

### Make them work as a team

<img src="docs/screenshots/08-orchestrator.png" width="900" alt="The orchestrator delegating work to several agents" />

The **orchestrator** is one more chat mode: a lead agent splits the work among executors, in series or in parallel on isolated Git worktrees, reviews their reports and falls back to another engine when one hits its quota. Each task can carry the check to run (the executor pastes its real output), every report names the model that actually ran, and an optional **final review** lets a read-only agent from another engine read the change before the answer. An existing orchestration follows your current profile, and asks before moving to a different principal.

In real use so far (5 to 17 December 2026) the orchestrator delegated **160 tasks in 12 days** across 9 orchestrations, with up to 5 running at once, done by Claude Code, Codex and Antigravity. Of the 150 tasks rated, **90 % were marked good** (135), 15 fair and none bad. Loro warned 67 times when two tasks were about to touch the same files.

### Share what they learn

<img src="docs/screenshots/09-knowledge.png" width="900" alt="Shared memories and a pending proposal" />

Project and global **memories** and **skills**, delivered to every engine. Agents propose, you decide. You also choose what is sent to the agent (memories and skills, Loro tools, the naming request, proposals), by default, per orchestrator profile or per conversation.

### Let agents use Loro (MCP)

Loro gives every agent it runs a small MCP server with 24 `loro_*` tools, so the agents are not just chatting: they can use what Loro knows and does.

- **Memory and skills:** search and read what you and the other agents have saved, and *propose* new memories, skills or an orchestrator team. Nothing is saved until you approve it.
- **Teamwork:** the orchestrator's principal agent delegates tasks, reads reports and asks you questions with buttons; the executors ask the principal, leave notes for the team and wait for answers.
- **Your project:** safe Git (status, diff, log, branches, commits), lint/test/build/deploy actions you have defined, other conversations of the project, engine status and quotas, sending you a file on your phone, and short spoken progress updates.

Each turn gets its own short-lived access: it is tied to that engine, conversation and project, kept in a private file (never on a command line) and removed when the turn ends. Plan-mode turns are read-only, and pushing or deploying is only allowed with full permission, outside safe mode. You can switch any tool off for every agent in **Settings → MCP**, and install third-party MCP servers from *Discover* after reading their analysis. The full list is in the [user guide](docs/user-guide.md) (section 5.2) and the design in [`docs/architecture.md`](docs/architecture.md).

### Make it yours

<div align="center"><img src="docs/screenshots/10-themes.png" width="900" alt="Three of the available themes" /></div>

11 color themes, 10 fonts, 6 style presets, saved prompts and `/` commands.

**Also in the box**

- **Scheduled tasks** that run in a copy of the project: what they change waits for your approval.
- **Pull requests and checks** from the Git panel, and **checkpoints** to go back to before a turn.
- **Preview** of the app you are building, and an **artifacts** list for the documents the agents write.
- **Project secrets** that reach only the agent of that project, and **encrypted backups** on a schedule.
- **Notifications** on your phone when a turn ends or an agent needs you, even with the app closed.
- A **remote terminal** (off by default) and project actions for lint, test, build and deploy.

<details>
<summary><b>Slash commands</b></summary>

Loro has local commands that spend no agent turn (such as `/estado`, `/tests`, `/lint`, `/run`) and each engine adds its own. Type `/ayuda` in a chat to see the ones for that engine; the full list is in the user guide (`docs/user-guide.md`).
</details>

## Your machine, your rules

- Self-hosted: the bridge runs on your computer. There is no Loro cloud and no telemetry. Each agent still talks to its own provider, as it does in the terminal, with your own subscription: Loro adds no cost. The features you turn on (for example the Microsoft voices or *Discover*) contact their own services and say so in the settings.
- QR pairing with revocable per-device tokens, including read-only devices.
- Pinned self-signed TLS, rate limiting, protected paths, and a remote terminal that is off by default.

<div align="center"><img src="docs/screenshots/11-pairing.png" width="700" alt="Pairing a phone with a QR code" /></div>

## How it works

```mermaid
flowchart LR
    subgraph Clients
        A[Android app]
        W[Web / PWA]
    end
    subgraph PC[Your computer]
        B[Loro bridge<br/>FastAPI]
        K[(Settings, history,<br/>working copies)]
        T[Team orchestrator<br/>lead + executors]
        B <--> K
        B <--> T
        B --> C[Claude Code]
        B --> X[Codex CLI]
        B --> G[Antigravity]
        B --> O[OpenCode]
        C & X & G & O --> P[(Your projects)]
        C & X & G & O -. MCP tools .-> B
    end
    A & W -->|your network or Tailscale,<br/>key or device token| B
```

Nothing goes through a Loro cloud: the phone talks straight to the bridge, and the agents run with your own accounts. More detail in the [architecture overview](docs/architecture-overview.md).

The interface is available in Spanish and English (and follows the browser by default), but the translation is partial. The server is used daily on macOS; Linux and Windows are supported and checked in CI (installers and tests on real machines), but they have had less everyday use.

## Requirements

- **Python 3.11 or newer** on the computer that will run Loro (the installer checks it).
- **At least one agent CLI**, installed and signed in on that computer, with your own account: [Claude Code](https://docs.anthropic.com/en/docs/claude-code), [Codex CLI](https://github.com/openai/codex), [Antigravity](https://antigravity.google/docs/cli/install) (`agy`, the command line is enough) or [OpenCode](https://opencode.ai). Each one's install command is under [Setting up each engine](#quick-start). Two or more engines are needed to split work between different ones.
- **Light on resources.** On Apple Silicon the welcome page loads in about 0.7 s and the idle server uses about 90 MB of memory; the Mac app is 36 MB to download and 83 MB on disk.
- **Git** is optional but recommended: working copies, diffs and patches need it.

## Quick start

One line on macOS and Linux (it makes an isolated environment, installs Loro, asks three questions with the arrow
keys and starts the server):

```bash
curl -fsSL https://raw.githubusercontent.com/Izanx/Loro/main/install.sh | sh
```

On Windows (PowerShell):

```powershell
irm https://raw.githubusercontent.com/Izanx/Loro/main/install.ps1 | iex
```

On an old Windows PowerShell 5.1 (Windows 10 without recent updates) `irm` may fail with a TLS error: run `[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12` first.

<img src="docs/screenshots/12-installer.png" width="700" alt="The installer in a terminal: checks, three questions with the arrow keys and the welcome link" />

Add `--yes` to skip the questions, `--no-autostart` to not start Loro at login, `--uninstall` to remove it (more in
`sh install.sh --help`). Prefer to let an AI agent do it? Paste this to Claude Code, Codex or OpenCode:

> Install Loro on this computer following INSTALL-AGENT.md from the Loro repository.

From a copy of the repository, run `sh install.sh` (Windows: `powershell -ExecutionPolicy Bypass -File install.ps1`).

To run from the source code instead:

```bash
cp .env.example .env
pip install -r server/requirements.txt
python server/main.py
```

Open `http://127.0.0.1:8765/setup` on that computer, then scan the QR code with the app (or open the web client).

### Something not working?

See [Getting started](docs/getting-started.md) for the first ten minutes step by step and [Troubleshooting](docs/troubleshooting.md) for the usual problems. Run `loro doctor`: it prints a report (how Loro is installed, whether it is running and where, which agents and tools it finds, the last warnings of its log) that you can paste in an [issue](https://github.com/Izanx/Loro/issues/new/choose). It has no keys, tokens or file contents, and your home folder shows as `~`. `loro doctor --no-network` skips the one connection it makes (to test whether GitHub is reachable).

### Update

Run the install command again: it updates Loro and keeps your data. You can also do it from **Settings → Maintenance → Updates**, where Loro shows when a new version is published and installs it with one button (and, if you turn it on, by itself when the server is idle: it is off by default). Only installs made with the command can update themselves.

### Uninstall

The same installer removes Loro (the program, the command, the start at login and the environment). Your data stays unless you add `--purge`.

```bash
# macOS and Linux
curl -fsSL https://raw.githubusercontent.com/Izanx/Loro/main/install.sh | sh -s -- --uninstall
# also delete your data (asks you to confirm)
curl -fsSL https://raw.githubusercontent.com/Izanx/Loro/main/install.sh | sh -s -- --uninstall --purge
```

```powershell
# Windows (PowerShell)
$env:LORO_ARGS = '--uninstall'; irm https://raw.githubusercontent.com/Izanx/Loro/main/install.ps1 | iex
# also delete your data (asks you to confirm)
$env:LORO_ARGS = '--uninstall --purge'; irm https://raw.githubusercontent.com/Izanx/Loro/main/install.ps1 | iex
```

On Windows, **close that PowerShell window before installing again**: the `LORO_ARGS` variable stays in it and would uninstall again. Your data lives in `~/Library/Application Support/Loro` (macOS), `~/.config/loro` (Linux) or `%APPDATA%\Loro` (Windows). The agents (Claude Code, Codex, Antigravity, OpenCode) are separate programs and stay installed.

### Get the Android app

There is also a web client that works in any browser (and installs as a PWA from the *Install app* button), so the app is optional. For Android, download `Loro-<version>-foss.apk` from the [Releases page](../../releases) (the newest one, even if it is marked pre-release) and install it by hand: Android asks you to allow installing from your browser or file manager. Check the download against the `.sha256` file next to it. It is the open-source build: no Google services, package `dev.sergiomoral.loro.foss`. While Loro is in pre-release it is for testing. Loro does not update the app by itself: to update, install the new APK over the old one (they are signed with the same key). Or build it yourself:

```bash
cp local.properties.example local.properties
./gradlew assembleFossDebug   # open-source dependencies only (CameraX + ZXing)
./gradlew assemblePlayDebug   # uses the Google Play Services code scanner
```

The build folder is redirected to `~/.gradle/builds/Loro/`, so the APK is at `~/.gradle/builds/Loro/app/outputs/apk/<flavor>/debug/` (not under `app/build`).

<details>
<summary><b>Setting up each engine</b></summary>

#### Codex CLI

Install Codex on the server (`brew install --cask codex`, or `npm install -g @openai/codex`) and run `codex login` as the account that runs Loro. Restart the
bridge and choose **Codex CLI** under **Server engine** in the web or Android sidebar.
If Loro cannot find the executable, open **Settings** from the web sidebar on the server
and save its absolute path under **Engines**. Headless installations can also set
`LORO_CODEX_BIN` in the server environment or `.env`.

The model selector uses the catalog reported by Codex. If the catalog is unavailable,
the default Codex model remains selectable. The conversation list includes local Codex sessions
available to the account running the bridge, including sessions started in the terminal.
Loro resumes each conversation in its original project folder. With safe mode enabled,
Codex runs through `codex app-server` with the `untrusted` approval policy and asks before each action.
It only stays read-only if the chat is in **Plan** mode or the turn has nobody to ask. Without safe mode it
can edit the project within the Codex sandbox, without asking.

#### Claude Code

Install Claude Code on the server (`curl -fsSL https://claude.ai/install.sh | bash`; on Windows, in PowerShell: `irm https://claude.ai/install.ps1 | iex`) and run `claude` once (as the account that runs Loro) to sign in.
Restart the bridge and choose **Claude Code** under **Server engine**. If Loro cannot find the
executable, set its absolute path under **Settings → Engines**, or set `LORO_CLAUDE_BIN`.

The conversation list includes local Claude Code sessions (including ones started in the terminal), and
each one resumes in its original project folder. Model choices are the `opus`, `sonnet`, `haiku` and `fable`
aliases, each with an optional effort level. The chat mode selector maps to Claude Code permission modes:
**Plan** → `plan` (read-only), **Accept Edits** → `acceptEdits` (edits files;
shell commands not pre-approved are denied) and **Auto** → `auto` (Claude Code approves safe actions on
its own). With safe mode enabled, Claude Code starts with `--permission-prompt-tool stdio` and asks before each action; it only stays read-only
if the chat is in **Plan** mode or the turn has nobody to ask. The permission group **How much freedom does the agent get?** under
**Settings → Engines** (Edit files / Automatic / No restrictions, or `LORO_CLAUDE_PERMISSION_MODE`) set to
**No restrictions** (`bypassPermissions`) makes **Auto** run without any permission checks; the setting is also the fallback
when a client sends no mode.

#### Antigravity

Install just the command line, no app needed (`curl -fsSL https://antigravity.google/cli/install.sh | bash`; on Windows `irm https://antigravity.google/cli/install.ps1 | iex`; [Google's guide](https://antigravity.google/docs/cli/install)). Run `agy` once in a terminal and sign in with your Google account. If you already have the Antigravity app, it brings the `agy` command too (if Loro cannot find it, open the app once and run `agy install`). Restart the bridge and choose **Antigravity** under **Server engine**. If Loro cannot find the executable, set its absolute path under **Settings → Engines**, or set `LORO_AGY_BIN`.

#### OpenCode

Install OpenCode on the server (`curl -fsSL https://opencode.ai/install | bash`; on Windows: `npm install -g opencode-ai`) and run `opencode auth login` (or `opencode providers login`) as the
account that runs Loro. Restart the bridge and choose **OpenCode** under **Server engine**.
If Loro cannot find the executable, set its absolute path under **Settings → Engines**,
or set `LORO_OPENCODE_BIN`.

OpenCode sessions are read directly from its local database, including sessions started in the terminal
or in another OpenCode client. Loro resumes each conversation in its original project folder. Safe
mode and **Plan** use OpenCode's `plan` agent (read-only); **Auto** uses the `build` agent with `--auto`.
The model picker lists the models reported by `opencode models`. Interactive approvals and diff/revert
are not available in this adapter.

</details>

<details>
<summary><b>For developers: adding an engine, tests</b></summary>

All CLI-specific execution and transcript parsing lives in `server/loro_api/adapters/`:
- `base.py`: `AgentAdapter` protocol and normalized `AgentRunContext` / event schema (`init`, `delta`, `status`, `checklist`, `question`, `subagent`, `artifact`, `permission_request`, `done`, `error`, `cancelled`).
- `agy.py`: `AgyAdapter` implementation for Antigravity CLI (`agy`).
- `codex.py`: Runs `codex exec --json` and opens local Codex sessions through the Codex app server.
- `claude.py`: Runs `claude -p --output-format stream-json` and reads local Claude Code sessions from `~/.claude/projects`.
- `opencode.py`: Runs `opencode run --format json` and reads native OpenCode sessions from its local database.
- `registry.py`: Adapter lookup and `/engines` capability discovery.

To add a new agent engine (e.g., `gemini.py`), implement `AgentAdapter` and register it in `registry.py`.

**Checks**

- Python: `ruff check server/loro_api`, `mypy server/loro_api`, `cd server && python -m unittest discover -s tests`.
- Android: `./gradlew testPlayDebugUnitTest detekt`.

</details>

## Documentation

- [Getting started](docs/getting-started.md): from install to your first conversation.
- [Using Loro](docs/using-loro.md): modes, Activity, the orchestrator, working copies.
- [Troubleshooting](docs/troubleshooting.md) and `loro doctor`.
- [Architecture overview](docs/architecture-overview.md), and your own [connectors](docs/conectores/README.md).
- The complete [user guide](docs/user-guide.md) (also in [Spanish](docs/user-guide.es.md)) and [technical document](docs/architecture.md) (also in [Spanish](docs/architecture.es.md)).

## Contributing and security

See [CONTRIBUTING.md](CONTRIBUTING.md) to help, and [SECURITY.md](SECURITY.md) for what Loro protects and how to report a vulnerability. Third-party software and fonts are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Community

Questions, ideas and show-and-tell go to the [Discussions](../../discussions); bugs go to the [issues](../../issues).

Where Loro is going, and a place to tell us what you would want from it: [The Future of Loro — AI teams that evolve with you](../../discussions/8).

## License

MIT License, see [LICENSE](LICENSE).

---

<sub>Loro is an open-source remote control for Claude Code, Codex CLI, Antigravity (agy) and OpenCode: use your coding agents from your phone (Android app or mobile web) or any browser, self-hosted on Windows, macOS and Linux, with a multi-agent orchestrator, MCP tools and voice input.</sub>
