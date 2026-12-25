"""Limits the operating system imposes on an engine process (block 13 of the 1.0).

Loro's own checks (protected paths, the no-push seal of a post) only see what goes through Loro. Here the system
itself holds the engine: it may write only in the folder of its turn (or its copy), the Git folder of that project,
temporary folders, caches and its own state; it may not read other engines' logins, the owner's keys nor Loro's
data; and, if the owner asks, it reaches the network only through Loro's proxy (`egress_proxy.py`).

- macOS: `sandbox-exec` (Seatbelt). A sandbox cannot be nested: when Loro holds an engine, Codex runs with its own
  sandbox off (`danger-full-access`) and Claude with its sandbox off; Loro's is the outer one.
- Linux: bubblewrap (`bwrap`) when installed; Loro never installs it. The network is not limited on Linux.
- Windows: not available (there is no way to hold a process by folders without administrator rights).

Before the first use Loro runs `true` inside a sandbox; when that fails nothing is held and the reason is shown.
"""

from __future__ import annotations

import contextlib
import logging
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import quote

from . import i18n, protected_paths

logger = logging.getLogger(__name__)

MODES = ("off", "team", "all")
DEFAULT_MODE = "team"

# Where each engine keeps its login, its conversations and its caches (relative to the home folder; a prefix, so
# `.claude` also covers `.claude.json` and the temporary files written next to it). It reads and writes there.
ENGINE_HOMES: dict[str, tuple[str, ...]] = {
    "claude": (".claude", ".config/claude", ".local/share/claude", ".local/state/claude", ".cache/claude"),
    "codex": (".codex",),
    "opencode": (".config/opencode", ".local/share/opencode", ".local/state/opencode", ".cache/opencode"),
    "agy": (".gemini", ".antigravity", ".config/antigravity", "Library/Application Support/Antigravity"),
    "gemini": (".gemini",),
    "qwen-code": (".qwen",),
    "goose": (".config/goose", ".local/share/goose", ".local/state/goose", "Library/Application Support/Block"),
    "copilot": (".copilot", ".config/github-copilot"),
    "kiro": (".kiro", ".local/share/kiro-cli", "Library/Application Support/kiro-cli"),
    "cursor": (".cursor", ".config/cursor", ".local/share/cursor-agent"),
    "kilo": (".kilocode", ".config/kilo", ".local/share/kilo", ".local/state/kilo"),
    "auggie": (".augment",),
    "mistral-vibe": (".vibe",),
    "devin": (".devin", ".config/devin", ".local/share/devin"),
}
# Every engine may write here: temporary folders and caches of the tools it runs.
_SHARED_HOME = ("Library/Caches", ".cache", ".npm", ".bun", ".local/state", ".gradle/caches", ".m2/repository")
_SHARED_ROOTS = ("/private/tmp", "/tmp", "/private/var/folders", "/var/folders", "/dev")
# Settings an agent could change to run something later outside its turn (hooks, MCP servers): never written.
_SETTINGS = (".claude/settings.json", ".claude/settings.local.json", ".codex/config.toml",
             ".config/opencode/opencode.json", ".config/opencode/opencode.jsonc", ".config/opencode/config.json",
             ".gemini/settings.json", ".gemini/config/mcp_config.json", ".gemini/config/hooks.json",
             ".claude/plugins/installed_plugins.json", ".codex/hooks.json", ".qwen/settings.json",
             ".config/goose/config.yaml")
# Folders with programs or plugins that the owner's next turn would run outside the limits: read, never written (review
# 0.9.0, S2). What an engine keeps in its caches (npx, OpenCode's packages) stays writable: SECURITY.md says so.
_CODE = (".local/share/claude/versions", ".local/share/cursor-agent/versions", ".bun/bin", ".bun/install/global",
         ".claude/hooks", ".claude/plugins/store", ".claude/plugins/marketplaces", ".claude/plugins/synced",
         ".claude/plugins/cache", ".codex/packages", ".codex/plugins", ".codex/rules",
         ".config/opencode/plugin", ".config/opencode/plugins", ".config/opencode/agent", ".config/opencode/agents",
         ".config/opencode/command", ".config/opencode/commands", ".config/opencode/tool", ".config/opencode/tools",
         ".gemini/extensions", ".gemini/config/plugins", ".gemini/config/sidecars", ".gemini/antigravity-cli/bin",
         ".gemini/antigravity-cli/plugin_cli_shims")
