# Changelog

All notable changes to Loro. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project is
still in pre-release (0.x): details may change between versions. [Versión en español](CHANGELOG.es.md).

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

[Unreleased]: https://github.com/Izanx/Loro/compare/v0.8.3...HEAD
[0.8.3]: https://github.com/Izanx/Loro/compare/v0.8.2...v0.8.3
[0.8.2]: https://github.com/Izanx/Loro/compare/v0.8.1...v0.8.2
[0.8.1]: https://github.com/Izanx/Loro/compare/v0.8.0...v0.8.1
[0.8.0]: https://github.com/Izanx/Loro/releases/tag/v0.8.0
