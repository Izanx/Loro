"""Discover the skills that already exist, without copying or installing anything (section 4.5).

A skill is a folder with a SKILL.md whose YAML-like front matter has `name` and `description`.
Project skills come from the repository (`.agents/skills`, `.claude/skills`); general ones from
Loro's data folder and from folders the user registered. Symlinked duplicates are merged.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

PROJECT_SKILL_DIRS = (".agents/skills", ".claude/skills")
MAX_SKILL_BYTES = 200_000
_FRONT = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.S)


@dataclass(frozen=True)
class Skill:
    id: str
    name: str
    description: str
    path: str
    scope: str  # "project" | "general"
    enabled: bool = True

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def skill_id(path: Path) -> str:
    return hashlib.sha256(str(path).encode()).hexdigest()[:12]


def parse_front_matter(text: str) -> dict[str, str]:
    match = _FRONT.match(text)
    if not match:
        return {}
    out: dict[str, str] = {}
    key = ""
    for line in match.group(1).splitlines():
        m = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
        if m:
            key = m.group(1)
            out[key] = m.group(2).strip().strip("\"'")
        elif key and line.startswith((" ", "\t")):  # folded continuation
            out[key] = (out[key] + " " + line.strip()).strip()
    return out


def body(text: str) -> str:
    return _FRONT.sub("", text, count=1).strip()


def _scan(root: Path, scope: str, seen: set[Path], out: list[Skill]) -> None:
    if not root.is_dir():
        return
    candidates = [root / "SKILL.md"] if (root / "SKILL.md").is_file() else sorted(root.glob("*/SKILL.md"))
    for file in candidates:
        try:
            real = file.resolve()
            if real in seen or real.stat().st_size > MAX_SKILL_BYTES:
                continue
            meta = parse_front_matter(real.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        seen.add(real)
        name = meta.get("name") or file.parent.name
        out.append(Skill(id=skill_id(real), name=name, description=meta.get("description", ""), path=str(real), scope=scope))


def discover(project: str | None, general_dirs: list[Path], enabled: dict[str, bool] | None = None) -> list[Skill]:
    seen: set[Path] = set()
    found: list[Skill] = []
    if project:
        for rel in PROJECT_SKILL_DIRS:
            _scan(Path(project) / rel, "project", seen, found)
    taken = {skill.name for skill in found}
    for directory in general_dirs:
        general: list[Skill] = []
        _scan(directory.expanduser(), "general", seen, general)
        found.extend(skill for skill in general if skill.name not in taken)  # a project skill wins over a general one of the same name
    states = enabled or {}
    return [Skill(**{**s.as_dict(), "enabled": states.get(s.id, True)}) for s in found]


def read_skill(skill: Skill) -> str:
    return Path(skill.path).read_text(encoding="utf-8", errors="replace")
