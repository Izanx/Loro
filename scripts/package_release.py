#!/usr/bin/env python3
"""Build the packaged app for THIS system and leave the release zip and its checksum in `release/`.

    python scripts/package_release.py [--out release]

The names are the ones the update of the packaged app looks for (`loro_api/app_update.py`):
    Loro-<version>-<macos|windows|linux>-<arm64|x64>.zip   and   <same name>.sha256
`.github/workflows/release.yml` runs it on each system when a release is published and uploads the two files; run it by
hand on a Mac to attach that Mac's build (`gh release upload vX.Y.Z release/* --clobber`).
Needs `pip install -r server/requirements.txt pyinstaller`.
"""
from __future__ import annotations

import argparse
import hashlib
import platform
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SERVER = REPO / "server"
sys.path.insert(0, str(SERVER))

from loro_api import __version__  # noqa: E402
from loro_api.app_update import asset_name  # noqa: E402


def built_program(dist: Path) -> Path:
    name = {"Darwin": "Loro.app", "Windows": "Loro.exe"}.get(platform.system(), "loro-api")
    program = dist / name
    if not program.exists():
        raise SystemExit(f"PyInstaller did not leave {program}")
    return program


def zip_program(program: Path, archive: Path) -> None:
    archive.unlink(missing_ok=True)
    if platform.system() == "Darwin":  # `ditto` keeps the links and the signature of the bundle
        subprocess.run(["/usr/bin/ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", str(program), str(archive)], check=True)
        return
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
        bundle.write(program, program.name)  # keeps the executable bit in the zip


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=REPO / "release")
    args = parser.parse_args()
    name = asset_name(__version__)
    if not name:
        raise SystemExit(f"There is no release build for {platform.system()} {platform.machine()}.")
    out = args.out.resolve()
    work = out / "pyinstaller"
    shutil.rmtree(work, ignore_errors=True)
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", str(work / "dist"),
                    "--workpath", str(work / "work"), "loro.spec"], cwd=SERVER, check=True)
    archive = out / name
    zip_program(built_program(work / "dist"), archive)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (out / f"{name}.sha256").write_text(f"{digest}  {name}\n", encoding="utf-8")
    shutil.rmtree(work, ignore_errors=True)
    print(f"{archive} ({archive.stat().st_size // (1024 * 1024)} MB)\n{digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
