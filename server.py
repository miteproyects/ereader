"""Local e-reader server: ingest PDFs / EPUBs / TXT / web articles and serve a
reflowable reading UI. Single-user, localhost only. No external services."""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

import httpx
from fastapi import Body, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import HTMLResponse

import extract

def _writable_data_dir() -> Path:
    """A per-user, always-writable data directory so the single packaged .exe
    runs from anywhere (Desktop, Downloads, a USB stick, even Program Files) on
    any machine -- just like an installed app stores its data under the user
    profile rather than next to the binary."""
    candidates = []
    if sys.platform.startswith("win"):
        for env in ("LOCALAPPDATA", "APPDATA"):
            v = os.environ.get(env)
            if v:
                candidates.append(Path(v) / "ereader")
    elif sys.platform == "darwin":
        candidates.append(Path.home() / "Library" / "Application Support" / "ereader")
    else:
        v = os.environ.get("XDG_DATA_HOME")
        candidates.append(Path(v) / "ereader" if v else
                          Path.home() / ".local" / "share" / "ereader")
    # last resorts: next to the executable, then the temp dir
    candidates.append(Path(sys.executable).resolve().parent / "ereader-data")
    candidates.append(Path(tempfile.gettempdir()) / "ereader")
    for c in candidates:
        try:
            c.mkdir(parents=True, exist_ok=True)
            return c
        except Exception:
            continue
    return Path(tempfile.gettempdir())


# Paths: when frozen (PyInstaller .exe) the read-only UI + seed books live inside
# the bundle (sys._MEIPASS); the writable library lives in the per-user data dir.
# In dev (not frozen) both are just the repo directory.
if getattr(sys, "frozen", False):
    BASE = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    DATA = _writable_data_dir()
else:
    BASE = Path(__file__).resolve().parent
    DATA = BASE
WEB = BASE / "web"
LIB = DATA / "library"
LIB.mkdir(parents=True, exist_ok=True)
# First run of the frozen app: seed the bundled book(s) into the writable library.
if getattr(sys, "frozen", False):
    _seed = BASE / "library"
    if _seed.is_dir():
        for _p in _seed.glob("*.json"):
            _dst = LIB / _p.name
            if not _dst.exists():
                try:
                    shutil.copy2(_p, _dst)
                except Exception:
                    pass

BOOKS: dict[str, dict] = {}
DOC_EXT = {"pdf", "epub", "mobi", "fb2", "xps", "cbz"}
TXT_EXT = {"txt", "text", "md", "markdown"}
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")


# ----------------------------------------------------------------- storage --

def load_all() -> None:
    BOOKS.clear()
    for p in sorted(LIB.glob("*.json")):
        try:
            b = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(b, dict) and "chapters" in b and "id" in b:
                BOOKS[b["id"]] = b
        except Exception:
            pass


def save_book(book: dict) -> dict:
    bid = book["id"]
    # if a *different* book already owns this id, suffix to avoid clobbering
    if bid in BOOKS and BOOKS[bid].get("title") != book.get("title"):
        n = 2
        while f"{bid}-{n}" in BOOKS:
            n += 1
        bid = f"{bid}-{n}"
        book["id"] = bid
        book["cover_color"] = extract.cover_color(bid)
    BOOKS[bid] = book
    (LIB / f"{bid}.json").write_text(json.dumps(book, ensure_ascii=False),
                                     encoding="utf-8")
    return book


def ingest_file(path: str, filename: str, source_url: str | None = None) -> dict:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    stem = os.path.splitext(os.path.basename(filename))[0]
    if ext in TXT_EXT:
        raw = Path(path).read_text(encoding="utf-8", errors="ignore")
        book = extract.extract_text(raw, title=stem, source_type="txt",
                                    source_url=source_url)
    else:
        book = extract.extract_document(
            path, source_type=(ext or "pdf"), source_url=source_url,
            title_hint=None if ext in DOC_EXT else stem)
    return save_book(book)


def ingest_url(url: str) -> dict:
    with httpx.Client(follow_redirects=True, timeout=30.0,
                      headers={"User-Agent": UA}) as c:
        r = c.get(url)
        r.raise_for_status()
        ctype = r.headers.get("content-type", "").lower()
        is_pdf = "pdf" in ctype or url.lower().split("?")[0].endswith(".pdf")
        is_epub = "epub" in ctype or url.lower().split("?")[0].endswith(".epub")
        if is_pdf or is_epub:
            suffix = ".pdf" if is_pdf else ".epub"
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tf:
                tf.write(r.content)
                tmp = tf.name
            try:
                book = extract.extract_document(
                    tmp, source_type=("pdf" if is_pdf else "epub"),
                    source_url=url)
            finally:
                os.unlink(tmp)
            return save_book(book)
        book = extract.extract_article(r.text, url)
        return save_book(book)


# ----------------------------------------------------------------- shaping --