# Protected for downloads, but an engine needs them to work: its shell reads them for PATH, and the Mac keychain is
# reached through its own service (its files are encrypted).
_READABLE = frozenset({".zshrc", ".zshenv", ".zprofile", ".bashrc", ".bash_profile", ".profile", "Keychains"})

_get_settings: Callable[[], tuple[str, bool]] = lambda: (DEFAULT_MODE, False)  # noqa: E731
_is_post_copy: Callable[[str | Path], bool] = lambda folder: False  # noqa: E731
_proxy_port: Callable[[], int] = lambda: 0  # noqa: E731
_sealed_by: Callable[[str | Path], str] = lambda folder: ""  # noqa: E731
_network_free: Callable[[str | Path], bool] = lambda folder: False  # noqa: E731
_data_dir: Path | None = None
_checked: tuple[bool, str] | None = None


def configure(settings: Callable[[], tuple[str, bool]], is_post_copy: Callable[[str | Path], bool],
              data_dir: Path, proxy_port: Callable[[], int],
              sealed_by: Callable[[str | Path], str] = lambda _folder: "",
              network_free: Callable[[str | Path], bool] = lambda _folder: False) -> None:
    """`settings` gives (mode, limit the network) as the owner left them; `is_post_copy` tells a post at work,
    `sealed_by` its name and `network_free` whether the owner let it skip the proxy."""
    global _get_settings, _is_post_copy, _data_dir, _proxy_port, _sealed_by, _network_free
    _get_settings, _is_post_copy, _data_dir, _proxy_port = settings, is_post_copy, data_dir.resolve(), proxy_port
    _sealed_by, _network_free = sealed_by, network_free


def platform_kind() -> str:
    if sys.platform == "darwin":
        return "macos"
    if sys.platform.startswith("linux"):
        return "linux"
    return "windows" if os.name == "nt" else "other"


def _tool() -> str | None:
    kind = platform_kind()
    if kind == "macos":
        return shutil.which("sandbox-exec") or ("/usr/bin/sandbox-exec" if Path("/usr/bin/sandbox-exec").exists() else None)
    if kind == "linux":
        return shutil.which("bwrap")
    return None


