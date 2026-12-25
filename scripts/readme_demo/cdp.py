"""A small Chrome DevTools client for the README screenshots (headless Chrome on port 9229)."""

from __future__ import annotations

import asyncio
import base64
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import websockets

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import chrome_proc  # noqa: E402  (stops the whole Chrome tree when the script ends)

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PORT = 9229
BASE = "http://127.0.0.1:8799"
TOKEN = "demo-token-0123456789abcdef"


def start_chrome(profile: str = "/tmp/lo-demo/chrome") -> subprocess.Popen:
    process = chrome_proc.start(
        [CHROME, "--headless=new", f"--remote-debugging-port={PORT}", f"--user-data-dir={profile}", "--disable-gpu",
         "--hide-scrollbars", "--force-device-scale-factor=2", "--lang=en-US", "--accept-lang=en-US", "--no-first-run", "about:blank"])
    for _ in range(40):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=1)
            return process
        except OSError:
            time.sleep(0.25)
    raise RuntimeError("Chrome did not start")


class Page:
    def __init__(self, ws) -> None:
        self.ws, self.n = ws, 0

    async def call(self, method: str, **params):
        self.n += 1
        await self.ws.send(json.dumps({"id": self.n, "method": method, "params": params}))
        while True:
            message = json.loads(await self.ws.recv())
            if message.get("id") == self.n:
                if "error" in message:
                    raise RuntimeError(message["error"])
                return message.get("result", {})

    async def js(self, expression: str):
        result = await self.call("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in result:
            raise RuntimeError(json.dumps(result["exceptionDetails"])[:500])
        return result["result"].get("value")

    async def wake(self) -> None:
        await self.call("Page.setWebLifecycleState", state="active")

    async def size(self, width: int, height: int, mobile: bool = False) -> None:
        await self.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=2, mobile=mobile)

    async def open(self, path: str, wait: float = 2.5) -> None:
        await self.call("Page.navigate", url=BASE + path)
        await asyncio.sleep(wait)
        await self.wake()

    async def click(self, x: float, y: float) -> None:
        for kind in ("mousePressed", "mouseReleased"):
            await self.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", clickCount=1)

    async def shot(self, path: Path) -> None:
        await self.wake()
        data = await self.call("Page.captureScreenshot", format="png")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(base64.b64decode(data["data"]))
        print(f"capture: {path}")


async def connect() -> Page:
    tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json"))
    tab = next(t for t in tabs if t["type"] == "page")
    ws = await websockets.connect(tab["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024)
    page = Page(ws)
    await page.call("Page.enable")
    await page.call("Network.enable")
    await page.call("Network.setCacheDisabled", cacheDisabled=True)
    await page.call("Emulation.setLocaleOverride", locale="en-US")  # dates and numbers as in English
    await page.call("Emulation.setTimezoneOverride", timezoneId="Europe/Madrid")
    return page


async def sign_in(page: Page) -> None:
    await page.open("/welcome", 1.5)
    await page.js("fetch('/auth/session',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token:'%s'})}).then(r=>r.status)" % TOKEN)
