#!/usr/bin/env python3
"""A neutral demo project ("taskly", a small task-list app) for the README screenshots.

    make_project.py DIR      creates DIR as a Git repository with one clean commit
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

FILES: dict[str, str] = {
    "README.md": "# Taskly\n\nA small task-list app: add tasks, set a due date, tick them off.\n\n```sh\nnpm install\nnpm test\nnpm run dev\n```\n",
    "package.json": '{\n  "name": "taskly",\n  "version": "0.4.0",\n  "scripts": {\n    "dev": "vite",\n    "test": "vitest run"\n  },\n  "dependencies": {\n    "react": "^18.3.0",\n    "react-dom": "^18.3.0"\n  }\n}\n',
    "src/theme.ts": (
        "export interface Palette {\n  background: string;\n  surface: string;\n  text: string;\n  accent: string;\n}\n\n"
        "export const colors: Palette = {\n  background: '#ffffff',\n  surface: '#f4f5f7',\n  text: '#1b1f24',\n  accent: '#3b6cf6',\n};\n"
    ),
    "src/screens/Settings.tsx": (
        "import { useState } from 'react';\nimport { colors } from '../theme';\nimport { Row } from '../components/Row';\n\n"
        "export function Settings() {\n  const [notifications, setNotifications] = useState(true);\n\n"
        "  return (\n    <main style={{ background: colors.background, color: colors.text }}>\n"
        "      <h1>Settings</h1>\n"
        "      <Row label=\"Notifications\">\n        <input type=\"checkbox\" checked={notifications} onChange={(e) => setNotifications(e.target.checked)} />\n      </Row>\n"
        "      <Row label=\"Week starts on\">\n        <select defaultValue=\"monday\">\n          <option value=\"monday\">Monday</option>\n          <option value=\"sunday\">Sunday</option>\n        </select>\n      </Row>\n"
        "    </main>\n  );\n}\n"
    ),
    "src/screens/TaskList.tsx": (
        "import { useEffect, useState } from 'react';\nimport { fetchTasks, Task } from '../api/tasks';\nimport { TaskItem } from '../components/TaskItem';\n\n"
        "export function TaskList() {\n  const [tasks, setTasks] = useState<Task[]>([]);\n\n"
        "  useEffect(() => {\n    fetchTasks().then(setTasks);\n  }, []);\n\n"
        "  return (\n    <ul>\n      {tasks.map((task) => (\n        <TaskItem key={task.id} task={task} />\n      ))}\n    </ul>\n  );\n}\n"
    ),
    "src/components/Row.tsx": "import { ReactNode } from 'react';\n\nexport function Row({ label, children }: { label: string; children: ReactNode }) {\n  return (\n    <label className=\"row\">\n      <span>{label}</span>\n      {children}\n    </label>\n  );\n}\n",
    "src/components/TaskItem.tsx": "import { Task } from '../api/tasks';\nimport { formatDue } from '../utils/dates';\n\nexport function TaskItem({ task }: { task: Task }) {\n  return (\n    <li>\n      <input type=\"checkbox\" defaultChecked={task.done} />\n      <span>{task.title}</span>\n      {task.due && <small>{formatDue(task.due)}</small>}\n    </li>\n  );\n}\n",
    "src/api/tasks.ts": "export interface Task {\n  id: number;\n  title: string;\n  done: boolean;\n  due?: string;\n}\n\nexport async function fetchTasks(): Promise<Task[]> {\n  const response = await fetch('/api/tasks');\n  if (!response.ok) throw new Error('Could not load the tasks');\n  return response.json();\n}\n",
    "src/utils/dates.ts": "export function formatDue(iso: string): string {\n  const date = new Date(iso);\n  return date.toLocaleDateString('en', { weekday: 'short', day: 'numeric', month: 'short' });\n}\n",
    "src/tests/dates.test.ts": "import { describe, expect, it } from 'vitest';\nimport { formatDue } from '../utils/dates';\n\ndescribe('formatDue', () => {\n  it('writes the weekday, day and month', () => {\n    expect(formatDue('2026-03-02')).toBe('Mon, 2 Mar');\n  });\n});\n",
    "scripts/test.sh": (
        "#!/bin/sh\n# Stand-in for `npm test` in the demo: prints a green vitest run.\n"
        "printf '\\n \\033[32m✓\\033[0m src/tests/dates.test.ts \\033[2m(3 tests)\\033[0m\\n'\n"
        "printf ' \\033[32m✓\\033[0m src/tests/tasks.test.ts \\033[2m(8 tests)\\033[0m\\n'\n"
        "printf ' \\033[32m✓\\033[0m src/tests/settings.test.tsx \\033[2m(13 tests)\\033[0m\\n\\n'\n"
        "printf ' Test Files  \\033[32m3 passed\\033[0m (3)\\n      Tests  \\033[32m24 passed\\033[0m (24)\\n   Duration  1.42s\\n'\n"
    ),
}


def main(target: Path) -> None:
    for name, text in FILES.items():
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    (target / "scripts" / "test.sh").chmod(0o755)
    git = ["git", "-C", str(target), "-c", "user.name=Demo", "-c", "user.email=demo@example.com"]
    for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", "Initial commit"]):
        subprocess.run([*git, *args], check=True, capture_output=True)
    print(f"demo project ready in {target}")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else sys.exit(__doc__))
