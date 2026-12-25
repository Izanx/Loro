"""Git options for the places where Loro runs `git` in a folder an agent can write to.

`.git/config` and `.git/hooks` live inside that folder. An agent in a sandbox can plant
`core.fsmonitor = /path/script` there, and the next `git status` Loro runs (outside the sandbox, as the user
of the server) executes it; a commit hook does the same on `git commit`.
"""

from __future__ import annotations

import os

# Never run the repository's file system monitor: `git status` and `git diff` would execute what it names.
NO_FSMONITOR = ["-c", "core.fsmonitor=false"]
# For what an agent asks Loro to do (`loro_git commit`): no repository script either.
NO_SCRIPTS = [*NO_FSMONITOR, "-c", f"core.hooksPath={os.devnull}"]


_DIFFING = ("diff", "show", "log")


def safe_args(args: tuple[str, ...] | list[str]) -> list[str]:
    """Adds `--no-ext-diff --no-textconv` to a Git command that prints diffs.

    `diff.external` and `diff.<name>.textconv` come from `.git/config` and `.gitattributes`, which an agent can write;
    without these two options the next diff Loro shows would run the program they name."""
    items = list(args)
    if items and items[0] in _DIFFING:
        extra = [flag for flag in ("--no-ext-diff", "--no-textconv") if flag not in items]
        items[1:1] = extra
    return items


# Subcommands that only read (or only stage): no repository hook has any business running for them (`git status` and `git add`
# touch the index and fire `post-index-change`). Commit-like ones keep the owner's own hooks, which they installed on purpose.
READ_ONLY = frozenset({"status", "diff", "show", "log", "ls-files", "ls-tree", "rev-parse", "blame", "cat-file",
                       "for-each-ref", "show-ref", "diff-index", "diff-files", "describe", "shortlog", "grep", "add"})

_FILTER_PARTS = {"clean", "smudge", "process"}
_DANGEROUS_EXACT = {"core.sshcommand", "core.askpass", "diff.external", "core.pager", "core.editor", "core.gitproxy"}
# A remote can name the program Git runs on the other end of a local or ssh transport.
_REMOTE_PROGRAMS = {"uploadpack": "git-upload-pack", "receivepack": "git-receive-pack"}
# `ext::` URLs run a command (a remote's url, or one an `insteadOf` rewrites to it): never from Loro's Git.
ALWAYS = ["-c", "protocol.ext.allow=never"]


def local_overrides(root: str | os.PathLike[str]) -> list[str]:
    """`-c` options that cancel what the repository's own `.git/config` could make Git run.

    That file sits in a folder an agent can write. Besides `core.fsmonitor` (always off) and the hooks, Git also runs
    programs named by `filter.<x>.clean|smudge|process` (with a `.gitattributes` line), `merge.<x>.driver`,
    `diff.<x>.textconv|command`, `core.sshCommand`, `credential.helper` and `gpg.*.program`. Only what the LOCAL file
    defines is cancelled: what the owner put in their own global configuration is theirs and stays."""
    import subprocess

    try:
        # `--includes`: an `[include]` (or `[includeIf]`) in the local file brings settings Git applies when it runs,
        # so they are cancelled too (REV10-A3).
        done = subprocess.run(["git", "-C", str(root), "-c", "core.fsmonitor=false", "config", "--local", "--includes",
                               "--name-only", "--list", "-z"],
                              capture_output=True, timeout=3, check=False)
    except (OSError, subprocess.SubprocessError):
        return []
    if done.returncode != 0:
        return list(ALWAYS)
    out: list[str] = list(ALWAYS)
    for key in sorted(set(done.stdout.decode("utf-8", "replace").split("\0"))):
        low = key.lower()
        parts = low.split(".")
        if not key:
            continue
        if parts[0] == "filter" and len(parts) >= 3 and parts[-1] in _FILTER_PARTS:
            out += ["-c", f"{key}=", "-c", f"{key.rsplit('.', 1)[0]}.required=false"]
        elif parts[0] == "merge" and len(parts) >= 3 and parts[-1] == "driver" or parts[0] == "diff" and len(parts) >= 3 and parts[-1] in {"textconv", "command"} or low in _DANGEROUS_EXACT or (parts[0] == "credential" and parts[-1] == "helper"):
            out += ["-c", f"{key}="]
        elif parts[0] == "gpg" and parts[-1] == "program":
            default = {"program": "gpg", "openpgp": "gpg", "ssh": "ssh-keygen", "x509": "gpgsm"}.get(parts[1] if len(parts) > 2 else "program", "gpg")
            out += ["-c", f"{key}={default}"]
        elif low == "gpg.ssh.defaultkeycommand":  # Git runs it to choose the key of a signed commit (S6)
            out += ["-c", f"{key}="]
    return out


# Git takes the FIRST `remote.<x>.uploadpack|receivepack` it reads, the repository's before a `-c`: only the
# command's own option replaces it (REV10-A3).
_TRANSPORT_FLAGS = {"fetch": "--upload-pack=git-upload-pack", "pull": "--upload-pack=git-upload-pack",
                    "ls-remote": "--upload-pack=git-upload-pack", "push": "--receive-pack=git-receive-pack"}


def with_own_transport(args: tuple[str, ...] | list[str]) -> list[str]:
    """The arguments with Git's own upload/receive programs named right after a fetch, pull, ls-remote or push."""
    items = list(args)
    skip = False
    for index, item in enumerate(items):
        if skip:
            skip = False
        elif item == "-c":
            skip = True
        elif not item.startswith("-"):
            flag = _TRANSPORT_FLAGS.get(item)
            if flag and not any(i.startswith(flag.split("=", 1)[0]) for i in items):
                items.insert(index + 1, flag)
            break
    return items


def hardened(root: str | os.PathLike[str], args: tuple[str, ...] | list[str]) -> list[str]:
    """The `-c` options (to go before the subcommand) and the arguments of a Git command that runs in `root`."""
    items = with_own_transport(safe_args(args))
    head = [*NO_FSMONITOR, *local_overrides(root)]
    command, skip = "", False
    for item in items:  # the first word that is not an option nor the value of a `-c`
        if skip:
            skip = False
        elif item == "-c":
            skip = True
        elif not item.startswith("-"):
            command = item
            break
    if command in READ_ONLY:
        head += ["-c", f"core.hooksPath={os.devnull}"]
    return [*head, *items]
