"""Update checks for the server, the Android app and the agent CLIs, and running a CLI's update.

Loro releases are Git tags in the project repository: `server-vX.Y.Z` and `app-vX.Y.Z`. They are read
with `git ls-remote`, which works with any host (a private server today, GitHub later).
"""

from __future__ import annotations

import json
import locale
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import app_update, engine_manifests, i18n
from .setup_help import classify_git_error

ENGINE_NAMES = engine_manifests.NAMES
# engine -> (Homebrew cask, npm package): where the latest version is published.
_PACKAGES = {
    "claude": ("claude-code", "@anthropic-ai/claude-code"),
    "codex": ("codex", "@openai/codex"),
    "opencode": ("", "opencode-ai"),
    "agy": ("antigravity-cli", ""),
}
# engine -> GitHub repository whose latest release is the newest version. OpenCode's 2.x line is published there
# and as binaries, while its npm package stayed on 1.x: reading npm alone told people there was nothing new.
_RELEASES = {"opencode": "anomalyco/opencode"}
_REPO_URL = re.compile(r"^(https://|ssh://|git@[\w.\-]+:)[\w.\-~/:@%]+$")
# Where the public project lives: the repository the server checks for new versions unless the owner gives another.
DEFAULT_REPOSITORY = "https://github.com/Izanx/Loro.git"
_GITHUB = re.compile(r"^https://github\.com/([\w.\-]+)/([\w.\-]+?)(?:\.git)?/?$")
_BREW = ("/opt/homebrew/bin/brew", "/usr/local/bin/brew", "/home/linuxbrew/.linuxbrew/bin/brew")


def parse_version(text: str) -> tuple[int, ...]:
    match = re.search(r"\d+(?:\.\d+)+", text or "")
    return tuple(int(part) for part in match.group(0).split(".")) if match else ()


def version_text(text: str) -> str:
    return ".".join(str(part) for part in parse_version(text))


def is_newer(latest: str, installed: str) -> bool:
    new, old = parse_version(latest), parse_version(installed)
    return bool(new and old) and new > old


def is_major_jump(latest: str, installed: str) -> bool:
    """A new first number (1.x to 2.x): the CLI itself asks for explicit consent, and so do we."""
    new, old = parse_version(latest), parse_version(installed)
    return bool(new and old) and new[0] > old[0]


# Major versions (the first number) of each engine that Loro has been tested with. An update that would move an
# engine to a major version not listed here is blocked: a new first number can change what Loro relies on.
# To allow one, test the engine with it and add its number here (see CONTRIBUTING.md).
TESTED_MAJORS: dict[str, set[int]] = {
    "claude": {2},
    "codex": {0},
    "agy": {1},
    # 2 was unlocked on 2026-12-09 BEFORE testing it, by the owner's decision (the engine was not in use):
    # test an OpenCode conversation on 2.x and either keep it or take the 2 out.
    "opencode": {1, 2},
}


def major_blocked(engine: str, latest: str, installed: str) -> bool:
    """The update would reach a major version Loro has not been tested with."""
    return is_major_jump(latest, installed) and parse_version(latest)[0] not in TESTED_MAJORS.get(engine, set())


def valid_repository(url: str) -> bool:
    """Only plain https/ssh addresses: Git has transports (`ext::`) that run commands."""
    return bool(_REPO_URL.match(url or ""))


def releases_from_tags(listing: str) -> dict[str, str]:
    """The newest version of each kind from `git ls-remote --tags`. A server release is tagged `server-vX.Y.Z` or just
    `vX.Y.Z`, an app release `app-vX.Y.Z`. `server_tag` is the tag of the newest server version (to download it)."""
    latest: dict[str, tuple[int, ...]] = {}
    tags: dict[str, str] = {}
    for name, number in re.findall(r"refs/tags/((?:server-|app-)?v(\d+(?:\.\d+)+))(?:\^\{\})?$", listing, re.M):
        kind = "app" if name.startswith("app-") else "server"
        parsed = tuple(int(p) for p in number.split("."))
        if parsed > latest.get(kind, ()):
            latest[kind] = parsed
            tags[kind] = name
    result = {kind: ".".join(str(p) for p in value) for kind, value in latest.items()}
    if "server" in tags:
        result["server_tag"] = tags["server"]
    return result


