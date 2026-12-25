"""Paths Loro never hands out, whatever an agent (or an injected prompt) asks.

`[[SEND_FILE:...]]` turns any existing path into a download. The owner is the only reader, but a
prompt injection can make the agent attach credentials to the chat (and from there to a screenshot,
a relay packet or a shared export), so the places where secrets live are refused.
"""

from __future__ import annotations

from pathlib import Path

# Relative to the home folder: directories (everything below) and single files.
_HOME_PROTECTED = (
    ".ssh", ".aws", ".gnupg", ".kube", ".azure", ".docker", ".config/gcloud", ".config/gh",
    ".netrc", ".npmrc", ".pypirc", ".git-credentials", ".config/git/credentials",
    ".codex/auth.json", ".claude/.credentials.json", ".gemini/oauth_creds.json",
    ".config/opencode/auth.json", ".local/share/opencode/auth.json", ".gemini/antigravity-cli/antigravity-oauth-token",
    # The agents that work through ACP.
    ".qwen/oauth_creds.json", ".qwen/.env", ".copilot", ".config/github-copilot", ".local/share/kiro-cli",
    "Library/Application Support/kiro-cli", ".config/goose/secrets.yaml", ".config/cursor/auth.json",
    ".cline/data/secrets.json", ".local/share/kilo/auth.json", ".augment/session.json", ".vibe/.env",
    ".local/share/devin", ".config/devin", ".qoder", ".kimi/credentials", ".kimi/config.toml",
    "Library/Keychains",
    # Shell startup files, histories and CLI settings: keys end up written in them.
    ".zshrc", ".zshenv", ".zprofile", ".zsh_history", ".bashrc", ".bash_profile", ".bash_history", ".profile",
    ".claude.json", ".codex/config.toml", ".env",
    # FSG-20: more places that hold keys, and the folders of the Mac's private data.
    ".pgpass", ".my.cnf", ".vault-token", ".terraformrc", ".gradle/gradle.properties", ".m2/settings.xml",
    ".huggingface/token", ".cache/huggingface/token", ".config/hub", "Library/Messages", "Library/Cookies",
)

_extra: list[Path] = []
_allowed: list[Path] = []


def protect(path: Path) -> None:
    """Also protect `path` (Loro's data folder: it holds the API token)."""
    resolved = path.expanduser().resolve()
    if resolved not in _extra:
        _extra.append(resolved)


def allow(path: Path) -> None:
    """Carve a folder out of a protected one (the working copies of parallel delegations live there)."""
    resolved = path.expanduser().resolve()
    if resolved not in _allowed:
        _allowed.append(resolved)


# Folders of the data directory where agents legitimately work and produce files: the working copies of parallel
# delegations, the sandbox of «turno transaccional» and the user's skills.
_WORK_SUBDIRS = ("worktrees", "sandbox_worktrees", "skills", "copies")


def protect_data_dir(data_dir: Path) -> None:
    """Protect Loro's data folder (API token, databases) except the places where agents work."""
    protect(data_dir)
    for name in _WORK_SUBDIRS:
        allow(data_dir / name)


def secret_places() -> tuple[list[Path], list[Path]]:
    """(protected places, places carved out of them): what the system limits of block 13 hide from engines."""
    home = Path.home().resolve()
    return [home / relative for relative in _HOME_PROTECTED] + list(_extra), list(_allowed)


def is_home_or_above(folder: Path) -> bool:
    """True for the personal folder, anything above it, and the root of any drive (FAB84-16: `D:\\` is not above `C:\\Users`)."""
    try:
        resolved = folder.resolve()
        return Path.home().resolve().is_relative_to(resolved) or resolved.parent == resolved
    except OSError:
        return False


def is_within(child: Path, root: Path) -> bool:
    """True when `child` is `root` or lives below it (a real path test, not a string prefix)."""
    try:
        return child.resolve().is_relative_to(root.resolve())
    except OSError:
        return False


def _inside(path: Path, root: Path) -> bool:
    """`path` is `root` or below it, ignoring case: macOS and Windows open `~/.SSH` as `~/.ssh`.

    On a case-sensitive system this only refuses a few more paths, which is the safe side.
    """
    mine = [part.casefold() for part in path.parts]
    theirs = [part.casefold() for part in root.parts]
    return mine[: len(theirs)] == theirs


def is_protected(path: Path) -> bool:
    """True for credential folders/files in the home folder and for anything registered with `protect`."""
    resolved = path.expanduser().resolve()  # follows symlinks: a link to ~/.ssh/id_rsa is still protected
    home = Path.home().resolve()
    if any(_inside(resolved, root) for root in _allowed):
        return False
    roots = [home / relative for relative in _HOME_PROTECTED] + _extra
    return any(_inside(resolved, root) for root in roots)
