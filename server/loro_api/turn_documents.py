"""The documents a turn creates, for the artifact gallery of any engine (CAP-23).

Only Antigravity says which documents it writes. For the others Loro looks at the project folder before and after
the turn and lists the text documents (`.md`, `.html`, `.txt`) that were not there before. Only the reference is kept
by the gallery, never the content. The look is bounded (time and number of entries): in a huge folder it gives up
and the turn simply lists nothing, it never slows the turn down.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

# The kinds the owner can choose (Settings > Artifacts): the key is what is stored, the suffixes are what it matches.
DOCUMENT_KINDS: dict[str, frozenset[str]] = {
    "md": frozenset({".md", ".markdown"}),
    "html": frozenset({".html", ".htm"}),
    "txt": frozenset({".txt"}),
    "csv": frozenset({".csv"}),
    "json": frozenset({".json"}),
    "svg": frozenset({".svg"}),
    "pdf": frozenset({".pdf"}),
}
DEFAULT_KINDS = ("md", "html", "txt")
DOCUMENT_SUFFIXES = frozenset().union(*(DOCUMENT_KINDS[k] for k in DEFAULT_KINDS))


def suffixes_for(kinds: list[str] | tuple[str, ...] | None) -> frozenset[str]:
    """The file suffixes of the chosen kinds (unknown kinds are ignored); None: the default kinds."""
    if kinds is None:
        return DOCUMENT_SUFFIXES
    return frozenset().union(*(DOCUMENT_KINDS[k] for k in kinds if k in DOCUMENT_KINDS))
SKIP_DIRS = frozenset({
    "node_modules", "build", "dist", "target", "out", "venv", "env", "__pycache__", "site-packages", "vendor", "Pods",
})
MAX_ENTRIES = 40_000
MAX_SECONDS = 1.5
MAX_FILE_BYTES = 2_000_000
MAX_PER_TURN = 12


def snapshot(root: str | Path, suffixes: frozenset[str] = DOCUMENT_SUFFIXES) -> dict[str, int] | None:
    """`{path relative to root: modification time}` of the documents under `root`; None when the folder is too big
    or too slow to look at (then nothing is compared). Hidden folders and the usual build folders are skipped."""
    base = Path(root)
    if not base.is_dir() or _is_home(base):
        # The home folder is not a project, and on macOS walking it opens Music, Photos or Desktop: the system stops
        # to ask for a permission nobody grants, and the turn would wait for it.
        return None
    started = time.monotonic()
    seen = 0
    found: dict[str, int] = {}
    for folder, dirnames, filenames in os.walk(base):
        if time.monotonic() - started > MAX_SECONDS:  # folders with no documents count too, not only files
            return None
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in SKIP_DIRS]
        for name in filenames:
            seen += 1
            if seen > MAX_ENTRIES or time.monotonic() - started > MAX_SECONDS:
                return None
            if name.startswith(".") or os.path.splitext(name)[1].lower() not in suffixes:
                continue
            path = os.path.join(folder, name)
            try:
                info = os.stat(path)
            except OSError:
                continue
            if info.st_size <= MAX_FILE_BYTES:
                found[os.path.relpath(path, base)] = info.st_mtime_ns
    return found


def _is_home(folder: Path) -> bool:
    try:
        return folder.resolve() == Path.home().resolve()
    except OSError:
        return False


def created(before: dict[str, int] | None, after: dict[str, int] | None, root: str | Path) -> list[str]:
    """Absolute paths of the documents that are in `after` and were not in `before`, the newest first."""
    if before is None or after is None:
        return []
    new = sorted((rel for rel in after if rel not in before), key=lambda rel: after[rel], reverse=True)
    return [str(Path(root) / rel) for rel in new[:MAX_PER_TURN]]
