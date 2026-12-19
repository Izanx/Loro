# Changelog

All notable changes to Loro. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project is
still in pre-release (0.x): details may change between versions. [Versión en español](CHANGELOG.es.md).

## [Unreleased]

## [0.8.5] - 2026-12-19

The number 0.8.4 was skipped: the fixes of its review grew into a larger release.

### Security
- An engine that runs inside a sandbox (Codex in `workspace-write`) can no longer leave it through `loro_project_action`: the owner
  sees the command first, because it comes from files of the project that the agent can edit.
- The other MCP servers the owner installed are no longer pre-approved when «ask me first» is on, and they are not loaded in
  turns that may only read.
- Opening a project no longer runs commands planted in its `.git/config` or `.git/hooks` (filters, merge drivers, hooks, `gpg`,
  `ssh` and credential helpers).
- A read-only device can no longer read or download a project's `.env` files, keys or certificates (explorer, zip and
  search), and no device gets `.git/config` through the artifact viewer.
- A full-access device can no longer silence the «new device» alert: that is the owner's alone.
- An unknown pairing scope («read-only») no longer turns into full access: it stays read-only, and the web shows the scope
  actually granted.
- Opening a conversation from a read-only device no longer clears the owner's unread marks.

### Fixed
- Android: a reply rebuilt after a connection drop could show a paragraph twice, the second copy cut in the middle: the periodic snapshot of the run replaced the text while the replay was still adding its events on top.
- Android: opening an APK from the chat did nothing again: the permission to install packages had been removed by mistake, so Android refused to launch the installer from the app.
- Claude with subagents left running in the background: the turn now shows a «Waiting for the background subagents» step with the
  count of those still working, the subagents woken with `SendMessage` get their own card with the report they return, and an API
  error message (plan limit, expired login) closes the turn as an error with its quota card instead of leaving it open.
- Limits that Loro did not recognise: OpenCode's «this request would exceed your available credits» now shows as a quota limit, and
  an Antigravity result with an error status and some text is no longer taken for a finished turn.
- «Stop» pressed while a turn was still being prepared now stops it (the engine used to run the whole turn). Same for an
  orchestration before it starts an executor.
- A queued message that the client sent again after losing the answer is no longer run twice.
- A restart no longer throws away the uncommitted work of the executors' copies: it is saved as a patch in `interrupted-tasks`.
- Windows: nested scopes of parallel tasks now overlap; test, lint and build recipes run (`cmd.exe`, `gradlew.bat`, `python`); the
  server and what it starts run in UTF-8 mode (accents and emojis in diffs and pull requests).
- Fewer known test failures on Windows (88 to 40).
- A project opened on a subfolder of its repository: executors working in parallel no longer have every change counted as out of
  scope, or left unintegrated.
- Engines installed with npm (Homebrew, nvm) are now launched with their `node` when Loro starts by itself at login, and nvm
  versions sort by number.
- Linux: turning autostart off from the app no longer stops the server.
- Cutting `POST /chat/stream` while the copy is prepared no longer leaves the project busy until a restart.
- A damaged SQLite database no longer leaves the others without an encrypted backup; an unreadable `copies.json` is no longer
  overwritten with an empty list; abandoned-turn and scheduled-task notices are no longer lost to simultaneous writes.
- Windows: git, gh, npm and the other programs the server starts no longer open a console window each turn.
- Windows: a `.cmd` launcher (Antigravity or OpenCode installed that way) no longer receives, on its command line, text that
  `cmd.exe` would run as commands; Loro refuses with a clear message.
- The installers (`install.sh`, `install.ps1`) install the latest published release, not the development branch.
- Web: «Copy» no longer shows the check without having copied when opened over `http://IP:port` (it has a fallback and says
  so when it fails); texts that always came out in Spanish (engine card, security, welcome wizard, Git) now follow the
  language; code blocks, a turn's diff and Mermaid no longer have a fixed black background in light themes (and diagrams are
  redrawn when the theme changes); 9 colour combinations in the palettes now reach AA contrast.
