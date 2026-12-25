# -*- mode: python ; coding: utf-8 -*-
import platform
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

block_cipher = None

# SVR-09: the bundle says the version the server says.
import re as _re
APP_VERSION = _re.search(r'__version__ = "([^"]+)"', open("loro_api/__init__.py", encoding="utf-8").read()).group(1)

hiddenimports = (
    collect_submodules("uvicorn")
    + collect_submodules("fastapi")
    + collect_submodules("starlette")
    + collect_submodules("pystray")
    + collect_submodules("edge_tts")
    + collect_submodules("loro_api.adapters")
    + collect_submodules("loro_api.adapters")
    + [
        "PIL._tkinter_finder",
        "multipart",
        "python_multipart",
        "dotenv",
        "qrcode",
    ]
    # Windows consoles (ConPTY): imported only on Windows, so the analysis is told about it.
    + (["winpty"] if platform.system() == "Windows" else [])
)

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=[],
    datas=[
        ("../LICENSE", "licenses"),
        ("../THIRD_PARTY_NOTICES*.md", "licenses"),
        ("../licenses/*.txt", "licenses"),
        ("loro_api/errors_es.txt", "loro_api"),
        ("loro_api/server_es.txt", "loro_api"),
        ("loro_api/engine_canary_shapes.json", "loro_api"),  # the engines' output shapes the canary knows
        ("loro_api/builtin_skills/loro-para-agentes/SKILL.md", "loro_api/builtin_skills/loro-para-agentes"),
        ("loro_api/web/*", "loro_api/web"),
        ("loro_api/web/static/*", "loro_api/web/static"),
        ("loro_api/web/static/vendor/*.js", "loro_api/web/static/vendor"),
        ("loro_api/web/static/vendor/*.md", "loro_api/web/static/vendor"),
        ("loro_api/web/static/vendor/editor/*", "loro_api/web/static/vendor/editor"),
        ("loro_api/web/static/vendor/xterm/*", "loro_api/web/static/vendor/xterm"),
        ("loro_api/web/static/fonts/*", "loro_api/web/static/fonts"),
        ("loro_api/web/static/avatars/*", "loro_api/web/static/avatars"),
    ]
    + collect_data_files("tzdata"),  # Windows has no system time-zone database (the package is only installed there)
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # sherpa-onnx contains GPL-3 eSpeak NG. Download it on demand outside the bundle.
    excludes=["sherpa_onnx", "sherpa_onnx_core"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

if platform.system() == "Darwin":
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="Loro",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        argv_emulation=False,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.zipfiles,
        a.datas,
        strip=False,
        upx=False,
        name="Loro",
    )
    app = BUNDLE(
        coll,
        name="Loro.app",
        icon="loro.icns",
        bundle_identifier="dev.sergiomoral.loro",
        info_plist={
            "CFBundleName": "Loro",
            "CFBundleDisplayName": "Loro",
            "CFBundleVersion": APP_VERSION,
            "CFBundleShortVersionString": APP_VERSION,
            "LSUIElement": True,
            "NSHighResolutionCapable": True,
            "NSLocalNetworkUsageDescription": "Loro necesita acceso a la red local para conectarse con tus dispositivos y servidores (como SSH o clientes en tu Wi-Fi).",
        },
    )
elif platform.system() == "Windows":
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.zipfiles,
        a.datas,
        [("X utf8", None, "OPTION")],  # MP84-03: Windows would decode what git and the shell print with the ANSI code page
        name="Loro",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=True,
        # A real console (`Loro.exe doctor`, `--print-token` print to the terminal and honour `>` and `|`), hidden at once
        # when Windows made it for this launch (double click, autostart). `--onefile` runs the code in a child of the
        # bootloader, so `AttachConsole(ATTACH_PARENT_PROCESS)` cannot reach the terminal (REV10-B12, tried in the VM).
        console=True,
        hide_console="hide-early",
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.zipfiles,
        a.datas,
        [],
        name="loro-api",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=True,
        console=True,
    )
