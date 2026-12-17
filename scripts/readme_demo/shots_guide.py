#!/usr/bin/env python3
"""Web screenshots for the user guide (desktop Chrome, English), taken from the demo server.

    shots_guide.py OUT_DIR [name ...]     names: settings team files git slash (default: all)
Needs reset.sh to have filled the demo server first.
"""

from __future__ import annotations

import asyncio
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import cdp  # noqa: E402
from shots_web import IDS, MASK, prepare, safe  # noqa: E402

HIDE_PATH = ("(()=>{const w=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);"
             "for(let n=w.nextNode();n;n=w.nextNode()){n.nodeValue=n.nodeValue.replace(/\\/private\\/tmp\\/lo-demo\\/home/g,'/Users/Shared/projects/taskly')}})()")


async def open_chat(page, engine: str = "claude", conversation: str = "dark", height: int = 900) -> None:
    await prepare(page, 1440, height)
    await safe(page, f"await selectEngine('{engine}')", 2)
    await safe(page, f"await openConversation('{IDS[conversation]}')", 3)


async def settings(page, out: Path) -> None:
    await prepare(page)
    await page.open("/setup", 4)
    await asyncio.sleep(2)
    await page.js(MASK)
    await page.js(HIDE_PATH)
    await asyncio.sleep(1)
    await page.shot(out / "guide-settings.png")


async def team(page, out: Path) -> None:
    await open_chat(page, "orchestrator", "team")
    await safe(page, "toggleRightPanel(true, 'team')", 2)
    await safe(page, "window.showOrchestrationSettings && await window.showOrchestrationSettings()", 3)
    await page.shot(out / "guide-team.png")


async def files(page, out: Path) -> None:
    await open_chat(page)
    await safe(page, "toggleRightPanel(true, 'workspace')", 4)
    await page.shot(out / "guide-files.png")


async def git(page, out: Path) -> None:
    await open_chat(page)
    await safe(page, "toggleRightPanel(true, 'diff')", 3)
    await page.shot(out / "guide-git.png")


async def slash(page, out: Path) -> None:
    await open_chat(page)
    await page.js("document.getElementById('prompt-input').focus()")
    await page.call("Input.insertText", text="/")
    await asyncio.sleep(2)
    await page.shot(out / "guide-slash.png")


STEPS = {"settings": settings, "team": team, "files": files, "git": git, "slash": slash}


async def main(out: Path, names: list[str]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    shutil.rmtree("/tmp/lo-shots/chrome", ignore_errors=True)
    cdp.start_chrome("/tmp/lo-shots/chrome")
    page = await cdp.connect()
    await cdp.sign_in(page)
    for name in names or STEPS:
        await STEPS[name](page, out)
        print("capture:", name)


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]), sys.argv[2:])) if len(sys.argv) > 1 else sys.exit(__doc__)