- Android: the connection notice no longer touches state from the network thread; tapping a notice with the app closed opens
  its conversation once connected; text shared from another app is no longer lost on a cold start; switches without their
  own label have a name for TalkBack.
- The release help texts (`git tag …`) no longer carry old example version numbers.
- Settings and recipe files saved with a byte-order mark (Notepad, PowerShell 5.1) are read instead of discarded.
- "Attach to chat" copies the file with permissions only for you; a drive root on Windows can no longer be opened as a project.
- "Restart engine" also ends the engine's child processes, and a CLI that has not written yet is now stopped after a crash.
- Conflicted merges show their three versions with the same line endings on Windows.
- Web: import from Antigravity reports an error as an error, the update list shows its labels in Spanish, the phone menu
  takes focus and closes with Escape, and the messages area is announced as a log.
- Android: text typed in the notes, new-folder and checkpoint dialogs survives rotating the phone; a memories or skills file
  that is too big says so; the connection loss is reported once; a few texts are translated.
- Web: the tools tabs move with the arrow keys and the command palette announces its options to screen readers.
- Android: the terminal stops polling while the app is in the background and slows down after failures; cancelling a job no
  longer shows an error.
- The licence texts of the typefaces (OFL, Apache-2.0, Ubuntu) ship in `licenses/`; Dependabot also watches the editor
  bundle, and the release build pins PyInstaller.
- A message held by a client no longer stops the rest of the queue: only that message waits.
- A damaged `runs.sqlite3` no longer keeps the server from starting: it is kept as `.unreadable` and a new journal begins.
- Web: a bell in the toolbar (and «Recent notices» in «More») opens the history of notices with their actions.
- Android: the chat shows quotes, `####` headings and nested lists like the web.
- The tray tells you when a restart interrupted delegated tasks and where their unfinished work was saved.
- `SECURITY.md` documents that project commands and the orchestrator's automatic check run the project's own code.
- CI: the GitHub Actions of the workflows are pinned to a commit (Dependabot keeps them up to date); on Windows several tests that failed only because of the test setup now pass and the known-failures list is shorter.
- Android: holding a message to open its actions now takes about twice as long as the system's long press and is cancelled if you move or drag a selection handle, so text can be selected without the menu popping up.
- Web: the notices bell and the phone menu focus work in a real browser; the Mac permissions block no longer shows on Linux and Windows; Android: the «New folder» dialog survives rotating the phone.
- Windows: the whole server test suite now passes with no known failures. Along the way: a delegation scope such as `/etc` is refused on Windows too (it is not «absolute» there, but it leaves the project); the old data folder gets a junction when symbolic links are not allowed; the Eco example connector works on every system.

## [0.8.3] - 2026-12-19

### Added
- The packaged app (`Loro.app`, `Loro.exe`, `loro-api`) can update itself from the release on macOS, Windows and Linux: it downloads
  the build of its system, checks its SHA-256, swaps the program (keeping the old one until the new one starts, and putting it back
  if anything fails) and starts again.
- `scripts/package_release.py` and the `Release builds` workflow build the packaged app on macOS (Apple Silicon and Intel), Windows
  and Linux (x64 and arm64) when a release is published.
- Issue forms, a pull request template and a code of conduct.
- A signed Android APK in each release (`Loro-<version>-foss.apk` with its `.sha256`), and optional release signing from a local
  `keystore.properties` (never in Git).
- The team settings (aptitude and capabilities) can be applied or ignored from Activity, on the web and in Android.
- The installer gives a hint when it fails: no network, no permission or space, a Python that is too old (with its version) or folders
  that cannot be created. On macOS, Linux and Windows.
- Complete documentation in English, with a Spanish version: user guide, technical document, `SECURITY`, third-party notices, getting
  started, troubleshooting and architecture. The README has a fuller architecture diagram and the measured footprint of the server.
