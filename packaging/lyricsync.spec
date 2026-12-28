# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller specification for LyricSync Studio (Windows & macOS desktop bundles)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
)

ROOT = Path(SPECPATH).parent.resolve()
APP_NAME = "LyricSync Studio"
APP_VERSION = os.environ.get("LYRICSYNC_VERSION", "2.1.0").lstrip("v")

datas = [
    (str(ROOT / "static"), "static"),
]
datas += collect_data_files("certifi")
datas += collect_data_files("webview")

binaries = []
binaries += collect_dynamic_libs("webview")

hiddenimports = [
    *collect_submodules("src"),
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.loops.asyncio",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "uvicorn.lifespan.off",
    "anyio._backends._asyncio",
    "webview",
    "webview.platforms",
]

if sys.platform == "win32":
    datas += collect_data_files("pythonnet")
    datas += collect_data_files("clr_loader")
    binaries += collect_dynamic_libs("pythonnet")
    binaries += collect_dynamic_libs("clr_loader")
    hiddenimports += [
        "webview.platforms.edgechromium",
        "webview.platforms.winforms",
        "clr",
        "pythonnet",
        "clr_loader",
        "clr_loader.netfx",
        "clr_loader.hostfxr",
        "cffi",
        "_cffi_backend",
    ]
    icon_file = str(ROOT / "static" / "icon.ico")
elif sys.platform == "darwin":
    hiddenimports += [
        "webview.platforms.cocoa",
        "objc",
        "Foundation",
        "AppKit",
        "WebKit",
    ]
    mac_icon = os.environ.get("LYRICSYNC_MAC_ICON", "")
    icon_file = mac_icon if mac_icon and Path(mac_icon).is_file() else None
else:
    hiddenimports += [
        "webview.platforms.gtk",
        "webview.platforms.qt",
    ]
    icon_file = str(ROOT / "static" / "icon.png")

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "_pytest", "tkinter"],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon_file,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name=APP_NAME,
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name=f"{APP_NAME}.app",
        icon=icon_file,
        bundle_identifier="com.mehmetberkk.lyricsyncstudio",
        info_plist={
            "CFBundleName": APP_NAME,
            "CFBundleDisplayName": APP_NAME,
            "CFBundleVersion": APP_VERSION,
            "CFBundleShortVersionString": APP_VERSION,
            "NSHighResolutionCapable": True,
            "NSAppTransportSecurity": {
                "NSAllowsLocalNetworking": True,
                "NSAllowsArbitraryLoads": True,
            },
        },
    )
