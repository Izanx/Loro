# Getting started

From nothing to your first conversation from your phone, in about ten minutes. If anything fails, see [Troubleshooting](troubleshooting.md).

## 1. What you need

- A computer that stays on while you use Loro (macOS, Windows or Linux). Loro runs there, and your agents work on its files.
- **Python 3.11 or newer.** The installer checks it and tells you what to do if it is missing (on Windows it can install it for you with `winget`).
- **At least one agent**, installed and signed in on that computer with your own account: [Claude Code](https://docs.anthropic.com/en/docs/claude-code), [Codex CLI](https://github.com/openai/codex), [Antigravity](https://antigravity.google/docs/cli/install) (`agy`) or [OpenCode](https://opencode.ai). Loro adds no cost: each agent uses your own subscription. If you have none yet, install one first; Loro does not work without an agent.
- **Git** is optional but recommended (working copies, diffs, patches). On Windows the installer offers to install it.
- A phone is optional: the web client works in any browser.

## 2. Install

macOS and Linux:

```bash
curl -fsSL https://raw.githubusercontent.com/Izanx/Loro/main/install.sh | sh
```

Windows (PowerShell):

```powershell
irm https://raw.githubusercontent.com/Izanx/Loro/main/install.ps1 | iex
```

It takes about a minute. It makes an isolated environment, installs Loro in it, asks three questions with the arrow keys and starts the server:

1. **Start Loro when I log in** (recommended).
2. **Keep this computer awake while Loro runs** (for servers and laptops left alone).
3. **Open the welcome page when it is ready.**

Add `--yes` to accept the defaults without questions. Nothing is installed outside Loro's own folder, except the `loro` command and the start-at-login entry if you chose it. To remove it all later, run the same installer with `--uninstall`.

## 3. The welcome page

When the server starts, the installer prints a link (to `http://127.0.0.1:8765/setup`, with a one-time ticket) and opens it in your browser. It leads to the welcome page, which walks you through:

1. **Mac permissions** (macOS only): full disk access if your projects are in Documents, Desktop or an external disk, and local network access so the phone can find the computer.
2. **Choose your AI agents.** Loro lists the ones it found on this computer and whether you are signed in. If one is missing, the page shows the command that installs it.
3. **Where do you keep your projects?** Add the folders agents may work in. Loro refuses to touch anything outside the folders you open.
4. **Where will you use Loro from?**
   - *At home, on the same Wi-Fi* (the easiest): phone and computer must be on the same network. Your operating system may ask to allow Loro through its firewall: allow it on private networks.
   - *At home and away:* to use it from the street or from work. The page explains how to do it with [Tailscale](https://tailscale.com/download) (recommended), or you can give it the address of a Cloudflare Tunnel or your own domain.
   - *Only on this computer:* nobody else can connect. Handy to try Loro in the browser, but the phone app will not work.
5. **Pair your phone.** Scan the QR code with the Android app, or open the address it shows in the phone's browser and use the web client.

You can skip any step and come back later in **Settings**. Nothing you choose is final.

## 4. Your first conversation

1. Open Loro on your phone or at `http://127.0.0.1:8765`.
2. Pick the **engine** (Claude Code, Codex, Antigravity, OpenCode, or another one you added in **Settings → Engines**) and the **project folder**.
3. Type, or tap the microphone, and ask for something small: *"Explain what this project does."* The agent works on your computer; you see its steps live on the screen.
4. When an agent wants to do something sensitive, Loro asks you. You can approve from the phone or from **Activity** (the inbox icon).

Useful next steps:

- **Work as a team:** set up the orchestrator in Settings so one agent plans and others execute. The [user guide](user-guide.md) explains it (also in [Spanish](user-guide.es.md)).
- **Leave work for later:** in **Bots**, a post reviews the project or tells you what is waiting each morning, within the limits you set.
- **Keep it private:** read [SECURITY.md](../SECURITY.md) to see what Loro protects and what leaves your computer (almost nothing).
- **Update:** run the install command again, or use **Settings → Maintenance → Updates**.

## 5. If something does not work

Run `loro doctor` in a terminal. It prints a report (how Loro is installed, whether it is running, which agents it finds, the last warnings) with no keys or private data, ready to paste in an [issue](https://github.com/Izanx/Loro/issues/new/choose).