- Dependabot and CodeQL.
- README screenshots redone with the current interface.

### Fixed
- The Android release build failed its lint check (`InvalidFragmentVersionForActivityResult`) because another library brought in an old
  `androidx.fragment`.
- Welcome: after applying the connection the server switched to HTTPS and the browser showed «Unauthorized». It now opens normally.
- Installer: a port used by another program is no longer taken for a running Loro, and uninstalling stops the server.
- Windows: the tray icon is pinned next to the clock also on installs with a virtual environment.
- Windows: stopping an agent also kills its child processes, and the sockets are released after a connection restart.
- Windows: atomic file writes retry when another thread changes the same file.
- Windows: rejecting Codex changes in CRLF files no longer duplicates the carriage return.
- Windows: deleting a working copy removes its directory junctions without entering them.
- An upload that passes the limit no longer leaves its temporary file open.
- Activity counts again when it opens, and one-row buttons no longer cross.
- The updater starts again with its arguments and without the PyInstaller environment; `loro doctor` shows no paths or e-mails.
- Android: in the sheet that edits a queued message, tapping the server image selects it, so you can see it large and remove it.
- Android: «Compact» only appears for the engines that support it.

## [0.8.2] - 2026-12-18

### Added
- A natural Spanish voice that works without internet (DaveFX, from Piper) as an extra of the local voice, used by default for Spanish.
  If an extra of the local voice is missing, Loro says so and offers to update.
- The commands to install Claude Code, Codex, OpenCode and Antigravity on Windows are in the README and the user guide.

### Fixed
- Windows: Loro did not start by itself at login (`pythonw.exe` has no console and the server stopped before it could log).
- Windows: `loro` typed in a console stopped when the window was closed. It now goes on in the background (`--foreground` keeps the old
  behaviour).
- Windows: Loro's tools stopped with «Connection closed» when an answer contained characters such as `→` or `≤` (the bridge now speaks
  UTF-8 whatever the system encoding is), and one failing call no longer ends the bridge.
- Windows: restarting from the tray was aborted when connections were still open; hundreds of harmless `ConnectionResetError` lines no
  longer hide the real errors.
- Working copies can share heavy folders such as `node_modules` on Windows without administrator rights (a directory junction is used
  when a symbolic link is not allowed).
- A conversation started in a working copy that no longer exists goes on in the project instead of failing.
- The web on a phone: tools in the light theme, long attachments, the orchestrator's questions, the welcome screen, offline state and
  the login attempt limit.

## [0.8.1] - 2026-12-17

### Fixed
- If Loro closes while you follow the welcome guide, it says so clearly instead of showing «Failed to fetch».
- First version that can be reached from 0.8.0 with the update button.

## [0.8.0] - 2026-12-17

First public pre-release: the bridge server, the web client and the Android app to drive Claude Code, Codex, Antigravity and OpenCode
from a phone or a browser, with an orchestrator that splits work among agents, shared memories and skills, voice, and installers for
macOS, Linux and Windows.

Also in the first days: updating Loro from its own settings, finding agents installed outside the server's `PATH` (with the install
command of each system), Windows installer fixes (a freshly installed Python, the Python version without quotes PowerShell 5.1 breaks,
file types of the web whatever the Windows registry says), and how to uninstall on the three systems.

[Unreleased]: https://github.com/Izanx/Loro/compare/v0.8.5...HEAD
[0.8.5]: https://github.com/Izanx/Loro/compare/v0.8.3...v0.8.5
[0.8.3]: https://github.com/Izanx/Loro/compare/v0.8.2...v0.8.3
[0.8.2]: https://github.com/Izanx/Loro/compare/v0.8.1...v0.8.2
[0.8.1]: https://github.com/Izanx/Loro/compare/v0.8.0...v0.8.1
[0.8.0]: https://github.com/Izanx/Loro/releases/tag/v0.8.0
