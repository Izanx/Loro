#!/usr/bin/env python3
"""Find layout defects in the web UI without anyone looking at a screenshot.

It opens the chat and the settings in an isolated server (port 8799, throw-away data) at the widths of phones,
tablets and desktops, goes through the main screens, dialogs and panels, and runs `layout_audit.js` on each:
text that touches or crosses the edge of its capsule, card or button, text cut without an ellipsis, and a page
wider than the screen. `a11y_audit.js` adds controls without a name, images without alt, touch areas under 44 px on
phones and text under the contrast of WCAG AA. Screenshots of the screens with findings go to `interno/capturas/` (not tracked by Git).

    python3 scripts/auditoria_maquetacion.py            # every width and screen
    python3 scripts/auditoria_maquetacion.py 360 1440   # only these widths

Exit code 1 when anything is found, so it can run before a sprint is closed. Another session may hold the ports: set
LORO_AUDIT_PORT and LORO_AUDIT_CDP_PORT (default 8799 and 9229).
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cache_paths import server_python  # noqa: E402
from capturas_anchos import SAMPLE  # noqa: E402
from isolated_server_config import isolated_config  # noqa: E402
from verify_web_cdp import CHROME, CdpClient  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
SHOTS = REPO / "interno/capturas"
AUDIT = (Path(__file__).resolve().parent / "layout_audit.js").read_text(encoding="utf-8")
A11Y = (Path(__file__).resolve().parent / "a11y_audit.js").read_text(encoding="utf-8")
PORT = int(os.environ.get("LORO_AUDIT_PORT", "8799"))  # another session may have 8799: use a free port
CDP_PORT = int(os.environ.get("LORO_AUDIT_CDP_PORT", "9229"))
WIDTHS = (360, 411, 768, 1100, 1440)
TOKEN = "audit-token-0123456789abcdef"
CLOSE = "document.querySelectorAll('dialog[open]').forEach(d=>d.close()); LoroMenu.close?.(); 1"

# (name, script that opens the screen, page). Desktop-only screens are skipped below 768 px.
CHAT_SCREENS = [
    ("vacio", "1", False),
    ("mensajes", f"messages={json.dumps(SAMPLE)}; chatLoading=false; renderMessages(); 1", False),
    ("barra", "toggleSidebar(true); 1", False),
    ("menu-mas", "document.getElementById('header-more-btn')?.click(); 1", False),
    ("modelo", "openModelModal(); 1", False),
    ("tareas", "LoroSchedules.open(); 1", False),
    ("conocimiento", "LoroKnowledge.open(); 1", False),
    ("estadisticas", "LoroMetrics.open(); 1", False),
    ("orquestador", "LoroOrch.configure(); 1", False),
    ("panel-archivos", "toggleRightPanel(true,'workspace'); 1", True),
    ("panel-diff", "toggleRightPanel(true,'diff'); 1", True),
    ("panel-terminal", "toggleRightPanel(true,'console'); 1", True),
    ("panel-contexto", "toggleRightPanel(true,'context'); 1", True),
    ("panel-tareas", "toggleRightPanel(true,'tasks'); 1", True),
    ("panel-uso", "toggleRightPanel(true,'usage'); 1", True),
    ("panel-memoria", "toggleRightPanel(true,'memory'); 1", True),
    ("panel-vista-previa", "toggleRightPanel(true,'preview'); 1", True),
    ("panel-orquestacion", "toggleRightPanel(true,'orchestration'); 1", True),
]


def main() -> int:
    widths = tuple(int(w) for w in sys.argv[1:]) or WIDTHS
    data = Path(tempfile.mkdtemp())
    profile = tempfile.mkdtemp()
    (data / "config.json").write_text(json.dumps(isolated_config(TOKEN, str(data), onboarding_completed=False)))
    env = {**os.environ, "LORO_DATA_DIR": str(data), "PYTHONPATH": str(REPO / "server")}
    python = str(server_python())
    server = subprocess.Popen(
        [python, str(REPO / "server/main.py"), "--headless", "--host", "127.0.0.1", "--port", str(PORT)],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
    )
    chrome = subprocess.Popen(
        [CHROME, "--headless=new", f"--remote-debugging-port={CDP_PORT}", f"--user-data-dir={profile}", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        return asyncio.run(run(widths))
    finally:
        chrome.terminate()
        server.terminate()
        server.wait(10)
        chrome.wait(10)
        for folder in (data, profile):
            shutil.rmtree(folder, ignore_errors=True)


async def audit(c: CdpClient) -> list[dict[str, str]]:
    found: list[dict[str, str]] = json.loads(await c.eval(f"JSON.stringify({AUDIT})"))
    found += json.loads(await c.eval(f"JSON.stringify({A11Y})"))
    return found


async def run(widths: tuple[int, ...]) -> int:
    targets = []
    for _ in range(80):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/welcome", timeout=1)
            targets = json.load(urllib.request.urlopen(f"http://127.0.0.1:{CDP_PORT}/json", timeout=1))
            break
        except Exception:
            time.sleep(0.3)
    url = next(t for t in targets if t["type"] == "page")["webSocketDebuggerUrl"]
    total = 0
    SHOTS.mkdir(parents=True, exist_ok=True)
    async with CdpClient(url) as c:
        await c.call("Page.navigate", {"url": f"http://127.0.0.1:{PORT}/welcome"})
        await asyncio.sleep(1.5)
        await c.eval(
            "fetch('/auth/session',{method:'POST',headers:{'Content-Type':'application/json'},"
            f"body:JSON.stringify({{token:{json.dumps(TOKEN)}}})}}).then(r=>r.status)"
        )
        for width in widths:
            phone = width < 768
            await c.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": 900, "deviceScaleFactor": 2 if phone else 1, "mobile": phone})
            await c.call("Emulation.setTouchEmulationEnabled", {"enabled": phone})
            await c.call("Page.navigate", {"url": f"http://127.0.0.1:{PORT}/chat"})
            await asyncio.sleep(2.5)
            await c.eval("[...document.querySelectorAll('button')].find(b=>b.textContent.trim()==='Entendido')?.click(); 1")
            for name, script, desktop_only in CHAT_SCREENS:
                if desktop_only and phone:
                    continue
                try:
                    await c.eval(script)
                except RuntimeError as error:
                    print(f"{width}px {name}: no se pudo abrir ({str(error)[:60]})")
                    continue
                await asyncio.sleep(1.0)
                found = await audit(c)
                total += len(found)
                if found:
                    await c.screenshot(SHOTS / f"auditoria-{width}-{name}.png")
                for item in found:
                    print(f"{width}px {name}: {item['kind']} «{item['text']}» {item['detail']} [{item['where']}]")
                await c.eval(CLOSE)
        # The settings page, one screen per width.
        for width in widths:
            phone = width < 768
            await c.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": 900, "deviceScaleFactor": 2 if phone else 1, "mobile": phone})
            await c.call("Page.navigate", {"url": f"http://127.0.0.1:{PORT}/setup"})
            await asyncio.sleep(2.5)
            found = await audit(c)
            total += len(found)
            for item in found:
                print(f"{width}px ajustes: {item['kind']} «{item['text']}» {item['detail']} [{item['where']}]")
    print(f"{total} defectos" if total else "Sin defectos de maquetación")
    return 1 if total else 0


if __name__ == "__main__":
    raise SystemExit(main())
