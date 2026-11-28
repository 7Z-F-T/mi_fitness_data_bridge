# -*- mode: python ; coding: utf-8 -*-
# ruff: noqa: F821
"""PyInstaller spec for the local-first desktop build.

Build from the repository root after the frontend build:

    cd frontend && pnpm install && pnpm build
    python scripts/generate_icons.py        # optional custom icon
    pyinstaller packaging/pyinstaller/mi-fitness-bridge.spec

The result is a onedir bundle with a console executable. The console stays
visible intentionally: `desktop` runs in the foreground and Ctrl+C (or closing
the window) stops the local service. A native window/tray shell is a later
phase. The same executable also runs `serve`, `sync`, `export` and `coach`.
"""

import importlib.util
import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parents[1]
FRONTEND_DIST = ROOT / "frontend" / "dist"
ENTRY = ROOT / "packaging" / "pyinstaller" / "entry.py"

if not (FRONTEND_DIST / "index.html").is_file():
    raise SystemExit(
        "frontend/dist is missing. Run `cd frontend && pnpm install && pnpm build` first."
    )

_version_text = (ROOT / "src" / "mi_fitness_mcp" / "__init__.py").read_text(
    encoding="utf-8"
)
_version_match = re.search(r'^__version__\s*=\s*"([^"]+)"\s*$', _version_text, re.M)
if _version_match is None:
    raise SystemExit("__version__ not found in src/mi_fitness_mcp/__init__.py")
APP_VERSION = _version_match.group(1)

if sys.platform == "darwin":
    _icon = ROOT / "packaging" / "icons" / "icon.icns"
elif sys.platform == "win32":
    _icon = ROOT / "packaging" / "icons" / "icon.ico"
else:
    _icon = None
ICON = str(_icon) if _icon is not None and _icon.is_file() else None

# Collect dynamic imports that PyInstaller's static analysis can miss. Keep the
# set narrow: collecting every MCP/fastapi/pydantic submodule also imports
# optional CLI/style extras that are not installed (for example mcp.cli ->
# typer). The optional Anthropic SDK is guarded for minimal installs.
hiddenimports = [
    "mcp.server",
    "mcp.server.stdio",
    "mcp.types",
    "mi_fitness_mcp.cli_database",
    "mi_fitness_mcp.database_paths",
]
for _module in (
    "uvicorn",
    "keyring.backends",
    "secretstorage",
    "jeepney",
    "anthropic",
):
    if importlib.util.find_spec(_module) is not None:
        hiddenimports += collect_submodules(_module)

a = Analysis(
    [str(ENTRY)],
    pathex=[str(ROOT / "src")],
    binaries=[],
    datas=[(str(FRONTEND_DIST), "frontend/dist")],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "pytest", "tests"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="mi-fitness-bridge",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=ICON,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="mi-fitness-bridge",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="Mi Fitness Bridge.app",
        icon=ICON,
        bundle_identifier="io.github.shkyyy18.mi-fitness-data-bridge",
        info_plist={
            "CFBundleDisplayName": "Mi Fitness Bridge",
            "CFBundleName": "Mi Fitness Bridge",
            "CFBundleShortVersionString": APP_VERSION,
            "CFBundleVersion": APP_VERSION,
            "LSMinimumSystemVersion": "11.0",
            "NSHighResolutionCapable": True,
        },
    )
