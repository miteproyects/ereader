# -*- mode: python ; coding: utf-8 -*-
# Single-file Windows executable for the ereader. Architecture (x64 / ARM64)
# follows whatever Python builds it, so build this ON the target machine.
import glob
from PyInstaller.utils.hooks import collect_all, collect_submodules

# Bundle the web UI + every parsed book (*.json) as first-run seeds.
# Source PDFs/EPUBs in library/ are intentionally excluded (not needed at runtime).
datas = [("web", "web")]
datas += [(f, "library") for f in glob.glob("library/*.json")]
binaries = []
hiddenimports = []

# Heavy / native / data-carrying packages: grab everything they ship.
for pkg in ("fitz", "pymupdf", "trafilatura", "justext", "courlan",
            "htmldate", "dateparser", "lxml", "lxml_html_clean", "tld",
            "babel", "charset_normalizer"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        pass

hiddenimports += collect_submodules("uvicorn")
hiddenimports += [
    "uvicorn.logging", "uvicorn.loops.auto", "uvicorn.loops.asyncio",
    "uvicorn.protocols.http.auto", "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets.auto", "uvicorn.lifespan.on",
    "fastapi", "starlette", "starlette.middleware", "starlette.responses",
    "httpx", "httpcore", "anyio", "h11",
    "multipart", "python_multipart",
    "extract", "server",
]

a = Analysis(
    ["app_launch.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["playwright", "pyee", "tkinter", "pytest", "_pytest",
              "uvloop", "PIL", "numpy", "matplotlib"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="ereader",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
