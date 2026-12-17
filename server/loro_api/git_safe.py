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
