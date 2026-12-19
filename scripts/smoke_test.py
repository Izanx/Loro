#!/usr/bin/env python3
"""First-start smoke test: starts the server for real, talks to it with a fake Claude and checks the answer.

    python scripts/smoke_test.py            # with the Python that has Loro installed (or the source checkout on its path)

What it proves on the system it runs on: the server starts and answers, the token is checked, a conversation goes through the
Claude adapter (a subprocess, its output, the events) and the version it reports is the one installed. Runs on macOS, Linux and
Windows (CI runs it after each installer). It uses its own temporary data folder and a free port, and stops everything at the end.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOKEN = "smoke-test-token-0123456789abcdef"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def call(base: str, path: str, body: dict | None = None, timeout: float = 30, stream: bool = False):
    request = urllib.request.Request(base + path, method="POST" if body is not None else "GET",
                                     headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"},
                                     data=None if body is None else json.dumps(body).encode())
    with urllib.request.urlopen(request, timeout=timeout) as reply:  # noqa: S310 - 127.0.0.1
        raw = reply.read().decode("utf-8", "replace")
    return raw if stream else json.loads(raw or "null")


def wrapper(folder: Path) -> Path:
    """An executable that runs fake_claude.py with this Python (a `.py` cannot be run directly on Windows)."""
    fake = HERE / "fake_claude.py"
    folder = folder / "bin"  # not next to `claude/`, the folder Claude Code keeps its conversations in
    folder.mkdir(exist_ok=True)
    if os.name == "nt":
        path = folder / "claude.cmd"
        path.write_text(f'@echo off\r\n"{sys.executable}" "{fake}" %*\r\n', encoding="utf-8")
    else:
        path = folder / "claude"
        path.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{fake}" "$@"\n', encoding="utf-8")
        path.chmod(0o755)
    return path


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="loro-smoke-"))
    data, project = work / "data", work / "project"
    data.mkdir()
    project.mkdir()
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    (data / "config.json").write_text(json.dumps({
        "tls_mode": "off", "api_token": TOKEN, "default_workdir": str(project), "onboarding_completed": True,
        "engines": {"claude": {"bin": str(wrapper(work))}}}), encoding="utf-8")
    env = {**os.environ, "CLAUDE_CONFIG_DIR": str(work / "claude"), "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
    log = (work / "server.log").open("wb")  # noqa: SIM115 - closed in the `finally` below
    try:
        server = subprocess.Popen([sys.executable, "-m", "loro_api", "--headless", "--foreground", "--data-dir", str(data),
                                   "--host", "127.0.0.1", "--port", str(port)], stdout=log, stderr=subprocess.STDOUT, env=env,
                                  stdin=subprocess.DEVNULL)
    except OSError:
        log.close()
        raise
    failures: list[str] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        print(("  ok   " if ok else "  FAIL ") + name + (f"  ({detail})" if detail and not ok else ""), flush=True)
        if not ok:
            failures.append(name)

    try:
        up = False
        for _ in range(120):
            if server.poll() is not None:
                break
            try:
                up = urllib.request.urlopen(base + "/welcome", timeout=2).status == 200  # noqa: S310
            except OSError:
                time.sleep(0.5)
                continue
            break
        check("the server starts and answers /welcome", up, f"exit code {server.poll()}")
        if up:
            try:
                call(base, "/status")
                check("the token is accepted", True)
            except urllib.error.HTTPError as exc:
                check("the token is accepted", False, f"HTTP {exc.code}")
            bad = urllib.request.Request(base + "/status", headers={"Authorization": "Bearer wrong"})
            try:
                urllib.request.urlopen(bad, timeout=10)  # noqa: S310
                check("a wrong token is refused", False, "it answered 200")
            except urllib.error.HTTPError as exc:
                check("a wrong token is refused", exc.code in (401, 403), f"HTTP {exc.code}")
            status = call(base, "/status")
            installed = subprocess.run([sys.executable, "-c", "import loro_api; print(loro_api.__version__)"], capture_output=True,
                                       text=True, env=env).stdout.strip()
            check("it reports the installed version", status.get("server_version") == installed, f"{status.get('server_version')} vs {installed}")
            call(base, "/session", {"engine": "claude", "workdir": str(project)})
            raw = call(base, "/chat/stream", {"prompt": "hola smoke", "engine": "claude", "workdir": str(project)}, timeout=60, stream=True)
            events = [json.loads(line[6:]) for line in raw.splitlines() if line.startswith("data: ")]
            kinds = [event.get("type") for event in events]
            done = next((event for event in events if event.get("type") == "done"), {})
            check("a conversation goes through the Claude adapter", "done" in kinds and "Recibido" in str(done.get("response")),
                  f"events {kinds[:8]} error {[e.get('message') for e in events if e.get('type') == 'error']}")
    except Exception as exc:  # noqa: BLE001 - a smoke test reports, it does not crash
        check("no unexpected error", False, f"{type(exc).__name__}: {exc}")
    finally:
        server.terminate()
        try:
            server.wait(timeout=15)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()
        log.close()
        if failures:
            print("\n--- server log (last lines) ---")
            print("\n".join((work / "server.log").read_text(encoding="utf-8", errors="replace").splitlines()[-25:]))
        shutil.rmtree(work, ignore_errors=True)
    print("\nSMOKE TEST " + ("FAILED: " + ", ".join(failures) if failures else "PASSED"))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