def github_archive_url(repository: str, tag: str) -> str:
    """The zip of a tag in a GitHub repository, or "" for any other host: only GitHub is downloaded from by itself."""
    found = _GITHUB.match(repository or "")
    if not found or not re.fullmatch(r"[\w.\-]+", tag or ""):
        return ""
    return f"https://github.com/{found.group(1)}/{found.group(2)}/archive/refs/tags/{tag}.zip"


def can_self_update() -> bool:
    """True when Loro can replace itself: installed with pip inside its own environment (what the installer makes), or the
    packaged app with a build in the release. Not a source checkout, not a system Python."""
    if getattr(sys, "frozen", False):
        return app_update.can_update_packaged()  # the packaged app updates from the zip of the release, not with pip
    if sys.prefix == sys.base_prefix:
        return False
    return "site-packages" in Path(__file__).resolve().parts


def run_server_update(archive_url: str, timeout: int = 900) -> tuple[bool, str]:
    """`pip install --upgrade` of the new version into the environment Loro runs from. (ok, last lines of the output)."""
    command = [sys.executable, "-m", "pip", "install", "--upgrade", "--prefer-binary", "--disable-pip-version-check", archive_url]
    try:
        # pip writes in its own locale (the console's on Windows): read it the same way, never failing on a byte.
        done = subprocess.run(command, capture_output=True, text=True, encoding=locale.getpreferredencoding(False),
                              errors="replace", timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    tail = "\n".join((done.stdout + done.stderr).strip().splitlines()[-12:])
    return done.returncode == 0, tail


_GIT_ERRORS = {
    "auth": i18n.mark("The repository asks for credentials the server computer has not stored."),
    "network": i18n.mark("Could not connect to the repository."),
    "not_found": i18n.mark("Repository not found."),
    "certificate": i18n.mark("Git rejects the server certificate."),
    "other": i18n.mark("The repository did not answer."),
}


def read_releases(repository: str) -> tuple[dict[str, str], str, str]:
    """(latest versions by kind, error message in Spanish, error kind for the help)."""
    if not repository:
        return {}, i18n.t("Give the address of the project repository."), "missing"
    if not valid_repository(repository):
        return {}, i18n.t("The repository address is not valid (use https:// or git@server:path)."), "invalid"
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_SSH_COMMAND": "ssh -o BatchMode=yes"}
    try:
        proc = subprocess.run(
            ["git", "-c", "protocol.ext.allow=never", "ls-remote", "--tags", "--", repository],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, env=env,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {}, i18n.t("Could not query the repository (is Git installed and is there a connection?)."), "network"
    if proc.returncode != 0:
        kind = classify_git_error(proc.stderr)
        return {}, i18n.t(_GIT_ERRORS[kind]), kind
    releases = releases_from_tags(proc.stdout)
    if releases:
        return releases, "", ""
    return {}, i18n.t("The repository has no published versions yet."), "empty"


def _fetch_json(url: str) -> dict[str, Any]:
    """Prefer curl: it uses the system certificates and has a total time limit. In the packaged macOS app the
    same requests made with urllib stayed connecting for minutes (cause not identified)."""
    curl = shutil.which("curl")
    if curl:
        proc = subprocess.run(
            [curl, "-sfL", "--connect-timeout", "5", "--max-time", "10", "-A", "loro-update-check", "--", url],
            capture_output=True, timeout=15, stdin=subprocess.DEVNULL,
        )
        if proc.returncode != 0:
            raise OSError(i18n.t("curl ended with code {}", proc.returncode))
        body = proc.stdout.decode("utf-8", errors="replace")
    else:
        request = urllib.request.Request(url, headers={"User-Agent": "loro-update-check"})
        with urllib.request.urlopen(request, timeout=8) as response:
            body = response.read().decode()
    data = json.loads(body)
    return data if isinstance(data, dict) else {}


def _from_homebrew(binary: str) -> bool:
    return "Caskroom" in os.path.realpath(binary) or "Cellar" in os.path.realpath(binary)


def latest_engine_version(engine: str, binary: str, fetch: Callable[[str], dict[str, Any]] = _fetch_json) -> str:
    cask, npm = _PACKAGES.get(engine, ("", ""))
    if engine in _RELEASES:
        try:
            latest = version_text(str(fetch(f"https://api.github.com/repos/{_RELEASES[engine]}/releases/latest").get("tag_name") or ""))
        except (OSError, ValueError, subprocess.TimeoutExpired):
            latest = ""
        if latest:
            return latest
    if cask and (_from_homebrew(binary) or not npm):
        url = f"https://formulae.brew.sh/api/cask/{cask}.json"
    elif npm:
        url = f"https://registry.npmjs.org/{npm}/latest"
    else:
        return ""
    try:
        return version_text(str(fetch(url).get("version") or ""))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return ""


def installed_version(binary: str) -> str:
    try:
        proc = subprocess.run([binary, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=30, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return version_text(proc.stdout or proc.stderr)


def engine_status(engine: str, binary: str | None) -> dict[str, Any]:
    installed = installed_version(binary) if binary else ""
    latest = latest_engine_version(engine, binary) if binary else ""
    return {
        "id": engine, "name": ENGINE_NAMES.get(engine, engine), "installed": installed, "latest": latest,
        "available": bool(binary), "update_available": is_newer(latest, installed),
        "blocked": major_blocked(engine, latest, installed),
    }


def update_command(engine: str, binary: str, target: str = "", major: bool = False) -> list[str]:
    """Fixed by the server: a client only chooses which engine. OpenCode is asked for the exact version found,
    because its own idea of "the latest" can be older than the release published. `major` changes nothing in the
    command: no `opencode upgrade` knows a `--major` flag (1.x on Windows printed its help and failed, 21-dic); the
    major-version check is Loro's, before running anything."""
    cask = _PACKAGES.get(engine, ("", ""))[0]
    brew = next((path for path in _BREW if Path(path).is_file()), None)
    if cask and brew and _from_homebrew(binary):
        return [brew, "upgrade", "--cask", cask]
    if engine == "opencode":
        return [binary, "upgrade", *([f"v{target}"] if parse_version(target) else [])]
    return [binary, "update"]


def run_engine_update(engine: str, binary: str, target: str = "", major: bool = False) -> tuple[bool, str]:
    extra = os.pathsep.join(str(Path(p).parent) for p in _BREW)
    env = {**os.environ, "PATH": f"{os.environ.get('PATH', '')}{os.pathsep}{extra}"}
    try:
        proc = subprocess.run(
            # The CLIs write UTF-8 (an emoji in Codex's «Update ran successfully!»): never the Windows code page.
            update_command(engine, binary, target, major), capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=600,
            env=env, stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        return False, i18n.t("The update took more than 10 minutes and was stopped.")
    except OSError as exc:
        return False, i18n.t("Could not run the update: {}", exc)
    raw = proc.stdout + "\n" + proc.stderr
    # Terminal control codes and the block-drawn logo are noise on a screen.
    output = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", raw)
    lines = [line for line in output.splitlines() if line.strip() and not re.search(r"[\u2580-\u259f]{3}", line)]
    # Some CLIs print "failed" and still exit with 0: the text decides, not only the exit code.
    failed = proc.returncode != 0 or any(re.search(r"\b(upgrade|update) failed\b", line, re.I) for line in lines)
    if not failed:
        # npm's warnings after a good update (on Windows it cannot delete the old .exe while a Codex runs) read like an
        # error and hide the result: they are left out, and a failure keeps them.
        lines = [line for line in lines if not re.match(r"\s*npm (warn|WARN)\b", line)] or lines
    return not failed, "\n".join(lines[-12:])
