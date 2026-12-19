**English** | [Español](SECURITY.es.md)

# Loro security

Loro lets you control, from your phone or a browser, agents that run things on your computer. This document says what it protects and what it does not.

## The rule that matters

Whoever has full access can ask an agent to read, change, delete or run things with your user's permissions. Treat the access key and the paired devices like access to your own computer.

## Who can do what

- **Owner** (the access key, or the web opened from Loro's icon): everything, including pairing, revoking, changing settings, reading the security log and managing secrets.
- **Full device** (paired by QR code): talk to the agents and use the projects. It cannot change settings or pair others. The remote terminal is off unless you turn it on.
- **Read-only device:** look, without running or changing anything.
- **Another process on your computer:** it can read part of the configuration at `/api/setup/*` without the key. To change anything it has to be the owner. A process running as your own user that can read the disk can get the key from `config.json`: Loro does not protect against that.
- **Agent:** runs as your user. Each engine's permissions and the orchestrator team's ceiling limit what it does, but they are not system isolation.
- **Local network and internet:** they need the key or their device's token. Failed attempts are limited per address and in total.

## Connection

- It is direct: there are no Loro servers in between.
- With your own certificate, the app pins its fingerprint and refuses another certificate or an expired one.
- Plain HTTP only makes sense on this computer, the local network or Tailscale. The app limits it to those cases; Android's network configuration cannot express that.
- With Tailscale you can use its Let's Encrypt certificate. A domain of your own with Let's Encrypt has to be obtained by you and given as a custom certificate.
- If you publish the server through a proxy or tunnel, use HTTPS and set the public address. The attempt limit trusts the headers of a proxy running on your own computer. With a proxy or tunnel in front, turn on «Behind a proxy or a tunnel» in the settings: without it, everything arriving through the proxy looks as if it came from this computer and skips the keys of the owner-only routes. With the setting on, the settings panel and those routes ask for the access key.
- With a reverse proxy that does not add `X-Forwarded-For` (nginx does it only if you ask with `proxy_set_header X-Forwarded-For $remote_addr;`), Loro would see every visitor as if they were on this computer and let them read the `/setup` pages and their logs without a key. If you use one, add that header and turn on «Behind a proxy or a tunnel». Cloudflare Tunnel and Tailscale Serve already add it.

## What agents can do with Loro's tools (MCP)

Loro gives each agent 24 `loro_*` tools. It uses them with your user's permissions, so they count as part of what the agent can do:

- Each turn gets its own access, tied to its engine, conversation and project. It lives in a private file (0600 on macOS and Linux; on Windows your user folder's permissions protect it) in the data folder, never on the command line, and disappears when the turn ends (after 6 hours at most if the turn never says it ended).
- In a turn in **plan mode** (read-only) they cannot write to Git or publish. Publishing (pushing changes, deploying) is only allowed in turns with full permission and outside safe mode; with «accept edits» or in safe mode, the tools ask you first. `loro_git` refuses sensitive files (`.env`, keys, temporary files) and asks for explicit confirmation to merge or push.
- `loro_project_action` only runs the actions you defined for the project (review, build, test, publish); deploying needs explicit confirmation. `loro_send_file` follows the same download rules as the server.
- Memories, skills and orchestrator teams that an agent proposes stay pending until you approve them. The orchestrator's tools are only seen by its principal agent, and the team's, by its executors.
- Project commands (lint, test, build) and the orchestrator's automatic check after a delegation run the project's own code (`npm test`, `make`, `gradlew`, `python -m unittest`…) with your permissions, and that code can write files. Plan mode refuses them; elsewhere it is the same as running them yourself, so do not open a repository you do not trust and let an agent test it. Accepted risk (0.8.4 review).
- You can switch any tool off for all agents in Settings → MCP. A third-party MCP server runs with your permissions: read its analysis in «Discover» before installing it and review what it asks for.

## Loro updates

The **Update now** button (and automatic update, which is **off by default**) downloads the new version from the project's GitHub repository, installs it with `pip` in Loro's own environment and restarts the server. That means running code downloaded from that repository: only a version tag of the configured address is used, over HTTPS and from GitHub, and only the owner can ask for it. If you do not trust receiving changes without reviewing them, leave automatic update off and update by hand once you have looked at what changes. The packaged app (`Loro.app`, `Loro.exe`, `loro-api`) downloads instead the release's program for its system and checks its SHA-256 sum before touching anything; that sum travels in the same release, so it protects against a broken download, not against a compromised account. It keeps the previous program until the new one has been running for a while and puts it back if something fails. Releases are not signed: the trust is the trust in the repository's account.

## What leaves your computer

Loro has no server of its own, sends no telemetry or usage statistics, and the web loads nothing from third parties (no fonts or scripts from a CDN). These are the connections the server can make on its own, and when:

- **Looking for new versions:** when you open Settings → Maintenance → Updates and, only if you turned on automatic update, every few hours. It asks for the project repository's tags on GitHub (`git ls-remote`) and, for each installed agent, its latest version on GitHub (releases API), Homebrew (`formulae.brew.sh`) or npm (`registry.npmjs.org`).
- **Updating Loro:** when you ask (or, if you turned it on, when the server is idle). It downloads the new tag from GitHub, or, in the packaged app, the program for your system and its checksum from the release.
- **Voices:** system and local voices use no network. Cloud voices (off by default) send Microsoft the text to be read. Downloading the local voice models fetches files from GitHub (`k2-fsa/sherpa-onnx`) and PyPI.
- **Discovering skills and MCP servers:** only when you search in Knowledge → Discover. It queries GitHub's search, `raw.githubusercontent.com`, the MCP registry (`registry.modelcontextprotocol.io`) and a public skills search engine (`claudeskills.info`). The text of your search is sent.
- **OpenCode with an OpenRouter key:** to show the credit you have left, Loro asks `openrouter.ai` with that key when the usage panel loads.
- **`loro doctor`:** only when you run it. It checks whether it can reach `github.com` (HEAD, no data); `--no-network` skips that. The report holds no keys or configuration contents, and hides your home folder, user name and e-mail addresses.
- **Webhook notice:** only if you set an address. It receives a short text notice when a task ends, something fails or there is a security-log event.
- **The agents:** Claude Code, Codex, Antigravity and OpenCode talk to their own providers with your accounts. That is up to each agent and to what you ask of it; Loro does not mediate it.
- **The Android app** only connects to the servers you add. The `play` version uses the QR scanner of Google Play services; the `foss` one does not.

If you see a connection that is not in this list, it is a bug: tell us (below).

## Data on the computer

- Scheduled backups are encrypted (AES-256-GCM). The key is `backup.key`, in the data folder: it protects the copies you take out of there, not against someone who can read that folder. Keep it apart so you can restore with `--restore-backup`.
- Databases in use and the copies made before a migration are not encrypted.
- Per-project secrets are kept in `project_secrets.json` (your user only, unencrypted). The agent of that project receives them as environment variables and can use or send them. Loro hides their value in what it shows, but not if it arrives split into several pieces or transformed, nor in each engine's own history.

## Your own connectors

A file in the `connectors` folder of the data runs inside the server with your permissions. Copy only code you understand. An agent that can write to that folder could install one, which would load on restart; loaded connectors appear in the logs. With an ACP agent, Loro only decides on the permissions the agent itself asks about, and plan mode does not stop what it does without asking.

## Notices

The security log records accesses, failed attempts, pairings and sensitive changes. The warning about sensitive paths in an answer is a hint against instructions hidden in files or web pages, not a barrier.

## If something goes wrong

Revoke the device or generate a new key in Settings, review the security log and change the secrets the agent could have read.

## Reporting a vulnerability

Do not publish the details in the open. Write to **contacto@sergiomoral.dev**, saying the version and how to reproduce it. I answer as soon as I can and tell you when there is a fix.
