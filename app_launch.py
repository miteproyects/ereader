"""Windows desktop entry point for the ereader.

Starts the FastAPI server on a free local port and opens it. On Windows it
prefers Microsoft Edge in "app" mode (a clean, chrome-free window) and falls
back to the default browser. Bundled into a single ereader.exe (see ereader.spec).
"""
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser

import uvicorn

import server  # sets up paths + loads the library at import time


def _free_port(preferred=8000):
    # Prefer a STABLE port: the browser stores bookmarks/reading-position in
    # localStorage, which is keyed by origin (host:port). Same port => persistence.
    for port in (preferred, 8001, 8002, 8080, 0):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind(("127.0.0.1", port))
            chosen = s.getsockname()[1]
            s.close()
            return chosen
        except OSError:
            s.close()
    return preferred


def _open(url):
    import os
    if os.environ.get("EREADER_NO_BROWSER"):
        return
    if sys.platform.startswith("win"):
        for exe in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"):
            try:
                subprocess.Popen([exe, f"--app={url}", "--new-window"])
                return
            except Exception:
                pass
    webbrowser.open(url)


def _wait_then_open(url, stop):
    for _ in range(80):
        if stop.is_set():
            return
        try:
            with urllib.request.urlopen(url + "/api/health", timeout=0.5) as r:
                if r.status == 200:
                    break
        except Exception:
            time.sleep(0.25)
    _open(url)


def main():
    port = _free_port(8000)
    url = f"http://127.0.0.1:{port}"
    stop = threading.Event()
    threading.Thread(target=_wait_then_open, args=(url, stop), daemon=True).start()

    print()
    print("  ===============================================")
    print("    ereader is starting...")
    print(f"    Opening {url}")
    print("    KEEP THIS WINDOW OPEN while you read.")
    print("    Close this window to quit the app.")
    print("  ===============================================")
    print()

    config = uvicorn.Config(server.app, host="127.0.0.1", port=port,
                            log_level="warning")
    try:
        uvicorn.Server(config).run()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()


if __name__ == "__main__":
    main()
