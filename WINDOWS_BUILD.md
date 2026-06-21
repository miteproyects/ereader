# Build `ereader.exe` for your Surface Laptop (7th Edition)

Your Surface Laptop 7 is a **Copilot+ PC running Windows on ARM (Snapdragon X)**.
A Windows program has to be compiled on Windows, so the cleanest path is to build
it **on the Surface itself** — that way the result matches your machine automatically.

It's a one-time, ~5-minute setup. After that you have a single `ereader.exe` you
double-click forever.

---

## Step 1 — Install Python (one time)

1. On the Surface, open: https://www.python.org/downloads/windows/
2. Download **Python 3.12** — the **"Windows installer (64-bit)"** (the x64 one).
   - *Why x64 and not ARM64?* x64 runs under Windows-on-ARM's built-in emulation
     and **every** package has a ready-made x64 wheel, so the build "just works."
     For a reader app the tiny emulation overhead is unnoticeable (it only serves
     local files). If you'd rather have a native build, see *Snapdragon / ARM64* below.
3. Run the installer. On the **first screen, TICK "Add python.exe to PATH"**, then
   click *Install Now*.

## Step 2 — Copy this folder to the Surface

Copy the whole **`ereader`** folder to the Surface (USB stick, OneDrive, etc.).
You need these files (all already here):
`server.py`, `extract.py`, `app_launch.py`, `ereader.spec`,
`requirements-win.txt`, `build_windows.bat`, the `web/` folder, and the
`library/…omnibus.json` book.

## Step 3 — Build it

Double-click **`build_windows.bat`**.

It creates an isolated environment, installs the dependencies, and compiles the
app. First run downloads ~100–150 MB and takes a few minutes. When it finishes
you'll see:

```
DONE.
Your app:  ...\ereader\dist\ereader.exe
```

## Step 4 — Run it

Double-click **`dist\ereader.exe`**.

- A small black console window appears and your browser opens straight into the book.
- **Keep the console window open** while reading. **Close it to quit** the app.
- That single `ereader.exe` is all you need — you can move it anywhere (Desktop,
  Start Menu). On first launch it creates an `ereader-data\` folder next to itself
  for your library; books you add and your reading data live there.

---

## First-launch warnings (normal, expected)

- **"Windows protected your PC" (SmartScreen):** click **More info → Run anyway**.
  This appears because the app isn't code-signed (signing costs money and isn't
  needed for your own personal app).
- **Antivirus flags it:** PyInstaller single-file apps are sometimes false-flagged.
  If that happens, allow/whitelist `ereader.exe`. It makes no network calls except
  when *you* paste a URL to import an article.

## Snapdragon / ARM64 (optional — a native build)

If you want a native ARM64 build (fastest startup, no emulation), install the
**ARM64** Python from python.org instead of the x64 one, then run
`build_windows.bat` the same way. The pinned `pymupdf` and `lxml` ship ARM64
Windows wheels, so this usually works. **If `pip install` fails** on any package,
just uninstall ARM64 Python, install the **x64** Python, and rebuild — the x64
path is the reliable fallback.

## Tips

- **Bookmarks, reading position, theme** are stored by the browser (per site), so
  use the **same browser** each time. The app prefers a fixed address
  (`127.0.0.1:8000`) precisely so that data sticks.
- To **rebuild** after I send you an updated `web\index.html` or `server.py`,
  just replace those files and double-click `build_windows.bat` again.
- To reclaim space, you can delete the `build\` and `.build-venv\` folders after a
  successful build — keep `dist\ereader.exe`.
