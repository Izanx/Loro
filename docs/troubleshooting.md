# Troubleshooting

Start with `loro doctor`. It prints a report (how Loro is installed, whether it is running and on which port, which agents and tools it finds, the last warnings of the log) that holds no keys or private data: your home folder shows as `~`, your user name and e-mail addresses are hidden. Paste it in an [issue](https://github.com/Izanx/Loro/issues/new/choose) if you need help. Add `--no-network` to skip its one connection (a check that GitHub is reachable).

Where things are:

| | macOS | Linux | Windows |
|---|---|---|---|
| Data and settings | `~/Library/Application Support/Loro` | `~/.config/loro` | `%APPDATA%\Loro` |
| Log | `loro-api.log` in the data folder | same | same |
| Program | `~/.loro/venv` | `~/.loro/venv` | `%LOCALAPPDATA%\Loro\venv` |

## The installer stops

- **«Python 3.11 or newer was not found».** The message says which Python it did find. Install a newer one: Homebrew (`brew install python@3.12`), your distribution (`sudo apt install python3 python3-venv python3-pip`, `sudo dnf install python3 python3-pip`), or python.org. On Windows the installer offers `winget install -e --id Python.Python.3.12`. Then run the installer again.
- **«Python could not create an environment».** On Debian and Ubuntu the `python3-venv` package is separate: `sudo apt install python3-venv python3-pip`.
- **«It looks like a network problem».** Check your connection, proxy or VPN and run it again. From a copy of the repository you can install without downloading Loro: `sh install.sh` (Windows: `powershell -ExecutionPolicy Bypass -File install.ps1`).
- **«It could not write to disk» or «Could not create …».** You may not have permission in that folder, or the disk is full. Give another folder of your own: `sh install.sh --home "$HOME/loro"`.
- **Windows: `irm` fails with a TLS error.** Old Windows PowerShell 5.1: run `[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12` first, then the install command.
- **Windows: «running scripts is disabled».** Run the installer as a file with the policy bypassed for that one run: `powershell -ExecutionPolicy Bypass -File install.ps1`.
- **«Port 8765 is used by another program».** Loro checks that what answers on its port is really Loro. Close the other program, or give Loro another port: set `"port"` in `config.json` (the path is printed in the message) and run the installer again.

## Loro does not start, or I cannot open it

- Open `http://127.0.0.1:8765` on the same computer. If nothing answers, run `loro doctor`: the **Server** section says whether the port is in use and whether Loro answers.
- Start it by hand to see what it says: `loro --foreground` (macOS and Linux: `loro`).
- The last lines of `loro-api.log` in the data folder, and `setup-start.log` next to it, say why it failed.
- **I lost the access key.** Run `loro --print-token` on that computer, or open Loro from its tray icon (the owner needs no key on the computer itself).
- **Windows: I do not see the tray icon.** Windows 11 may keep a new icon under the **^** arrow next to the clock. Loro pins its icon the first time; if you hid it, drag it out of the arrow again. To open Loro without it, run `loro`.

## The phone cannot connect

1. Phone and computer must be on **the same Wi-Fi**, unless you chose «At home and away» in the welcome page. Guest and company networks often isolate devices from each other.
2. In **Settings** check that you did not choose «Only on this computer»: the phone cannot reach it then. Change it and restart Loro.
3. A **firewall** may be blocking the port (default 8765). On Windows, allow Loro on *private networks* when asked; on Linux, `sudo ufw allow 8765/tcp`. macOS asks the first time.
4. Away from home you need Tailscale, a Cloudflare Tunnel or a domain of your own: [SECURITY.md](../SECURITY.md) explains what to turn on for a proxy or tunnel (**Behind a proxy or a tunnel**).
5. Scan the QR code again after changing the address: the phone remembers the old one. A revoked device must be paired again.

## An agent does not show up, or cannot sign in

- Loro looks for each agent where its installer puts it and in your `PATH`. If yours is somewhere else, open **Settings → Engines** and save its absolute path, or set `LORO_CODEX_BIN` (and the same for the others) in the server's environment.
- Install and sign in **as the user that runs Loro**, in a terminal: `claude`, `codex login`, `agy`, `opencode`. If Loro runs as a service under another user, that user needs the agent too.
- Codex, OpenCode and several others need **Node.js**. On Windows: `winget install -e --id OpenJS.NodeJS.LTS` (then open a new terminal).
- **«Engine unavailable»** or a login error in a conversation: sign in again in a terminal, then retry.

## Changes and working copies

- **Git is missing.** Without it Loro cannot make working copies, show changes or apply patches. macOS: `xcode-select --install`; Windows: `winget install -e --id Git.Git`; Linux: your package manager.
- **Windows: «cannot remove a folder» when a copy is deleted.** Close programs that have files of that copy open (editors, a dev server) and delete it again from Loro.

## Updating

- Run the install command again: it updates and keeps your data. **Settings → Maintenance → Updates** does the same with a button.
- «The repository has no published versions yet» means that the repository Loro looks at has no version tags: it happens with a fork of your own, not with the official one.
- The packaged app (`Loro.app`, `Loro.exe`) downloads its own program and checks its SHA-256 sum. If it cannot write in its folder, it says so: update it by hand from the Releases page.

## Start over

- Remove the program but keep your data: run the installer with `--uninstall`.
- Remove everything, data included: `--uninstall --purge` (it asks you to confirm).
- On Windows close the PowerShell window afterwards: the `LORO_ARGS` variable stays in it.

Still stuck? Open an [issue](https://github.com/Izanx/Loro/issues/new/choose) with the output of `loro doctor`.
