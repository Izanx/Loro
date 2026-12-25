# Loro: user guide

Complete guide to installing and using Loro, on the web and in the Android app: chatting with agents, the orchestrator, projects and tools, memories, settings, and help.

> *Spanish version: [user-guide.es.md](user-guide.es.md).*
>
> **Version 0.9 (pre-1.0).** There may still be minor layout glitches and rough edges in the interface and in some behaviors, especially on Windows, Linux, and certain screen sizes. If you run into one, please open an issue in the repository.
>
> **Status:** guide for version 0.9 (pre-release). The screenshots are from macOS, the browser, and Android using demo data. Loro is used daily on macOS; on Windows and Linux (Ubuntu) the installer, the server and the automated tests are checked, with far less real use.

## Contents

1. [Installing Loro](#1-installing-loro)
2. [Chatting with agents](#2-chatting-with-agents)
3. [The orchestrator](#3-the-orchestrator)
4. [Projects and tools](#4-projects-and-tools)
5. [Memories, settings, and help](#5-memories-settings-and-help)

---

# 1. Installing Loro

This chapter takes you from zero to having Loro running: the server on your computer, the web client in your browser, and the app on your phone. You do not need to know how to code. If something looks different from what is shown here, check the common troubleshooting section at the end (chapter 1, section 11).

### 1. What Loro is and who it is for

Loro is a bridge between your phone (or your browser) and the coding agents installed on your computer. A coding agent is a program that reads your code, edits it, and runs commands to get work done: Claude Code, Codex CLI, Antigravity, and OpenCode are examples.

With Loro you can:

- Ask your agent to do work from your phone, by speaking or typing.
- Follow its steps live and review the changes it makes.
- Switch agents if one runs out of quota mid-task.
- Let several agents work as a team under an orchestrator.

Loro does not have a cloud of its own. The server runs on your computer, with your projects and your accounts. Each agent keeps talking directly to its provider, just as when you use it from the terminal. Loro charges nothing and does not see your data: it is only the bridge.

It is for you if you use coding agents and want to follow their work away from your desk.

![The same conversation on desktop and mobile](screenshots/01-hero.png)

### 2. What you need before you start

You need four things:

1. **A computer to run the server.** Today the server is used daily on **macOS**. It also works on Windows and Linux, with less real use (see section 4).
2. **Git** (explained in section 2.1). It is essential for many features.
3. **At least one agent installed and signed in** (section 2.3).
4. **An Android phone** if you want the app. You can also use Loro from the browser on any computer or tablet.

#### 2.1 Git: why you need it

Git is the program that tracks the history of changes in a project. Loro uses it for:

- **Working copies** (`worktrees`): when agents work in parallel, each one gets its own copy of the project so they do not step on each other.
- **Viewing changes** (diffs): the list of modified lines you review on your phone.
- **Patches**: saving changes that are pending application.
- **The orchestrator**: the mode where one agent distributes work among others; it relies on working copies.
- **Bots**: posts and scheduled tasks, which work on their own in a copy of the project.

**Without git, many of these features will not work.** Loro still starts, and projects that are not repositories can be used to chat with the agent, but you will not have diffs, working copies, or the orchestrator. If git is missing, the installer tells you: “Without git Loro cannot make working copies, show changes or apply patches.”

Check whether you have it by opening the Terminal app and running:

```bash
git --version
```

If a version number appears, you already have it. If not, install it on macOS with:

```bash
xcode-select --install
```

A window will open to install Apple's command-line tools, which include Git. Wait for it to finish.

#### 2.2 Python and espeak-ng

- **Python:** the packaged macOS version (Loro.app) **does not require Python to be installed**. You only need Python 3.11 or newer if you run the server from source.
- **espeak-ng:** **you do not need to install it manually.** The local voice (Kokoro) bundles the data it needs inside its own file. If you see it mentioned in other docs, ignore it for a normal installation.
- **Node.js:** only if you install an agent via npm (see section 2.3).

#### 2.3 Agents (engines)

Loro uses the same programs you would run in the terminal. Install whichever ones you want; one is enough to get started. For each one, you need to install it and then sign in with your account.

**Claude Code**

1. Install it on the computer where Loro runs using the official installer. In Terminal on macOS or Linux:

   ```bash
   curl -fsSL https://claude.ai/install.sh | bash
   ```

   On Windows, in PowerShell: `irm https://claude.ai/install.ps1 | iex`.

2. Run `claude` once in Terminal, using the same user account that Loro will run under, and follow the steps to sign in.

**Codex CLI**

1. Install it with Homebrew (or with npm, which requires Node.js):

   ```bash
   brew install --cask codex
   ```

   On Windows and Linux, install it with npm: `npm install -g @openai/codex`.

2. Sign in:

   ```bash
   codex login
   ```

**OpenCode**

1. Install it with the official installer. In Terminal on macOS or Linux:

   ```bash
   curl -fsSL https://opencode.ai/install | bash
   ```

   On Windows, install it with npm: `npm install -g opencode-ai`.

2. Sign in:

   ```bash
   opencode auth login
   ```

**Antigravity (`agy`)**

1. Install just the Antigravity CLI, without the desktop app. In Terminal on macOS or Linux:

   ```bash
   curl -fsSL https://antigravity.google/cli/install.sh | bash
   ```

   On Windows, in PowerShell: `irm https://antigravity.google/cli/install.ps1 | iex`. If you already have the Antigravity app, it also includes the `agy` command; if Loro cannot find it, open the app once and run `agy install` in Terminal.

2. Run `agy` once in a terminal and sign in with your Google account (signing in from the desktop app also works).

Notes:

- Using an agent requires its own subscription or account, just as in the terminal. Loro adds no cost.
- If Loro cannot find a program even though it is installed, you can set its exact path in `Settings` → Engines, or with the variables `LORO_CLAUDE_BIN`, `LORO_CODEX_BIN`, and `LORO_OPENCODE_BIN` for headless installs.
- The sign-in steps are whatever each program shows; if they change, follow its instructions (on macOS and Linux they are usually `claude`, `codex login`, `agy`, and `opencode auth login`).

### 3. Installing the server on macOS (tested)

The server is distributed as an application: **Loro.app**. This is the method tested by the author.

1. Download Loro.app and open it from your Downloads folder. If you prefer not to use the app, the command-line installer in section 4.1 also works on macOS.
2. Drag **Loro** into the **Applications** folder.
3. Open **Loro** from Applications. If macOS shows a security warning the first time, it is because Loro.app is not signed with a paid Apple certificate, so macOS warns that it cannot verify it. Right-click Loro and choose **Open**, or allow it in System Settings → Privacy & Security.
4. Loro stays in the menu bar, at the top right, with a parrot icon. From there you can open the web client, settings, and the welcome guide.

On startup, Loro creates its data folder at `~/Library/Application Support/Loro`. That is where it stores configuration, conversations, and pairing keys. Do not delete it unless you want to lose everything (see section 9).

#### 3.1 macOS permissions

macOS protects certain folders and the local network. Without these permissions, the agent cannot open certain projects and your phone cannot find your computer. The welcome guide asks you for them (section 5):

- **Full Disk Access**: required if your projects live in Documents, Desktop, iCloud, or an external drive. Click the button in the wizard, find Loro in the list, and enable it. If it does not appear, click + and select it from Applications.
- **Local Network**: lets your phone find this Mac on your Wi-Fi. Click the button in the wizard and enable Loro in the Local Network list.

### 4. Installing on Windows and Linux

**Status: supported, with less use than macOS.** The installer, the server and the automated tests have been run on Windows and Ubuntu, but the author's daily use is on macOS. If you use them, please report anything that breaks.

#### 4.1 Command-line installer

A single command installs Loro on macOS, Linux, and Windows. It only requires Python 3.11 or newer. It creates its own environment (`~/.loro` on macOS and Linux, `%LOCALAPPDATA%\Loro` on Windows), installs Loro into it, adds the `loro` command, and starts the server. It does not ask for administrator privileges and does not sign anything: on macOS there is no “unidentified developer” warning, because nothing is downloaded through the browser.

On macOS and Linux, in Terminal:

```bash
curl -fsSL https://raw.githubusercontent.com/Izanx/Loro/main/install.sh | sh
```

On Windows, in PowerShell:

```powershell
irm https://raw.githubusercontent.com/Izanx/Loro/main/install.ps1 | iex
```

If the installer does not find Python 3.11 or newer, it tells you how to install it and stops. On Windows it also offers to install Python (and Git, when missing) with `winget`, always asking first.

**What it asks.** Three options controlled with the arrow keys (↑ ↓ move, Space toggles, Enter confirms):

- **Start Loro when I log in** (recommended): sets up automatic startup on your system.
- **Keep this computer awake while Loro runs**: for servers and laptops left unattended.
- **Open the welcome page when it is ready**.

Before asking, it shows what it found on your machine: Python, `git` (without it, Loro cannot create working copies, show diffs, or apply patches), the agents it detected, and whether port 8765 is free. When it finishes, it prints the URL of the welcome page.

**Options.** Append them to the end of the command. On macOS and Linux: `curl … | sh -s -- --yes`. On Windows: `$env:LORO_ARGS = '--yes'; irm … | iex`.

- `--yes`: skips prompts and uses the recommended defaults.
- `--no-autostart`, `--keep-awake`, `--no-open`, `--no-start`: override one of the three answers or skip starting the server.
- `--uninstall`: removes Loro (autostart, the command, and the environment). Your data stays; add `--purge` to delete it as well (asks for confirmation).
- Running the command again **updates** Loro without touching your data.

**Asking an agent to do it.** If you prefer an AI agent to handle it, paste this into Claude Code, Codex, or OpenCode:

> Install Loro on this computer following INSTALL-AGENT.md from the Loro repository.

![The installer on macOS: the menu with arrow keys and spacebar](screenshots/guia/instalador-menu.png)

![The installer when finished: Loro running and the welcome link](screenshots/guia/instalador-listo.png)

#### 4.2 Manual installation

1. Install Git and, if you plan to use them, the agents from section 2.3 following their official instructions.
2. Install Python 3.11 or newer.
3. Download the Loro source code and, in the project folder, install the server dependencies (`server/requirements.txt`).
4. Start the server with `python server/main.py`. On a headless server, add `--headless`.

### 5. First launch and setup wizard

On first launch, Loro opens the welcome guide in your browser. If it does not open, choose **Welcome guide** from the parrot menu (the URL is `/welcome`).

The wizard has these steps, in this order:

1. **Welcome**: click **Start**.
2. **Mac permissions**: grant Full Disk Access and Local Network access (section 3.1). Click **Done, check again** to re-check.
3. **Agents**: the wizard checks what you have installed and signed in. You need at least one ready. If none is ready, you can continue and finish later in **Settings**.
4. **Projects**: enter the full path to the folder where you keep your projects and click **Add**. Each subfolder appears as a project. You need at least one folder to continue. On macOS, dragging a folder from Finder into a Terminal window prints its path.
5. **Connection**: choose where you will use Loro from (section 7).
6. **Security**: your access key is created. You can enable the **remote terminal** to open a shell on the computer from your phone; it is off by default and best left off if you do not need it. Anyone with your key could run commands.
7. **Pair your phone**: a QR code appears (section 6).
8. **Ready**: summary of agents, folders, and connection address. Click **Open Loro**.

You can change all of this later in **Settings** (on the web and in the Android app).

![Pairing your phone with the QR code](screenshots/11-pairing.png)

### 6. Opening the web client

The web client is the same interface as the app, in your browser.

- **On the same computer:** open the parrot menu and choose **Open Loro Web**. By default the address is `http://127.0.0.1:8765` (port 8765).
- **On another computer or tablet on your network:** use the address shown in the “Ready” step of the wizard (your computer's IP with port 8765), for example `http://192.168.1.20:8765`. Enter your access key when prompted.
- **Settings:** from the parrot menu, **Open settings (/setup)**.

#### 6.1 HTTPS and the browser warning

You can enable HTTPS in **Settings → Security** (“Encryption (HTTPS)” section). This encrypts the connection so no one on your network can read it.

- **Self-signed certificate:** Loro generates its own certificate. Because it is not issued by a known authority, **the browser will show a warning** the first time. Click **Advanced** and then **Proceed** (wording varies by browser). You can avoid the warning by installing the certificate on your system. The Android app trusts it automatically when you scan the QR code.
- **Let's Encrypt:** if you have Tailscale on the computer, the Settings wizard can request a Let's Encrypt certificate. That way the browser does not show a warning. Your Tailscale network must have MagicDNS and HTTPS certificates turned on (in its admin console).
- **Custom certificate:** you can also upload your own certificate and key (`.crt`/`.pem` and `.key`/`.pem` format).

### 7. Connecting from your phone or away from home

Choose the option in the “Connection” step of the wizard or in **Settings → Connection**:

1. **At home, on the same Wi-Fi.** The simplest option. Phone and computer must be on the same network and nothing else is needed.
2. **At home and away.** To use it from outside or at work you need a service that creates a secure tunnel to your computer. The recommended option is **Tailscale**:
   1. Download Tailscale from tailscale.com/download and install it on the computer.
   2. Install it on your phone as well and sign in with the **same account**.
   3. The Tailscale app on your computer shows its hostname, something like `my-mac.tailnet.ts.net`. Enter it in Loro's address field.

   You can also use a Cloudflare Tunnel or your own domain: enter its address (for example `https://loro.yourdomain.com`).
3. **Only on this computer.** No one else can connect. Useful for trying Loro in the browser, but the mobile app will not work.

If you choose an external address, Loro includes it in the pairing QR code so your phone can also reach it from outside your network.

### 8. Installing and pairing the Android app

#### 8.1 Installing the APK

The Android app is installed as an APK file. You can get it in these ways:

- **Downloading it** from the project's [Releases](https://github.com/Izanx/Loro/releases) page: `Loro-<version>-foss.apk`, with its checksum in the `.sha256` file.
- **Building it** from source: `./gradlew assemblePlayDebug` (or `assembleFossDebug` if you prefer the build without Google services). The APK is placed in Gradle's output folder.
- **Receiving it** from someone who built it.

To install it on your phone, copy the APK file to the phone and open it. Android will ask for permission to install from that source: grant it only for that file. If you have a computer connected by cable, you can also install it via adb.

#### 8.2 Pairing with the QR code

1. Open the Loro app on your phone.
2. Add the server. In the app, open **Settings → Nodes and connection**: the **Add** button creates one manually and **QR** configures it by scanning.
3. Choose **Scan QR** and point the camera at the computer screen showing the code from the “Pair your phone” step.
4. Once you see your projects in the app, pairing is complete.

The QR code contains your computer's address and a one-time pairing code (not your access key), so you do not have to type anything. It expires after 2 minutes; if it expires, generate another from **Settings → Security → New code (2 min)**.

You can revoke a phone at any time from **Settings → Security → Paired devices**, and create read-only devices if you want someone to only observe.

#### 8.3 Using Loro in your mobile browser

You can also open Loro's address in your phone's browser and enter your access key. Installing the app is not required.

### 9. Updating and uninstalling

#### 9.1 Updating Loro

- **The server, if you installed it with the command:** in **Settings → Maintenance → Updates** (on the web), Loro notifies you when a new version is available and offers an **Update now** button. It downloads the new version from the project repository (GitHub), installs it into its own environment, and restarts automatically; your data is untouched. Only the owner can trigger it, and it will not start while a task is running or messages are queued. With **Update by itself when the server is idle** enabled (off by default), Loro handles it on its own: it checks for a new version a few minutes after starting and then every six hours, and only updates when nothing is running. If you prefer to do it manually, run the install command again (section 4.1): it updates the same way without touching your data.
- **The packaged app (Loro.app on macOS, Loro.exe on Windows, loro-api on Linux):** also has the **Update now** button. It downloads the binary for your system and its checksum from the GitHub release; if the checksum does not match, it does nothing. Then it replaces the binary with the new one (keeping the old one until the new one starts; if anything fails, it rolls back), closes, and reopens itself. It needs write permission to the folder where it is installed; if it cannot write there, it tells you and you must update manually. The first version with this feature must be installed manually; later versions update automatically.
- **The server run from source:** does not update automatically; update the code with Git.
- **The agents:** from **Settings → Maintenance** you can see the installed and latest version of each agent, and update it with a button. Loro does not update an agent while a task is running: it waits until it finishes.
- **The Android app:** install the new APK over the old one, the same way as the first time; it does not update itself.

Your data stays in `~/Library/Application Support/Loro` when updating.

#### 9.2 Uninstalling

**If you installed it with the command** (section 4.1), the same installer removes it: the program, the `loro` command, login autostart, and the environment. If Loro is running, it stops it first.

On macOS and Linux, in Terminal:

```bash
curl -fsSL https://raw.githubusercontent.com/Izanx/Loro/main/install.sh | sh -s -- --uninstall
```

On Windows, in PowerShell:

```powershell
$env:LORO_ARGS = '--uninstall'; irm https://raw.githubusercontent.com/Izanx/Loro/main/install.ps1 | iex
```

Your data stays. To delete it as well (configuration, conversations, and pairing keys), add `--purge`: `... | sh -s -- --uninstall --purge` on macOS and Linux, or `$env:LORO_ARGS = '--uninstall --purge'` on Windows. It asks for confirmation and **is irreversible**. Data is stored in `~/Library/Application Support/Loro` (macOS), `~/.config/loro` (Linux), or `%APPDATA%\Loro` (Windows).

On Windows, **close that PowerShell window before reinstalling**: the `LORO_ARGS` variable stays set in it, so the install command would uninstall again.

**If you use Loro.app on macOS:**

1. Quit Loro from the parrot menu (**Quit**).
2. If Loro starts automatically at login, disable **Start automatically** in the parrot menu before quitting.
3. Drag Loro.app from Applications to the Trash.
4. If you also want to delete your configuration, conversations, and keys, delete the folder `~/Library/Application Support/Loro`. **This is irreversible.** Make a backup first if you need one.
5. On your phone, uninstall the Loro app like any other. To make the computer stop accepting it, revoke the device in **Settings → Security** before uninstalling.

The agents (Claude Code, Codex, OpenCode, Antigravity) are separate programs: if you want to remove them, follow their own instructions.

### 10. Checking that everything works

Before considering the setup done, run this quick test:

1. With Loro open, click the parrot menu in the menu bar: the first line should say “Status: Running”.
2. Open the web client with **Open Loro Web** and check that you see your projects.
3. Ask your agent a simple question like “Explain in one sentence what this project does” and verify that it replies.
4. If you have a phone, pair the app and repeat the question from it.

### 11. Common troubleshooting

**Phone or another computer cannot connect**
- Check that Loro is open on the computer (parrot icon in the menu bar).
- The phone must be on the same Wi-Fi, or have your VPN or Tailscale active.
- Check that the macOS firewall is not blocking Loro (System Settings → Network → Firewall).
- If you changed the key, pair again with a new QR code.

**Certificate warning in the browser**
- This is normal with a self-signed certificate (section 6.1). Proceed, or install the certificate to stop it from appearing.
- If the phone cannot connect over HTTPS, make sure you scanned the QR code (the phone trusts the certificate when scanning it).

**Port already in use**
- Loro uses port 8765 by default. If another program is already using it, the server cannot bind to it. The installer checks this before starting (“Port 8765 is free”) and warns you if it is not; to change it, set another port in the server configuration.
- To find out what is using it, run in Terminal: `lsof -i :8765`. If it is another copy of Loro, close it. Otherwise, change the port with the `LORO_PORT` variable (or `--port` when running from source).

**Engine not found**
- This means Loro cannot find the agent program. Check that it is installed by typing its name in Terminal (`claude`, `codex`, `opencode`, or `agy`).
- If it is installed at a different path, specify it in **Settings → Engines** or with its `LORO_*_BIN` variable.
- If the agent says it is not signed in, go back to section 2.3 and finish signing in from Terminal.

**Git is missing**
- Many features (diffs, working copies, orchestrator, scheduled tasks) do not work without Git. Install it (section 2.1) and restart Loro.

**A project does not appear**
- Only subfolders of the project folders you added appear. Check them in **Settings → Projects and work**.
- If the folder is in Documents, Desktop, or iCloud, check the Full Disk Access permission (section 3.1).

**I do not see my app changes**
- Make sure the app and the server are on the same version. Update both (section 9.1).

---
# 2. Chatting with agents

This chapter explains the Loro chat screen: where everything is and what it does. Loro has two chat clients: the **web** (in a desktop or mobile browser) and the **Android app**. They do the same things, but their layouts are not identical. When something differs between them, it is noted under the "On the web" or "On Android" subsections.

Names in quotes or in bold are the text you see on screen in English.

---

### 2.1 Quick map

On the web, the screen has three areas:

- **The sidebar** (on the left): projects, conversation list, and the new conversation button.
- **The chat** (in the center): the header with the conversation title, and the messages.
- **The bottom bar**: the text box, the agent's model and mode, and the buttons for dictation, Live voice, and send.

On the right, on wide screens, the **tools panel** appears (files, diffs, terminal…). On narrow screens, it opens over the chat.

On Android, the conversation list is in a **drawer** that opens from the menu button in the top bar. The top bar, chat, and bottom bar fill the main screen.

---

### 2.2 The conversation list

#### On the web

From top to bottom, the sidebar contains:

- **New conversation** (pencil icon). Shortcut: `Alt+N`.
- **Search conversations or projects**. Type to filter the list. The search queries the server, so it does not rely only on what is visible on screen.
- The **server engine** selector: the agent serving the chat (Claude, Antigravity, OpenCode, Codex…).
- The **Projects** section. Each project is a folder on your computer. The "Add or change project folder" button (new folder icon) adds another one. Each project can be collapsed.
- The **Conversations** section, with the **Refresh conversations** and **Sort by** buttons.

Inside **Conversations**, the list is split into collapsible groups: **Waiting for you** (the agent needs something from you), **Pinned chats**, **Recent**, and **Archived**. The **Group by project** option separates the list by folder.

To work with a conversation:

- **Open it**: click its title. Loro remembers where you stopped reading in each conversation and returns to that spot when you open it again.
- **Its menu**: open it by right-clicking or long-pressing (on mobile). The menu has **Open**, **Open in a second column** (wide screens only, and same engine), **Rename**, **Regenerate title**, **Notes…**, **Summarise**, **Pin** or **Unpin**, **Copy title**, **Archive** or **Unarchive**, and **Delete**.
- **Rename**: changes the title shown in the list. **Regenerate title** asks Loro for a new one.
- **Pin**: moves the conversation up to **Pinned chats**. Useful for the ones you use every day.
- **Archive**: removes it from the main list without deleting it. You can find it in **Archived** and **Unarchive** it from there.
- **Delete**: asks for confirmation with "Delete this conversation?". On Android, the warning says it cannot be undone. Use it only when you truly no longer need it.

The rename, regenerate title, and archive actions are in the conversation's menu ("⋯").

#### On Android

The conversation drawer groups conversations by status. In the code, the groups are in this order: first those waiting for something from you or that ended with a problem; then those in progress; then those with changes to review or that are finished; then **Pinned chats**; and finally the rest. They are called **Need you**, **Working now**, **To review**, **Pinned chats** and **Recent**.

To manage a conversation, long-press its row. This opens the **Conversation options** menu with the same actions as on the web. Tapping the row opens it.

<img src="screenshots/guia/cajon.png" width="260" alt="The Android drawer: engines, projects, and conversations">

#### Projects and folders

Each conversation belongs to a project: the folder where the agent reads and writes. On the web, the active project appears in the sidebar and in the model and mode dialog. On Android, changing the working folder is under **More options**, with **Set working location**. The `Alt+P` shortcut opens the list to **open another project**.

On the web, folders remember whether they were collapsed and the width you gave them. Android also remembers what you left collapsed or at what width.

#### Recent and "Waiting for you"

- **Recent**: the conversations you used most recently, at the top.
- **Waiting for you**: those with something pending from you. It is the first group, and on the web it also appears in the **Activity** inbox, which shows what is waiting for your decision and what happened in the latest turns. Open it with the tray icon or `Alt+I`.

If anything is waiting, the **Waiting for you** counter shows it.

---

### 2.3 The chat header

#### On the web

The header sits above the messages. From left to right:

- **Show or hide the menu** (`Alt+B`).
- The conversation **title**.
- **Safe mode** (shield icon): when active, the agent asks for your permission before sensitive actions. The tooltip is "Safe mode: ask before sensitive actions". The button changes appearance when turned on.
- **Split view** (columns icon): opens a second conversation side by side, with its own chat and text box. Wide screens only.
- **Search in this conversation** (magnifying glass): `Ctrl+F` on Windows and Linux, `⌘F` on Mac.
- **Set up orchestrator** and the **Orchestrator suggestions** notice, when the Orchestrator has something for you to review (see the Orchestrator chapter).
- **Knowledge**: the agent's shared memory and skills.
- **More** (`more_horiz`): **Compact conversation** (if the engine allows it), **Continue with another agent**, **What is sent to the agent**, **What is sent by default**, and **Export conversation (.md)**.
- **Activity** (inbox tray): what is waiting for you and what has happened.
- **Auto read aloud (TTS)** (speaker icon): reads replies aloud (§2.9).
- **Switch light or dark** (sun or moon icon).
- **More options** (three vertical dots) and **Settings**.

On narrow screens, several of these actions are grouped into the options menu or an action sheet.

#### On Android

The top chat bar has:

- **Menu** (three lines): opens the conversation drawer.
- A connection badge: **Connected** or **Offline**. When offline, messages are queued and sent when the network returns.
- **Project tools**: files, Git changes, terminal, and the rest of the project tools.
- **Read aloud** or **Mute voice**: enables or mutes reading aloud.
- **More options**: **Set working location**, **Set up orchestrator**, compact, continue with another agent, export, and the rest of the conversation actions.

---

### 2.4 Messages

Each turn has two parts: the message you wrote and the agent's reply.

#### Your message

Your message appears in a bubble with its text and any attached images or files. On the web, clicking an image opens it full screen. Hovering or holding on the message reveals its actions:

- **Copy message**.
- **Quote**: places the text as a quote in the text box so you can reply to that part. Remove it with **Remove the quote**.
- **Edit and send again**: changes the text and sends it as a new turn.
- **Save as prompt**: adds it to the prompt library (§2.8).
- **Branch from here**: creates a new conversation starting at this message. The original does not change (§2.5).

#### The agent's reply

The reply carries the parrot icon. While working, the message shows **Thinking…**, and then the text streams in bit by bit.

Below each reply is a row of actions:

- The message **timestamp**.
- **Listen** (read aloud) and **Copy**.
- **Regenerate**: generates the reply to your same message again.
- **Retry with another model**.
- **Good result** and **Bad result**: feedback rating for the reply.
- **Save as memory**: saves a fact from the reply into shared memory (§2.3).
- **What these tokens mean**: explains the usage of that reply. A token is roughly three quarters of a word. It separates what the agent read for the first time (new) from what it reread from cache.

If the reply includes code, it is displayed formatted. Code blocks have a **Copy** button and, on the web, **Download**. Mermaid diagrams are rendered inside the conversation; on Android, **View diagram** and **Expand diagram** show them full screen.

#### Steps and tools

While the agent works, each turn shows its **steps**: the tools it uses, the commands it runs, and the files it reads or changes. Each step has a status icon:

- A **spinning circle** indicates a step in progress.
- A **green checkmark** indicates a completed step.
- A **red mark** indicates a failed step.

Click a step to see its full detail. **Show more** and **Show all** expand what is hidden. On Android, the steps pill summarizes what the turn did ("N steps completed") and expands when tapped.

Tools that ran at the same time are grouped as "N in parallel".

If the agent creates a task list, it appears inside the reply showing what is done and what is pending.

![A turn with live steps and changed files](screenshots/03-working.png)

#### Turn changes and diffs

When the agent changes files, the reply includes the list of **changed files**. Click one to view its **diff**: removed and added lines. On the web, **View diff** opens the viewer, and on Android too. From the viewer you can approve or discard the changes, or leave review comments that are sent back to the agent.

![Modified files and diff viewer](screenshots/04-diff.png)

#### Agent questions

Sometimes the agent asks before continuing. The question appears above the text box, with its options as buttons.

- Choose one option, or several if the question allows it.
- If none fit, write your answer in **Write your answer**.
- Click **Send answers** to reply. **Stop replying to this question** cancels it.

Answers are sent as normal text inside the conversation.

#### Permissions

When the agent needs permission for a sensitive action (running a command, writing to a file, pushing something to Git), the bar above the text box displays the permission request with its buttons:

- **Approve**: lets the agent proceed.
- **Reject**: prevents it from happening. On Android, **Reject and say what to do** lets you write what you want instead, and sends it to the agent.

While waiting, the conversation is listed as **Waiting for your permission**. With Safe mode enabled, the agent also asks permission for actions it would otherwise perform on its own.

On Android, if the app is in the background, the permission request arrives as a notification with **Allow** and **Deny** buttons (§2.12).

#### In-chat notices

- **Stopped reply**: appears when you stop the agent. The text received so far is kept.
- **Out of quota**: the engine has run out of quota. Loro states that the turn will resume automatically when the engine has quota again. You can choose another engine or wait.
- **Sign in again required**: the engine needs you to sign in again under Settings → Engines.
- Floating chat **notices** can be dismissed with **Close notice** or by swiping them aside.

---

### 2.5 Long conversations, notes, and branches

#### "Long conversation" and compacting

When a conversation fills up, the **Long conversation** notice appears, reading "This conversation is getting full" and showing the percentage of the agent's working memory used. You have three options:

- **Compact conversation** ("Compact now" in the notice): the agent summarizes what is important and continues from that summary. Each subsequent turn costs less. The **Context compacted here** marker stays in the thread.
- **New conversation**: if you are changing topics, starting fresh is cheaper.
- **Continue with another agent**: hands the task off to another engine. Available in the "More" menu.

The **Got it** button dismisses the notice without doing anything.

Loro does not compact on its own: only when you ask, via the notice button, from the menu, or with the `/compact` command (§2.7).

#### Conversation notes

**Notes** are text attached to a conversation that the agent receives on every turn as a reminder. Open them with **Notes…** in the conversation menu.

- Write what the agent should always keep in mind.
- The **Include notes at the start of each turn** option decides whether they are sent. Notes take up part of the agent's memory, so keep them brief.
- Notes are not written to the server logs.

**Summarise** (in the conversation menu) asks the agent for a summary of the conversation. It uses a small turn of your quota, and the text warns you about it. The summary is saved on the conversation. If there is none yet, it reads "This conversation has no summary yet."

#### Branches and copies

A **branch** is a new conversation starting from an earlier message. It is created with **Branch from here** and does not alter the original conversation. It is useful for trying another path without losing the one you already had.

A **copy** is a new conversation with the same context. **Continue in a copy** creates one when the current conversation cannot proceed: for example, if the project is read-only, Loro offers to continue in a copy. If a queued message is rejected, it can also be sent to a copy or returned to the text box.

---

### 2.6 The text box and bottom bar

The text box sits at the bottom, inside a card. Its placeholder text is "Ask Loro…" on the web (and "Pregunta al Loro…" on Android). From left to right, it has:

- **+** ("Attach file, image or prompt"): opens the attachments menu and saved prompts (§2.6.2).
- **The text box**: **Enter** sends; **Shift + Enter** inserts a line break.
- **Model and mode** (the pill, for example "Auto"): clicking it opens the selector (§2.6.1).
- **Voice dictation** (microphone icon): converts your speech to text inside the box (§2.9).
- **Loro Live** (waveform icon): opens continuous Live mode (§2.10).
- **Send** (send icon). While the agent works, the button turns into **Stop response** (square icon).

Above the box, when there is something to show, you may see: the message **queue** (§2.6.3), the **Orchestrator** bar (if active), and the **permissions and questions** bar (§2.4).

#### On Android

The bottom bar has the same pieces inside a card: **Attach**, the text box, the **Choose model and mode** pill, **Dictate**, **Loro Live**, and **Send** (which turns into **Stop** while the agent works). Above it appear the queue (**Queued**), pending attachments, and notices.

The attachments sheet offers **Camera**, **Gallery**, **File**, and **Project folder**. Images first go through a review screen where you can remove or edit any of them.

#### 2.6.1 Model, mode, and effort

Click the model and mode pill to open the model and context dialog (on the web, **Agent and context settings**). There you choose:

- **Engine**: the agent serving the conversation.
- **Available models**: the specific model, with the name and version its engine gives it. The default one says which it is.
- **Reasoning effort**: how hard the model thinks before replying. The levels are the ones each model accepts (for example, Low, Medium and High).
- **Run mode**. On the web there are three:
  - **Auto**: "Runs directly". The agent acts without asking confirmation, except where Safe mode requires it.
  - **Plan**: "Designs plan only" (Plan mode). The agent proposes a plan and changes nothing until you approve it.
  - **Accept Edits**: "Asks OK per file". The agent can write files, but each file waits for your approval. Does not appear with OpenCode.
- **Usage limits**: remaining quota per model, with its refresh button.
- **Attach to context**: project files or diffs included with the message.
- **Active project**: the folder the conversation works in.

On Android, the **Choose model and mode** sheet provides agent, model, and execution mode. The modes are plan ("Plans first"), changes ("Accepts edits") and automatic.

Plan mode and per-file approval are for reviewing before anything changes. Use them in sensitive projects.

#### 2.6.2 Attaching files, images, and prompts

On the web, the **+** button shows:

- **Upload file or image**: pick files from your computer or phone.
- **Saved prompts**: opens the prompt library (§2.8).

Before sending, each attachment appears as a thumbnail or a chip with its name. An image can be edited with **Edit image**: the screenshot editor lets you crop or draw on it. The agent receives the edited version.

If an image is no longer on the server, "This image is no longer on the server" appears: you must attach it again.

#### 2.6.3 Message queue

If you write while the agent is working, your message is not lost: it enters the **Queue**, under the **Queued** heading. Each item has its own buttons:

- **Send now**: interrupts the current turn and sends this message once the agent confirms it has stopped. There is no fixed wait.
- **Edit**: changes the text or attachments of the waiting message.
- **Remove**: deletes it from the queue.
- **Pause** and **Resume**: pause or resume sending from the queue. When the queue is paused, the notice states that nothing is sent until you resume it.
- **Clear**: empties the entire queue.
- **Fold the queue** and **Show the queue**: hide or show the list.

A message waiting due to lack of quota stays queued and is sent automatically once the engine has quota again.

If the message is in another open conversation, it appears as **Pending in another chat**.

If the connection drops, what you write is saved in the browser or on the phone and sent when the network returns. Messages recovered after reloading the page **do not send automatically**: they wait for you to review them.

#### 2.6.4 Drafts and send history

Anything you type without sending is saved as a **draft** per conversation. When you come back to it, the text is right where you left it. There is no button for this.

Pressing the **Up** arrow in an empty box recalls your recent sent messages, from newest to oldest.

#### 2.6.5 Quota

The bottom bar displays the active model's **quota** when the engine reports it: how much has been used and when it resets. Quota is counted per model, not per conversation, so it changes depending on the model and mode you select. If it runs out, the **Out of quota** notice explains that the turn waits or that you can choose another engine.

---

### 2.7 Slash commands (/)

Type `/` at the start of the text box to open the **commands and prompts** menu. The web command palette, opened with `Ctrl+K` or `⌘K`, is something different: it jumps to a conversation, project, or file (§2.13).

There are three groups of commands.

#### Loro commands (no turn spent)

These are handled by Loro on the server, without asking the agent anything:

- `/estado`: shows the project branch and Git changes.
- `/tests`: runs the project's tests.
- `/lint`: runs the project's style check.
- `/run`: runs the project.
- `/diffs`: opens the project's pending changes.
- `/prompts`: opens the prompt library.
- `/ayuda`: lists the commands available for the active engine.

`/tests`, `/lint`, and `/run` use the commands defined by the project (in `.loro.json` or `package.json`). If none are defined, Loro says so. A new or changed command is shown first and only runs when you repeat it: that way the agent cannot silently change what gets executed.

#### Engine commands

These belong to the agent itself. They only work if typed at the start of the message, and they vary by engine:

- **Claude**: `/compact` (compacts history), `/context` (what occupies the context), `/cost` (account usage and quota), `/mcp` (view and manage MCP servers), `/review` (review changes or a pull request), `/security-review` (review pending changes for security issues), and `/init` (create the project's `CLAUDE.md`).
- **Antigravity**: `/plan`, `/compact`, `/grill-me` (quick interview to sharpen decisions), `/boost` (more depth and verification), `/learn` (save a lesson for later), `/goal` (autonomous mode until the goal is met), `/teamwork` (coordinate a team of agents), and `/browser` (Antigravity's built-in browser).
- **OpenCode** and **Codex**: `/compact`.

#### Saved prompts

Every saved prompt also appears as a command, with its name converted to a slash command: a prompt titled "Revisar tests" is used as `/revisar-tests`. If the name already exists, "-prompt" is appended.

On the web, commands are filtered as you type. Choose one with **Enter** or a click.

![Commands shown when typing /](screenshots/guia/comandos.png)

---

### 2.8 Prompt library

The **prompt library** stores texts you use often. Open it with **Saved prompts** from the **+** button, with the `/prompts` command, or from the options menu.

- **Save**: from one of your messages via **Save as prompt**, or by creating one in the library.
- **Use**: insert it into the text box or send it as a command.
- **Templates**: some prompts have variables that are filled in when used. Automatic variables are completed on their own.

Prompts are a list for your own use. If an instruction should apply to a specific project, it is better stored in the agent's shared memory (Knowledge / Memories) rather than in the library: saved prompts are the same for every project.

---

### 2.9 Voice dictation and spoken replies

#### Dictation

The **microphone** button ("Voice dictation") converts your speech into text inside the box. Press to start and press again to stop. The text appears in the box without sending: you decide when to send it. If auto-send after dictation is enabled, Loro sends it when you finish dictating. In **Live** you can choose a countdown of up to a few seconds before it is sent.

On the web, dictation uses the browser's speech recognition when available, or the server's recognition (Whisper) otherwise. On Android, it uses the system recognizer or the server's. Words the recognizer commonly gets wrong are corrected with the voice dictionary in Settings.

Some spoken commands are handled by Loro without spending an agent turn, such as "open terminal", "show changes", "open files", or "what's waiting for me". They work in Spanish and English.

#### Spoken replies

- **Auto read aloud (TTS)**: reads each reply aloud when it finishes. On the web, toggle it in the header; on Android, with **Read aloud**.
- **Listen**: reads a specific reply aloud from its action row.
- **Mute voice**: stops reading. On Android, the same button mutes the voice.

The voice and speed are chosen in Settings, under the voice section. Loro's internal parts (memories, proposals, file markers) are not read aloud.

---

### 2.10 Live voice mode

Live is a continuous voice conversation: you speak, the agent replies aloud, and you can keep talking without touching the screen. Open it with the waveform icon in the bottom bar or `Alt+V`. The home screen label is "Live mode"; the screen itself is titled **Loro Live**.

Its parts are:

- **Status**: "Ready to listen" on the web, translated on screen, and the hint "Tap the microphone to talk to Loro". The microphone starts, interrupts, or pauses.
- **Transcript**: what you say appears as **You** and the reply as **Loro**.
- **Pause before sending**: the message is sent after silence. The **Shorter pause** and **Longer pause** buttons adjust the wait time; the range is 1 to 8 seconds, and the default on the web is 4.
- **Countdown**: before sending, Loro counts down. **Cancel** stops it, and **Edit** changes the text before sending.
- **Mute send chime** (send sound) and **Mute response**.
- **Attach photo or camera**: adds an image to the voice message.
- **Close Loro Live**: exits the mode.

Live keeps the screen awake while active. On Android, if the screen locks, the microphone may be cut off and Loro will stop hearing you until you unlock.

Live works best with headphones, because the microphone will not pick up Loro's reply. Without them, you can interrupt the agent by speaking. On Android, when the audio output feeds sound back into the microphone (car Bluetooth, for example), Loro does not interrupt, so it does not hear itself.

While the agent is taking a while, Loro speaks short progress phrases so the line does not stay silent.

---

### 2.11 Conversation states and notices

Each conversation shows a status with an icon, in the list and in the header. On the web, the statuses are:

- **Working**: the agent is working. If you close the app, Loro continues the turn in the background and notifies you when it finishes.
- **Waiting for you**: the agent needs something from you (an answer, a permission, or a choice). This state requires the most attention and appears first.
- **Changes waiting for your approval**: the agent has finished and there are changes that have not reached the project yet (Pending patch). Review them and approve or discard.
- **Ended with a problem**: the turn ended with an error. Loro shows what failed and offers to retry or view the task.
- **Finished**: the turn ended cleanly.
- **Idle**: nothing is in progress.

**In the browser tab** (web) you can also see how the open conversation is going: the title starts with **Working now**, **Needs you**, **Finished**, **Error** or **Out of quota**, and the parrot icon gets a blue, amber, green or red dot. Finished, Error and Out of quota only show if the turn ends while you are on another tab, and go away when you come back.

When the agent finishes with unapproved changes, the conversation shows **Review** and **Approve**. On Android, the changes summary appears as **Changes of the draft**.

Notices appear at the top of the chat or above the text box. Dismiss them with **Close notice** or by swiping them aside. Some offer an action, such as **Another agent**, **Keep going**, or **Continue**.

The **Task running in another conversation** notice means there is an active turn in another chat for the same project. You can jump to it with **Go to its conversation**.

---

### 2.12 System notifications and alerts

#### On the web

If the browser has notification permission, Loro notifies you when a turn finishes while the page is not visible. A pending permission or question can also trigger a notification. The notice closes automatically when you return to the tab. Notifications are turned on in **Settings → Appearance** ("Notices"), and the browser asks for permission.

#### On Android

- **Tasks**: notifies when a task finishes, even if the app is in the background. While the task is running, an ongoing notification is displayed.
- **Decisions**: notifies about pending permissions and questions. The permission notification has **Allow** and **Deny** buttons so you can respond without opening the app.
- If you are already viewing that conversation, it does not notify you about what you have already seen.

Background tracking stops on its own: when you return to the app, when the turn finishes, or after two hours. If the server does not respond for about two minutes, Loro stops tracking the task.

If Android has disabled notifications for Loro, the app lets you know. Notification channels are adjusted in system settings.

---

### 2.13 Keyboard shortcuts and command palette (web)

"Mod" is `⌘` (Cmd) on Mac and `Ctrl` on Windows and Linux. Letters are read by physical key, so they work with any keyboard layout.

Chat:

- `Alt+N`: new conversation.
- `Alt+]` and `Alt+[`: next and previous open conversation.
- `Mod+F`: search in this conversation.
- `Alt+S`: stop the agent.
- `Alt+M`: change model and effort.
- `Alt+V`: open Loro Live.

Navigation:

- `Mod+K`: go to a conversation, project, or file.
- `Alt+P`: open another project.
- `Alt+I`: open Activity.
- `Alt+,`: Settings.

Layout:

- `Alt+B`: show or hide the sidebar.
- `Alt+T`: show or hide the tools panel.
- `Alt+Z`: focus mode (no sidebar or tools).
- `Alt+Shift+D`: compact or normal density.
- `Alt+Shift+L`: light or dark.

Tools:

- `Alt+E`: files.
- `Alt+G`: diffs.
- `Alt+R`: terminal.
- `Alt+W`: preview.
- `Alt+Shift+T`: expand tools.

Help:

- `?`: list of all shortcuts.

Shortcuts can be changed in Settings, in the chat section. If two actions use the same combination, Loro flags it.

In the text box: **Enter** sends, **Shift+Enter** inserts a line break, and `/` opens commands.

#### Command palette

Press `Mod+K` (or the search button in the sidebar). The palette searches by name across:

- **Actions**: new conversation, Settings, switch theme, etc.
- **Conversations**: open or recent.
- **Projects**, tagged "Project".
- **Files** in the project, tagged "File".

Type a few letters and press **Enter**. The arrow keys move the selection.

---

### 2.14 Differences between web and Android

- **Conversation list**: on the web, a sidebar column that collapses and resizes. On Android, a drawer opened from the menu.
- **Conversation menu**: on the web, right-click or long press. On Android, long-press on the row.
- **Split view**: web only, on wide screens.
- **Keyboard shortcuts and palette** (`Mod+K`): web only.
- **Safe mode**: on the web it is a button in the header. On Android, permission requests arrive per action, and Safe mode is changed in **Settings → Security**.
- **Diffs and terminal**: on the web, in the tools panel on the right. On Android, full screen from **Project tools**.
- **Notifications**: on the web, browser notifications. On Android, system notifications with permission buttons.
- **Execution modes**: on the web, Auto, Plan, and Accept Edits. On Android, Plan, Changes, and Auto. The names differ, but the idea is the same.
- **Model and mode**: on the web, a large dialog. On Android, a sheet with agent, model, and mode.

---

### 2.15 If something does not appear

- If you do not see auto-read or Live, check that the browser or app has microphone and audio permissions, and check the voice section in Settings.
- If the list does not update, click **Refresh conversations**. If the connection drops, the connection icon turns amber and the notice offers **Retry**.
- If a slash command does not work, make sure you typed it at the very start of the message.
- If the agent does not respond, check the status: **Waiting for you** means it has a pending question or permission request.

### 2.16 Trusting what the agent says

An agent can say "the tests pass" without having run them, or repeat the same mistake ten times. Loro has several aids so you do not have to believe it blindly.

#### Proof book

When an answer says that **the tests pass**, that **it builds** or that **lint is clean**, a card appears below it, **Proof book · proven: N · not proven: N**. Each claim says which command of that **same turn** proves it, or why you cannot trust it:

- **Proven:** the command ran in this turn and ended well.
- **Failed:** the command ran and failed.
- **Cannot be confirmed:** the command ran in a way that could hide a failure (for example with `|| true`) and its output does not say how it ended. It does not mean that it failed.
- **Only part of it:** only part of it ran (some specific tests, not all of them).
- **Before the last change:** it ran, but files were changed afterwards.
- **Not checked:** nothing ran it in this turn.

It also warns when the tests that ran do not touch the files that changed. If the card is orange, open the command it quotes before taking the work as good.

#### Task contract

In the **+** menu of the text box, **With a contract** turns what you write into **acceptance criteria**. Each criterion has **What has to be true** and the **Command that proves it (exits 0)**. The conversation's engine proposes them; if none can, they start from the project's own checks. You can **Add criterion**, **Remove criterion** and change whatever you want: you approve what has to be true, not how.

When you press **Start with this contract**, after each answer Loro runs those commands in the project (or its copy). If one fails, it asks the agent for a fix, up to three rounds. An approved contract is only valid for that project and that conversation, and approving it from another device needs the remote terminal.

#### Loop detective

If the agent runs the same command, fails the same way again and again and edits files in between, **Looks like it is repeating itself** appears: "The command `…` has failed N times the same way". You decide: **Keep going**, **Change approach** (with **Tell it what to try instead**, the turn restarts with your note) or **Stop**. Loro only tells you: it never stops anything by itself. Turn it on or off in Settings › Automation, "Watch for loops".

#### Content from outside

When a turn reads a web page or uses another party's MCP tool, what it read may carry hidden instructions. From then on, Loro's Git that writes and the project commands **ask you first**, also in automatic mode.

#### Cuts by the maker

If the engine's maker cuts an answer with its safety controls (a refusal from Claude, a "possible cybersecurity risk" from Codex), the turn ends saying so, and that **it is not a Loro failure**, instead of looking finished.

#### Long tasks that carry on after a cut

In a long task the agent writes down where it stands ("Save where long tasks stand", in Automation). If the turn is cut by quota, a restart or a change of model, the next one carries on from there.

#### Background commands

A turn that has already answered but still waits for commands it left running says so: **Waiting for background commands…**, with a **Stop the commands** button. **Stop** asks before ending them, and a queued message says it waits for them to finish.

---
# 3. The Orchestrator

This chapter explains Loro's orchestrator: what it is, when it makes sense to use it, how to set up a team of agents, how to follow their work, and what to do when something gets stuck. The names of buttons, tabs, and texts match what you see on screen. When the web and the Android app behave differently, this is indicated with **On the web** and **On Android**.

If you already use regular chat, it will feel familiar: the orchestrator uses the same bubbles, the same steps, and the same message queue.

---

### 3.1 What the Orchestrator Is

A regular chat talks to a single agent. That agent reads, writes, and executes everything on its own.

The **orchestrator** splits the work across several agents. It works like this:

- There is a **principal agent**. That is who you talk to. It understands your request, decides which parts to do, hands out tasks, and summarizes the result for you at the end.
- There are one or more **executors**. These are agents on a team that the principal can use. Each executor receives a specific **task** (a task with its instructions), works on the project, and returns a **report**.
- Optionally, there is a **final reviewer**: a read-only agent that reads the change before the final response reaches you. Whenever possible, it uses a different engine from the one that wrote the code.

Loro handles everything in between: it chooses which executor does each task based on its skills, cost, and quota; launches it; collects the report; runs the check if you asked for one; and notifies you when something needs your decision.

From the outside, an orchestration is just **another conversation**. In the conversation list it appears like any other, with the **Orchestrator** chip in the engine selector (On the web) or as an engine inside the model and mode selector (on Android). What changes is what you see inside: tasks, status of each executor, and decision cards.

![The orchestrator with two executors](screenshots/08-orchestrator.png)

#### Difference from subagents

Some engines can launch subagents within a single chat. The orchestrator is different: executors are **agents on the team that you configure**, with their own engine, model, skills, and quota, and each task is recorded with its report, its files, and its cost. If you only want an agent to do one quick thing, a regular chat is enough.

---

### 3.2 When to Use It and When Not To

**Use it when:**

- The task has **independent parts** that can be done at the same time (for example, three screens that do not touch each other). With "Work in parallel", each part runs in its own Git working copy and Loro merges them at the end.
- You want a **second opinion** on a design or a change before touching anything. That is **Second opinion** mode.
- You want to **compare** two or three different approaches and pick one. That is **Several versions** mode.
- You want a **different engine to review** what another one wrote. That is what **Final review**, enabled in settings, and **Committee**, which asks two executors for their opinion at the same time, are for.
- A long task should not block the chat: with **In the background**, the principal replies right away and notifies you when the executors finish.
- One engine runs out of quota mid-task and you want another to continue from the actual state.

**Do not use it when:**

- The question is short or the change is a single line. An orchestrator costs more: each task is a full turn of another agent, and the principal rereads its conversation on every reply. In a regular chat, the cost is much lower.
- The task is sequential and depends on a single file. Multiple executors on the same file get in each other's way; the orchestrator prevents this with scopes (see 3.8), but the result is slower and more expensive than a single agent.
- You do not have Git in the project. Working in parallel and in the background requires Git.

> Rule of thumb: if at the start of the conversation you can say "this is three things that don't step on each other," the orchestrator pays off. If not, use a regular chat.

---

### 3.3 Before You Start

You need:

1. **At least one installed and signed-in engine** (Claude Code, Codex CLI, Antigravity, or OpenCode). One is enough for the principal, but to split work across different engines you need two or more.
2. **A project with a working folder.** Working copies are created from it.
3. **Git in the project** if you want parallel work, background work, or multiple versions. Without Git, the orchestrator runs serially: one task at a time.

If something is missing, the orchestrator itself tells you. For example, "Several versions" requires executors from two different engines available right now, and if they are not, the button tells you without launching anything.

---

### 3.4 Creating an Orchestration

There are two steps: **configure** the team once, and **start** a conversation with it.

#### Step 1: configure the team

**On the web:**

1. In the conversation bar, click **Set up orchestrator** (with the parrot icon; on narrow screens only the icon is shown). If the orchestrator has pending suggestions, an orchestrator suggestions icon also appears next to it.
2. The **Orchestrator settings** screen opens. It has these sections, from top to bottom: **Profile**, **Principal agent**, **Team**, **How it works**, and **Advanced**.

**On Android:**

1. Open **Set up orchestrator** from the orchestrator bar.
2. You will see the same sections, under the title **Orchestrator settings**.

The fastest way is **Start from a template**. A template fills in the entire profile at once. The ones that appear depend on the engines you have installed:

| Template | What it is for |
|---|---|
| **Quick and cheap** | Simple tasks. Lightweight executors and low cost. |
| **Only Claude** | Only if you have Claude Code installed. The entire team is Claude. |
| **Mix of engines** | Splits work across different engines by skill and quota. |
| **Highest quality** | More capable executors and final review enabled. |
| **Free** | The principal chooses who does each task. No skill scoring or permission checks. |

A template **replaces what is on screen**. Nothing is saved until you press **Save**. If you already had a profile, press **Duplicate** first so you do not lose it.

![Orchestrator settings: profile and templates](screenshots/guia/orquestador-ajustes.png)

#### Step 2: choose the principal

The **principal agent** is the one that talks to you. In the **Principal agent** section you choose:

- The **engine** (for example Claude Code or Codex CLI), on cards.
- The **model**. If you leave it on "Engine default", the engine's default model is used.
- The **effort**, if the engine supports it.

By default, the principal is the first installed engine in this order: Claude Code, Codex CLI, Antigravity, and OpenCode.

Below that appears the principal's quota (see 3.13). If its known quota is below the reserve, Loro tries to switch engines (if you have that configured) or warns you before starting the turn.

#### Step 3: start the conversation

1. Open a new conversation.
2. **On the web**, choose **Orchestrator** in the engine selector. **On Android**, choose it in the model and mode selector.
3. Type your request in the text box and send it. You can dictate it, just like in any chat.

From that moment on, the conversation is an orchestration. The principal reads your request, decides whether to delegate, and if it does, task cards start to appear.

> An orchestration **does not freeze its profile**. If you change the team, the change takes effect on the next turn. If you change the principal's engine, Loro asks for your confirmation before continuing, because the conversation will continue with another agent and what happened so far will be summarized.

---

### 3.5 The Team

The **Team** section of settings lists the executors. You can have **up to six**. Each one is a card with its details.

#### What is in each executor

- **Engine and model.** Same as the principal, with effort if the engine supports it.
- **Role.** Choose one of three, which fills in a starting skills table:
  - **For simple tasks**: low cost; good at simple code, commands, and documentation.
  - **For everything**: normal cost; equally good across all areas.
  - **For complex tasks**: high cost; good at complex code, review, and refactoring.
- **Aptitudes.** A number from 1 to 5 per area. 1 is little experience, 3 is normal, and 5 is a specialty. The areas are: simple code, complex code, commands, tests, documentation, research, and refactoring, plus review and interface.
- **Cost.** Cheap, Normal, or Expensive. It factors into the score Loro uses to pick an executor: at equal skill, the cheaper executor weighs more (depending on the priority you choose, see 3.6).
- **Capabilities.** What the executor can do in the project: **Run commands**, **Build and test**, **Use local tools**, **Use the browser**, **Network access**, **Install and deploy**, and **Publish changes**. Each one can be set to **Yes**, **No**, or **Not known**.
- **Tags and notes.** Tags are entered comma-separated, and notes are free text (for example, "very good at Android interfaces"). The principal reads the notes when delegating.
- **Default.** There can only be one. This is the executor used when the principal does not ask for a specific one.
- **Own quota reserve.** "Do not delegate below (%)". If the executor drops below that percentage, it does not receive tasks.

To add one, press **Add executor** (the team supports up to six). To remove it, press **Remove**. The change applies from the orchestrator's next turn; in the live view, an executor no longer in the team still appears with what it did.

#### Skills and suggestions

Skills do not change on their own. Loro looks at how each executor's tasks turned out and, when there are enough ratings (at least five), it can **suggest** raising or lowering a skill. A suggestion appears on screen with the orchestrator suggestions icon ("Orchestrator suggestions"), and you decide whether to apply or dismiss it. If you dismiss it, it will not appear again until there is more data.

You give ratings with the thumbs up or thumbs down on each task. The principal also rates the reports it reads as **good**, **fair**, or **poor**. Your ratings count double.

#### Inferred capabilities

Some capabilities Loro does not know until it tries them. If an executor is in **read-only mode**, Loro infers that it cannot build, install, or publish. Anything marked unknown is **tested before the first task that needs it**. That way you do not have to mark everything by hand.

---

### 3.6 Profile and Settings

#### The profile

A **profile** is a complete named set of settings (principal, team, and options). You can have several and switch between them.

- **New**: creates a profile from scratch.
- **Duplicate**: copies the active profile. Useful for testing a change without losing the previous one.
- **Rename**: changes the name (up to 60 characters).
- **Delete profile**: removes the profile. At least one must remain.
- **Save as new profile**: appears when an agent proposes a profile. Accept or discard the proposal.

Loro keeps the **latest versions** of the profile (up to ten). You can **restore** a previous version, and the restore is also recorded as a new version. That way you never lose the previous state.

If you edit the profile file by hand outside Loro, Loro detects it and warns you that **the profile was changed outside Loro**. It keeps using it until you confirm the change.

#### How it works: the toggles

In the **How it works** section there are six toggles. They only appear when the profile has executors.

| Toggle | What it does | Effect when enabled |
|---|---|---|
| **Work in parallel** | Allows tasks at the same time, each in its own Git working copy. | Sets "Tasks at once" to 2. You can raise it up to 5. |
| **Final review** | A read-only reviewer reads the change before the final response. | Costs one more round. Uses another engine if the team has one. |
| **In the background** | The principal hands off the work and replies to you right away. | Notifies you when the executors finish. Requires Git. |
| **Show plan before delegating** | The principal shows the plan and waits for your "Go ahead". | Nothing is delegated until you approve it. Costs one more turn. |
| **Choose by skills** | Loro scores each executor by skill, cost, and quota. | May give the task to a different executor than the one the principal asked for. |
| **Check permissions** | Loro skips executors without the capabilities the task needs. | Off: the executor tries it without checking first. |

Two things do not change even if you turn a toggle off: **Install and deploy** and **Publish changes** remain protected and are only allowed if you explicitly confirm them; and permissions requested by the engine itself still come to you.

#### "Free" mode

**Free** is a template with two toggles turned off: **Choose by skills** and **Check permissions**. With it:

- The principal decides who does each task. Loro only checks that the executor is available and has quota.
- There is no scoring or filtering by skill.
- What remains protected: **deploying** and **publishing**, which always require your "yes".

Use it when you trust the principal and want it to decide everything.

#### Priority

Three options that tell Loro how to weigh skill against cost:

- **Quality**: ignores cost. Skill rules.
- **Balance**: weighs skill, cost, and quota. This is the default option.
- **Savings**: prefers lightweight models.

#### Save quota for me

Reserves a percentage of each engine's quota so the orchestrator does not spend it all:

- **Nothing**: no reserve (0%).
- **A little**: 15%.
- **Plenty**: 30%.

An engine below the reserve does not receive tasks. If Loro does not know an engine's quota, the reserve **never blocks**. This option overrides per-executor reserves.

#### Maximum team permission

Limits what executors can do:

- **Read only**: no executor edits.
- **Like the principal**: no executor has more permission than the principal.
- **Each executor**: each one with its own permission.

If the principal is read-only but you leave **Each executor**, the screen warns you: "The principal is read only, but its executors can edit." Choose **Like the principal** to prevent it.

#### Maximum rounds per request

From 1 to 6. This is how many times the principal can delegate again within a single turn from you. With more rounds, the principal can fix what goes wrong, but it also spends more.

#### Concurrent tasks

Appears only if **Work in parallel** is enabled. From 2 to 5. This is how many tasks can run at the same time.

#### If an agent runs out of quota

Two options:

- **Tell me**: Loro tells you that the engine has run out of quota and you decide whether to switch agents.
- **Use backup engines**: the next agent continues the task and checks the actual state of the project first. You can leave backups on **Automatic** (installed engines with quota, from cheapest to most expensive) or **Chosen by me**.

With **Use backup engines**, switching agents happens automatically. With **Tell me**, it never happens without you.

#### Quota caps

In **Advanced** there are two limits, as a percentage of quota (0 = no cap):

- **Cap per task (% of quota)**: if a task spends that percentage of its engine's window, Loro stops it. The principal receives the failure with its cause, and the agent is not switched for this.
- **Cap per orchestration (% of quota)**: when a conversation spends that share of an engine, no more tasks are given to that engine.

Both are turned off by default.

#### What each agent receives

In **Advanced** you also decide what information each agent in the orchestration receives. There are three settings:

- **Memories and skills**: **All of them**, **Only memories**, **Only titles**, or **Nothing**. This is the knowledge Loro shares across all engines.
- **Loro tools**: **All of them**, **Only the ones that read**, or **None**. These are the `loro_*` tools the agent can call, for example to ask a question or leave a note on the board.
- **Team details**: **Team detail on** or **disabled**. When enabled, the principal reads each executor's skills and notes when delegating. That is what lets it choose well. When disabled, it delegates with less information.

These settings can be set per profile or per conversation, just like the rest of Loro's configuration.

---

### 3.7 How the Principal Delegates and What You See

When the principal decides to delegate, it does not do it by magic: it writes concrete tasks, and Loro validates them against the profile before launching anything. Only then does an executor's job begin. What you see depends on whether the task is regular, parallel, or in the background.

#### Task cards

Each task appears as a **card** with:

- The **executor** doing it, with its engine and model.
- The **area** and **difficulty** (low, medium, or high).
- Whether the task **writes** to the project or is read-only.
- Its **scope**: the files the task is allowed to touch.
- The **reason** for the choice. If the principal asked for a specific executor and Loro switched to another, the reason says so.
- The **status**.

Click the card to see the **full instruction** ("Full instruction"), with its instruction, check, and restrictions.

#### The statuses

These are the labels you see, in approximate order of a task's lifecycle:

| Status (what you see) | What it means |
|---|---|
| **Planned** | The plan includes it, but it has not started yet (with "Show plan"). |
| **Queued** | Waiting for the project folder to become free. |
| **Task not started** | Another task it depends on finished badly, so this one does not start. |
| **Running** | The executor is working. |
| **Waiting for your answer** | The executor has asked you a question. |
| **Waiting for your permission** | The executor is requesting permission for an action. |
| **Waiting for quota** | The engine has no quota right now. |
| **Done** | Finished and the report says it is done. |
| **Done with problems** / **With problems** | Finished, but the check did not pass or the report says so. |
| **Not done** | The executor could not complete the task. |
| **Failed** | An unrecoverable error occurred. |
| **Stopped** / **Stopped by you** | You stopped it (see 3.12). |

The list above shows the labels you see on the web. Android uses the same statuses, with similar labels.

#### The report

When finished, the executor writes a **report** with these sections:

- **Changes**: what changed and where.
- **Commands**: the commands it ran and their output.
- **Pending**: what it did not do.
- **Risks**: what might fail.
- **Status**: done, done with issues, or unfinished.

The principal reads the report, and you can read all of it in the task view ("Full report"). If the report is very long, what the principal sees is truncated, but the full text is saved.

Loro also sees the **files the executor changed**, and checks whether they fall outside the scope the task declared. If a file is out of scope, the **Files outside the scope** warning appears.

#### The check

A task can include a **check**: the command that should be run to verify the work. For example, `npm test`.

There are two things worth knowing:

1. **The executor must paste the real output** of the command into its report. If it does not, its status drops to "Done with problems".
2. **Loro re-runs the check on its own** after the report. It only accepts `test`, `lint`, or `build`, using the command Loro detects in your project. It does not execute arbitrary text. If the check does not match, Loro tells you with "It did not run".

The result appears on the card as **Check**, or as **Not checked** if none was requested. Trust Loro's check more than the report's text.

#### Runs

A **batch** is everything triggered by one message from you: the principal's turn, its tasks, and their reports. They are in the **Batches** button on the bar (with the count in parentheses: "Runs (3)"). On the web, the list opens with **the most recent run at the top**.

Each run shows:

- Its duration.
- How many agents worked at the same time.
- The tokens and quota it spent.
- How its changes landed: **automatically** (Loro applied them to the project) or **manually** (they stayed in a patch you need to apply).

It is the fastest way to see whether the team paid off compared to a regular chat.

#### What you see on Android

On Android the view is similar, but more compact:

- The orchestrator bar shows a **status line** and, below it, the **background tasks** ("Background executors") with their elapsed time.
- A task waiting for your permission appears as **Waiting for your permission**, with the reply button.
- A running task has **View task** and **Stop** (see 3.12).
- In the composer box, the model pill shows only the **principal's** engine and model so they do not get cut off. Tapping it opens the team's **quota** (see 3.13).

<img src="screenshots/guia/orquestador-movil.png" width="260" alt="The orchestrator on Android: assignments and bar buttons">

---

### 3.8 Working Copies and Pending Patches

When two or more tasks run at the same time, they cannot touch the same spot in the project at once. That is why each parallel task works in its **working copy**: a separate folder, created with Git, starting from your project's current state (both committed and uncommitted changes).

#### How a copy is created

- The copy is created from your project at that moment. If you have uncommitted changes, the copy includes them.
- Files the copy needs to build (for example `.env` or `node_modules`) are copied if the project declares them in its `.worktreeinclude` file. If they are not declared, the copy may fail to build at first. That is worth checking in projects with ignored files.
- If the project's branch is open in another folder, the copy **cannot commit** to that branch. In that case it leaves the changes uncommitted, and the report says so.

#### How changes are merged

When finished, Loro merges each copy into the project, **one at a time**:

1. Whatever falls inside the task's **scope** goes in if it applies cleanly.
2. Whatever falls **outside** the scope goes in only if it does not conflict with another task still running or with your uncommitted changes.
3. The executor's commits land on the branch if there are no conflicts. If there are, its changes land as uncommitted changes, and the report explains why.
4. If a file conflicts, Loro tries a **three-way merge** on that file. Anything still conflicting is **not forced**.
5. If a task failed or you stopped it, **nothing is applied**: everything is kept as a patch.

Loro **never pushes** anything to the remote (no `push`).

#### Scope

Each task declares the **files or folders** it is allowed to touch: its **scope**. It serves three purposes:

- Two tasks only run at the same time if their scopes **do not overlap**. If they overlap (for example, `web` and `web/static`), the second waits or runs serially. You will see the notice on the card.
- If a task changes files outside its scope, the **Files outside the scope** warning appears.
- A task **without a scope** does not run at the same time as another one that does declare a scope.

Broad scopes covering entire folders also trigger a warning, because they are easy to overlap accidentally.

#### Pending patches

A **pending patch** is changes from a task that **did not make it** into the project. They are saved in a file inside the orchestration folder, and the project **does not have them** until someone applies them.

When that happens, the task report says:

- Which files went in.
- Which files stayed in the patch.
- The exact command to apply it manually, if needed.

On the web, the task shows **Changes kept in a patch.** and the patch path (**Patch kept in {}**). The buttons you have are **Apply** and **Discard**. Apply puts the patch into the project; Discard deletes it. On Android, the same thing appears as **Changes waiting for your approval**, with **Approve** or **Discard changes**.

When the patch only contains **conflicts** (and nothing else is missing), the task counts as finished, but its conflicting changes wait in the patch. That status does unblock tasks that depend on it, but the patch remains unapplied until you apply it.

Conflicts are not resolved automatically. They are saved in a folder with three versions of each file: the base, the executor's, and the current project version. You can resolve them by hand or assign the task again.

> Pitfall: a pending patch is not applied. The rest of the project does not have that change, even though the task shows as finished. Before assuming something is done, check whether there are pending patches in the run.

#### Truncated diff

When a change is very large, the diff view is truncated. The full diff remains in the working copy until you open it or choose what to do. You can **View difference** and **View full screen**.

---

### 3.9 Questions and Permissions

During a task, something may come up that needs your decision. There are three types.

#### Team questions

An executor **does not ask you directly** except in very specific cases. It first checks with the principal, who can decide most things. If the principal cannot decide either (for example, because the decision is irreversible or changes product behavior), it creates a **card for you**.

The card appears in the conversation with the text **Question for you** or **The team asks you**, and the bar shows **Waiting for your answer**. You have these options:

- **Reply**: choose one of the options the executor proposed (up to four).
- **Write my answer**: type your own.
- **Ignore**: dismiss the question. The affected part is left undone and the report says so.

If you do not reply, the executor waits up to **ten minutes**. After that time, that part is left undone, and the executor decides whatever it can with the safest option. It records this as a decision to review (see "Decisions without an answer" below).

Meanwhile, the executor continues with other parts of the task, so not everything stops.

#### Executor permissions

If the executor wants to do something that requires permission (for example, running a command that is not pre-approved), the request **comes to you**, not to the principal. It appears as a card with **Waiting for your permission**, and you can **Approve** or **Reject**.

- If nobody replies within **three minutes**, Loro **denies** the request. The executor receives the reason and continues without that action, instead of hanging.
- When the engine gives no title to what it asks, the card is called **Confirm action**.
- By voice, approving a permission requires an explicit word. A bare "yes" is not enough.

A **principal** permission in the background works differently: if nobody answers within three minutes, the work is canceled and stays in **Waiting for your permission** for you to resume.

#### The team board

Executors can leave **notes** for each other, for example "I changed this signature, don't touch that file". That is the **team board**. You see it as **Team board notes** and, on the web, in the **Team** tab of the right panel (**Team conversation**). You do not reply to the board: you only read it.

#### Unanswered decisions

When an executor decides something without anyone answering it, it logs the decision. That decision appears as **Pending review** until the principal reviews it against the code and closes it (then it becomes **Decision reviewed**). It is normal for a report to start with a list of decisions the principal must review.

---

### 3.10 Plans

If you enable **Show plan before delegating**, the principal does not run anything as soon as it receives your request. First it reads the project without changing anything, and shows you a **plan**.

The plan shows, for each task:

- What it does and which **step** it is in.
- Which executor would do it right now, and its engine.
- Whether any tasks wait on others (`after`), which go in a later step.
- The estimated **rounds**.

Tasks in the same step run at the same time if they can (non-overlapping scopes and parallel enabled). The next step starts when the previous one finishes.

#### Responding to the plan

- **Go ahead**: approves the plan as is. The principal runs it without adding or removing tasks.
- **Change the plan**: write a regular message with the changes. The principal redoes the plan and shows it to you again.
- **Cancel**: cancels the plan. Nothing is executed.

A plan approved twice executes **only once**. The statuses you see are **Plan approved**, **Plan changed**, and **Plan cancelled**.

The plan costs one extra turn of the principal, so use it when the task has many parts or when you want to see the breakdown before quota is spent.

---

### 3.11 Quick Modes: Second opinion, Committee, and Several versions

These three modes are on the orchestrator bar as icon buttons. You do not need to write a special prompt: press the button, type the question or task, and Loro prepares the turn.

On the web, the three buttons are **Second opinion**, **Committee**, and **Several versions**. On Android they are on the same orchestrator bar, with the same names. “Several versions” first asks for a confirmation, with who makes each one and what it costs.

#### Second opinion

An agent from a **different engine** than the principal answers your question. It is **read-only**: nobody edits anything.

- You need at least one executor from a different engine than the principal.
- The principal delegates **only once**.
- Use it when you want someone to review a design, a decision, or an explanation before touching the code.

#### Committee

Two executors from **different engines** answer the **same question**, each without seeing the other's answer. Then the principal summarizes both opinions.

- You need executors from at least two different engines.
- It is also read-only.
- Use it when you want to contrast a decision with two independent judgments.

#### Several versions

**Several versions** asks two or three executors from **different engines** for the **same task**. Each one does it in its own working copy, on its own branch. To choose:

1. Press **Several versions**. Choose **How many versions** (2 or 3).
2. Type the task each version has to do. All of them receive that same text.
3. Before launching anything, you see **who would do each version right now** and how much quota each engine has left.
4. When finished, a read-only reviewer compares the changes and **recommends** one. If it does not recommend any, it says: "The reviewer did not recommend any. You decide."
5. You decide:
   - **Compare versions** to view them side by side.
   - **Apply this one** to keep one. That one goes into the project like a normal task, and the others become patches.
   - **Discard all** to keep none of them. All of them become patches and their working copies are deleted.

Versions are **never merged automatically**. Until you choose, they stay pending, and the decision is recorded, so if the app disconnects halfway through, you do not lose the work.

> Pitfall: "Several versions" is not a shortcut to finish a task faster. It spends quota from two or three engines. Use it when choosing between approaches matters more than the cost.

---

### 3.12 Stopping a task

You can stop **a single task** without stopping the rest of the orchestration.

**On the web:** on the task card, press **Stop this task**. **Stop this task?** opens with an optional **Reason (optional)** field. Confirm with **Stop**.

**On Android:** in the list of running tasks, press **Stop** on the task. The same dialog appears, **Stop this task?**.

What happens next:

- The executor's process is terminated and the task is marked **Stopped by you**.
- The principal receives your reason, so it does not just launch the same thing again. It decides what to do next.
- If the task was parallel, its changes are **not applied**: they remain in a patch for you to inspect.
- Stopping **does not switch agents**: there is no handoff, because stopping was your decision and not an engine failure.

There is a point of no return. Once Loro has already started **merging** that task's changes into the project, it can no longer be stopped. If the task already has a report or is no longer running, the app tells you with **This task already ended.**

If stopping fails, you will see **Could not stop the task. Try again.**

> To stop the **entire** orchestration, not just one task, use the stop button in the composer box while the principal is working. If there are background tasks, Loro warns you that they will also be stopped (on Android: "The other N task(s) running in the background will also be stopped").

---

### 3.13 Quotas, Handoffs, and Long Conversations

#### Viewing quota

Every agent in the orchestration has a quota: what percentage remains in the usage window its engine applies, and when it resets.

**On the web:** click the **model pill** in the conversation bar. The **Quota** panel opens with the principal and each executor. If two participants share the same quota, they only appear once. A ⚠ next to the name indicates that it is **below its reserve**.

**On Android:** tap the model pill in the composer box. The quota dialog opens with the same rows.

If Loro has no quota data for an agent, it says so (**No quota data**). With unknown data, the reserve **never blocks**: Loro cannot know whether quota remains, so it does not hold anyone back for that reason.

#### What happens when an agent runs out of quota

It depends on the **If an agent runs out of quota** option (see 3.6):

- **Tell me**: Loro notifies you and does not move the task to another agent without asking. You decide whether to wait, run it with another agent, or do it yourself.
- **Use backup engines**: Loro looks for the next executor on the team, or a backup engine, and launches the task again. If the failed attempt had touched files, the new task receives instructions to **check the actual state** of the project before repeating anything. That way already-completed work is not duplicated.

In both cases, the new attempt is a task that follows the previous one. The attempt number increases each time it switches agents.

A **quota cap** is different: if a task spends more than you allowed, Loro stops it with the reason **Stopped by the quota budget**. That does **not** switch agents. The principal receives the failure and decides.

#### When the principal runs out of quota

If the principal runs out of quota or its session expires in the middle of a turn, Loro attempts a **handoff**: another backup engine continues the conversation. The new principal receives a summary of what happened, and its first instruction is to **check the actual state of the folder** before claiming anything.

If no backup engine is available, the turn stops with a notice. You decide what to do.

> If you change the profile's principal to another engine, the conversation would continue with it using a summary. Loro asks for confirmation first (**Change the principal?**).

#### Continue with another agent

If you want to hand a conversation's work over to another engine **manually**, use **Continue with another agent**. Before sending anything, Loro prepares a **package** from the source conversation and shows it to you to review. Sensitive data (keys, tokens, personal paths) appears **redacted**. If the package contains unredacted sensitive data, Loro does not start the orchestration and asks you for a fresh preview.

You have two distinct choices: **I decide whether to continue with another agent** (what the notify option does) and **Use backup engines** (what automatic switching does).

![Continue with another agent, with the summary to review](screenshots/06-handoff.png)

#### The principal's long conversation

Every turn, the principal rereads its entire conversation. As it gets long, each turn costs more. Loro warns you with **Long conversation** ("The principal is already at X tokens and rereads them on every turn"). You have two ways out:

- **Compact**: asks the engine to summarize its own conversation. Only works on engines that support it.
- **Continue in a new conversation**: starts a new principal conversation with a summary and the list of recent tasks.

Neither runs **while tasks are in progress** without you knowing. If there are any, Loro asks **Compact with tasks working?** or **New conversation with tasks working?**, and explains that the reports from those tasks will arrive in the compacted or new conversation.

There is an option for Loro to do this automatically: **Compact only at the end of each batch**. When the principal finishes a turn with no background tasks and its conversation is long, the next turn starts with a summary. If you leave it off, it only warns you.

---

### 3.14 Shared Message Queue (Mobile and Web)

The message queue is **the same** on the web and on Android. If you send something from your phone while the web has an orchestration running, the message enters the same queue and you see it on both.

#### What happens when you send

- If the project folder is free, the message goes out **immediately**.
- If it is busy, the message stays **Queued**: "Queued: it goes out when the project is free." It sends automatically as soon as it is free.
- A message to an orchestration that does not exist **is not queued**: it starts a new orchestration with its first turn.

#### When an orchestration is working

If you send a message while the orchestrator is working, Loro gives you options, because the message could stop the work:

- **Wait in the queue** (the message waits until the folder is free).
- **Continue in a copy** (the message is handled in a separate copy alongside the work in progress, without stopping anything. Inside that copy, the reply can only read; it does not modify project files).
- **Stop and send** (stops the orchestration and sends your message). It asks for confirmation because it stops the work in progress.

After **Stop** or after an error, anything waiting on that folder waits for your decision. If the queue stopped because of **quota**, it resumes automatically when quota is available again.

---

### 3.15 Background, Following, and Reconnecting

#### Background work

Enable **In the background** so the principal replies to you **right away**. The principal hands off the work, and you can keep writing to it while the executors finish.

- Work in progress appears as **Working in the background** (web) or **Executors in the background** (Android), with each one's elapsed time.
- When all of them finish, the report **comes back automatically** to the principal, which summarizes it in a new reply.
- If the project is busy at that moment, Loro retries for **30 minutes**. If the principal does not start, it tries three times.
- If none of that works, the report stays in **Waiting for you** with the reason. Press **Deliver now** to try manually. Once delivered, **Delivered** appears.

You need Git for background work.

> Pitfall: if the server restarts, tasks that **were in progress are not resumed**. Already-finished reports do survive and appear in **Waiting for you**. A half-finished task has to be requested again.

#### Following an orchestration

You can close the app or lock your phone. The agents **keep working on your computer** in the meantime.

When you come back:

- **On the web**: if the connection dropped, you will see **The connection dropped. Open the conversation to reattach.** Open the conversation and the view shows what happened, starting from where it left off.
- **On Android**: the app shows **Reconnecting…** and, if it does not recover on its own, the **Reconnect** button. Reconnecting restores the orchestration's state: the principal, the tasks, and the report.

If the work already finished while you were away, you will see it in the conversation with its full report.

---

### 3.16 Costs, Reports, and Exporting

#### Costs

Every run and every orchestration has a **cost**: tokens (what was processed) and quota (how much of each engine's window it used). You will see it in:

- The **Batches** panel, with tokens and quota per run (see 3.7).
- The orchestration view, with **Cost**: total, by principal, by executor, and by task.
- The principal's **team queries** separately, and the **final review** separately from the tasks.

Quota is **approximate**. It is measured as the percentage drop between two readings of the same window. If the readings are not comparable (for example, the quota was unknown), that part is not counted.

Older orchestrations do not have all quota data. In that case you will see tokens, but not always quota.

#### Timeline and diagram

The orchestration view includes a **Timeline** (every event in order) and an execution **Diagram**, with one row per event and tasks numbered in delegation order (#1, #2…). If a task waits for another, the diagram says so ("waits for #2").

#### Exporting

**On the web:**

- **Export report**: generates an HTML report that you can **print to PDF** from the browser. It includes the cost, timeline, unanswered decisions, and diagram, along with the full text of every task and report.
- **Download diagram (SVG)**: just the diagram, as an image.

**On Android:** the live view lets you export the report in the same two formats (HTML and SVG). It is in the **Export report** button of the header.

Before exporting, Loro redacts secrets, the API token, and the home folder from all texts.

> Do not confuse this report with **Export .md**, which exports a regular conversation to Markdown.

---

### 3.17 Three Step-by-Step Examples

#### Example 1: a task with three independent parts (On Android)

You want to add three things that do not touch each other: a settings screen, documentation for an endpoint, and tests for another module.

1. **Set up the team.** Open **Set up orchestrator** and press **Start from a template** → **Mix of engines**. Enable **Work in parallel**. **Tasks at once** defaults to 2; raise it to 3 so all three parts run at the same time.
2. **Review the team.** In **Team**, verify that there are executors from at least two engines and that the default is the one you want. Press **Save**.
3. **Start the conversation.** Choose **Orchestrator** in the model and mode selector. Write the request in three parts, one per line, and send it.
4. **Follow progress.** The principal hands out three tasks. On the bar, all three appear as **Running**, each with its executor. Press **View task** to see what it is doing.
5. **Review the reports.** When they finish, the principal replies with a summary. Each task has its **Status** and its **Check**. If any says **With problems**, read it before assuming anything.
6. **Check patches.** If a card says **Changes kept in a patch**, those changes are not in the project. Press **Approve** or **Discard changes** as appropriate.
7. **Check the project.** Build and test yourself, or ask for the check. Look at **Batches** to see how much it cost.

#### Example 2: a second opinion before touching anything (On the web)

You are unsure whether to store a cache on the server or on the client, and you want an opinion before changing code.

1. Open the orchestration conversation.
2. Press **Second opinion** on the orchestrator bar.
3. Type the question: "Should we store this cache on the server or on the client, given these requirements?" Send it.
4. An executor from a **different engine** than the principal replies. It is **read-only**: it does not touch files.
5. The principal summarizes the answer for you. If the opinion convinces you, write the change request in the same conversation or in a regular chat.

Nothing in the project changes in this flow. If you ask for the change afterward, that is a new task.

#### Example 3: an engine runs out of quota mid-task (On the web)

You requested a large refactor. Halfway through, the Codex CLI executor runs out of quota.

1. **Beforehand**, in **Orchestrator settings** → **Advanced**, you left **If an agent runs out of quota** on **Use backup engines**, with **Automatic**.
2. **What you see**: the task card changes to **Waiting for quota**, and then a new attempt appears. Loro launches it with another executor or backup engine, and tells it to **check the actual state** before repeating changes.
3. **What you check**: read the report from the new attempt. Check in **Files** what changed and whether there is a **pending patch**.
4. **If you prefer to decide yourself** (**Tell me** option): when Loro notifies you, you can wait for quota to return, or use **Continue with another agent**. Review the package it shows you (with secrets redacted) and confirm.

---

### 3.18 What the Orchestrator Does Not Do

- **It does not push anything to the remote.** It does not run `push`; changes stay in your copy of the project.
- **It does not apply patches on its own.** A pending patch waits for you to apply it.
- **It does not resume tasks after a restart.** Those that were in progress must be requested again.
- **It does not run free-form checks.** Only `test`, `lint`, or `build`, with the command Loro detects in your project.
- **It does not freeze the profile.** A configuration change takes effect on the next turn.
- **It does not decide sensitive actions for you.** **Install and deploy** and **Publish changes** always need your confirmation, even in **Free** mode.
- **It does not count quota with exact precision.** Cost and quota are approximate.

---

---
# 4. Projects and tools

A **project** is the folder on the computer where the agent works: normally your code, with its Git history. Loro does not keep a copy of your projects; the agent works directly inside the folder you opened.

Around each project you have a set of tools: the file explorer, change review, Git, the terminal, preview, artifacts, scheduled tasks, activity, and notifications. This chapter explains them one by one.

Names in quotes are the ones you see on screen. Almost everything described here works the same on the web and on Android; when it does not, I say so.

### 4.1 Projects

#### Opening a project

- **On the web:** in the sidebar, click "Add project folder". You can type the full path or choose the folder in the browser. If you switch projects later, the active project selector lets you pick another one.
- **On Android:** the active project is changed in the side drawer; the "Change project" button of an empty chat opens it. Only projects known to the server appear.
- Loro remembers the last folders you used (up to 12), so you can return to them without searching.
- The following cannot be opened as a project: the root of the disk, your home folder (your user folder), or the protected folders listed below. If you try, Loro rejects it.

#### Which folders Loro sees

Loro does not show your entire disk. It sees these folders:

- **Project folders.** In Settings, under the "Projects and work" section, there is the "Project folders" area. Each subfolder of those folders appears as a project in the list. If you have not configured any, Loro uses the standard Mac folders that exist (`~/proyectos`, `~/Projects`, `~/Developer`) or, if none exist, your home folder, but only as a starting point and never as a project.
- **Shared folders.** These are projects where several conversations work in the same folder at once, instead of each getting its own copy. You choose it in **Settings → Security → "Share the project folder"**, on the web.
- **Projects you open manually**, even if they are not inside those folders.
- **Where the agent starts if you do not choose a project.** In the same section there is a line that says "Where the agent starts working if you do not pick a project".

If you rename or move a project folder, conversations that were open in it can no longer find their folder, and every message fails with a notice saying the working folder does not exist. Add the project again at its new folder and continue.

#### What Loro does not see, and why

- **Hidden files and folders** (those starting with a dot). The explorer does not show them unless you turn on "Show hidden files".
- **Links that point outside the project.** Loro does not show or follow them.
- **Protected paths.** These are locations that Loro never shows or hands over to the chat, even if the agent asks for them: SSH keys, credentials for AWS, Azure, Google Cloud, GitHub CLI, npm, and PyPI, `.env` files, tokens for each engine, Git credentials, shell startup files (such as `.zshrc`), and the Mac keychain, messages, and cookies. They do not appear in the explorer either.
- **Loro's data folder**, except for the folders where agents work (working copies and worktrees).
- **macOS folders without permission.** If the project is in Documents, Desktop, iCloud, or an external drive, macOS may prevent Loro from reading it. In that case, in Settings, under the "Security" section, you must grant "Full Disk Access" to Loro.

#### Per-project permissions

Loro does not have a per-project permission table where you check what the agent can do in each one. What does depend on the project is the following:

- **Which folder the agent works in.** The project's, and Loro only opens the ones you gave it. The engine, however, runs with your permissions: for the system to keep it from leaving that folder, turn on "System limits" (**Settings → Security**).
- **Project secrets** (next subsection).
- **The Orchestrator profile for that project.** Each project's option says "They only affect this project. General uses the setting above".
- **Saved project commands** and its actions file, `.loro.json`.
- **The message Queue**, which can be paused per project.

Safe mode and the mode of each chat (Plan, Auto, and Accept changes) are not chosen per project. They are covered in section 4.13.

#### Project secrets

A secret is a value the agent needs to work, such as an API key or a service password, that you do not want to type in the chat. It is stored in Loro and the agent receives it as an environment variable when working in that folder.

- **Where:** on the web, in Settings, on the "Project secrets" card. Choose the project, enter the name and value, and save. On Android there is no screen for secrets: they are managed on the web or on the computer.
- **The name:** must start with an uppercase letter and continue with uppercase letters, numbers, or underscores, between 2 and 64 characters (for example `API_KEY`). Names that change how programs run are not accepted, such as those starting with `PATH`, `HOME`, `SHELL`, `LD_`, `DYLD_`, `PYTHON`, `NODE_OPTIONS`, `LORO_`, or `VOXNODE_`.
- **The value:** at least 6 characters. If you save an empty value, the secret is deleted.
- **What happens next:** the value is never shown on screen again. If the agent prints it in a reply, Loro replaces it with the name in quotes, for example "API_KEY". Redaction only works if the text matches exactly: if the agent encodes it (in base64, for example) or splits it with a line break, it is not hidden.
- **Working copies** of that project also receive its secrets.
- **Important warning:** the file where they are stored (`project_secrets.json` in Loro's data folder) is not encrypted. Your macOS user can read it, and the agent can also read its project's secrets. Store only what the agent needs.
- **The diagnostic report does not hide these secrets.** If a log contains them, they will appear as-is. I also explain this in the backups and maintenance section.

### 4.2 File explorer

The explorer lets you view and edit project files from your phone or browser without opening the computer.

#### Where it is

- **On the web:** in the "Project tools" panel (the button labeled "Files, Git and terminal"), on the "Files" tab.
- **On Android:** in the project tools sheet, under "Project files", or on the "Files" tab of the change viewer.

#### Navigating

- Folders come first. You can sort by name, date, or size with the "Sort" button.
- Large folders load in batches; "Load more" fetches the rest.
- New and modified files carry a Git badge, and folders containing changes do as well. That way you can see at a glance what the agent has touched.
- "↑ Parent folder" (on the web) and "Parent folder" (on Android) move you up one level.

<img src="screenshots/guia/archivos.png" width="380" alt="The project file explorer">

#### Creating, uploading, downloading, and moving

- **New file** and **New folder** create empty items in the current folder. When creating a folder from Loro's folder browser, you can ask to initialize it as a Git repository, with the **Start Git in it** checkbox.
- **Upload files** and **Upload a folder** send items from your phone or browser into the project. If a file with that name already exists, Loro asks: you can keep both ("Keep both") or replace the existing one ("Replace"). Each file can be up to 100 MB.
- **Download** downloads a single file. **Download ZIP** downloads several at once in a single compressed file, with a limit of 1 GB and 20,000 items.
- **Rename**, **Move**, and **Duplicate**. Duplicate creates a copy next to the original with an available name, for example "file copy.txt".
- **Delete** sends the file to the Mac Trash, where it can be recovered. If the system does not have a trash, deletion is permanent, but only for files or empty folders (rare on macOS).
- **Copy path** and **Copy full path** copy the path to the clipboard.
- **Attach to chat** sends the file to the message you are composing. Only images, PDFs, text, and code are supported.

#### Opening on the computer

- **Open on the computer** (on the web) reveals the selected file in Finder. On Android, "Open on the computer" asks whether to open it as text or show it in its folder, always on the computer's screen.
- **Open as text** opens the file in a text editor on the computer.

Loro never executes a file you ask it to open. A script stays as text.

#### Searching

The "Search" button opens project search. You choose where to search:

- **Names in the project:** searches by file name.
- **Text in the project:** searches inside file contents.

You must type at least two characters. Up to 100 results are shown; if there are more, Loro asks you to narrow the search.

#### Limits

- Only text files up to 2 MB can be edited. A binary file or a file with another encoding does not open in the editor; you can download it or open it on the computer.
- Files that Loro does not expose (those on the protected paths list) do not appear in the explorer.

### 4.3 Code editor and viewers

#### Editor

- **On the web**, tapping a text file opens it in the editor, in its own tab. It has "Save", "Undo", "Redo", "Go to line", "Search and replace" (within the open file), and "Editor options".
- **On Android**, the file opens full screen, with "Save", "Undo", "Redo", "Go to line", and "Search and replace". If you try to close with unsaved changes, Loro asks "Close without saving?" with the option "Keep editing".
- **External changes mid-edit:** if an agent changes the file while you are editing it, Loro does not silently overwrite it. It warns you that the file changed on disk and you choose: **Reload** (you lose your draft) or **Keep mine**.
- **Recovery:** if you close the page with unsaved changes, when you return Loro recovers them and shows the notice "Your unsaved changes were recovered".
- **Android and secrets:** files that typically store keys are not saved as drafts on the phone.
- **Mermaid diagrams:** the reading view of a Markdown file draws its Mermaid diagrams, offline.

#### Document preview

Markdown, HTML, and SVG files have a preview. On the web, the "Preview" button in the editor toolbar toggles between code and rendered output. The preview does not execute scripts: what is shown is static.

#### Images

- Images open in a full-screen viewer, via the "Preview" button on the web.
- When you attach images to the chat, Loro reviews them before sending. From that review you can crop and draw on the image ("Edit image": crop, draw, and text tools, with "Undo", "Redo", "Cancel", and "Done").

### 4.4 Change review

When the agent modifies files, you can review exactly what changed before approving. This review lives on the "Diffs" tab (on the web, "Diffs"; on Android, the "Diffs" tab of the change viewer, or "Diffs and console" in the tools sheet).

#### Which source of changes to view

- **AI session** (on the web, "AI session"): what the agent changed in the conversation. You can choose between "Last turn" (only the agent's latest message) and "Whole conversation".
- **Git** (on the web, "Git"): what changed relative to the last commit, whether by the agent or by you. On Android, the Git scope lets you pick between everything, what is staged for commit (on Android, "Staged"), and what is unstaged ("Unstaged").

#### Approve and discard

- **Approve** marks the file as reviewed. It changes nothing on disk: it only records that you have looked at it.
- **Discard** restores the file to how it was before the agent changed it. It undoes the change on disk. You cannot discard while an agent is working on the same project: Loro rejects it until it finishes.

#### Line by line and per hunk

- Each change shows added lines in green and removed lines in red, with the exact changed portion highlighted.
- A **hunk** is a group of consecutive changes. With Git changes, each hunk has its own buttons: "Stage block" to add it to what will be committed, and "Discard block" to revert it to how it was. Discarding asks for confirmation ("These lines go back to how they were. It cannot be undone.").
- If the hunk has changed since you viewed it, Loro does not apply it and asks you to reload the changes.
- On the web, "Previous change" and "Next change" jump between hunks in long files.

#### Review comments

On Android you can comment on a specific diff line ("Comment on line N"). When you submit your comments, Loro combines them into a single message for the agent that starts with: "Review of the changes. Address these comments". That way the agent receives all your feedback at once, with line references.

On the web you can comment on a line of the diff too: the comments are gathered and sent to the agent in one message.

### 4.5 Git

Loro uses Git to show repository status and to commit, branch, and publish. All these operations run on the computer where Loro is running, using your Git configuration.

There are rules that are never broken, even if the agent or you from your phone ask for them:

- **A push is never forced.** If the push cannot fit, Git rejects it.
- **A pull never creates a merge.** It only updates if it can advance cleanly (what Git calls "fast-forward"). If there are conflicts, nothing changes.
- **Loro does not run repository scripts.** Loro invokes Git without running its hooks or file system monitors, so a repository cannot launch code on your computer through Loro.
- **It never asks for a password on the server.** If the remote asks for a username and password, Loro tells you to open Terminal on the computer, go to the project, and run `git push` once to store the credentials in the keychain.

#### Status, staging, and committing

- On the Git tab you will see files grouped into: "Staged" and "Unstaged".
- **Stage** adds a file, or a hunk, to what will be committed. **Unstage** removes it.
- **Commit** commits what is staged. You enter a title (required) and, optionally, a description.
- The **AI Commit** button (on Android, "Commit message (AI)") asks the conversation's agent for a title in Conventional Commits format and a description based on the staged changes. If the agent does not respond properly, Loro suggests a default title using the file names, and you can edit it before committing.
- You can commit and push at the same time with the push option. If the push fails, **the commit is still done**: Loro shows you the push error. Check the notice.
- **Discard changes for a file** (on the web, "Revert"). Be careful: if the file is new and untracked by Git, Loro deletes it from disk, and that action does not go through the Trash.

<img src="screenshots/guia/git.png" width="380" alt="The Git tab showing unstaged and new files">

#### Syncing: Fetch, Pull, and Push

- **Fetch** downloads information from the remote (new branches and commits) without touching your files.
- **Pull** updates your branch from the remote, only if it can advance without conflicts. If there are conflicting changes, Git refuses and changes nothing.
- **Push** pushes your branch to the remote. If the branch has no remote tracking branch, Loro creates it. It never force-pushes.
- The screen shows the "Commits to push" and "Commits to pull" counters so you know how far you are from the remote.

#### Branches

- The "Repository" tab has the "Branches, remotes and tags" section. It shows local branches, remote branches, and tags.
- **New branch** creates a branch from the current one. **New branch here** (from history) creates it at a specific commit.
- **Switch to** checks out the chosen branch. If you have uncommitted changes, Loro asks "Switch branch with changes not committed?". Git keeps them if they do not conflict with the other branch; if they conflict, it refuses and changes nothing.
- **Delete branch** only works if it is already merged. Git refuses to delete a branch with unmerged commits, so you do not lose them.
- A branch whose remote version was deleted is marked as "Its remote branch was deleted".

#### History

- History draws branches and commits as a lane graph. It shows up to 1000 commits; "Load more commits" fetches the next ones.
- Tapping a commit shows its author, dates, refs, files, and changes. "Copy SHA" copies its identifier.
- You can filter by message, author, or SHA ("Filter by message, author or SHA").
- "See in Diffs" takes you to that commit's changes on the diffs tab.

#### Stashing changes

If you want to set your changes aside to work on something else, use **Set current changes aside**. They appear under "Changes set aside (stash)", including new files. From there you can **Bring back** the changes back into your folder or **Delete** the stash, which asks for confirmation ("Delete these changes set aside?").

#### Working copies

A working copy is a second folder of the same repository, on another branch. It lets you work on something without touching your main folder.

- **New copy on a branch** creates that folder next to the project, named after the branch.
- **Remove this working copy** deletes its folder. The branch and its commits are kept. If the working copy has uncommitted changes, Git will not delete it.
- Working copies that Loro creates for conversations appear under the name "Loro copy".

#### Pull requests (GitHub only)

Pull requests only work with GitHub repositories, and require the `gh` CLI installed on the computer and signed in. If the project uses another service, such as GitLab or Gitea, Loro says "Pull requests only work with GitHub repositories for now" and does not try anything.

With GitHub, the branch panel shows:

- Whether there is an open pull request. If not, "No pull request for this branch." and the "Create pull request" button, with a title (if left empty, it is taken from the commits) and a draft option.
- Continuous integration checks, marked as passed, failed, or pending. Also whether there is a "Has conflicts" notice.
- **Merge.** Asks for confirmation ("Merge this pull request?") and warns that it merges into the base branch on GitHub with all commits squashed.

#### Checkpoints

A checkpoint is a point in time when the agent changed the project. You can roll back to any of them.

- On the web, the "Checkpoints" button appears in the AI session changes toolbar. On Android, it is the "Checkpoints" dialog on the diffs tab.
- The list shows conversation turns that changed project files. Each one has "Back to before this turn".
- Reverting restores the project files to how they were **before** that turn, and also undoes later turns. What is currently there is saved as another turn, so you can undo the rollback.
- If a turn is currently running, reverting waits for it to finish: "A turn is currently running: reverting waits for it to finish".
- If there is a file conflict, Loro changes nothing and tells you.

#### What does not work without Git

A project may not have Git, or the computer may not have Git installed. This is what happens:

- **Without Git installed**, Loro replies "Could not start Git: {}" with the reason. The Git tabs do not work.
- **Folder without a repository**, Loro replies "This project is not a Git repository." (on the web, "The current project is not a Git repository"). Git actions cannot be performed.
- **AI session changes** depend on Git to be computed. Without Git, the review shows no files.
- **Checkpoints** depend on the same logic, so they do not appear in a project without Git either.
- **Scheduled tasks** require a Git repository. If the project stops having one, the task shows "The project no longer has Git".
- **The parallel Orchestrator principal** also requires Git ("Needs Git.").
- **These still work without Git:** the file explorer, editor, search, project actions, terminal, preview, artifacts, Activity, and backups.

### 4.6 Remote terminal

The remote terminal gives you a real shell on the computer, inside the project folder, from the app or the web. It is Loro's most powerful tool and the riskiest, so it is explained carefully.

#### The risk

- **It gives a shell on your computer**, with your user permissions. Anyone with your access key can run any command: read, modify, or delete files, use the network, or install programs.
- **It is off by default.** It can only be turned on from the computer itself, not from the app.
- **The access key is the only barrier.** That is why Loro asks for confirmation when turning it on.

Only turn it on if you are going to use it, and turn it off when you are done.

#### How to turn it on

- On the computer, in Settings, on the "Remote terminal" card. When you turn it on, Loro asks "Turn on the remote terminal?" and explains the risk before changing anything.
- On Android it cannot be enabled: the screen tells you that the access key, paired devices, and remote terminal are managed on the computer, in **Settings → Security**.
- If you turn it off, consoles close and the preview stops working.

#### Consoles

- **New terminal** opens a console in the project folder. You can have up to 8 per project and 24 in total.
- Consoles **survive disconnection**: if your phone sleeps or loses network, when you come back you find the session as you left it. If a console closes because its program exited, its last output is kept for about 10 minutes.
- **Search the output** searches text in what the console has printed. "Copy" and "Paste" work like in any terminal.
- **Restart this terminal** closes the session and opens a new one. Loro asks for confirmation ("Restart this terminal?") because processes in that session are stopped.
- **Close** a console asks for confirmation ("Close this terminal?").
- Consoles only work on Mac and Linux. On Windows, Loro does not offer them.
- When a long command (10 seconds or more) finishes, Loro notifies you with "A terminal command has finished".

![The project terminal](screenshots/05-terminal.png)

#### Project commands

Commands you use often can be saved for the project:

- They appear under "Recent commands" and in the project's command list. You can save one with "Save command", giving it a name.
- Each command has a confirmation option: **"Run directly"** launches it without asking, and **"Ask for confirmation"** asks permission before running it. Loro recommends confirmation for sensitive commands, such as deploy, push, or restart.
- Deleting a saved command asks for confirmation and removes it only from this project.

#### Terminal on Android

On Android, the "Terminal" tab of the tools viewer opens the project's consoles to run commands on your computer. The screen reminds you it is a shell on the computer: "Open a console in the project folder to run commands on your computer."

### 4.7 Quick project actions

Actions are buttons for common project tasks: testing, linting, building, deploying, or starting the program. They appear under the name "Project actions", both on the web and on Android.

There are three sources, merged without duplicates:

- **The ones you save** in the terminal.
- **The project recipe**, the `.loro.json` file at the repository root. It is edited from "MCP tools".
- **The ones Loro detects** in the project files. For example, if there is a `package.json` with scripts, it offers its `lint`, `test`, and `build`. If there is a `gradlew`, it offers Android tests and builds. If there is a `pyproject.toml` or a `requirements.txt`, it offers Python tests and ruff linting.

Actions that publish (whose name or command contains `deploy`, `publish`, `release`, `push`, `swap`, or `prod`) **ask for confirmation** before running. In the recipe, the `deploy` action always asks for confirmation.

Actions run in the project folder, with the project secrets available as environment variables. For each run, Loro saves the output and summarizes the result in one sentence (for example, "all tests passed" or "2 tests failed").

In the chat you can also use the `/tests` and `/lint` commands. They run the project action without spending an agent turn. On the web, "Run the project (no turn used)" also appears.

### 4.8 Preview

Preview lets you view on your phone or browser an application running on your computer, such as a development server on `127.0.0.1`.

- **Where it is:** the "Preview" tab (on the web, "Preview"; on Android, "Web preview"). There is also "Project preview" on the web.
- **Requirement:** the remote terminal must be turned on (section 4.6). Otherwise, preview does not respond.
- **Which port:** you choose a local port. Loro remembers the last 8 ports you used for each project so you can pick them again without typing them.
- **Expiration:** each preview has a link valid for 30 minutes. If it expires or you turn off the remote terminal, you see "The preview expired or was turned off". Reopen it.
- **Read only:** preview only accepts read requests (GET).
- **Blocked ports:** Loro does not open its own port, nor the agent engine port (4096), nor browser debugging ports (9222 and 9229), nor common database ports (MySQL, PostgreSQL, Redis, memcached, Ollama, and MongoDB).
- **Redirects:** preview only follows redirects within the same port. If the app redirects elsewhere, you see "The preview received a redirect outside the allowed port".

### 4.9 Artifacts gallery

An artifact is a file the agent created as a document, such as a report or a guide. When an agent creates a project document, Loro stores it in the gallery.

- **Where it is:** the "Artifacts" tab (on the web, "Artifacts"; on Android, "Artifacts" in the tools viewer).
- **What you see:** the list of project artifacts, with the conversation that created each one. The "Search artifacts…" box filters the list.
- **Open:** displays the file. If the file no longer exists, you see "The file no longer exists".
- **Remove from list:** removes the artifact from the gallery, but **the file stays in the project**. It is only a list.
- The gallery keeps up to 200 artifacts per project. When there are more, the most recent ones are kept.

### 4.10 Bots: posts and scheduled tasks

**Bots** gathers what works on its own, without you there: **posts** and **scheduled tasks**. Both always work in a **copy of the project**, never in your folder, and what they change waits for your approval.

#### Where it is

- **On the web:** the **Bots** tab (the group of people icon) of the tools panel.
- **On Android:** the **Bots** option of the tools sheet.

![Bots on the web: team figures, one bot per post and the templates](screenshots/13-team.png)

#### Posts and tasks: the difference

- A **scheduled task** is a request that repeats (once, every day, every week or every few hours). Each run does what the request says, and that is all.
- A **post** is a request with a **mandate**: it has a name, what it takes care of, what it may do and some limits. Loro enforces that mandate itself, it does not ask the model. A post can also wake up when things happen in the project, remembers what it did and leaves you a **report** each time it acts.

#### The team of bots

Each post shows as a **bot**: a robot with its own face and colour. Above the bots there are four figures about the team: how many bots there are (and how many are enabled), how many **need you** (or, if none, how many are working now), the **tokens today** between all of them and the **runs this week**.

Each bot's avatar says how it is:

| What you see | State | What it means |
|---|---|---|
| Green dot, "On standby" badge | On standby | Enabled, waiting for its time ("Acts in 3 h 20 min") or for something to wake it ("Waiting for something to happen"). |
| Pulsing blue ring, "Working now" badge | Working | It is acting now; the card refreshes by itself until it finishes. |
| Orange "!", "Needs you" badge | Needs you | It left a change or a proposal waiting for your decision. |
| Red "!", "Failed" badge | Failed | Its last run failed, went beyond its mandate or stopped at its time limit. |
| Grey with a grey dot, "Disabled" badge | Disabled | It does not act on its own. "Act now" still works. |

Each bot's **card** shows what it takes care of, the start of its last report (or "It has not acted yet"), when it acts, its last ten runs as coloured dots (green: it reported; blue: applied; grey: you discarded it; orange: waiting for your decision; red: failed), the tokens it spent today and a bar with today's runs against its daily limit.

#### A bot's page

Tapping a bot opens its **page**, without opening the conversation:

![A bot's page: report, spending, history and contract](screenshots/15-bot.png)

- **Buttons:** **Act now** (**Stop** while it works), **Disable** (it also stops what it is doing) or **Enable**, **View and edit**, **Open the conversation** (of its last run) and **Delete**.
- **Last report:** the whole text, and **Listen** to hear it.
- **Spending:** tokens and minutes of its last run, tokens today, today's runs against its limit and one bar per day with the tokens of the last 7 days.
- **History:** each run with its outcome, date, model, minutes, tokens and files, its summary and a button to open its conversation. A new model inherits this history, and the post is reminded of it.
- **Its contract:** what it may do, its limits, what wakes it, its autonomy, the request and a summary by model.

#### Create a post

Press **New post**, or start from a **template** (the chips with a face and a "+": Quality guardian, Translations, Security and Release; the Secretary is offered while you have none). A post made from a template **is created disabled**: look it over and enable it from its page when it suits you.

Fill in:

- **Name of the post** and **Its face:** twelve faces to choose from. If you choose none, one is picked from its name.
- **What to ask:** what it takes care of, in the same words you would write in the chat.
- **Engine, model, mode and effort.**
- **When:** as for a task (see below), or **Only when something happens**.
- **What it may do:** **Read and report only** or **Change files in its copy (they wait for you)**. It starts read-only.
- **Limits:** **Runs per hour at most** (1 to 12, 2 by default), **Runs per day at most** (1 to 48, 6 by default), **Minutes per run at most** (1 to 240, 20 by default) and **Files changed per run at most** (1 to 500, 30 by default). Engine makers may limit automatic use of subscriptions: keep the limits small.
- **Folders where it applies its changes by itself:** only if it may change files. Empty: it always asks (see "Autonomy").
- **Auditor of another maker:** see below.
- **It also acts when one of these happens:** see "What wakes a post".
- **Free network: its turns skip the network filter** (off by default): see System limits, in section 5.4.3.
- **Tell me on the phone when it reports** and **Read its report aloud**.

The form shows only the fields that apply: for example, with "Every day" the date and the weekday do not appear.

#### What Loro imposes on it

- It works **only in a copy** of the project and **cannot push** or deploy with Loro's tools (section 5.4.3 says what holds it on each system).
- If it may only read, its changes are **discarded**. If it changes more files than allowed, they are discarded too and the run shows as "Went beyond its mandate".
- At its minutes limit it **stops** ("Stopped at its time limit"). At its runs per hour or per day limit, it waits.
- With **System limits** on for posts (section 5.4.3), the operating system also holds it in the folder of its turn.

#### What wakes a post

Besides its time, a post can act when one of these happens. Loro watches them without spending quota, and what comes within five minutes goes together in a single run:

- **When my day starts.**
- **A new commit** in its project, or **a change of branch**. The first time it only notes which commit the project is at: earlier commits do not wake it.
- **A check of the project fails.**
- **The disk is almost full.**
- **An engine is running out of quota** (less than 20 %).

#### The Secretary and its daily report

The **Secretary** is a read-only post that each morning tells you what awaits you, what your other posts did and which quotas are running low. With nothing new, Loro writes the report itself **without spending quota**.

#### Autonomy

A post that may change files leaves its changes waiting for your approval. If you give it **folders where it applies its changes by itself**, it applies them on its own, but only if everything it changed is inside those folders, the turn ended well and the proof book has nothing unproven. With the auditor on, also only after a clean audit. Its history shows "Applied by itself".

#### Auditor of another maker

With the **auditor** on, before a post's changes reach you, an engine from **another maker** (chosen by the model's maker, not by the engine) tries to break them, read-only. It spends more quota.

#### Compare models

Below the tasks is **Compare models**: Loro repeats some of your recent tasks (1 to 6) with two models, each in a copy of the project as it was before the task, and runs the checks those tasks passed. The first time it only calibrates what it costs. It spends quota of both. What it does not measure: how good the code is beyond the checks, and tasks without a check.

With **Try new models at night** (off by default), when an engine brings a model Loro did not know, it compares it that night with the one you use, and the morning report says how it went. It changes nothing without you: if you like it, **Use it in those posts**.

#### Scheduled tasks

A **scheduled task** is useful, for example, to check every morning whether the tests fail or to sum up the week's changes. Press **New task** and fill in:

- **What to ask:** the request.
- **Engine, model, mode and effort.** The effort levels are "Low", "Medium" and "High".
- **When:** **Once** (with **Date and time**), **Every day** (with **Time**), **Every week** (with **Day** and **Time**) or **Every few hours** (with the **Hours between runs**, 1 to 743). Only the fields of the chosen option appear.
- **Only if the project has changed since the last run:** the task does not call the agent if the project did not change since its last run ("Skipped: the project has not changed"). It does not appear for a single run.
- **Always continue in the same conversation:** the runs add up in one conversation. If you change the engine or the project, a new one starts.

Loro allows up to 50 tasks and posts. Only projects with Git are allowed; if the project stops having it, "The project no longer has Git" appears.

If the task has nothing to tell, the agent answers exactly "Nothing new" and Loro does not bother you. If it says anything else, it appears as a result in **Activity** (section 4.11) and, if you set up an outside notification, you get "Scheduled task finished".

**Actions:** **View and edit**, **Run now** (without checking whether the project changed; **Stop** while it works), **Disable** (it also stops what it is doing) or **Enable** (enabling recalculates its next run, "Next") and **Delete** (it asks "Delete this task?"). The card says how the last run ended: it reported, failed or stopped at its time limit. If the device you created it from stops being paired, Loro disables its tasks.

#### If the computer was asleep

The computer must be on. A run missed while it slept happens **only once** on waking, even if several were missed. "Keep this computer awake" (Settings › Connection) stops it from sleeping.

#### Conversations that carry on after running out of quota

If an engine runs out of quota in the middle of a conversation, that conversation can carry on by itself a minute after the quota comes back: "This conversation can continue without you one minute after quota resets". It appears in Bots, where you can cancel it.

### 4.11 Activity and owner notifications

**Activity** answers two questions: what is running right now, and what is waiting for your decision.

#### What is waiting for your decision

On the web, the "Activity" panel shows the list "What needs your decision or review". On Android, the "Activity" option in the tools sheet shows the same content, with a badge showing how many items are waiting. This includes:

- **Permissions and questions** from a working agent.
- **Background jobs**, such as an orchestration running on its own. Canceling the row **stops** that job.
- **Pending changes to approve** from a conversation's working copies.
- **Results of scheduled tasks and posts' reports** (section 4.10).
- **Undelivered reports**, when an orchestration executor did not reach its principal, for example because the project remained busy or the server restarted.
- **Interrupted turns**: a turn the server did not finish because it restarted.
- **Abandoned permissions**: canceled because nobody answered.

> Removing a running job row from the list **stops it**. It does not just hide it.

#### History

Below the list, Activity keeps a history of finished turns, from newest to oldest, along with security alerts. Alerts notify you of a paired device, a changed access key, the remote terminal being turned on, too many failed attempts, or sensitive paths mentioned in a reply.

#### Badges in the conversation list

Each conversation in the list shows a badge based on its state: waiting (for you), running, with changes, failed, or ready. Viewing the conversation clears the unread state, unless there are still changes to apply. If **you** stop a turn, no badge is left, because you stopped it.

#### In-app notifications

- On Android, notifications arrive under "Loro notifications" (app notifications).
- On the web, notifications appear in the top-right corner and are stored in the bell (**Recent notices**).

#### Tool permission prompts

When a Loro tool needs your approval (for example, an action that publishes something), a permission card appears. Only one card is shown at a time. If you do not respond within 10 minutes, Loro denies the action and the agent knows.

#### Off-app notification

You can configure **an off-app notification** in Settings: "Notice outside the app (optional)". It is a web address (`http` or `https`) to which Loro sends a short text whenever something is waiting for your decision:

- A permission or a question.
- An error or the end of a turn.
- A finished terminal command.
- Pending changes to approve.
- A finished scheduled task.
- A security alert.

The notification **never includes** the conversation or the agent's reply. It only sends a short sentence. You can use it with notification services such as ntfy, Telegram, or Home Assistant.

Keep three things in mind:

- Loro sends the notification in the background, with a 5-second timeout. If the service does not respond, the notification is **lost**: there are no retries.
- The URL is stored in plain text on the computer. Use a URL you do not mind someone reading on disk.
- Security alerts use the same notification. If you configure it, you will also receive access alerts.

### 4.12 Encrypted backups

Loro stores its working data in databases on the computer: conversations, the message Queue, shared knowledge, Activity, and tasks. Encrypted backups save a copy of those databases in a format that can only be opened with a key.

#### How to configure it

In Settings, under "Encrypted backups", choose the frequency:

- **No backups.**
- **Every day.** This is the default option.
- **Every week.**

If you change the frequency, Loro saves it and says "Backup settings updated."

#### Where they are stored

- They are stored in Loro's data folder, inside `db_backups/programadas`. Each backup has the `.enc` extension.
- Loro keeps the **last 7 backups** of each database and deletes older ones.

#### The key: backup.key

- Backups are encrypted with a key that Loro creates the first time, in the `backup.key` file inside the data folder.
- **Without that file, no backup can be opened.** Also keep it outside the computer, in a safe place.
- It is a key dedicated to backups. Changing Loro's access key does not change it, so old backups remain readable.

#### What they do not cover

- **They do not back up your project code**: only Loro's databases (according to the code). Your projects should be in Git with a remote, or in another backup.
- **Pre-update database backups** are created separately, and **are not encrypted**. Loro keeps the last five, in the data folder.
- **Active databases** are not encrypted either: only scheduled backups are.

#### Restoring

There is no screen to restore a backup: it is done on the computer, with the command `loro --restore-backup FILE.enc`, which leaves the decrypted database next to the file. If you need to recover a database, first make a copy of the entire data folder and ask for help before touching anything.

### 4.13 Safe mode and agent permissions

Safe mode makes the agent ask your permission before sensitive actions. And there are other mechanisms that are always active.

#### Safe mode

- **On the web:** "Safe mode: ask before sensitive actions" (in the chat, "Safe mode (ask permission)").
- **On Android:** in Settings, the "Risky actions and Safe mode" section, with the "Safe mode" toggle and the explanation "Ask for confirmation before sensitive actions".
- It is a global session setting: it is not chosen per project.

With Safe mode enabled:

- **Claude Code** and **Codex** ask you before each action. They are only read-only if the chat is in Plan mode or if the turn has no one to ask.
- **Antigravity** also asks you before each action and shows you the whole command. It goes on in the same conversation. If the turn has no one to ask, it is read-only.
- **The agents under "More engines (ACP)"** ask when their own program does.
- **OpenCode** uses its plan agent (read-only): it does not ask, and it does not change anything either.
- Loro tools, such as those that publish or modify something, **ask your permission** via the Activity permission card.

#### Chat modes

Each chat has a mode that decides what the agent can do. For Claude Code, the modes are:

- **Plan:** read-only. The agent analyzes and proposes, but does not modify files.
- **Accepts edits** (on the web, **Accept Edits**): the agent can edit files. Commands that are not pre-approved are denied.
- **Auto:** Claude Code decides on its own which actions are safe.

In Settings → Engines, the "How much freedom does the agent get?" group for Claude Code (Edit files / Automatic / No restrictions) changes what Auto mode does. With "No restrictions" (`bypassPermissions`), Auto runs **with no permission checks at all**. Use it only if you fully trust the task.

#### Other barriers that are always on

- **Protected paths:** your user's keys and credentials are never handed over to the chat, even if the agent asks for them (section 4.1).
- **Project secrets:** whatever the agent prints containing a secret appears hidden on screen (section 4.1).
- **Publishing actions:** ask for confirmation before running (section 4.7).
- **Remote terminal:** off by default (section 4.6).

---
# 5. Memories, settings, and help

This chapter explains four things: how agents share what they learn (memories and skills), how to connect Loro with external tools (MCP servers), the prompt library, and all **Settings** screens. The last section is a help guide: frequently asked questions, what to do when something goes wrong, a glossary, and a security summary.

The screens are described as they appear on the web and in the Android app. When something differs between the two, you will see "On the web" or "On Android".

![Settings on the web: section menu and search box](screenshots/guia/ajustes-web.png)

---

### 5.1 Memories and skills

Agents forget what they learned as soon as a conversation ends. **Memories** and **skills** are how they remember it, and how what one learns becomes known to all engines (Claude Code, Codex, Antigravity, and OpenCode).

#### What each one is

**Memory.** A brief note: a sentence or two. For example: "The test server is restarted with `make dev-restart`" or "I prefer commits in Spanish". Each memory can be up to 2,000 characters. When a conversation starts, the agent receives memories in a context block. That block has a total budget of **1,500 characters** per project; if memories exceed that, the ones that do not fit are left out (see "When memory is full", below).

**Skill.** A guide or a long procedure: how to deploy an application step by step, how to review a change, how to prepare a test database. A skill lives in a folder containing a `SKILL.md` file. The agent does not receive the full guide at the start: it only receives its **name** and **description**, and reads it when a task needs it. That is why a skill does not take up memory space.

Rule of thumb: if it fits in one sentence, it is a **memory**; if it is a set of steps, it is a **skill**.

#### Where to find it

**On the web.** In the chat bar there is a **Knowledge** button. It displays a number when there are pending proposals. The panel has four tabs: **Memories**, **Proposals**, **Skills**, and **Discover**.

**On Android.** It opens from the chat actions sheet, via the **Knowledge** option. The number of pending proposals appears there too.

![Knowledge: memories and pending proposals](screenshots/09-knowledge.png)

#### Project-specific or general memories

Each memory has a **scope**:

- **Project:** only received by agents working in that project.
- **General:** received by all agents, in any project.

In the Memories tab you can filter by **All of them**, **Project**, or **General**. A subfolder of a project shares its project's memory (Loro looks for the repository root).

#### Create a memory

1. Open Knowledge and tap **New memory**.
2. Write the text. You can add a title; if you leave it empty, Loro uses the first line.
3. Choose the **category**:
   - **Environment**: how something is set up ("the database runs on port 5433").
   - **Pitfall**: something that causes problems and is worth remembering.
   - **Preference**: how you prefer the agent to work.
   - **Decision**: something already decided that should not be revisited.
   - **Location**: where things are (folders, servers, accounts).
   - **Other**.
4. Choose the **scope**: this project or all projects.
5. Save.

Rules that Loro enforces:

- **Never save passwords or keys.** Loro rejects texts that look like a secret. Save only where they are stored.
- If a similar memory already exists, Loro warns you with "A similar memory already exists. Save both?". You can choose **Save as new** or cancel and edit the existing one.

#### Edit, remove, and delete

- **Edit:** change a memory's text, title, category, scope, or project. When you save, the agent receives the new version in the next conversation where it is needed.
- **Delete memory:** removes it. It asks you first; agents stop receiving it.

If you want to keep a copy of your memories, export them first (see "Import and export"). A deleted memory cannot be recovered.

#### When memory is full

If a project's memories exceed 1,500 characters, the panel displays the warning **"The memories are over the limit"**, with the text "Memories take up X characters. Only 1,500 characters fit at the start of each conversation". Below it appears the list of memories that are **left out**: no agent receives them.

You have three options:

1. **Group several into a skill.** Select the memories (on the web, using each one's checkbox) and click **Group into a skill**.
2. **Edit manually** the corresponding skill and delete the memories afterward.
3. **Ask an agent.** Any agent can read memories and skills and propose a skill that retires the memories when you approve it.

A memory that does not fit is **skipped**, not truncated: subsequent ones can still fit.

#### Convert a memory into a skill

When a memory grows or becomes a procedure, click **Turn into skill** on that memory. The skill editor opens with the text already copied in:

- **Name:** lowercase with hyphens (for example, `desplegar-staging`).
- **Description:** when to use it. This is the only thing the agent sees before reading it, so it should be clear.
- **Procedure:** the Markdown content.
- **For:** this project or all projects.

Click **Review and create**. If you are coming from multiple memories, you will see the list of those that will be **retired** ("Creating it retires these memories: {}"): they are removed from memory because their content is now in the skill.

If a skill with that name already exists, the editor offers **Update the existing one**. The previous one is replaced, though Loro keeps a backup copy of the prior version.

#### Proposals: agents propose, you decide

Agents **do not save anything on their own**. When an agent discovers something useful, it proposes it: a new memory, a change to a memory, or a new skill. The proposal stays in the **Proposals** tab until you review it.

For each proposal you can:

- **Approve.** It becomes an active memory (or skill), and all agents will receive it from the next conversation where it is needed. On Android, the button is **Approve**; if there are several, **Approve all**.
- **Edit and save.** Change the text before approving it.
- **Discard.** The proposal disappears. Loro will not propose something similar again for 14 days.
- **Keep both.** If the proposal replaces an existing memory and you prefer to keep both, choose this option. If you do not choose it, the proposal updates the existing memory and no duplicates are created.

If the proposal is for a new skill, the **Review skill proposal** view lets you inspect and edit the content, scope, and path. If a skill with the same name already exists, you choose **Update the existing one** or do not create it.

**The proposals counter.** The number of pending proposals appears:

- On the web, as a badge on the Knowledge button.
- On Android, in the chat actions sheet, on the Knowledge option.
- Inside the panel, on the Proposals tab.

When the number reaches zero, there is nothing to review. The empty-state text says: "No pending proposals. When an agent finds something useful it shows up here for you to decide".

**Asking an agent for changes.** You can also ask in chat, with phrases like "update the deployment memory" or "convert the deployment memories into a skill". Whatever the agent proposes waits for your approval just like any other proposal.

#### Skills

The **Skills** tab lists the skills available for the current project: those from the project itself (in the project's `.agents/skills` folder or in `.claude/skills`) and general ones (stored in Loro's data folder or in folders you register).

- A **project** skill overrides a **general** skill with the same name.
- You can **enable or disable** each skill. A disabled skill is not shown to agents.
- **View** displays its content; **Edit and save** changes it.
- If you want to use skills stored in another folder on your computer, use **Add folder** (in the Skills tab, under **General skill folders**). It asks for the path of a folder that contains subfolders with a `SKILL.md`.

Loro **does not copy or install** skills it finds in your folders: it only lists them and hands them to agents.

#### Discover: third-party skills and MCP servers

The **Discover** tab searches for skills created by other people and MCP servers (external tools, see section 5.2). It has two sources: **Skills** and **MCP servers**. On Android it appears as **Discover**, with the same two options.

The flow is always the same:

1. Type what you are looking for ("What to search").
2. Open a result's **card**. Before installing anything, the card shows you:
   - The full text of the skill, or what an MCP server would execute.
   - A **analysis of the text**: whether it mentions terminal commands, file deletions, environment variables or keys, whether it tries to alter the agent's rules, or which web addresses it references.
   - The **repository health**: whether it is archived, has no license, is a fork of another repository, or has not been updated in over a year.
3. Click **Propose installation** (for a skill) or **Install in Loro** (for an MCP server).

What you install **does not activate automatically**: a skill goes to Proposals and you approve it yourself; an MCP server is installed **disabled** and you decide which projects to enable it for.

The analysis is automatic and based solely on the text. A result with no warnings **is not a guarantee**: the screen itself states this. Read the skill before approving it. An agent will follow whatever it says.

#### What each agent receives

When a conversation starts, Loro prepares a context block with the memories that fit and the list of skills. If nothing has changed since the last time in that conversation, the agent only receives a short reminder, so it does not repeat the whole block in every message.

- **With Loro tools (MCP):** the agent sees the titles of memories that do not fit and can read them when needed. It reads full skills on demand.
- **Without Loro tools:** it receives the full memories (within the budget) and the path to each skill.
- **Antigravity** cannot use external MCP servers: it receives the full memories within the budget and the path to each skill (see 5.2).

The agent can also **propose** memories and skills (which makes them appear in Proposals), but it never saves them on its own.

#### Import and export

- **Export** saves the project's active memories and skills into a JSON file. Any secrets appearing in the text are redacted before exporting.
- **Import** reads that file. **Memories** are added directly. **Skills** arrive as **proposals**, so you can review them before agents use them.

Before importing, Loro asks for confirmation with the count: "Memories: X · Skills: Y. Agents read all of this: import only trusted files". When finished, it displays the result: **Memories**, **Skills to review**, and **Left out**. Skipped items are those that already existed with the same text or were invalid.

A file that is not a Loro knowledge file is rejected with "That is not a Loro knowledge file".

#### Summary of memories and skills

| What it is | Size limit | Who saves it | How it reaches the agent |
|---|---|---|---|
| Memory | Up to 2,000 characters; a project's combined set fits in 1,500 | You, or you after approving a proposal | At the start of the conversation, within the budget |
| Skill | Up to 50,000 characters per skill; does not count toward the memory budget | You, or you after approving a proposal | Name and description; the content is read when needed |

---
### 5.2 MCP servers and tools

**MCP** is a standard way to give an agent extra tools: reading your Loro knowledge, checking engine status, running project tests, or using a third-party tool. In Loro there are two types:

1. **Loro tools.** There are 25, all starting with `loro_`, and they ship with Loro. You can see which ones are active and turn off any you do not want any agent to use.
2. **External servers.** These are third-party programs you install from **Discover** (see 5.1). Each one adds its own tools.

In addition, each project can have its **project actions**: the commands to lint, build, test, and deploy that the agent can run.

#### Loro tools

**On the web:** Settings → **MCP**, section **Tools available to agents**.
**On Android:** Settings → **MCP tools**, section **Available tools**.

Each tool has a toggle switch. If you turn it off, the agent does not see it in its tool list. When saving, Loro notifies you: "Saved. It applies on the next turn". A turn that is already running continues with the list it started with.

These are the 25 tools, with the labels shown on screen:

**Memories and skills (available on all turns)**

- `loro_list_knowledge`: Search memories and skills.
- `loro_read_memory`: Read a memory.
- `loro_read_skill`: Read a skill.
- `loro_propose_memory`: Propose memories.
- `loro_propose_skill`: Propose skills.
- `loro_propose_orchestrator_profile`: Propose orchestrator team.

**Orchestrator (principal agent only)**

- `loro_delegate`: Delegate tasks (orchestrator).
- `loro_read_report`: Read an executor's report.
- `loro_team_status`: See what each executor is doing.
- `loro_team_message`: Write to a running executor.
- `loro_close_decision`: Close team decisions.
- `loro_rate_delegation`: Rate delegations.
- `loro_ask_user`: Ask the user with a card.

**Team (orchestrator executors only)**

- `loro_ask_principal`: Ask the principal agent.
- `loro_team_note`: Leave notes on the team board.
- `loro_team_inbox`: Read incoming team messages.
- `loro_team_decision`: Record unanswered decisions.

**Git, project, and utilities**

- `loro_git`: Safe Git.
- `loro_project_action`: Lint, test, build, and deploy.
- `loro_previous_conversation`: Read the previous conversation (handoff).
- `loro_send_file`: Send files to mobile.
- `loro_search_conversations`: Search project conversations.
- `loro_server_status`: Engine and quota status.
- `loro_report_progress`: Voice progress updates.
- `loro_save_state`: Save the task state.

A few rules the tools enforce regardless of whether they are enabled:

- `loro_git` only performs writes (saving changes, branching, merging, or pushing) outside **read-only** turns. It blocks sensitive files (keys, `.env`, temporary files) and requires confirmation to merge or push changes.
- `loro_send_file` only sends files according to the server's download rules (see the security summary in the help section).
- `loro_search_conversations` searches only within the **same project**.

#### External servers

An external server is a published program added to Loro for agents to use. It can run on your computer (**local**) or on someone else's machine (**remote**). That distinction matters, so the card marks it clearly:

- **Local:** runs code on your machine, with your permissions. It can read your files and access the network.
- **Remote:** a service running on someone else's machine. What the agent sends to it leaves your computer.

Steps to add one:

1. Find the server in **Discover → MCP servers** and open its card. The card explains what it would run, which keys it requires, and the health of the repository.
2. Click **Install in Loro**. It is installed **disabled**.
3. If it requires keys (for example, a service token), save them in the card. Values are stored and never displayed again; the screen only indicates whether the key is set.
4. **Enable** the server for **This project** or for **All projects**.

Important rules:

- If a required key is missing, the server **is not provided to any turn**, and the screen indicates this with "Missing keys, so it is not given to any turn".
- A **read-only** turn never receives external servers.
- **Antigravity cannot use external MCP servers.** Claude Code, Codex, and OpenCode can.
- A remote server that requires authentication headers is not passed to Codex. The screen does not warn about this.
- **Uninstalling** a server also deletes its keys. It asks first: "Remove this MCP server? Its keys will also be deleted".

#### Project actions

Project actions are the commands the agent can run in a project to verify its work.

**On the web:** Settings → **MCP**, section **Project actions**.
**On Android:** Settings → **MCP tools**, section **Project actions**.

There are four commands:

- **Lint (check code):** checks for style or quality issues.
- **Tests:** runs the project's test suite.
- **Build** (`build`): builds the project output.
- **Deploy** (`deploy`): publishes the project. This is the most sensitive action; depending on the working mode, Loro may ask for confirmation before running it.

Type the command as you would in a terminal inside the project folder. If you leave it **empty**, Loro detects it automatically (labeled **Autodetected**). If it finds nothing, it shows **Not set**.

What you save is written to the project's `.loro.json` file. In **Plan** the agent does not run these commands.

Additionally:

- **Timeout per action:** between 30 and 900 seconds. If an action takes longer, increase it.
- If you see "command not found", the program is not in the server's PATH. Enter its **full path** (on Windows, locate it with `where`).

---

### 5.3 Prompt library and templates

A **saved prompt** is an instruction you use often ("review this change for security issues", "summarize what was done today in one paragraph"). Instead of retyping it, you save it once and attach it to chat with a single tap.

#### Create and use prompts

**On the web:** click the **+** button in the composer (attach) and choose **Saved prompts**.
**On Android:** type `/` in the composer and choose **Saved prompts**.

The list shows your prompts. For each one you can:

- **Attach:** inserts the text into the chat, ready to send. If the prompt has variables, it asks for them first (see "Templates").
- **Edit:** change the title, text, or project.
- **Delete prompt:** removes it. Asks for confirmation.

To create one, click **New prompt** and fill in:

- **Title** (optional). If left empty, Loro uses the first line of the text.
- **Prompt text**: the full instruction, up to 20,000 characters.
- **Only for this project**: if checked, the prompt appears only in that project. Otherwise, it appears in all projects.

Prompts for the current project appear first in the list. If the text is empty, Loro asks you to write it before saving: "Write the prompt before saving it".

#### Templates: prompts with variables

A prompt can contain placeholders inside double curly braces, for example `Revisa los cambios de {{rama}} del proyecto {{proyecto}}`. When you use it, Loro fills in the placeholders like this:

- **Automatic.** Loro knows what to put in these on its own:
  - `{{proyecto}}` (or `{{project}}`): the name of the project folder.
  - `{{rama}}` (or `{{branch}}`): the Git branch you are on.
  - `{{portapapeles}}` (or `{{clipboard}}`): whatever you have copied to the clipboard.
- **Prompted.** Any other name (for example `{{modulo}}`) is requested in the **Fill in the template** dialog. Click **Use** to insert the completed text.

If you click **Cancel** in that dialog, nothing is inserted.

#### Relationship with other screens

- **Scheduled tasks** and the **posts** of **Bots** (section 4.10) are something else: requests that run on their own at a time or when something happens. They are managed separately.
- **Slash commands** (`/estado`, `/tests`, `/lint`, `/diffs`, `/prompts`, `/ayuda`) are chat shortcuts. `/prompts` opens this same library.

---
### 5.4 Settings

**Settings** is where you configure Loro: how your phone connects, which engines are available, how the app looks, how you talk to it, and what the server does on your computer.

#### Where they are

**On the web:** tap the **Settings** icon (gear) in the bar. A page opens with a menu of sections on the left (at the top on small screens). The sections are: **Overview**, **Connection**, **Security**, **Engines**, **Projects and work**, **Chat**, **Voice**, **Appearance**, **Usage limits**, **MCP**, and **Maintenance**.

**On Android:** open the menu and tap **Settings**. At the top there is a two-column card summary (Updates, MCP tools, Storage and diagnostics, among others) that leads to each page.

The Android sections are: **Overview**, **Connection** ("Nodes and connection"), **Security**, **Engines** ("Engines and models"), **Projects and work**, **Chat** ("Chat and activity"), **Voice** ("Voice and Live"), **Appearance**, **Notifications**, **Usage limits**, **Diagnostics**, **Updates**, **MCP tools**, and **Storage and diagnostics**.

Both have a search bar ("Search settings"): type a word and you will see only the matching options, across any section.

<img src="screenshots/guia/ajustes.png" width="260" alt="Settings on Android, as cards">

#### Where each thing is stored

It is important to know which settings belong to **this device** and which belong to the **server**:

- **Server settings (the computer):** connection, security, engines, projects, backups, and logs. They affect all of your devices. They are stored in Loro's data folder on the computer.
- **Device settings:** appearance, chat, voice, and notifications. They are stored **in this browser** (on the web) or **on this phone** (on Android). That is why the Android app has its own appearance and voice settings, separate from the web.

On the web, each section's text states this: for example, "These preferences are saved in this browser."

To return a group to factory defaults, there are reset buttons: **Reset appearance**, **Reset chat settings**, and **Reset voice and dictation** (Android), and **Restore defaults** in keyboard shortcuts (web).

---

#### 5.4.1 Overview

**Overview** is the first thing you see. It tells you how your server is doing right now and what you still need to configure.

**On the web**, it shows, among other things:

- **Engines:** whether any engine is ready. If not, it displays "No engine ready." While checking, it shows "Checking engines…".
- **Accessibility:** "Reachable from your phone" or "Only reachable from this computer." In the second case, the notice says "Change it in Connection to use the app."
- **Remote terminal:** "Remote terminal on" or "disabled" (see Security).
- **Quotas:** how much you have left on each engine ("Checking limits…").
- **Projects** and connection status.

**On Android**, it is a card summary: Loro's status at a glance, with one card per settings page.

---

#### 5.4.2 Connection

Here you decide where you can use Loro from.

**On the web**, the **Connection** section has these blocks:

**Who can connect?**
- **Only this computer.** No one else can connect. Useful for testing, but your phone will not work.
- **This computer and my devices.** Your phone and other computers on your network (or Tailscale) can connect with the access key.

**Port.** The "door number" the app uses to enter. The default is 8765. Change it only if another program is already using it.

**Use it away from home.** To connect from outside, you need a secure "bridge" to your computer. There are two options:
- **Tailscale** (recommended): install it on your computer and phone with the same account. It is free, opens no ports, and works in minutes. Then type the name Tailscale gives you into the field (for example, `mi-mac.tailnet.ts.net`).
- **Cloudflare Tunnel or your own domain:** gives you a public web address (for example, `https://loro.yourdomain.com`). It takes more steps, but works from any device without installing anything.

**Address for the QR code (optional).** If you leave it blank, the QR carries your Wi-Fi address. If you want your phone to also work away from home, enter your Tailscale address or your domain here.

**Notice outside the app (optional).** When an agent needs your decision or finishes with an error, Loro sends a short alert to that address, without the conversation content. For example, an ntfy.sh topic (like `https://ntfy.sh/my-topic`). If you leave it blank, nothing is sent.

**Encryption (HTTPS).** Encrypts traffic so no one on your network can read it. It has three options:
- **No encryption of its own.** Normal at home, or if you use Tailscale or Cloudflare, which already encrypt the connection.
- **Automatic encryption.** Loro creates its own certificate. The Android app accepts it when scanning the QR. In the browser you will see a warning the first time; you can avoid it by installing the certificate.
- **My own certificate.** If you already have a certificate for your domain (for example, from Let's Encrypt), provide the certificate file (`.crt` or `.pem`) and private key (`.key` or `.pem`).

**Behind a proxy or tunnel.** Turn this on if you reach Loro through a proxy or tunnel running on this same computer. If you leave it off, connections arriving that way appear to come from the computer itself and bypass key checks. With this setting enabled, the Settings panel and owner actions ask for the access key.

**Keep this computer awake.** Prevents the computer from sleeping due to inactivity while Loro is open, so you can reach it from your phone at any time. The screens can still turn off: what stays running is the system, with the network and disk. It is off by default. It works on macOS, Windows, and Linux (on Linux, `systemd-inhibit` is required; if it is missing, the setting appears disabled and explains why). Closing a laptop lid or choosing "Sleep" manually still puts it to sleep, and a laptop uses more battery. On Android, it is under **Settings › Nodes and connection**, and can be toggled without touching the computer.

When you press **Save connection**, the server **restarts**. The page reloads on its own. Keep in mind that running tasks are interrupted.

**On Android**, connection is managed in **Nodes and connection**. Each server you connect to is a **node** (in the app they appear in the "Nodes" list, and in some texts they are called "Node" — *estancia*). From there you can:

<img src="screenshots/guia/nodos.png" width="260" alt="Nodes and connection on Android">

- **Scan QR** from `/setup` to configure a server's connection and token without typing anything.
- **Add**, **Edit**, or **Delete** a server. If you remove a server, Loro asks first: "Remove server?".
- Switch between local and remote servers with the selector.
- Enable **Require HTTPS** (or "Block unencrypted HTTP"). With HTTP, the app only accepts the local network or an active VPN; outside them it requires `https://`.
- View or copy the **API Bearer token** ("Show token" button).
- Check the connection with **Check connection**.

If a server's certificate fingerprint changes, the app warns you: "The certificate fingerprint is different from the one saved" It happens when the computer's certificate was renewed or made again, but also when somebody poses as it. Accept only if you have just made that QR code yourself.

---

#### 5.4.3 Security

The **Security** section controls who can enter Loro and what they can do. Also read the security summary at the end of this chapter.

**Loro permissions (web only, on Mac).** Shows whether Loro has the system permissions it needs. Each one says "Allowed" or "Permission missing":
- **Full Disk Access:** to read and write in your project folders. **Open disk settings** button.
- **Local Network:** so your phone can find the Mac on your Wi-Fi. **Open network settings** button.

If you change a permission in Mac settings, press **Check again**.

**Access key.** The password that the app and web use to get in. It does not travel inside the QR code (which carries a one-time pairing code), so pairing does not force you to copy it.
- **Show or hide** the key with the eye icon.
- **Copy**.
- **Generate a new one.** It asks "Generate a new key?" first and warns that paired devices will have to scan the QR again. You can check **Also disconnect paired phones and computers** to close their open connections too.

Generate a new one if you think someone has seen your key.

**Paired devices.** Lists every phone or computer that has connected. Each has its own token, which you can revoke without affecting the others. The buttons are:
- **New code (2 min):** creates a QR code to pair a device with **full access**. Expires in 2 minutes.
- **Read only:** creates a QR code for a device that can only view (see "Access levels" below).
- **Sign out everywhere:** closes all web sessions in all browsers. Asks first.
- **Code via Tailscale:** generates the code using the computer's Tailscale address.
- **Use a Let's Encrypt certificate:** switches to the Tailscale certificate. Paired phones will stop connecting until you scan the QR again; the change applies when the server restarts.

To revoke a device, press **Revoke** and confirm "Revoke this device?". It loses access immediately and its schedules are disabled.

When you pair a new device, Loro shows you a **new device** alert with **It is mine** and **Revoke**, until you decide. That way you catch a pairing you did not make in time.

**Remote terminal.** Lets you open a console on this computer from the app and web. It is **off** by default. When you turn it on, Loro asks: "Turn on the remote terminal?" and warns: "Commands will be able to run on this computer from the app and web. Do not share your access key." Having it on is useful, but anyone with your key could run any command.

**Project secrets.** Stores **name** and **value** pairs (for example, `API_KEY`) that the agent receives as environment variables when working on that project. That way you do not have to type them in the chat. Keep in mind:
- The agent can read and use them. Store only what it needs.
- Loro hides their value in what it displays, though not always if the agent transforms or splits it into chunks.
- They are stored in a `project_secrets.json` file under your user, unencrypted.

**Security log.** Shows recent logins, failed attempts, pairings, and sensitive changes. It asks for your access key to view it ("Sign in with your key to see the log"). Alerts also go to your out-of-app alert if you configured one.

**Sensitive paths in an answer.** A warning that appears in the log when an agent's response mentions sensitive paths. It is a hint, not a barrier: it helps spot instructions hidden in files or web pages.

**System limits (macOS and Linux).** The operating system itself **holds the engines**: a held engine writes only in the folder of its turn (or its copy), cannot read your keys, other engines' logins or Loro's data, and cannot change its own settings or Git's hooks and configuration. On macOS it uses the system sandbox; on Linux, bubblewrap; on Windows it is not available yet.
- **Who is held:** **Only the posts in Bots**, **Every turn** or **Nobody**.
- **Limit the network** (off by default, macOS only): a held engine reaches only its maker's services and the **Sites you allow**; this computer's own addresses stay open. Not GitHub: a held engine cannot publish. On macOS the posts of Bots always go through this filter, even when it is off: it is how Loro makes sure they do not publish. On Linux and Windows there is no filter: Loro closes Git's push to them, but an agent could get around it. The exception is a post you give a **Free network** in its form: it skips the filter (unless «Limit the network» is on for every turn), so write in «What it takes care of» what it may not do, for example «Do not publish anything». **Recently blocked** shows each refused site, how many times and who asked (the post's name or the engine); they are usually the engines' usage reports, not needed to work.
- After a turn reads a web page or another party's tool, Loro's Git and project commands ask you first (section 2.16).

**On Android**, the Security section has two toggles:
- **Safe mode:** the agent asks before editing files and running commands, and Loro's tools ask before publishing. When turned off, Loro warns: "Safe mode off."
- **Ask for fingerprint on risky actions:** asks for your fingerprint before letting the agent do something sensitive, such as using automatic mode, the terminal, or `git push`.

Android also reminds you that the access key, paired devices, and remote terminal **are managed on the computer**: "Loro > Settings > Security."

##### Access levels

Each device has an access level. Keep in mind that anyone with **full access** can ask an agent to read, change, delete, or run things with your user permissions. Treat the key and paired devices as access to your own computer.

- **Owner** (the access key or the web opened from Loro's icon): can do everything, including pairing, revoking, changing settings, viewing the security log, and managing secrets.
- **Full-access device** (paired by QR): can chat with agents and use projects. Cannot change settings and cannot pair other devices. The remote terminal stays off unless you enable it.
- **Read-only device:** can view, but cannot run or change anything.

The full detail is in the security summary (at the end of this chapter).

---

#### 5.4.4 Engines

An **engine** is the artificial intelligence agent that works on your computer: Claude Code, Codex, Antigravity, or OpenCode, and those of "More engines (ACP)". You can have several installed and switch between them from the chat. Each one is configured separately.

**On the web**, the **Engines** section has:

- **Visible engines.** Choose which engines appear in the chat selector. Applies to this browser. You must leave at least one available engine visible ("Keep at least one available engine visible").
- **A card per engine**, with its status:
  - **Installed** or **Not installed**.
  - **Signed in** or **Not signed in**.
  - **Detect** button: looks for the program in the usual paths. If it cannot find it, it says "Not found in the usual places. Is it installed?".
  - **Test** button (with the play icon): sends a test message to the engine. It may take a few seconds.
  - If sign-in is required, the card shows how to do it: **Copy** the command, **See the official instructions**, and when you finish, **Check again**.

Engines are installed and signed in **on the computer**, with their own official tools. Fallback engines (in the order you check them) are configured in the Orchestrator, not here.

**Settings for each engine:**
- **Program.** Leave it blank: Loro finds it automatically. Only needed if you installed it in an unusual place.
- **Default model** and **Default reasoning** (how hard the model tries). Each conversation can change them.
- **How much freedom does the agent get?** Depends on the engine. Claude Code: Edit files, Automatic, or No restrictions. Codex: Edit the project, Read only, or Full access. OpenCode: Automatic or Read only. Antigravity: Automatic or Always ask. Auto, Accept Edits, and Plan modes belong to the chat, not this setting.
- **Longest silence allowed.** A task can take as long as it needs. It only stops if the agent writes nothing for that length of time.

If you remove an engine's restrictions, Loro asks for confirmation: "Remove the restrictions?".

**More engines (ACP).** Besides the usual four, Loro works with agents that speak **ACP** (Agent Client Protocol), without an adapter of its own for each: Gemini CLI, Qwen Code, GitHub Copilot CLI, Kiro, goose, Cursor, Cline, Kilo, Auggie, Mistral Vibe, Devin, Qoder and Kimi. **Loro does not install them:** install the one you want following its page, then add it here. It asks you before anything sensitive, but Loro only decides about what the agent asks, and never runs commands the agent sends it.

**Local models with OpenCode.** If you have Ollama, LM Studio or llama.cpp, their models appear in OpenCode with the **Local** badge and count no quota.

**When you update an engine**, its row shows the progress and the result.

**On Android**, the **Engines and models** section lets you:
- Choose the **server engine**. Engines appear once the server is connected. If one shows as "Not set up on the server" install it on the computer: open Loro → Settings → Engines.
- Mark **favourites** in the model selector.
- Change the **order in the menu**.

The last model and mode you used are restored when you switch back to an engine from this phone.

---

#### 5.4.5 Projects & work

Here you specify where you store your code and how agents should work on it.

**Project folders.** The folders where you keep your code. Each **subfolder** appears as a project. For example, if you set `~/Projects`, each folder inside `Projects` will be a project. Press **Add** to include another folder and **Save projects**.

**Starting folder.** Where the agent starts working if you do not choose any project.

**Transactional sandbox per turn.** If you turn it on, each normal agent turn works on a **temporary Git copy**. Before changes reach your real folder, you review the diff and decide whether to apply or discard them. It is the safest way to let an agent edit. When enabled, the screen confirms it with "Sandbox per turn on."

**Changes made in copies.** A conversation works in a copy when its project is busy (another agent is writing to it) or when the sandbox is enabled. You choose how those changes reach your project:
- **I approve them in Loro:** you review and apply them from Loro.
- **Leave them on a Git branch:** they stay on a branch for you to review and merge with Git.

**Files kept as artifacts.** New files created by a turn of the types you check go to the project's **artifacts gallery**. You can choose: Markdown (`.md`), web pages (`.html`), plain text (`.txt`), tables (`.csv`), data (`.json`), drawings (`.svg`), and PDF (`.pdf`).

**Share the project folder.** Several conversations of that project work in its folder at once, instead of each new one getting a copy. They can overwrite each other and their changes may mix.

On Android, this section is called **Projects and work** with the subtitle "Copies, branches and sharing of the folders." It includes the same sandbox toggle, with the text "Runs normal turns in a temporary Git copy to review before applying."

---

#### 5.4.6 Chat

These settings change how the chat looks and behaves.

**On the web**, the **Chat** section groups:

- **Agent steps:** how much detail you see while it works. **Compact** (minimal), **Normal**, or **Expanded** (all steps and their output).
- **Show token counter:** shows how much each response uses.
- **Show quota in the selector:** shows how much engine quota you have left in the selector.
- **Review images before attaching with +:** lets you see images before sending them.
- **Suggest compacting long conversations:** suggests summarizing a conversation when it gets long and each turn costs more.
- **Statistics open with:** 7, 30, or 90 days — the period shown when opening statistics (see 5.5).
- **Queue starts folded:** queued messages are folded. You only see how many there are until you open them.
- **Show the «Activity» counter.**
- **Desktop alerts when something finishes:** and **Show the start of the answer in the alert**.
- **Agent language:** **Español**, **English**, or **Follow the browser**. Changes what language agents respond in. According to the screen itself, the web and this page are translated; other screens may still be in Spanish.
- **Keyboard shortcuts:** you can change shortcuts. Use Alt, Ctrl, or Cmd with a key. Esc cancels and Backspace clears. If you pick a combination already used by another action, Loro warns you ("already used by…"). **Restore defaults** brings back the originals.

**On Android**, the **Chat and activity** section has:

- **When Loro opens:** **Last chat**, **Conversations**, or **New chat**.
- **Agent steps:** **Compact**, **Normal**, or **Expanded**.
- **Tools in the bar** (access to Files, Diffs, and Terminal from the bar) and **Read-aloud in the bar** (automatic read-aloud button).
- **Token counter:** shows usage below each response.
- **Ask before interrupting a long turn:** "Send now" asks first if the turn has been working for more than 2 minutes.
- **Chat fade at the edges.**
- **Queue starts folded.**
- **Quota on the model pill:** the pill border shows the lowest remaining percentage.
- **Offline copy of the latest conversations:** saves the last 20 on your phone, encrypted, so you can open them instantly and read them without the Mac. **Delete local copy** deletes it.
- **Notices to compact the conversation.**
- **Review images before attaching.**
- **Time under each message:** the timestamp and how long it worked.
- **Reload the orchestrator when coming back after:** never, 10 s, 30 s, or 1 min.
- **Reset chat settings.**

---

#### 5.4.7 Voice

Voice has two parts: how Loro **listens to you** (dictation) and how it **speaks to you** (reading responses aloud). It also has **Live mode**, to converse without touching the screen. Web voice settings are saved in this browser; the Android app has its own.

**On the web**, the **Voice** section has:

**How I listen (dictation).** What turns your voice into text:
- **On the Mac with Whisper:** text appears one or two seconds after you finish speaking. It is much more accurate with names, technical words, and accents. It runs on your Mac and the audio never leaves your network.
- **The browser:** text appears as you speak. It is less accurate and, in Chrome, the audio goes through Google's service.
- **Pause before closing the microphone:** how long you must be silent for the sentence to be considered finished. The screen shows 4 seconds as the initial value. If it cuts you off while you think, raise it.

**Wait before sending in Live:** the time to cancel or fix what was heard before sending it. Options: **No wait**, **1 s**, **2 s**, or **3 s**.

**How I speak to you.** Who reads the responses aloud:
- **The Mac, without internet (natural):** natural and private, runs on your Mac. Takes a little longer to start speaking. Spanish voices have a Latin American accent.
- **Microsoft, over the internet (most natural):** the most natural voice, but response text is sent to Microsoft to be read. When enabling it, Loro asks: "Turn on the online voices?".
- **Speed** of reading.
- **Read answers aloud:** each response is read when it finishes.
- **What is read aloud:** **Everything**, **The result** (the final response), or **Only alerts** (errors, permissions, questions, and changes to approve).

**Live mode.** Talk to Loro without touching the screen.
- **Interrupt by talking in Live:** your voice can cut off reading. Use it only with **headphones**: with speakers, Loro would hear itself and stop talking.

**Local voice (downloaded models).** Some voices work offline because they are downloaded to your computer:
- **Dictation with Whisper.**
- **Natural voice without internet (Kokoro).** The download also includes the Spanish voice **DaveFX** (about 21 MB more), very fast; it is used by default in Spanish when downloaded.

Each has **Download**, or **Remove** if you already have it. During download you will see "Downloading…", and when finished "Downloaded." If it fails, "Download failed." If this installation cannot use voice models, it shows "This installation cannot run speech models."

**On Android**, the **Voice and Live** section (subtitle "Dictation, reading and hands-free") has:

- **How I hear you:** **Phone (Google)**, immediate and on the device (less accurate; uses Google's service), or **Mac (Whisper)**, somewhat slower but much more accurate.
- **Send when dictation ends:** sends the text as soon as you finish dictating.
- **Pause before closing the microphone** and **Wait before sending in Live**, same as on the web.
- **How I speak to you:** **Phone**, **Mac, no internet**, or **Microsoft, internet**. You can test the voice with **Test voice**.
- **TTS speed** and **Voice pitch**.
- **Voice auto-reply:** speaks when using the microphone. **Auto read aloud (TTS)** and **Also read when typing**.
- **What is read aloud:** Everything, The result, or Alerts only.
- **Hands-free Live mode:** **Reopen the microphone after speaking** and **Keep screen on in Live**. If the screen locks, Android may cut the microphone and Live would stop listening.
- **Interrupt by speaking** (same as on the web, with headphones).
- **Voice commands and words:**
  - Commands you can say: "open terminal," "show changes," "open files," "switch to project X," or "what's waiting for me."
  - **Words the microphone gets wrong:** a list of what you say → how it should be written. For example, "box node" → "Loro." Applies to all projects.
- **Reset voice and dictation.**

---

#### 5.4.8 Appearance

Changes how Loro looks. Everything you choose here is purely visual and saved on the device.

**Theme.** **Dark**, **Light**, or **System** (follows the device mode).

**Preset styles (6).** A style combines a palette, a font, and a theme in a single choice:

- **Loro:** the original, in dark.
- **Terminal 1984:** green phosphor from an old terminal screen.
- **Tokyo IDE:** neon with JetBrains Mono.
- **Dracula Dev:** purple with Fira Code.
- **Gruvbox Lab:** amber with IBM Plex.
- **Paper Docs:** light with Literata.

**Color palette.** The interface colors. There are **11 palettes** on the web and **10 on Android**. The palettes are:

- Loro
- Dracula
- One Dark
- Nord
- Tokyo Night
- Catppuccin
- Gruvbox
- Solarized
- Rosé Pine (web only)
- Monokai Pro
- Terminal Retro

Each palette has a dark and a light version. The Android version does not include Rosé Pine.

**Font.** The interface font. There are **10 fonts**: **Loro** (Alata and Instrument), **Inter**, **JetBrains Mono**, **Fira Code**, **IBM Plex**, **Space Grotesk**, **Retro CRT** (1984 terminal), **Ubuntu**, **Plus Jakarta**, and **Literata**.

**Assistant icon.** The drawing representing the assistant in the chat: **Loro**, **Terminal**, **Code**, **Braces**, **Neon**, **Moon**, **Arctic**, **Coffee**, **Fire**, and **Sun**. On Android, the **Follows the color theme** option makes the icon follow the chosen palette.

**Chat size.** **Small**, **Normal**, or **Large**.

**Chat width (tablet and desktop).** **Narrow**, **Medium**, or **Wide**.

**Compact chat** (Android): reduces the space between messages.

**Language** (in Appearance on Android, and in the Chat tab of Settings on the web). Choose **Español** or **English**. The web saves the interface language in the browser and remembers it on the server.

**Allow rotation** (Android). If you turn it off, the screen locks in portrait.

**Reset appearance** restores factory defaults.

![The same screen in three themes](screenshots/10-themes.png)

##### The brand parrot and its states

The parrot is Loro's illustration. It appears as the assistant avatar in the chat and changes pose depending on what the agent is doing. These are its poses (names are from the guide):

- **Idle:** no work in progress.
- **Thinking:** the agent is thinking (with dots).
- **Working:** the agent is executing something (with a gear).
- **Waiting:** the agent is waiting for your reply or a permission.
- **Doubting:** the agent has a question (with a question mark).
- **Listening:** Live or dictation is listening to you (with sound waves).
- **Speaking:** the agent is responding.
- **Done:** the last response finished well (with sparkles).
- **Out of quota:** the engine ran out of quota (with a "z").
- **Error:** something went wrong (with an exclamation mark).

States animate while the message is in progress; older messages keep the pose they ended with. Illustration details may vary slightly between web and Android.

---

#### 5.4.9 Automation

What Loro does by itself. Each switch can be turned off, and each setting has its explanation on screen. It is on the web and on Android.

- **Keep a record of finished tasks:** Loro remembers what was asked, the state of the project before and after, and what you did with the result, so later it can measure what works. It stays on this computer and uses no AI. **Delete them** removes them.
- **Flag memories that may be outdated:** when the files a memory talks about change, Loro stops sending it in full and asks you to check it.
- **Watch for loops:** the loop detective (section 2.16).
- **Save where long tasks stand:** agents write down their progress so a task can go on after a quota cut, a restart or a change of model.
- **Helper engine:** who writes Loro's small texts (commit messages, conversation summaries and names, and rules from your corrections). With **No engine**, each one uses the conversation's engine. It never reviews work.
- **Review big changes afterwards** (off by default): after a large change, a cheaper agent reads it in a copy of the project and tells you only if it finds something. It uses quota. **Large change: files** and **Large change: lines** say what counts as large (5 files or 150 lines by default; either one is enough). Raise them to be reviewed less often and spend less quota.
- **Adversarial cross review** (off by default): in the orchestrator, another engine tries to break each change before you see it, and the author fixes what is proven. It needs "Final review" turned on in the orchestrator profile.
- **Propose rules from my corrections:** when you reject similar changes several times, Loro proposes a short rule for you to approve. Your notes stay on this computer; one short request is sent to the engine you choose to word the rule.
- **Check every night that Loro understands the engines** (off by default): the **compatibility canary**. Each installed engine answers two short fixed requests in an empty folder. If Loro stops understanding one, or its output changes after an update, you get a note in "Waiting for you"; its **Open** button brings you here. **Check now** runs it at once, and **Failures before telling you** avoids notes for a single failure. It uses a little quota every day.
- **Quota kept for you:** the percent of each engine's quota that automatic jobs (reviews, the canary, model comparisons, the helper engine and rules) never touch. 20 % by default, 0 to 50; 0 means they may use it all.
- **Night hours:** when Loro does its quiet work. The canary starts at the first hour and new models are compared inside the window. 2 to 6 by default; it may cross midnight (for example from 23 to 5).

The low-quota alerts that wake posts use a fixed 20 %.

---

#### 5.4.10 Usage limits

Each engine has limits: an amount of usage within a period. This section tells you how much you have left and when it resets.

**On the web**, **Usage limits** shows the **Quotas** for each engine. Press **Refresh** to query them again. A quota can be weekly ("Weekly") or another period, depending on the engine.

**On Android**, **Usage limits** has the subtitle "Quotas and resets per engine."

Quotas also appear in other places:
- In the chat's **model selector**, if you enabled **Show quota in the selector**.
- In Android's **model pill**, with the border marking the lowest percentage.
- In the Settings **overview**.

If an engine runs out of quota in the middle of a task, the agent stops, the parrot adopts its "Out of quota" pose, and Loro may offer to hand the task off to another engine (**Continue with another agent**). The quota alert also arrives as an Android notification if you have it enabled (see Notifications).

The Orchestrator has its own quotas, shown as **Orchestrator quotas**.

![Engine usage limits](screenshots/07-usage.png)

---

#### 5.4.11 Notifications (Android)

Android only. Controls the alerts that arrive when the app is in the background.

- **Task finished:** notifies when the task ends.
- **Approval pending:** notifies when the agent is waiting for your decision.
- **Run error:** notifies when a task fails.
- **Out of quota:** notifies when an engine runs out of quota.
- **Private notifications:** hides conversation details in the notification.
- **"Waiting for you" counter:** shows on the options button how many items are waiting for your response.
- **Running task on the lock screen:** shows "Working" and the timer. When off, it does not appear until you unlock.
- **Live pill while working:** what to show in the status bar while a task is working: **Last step**, **Project**, or **Nothing**.

If Android has Loro notifications disabled, you will see the notice **"Android has turned off Loro notifications"** with the **Open Android notifications** button. Before asking for permission, Loro shows you an example: "Loro alerts. Loro notifies you when an agent finishes, needs your approval, or asks you something." You can choose **Allow notices** or **Not now**.

On the web, desktop notifications depend on the browser and are enabled in Chat. If they are blocked, it shows "Notifications are blocked in the browser settings."

---

#### 5.4.12 MCP

This section is explained in section 5.2: Loro tools, external servers, and project actions.

---

#### 5.4.13 Maintenance (web) and Diagnostics, Updates, and Space (Android)

Here are the server care tasks: versions, space, backups, logs, and restart. The web groups them under **Maintenance**; the app splits them into **Diagnostics**, **Updates**, and **Storage and diagnostics**.

##### Updates

Shows the versions of Loro, the agents installed on the server, and the voice models.

- **Loro (server):** installed version, with the **Update now** button and the auto-update checkbox when the installation can update itself (see 9.1), and if there is a new version, the notice **"A new version is ready: update to get it."** If there is one but it is not ready yet, it says "A newer version is published", which will arrive in a Loro update.
- **Agents** (Claude Code, Codex, Antigravity, OpenCode): each shows **Installed** or **Not installed**. When a new version is available, the **Update** button appears.
- **Speech and dictation models.**
- **Android app:** its version.
- **Project repository:** where versions are read from. To check if new versions exist, the server queries the tags of the project's git repository.

While updating it shows **Updating**, and afterward **Update finished.** or **The update failed.** If it cannot check, you will see "Could not check:" followed by the reason.

On Android, if the agent version has not been tested by Loro, it shows "blocked: Loro has not tested that major version yet" On the same screen there are **How to install it** and **How to fix it**, with the steps.

**What is new** shows the release notes for the installed version, so you know what changed: on Android it is in Maintenance, and on the web, in the command palette.

##### Space and backups

**Memory in use** and **Processor** (on Android, RAM and CPU load) show the computer's health. **Docker containers** appears if you use Docker.

**Storage.** Shows how much space is used by:
- **Attached files.**
- **Server logs.**
- **Changes of removed copies** (what was left unapplied in a working copy when Loro removed it, kept as a patch).
- **Previous versions of skills.**

You can **Clear** each one. It asks for confirmation and warns: "This cannot be undone." Conversations, projects, and knowledge are never deleted here.

**Encrypted backups.** You can schedule automatic backups: **No backups**, **Every day**, or **Every week**. They are stored in Loro's data folder, in `db_backups/programadas`.

Keep in mind:
- Backups are encrypted. To open them you need the **`backup.key`** file, which is in the data folder.
- **Store `backup.key` separately**, for example in a password manager. If you lose it, you will not be able to open the backups. If someone else has it, they can open them: protect the copy wherever you store it.
- To restore a backup you use the server command line (`--restore-backup`). It leaves the decrypted database, ending in `.sqlite3`, next to the file. With Loro closed, put it in the data folder under its original name.
- **The encrypted backups only hold the databases** (`*.sqlite3`: memories, activity, queues). The settings, the posts of Bots, the contracts and their histories are `.json` files of the data folder: to keep them, copy that whole folder.

##### Start at login

**Start when the computer starts:** Loro opens automatically when you log in, so your phone can always connect.

##### Logs

**Log settings and viewer.** Logs are the server's technical diary. To keep them useful without taking up too much space:

- **Minimum level:** **DEBUG**, **INFO**, **WARNING**, or **ERROR**. With DEBUG everything is saved; with ERROR, only failures.
- **Size per file:** 1, 2, 5, or 10 MB.
- **Rotated copies:** how many old files are kept: 3, 5, or 10.
- **Retention:** how many days they are kept: 3, 14, or **No limit**.
- **Categories:** **HTTP requests**, **Agents**, **Orchestrator**, and **Web/app errors**. Turning off a category removes its noise; server warnings and errors are always saved.
- **Hide tokens and prompts:** hides tokens and the text of your instructions in the logs.

You can **Refresh** the viewer, **Download** the logs, and **Clear** them (deletes the active file and rotated copies; asks for confirmation). The viewer has a filter ("Filter lines by text or level…").

On Android you can view and download logs from your phone. Changing or emptying them is done on the computer (**Settings → Maintenance**).

##### Diagnostics and restart

- **Save diagnostic report:** creates a report with the server's status to ask for help. On Android, **Copy diagnostics** copies the phone's report (the app's facts and its latest events, not the server's).
- **Restart server:** restarts Loro. Asks for confirmation: "Restart the server? Any running task will be interrupted." Afterward, the page reloads on its own.

---

### 5.5 Statistics

Statistics show Loro usage: tokens consumed, turns, and handoffs, by engine, model, and executor.

**On the web**, they are in the **Usage** tab of the tools panel, and open with the period you choose in Chat (7, 30, or 90 days).

**On Android**, the page is called **Statistics**.

It shows:
- **Tokens used** and **New tokens** (those not from the cache).
- **Turns** and **With cache**.
- **Tokens per day** (a chart).
- **By engine**, **By model**, and **By executor** (rankings).
- **Detail.**

It also counts **handoffs**, **quota rejections**, **Orchestrator tasks**, and memory or skill **proposals**. Only **counts** are stored: never the content of your conversations or your memories.

If there is no data yet, it says "No data in this period yet. It fills up as you use handovers, memory and the orchestrator."

---
### 5.6 Help

This section is for when something does not work or when you want to understand a term. It is organized into four parts: frequently asked questions, troubleshooting by symptom, glossary, and security summary.

#### 5.6.1 Frequently asked questions

**What do I need to get started?**
A computer (in practice, a Mac) with Loro open and at least one engine installed and signed in. Then you can use it from another device's browser or from the Android app, pairing it with the QR code.

**Does Loro send my code to its own cloud?**
No. Loro runs on your computer and has no servers of its own. Each engine keeps talking to its provider, just as when you use it from the terminal.

**Can I use Loro away from home?**
Yes. Configure **Use it away from home** in Settings → Connection, with Tailscale (recommended) or your own domain. On Android, enter your Tailscale address or domain in the QR address field.

**If I lose connection on my phone, does the agent stop?**
No. The agent keeps working on the computer. When you reconnect, Loro reattaches to the running task and shows what it did while you were away.

**How do I pair a new phone?**
In Settings → Security, press **New code (2 min)** (full access) or **Read only**, and scan the QR with the app. The code expires in 2 minutes.

**How do I remove a phone or computer I no longer use?**
In Settings → Security → Paired devices, press **Revoke** and confirm. It loses access immediately.

**What if I think someone saw my access key?**
Press **Generate a new one** in Security. Paired devices will have to scan the QR again. If you also want to cut off their open connections, check the box to disconnect paired devices. Also check the security log.

**Can an agent change my settings or pair other devices?**
No. Only the owner (the access key or the web opened from Loro's icon) can change settings, pair, or revoke. A full-access device cannot do that either.

**Why does the agent ask for confirmation for some things?**
It depends on the working mode and settings. In **Plan**, the agent only reads and proposes. With Android's **Safe mode**, Loro asks for confirmation before sensitive actions. Publishing (`push`, deploying) with Loro's tools is only possible in turns with full permission and without safe mode; in the others, Loro asks you first.

**What is the difference between a memory and a skill?**
A memory is a one- or two-sentence note that the agent receives at the start. A skill is a long procedure that the agent only reads when it needs it. See 5.1.

**Do agents save memories on their own?**
No. They only propose them. Nothing enters memory until you approve it in Proposals.

**Does voice work offline?**
Yes, with local voices: **dictation with Whisper** and the **natural voice without internet (Kokoro)**, which you download once. The **Microsoft** voice needs internet and sends response text outside your device.

**Are my conversations stored on my phone?**
On Android, an encrypted copy of the last 20 conversations is saved so they open instantly, with the cards of the files sent, the proof book and the contract. The files themselves stay on the computer: downloading them needs a connection. You can delete it from **Delete local copy**. Full conversations remain on the computer.

**Where is my data on the computer?**
In Loro's data folder. On macOS it is `~/Library/Application Support/Loro`. That is where the knowledge base, prompts, backups, and backup key (`backup.key`) live, among other things.

**Should I make backups?**
You can schedule them in Maintenance: **Every day** or **Every week**. They are encrypted. Store the `backup.key` file separately, without which you will not be able to open them.

**How do I report a security issue?**
Do not post it publicly. Write privately to the repository maintainer, including the Loro version and how to reproduce it (see `SECURITY.md`).

---

#### 5.6.2 Troubleshooting by symptom

Look up what you see and try the steps in order. If none work, press **Save diagnostic report** (in Maintenance) and send it to whoever is helping you.

**The phone cannot connect to Loro.**
1. Check that the computer is on and awake, and that Loro appears in the menu bar.
2. The phone and computer must be on the same Wi-Fi network, or have **Tailscale** active on both.
3. The address in the app must match the one Loro shows. On Android, press **Check connection** in Nodes and connection (the app also offers "Not connecting?" with these three steps).
4. If you changed the access key or certificate, the phone needs to pair again: scan the new QR from Settings → Security.
5. If the port is occupied by another program, change it in Settings → Connection.

**It doesn't connect away from home, but it does at home.**
The external address is missing. Configure Tailscale or your domain in Settings → Connection, and put that address in **Address for the QR code**. Then pair again.

**Certificate warning in the browser.**
This is normal the first time with the automatic certificate. You can install the certificate in the browser, or use Tailscale or Cloudflare, which already encrypt the connection.

**Android says "HTTP is only accepted on your local network or with an active VPN (Tailscale)…"**
You are using an `http://` address from outside your network. Use the `https://` address or connect the VPN.

**"The certificate fingerprint is different from the one saved."**
The server's certificate has changed. It could be an update or an unexpected change. If you were not expecting it, check the security log and the server before trusting it.

**The web says "No engine ready" or cannot find an engine.**
1. Go to Settings → Engines and press **Detect** on the engine.
2. If it says "Not found in the usual places. Is it installed?", install it, or type its path in **Program**.
3. If it says "Not signed in" press **Copy** on the command, run it on the computer, finish signing in, and press **Check again**.

**An engine shows as "Not set up on the server" on Android.**
Configure it on the computer (Settings → Engines). The app cannot install it for you.

**"Out of quota" or the agent stops because it has no usage left.**
Check the limits in Settings → Usage limits. Wait for the quota reset or hand the task off to another engine (**Continue with another agent**).

**"command not found" when running a project action.**
The program is not in the server's PATH. Write its full path in the action (on Windows, find it with `where`).

**The agent does not see an MCP server I installed.**
Check, in this order: that the server is turned on for this project; that it has all its keys saved (if one is missing, "Missing keys, so it is not given to any turn"); that the turn is not read-only; and that the engine is not Antigravity, which does not support external servers.

**My memory is not reaching the agent.**
The text may belong to another project (project memories only reach their project); the memory may be a pending proposal (it must be approved); the panel may say "The memories are over the limit" and leave it out; or the skill may be disabled.

**A project does not appear in the list.**
Its folder must be inside a **project folder** (Settings → Projects & work). Each subfolder of that folder appears as a project.

**The microphone cuts off my sentences while I think.**
Increase **Pause before closing the microphone** (Settings → Voice).

**Live stops listening when I lock the screen.**
Enable **Keep screen on in Live** on Android. If the screen locks, Android may cut the microphone.

**Loro goes quiet when I speak over the speaker.**
This is normal with **Interrupt by talking in Live** enabled on speaker: Loro hears itself. Use headphones, or turn that option off.

**Dictation gets names or technical words wrong.**
Use **Mac (Whisper)** on Android or **On the Mac with Whisper** on the web. On Android, add the word to **Words the microphone gets wrong** (for example, "box node" → "Loro").

**Microsoft's voice does not play or read.**
It needs internet and **Online voices** enabled. On the web, it is enabled via the "Turn on the online voices?" confirmation.

**A voice download fails.**
Press **Download** again. If it shows "This installation cannot run speech models" this Loro installation cannot run local voices; use another voice. It happens, for example, with Python 3.15 or on a system with no voice package.

**I am not getting notifications on my phone.**
If you see "Android has turned off Loro notifications" press **Open Android notifications** and allow them. In Settings → Notifications, check each alert type. On the web, check that the browser allows desktop notifications.

**I cannot open the remote terminal.**
It is off by default. Enable it in Settings → Security (asks for confirmation). A read-only device can never use it.

**A device gets locked out after several attempts.**
Loro limits failed attempts per address and overall. After 20 failures in one minute from one address, wait a minute; a correct key goes in even while others fail. Look in the security log for what happened.

**I ran out of space on the computer.**
Settings → Maintenance → Space: you can empty server logs and attachments. Conversations, projects, and knowledge are never deleted from that screen.

**I cannot open a backup.**
Backups are encrypted and require the `backup.key` file from the same installation. Without it, a backup cannot be opened. If you have it, restoration is done from the server command line (`--restore-backup`).

**I updated and an agent shows as "blocked: Loro has not tested that major version yet"**
That agent version is not validated with this version of Loro. Check the Updates screen on Android, under "How to fix it."

**When I press restart, tasks are cut off.**
That is expected: **Restart server** warns that any running task will be interrupted. Do it when no important work is running. If the phone does not reconnect, follow the steps in "The phone cannot connect."

---

#### 5.6.3 Glossary

**Project actions.** Code-check, test, build, and deploy commands that the agent can run in a project. They are stored in `.loro.json`.

**Agent.** Artificial intelligence program that reads your code, changes it, and runs commands. In Loro, each agent is an engine.

**Artifact.** File created by a turn (a document, page, or table) that is stored in the project gallery.

**Data folder.** Folder where Loro stores its files on your computer (on macOS, `~/Library/Application Support/Loro`).

**Access key.** The owner's password. The app and web use it to enter. The QR code does not contain it: it carries a one-time pairing code.

**QR code.** Code you scan with the app to pair it with the server, without typing anything.

**Compact.** Summarize a long conversation so each turn costs less. Appears in the bar and in notices.

**Context.** What the agent has in view when responding: the message, history, and memories. It has a limit; when it fills up, it is worth compacting or starting another conversation.

**Quota.** Amount of usage an engine allows you in a period. When exhausted, the engine does not respond until the reset.

**Device paired.** A phone or computer that has its own token to connect. It can be revoked without affecting others.

**Diff.** View of a file's changes, line by line, to review them before accepting.

**Executor.** Agent to which the Orchestrator assigns a specific task. It works in its own copy of the project and delivers a report.

**Stay/Instance (*estancia*).** Name the Android app gives each server you connect to (the section is titled "Nodes and connection").

**Parrot states.** The parrot's poses in the chat: Thinking, Working, Waiting, Done, Out of quota, Error, among others (see 5.4.8).

**Task.** Task that the main agent delegates to an Orchestrator executor.

**`loro_*` tools.** The 25 tools Loro gives agents, with which they can read memory, delegate, check quotas, or propose changes.

**HTTPS.** Encrypted connection. Prevents anyone on your network from reading what you send. Enabled in Settings → Connection.

**Live.** Hands-free conversation mode: you speak and Loro responds aloud, without touching the screen.

**Memory.** Short note agents receive when starting a conversation (1,500 characters total per project).

**Auto, Accept Edits, and Plan mode.** Ways the agent works: **Auto** lets the agent approve safe actions on its own, **Accept Edits** accepts file changes, and **Plan** only reads and proposes.

**Safe mode.** Setting that makes the agent ask your permission before each sensitive action, on the web and on Android (section 4.13).

**Engine.** Artificial intelligence agent installed on your computer: Claude Code, Codex, Antigravity, OpenCode, or one of those under "More engines (ACP)".

**MCP.** Standard way to give extra tools to an agent. Loro uses its own tools (`loro_*`) and lets you install external servers.

**Orchestrator.** Chat mode in which a main agent distributes work among several executors and reviews their reports.

**Principal.** The agent that coordinates work in the Orchestrator.

**Proposal.** A memory or skill suggested by an agent that you approve or discard.

**Project.** Code folder Loro has open. Usually a Git repository.

**Branch.** Separate line of work inside Git. A sandbox turn can leave its changes on a branch for review.

**Handoff.** Passing a conversation to another engine, with its context — for example, when the first runs out of quota.

**Logs.** The server's technical diary, useful for diagnosing failures.

**Sandbox.** Temporary Git copy where the agent works before its changes reach your project.

**External server.** Third-party MCP tool you install from Discover.

**Skill.** Long guide or procedure that the agent reads when it needs it. Lives in a folder with a `SKILL.md` file.

**Tailscale.** Service that creates a private network between your devices, to connect from outside without opening ports.

**Remote terminal.** Computer console you can access from the app or web. Off by default.

**Token.** Key that identifies a device when connecting. Each paired device has its own.

**Turn.** Each time you send a message and the agent works and responds.

**TTS.** Reading responses aloud.

**Whisper.** Dictation model that runs on your Mac. It is more accurate than the browser's or phone's.

**Kokoro.** Natural voice model that runs on your Mac offline.

---

#### 5.6.4 Plain-language security summary

Loro lets you control, from your phone or browser, agents that run things on your computer. This is the rule that matters: **anyone with full access can ask an agent to read, change, delete, or run things with your user permissions. Treat the key and paired devices as access to your own computer.**

Each device has an access level:

- **The owner** (the access key, or the web opened from Loro's icon) can do everything: pair, revoke, change settings, view the security log, and manage secrets.
- **A full-access device** (paired by QR) can chat with agents and use projects. It cannot change settings or pair others. The remote terminal stays off unless you enable it.
- **A read-only device** can view, but cannot run or change anything, or open the terminal.
- **Another program on your computer** can read part of the configuration, but cannot change it without the key. A program running as your same user and reading your files can reach the key: Loro does not protect against that.
- **An agent** runs as your user. Each engine's permissions and the Orchestrator's limits restrict what it does, but they are not OS-level isolation.
- **The local network and the internet** require the key or device token. Failed attempts are limited per address and overall.

A few things worth knowing:

- **The connection is direct.** There are no intermediate Loro servers. With a custom certificate, the app pins its fingerprint and rejects another or expired certificate.
- **Unencrypted HTTP** only makes sense on this computer, on the local network, or with Tailscale. The app limits it to those cases.
- **With a proxy or tunnel in front**, enable "Behind a proxy or tunnel." Without that setting, connections arriving through the proxy appear to come from this computer and bypass key checks.
- **Project secrets** (variables the agent receives) are visible to the agent, which can use or send them. Store only what it needs.
- **Backups** are encrypted, but the key (`backup.key`) is in the data folder. Store it separately.
- **Custom connectors** (files in the `connectors` folder of the data directory) run inside the server with your permissions. Copy only code you understand.

What to do if something goes wrong:

1. **Revoke the device** in Settings → Security, or generate a **new key**.
2. **Check the security log**: logins, failed attempts, pairings, and sensitive changes.
3. **Rotate secrets** the agent might have read.
4. If you discover a security issue, **do not publish it**: write privately to the maintainer.

| Device | Can view | Can do | Cannot |
|---|---|---|---|
| Owner (key or web from Loro's icon) | Everything, including the log and secrets | Everything: settings, pair, revoke, terminal, secrets | — |
| Full access (QR) | Conversations and projects | Chat with agents and use projects | Change settings, pair or revoke others; use the terminal unless you enabled it |
| Read-only (QR) | What the owner allows | View | Run, change, or use the terminal |

---
