"""The project files a memory talks about: what is needed to tell when the code it describes has changed."""

from __future__ import annotations

import re
from pathlib import Path

# A path with folders and an extension, or a bare file name with a known extension. The text it reads is at most 2000
# characters, and a start is only tried where a word begins, so a long line of `a/a/a/…` costs milliseconds.
_PATH = re.compile(
    r"(?<![\w/.-])((?:[\w.-]+/)+[\w.-]+\.[A-Za-z0-9]{1,8}"
    r"|[\w-]+\.(?:py|kt|kts|js|ts|html|css|md|json|toml|yml|yaml|sh|ps1|txt))(?![\w/-])"
)


def mentioned_paths(text: str, root: Path, limit: int = 8) -> list[str]:
    """Project files a memory names, relative to `root` with `/`. Only files that exist: a word with a dot is not a path,
    and a bare name counts only if it is there as it is (the tree is not searched). Nothing outside the project,
    not even through a link that leaves it."""
    try:
        base = root.resolve()
    except OSError:
        return []
    if not base.is_dir():
        return []
    found: list[str] = []
    for raw in dict.fromkeys(m.group(1) for m in _PATH.finditer(text.replace("\\", "/"))):
        try:
            candidate = (base / raw).resolve()
            inside = base in candidate.parents and candidate.is_file()
        except (OSError, ValueError):
            continue
        if inside:
            relative = candidate.relative_to(base).as_posix()
            if relative not in found:
                found.append(relative)
        if len(found) == limit:
            break
    return found
