# Installing Loro: steps for an AI agent

You are an AI agent (Claude Code, Codex, OpenCode or similar) and the user asked you to install Loro on this
computer. Follow these steps in order. Talk to the user in their language, in short plain sentences.

## 1. Check what is there

- Operating system: `uname -s` (macOS prints `Darwin`, Linux prints `Linux`); on Windows use PowerShell.
- Python 3.11 or newer: `python3 --version` (Windows: `py -3 --version`). If it is missing, tell the user how to
  install it (macOS: `brew install python@3.12`; Debian/Ubuntu: `sudo apt install python3 python3-venv python3-pip`;
  Windows: `winget install -e --id Python.Python.3.12`) and **ask before installing system software**.
- `git --version`. Loro works without it, but working copies, diffs and patches do not. Say so if it is missing.
- Is Loro already installed? `loro --version` should not be needed: running the installer again just updates it.

## 2. Run the installer

macOS and Linux:

```sh
curl -fsSL https://raw.githubusercontent.com/Izanx/Loro/main/install.sh | sh -s -- --yes
```

Windows (PowerShell):

```powershell
$env:LORO_ARGS = '--yes'; irm https://raw.githubusercontent.com/Izanx/Loro/main/install.ps1 | iex
```

From a copy of the repository: `sh install.sh --yes`
or `powershell -ExecutionPolicy Bypass -File install.ps1 --yes`.

`--yes` makes it ask nothing and take the recommended choices: start Loro at login, do not keep the computer awake,
open the welcome page. Change them with `--no-autostart`, `--keep-awake` and `--no-open`. On a server with no
screen add `--no-open`; Loro starts without the tray icon by itself.

The installer makes an isolated environment (`~/.loro` on macOS and Linux, `%LOCALAPPDATA%\Loro` on Windows), installs
Loro in it, adds the command `loro`, and starts the server. It never needs administrator rights.

## 3. Check it worked

- The last lines show **Ready** and a **Welcome page** address (`http://127.0.0.1:8765/setup#ticket=…`). The ticket is
  one-time: give the address to the user, do not store it.
- `curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8765/setup` prints `200`.
- Unsure? The log is `setup-start.log` in Loro's data folder (macOS: `~/Library/Application Support/Loro`).

## 4. What is left for the user

Tell them, in this order:
1. Open the welcome page and follow the assistant.
2. Sign in to at least one agent CLI (Claude Code, Codex, OpenCode or Antigravity) if the installer listed none.
3. Scan the QR code in Settings with the Android app, or open the web client.

## 5. If something fails

- The installer prints the end of the failed step and the path of its full output. Read it, fix the cause (usually
  Python too old, no internet, or the port 8765 taken by another program) and run the installer again: it is safe to
  repeat.
- Do not edit files inside the environment by hand, and do not run `sudo pip`.
- To remove Loro (add `--purge` only if the user asks to delete their data too):
  - macOS and Linux: `curl -fsSL https://raw.githubusercontent.com/Izanx/Loro/main/install.sh | sh -s -- --uninstall`, or `sh install.sh --uninstall` from a copy of the repository.
  - Windows: `$env:LORO_ARGS = '--uninstall'; irm https://raw.githubusercontent.com/Izanx/Loro/main/install.ps1 | iex`. Tell the user to open a new PowerShell window before installing again, because `LORO_ARGS` stays in the old one.
