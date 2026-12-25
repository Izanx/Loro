#!/usr/bin/env python3
"""Two checks of a release build, before anybody downloads it. Only the standard library.

    python scripts/check_build.py version v0.9.0   # the tag names the version of the code (the zips are named after it)
    python scripts/check_build.py start release    # the program inside the zip starts and serves its welcome page
"""
from __future__ import annotations

import os
import platform
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SECONDS = 120


def check_version(tag: str) -> None:
    text = (REPO / "server" / "loro_api" / "__init__.py").read_text(encoding="utf-8")
    found = re.search(r'__version__ = "([^"]+)"', text)
    version = found.group(1) if found else ""
    if tag != f"v{version}":
        raise SystemExit(f"The tag is {tag!r} and the code says {version!r}: the updater would not find these files.")
    print(f"{tag} is the version of the code")


def unpack(archive: Path, folder: Path) -> Path:
    if platform.system() == "Darwin":
        subprocess.run(["/usr/bin/ditto", "-x", "-k", str(archive), str(folder)], check=True)
        return next((folder / "Loro.app" / "Contents" / "MacOS").iterdir())
    with zipfile.ZipFile(archive) as bundle:
        bundle.extractall(folder)
    program = folder / ("Loro.exe" if platform.system() == "Windows" else "loro-api")
    program.chmod(0o755)
    return program


def check_start(release: Path) -> None:
    archives = sorted(release.glob("Loro-*.zip"))
    if len(archives) != 1:
        raise SystemExit(f"Expected one zip in {release}: {archives}")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        home = Path(folder) / "a home"  # with a space, as many have
        home.mkdir()
        program = unpack(archives[0], home)
        env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home)}
        log = Path(folder) / "log.txt"
        with log.open("wb") as output:
            process = subprocess.Popen([str(program), "--headless", "--foreground", "--port", str(port), "--data-dir", str(home / "data")],
                                       stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT, env=env)
        try:
            deadline = time.monotonic() + SECONDS
            while time.monotonic() < deadline and process.poll() is None:
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/welcome", timeout=3) as page:
                        if b"Loro" in page.read():
                            print(f"{archives[0].name} starts")
                            return
                except OSError:
                    time.sleep(1)
            raise SystemExit("The program did not start:\n" + log.read_text(encoding="utf-8", errors="replace")[-4000:])
        finally:
            process.terminate()
            try:
                process.wait(20)
            except subprocess.TimeoutExpired:
                process.kill()


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("version", "start"):
        raise SystemExit(__doc__)
    if sys.argv[1] == "version":
        check_version(sys.argv[2])
    else:
        check_start(Path(sys.argv[2]).resolve())
