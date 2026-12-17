#!/usr/bin/env python3
"""Verify Loro web UI flows in headless Chrome against an isolated server on port 8799."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any

import websockets

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cache_paths import server_python  # noqa: E402
from isolated_server_config import isolated_config  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
SCRATCH = Path(os.environ.get("LORO_SCREENSHOT_DIR") or os.environ.get("VOXNODE_SCREENSHOT_DIR")  # compat: old name
               or REPO / "interno/capturas/web")
SERVER_PY = server_python()
SCRATCH.mkdir(parents=True, exist_ok=True)
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PORT = 8799
CDP_PORT = 9229
# Fixed test token: the script never reads the owner's real configuration or token.
TEST_TOKEN = "web-test-token-123456"


class CdpClient:
    def __init__(self, ws_url: str) -> None:
        self.ws_url = ws_url
        self._id = 0
        self.errors: list[str] = []

    async def __aenter__(self) -> CdpClient:
        self.ws = await websockets.connect(self.ws_url, max_size=20 * 1024 * 1024)
        self._pending: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self._reader = asyncio.create_task(self._read_loop())
        await self.call("Page.enable")
        await self.call("Runtime.enable")
        return self

    async def __aexit__(self, *args: Any) -> None:
        self._reader.cancel()
        await self.ws.close()

    async def _read_loop(self) -> None:
        async for raw in self.ws:
            msg = json.loads(raw)
            if "id" in msg and msg["id"] in self._pending:
                self._pending.pop(msg["id"]).set_result(msg)
            elif msg.get("method") == "Runtime.exceptionThrown":
                details = msg["params"]["exceptionDetails"]
                self.errors.append(f"JS Exception: {details.get('text')} {details.get('exception', {}).get('description', '')}")

    async def call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self._id += 1
        cid = self._id
        fut: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._pending[cid] = fut
        await self.ws.send(json.dumps({"id": cid, "method": method, "params": params or {}}))
        res = await asyncio.wait_for(fut, timeout=15)
        if "error" in res:
            raise RuntimeError(f"CDP {method} error: {res['error']}")
        return res.get("result", {})

    async def eval(self, expr: str) -> Any:
        res = await self.call("Runtime.evaluate", {"expression": expr, "awaitPromise": True, "returnByValue": True})
        if "exceptionDetails" in res:
            raise RuntimeError(f"Eval exception: {res['exceptionDetails']}")
        return res.get("result", {}).get("value")

    async def screenshot(self, path: Path) -> None:
        res = await self.call("Page.captureScreenshot", {"format": "png"})
        path.write_bytes(base64.b64decode(res["data"]))


async def run_checks(token: str) -> dict[str, Any]:
    # Wait for Chrome CDP /json
    targets: list[dict[str, Any]] = []
    for _ in range(30):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{CDP_PORT}/json", timeout=2) as r:
                targets = json.loads(r.read().decode())
                if any(t.get("type") == "page" for t in targets):
                    break
        except Exception:
            await asyncio.sleep(0.25)
    page_ws = next(t["webSocketDebuggerUrl"] for t in targets if t.get("type") == "page")

    results: dict[str, Any] = {}
    async with CdpClient(page_ws) as cdp:
        await cdp.call("Emulation.setDeviceMetricsOverride", {"width": 1440, "height": 900, "deviceScaleFactor": 1, "mobile": False})

        # 1. Authenticate via /auth/session HttpOnly cookie on /welcome (avoids pre-auth 401s -> 429)
        await cdp.call("Page.navigate", {"url": f"http://127.0.0.1:{PORT}/welcome"})
        await asyncio.sleep(0.3)
        auth_res = await cdp.eval(f"""(async () => {{
            const r = await fetch('/auth/session', {{
                method: 'POST',
                headers: {{ 'Content-Type': 'application/json' }},
                body: JSON.stringify({{ token: {json.dumps(token)} }})
            }});
            return {{ ok: r.ok, status: r.status, body: await r.text() }};
        }})()""")
        print("AUTH_RES:", auth_res, flush=True)
        results["auth_res"] = auth_res
        t0 = time.time()
        await cdp.call("Page.navigate", {"url": f"http://127.0.0.1:{PORT}/setup"})
        await asyncio.sleep(1.0)
        setup_elapsed = round(time.time() - t0, 2)

        setup_ok = await cdp.eval("""(async () => {
            const h = document.body.innerText || '';
            const motBtn = document.querySelector('a[href="#motores"]');
            if (motBtn) motBtn.click();
            await new Promise(r => setTimeout(r, 400));
            const motTxt = document.body.innerText || '';
            return {
                hasSetup: h.includes('Configuración') || h.includes('Resumen'),
                hasEngines: motTxt.includes('Antigravity') || motTxt.includes('Codex'),
                bodyLen: h.length
            };
        })()""")
        setup_ok["elapsed_s"] = setup_elapsed
        results["C-a_setup_fast"] = setup_ok

        # Switch to Appearance tab in setup.html and test presets/fonts/theme
        w5 = await cdp.eval("""(async () => {
            const tab = document.querySelector('a[href="#apariencia"]');
            if (tab) tab.click();
            await new Promise(r => setTimeout(r, 400));
            const txt = document.body.innerText || '';
            return {
                clicked: !!tab,
                hasPresets: txt.includes('Terminal 1984') || txt.includes('Estilos predefinidos'),
                hasFonts: txt.includes('JetBrains') || txt.includes('Tipografía'),
                hasIcons: !!document.querySelector('#brand-grid [aria-label="Loro"]') || txt.includes('Icono')
            };
        })()""")
        results["W5_setup_appearance"] = w5
        await cdp.screenshot(SCRATCH / "web_setup_appearance.png")

        # 2. Navigate to /chat (chat.html)
        await cdp.call("Page.navigate", {"url": f"http://127.0.0.1:{PORT}/chat"})
        await asyncio.sleep(2.0)
        results["ui_debug"] = await cdp.eval("""(() => ({
            href: location.href,
            title: document.title,
            hasLoroKnowledge: typeof LoroKnowledge,
            hasLoroTerminal: typeof LoroTerminal,
            hasLoroMetrics: typeof LoroMetrics,
            bodySnippet: (document.body.innerText || '').slice(0, 200)
        }))()""")

        # C-b loading bar absent at rest, visible during slow request, removed when done
        cb = await cdp.eval("""(async () => {
            const atRestHidden = !document.querySelector('#lo-loading-bar');
            let shownVisible = false;
            let afterHideHidden = false;
            if (typeof LoroLoading !== 'undefined') {
                LoroLoading.begin();
                await new Promise(r => setTimeout(r, 350));
                shownVisible = !!document.querySelector('#lo-loading-bar');
                LoroLoading.end();
                afterHideHidden = !document.querySelector('#lo-loading-bar');
            }
            return { atRestHidden, shownVisible, afterHideHidden };
        })()""")
        results["C-b_loading_bar"] = cb

        # C8 badge visible & C7 note inside Knowledge
        if results["ui_debug"]["hasLoroKnowledge"] != "undefined":
            c8_c7 = await cdp.eval("""(async () => {
                const badge = document.getElementById('knowledge-badge');
                const badgeText = badge ? badge.textContent.trim() : '';
                const badgeVisible = badge ? !badge.classList.contains('hidden') : false;
                await Promise.race([
                    LoroKnowledge.open(),
                    new Promise(r => setTimeout(r, 2500))
                ]);
                await new Promise(r => setTimeout(r, 500));
                const activeTab = document.querySelector('[role="tab"][aria-selected="true"]')?.dataset.tab || '';
                const memBtn = document.querySelector('[role="tab"][data-tab="memories"]');
                memBtn?.click();
                await new Promise(r => setTimeout(r, 150));
                const memText = document.body.innerText || '';
                const skillBtn = document.querySelector('[role="tab"][data-tab="skills"]');
                skillBtn?.click();
                await new Promise(r => setTimeout(r, 150));
                const skillText = document.body.innerText || '';
                return {
                    badgeVisible,
                    badgeText,
                    openedProposalsTab: activeTab === 'proposals',
                    hasMemNote: memText.includes('1500 caracteres'),
                    hasSkillNote: skillText.includes('bajo demanda') || skillText.includes('cuando la tarea las necesita')
                };
            })()""")
            results["C8_C7_knowledge"] = c8_c7
            await cdp.screenshot(SCRATCH / "web_knowledge.png")
            await cdp.eval("document.querySelector('dialog[open]')?.close();")
            await asyncio.sleep(0.2)

        # A11 Terminal quick actions
        a11 = await cdp.eval("""(async () => {
            if (typeof LoroTerminal !== 'undefined') {
                await Promise.race([LoroTerminal.open(), new Promise(r => setTimeout(r, 2500))]);
            } else if (typeof openWorkspaceModal === 'function') {
                openWorkspaceModal('terminal');
            }
            await new Promise(r => setTimeout(r, 700));
            const panel = document.body.innerText || '';
            const btns = Array.from(document.querySelectorAll('[data-terminal="run"]')).map(b => b.textContent.trim());
            return { buttons: btns, hasConfirmAction: btns.some(t => t.includes('⚠')) };
        })()""")
        results["A11_terminal_actions"] = a11
        await cdp.screenshot(SCRATCH / "web_terminal.png")
        await cdp.eval("document.querySelectorAll('dialog[open]').forEach(d => d.close());")

        # G3 Metrics
        g3 = await cdp.eval("""(async () => {
            if (typeof LoroMetrics === 'undefined') return { opened: false, missing: true };
            await Promise.race([LoroMetrics.open(), new Promise(r => setTimeout(r, 2500))]);
            await new Promise(r => setTimeout(r, 400));
            const txt = document.body.innerText || '';
            const ok = txt.includes('Estadísticas') || txt.includes('30 días');
            document.querySelectorAll('dialog[open]').forEach(d => d.close());
            return { opened: ok };
        })()""")
        results["G3_metrics"] = g3

        # H6 Markdown link formatting with % and &
        h6 = await cdp.eval("""(() => {
            if (typeof formatSimpleMd !== 'function') return { hasFn: false };
            const html = formatSimpleMd('[archivo 100% & más](file:///tmp/a%20100%25&b=1) y [web](https://example.com?a=1&b=2)');
            return { hasFn: true, htmlOk: html.includes('archivo 100%') && html.includes('example.com') && !html.includes('<script') };
        })()""")
        results["H6_markdown_links"] = h6

        results["js_errors"] = cdp.errors
    return results


def main() -> None:
    tmp_dir = Path(tempfile.mkdtemp(prefix="lo_web_test_"))
    project_dir = Path(tempfile.mkdtemp(prefix="lo_web_project_"))
    chrome_dir = Path(tempfile.mkdtemp(prefix="lo_chrome_"))
    srv_proc: subprocess.Popen[bytes] | None = None
    chrome_proc: subprocess.Popen[bytes] | None = None
    try:
        # Fresh test config, every engine on the fake one (same as scripts/android_emulator.sh).
        cfg = isolated_config(TEST_TOKEN, str(project_dir))
        (tmp_dir / "config.json").write_text(json.dumps(cfg), encoding="utf-8")

        # Pre-seed 1 pending memory proposal in knowledge.sqlite3 for C8 test
        sys.path.insert(0, str(REPO / "server"))
        from loro_api.knowledge_store import KnowledgeStore
        ks = KnowledgeStore(tmp_dir / "knowledge.sqlite3")
        ks.initialize()
        ks.add("Prueba web badge", scope="general", category="otro", origin="agent:claude", pending=True)

        env = {**os.environ, "LORO_DATA_DIR": str(tmp_dir), "PYTHONPATH": str(REPO / "server")}
        srv_proc = subprocess.Popen(
            [str(SERVER_PY), str(REPO / "server/main.py"), "--headless", "--host", "127.0.0.1", "--port", str(PORT)],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(40):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/welcome", timeout=1) as r:
                    if r.status == 200:
                        break
            except Exception:
                time.sleep(0.2)

        chrome_proc = subprocess.Popen(
            [
                CHROME,
                "--headless=new",
                "--no-sandbox",
                "--disable-gpu",
                f"--remote-debugging-port={CDP_PORT}",
                f"--user-data-dir={chrome_dir}",
                "about:blank",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        res = asyncio.run(run_checks(TEST_TOKEN))
        print(json.dumps(res, indent=2, ensure_ascii=False))
    finally:
        try:
            for proc in (chrome_proc, srv_proc):
                if proc:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=5)
        finally:
            # Always remove the temp data, project and Chrome folders, even if a step above failed.
            for path in (tmp_dir, project_dir, chrome_dir):
                shutil.rmtree(path, ignore_errors=True)


if __name__ == "__main__":
    main()
