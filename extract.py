"""Text extraction: PDF / EPUB / TXT / web article -> reflowable structured book.

A normalized "book":
    { id, title, author, source_type, source_url, added_at, cover_color,
      word_count,
      chapters: [ { id, level, title, book, blocks:[{type:"h"|"p", text}] } ] }

Goal is *reflowable* reading text (Kindle-style), not a faithful PDF render:
reconstruct paragraphs, de-hyphenate soft line breaks, drop running
headers/footers & page numbers, and split big sections into chapters.
"""
from __future__ import annotations

import hashlib
import re
import statistics
from datetime import datetime, timezone

import fitz  # PyMuPDF


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def slugify(text: str) -> str:
    text = re.sub(r"[^\w\s-]", "", (text or "").lower()).strip()
    text = re.sub(r"[\s_-]+", "-", text)
    return text[:60] or "book"


def cover_color(seed: str) -> str:
    h = int(hashlib.md5(seed.encode("utf-8")).hexdigest(), 16)
    return _hsl_to_hex(h % 360, 44, 36)


def _hsl_to_hex(h: float, s: float, lum: float) -> str:
    s /= 100.0
    lum /= 100.0
    c = (1 - abs(2 * lum - 1)) * s
    x = c * (1 - abs((h / 60.0) % 2 - 1))
    m = lum - c / 2
    r, g, b = [
        (c, x, 0), (x, c, 0), (0, c, x), (0, x, c), (x, 0, c), (c, 0, x),
    ][int(h // 60) % 6]
    return "#{:02x}{:02x}{:02x}".format(
        round((r + m) * 255), round((g + m) * 255), round((b + m) * 255)
    )


def _word_count(chapters: list[dict]) -> int:
    return sum(len(b["text"].split()) for ch in chapters for b in ch["blocks"])


_PAGE_NUM_RE = re.compile(r"^\s*[\divxlcdmIVXLCDM\.\-—\s]+\s*$")
_BARE_NUM_RE = re.compile(r"^\d{1,4}$")
_CHAP_RE = re.compile(r"^(chapter|part|book)\b", re.IGNORECASE)


def _join_lines(lines: list[str]) -> str:
    out = ""
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        if not out:
            out = ln
        elif (out.endswith("-") and len(out) > 1
              and out[-2].isalpha() and ln[:1].islower()):
            out = out[:-1] + ln          # de-hyphenate soft break
        else:
            out = out + " " + ln
    return re.sub(r"\s+", " ", out).strip()


# --------------------------------------------------------------- PDF / EPUB --

def extract_document(path: str, *, source_type: str, source_url: str | None,
                     title_hint: str | None = None) -> dict:
    doc = fitz.open(path)
    meta = doc.metadata or {}
    title = (title_hint or meta.get("title") or "").strip() or "Untitled"
    author = (meta.get("author") or "").strip()

    try:
        toc = doc.get_toc(simple=True) or []   # [[level, title, page1based], ]
    except Exception:
        toc = []

    # median body font size -> heading detection
    sizes: list[float] = []
    for pno in range(doc.page_count):
        try:
            d = doc[pno].get_text("dict")
        except Exception:
            continue
        for blk in d.get("blocks", []):
            if blk.get("type") != 0:
                continue
            for line in blk.get("lines", []):
                for sp in line.get("spans", []):
                    if sp.get("text", "").strip():
                        sizes.append(round(sp.get("size", 0), 1))
    body_size = statistics.median(sizes) if sizes else 11.0
    heading_size = body_size * 1.2

    paras: list[dict] = []   # {page, text, kind}
    for pno in range(doc.page_count):
        page = doc[pno]
        H = page.rect.height or 1.0
        try:
            d = page.get_text("dict")
        except Exception:
            continue
        for blk in sorted(d.get("blocks", []),
                          key=lambda b: b.get("bbox", [0, 0])[1]):
            if blk.get("type") != 0:
                continue
            line_texts, span_sizes = [], []
            for line in blk.get("lines", []):
                lt = "".join(sp.get("text", "") for sp in line.get("spans", []))
                if lt.strip():
                    line_texts.append(lt)
                    span_sizes.extend(sp.get("size", 0)
                                      for sp in line.get("spans", []))
            text = _join_lines(line_texts)
            if not text:
                continue

            bb = blk.get("bbox", [0, 0, 0, 0])
            in_margin = (bb[1] < 0.06 * H) or (bb[3] > 0.94 * H)
            words = text.split()
            if in_margin and (len(words) <= 6 or _PAGE_NUM_RE.match(text)):
                continue                                   # running head / page #
            max_sz = max(span_sizes) if span_sizes else body_size

            if _BARE_NUM_RE.match(text) or _CHAP_RE.match(text):
                paras.append({"page": pno, "text": text, "kind": "chap"})
            elif max_sz >= heading_size and len(words) <= 16:
                paras.append({"page": pno, "text": text, "kind": "head"})
            else:
                paras.append({"page": pno, "text": text, "kind": "para"})
    doc.close()

    chapters = _assemble(paras, toc, title)
    if not chapters:
        chapters = [{"id": "ch0", "level": 1, "title": title, "book": title,
                     "blocks": [{"type": "p", "text": "(No extractable text.)"}]}]

    bid = slugify(title)
    return {
        "id": bid, "title": title, "author": author,
        "source_type": source_type, "source_url": source_url,
        "added_at": _now_iso(), "cover_color": cover_color(bid),
        "word_count": _word_count(chapters), "chapters": chapters,
    }


def _chap_title(marker: str) -> str:
    return f"Chapter {marker}" if marker.isdigit() else marker.title()


def _assemble(paras: list[dict], toc: list, book_title: str) -> list[dict]:
    if not paras:
        return []

    bounds = []   # (start_page0, level, title)
    for entry in toc:
        try:
            level, ttl, page1 = int(entry[0]), (entry[1] or "").strip(), entry[2]
        except Exception:
            continue
        if ttl and page1 is not None:
            bounds.append((max(0, int(page1) - 1), min(level, 3), ttl))
    bounds.sort(key=lambda b: b[0])

    if not bounds:                       # no outline -> one range
        bounds = [(0, 1, book_title)]

    chapters: list[dict] = []

    # front matter (before first outline entry)
    front = [p for p in paras if p["page"] < bounds[0][0]]
    if any(p["kind"] != "chap" for p in front):
        chapters.append({
            "id": "ch-front", "level": 1, "title": "Front Matter",
            "book": book_title,
            "blocks": [{"type": "p", "text": p["text"]} for p in front
                       if p["kind"] != "chap"],
        })

    for i, (start0, level, ttl) in enumerate(bounds):
        end0 = bounds[i + 1][0] if i + 1 < len(bounds) else 10 ** 9
        section = [p for p in paras if start0 <= p["page"] < end0]
        # split this section on chapter markers
        cur = {"level": level, "title": ttl, "blocks": [{"type": "h", "text": ttl}]}
        for p in section:
            if p["kind"] == "chap" and any(b["type"] == "p" for b in cur["blocks"]):
                chapters.append(_finalize(cur, book_title, len(chapters)))
                cur = {"level": min(level + 1, 3), "title": _chap_title(p["text"]),
                       "blocks": [{"type": "h", "text": _chap_title(p["text"])}]}
            elif p["kind"] == "chap":
                pass   # leading marker before any prose -> ignore
            elif p["kind"] == "head":
                t = p["text"]
                if t.strip().lower() != cur["title"].strip().lower():
                    cur["blocks"].append({"type": "h", "text": t})
            else:
                if p["text"].strip().lower() != ttl.strip().lower():
                    cur["blocks"].append({"type": "p", "text": p["text"]})
        if any(b["type"] == "p" for b in cur["blocks"]):
            chapters.append(_finalize(cur, book_title, len(chapters)))

    return chapters


def _finalize(cur: dict, book_title: str, idx: int) -> dict:
    return {"id": f"ch{idx}", "level": cur["level"], "title": cur["title"],
            "book": book_title, "blocks": cur["blocks"]}


# ----------------------------------------------------------------- plain txt --

def extract_text(raw: str, *, title: str, source_type: str,
                 source_url: str | None) -> dict:
    paras = [re.sub(r"\s+", " ", p).strip()
             for p in re.split(r"\n\s*\n", raw) if p.strip()]
    blocks = [{"type": "p", "text": p} for p in paras] or \
             [{"type": "p", "text": "(empty)"}]
    chapters = [{"id": "ch0", "level": 1, "title": title, "book": title,
                 "blocks": blocks}]
    bid = slugify(title)
    return {"id": bid, "title": title, "author": "", "source_type": source_type,
            "source_url": source_url, "added_at": _now_iso(),
            "cover_color": cover_color(bid),
            "word_count": _word_count(chapters), "chapters": chapters}


# --------------------------------------------------------------- web article --

def extract_article(html: str, url: str) -> dict:
    import trafilatura
    title, author, body = "Article", "", ""
    extracted = trafilatura.extract(
        html, output_format="json", with_metadata=True,
        include_comments=False, include_tables=True, favor_recall=True)
    if extracted:
        import json as _json
        data = _json.loads(extracted)
        title = (data.get("title") or "Article").strip()
        author = (data.get("author") or "").strip()
        body = data.get("text") or data.get("raw_text") or ""
    if not body:
        body = trafilatura.extract(html) or ""

    blocks = []
    for p in [x.strip() for x in re.split(r"\n+", body) if x.strip()]:
        is_head = len(p.split()) <= 12 and not p.endswith((".", "!", "?", '"', "”", ":"))
        blocks.append({"type": "h" if is_head else "p", "text": p})
    if not blocks:
        blocks = [{"type": "p", "text": "(Could not extract article text.)"}]
    chapters = [{"id": "ch0", "level": 1, "title": title, "book": title,
                 "blocks": blocks}]
    bid = slugify(title)
    return {"id": bid, "title": title, "author": author, "source_type": "article",
            "source_url": url, "added_at": _now_iso(),
            "cover_color": cover_color(bid),
            "word_count": _word_count(chapters), "chapters": chapters}
