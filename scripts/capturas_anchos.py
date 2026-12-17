#!/usr/bin/env python3
"""Capture the web chat at the widths of real phones and tablets (360, 411, 600, 768 px) and check each one.

Starts an isolated server on port 8799 with throw-away data, so nothing real is touched. Screenshots go to
`interno/capturas/` (not tracked by Git). For every width it reports horizontal overflow and the buttons whose
touch target is smaller than 32 px. Run it after any change to the layout:

    python3 scripts/capturas_anchos.py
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
from isolated_server_config import isolated_config  # noqa: E402
from verify_web_cdp import CHROME, CdpClient  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
SHOTS = REPO / "interno/capturas"
WIDTHS = (360, 411, 600, 768)
TOKEN = "responsive-token-0123456789abcdef"
SAMPLE = [
    {"role": "user", "text": "Revisa el archivo server/loro_api/web/static/presentation.css y dime qué cambia en móvil", "steps": []},
    {
        "role": "assistant",
        "text": "Hecho. Mira `presentation.css:120` y esta línea larga sin espacios: "
        + "x" * 90
        + "\n\n```python\ndef hola(nombre):\n    return f'Hola {nombre}'  # saludo\n```\n\n| a | b |\n|---|---|\n| uno | dos |",
        "steps": [{"kind": "tool", "label": "Ejecutando", "detail": "ls -la", "icon": "terminal", "startedMs": 1}],
        "durationSeconds": 74,
        "createdMs": 1,
    },
]


def main() -> int:
    data = Path(tempfile.mkdtemp())
    profile = tempfile.mkdtemp()
    (data / "config.json").write_text(json.dumps(isolated_config(TOKEN, str(data), onboarding_completed=False)))
    env = {**os.environ, "LORO_DATA_DIR": str(data), "PYTHONPATH": str(REPO / "server")}
    python = str(server_python())
    server = subprocess.Popen(
        [python, str(REPO / "server/main.py"), "--headless", "--host", "127.0.0.1", "--port", "8799"],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
    )
    chrome = subprocess.Popen(
        [CHROME, "--headless=new", "--remote-debugging-port=9229", f"--user-data-dir={profile}", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        return asyncio.run(run())
    finally:
        chrome.terminate()
        server.terminate()
        server.wait(10)
        chrome.wait(10)
        for folder in (data, profile):
            shutil.rmtree(folder, ignore_errors=True)


async def run() -> int:
    targets = []
    for _ in range(80):
        try:
            urllib.request.urlopen("http://127.0.0.1:8799/welcome", timeout=1)
            targets = json.load(urllib.request.urlopen("http://127.0.0.1:9229/json", timeout=1))
            break
        except Exception:
            time.sleep(0.3)
    url = next(t for t in targets if t["type"] == "page")["webSocketDebuggerUrl"]
    problems = 0
    SHOTS.mkdir(parents=True, exist_ok=True)
    async with CdpClient(url) as c:
        await c.call("Page.navigate", {"url": "http://127.0.0.1:8799/welcome"})
        await asyncio.sleep(1.5)
        await c.eval(
            "fetch('/auth/session',{method:'POST',headers:{'Content-Type':'application/json'},"
            f"body:JSON.stringify({{token:{json.dumps(TOKEN)}}})}}).then(r=>r.status)"
        )
        for width in WIDTHS:
            await c.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": 860, "deviceScaleFactor": 2, "mobile": True})
            await c.call("Emulation.setTouchEmulationEnabled", {"enabled": True})
            await c.call("Page.navigate", {"url": "http://127.0.0.1:8799/chat"})
            await asyncio.sleep(2.5)
            await c.eval("[...document.querySelectorAll('button')].find(b=>b.textContent.trim()==='Entendido')?.click(); 1")
            for name, script in (
                ("vacio", "1"),
                ("mensajes", f"messages={json.dumps(SAMPLE)}; chatLoading=false; renderMessages(); 1"),
                ("barra", "toggleSidebar(true); 1"),
            ):
                await c.eval(script)
                await asyncio.sleep(0.7)
                await c.screenshot(SHOTS / f"ancho-{width}-{name}.png")
                overflow = await c.eval("document.documentElement.scrollWidth - innerWidth")
                small = await c.eval(
                    "[...document.querySelectorAll('button,a,[role=button]')].filter(e=>{const r=e.getBoundingClientRect();"
                    "return r.width>0&&r.height>0&&e.offsetParent!==null&&(r.width<32||r.height<32)&&"
                    "e.getBoundingClientRect().right<=innerWidth+1})"
                    ".map(e=>(e.id||e.getAttribute('aria-label')||(e.getAttribute('onclick')||'').slice(0,22)||e.title||e.textContent.trim()).slice(0,26).replace(/\\s+/g,' ')+' '+Math.round(e.getBoundingClientRect().width)+'x'+Math.round(e.getBoundingClientRect().height)).slice(0,8)"
                )
                status = "OK" if overflow <= 0 and not small else "REVISAR"
                problems += status != "OK"
                print(f"{width}px {name}: desbordamiento {overflow}px, botones pequeños {small or 'ninguno'} -> {status}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