def check(force: bool = False) -> tuple[bool, str]:
    """(it works here, why not): the sandbox is tried once with `true` inside."""
    global _checked
    if _checked is not None and not force:
        return _checked
    kind, tool = platform_kind(), _tool()
    if tool is None:
        reason = {
            "macos": i18n.t("This Mac has no sandbox-exec."),
            "linux": i18n.t("Install bubblewrap (bwrap) to use it on Linux."),
        }.get(kind, i18n.t("Not available on Windows yet: Loro keeps its own checks."))
        _checked = (False, reason)
        return _checked
    probe = Path("/nonexistent-loro-probe")
    if kind == "macos":
        cmd = [tool, "-p", f'(version 1)(allow default)(deny file-write* (subpath "{probe}"))', "/usr/bin/true"]
    else:
        cmd = [tool, "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "true"]
    try:
        done = subprocess.run(cmd, capture_output=True, timeout=10, check=False)  # noqa: S603 - fixed command
        ok = done.returncode == 0
        detail = done.stderr.decode("utf-8", "replace").strip()[:200]
    except (OSError, subprocess.TimeoutExpired) as exc:
        ok, detail = False, str(exc)
    if not ok:
        logger.warning("System limits unavailable: %s", detail)
    _checked = (ok, "" if ok else i18n.t("The system refused the sandbox: {}", detail or "?"))
    return _checked


def applies(folder: str | Path) -> bool:
    """Whether an engine started in `folder` now is held by the system."""
    mode, _ = _get_settings()
    if mode == "off" or (mode == "team" and not _is_post_copy(folder)):
        return False
    return check()[0]


def git_folders(folder: Path) -> list[Path]:
    """The Git folders a commit in `folder` writes to: its own `.git` and, for a worktree, the shared one."""
    for place in (folder, *folder.parents):
        dot = place / ".git"
        if dot.is_dir():
            return [dot]
        if dot.is_file():
            try:
                text = dot.read_text(encoding="utf-8", errors="replace").strip()
            except OSError:
                return []
            if not text.startswith("gitdir:"):
                return []
            own = Path(text.split(":", 1)[1].strip())
            own = (own if own.is_absolute() else (place / own)).resolve()
            # The `.git` file sits in the folder the engine may write: it could point anywhere and get that place
            # written by the next turn. Only a real worktree counts: `<repo>/.git/worktrees/<name>` with its
            # `commondir` leading back to that very `<repo>/.git` (review 1.0).
            shared = own.parent.parent
            if own.parent.name == "modules" or (own.parent.parent.name == "modules" and ".git" in own.parts):
                # A submodule: its Git folder lives inside the parent repository's `.git/modules/`.
                return [own] if ".git" in own.parts and (own / "HEAD").is_file() and (own / "objects").is_dir() else []
            if own.parent.name != "worktrees" or not _is_git_dir(shared):
                return []
            common = own / "commondir"
            try:
                named = Path(common.read_text(encoding="utf-8").strip())
            except OSError:
                return []
            if (named if named.is_absolute() else own / named).resolve() != shared:
                return []
            return [own, shared]
    return []


# What in a Git folder decides which code Git runs (hooks, filters, fsmonitor, ssh command, includes) or where it
# looks for the rest. An engine held by the system may commit (objects, refs, index, HEAD, logs) but never write
# these: the owner's next commit, terminal or IDE would run what it planted, outside the sandbox (REV10-A2).
GIT_LOCKED = ("hooks", "info", "config", "config.worktree", "commondir", "gitdir")
MAX_OTHER_GITS = 200  # the sandbox's rules travel in the command line


def git_locked(folders: list[Path]) -> list[Path]:
    """The places of `GIT_LOCKED` in each Git folder an engine may otherwise write."""
    return [folder / name for folder in folders for name in GIT_LOCKED]


def other_git_folders(gits: list[Path]) -> list[Path]:
    """The Git folders of the project's other worktrees and of its submodules, inside the shared `.git`. The engine may
    work with them, but their settings run code just the same."""
    found: list[Path] = []
    for shared in gits:
        with contextlib.suppress(OSError):
            found += [p for p in sorted((shared / "worktrees").iterdir()) if p.is_dir() and p not in gits]
        waiting = [shared / "modules"]
        while waiting and len(found) < MAX_OTHER_GITS:
            with contextlib.suppress(OSError):
                for place in sorted(waiting.pop().iterdir()):
                    if place.is_symlink() or not place.is_dir():
                        continue
                    if (place / "HEAD").is_file():
                        found.append(place)
                        waiting.append(place / "modules")
                    else:  # a submodule in a subfolder: `modules/libs/one`
                        waiting.append(place)
    return found[:MAX_OTHER_GITS]


def pinned(work: Path, gits: list[Path], others: list[Path]) -> list[Path]:
    """Folders an engine may write in but never rename or remove. Without this it swaps the whole `.git` for one with its
    own hooks, and the owner's next commit runs them outside the sandbox (review 0.9.0, S1): what is denied is a path,
    and moving a folder above it is not writing to it."""
    places = [work]
    for folder in [*gits, *others]:
        places.append(folder)
        for above in folder.parents:  # `.git/worktrees`, `.git/modules/libs`
            if ".git" not in above.parts:
                break
            places.append(above)
    return list(dict.fromkeys(places))


def _is_git_dir(path: Path) -> bool:
    return path.name == ".git" and (path / "HEAD").is_file() and (path / "objects").is_dir()


def _own_homes(engine: str) -> tuple[str, ...]:
    return ENGINE_HOMES.get(engine, (f".{engine}",))


def grant_files(grant: Any) -> list[Path]:
    """The files of one turn's grant of Loro's tools (`McpGrant`): the only ones its engine may read in `mcp`."""
    if grant is None:
        return []
    return [grant.grant_path, grant.claude_config_path, grant.opencode_config_path]


def plan(folder: str | Path, engine: str, *, read_only: bool = False,
         extra_writable: list[Path] | None = None, grant: Any = None) -> dict[str, list[Path]]:
    """What the sandbox allows: `work` (the turn's folder and its Git, writable even inside Loro's data), `write` folders, `write_prefix` (home entries), `hidden` secrets, `shown` carve-outs
    and `settings` files never written."""
    home = Path.home().resolve()
    work = Path(folder).expanduser().resolve()
    gits = [] if read_only else git_folders(work)
    if not read_only and (work / ".git").is_dir() and work / ".git" not in gits:
        gits.append(work / ".git")
    mine: list[Path] = [] if read_only else [work, *gits]
    others = other_git_folders(gits)
    write = list(mine) + [Path(root) for root in _SHARED_ROOTS] + [home / rel for rel in _SHARED_HOME] + list(extra_writable or [])
    own = [home / rel for rel in _own_homes(engine)]
    secrets, carved = protected_paths.secret_places()
    hidden = [place for place in secrets
              if place.name not in _READABLE
              and not any(place == mine or _starts(place, mine) for mine in own)]
    shown = list(carved)
    # Only this turn's grant, read by its MCP server: another turn's token would let it act as that turn (REV10-A4).
    shown += grant_files(grant)
    settings, code = [home / rel for rel in _SETTINGS], [home / rel for rel in _CODE]
    return {"work": mine, "code": code, "kept": _kept(home, [*settings, *code, *hidden]), "git_locked": git_locked([*gits, *others]),
            "pinned": [] if read_only else pinned(work, gits, others), "frozen": [work] if read_only else [], "write": write, "write_prefix": own, "hidden": hidden, "shown": shown,
            "settings": settings}


def _kept(home: Path, places: list[Path]) -> list[Path]:
    """The folders above what is closed, up to the home folder: moving one (`mv ~/.cache /tmp/c`) would carry what it
    holds to a place where nothing is denied (S7)."""
    return list(dict.fromkeys(above for place in places if place.is_relative_to(home)
                              for above in place.parents if above != home and above.is_relative_to(home)))


def _starts(path: Path, prefix: Path) -> bool:
    return str(path).startswith(str(prefix))


def _quote(path: Path) -> str:
    return '"' + str(path).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _real(path: Path) -> list[Path]:
    """The path and, when it differs, what it points to: Seatbelt matches the real path (`/tmp` is `/private/tmp`)."""
    try:
        resolved = path.resolve()
    except OSError:
        return [path]
    return [path] if resolved == path else [path, resolved]


# Local services that run what they are asked to with the owner's rights: containers and terminal multiplexers.
_SERVICE_SOCKETS = (r"/docker[^/]*\.sock$", r"/podman[^/]*\.sock$", r"/containerd[^/]*\.sock$", r"/tmux-[0-9]+/",
                    r"/\.colima/", r"/\.orbstack/", r"/\.lima/", r"/\.docker/run/")

# `open -a` and Apple events ask macOS's own services to start programs and drive apps outside the limits.
LAUNCH_SERVICES_DENIED = (
    '(deny mach-lookup (global-name "com.apple.coreservices.launchservicesd") (global-name "com.apple.lsd.open")'
    ' (global-name "com.apple.lsd.mapdb") (global-name "com.apple.coreservices.appleevents")'
    ' (global-name "com.apple.CoreServices.coreservicesd"))'
)


def seatbelt_profile(rules: dict[str, list[Path]], network: bool) -> str:
    """The Seatbelt profile for `plan`'s rules (later rules win)."""
    lines = ["(version 1)", "(allow default)", "(deny file-write*)", LAUNCH_SERVICES_DENIED]
    writable = [p for place in rules["write"] for p in _real(place)]
    if writable:
        lines.append("(allow file-write* " + " ".join(f"(subpath {_quote(p)})" for p in writable) + ")")
    prefixes = [p for place in rules["write_prefix"] for p in _real(place)]
    if prefixes:
        lines.append("(allow file-write* " + " ".join(
            f'(regex #"^{re.escape(str(p))}")' for p in prefixes) + ")")
    homes = [p for place in rules["write_prefix"] if place.is_dir() for p in _real(place)]
    if homes:  # never moved or removed: a renamed folder with a link in its place would free its settings (REV10-M7)
        lines.append("(deny file-write-unlink " + " ".join(f"(literal {_quote(p)})" for p in homes) + ")")
    kept = [p for place in rules.get("kept", []) for p in _real(place)]
    if kept:
        lines.append("(deny file-write-unlink " + " ".join(f"(literal {_quote(p)})" for p in kept) + ")")
    code = [p for place in rules.get("code", []) for p in _real(place)]
    if code:
        lines.append("(deny file-write* " + " ".join(f"(subpath {_quote(p)})" for p in code) + ")")
    settings = [p for place in rules["settings"] for p in _real(place)]
    if settings:
        lines.append("(deny file-write* " + " ".join(f"(literal {_quote(p)})" for p in settings) + ")")
    hidden = [p for place in rules["hidden"] for p in _real(place)]
    if hidden:
        lines.append("(deny file-read* file-write* " + " ".join(f"(subpath {_quote(p)})" for p in hidden) + ")")
    shown = [p for place in rules["shown"] for p in _real(place)]
    if shown:
        lines.append("(allow file-read* " + " ".join(f"(subpath {_quote(p)})" for p in shown) + ")")
    frozen = [p for place in rules.get("frozen", []) for p in _real(place)]
    if frozen:  # read only even when the folder is below a temporary one
        lines.append("(deny file-write* " + " ".join(f"(subpath {_quote(p)})" for p in frozen) + ")")
    work = [p for place in rules["work"] for p in _real(place)]
    if work:  # a post's copy lives in Loro's data folder, which is hidden
        lines.append("(allow file-read* file-write* " + " ".join(f"(subpath {_quote(p)})" for p in work) + ")")
    locked = [p for place in rules.get("git_locked", []) for p in _real(place)]
    if locked:  # after `work`, which holds them: the Git settings that run code are never written
        lines.append("(deny file-write* " + " ".join(f"(subpath {_quote(p)})" for p in locked) + ")")
    fixed = [p for place in rules.get("pinned", []) for p in _real(place)]
    if fixed:
        lines.append("(deny file-write-unlink " + " ".join(f"(literal {_quote(p)})" for p in fixed) + ")")
    if network:
        lines += ["(deny network-outbound)", '(allow network-outbound (remote ip "localhost:*"))',
                  "(allow network-outbound (remote unix-socket))",
                  "(deny network-outbound " + " ".join(f'(regex #"{rx}")' for rx in _SERVICE_SOCKETS) + ")"]
    return "".join(lines)


def bwrap_arguments(rules: dict[str, list[Path]]) -> list[str]:
    """The bubblewrap arguments for `plan`'s rules (later mounts cover earlier ones). Missing paths are skipped."""
    args = ["--die-with-parent", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc"]
    for place in [*rules["write"], *rules["write_prefix"]]:
        if place.exists() and str(place) != "/dev":
            args += ["--bind", str(place), str(place)]
    # Above the closed places: a mount point cannot be renamed. Outermost first, so none covers another.
    for place in sorted(rules.get("kept", []), key=lambda p: len(p.parts)):
        if place.is_dir() and any(place.is_relative_to(w) for w in [*rules["write"], *rules["write_prefix"]]):
            args += ["--bind", str(place), str(place)]
    for place in rules.get("code", []):
        if place.is_dir():
            args += ["--ro-bind", str(place), str(place)]
        elif place.parent.is_dir() and any(place.is_relative_to(w) for w in [*rules["write"], *rules["write_prefix"]]):
            args += ["--tmpfs", str(place)]  # what is created there vanishes with the turn
    for place in rules["settings"]:
        if place.is_file():
            args += ["--ro-bind", str(place), str(place)]
    for place in rules["hidden"]:
        if place.is_dir():
            args += ["--tmpfs", str(place)]
        elif place.exists():
            args += ["--ro-bind", "/dev/null", str(place)]
    for place in rules["shown"]:
        if place.exists():
            args += ["--ro-bind", str(place), str(place)]
    for place in rules["work"]:  # a post's copy lives in Loro's data folder, which is hidden
        if place.exists():
            args += ["--bind", str(place), str(place)]
    for place in rules.get("frozen", []):  # read only even when the folder is below a temporary one
        if place.exists():
            args += ["--ro-bind", str(place), str(place)]
    for place in rules.get("pinned", []):  # a mount point can be neither renamed nor removed
        if place.exists() and place not in rules["work"]:
            args += ["--bind", str(place), str(place)]
    for place in rules.get("git_locked", []):  # the Git settings that run code are never written
        if place.exists():
            args += ["--ro-bind", str(place), str(place)]
        elif place.name in ("hooks", "info"):  # one created now would be read by the owner's Git: it vanishes
            args += ["--tmpfs", str(place)]
    return args


def sweep(folder: str | Path) -> None:
    """After a turn on Linux: bubblewrap cannot forbid creating a file that is not there without leaving one behind, and
    a `commondir` planted in a project's main `.git` (which never has one) sends the owner's Git to other hooks."""
    if platform_kind() != "linux" or not applies(folder):
        return
    for place in git_folders(Path(folder).expanduser().resolve()):
        planted = place / "commondir"
        if place.name == ".git" and (planted.is_file() or planted.is_symlink()):
            logger.warning("A held engine left %s: removed", planted)
            with contextlib.suppress(OSError):
                planted.unlink()


def proxy_environment(port: int, who: str = "") -> dict[str, str]:
    """Variables that send an engine's web traffic through Loro's proxy (local addresses go direct). `who` travels as
    the proxy user name, so a refusal can say which post or engine asked (it is a label, not a secret)."""
    user = quote(who[:60], safe="") + "@" if who else ""
    url = f"http://{user}127.0.0.1:{port}"
    return {"HTTPS_PROXY": url, "HTTP_PROXY": url, "https_proxy": url, "http_proxy": url,
            "ALL_PROXY": url, "all_proxy": url, "NO_PROXY": "localhost,127.0.0.1,::1",
            "no_proxy": "localhost,127.0.0.1,::1", "NODE_USE_ENV_PROXY": "1"}


def wrap(cmd: list[str], folder: str | Path, engine: str, env: dict[str, str], *,
         read_only: bool = False, grant: Any = None) -> tuple[list[str], dict[str, str]]:
    """The command and environment to start the engine with: unchanged when the system does not hold it."""
    if not cmd or not applies(folder):
        return cmd, env
    rules = plan(folder, engine, read_only=read_only, grant=grant)
    tool = _tool()
    assert tool is not None  # `applies` checked it
    _, network = _get_settings()
    # A post's seal on Git's push lives in its environment, which it may undo: only the proxy, which refuses the
    # places where code is published, is certain, so a post goes through it (REV10-M8) unless the owner gave it a
    # free network (then only «Limit the network», for every turn, still holds it).
    network = network or (_is_post_copy(folder) and not _network_free(folder))
    if platform_kind() == "macos":
        port = _proxy_port() if network else 0
        wrapped = [tool, "-p", seatbelt_profile(rules, network), *cmd]
        who = _sealed_by(folder) or engine
        return wrapped, ({**env, **proxy_environment(port, who)} if port else env)
    return [tool, *bwrap_arguments(rules), "--", *cmd], env


def status() -> dict[str, Any]:
    """What Settings show: whether it works here, why not, and what each mode holds."""
    ok, reason = check()
    mode, network = _get_settings()
    kind = platform_kind()
    return {"available": ok, "reason": reason, "platform": kind, "mode": mode, "network": network,
            "network_available": ok and kind == "macos", "proxy_port": _proxy_port()}
