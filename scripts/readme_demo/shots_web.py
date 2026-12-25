#!/usr/bin/env python3
"""Web screenshots of the README (desktop Chrome, English), taken from the demo server.

    shots_web.py OUT_DIR [name ...]     names: chat orchestrator knowledge themes pairing team proof (default: all)
Needs reset.sh to have filled the demo server first.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import cdp  # noqa: E402

IDS = json.loads(Path("/tmp/lo-demo/ids.json").read_text())
DISMISS_NEWS = ("(()=>{for(const b of document.querySelectorAll('dialog[open] button')){"
                "if(/Got it|Entendido/.test(b.textContent)){b.click();return true}}return false})()")


async def safe(page, expression: str, wait: float = 3.0) -> None:
    """Runs page code that may open an error dialog and never finish: a timeout keeps the run going."""
    await page.js("Promise.race([(async () => { %s })(), new Promise(r => setTimeout(r, 8000))])" % expression)
    await asyncio.sleep(wait)


async def prepare(page, width=1440, height=900, theme=("loro", "dark")) -> None:
    await page.size(width, height)
    await page.open("/chat", 3)
    await page.js("localStorage.clear(); localStorage.setItem('loro_lang','en'); localStorage.setItem('loro_palette','%s'); localStorage.setItem('loro_theme','%s'); 1" % theme)
    await page.open("/chat", 4)
    await page.js(DISMISS_NEWS)
    await asyncio.sleep(1)


async def chat(page, out: Path) -> None:
    await prepare(page)
    await safe(page, "await selectEngine('claude')", 2)
    await safe(page, f"await openConversation('{IDS['dark']}')")
    await page.shot(out / "web-chat.png")


async def orchestrator(page, out: Path) -> None:
    await prepare(page)
    await safe(page, "await selectEngine('orchestrator')", 2)
    await safe(page, f"await openConversation('{IDS['team']}')", 4)
    await page.shot(out / "web-orch-0.png")
    await safe(page, "toggleRightPanel(true, 'live')", 3)
    await page.shot(out / "web-orch-1.png")


async def dialog_rect(page) -> list[float]:
    return json.loads(await page.js("(()=>{const r=[...document.querySelectorAll('dialog[open] .modal-box')].pop().getBoundingClientRect();"
                                     "return JSON.stringify([r.x,r.y,r.width,r.height])})()"))


async def knowledge(page, out: Path) -> None:
    await prepare(page, 1440, 1300)
    await safe(page, "await selectEngine('claude')", 2)
    await safe(page, f"await openConversation('{IDS['dark']}')", 2)
    await safe(page, "await LoroKnowledge.open()", 3)
    await page.js("document.querySelector('[data-tab=proposals]').click()")
    await asyncio.sleep(2)
    await page.shot(out / "web-knowledge-proposals.png")
    (out / "web-knowledge-proposals.json").write_text(json.dumps(await dialog_rect(page)))
    await page.js("document.querySelector('[data-tab=memories]').click()")
    await asyncio.sleep(2)
    await page.shot(out / "web-knowledge.png")
    (out / "web-knowledge.json").write_text(json.dumps(await dialog_rect(page)))


MASK = ("(()=>{const w=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);"
        "for(let n=w.nextNode();n;n=w.nextNode()){n.nodeValue=n.nodeValue.replace(/[A-Za-z0-9-]+\\.local/g,'home-mac.local')}})()")


async def pairing(page, out: Path) -> None:
    await prepare(page)
    await page.open("/welcome#pair", 4)
    await asyncio.sleep(2)
    await page.js(MASK)
    # The demo server listens on this computer only, so the page warns that the phone cannot connect: leave that out.
    await page.js("(()=>{for(const e of document.querySelectorAll('div')){if(e.textContent.trim().startsWith('You chose to use it only on this computer')&&e.children.length<4){e.remove();return}}})()")
    await asyncio.sleep(1)
    await page.shot(out / "web-pair.png")


async def themes(page, out: Path) -> None:
    for name, palette, mode in (("a", "loro", "dark"), ("b", "solarized", "light"), ("c", "retro", "dark")):
        await prepare(page, 600, 900, (palette, mode))
        await safe(page, "await selectEngine('claude')", 1)
        await safe(page, f"await openConversation('{IDS['dark']}')", 2)
        await page.shot(out / f"web-theme-{name}.png")


async def team(page, out: Path) -> None:
    await prepare(page, 1440, 1240)
    await safe(page, "await selectEngine('claude')", 2)
    await safe(page, f"await openConversation('{IDS['dark']}')", 2)
    await safe(page, "await LoroSchedules.open()", 3)
    await page.shot(out / "web-team.png")
    (out / "web-team.json").write_text(json.dumps(await dialog_rect(page)))
    await page.js("document.querySelector('[data-bot]')?.click(); 1")
    await asyncio.sleep(3)
    await page.shot(out / "web-bot.png")
    (out / "web-bot.json").write_text(json.dumps(await dialog_rect(page)))


async def proof(page, out: Path) -> None:
    """The proof book only comes with a live turn: a new conversation asks for dark mode and waits for its answer."""
    await prepare(page, 1100, 1000)
    await safe(page, "await selectEngine('claude')", 2)
    await page.js("[...document.querySelectorAll('button')].find(b => /New conversation/.test(b.textContent))?.click(); 1")
    await asyncio.sleep(2)
    await page.js("(()=>{const t=document.getElementById('prompt-input');t.value='Add dark mode to the Settings screen';"
                  "t.dispatchEvent(new Event('input',{bubbles:true}));sendOrQueue();return 1})()")
    for _ in range(90):
        await asyncio.sleep(1)
        if await page.js("!!document.querySelector('[data-proof-book]')"):
            break
    await asyncio.sleep(2)
    await page.js("document.querySelector('[data-proof-book]')?.scrollIntoView({block:'center'}); 1")
    await asyncio.sleep(1)
    await page.shot(out / "web-proof.png")
    rect = await page.js("(()=>{const e=document.querySelector('[data-proof-book]');if(!e)return '';"
                         "const r=e.getBoundingClientRect();return JSON.stringify([r.x,r.y,r.width,r.height])})()")
    (out / "web-proof.json").write_text(rect or "null")


STEPS = {"chat": chat, "orchestrator": orchestrator, "knowledge": knowledge, "pairing": pairing, "themes": themes, "team": team, "proof": proof}


async def main(out: Path, names: list[str]) -> None:
    shutil.rmtree("/tmp/lo-shots/chrome", ignore_errors=True)  # a clean browser: no stale conversation to reopen
    cdp.start_chrome("/tmp/lo-shots/chrome")
    page = await cdp.connect()
    await cdp.sign_in(page)
    for name in names or STEPS:
        await STEPS[name](page, out)


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]), sys.argv[2:])) if len(sys.argv) > 1 else sys.exit(__doc__)
