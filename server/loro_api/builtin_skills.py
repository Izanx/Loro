"""Skills that ship inside the app (today `loro-para-agentes`, how an agent works inside Loro).

They are written to the general skills folder the first time the server starts, and updated when a new app brings a new
text, unless the owner changed the file (then it is left alone) or deleted it (then it is not brought back). The state
is a small file next to them: the hash of the text the app last wrote for each skill.
"""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

logger = logging.getLogger("loro-api")
BUILTIN_DIR = Path(__file__).parent / "builtin_skills"


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def install(data_dir: Path, source: Path = BUILTIN_DIR) -> list[str]:
    """Writes or updates the bundled skills; returns the names it wrote. Never raises: a skill that cannot be written is logged."""
    state_file = data_dir / "builtin_skills.json"
    try:
        state: dict[str, str] = json.loads(state_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    written: list[str] = []
    for bundled in sorted(source.glob("*/SKILL.md")):
        name = bundled.parent.name
        try:
            text = bundled.read_text(encoding="utf-8")
            target = data_dir / "skills" / name / "SKILL.md"
            if target.is_symlink():
                continue
            if target.exists():
                current = target.read_text(encoding="utf-8")
                # Only the app's own, untouched copy is updated: a skill the owner edited or created stays as it is.
                if state.get(name) != _hash(current) or _hash(current) == _hash(text):
                    continue
            elif name in state:
                continue  # the owner deleted it on purpose
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
            state[name] = _hash(text)
            written.append(name)
        except OSError as exc:
            logger.warning("Could not install the bundled skill %s: %s", name, exc)
    if written:
        try:
            state_file.write_text(json.dumps(state, indent=2), encoding="utf-8")
        except OSError as exc:
            logger.warning("Could not save the bundled skills state: %s", exc)
    return written
