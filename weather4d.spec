# PyInstaller spec for weather4d
# -*- mode: python ; coding: utf-8 -*-
#
# Build:  python -m PyInstaller weather4d.spec
# Output: dist/weather4d/weather4d.exe (folder distribution)
#
# Single-file is avoided because PySide6 + QtWebEngine bundled into a
# single .exe takes ~5+ minutes to extract on every launch.

import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files

block_cipher = None
src = Path("src").resolve()

# Collect everything for native-heavy dependencies. PySide6 has its own
# hooks but we bundle data + dynamic libs explicitly to be safe.
datas, binaries, hiddenimports = [], [], []

for pkg in ("PySide6", "shiboken6", "cfgrib", "eccodes", "xarray",
            "netCDF4", "camoufox", "browserforge", "playwright",
            "apify_fingerprint_datapoints", "language_tags"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception as e:
        print(f"WARNING: collect_all({pkg!r}) failed: {e}")

# eccodes ships a definitions tree the C lib needs at runtime.
try:
    datas += collect_data_files("eccodes", include_py_files=False)
except Exception:
    pass

# Bundle the project's Qt HTML assets (wind chart, viewer map).
project_assets = [
    (str(src / "weather4d" / "ui" / "viewer" / "wind_chart.html"),
     "weather4d/ui/viewer"),
    (str(src / "weather4d" / "ui" / "viewer" / "viewer_map.html"),
     "weather4d/ui/viewer"),
]
datas += project_assets


a = Analysis(
    ["src/weather4d/__main__.py"],
    pathex=["src"],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports + [
        "weather4d", "weather4d.ui", "weather4d.ui.viewer",
        "weather4d.viewer", "weather4d.sources",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Heavy science modules we don't actually use at runtime. NOTE: pydoc
        # cannot be excluded — pyarrow.vendored.docscrape needs it at import.
        "tkinter", "test", "scipy.tests",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="weather4d",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,        # GUI app — no console window
    disable_windowed_traceback=False,
    icon=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="weather4d",
)