_META = ("id", "title", "author", "source_type", "source_url", "added_at",
         "cover_color", "word_count")


def library_item(b: dict) -> dict:
    d = {k: b.get(k) for k in _META}
    d["n_chapters"] = len(b["chapters"])
    d["minutes"] = round(b.get("word_count", 0) / 230)   # ~230 wpm
    return d


def book_detail(b: dict) -> dict:
    d = library_item(b)
    d["toc"] = [{"idx": i, "id": c["id"], "level": c["level"],
                 "title": c["title"], "book": c.get("book", ""),
                 "words": sum(len(x["text"].split()) for x in c["blocks"])}
                for i, c in enumerate(b["chapters"])]
    return d


# --------------------------------------------------------------------- app --

app = FastAPI(title="ereader")
load_all()


@app.get("/api/health")
def health():
    return {"ok": True, "books": len(BOOKS)}


@app.get("/api/library")
def api_library():
    items = [library_item(b) for b in BOOKS.values()]
    items.sort(key=lambda x: x.get("added_at") or "", reverse=True)
    return {"books": items}


@app.get("/api/books/{bid}")
def api_book(bid: str):
    b = BOOKS.get(bid)
    if not b:
        raise HTTPException(404, "book not found")
    return book_detail(b)


@app.get("/api/books/{bid}/chapters/{idx}")
def api_chapter(bid: str, idx: int):
    b = BOOKS.get(bid)
    if not b:
        raise HTTPException(404, "book not found")
    if idx < 0 or idx >= len(b["chapters"]):
        raise HTTPException(404, "chapter out of range")
    ch = b["chapters"][idx]
    return {"idx": idx, "id": ch["id"], "level": ch["level"],
            "title": ch["title"], "book": ch.get("book", ""),
            "blocks": ch["blocks"],
            "has_prev": idx > 0, "has_next": idx < len(b["chapters"]) - 1}


@app.get("/api/books/{bid}/search")
def api_search(bid: str, q: str):
    b = BOOKS.get(bid)
    if not b:
        raise HTTPException(404, "book not found")
    q = (q or "").strip()
    if len(q) < 2:
        return {"q": q, "count": 0, "results": []}
    ql = q.lower()
    out = []
    for i, ch in enumerate(b["chapters"]):
        for bi, blk in enumerate(ch["blocks"]):
            low = blk["text"].lower()
            pos = low.find(ql)
            if pos == -1:
                continue
            t = blk["text"]
            s = max(0, pos - 45)
            e = min(len(t), pos + len(q) + 45)
            snip = ("…" if s > 0 else "") + t[s:e] + ("…" if e < len(t) else "")
            out.append({"chapter_idx": i, "chapter_title": ch["title"],
                        "block_idx": bi, "snippet": snip})
            if len(out) >= 400:
                return {"q": q, "count": len(out), "results": out, "truncated": True}
    return {"q": q, "count": len(out), "results": out}


@app.post("/api/books/upload")
async def api_upload(file: UploadFile = File(...)):
    data = await file.read()
    if not data:
        raise HTTPException(400, "empty file")
    name = file.filename or "upload"
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else "pdf"
    with tempfile.NamedTemporaryFile(delete=False, suffix=f".{ext}") as tf:
        tf.write(data)
        tmp = tf.name
    try:
        book = ingest_file(tmp, name)
    except Exception as ex:
        raise HTTPException(422, "could not read this file: " + " ".join(str(ex).split()))
    finally:
        os.unlink(tmp)
    return library_item(book)


@app.post("/api/books/url")
def api_url(payload: dict = Body(...)):
    url = (payload.get("url") or "").strip()
    if not url.startswith(("http://", "https://")):
        raise HTTPException(400, "please paste a full http(s) link")
    try:
        book = ingest_url(url)
    except httpx.HTTPError as ex:
        raise HTTPException(422, "could not fetch link: " + " ".join(str(ex).split()))
    except Exception as ex:
        raise HTTPException(422, "could not read link: " + " ".join(str(ex).split()))
    return library_item(book)


@app.delete("/api/books/{bid}")
def api_delete(bid: str):
    BOOKS.pop(bid, None)
    (LIB / f"{bid}.json").unlink(missing_ok=True)
    return {"ok": True}


@app.get("/", response_class=HTMLResponse)
def index():
    return (WEB / "index.html").read_text(encoding="utf-8")


if __name__ == "__main__":
    import sys
    if len(sys.argv) >= 3 and sys.argv[1] == "ingest":
        bk = ingest_file(sys.argv[2], os.path.basename(sys.argv[2]))
        print(f"ingested: {bk['id']}  ·  {bk['title']}  ·  "
              f"{len(bk['chapters'])} chapters  ·  {bk['word_count']} words")
    else:
        print("usage: python server.py ingest <path>   (run the app via uvicorn)")
