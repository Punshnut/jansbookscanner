"""Table of contents: find TOC pages in the OCR result, parse the entries, link them to book pages, write PDF bookmarks.

Works on the hOCR of every page (see `ocr._Hocr`) and the printed page numbers ("labels") of the book:

  1. `detect_pages`    - a page is a TOC page when many lines end in a right-aligned page number whose values rise
                          (dot leaders, indentation and a heading such as "Inhalt"/"Contents" help). A TOC may span up to
                          16 pages, from single-page or double-page scans; pages without heading are accepted when they sit
                          next to a TOC page. Pages can also be forced/excluded by hand (page type "toc").
  2. `parse_entries`   - lines are grouped into entries (a title may wrap over several lines, the number sits on the
                          last one), the hierarchy level comes from indentation and numbering style (IV / 3. / 3.2).
  3. `resolve_targets` - printed page number -> position in the book (via the labels, or an offset from the nearest
                          labelled page), refined by comparing the entry title with the text at the target page.
  4. `apply_to_pdf`    - nested bookmarks (outline) and clickable link rectangles over the entries on the TOC pages.
"""
from __future__ import annotations

import os
import re
from dataclasses import asdict, dataclass, field

from . import sections

MAX_TOC_PAGES = 16
NEAR_HEADING = 4          # pages: a list without a heading belongs to the contents only this close to a page that has one
HEADING_WORDS = {"inhalt", "inhaltsverzeichnis", "inhaltsübersicht", "inhaltsubersicht", "contents", "content", "table of contents",
                 "sommaire", "índice", "indice", "inhoud", "innehåll", "obsah", "spis treści", "tartalom"}
ROMAN = re.compile(r"^(?=[ivxlcdm]+$)m{0,3}(cm|cd|d?c{0,3})(xc|xl|l?x{0,3})(ix|iv|v?i{0,3})$", re.IGNORECASE | re.ASCII)
MARKER = re.compile(r"^(?:\d+\.|\d{1,2}(?:\.\d{1,2}){1,3}\.?|[IVXLivxlrT|]{1,4}\.?)$")          # numbering token at the start of an entry (3. / IV / r. as an old-style 1.)
SECTION = re.compile(rf"^{sections.DOTTED}\.?$")          # a dotted section number: whatever else is missing, an entry begins here
LEADERS = re.compile(r"^[.·•…_\-\u2013\u2014\s]{2,}$")
STOPWORDS = {"der", "die", "das", "und", "ein", "eine", "von", "vom", "zum", "zur", "mit", "für", "im", "in", "den", "dem", "des", "the", "and",
             "of", "a", "an", "to", "for", "bis", "ab", "vs", "vs."}


@dataclass
class Entry:
    title: str
    number: str                         # printed page number as written ("126", "xii")
    level: int = 0
    page_index: int = 0                 # index (in book order) of the TOC page the entry is on
    bbox: tuple = (0, 0, 0, 0)          # hOCR pixels on that page: x0, y0, x1, y1
    target: int | None = None           # index of the target page in book order, None = not found
    confidence: float = 0.0             # 0..1: how sure the target is
    note: str = ""


@dataclass
class TocResult:
    pages: list[int] = field(default_factory=list)       # indices of the TOC pages
    entries: list[Entry] = field(default_factory=list)
    heading: str = ""
    unnumbered: list[int] = field(default_factory=list)  # TOC pages without a page-number column (titles only)

    def to_dict(self) -> dict:
        return {"pages": self.pages, "heading": self.heading, "unnumbered": self.unnumbered, "entries": [asdict(e) for e in self.entries]}


# ---------------------------------------------------------------- rows from hOCR
def rows(h) -> list[dict]:
    """Group the words of a page into text rows by vertical position: {"bbox", "words": [(text,x0,y0,x1,y1)]}, top to bottom.

    Words are clustered by the y-centre instead of using Tesseract's lines, because a right-hand column of page numbers is
    usually recognised as a separate block and would otherwise never share a line with its title."""
    ws = sorted(((t, x0, y0, x1, y1) for t, _c, x0, y0, x1, y1 in h.words if t), key=lambda w: (w[2] + w[4]) / 2)
    if not ws:
        return []
    heights = sorted(w[4] - w[2] for w in ws)
    tol = 0.5 * heights[len(heights) // 2]
    groups: list[list[tuple]] = []
    for w in ws:
        cy = (w[2] + w[4]) / 2
        if groups and abs(cy - sum((g[2] + g[4]) / 2 for g in groups[-1]) / len(groups[-1])) <= tol:
            groups[-1].append(w)
        else:
            groups.append([w])
    out = []
    for g in groups:
        g.sort(key=lambda w: w[1])
        out.append({"bbox": (min(w[1] for w in g), min(w[2] for w in g), max(w[3] for w in g), max(w[4] for w in g)), "words": g})
    return out


def _is_number(t: str) -> bool:
    return bool(re.fullmatch(r"\d{1,4}", t)) or bool(ROMAN.match(t) and len(t) <= 7)


def _num_value(t: str) -> float | None:
    if t.isdigit():
        return float(t)
    if ROMAN.match(t):
        vals = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100, "d": 500, "m": 1000}
        s = [vals[c] for c in t.lower()]
        return float(sum(-v if i + 1 < len(s) and v < s[i + 1] else v for i, v in enumerate(s))) - 10000.0   # front matter sorts before arabic
    return None


def _clean_title(words: list[str]) -> str:
    out = [re.sub(r"[.·•…_]{3,}$", "", w) for w in words if not LEADERS.match(w)]      # dot leaders, also glued to the last word
    out = [w for w in out if w]
    t = " ".join(out)
    t = re.sub(r"\s*[.·•…]{2,}\s*$", "", t)
    t = re.sub(r"^(\d{1,2}(?:\.\d{1,2})+)\.?\s+[|_]\s*(?=\w)|^(\d{1,2}(?:\.\d{1,2})+)\.?\s+_(?=\w)", lambda m: f"{m.group(1) or m.group(2)} ", t)      # a stroke between number and title
    t = re.sub(r"^(\d{1,2}(?:\.\d{1,2})+)\.?_+\s", r"\1 ", t)
    t = re.sub(r"\s+[|;:_]+$", "", t)
    if t[:1] in "‘'“\"" and not re.search(r"[’'”\"]", t[1:]):               # a speck before the title: a quotation has an end
        t = t[1:]
    return re.sub(r"\s+", " ", t).strip(" .·•…_-\u2013\u2014")


# ---------------------------------------------------------------- stage 1: which pages are TOC pages
def _page_profile(h) -> dict:
    """Numeric-column statistics of one page: number of lines ending in an aligned page number, monotonicity, heading."""
    _, _, PW, PH = h.page
    rs = [r for r in rows(h) if PH * 0.04 < r["bbox"][1] < PH * 0.95]
    heading = ""
    for r in rs[:4]:
        txt = " ".join(w[0] for w in r["words"]).strip().lower().strip(":. ")
        if txt in HEADING_WORDS:
            heading = " ".join(w[0] for w in r["words"])
            break
    cands = []
    for r in rs:
        last = r["words"][-1]
        if _is_number(last[0]) and last[1] > PW * 0.45:       # a number alone on a row: its title wrapped onto the row above
            cands.append((r, last))
    short = sum(1 for r in rs if 1 <= len(r["words"]) <= 12 and r["bbox"][2] < PW * 0.9 and not _is_number(r["words"][-1][0]))
    if len(cands) < 2:
        return {"count": 0, "aligned": 0, "mono": 0.0, "rows": len(rs), "heading": heading, "short": short}
    rights = sorted(c[1][3] for c in cands)
    med = rights[len(rights) // 2]
    aligned = [c for c in cands if abs(c[1][3] - med) <= PW * 0.035]
    vals = [_num_value(c[1][0]) for c in aligned]
    vals = [v for v in vals if v is not None]
    mono = (sum(1 for a, b in zip(vals, vals[1:]) if b >= a) / max(1, len(vals) - 1)) if len(vals) > 1 else 0.0
    return {"count": len(cands), "aligned": len(aligned), "mono": mono, "rows": len(rs), "heading": heading, "short": short}


def _running_head(words: list) -> bool:
    """"XII Contents", "Contents 7": the head of a contents page, read as if it were an entry."""
    left = [w[0].lower().strip(":. ") for w in words if not re.fullmatch(r"[ivxl1|\d]{1,6}", w[0].lower())]
    return " ".join(left) in HEADING_WORDS


def _looks_like_toc(p: dict) -> bool:
    if p["aligned"] >= 4 and p["mono"] >= 0.8 and p["aligned"] >= 0.25 * max(1, p["rows"]):
        return True
    if not p["heading"] or p["aligned"] < 2:
        return False
    # under a "Contents" heading a few misread numbers must not hide the list: the number column is read again later
    return p["mono"] >= 0.7 or (p["rows"] >= 4 and p.get("short", 0) + p["aligned"] >= 0.8 * p["rows"])


def _looks_like_plain_toc(p: dict) -> bool:
    """A contents list without page numbers: needs the heading, and a page of short title lines without a number column."""
    return bool(p["heading"]) and p["aligned"] < 2 and p["rows"] >= 5 and p.get("short", 0) >= 0.8 * p["rows"]


def detect_pages(hocrs: list, forced: set[int] | None = None, excluded: set[int] | None = None) -> TocResult:
    """hocrs: one hOCR (or None) per page in book order. Returns the TOC pages (consecutive run(s), at most 16 each)."""
    forced, excluded = forced or set(), excluded or set()
    profiles = [(_page_profile(h) if h is not None else None) for h in hocrs]
    flags = []
    for i, p in enumerate(profiles):
        if i in excluded:
            flags.append(False)
        elif i in forced:
            flags.append(True)
        else:
            flags.append(bool(p) and (_looks_like_toc(p) or _looks_like_plain_toc(p)))
    # bridge a single non-TOC page between two TOC pages (a blank page or an ornament between two TOC spreads)
    for i in range(1, len(flags) - 1):
        if not flags[i] and flags[i - 1] and flags[i + 1] and i not in excluded and profiles[i] is not None and profiles[i]["rows"] <= 6:
            flags[i] = True
    runs, cur = [], []
    for i, f in enumerate(flags):
        if f:
            cur.append(i)
        elif cur:
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    named = [i for run in runs for i in run if (profiles[i] and profiles[i]["heading"]) or i in forced]
    keep: list[int] = []
    for run in runs:
        if named and min(abs(i - n) for i in run for n in named) > NEAR_HEADING:      # where the contents are named, a table of figures far from them is none
            continue
        has_heading = any(profiles[i] and profiles[i]["heading"] for i in run) or any(i in forced for i in run)
        n_entries = sum(profiles[i]["aligned"] for i in run if profiles[i])
        if has_heading or n_entries >= 6:
            keep += run[:MAX_TOC_PAGES]
    heading = next((profiles[i]["heading"] for i in keep if profiles[i] and profiles[i]["heading"]), "")
    plain: list[int] = []
    for i in keep:
        pr = profiles[i]
        if not pr or _looks_like_toc(pr):
            continue
        if _looks_like_plain_toc(pr) or ((i - 1) in plain and pr["aligned"] < 2 and pr["rows"] >= 3 and pr.get("short", 0) >= 0.8 * pr["rows"]):
            plain.append(i)                      # a continuation page of a list without numbers needs no heading
    return TocResult(pages=keep, heading=heading, unnumbered=plain)


# ---------------------------------------------------------------- stage 1b: re-read the page-number column
def normalize_number(text: str) -> str | None:
    """OCR variants of a page number -> canonical text: old-style figures are read as I/l/|, so mixed strings are repaired."""
    t = text.strip().strip(".,;:")
    if re.search(r"\d", t) and re.search(r"[IlL|ıi]", t):
        t = re.sub(r"[IlL|ıi]", "1", t)
    t = t.replace("O", "0").replace("o", "0") if re.fullmatch(r"[0-9Oo]{1,4}", t) and re.search(r"\d", t) else t
    return t if _is_number(t) else None


def _strip_once(image, box: tuple[int, int, int, int], memo=None) -> list[tuple[str, float]]:
    """`_read_strip`, remembered by the pixels of the strip (it is read by Tesseract up to seven times)."""
    if memo is None:
        return _read_strip(image, box)
    from ..core.memo import key
    x0, y0, x1, y1 = box
    crop = image[max(0, y0):y1, max(0, x0):x1]
    return [(n, c) for n, c in memo.get(key("number_strip", 1, repr(_read_strip.__defaults__), crop.shape, crop.tobytes()), lambda: _read_strip(image, box))]


def _read_strip(image, strip_box: tuple[int, int, int, int], variants=((1, 7, True), (1, 8, True), (1, 10, True), (1, 7, False), (1, 8, False), (1, 10, False), (2, 7, True))) -> list[tuple[str, float]]:
    """OCR one tight strip (x0, y0, x1, y1) with several scales/modes; returns [(number, confidence 0..100)] candidates.
    A lone glyph is only read reliably from a tight, binarised crop, hence the variants."""
    import os
    import subprocess
    import tempfile
    import cv2
    from ..core.system import tool

    x0, y0, x1, y1 = strip_box
    crop = image[max(0, y0):y1, max(0, x0):x1]
    out: list[tuple[str, float]] = []
    if crop.size == 0:
        return out
    for fx, psm, binarise in variants:
        c = cv2.resize(crop, None, fx=fx, fy=fx, interpolation=cv2.INTER_CUBIC) if fx != 1 else crop
        b = cv2.threshold(c, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1] if binarise else c
        b = cv2.copyMakeBorder(b, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)
        fd, tmp = tempfile.mkstemp(suffix=".png", prefix="jbs-strip-")
        os.close(fd)
        if not cv2.imwrite(tmp, b):
            continue
        try:
            tsv = subprocess.run([tool("tesseract"), tmp, "stdout", "--psm", str(psm), "--oem", "1", "-c", "tessedit_char_whitelist=0123456789IiVXLl",
                                  "tsv"], capture_output=True, text=True, errors="replace", timeout=60).stdout
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
        words = [ln.split("\t") for ln in tsv.splitlines()[1:]]
        words = [w for w in words if len(w) >= 12 and w[0] == "5" and w[11].strip()]
        if words:
            text = "".join(w[11].strip() for w in sorted(words, key=lambda w: int(w[6])))
            n = normalize_number(text)
            if n:
                conf = min(float(w[10]) for w in words)
                out.append((n, conf))
                if conf >= 85 and len(n) >= 2:
                    break                                       # clearly read: no need for more variants
    return out


def choose_monotonic(candidates: list[list[tuple[str, float]]], skip_cost: float = 0.35) -> list[str | None]:
    """Pick one candidate (or none) per row so that the page numbers never decrease down the page.
    Cost of a candidate = (100 - confidence) / 200 - small bonus for longer numbers; skipping a row costs `skip_cost`."""
    best: dict[float, tuple[float, list[str | None]]] = {-1e9: (0.0, [])}
    for cands in candidates:
        nxt: dict[float, tuple[float, list[str | None]]] = {}

        def put(last: float, cost: float, path: list, nxt=nxt):
            if last not in nxt or cost < nxt[last][0]:
                nxt[last] = (cost, path)
        for last, (cost, path) in best.items():
            put(last, cost + skip_cost, path + [None])
            for text, conf in cands:
                v = _num_value(text.lower())
                if v is not None and v >= last:
                    put(v, cost + (100 - conf) / 200 - 0.04 * len(text), path + [text])
        best = nxt
    return min(best.values(), key=lambda t: t[0])[1] if best else []


def rescan_number_column(h, image, min_conf: int = 40, memo=None) -> int:
    """Re-read the right-hand page-number column of a TOC page row by row.

    Tesseract often skips or mangles the small numbers there (old-style figures, single digits, a column recognised
    as its own block). Every text row is re-read in a tight strip around the column; the candidates are chosen so that
    the numbers rise monotonically down the page. The result replaces the numbers in `h.words`, so it also ends up in the
    PDF text layer. Returns the number of numbers that were added or changed."""
    import cv2

    _, _, PW, PH = h.page
    img = cv2.imread(str(image), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return 0
    rs = rows(h)
    rights = sorted(r["words"][-1][3] for r in rs if _is_number(r["words"][-1][0]) and r["words"][-1][1] > PW * 0.6)
    ref = rights[len(rights) // 2] if rights else int(PW * 0.84)
    lo, hi = max(int(PW * 0.6), ref - int(PW * 0.07)), min(PW, ref + int(PW * 0.025))
    todo = []
    heights = sorted(r["bbox"][3] - r["bbox"][1] for r in rs) or [20]
    lh = heights[len(heights) // 2]
    for ri, r in enumerate(rs):
        x0, y0, x1, y1 = r["bbox"]
        if " ".join(w[0] for w in r["words"]).strip().lower().strip(":. ") in HEADING_WORDS:
            continue                                            # the heading is not an entry
        nxt = rs[ri + 1] if ri + 1 < len(rs) else None
        if nxt is not None and nxt["bbox"][1] - y1 < 1.6 * lh and re.match(r"^[(\[a-zäöüß,\u2013\u2014-]", nxt["words"][0][0]) \
                and not any(_is_number(w[0]) and w[3] >= lo for w in r["words"]):
            continue                                            # wrapped title: its number sits on the continuation row below
        title_words = [w for w in r["words"] if w[3] < lo]
        if y0 < PH * 0.06 or y1 > PH * 0.94 or (not title_words and not any(_is_number(w[0]) for w in r["words"])):
            continue
        if title_words and max(w[3] for w in title_words) > lo:
            continue
        existing = [(w[0], float(w[1]), w) for w in r["words"] if w[3] >= lo and w[1] >= lo - 20]
        pad = max(3, (y1 - y0) // 4)
        todo.append((r, existing, (lo, y0 - pad, hi, y1 + pad)))
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max(1, min(8, os.cpu_count() or 1, len(todo) or 1))) as ex:         # every strip is read by Tesseract in a process of its own: side by side
        strips = list(ex.map(lambda t: _strip_once(img, t[2], memo), todo))
    ready = []
    for (r, existing, _box), read in zip(todo, strips):
        cands = [(n, c) for n, c in (((normalize_number(t) or ""), cf) for t, cf, _w in existing) if n]
        cands += [(n, c) for n, c in read]
        # old-style figures: a leading 1 (ı) is often dropped ("15" read as "5"): offer the repaired reading as a weaker candidate
        cands += [("1" + n, 55.0) for n, _c in list(cands) if len(n) == 1 and n.isdigit()]
        cands = [(n, max(c, 30.0)) for n, c in cands]       # confidence 0.0 means "unknown" for single glyphs, not "wrong"
        ready.append((r, existing, cands))
    chosen = choose_monotonic([c for _r, _e, c in ready])
    changed = 0
    for (r, existing, _c), pick in zip(ready, chosen):
        keep_old = [w for _t, _cf, w in existing if pick is not None and normalize_number(w[0]) == pick]
        for _t, _cf, w in existing:                                   # drop old words of the column that were not chosen
            if w not in keep_old:
                h.words[:] = [x for x in h.words if not (x[0] == w[0] and x[2:] == w[1:])]
        if pick is not None and not keep_old:
            y0, y1 = r["bbox"][1], r["bbox"][3]
            h.words.append((pick, 80, ref - 12 * len(pick), y0, ref, y1))
            changed += 1
    return changed


# ---------------------------------------------------------------- stage 2: parse entries
def _marker_level(title: str) -> int | None:
    """Hierarchy hint from the numbering style: IV / PART -> 0, 3. -> 1, 3.2 -> 2."""
    m = re.match(r"^(?:([IVXL]{1,5})(\.?)|Teil|Part|Kapitel|Chapter|Buch|Book)\s+(\S.*)$", title)
    if m and not re.match(r"^\d", title):
        if m.group(2) and not m.group(3).isupper():          # "I. Funkenflug" is an old-style "1.", "I. EINLEITUNG" a roman heading
            pass
        else:
            return 0
    m = re.match(r"^(\d+(?:\.\d+)*)\.?\s", title)
    if m:
        return min(2, 1 + m.group(1).count("."))
    return None


def _repair_numbering(title: str, level: int) -> str:
    """Typical OCR confusions of numbering tokens: II -> IT/Il, an old-style 1. -> r./I./l. in sub-entries."""
    m = re.match(r"^([IlTi1|]{2,3})\s+(?=[A-ZÄÖÜ]{2})", title)
    if m and set(m.group(1)) <= set("IlTi1|"):
        return "I" * len(m.group(1)) + title[m.end(1):]
    m = re.match(r"^[rIl|]\.\s+(?=[A-ZÄÖÜ])", title)
    if m and level > 0:
        return "1." + title[m.end() - 1:]
    return title


def _plain_entries(h, pi: int, entries: list[Entry], firsts: list) -> None:
    """Entries of a contents page without numbers: one row is one entry, a row that runs to the right margin and goes on
    in lower case (or after a hyphen) is a wrapped title."""
    _, _, PW, PH = h.page
    rs = [r for r in rows(h) if PH * 0.045 < r["bbox"][1] < PH * 0.94]
    if not rs:
        return
    max_x1 = max(r["bbox"][2] for r in rs)
    lh = sorted(r["bbox"][3] - r["bbox"][1] for r in rs)[len(rs) // 2]
    cur: list[dict] = []

    def flush():
        if not cur:
            return
        title = _clean_title([w[0] for ln in cur for w in ln["words"]])
        if title:
            entries.append(Entry(title=title, number="", page_index=pi,
                                 bbox=(min(ln["bbox"][0] for ln in cur), min(ln["bbox"][1] for ln in cur),
                                       max(ln["bbox"][2] for ln in cur), max(ln["bbox"][3] for ln in cur))))
            firsts.append((len(entries) - 1, cur[0]["bbox"][0] / PW))
        cur.clear()

    for r in rs:
        txt = " ".join(w[0] for w in r["words"]).strip().lower().strip(":. ")
        if txt in HEADING_WORDS:
            continue
        if len(r["words"]) == 1 and r["bbox"][1] > PH * 0.88 and _is_number(r["words"][0][0]):
            continue                                            # the folio of the contents page
        if cur:
            prev = cur[-1]
            gap = r["bbox"][1] - prev["bbox"][3]
            ran_on = prev["bbox"][2] >= 0.85 * max_x1 or prev["words"][-1][0].endswith("-")
            lower = r["words"][0][0][:1].islower()
            if gap <= 1.6 * lh and ran_on and (lower or prev["words"][-1][0].endswith("-")):
                cur.append(r)
                continue
            flush()
        cur.append(r)
    flush()


def parse_entries(hocrs: list, toc: TocResult) -> list[Entry]:
    """Turn the OCR rows of the contents pages into structured entries.

    A right-aligned number closes an entry, earlier rows without one are its wrapped title. Levels come from
    indentation clusters (measured per page side, since margins mirror) refined by numbering markers.
    """
    entries: list[Entry] = []
    firsts: list[tuple[int, float]] = []              # (entry index, x0 / page width) for the indentation clustering
    for pi in toc.pages:
        h = hocrs[pi]
        if h is None:
            continue
        if pi in toc.unnumbered:
            _plain_entries(h, pi, entries, firsts)
            continue
        _, _, PW, PH = h.page
        rs = [r for r in rows(h) if PH * 0.045 < r["bbox"][1] < PH * 0.94]
        heights = sorted(r["bbox"][3] - r["bbox"][1] for r in rs) or [20]
        lh = heights[len(heights) // 2]
        right_ref = sorted(r["words"][-1][3] for r in rs if _is_number(r["words"][-1][0]) and r["words"][-1][1] > PW * 0.45)
        right_ref = right_ref[len(right_ref) // 2] if right_ref else PW * 0.9
        pending: list[dict] = []

        def lost_number():
            """The lines above belong to an entry whose page number was not read: still an entry, found by its title later."""
            title = _clean_title([w[0] for ln in pending for w in ln["words"]])
            if len(_words(title)) >= 1:
                entries.append(Entry(title=title, number="", page_index=pi, bbox=(min(ln["bbox"][0] for ln in pending),
                               pending[0]["bbox"][1], max(ln["bbox"][2] for ln in pending), pending[-1]["bbox"][3])))
                firsts.append((len(entries) - 1, pending[0]["bbox"][0] / PW))
        section = lambda: pending and SECTION.match(pending[0]["words"][0][0])      # noqa: B023, E731
        for r in rs:
            if _running_head(r["words"]):
                continue
            last = r["words"][-1]
            is_num_line = _is_number(last[0]) and last[1] > PW * 0.45 and abs(last[3] - right_ref) <= PW * 0.05
            if is_num_line and len(last[0]) == 1 and last[0].isalpha() and any(e.number.isdigit() for e in entries):
                r = {**r, "words": r["words"][:-1]}              # front matter comes first: a lone "i" behind arabic numbers is a scrap of the leader or of a number
                is_num_line = False
                if not r["words"]:
                    continue
            if len(r["words"]) == 1 and is_num_line and r["bbox"][1] > PH * 0.88 and not pending:
                continue                                        # a lone number at the bottom is the folio, not an entry
            if pending and r["bbox"][1] - pending[-1]["bbox"][3] > 2.4 * lh:
                if section():
                    lost_number()
                pending = []                                    # too far apart: the lines above had no number (section heading)
            if pending and MARKER.match(r["words"][0][0]) and MARKER.match(pending[0]["words"][0][0]):
                lost_number()
                pending = []
            if is_num_line:
                body = [w for w in r["words"][:-1]]
                lines = pending + ([{"bbox": r["bbox"], "words": body}] if body else [])
                title = _clean_title([w[0] for ln in lines for w in ln["words"]])
                if title:
                    x0 = min(ln["bbox"][0] for ln in lines)
                    y0 = min(ln["bbox"][1] for ln in lines)
                    y1 = max(ln["bbox"][3] for ln in lines)
                    x1 = r["bbox"][2]
                    first_x0 = lines[0]["bbox"][0]
                    entries.append(Entry(title=title, number=last[0], page_index=pi, bbox=(x0, y0, x1, y1)))
                    firsts.append((len(entries) - 1, first_x0 / PW))
                pending = []
            else:
                pending.append({"bbox": r["bbox"], "words": r["words"]})
        if section():
            lost_number()
    # indentation levels: cluster the normalised x0 of the first line of every entry
    # recto/verso pages have mirrored margins: measure the indentation relative to the leftmost entry of pages on the same side
    base: dict[int, float] = {}
    for ei, x in firsts:
        par = entries[ei].page_index % 2
        base[par] = min(base.get(par, 1.0), x)
    firsts = [(ei, x - base[entries[ei].page_index % 2]) for ei, x in firsts]
    xs = sorted({round(x, 3) for _, x in firsts})
    clusters: list[list[float]] = []
    for x in xs:
        if clusters and x - clusters[-1][-1] <= 0.03:
            clusters[-1].append(x)
        else:
            clusters.append([x])
    centers = [sum(c) / len(c) for c in clusters]
    for ei, x in firsts:
        lvl = min(range(len(centers)), key=lambda k: abs(centers[k] - x)) if centers else 0
        mk = _marker_level(entries[ei].title)
        if mk is not None:
            has_roman = any(_marker_level(e.title) == 0 for e in entries)
            lvl = mk if (has_roman or mk == 0) else min(lvl, 1) if lvl else 0
        title = entries[ei].title
        if mk is None and title.isupper() and len(title) > 3:
            lvl = 0                                  # EPILOG, ANHANG: a heading in capitals is a top-level entry
        entries[ei].level = min(lvl, 3)
    for e in entries:
        e.title = _repair_numbering(e.title, e.level)
    entries = mend_sections(in_reading_order(drop_misread_numbers(entries)))
    # the levels must start at 0 for the first entry of the list
    if entries and min(e.level for e in entries) > 0:
        base = min(e.level for e in entries)
        for e in entries:
            e.level -= base
    return entries


def mend_sections(entries: list[Entry]) -> list[Entry]:
    """A list with numbered sections: entries into which several lines ran are taken apart, and misread section numbers follow one another again (sections.py)."""
    if not sections.numbered([e.title for e in entries]):
        return entries
    out: list[Entry] = []
    for e in entries:
        m = sections.LEAD.match(out[-1].title) if out else None
        parts = sections.split(e.title, sections.value(m["num"]) if m else None)
        if e.number.isdigit():                                        # the page number read twice, once as part of the title
            parts[-1] = re.sub(rf"(?<=\D)\s+{e.number}$", "", parts[-1])
        high = (e.bbox[3] - e.bbox[1]) / len(parts)
        for k, title in enumerate(parts):                             # only the last line has kept its page number; the others are found by their titles
            box = e.bbox if len(parts) == 1 else (e.bbox[0], int(e.bbox[1] + k * high), e.bbox[2], int(e.bbox[1] + (k + 1) * high))
            out.append(Entry(title=title, number=e.number if k == len(parts) - 1 else "", level=e.level, page_index=e.page_index, bbox=box))
    for e, title in zip(out, sections.mend([e.title for e in out])):
        e.title = title
    return out


def drop_misread_numbers(entries: list) -> list:
    """One single letter "i", "l" or "v" among arabic page numbers is a misread digit ("9" read as "i"), not front matter:
    without its number the entry is found by its title instead. The same goes for a number that breaks the rising order of all the others (74, 1, 77)."""
    single = [e for e in entries if len(e.number) == 1 and not e.number.isdigit()]
    if len(single) == 1 and sum(e.number.isdigit() for e in entries) >= 4:
        single[0].number = ""
    arabic = [e for e in entries if e.number.isdigit()]
    best: list[list[int]] = []                                    # the longest rising row of numbers, and what is not in it
    for i, e in enumerate(arabic):
        row = max((b for b in best if int(arabic[b[-1]].number) <= int(e.number)), key=len, default=[])
        best.append([*row, i])
    rising = set(max(best, key=len, default=[]))
    if len(arabic) >= 8 and len(rising) >= 0.85 * len(arabic):
        for i, e in enumerate(arabic):
            if i not in rising:
                e.number = ""
    return entries


def in_reading_order(entries: list) -> list:
    """The pages of a contents list in the order of the page numbers they list, whatever order they lie in (a list over two
    double pages, a page captured again later). Within one page nothing moves. Takes Entry objects or their dicts."""
    def get(e, key):
        return e[key] if isinstance(e, dict) else getattr(e, key)
    groups: dict[int, list] = {}
    for e in entries:
        groups.setdefault(get(e, "page_index"), []).append(e)
    if len(groups) < 2:
        return list(entries)
    typical = {}
    for page, group in groups.items():
        values = sorted(float(get(e, "number")) for e in group if str(get(e, "number")).isdigit())
        if not values:
            return list(entries)                     # a page without numbers says nothing: keep the order of the book
        typical[page] = values[len(values) // 2]
    return [e for page in sorted(groups, key=typical.get) for e in groups[page]]


# ---------------------------------------------------------------- stage 3: printed page number -> book position
def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[A-Za-zÄÖÜäöüß]{4,}", text.lower()) if w not in STOPWORDS}


def _page_text(h, top_fraction: float = 0.45) -> str:
    """Text of the upper part of a page (headings, running heads) - where a chapter title is expected."""
    _, _, PW, PH = h.page
    return " ".join(t for t, _c, _x0, y0, _x1, _y1 in h.words if y0 < PH * top_fraction)


def _title_score(entry_title: str, h) -> float:
    tw = _words(entry_title)
    return len(tw & _words(_page_text(h))) / len(tw) if tw and h is not None else 0.0


def _section_line(e: Entry, h, below_head: bool = False) -> str:
    """The line of a page that opens with the section number of the entry (its heading there); "" if there is none. `below_head`: not in the head of the page,
    where the number of a section stands on every page it covers."""
    m = sections.LEAD.match(e.title)
    if not m or "." not in m["num"].rstrip(".") or h is None:
        return ""
    num = m["num"].rstrip(".")
    for ln in h.lines:
        ws = [w for w in ln["words"] if w]
        if below_head and ln["bbox"][3] < 0.1 * h.page[3]:
            continue
        if len(ws) > 2 and len(ws[0]) <= 3 and ws[0].rstrip(".") != num and ws[1].rstrip(".") == num:      # an ornament or a thumb mark before the number
            ws = ws[1:]
        if 2 <= len(ws) <= 16 and ws[0].rstrip(".") == num and re.match(r"[^\W\d_a-zß]", ws[1]):
            return " ".join(ws)
    return ""


def _litter(tokens: list[str]) -> bool:
    """What a row of dots and an ornament leave behind the title: scraps of up to three letters, or one endless word."""
    return bool(tokens) and all(len(re.sub(r"\W", "", t)) <= 3 or len(t) >= 25 for t in tokens)


def _without_litter(e: Entry, h) -> str:
    """The heading of the target page where the title of the contents list is that heading with litter behind it, or mostly litter; "" where it is not."""
    line = _section_line(e, h)
    if not line:
        return ""
    line = re.sub(r"(?<=\D)\s+\d{1,3}$", "", line)
    a, b = e.title.split(), line.split()
    if len(a) > len(b) and [x.casefold() for x in a[1:len(b)]] == [x.casefold() for x in b[1:]] and _litter(a[len(b):]):
        after = next((n["words"] for ln, n in zip(h.lines, h.lines[1:]) if ln["words"][:1] == b[:1] and " ".join(ln["words"]).startswith(line)), [])
        return "" if [x.casefold() for x in after[:1]] == [a[len(b)].casefold()] else line      # (the heading itself goes on in the next line)
    noise = sum(len(re.sub(r"\W", "", t)) <= 3 or bool(re.search(r"\w[.:]{2,}", t)) for t in a[1:])
    return line if len(a) >= 5 and noise / (len(a) - 1) >= 0.7 else ""


def refine_titles(entries: list[Entry], hocrs: list) -> int:
    """Where an entry points, the page itself shows the heading in a better reading than the small print of the contents page.
    The line among the first lines of the target page that resembles the entry most (and begins with the same section number, if it has one)
    becomes the title; an entry whose title is a long run of noise and matches nothing is cleared (the caller drops it). Returns the number changed."""
    import difflib
    import unicodedata
    changed, before = 0, None
    counted = sections.numbered([e.title for e in entries])
    for e in entries:
        m = sections.LEAD.match(e.title)
        now = sections.value(m["num"]) if m else None
        follows, before = bool(counted and before and now and now in sections.after(before)), now or before
        h = hocrs[e.target] if e.target is not None and 0 <= e.target < len(hocrs) else None
        clean = _without_litter(e, h)
        if clean and clean != e.title:
            e.title, changed = clean, changed + 1
            continue
        lines = [" ".join(ln["words"]) for ln in (h.lines[:14] if h is not None else [])]
        num = re.match(r"\s*(\d+(?:\.\d+)*|[A-Z](?:\.\d+)*)\b", e.title)
        best, ratio = "", 0.0
        for ln in lines:
            if num and not ln.lstrip().startswith(num.group(1)):
                continue
            r = difflib.SequenceMatcher(None, e.title.casefold(), ln.casefold()).ratio()
            if r > ratio:
                best, ratio = ln.strip(), r
        best = re.sub(r"\s+\d{1,3}$", "", best)                      # the folio at the end of a running head line is no part of the title
        plain = lambda x: "".join(c for c in unicodedata.normalize("NFD", x.casefold()) if not unicodedata.combining(c))  # noqa: E731
        first = lambda x: x.split()[0] if x.split() else ""  # noqa: E731
        # only a misread section number (A.] for A.1, "Ath ej" for 11.12) is mended: a title that is right but written differently stays as the book prints it
        if (best and not follows and ratio >= 0.55 and first(best) != first(e.title) and re.fullmatch(r"\d+(?:\.\d+)+|[A-Z]\.\d+(?:\.\d+)*", first(best))
                and plain(best) != plain(e.title) and len(best) >= 0.7 * len(e.title)):
            e.title, changed = best, changed + 1
        elif len(e.title) > 110 and ratio < 0.4:
            words = {plain(w) for w in re.findall(r"[^\W\d_]{4,}", e.title)}
            there = {plain(w) for w in re.findall(r"[^\W\d_]{4,}", " ".join(lines))}
            if len(words & there) < max(3, 0.3 * len(words)):         # (a title with its subtitle over four lines is long too: its words stand at the head of the chapter)
                e.title = ""
    return changed


def resolve_targets(entries: list[Entry], labels: list[str | None], hocrs: list, toc_pages: set[int]) -> None:
    """Fill entry.target/confidence. labels: printed page number per book position (None = unknown).

    Order of preference: printed page label -> title found on exactly one page (works when chapter openers carry no
    folio) -> offset from the nearest known page. The title is also used to correct a target that is off by up to two pages."""
    by_label: dict[str, int] = {}
    for i, lab in enumerate(labels):
        if lab and i not in toc_pages:
            by_label.setdefault(str(lab).lower(), i)
    anchors = sorted((int(l), i) for l, i in by_label.items() if l.isdigit())          # (printed number, book index)
    n_pages = len(labels)
    candidates = [i for i in range(n_pages) if i not in toc_pages and i < len(hocrs) and hocrs[i] is not None]

    def by_title(e: Entry) -> int | None:
        """The single page whose upper part contains (nearly) all significant words of the title."""
        if not _words(e.title):
            return None
        scored = sorted(((_title_score(e.title, hocrs[i]), i) for i in candidates), reverse=True)
        if scored and scored[0][0] >= 0.99 and (len(scored) == 1 or scored[1][0] < 0.5):
            return scored[0][1]
        return None

    pending: list[Entry] = []
    for e in entries:
        idx = by_label.get(e.number.lower())
        if idx is not None:
            e.target, e.confidence, e.note = idx, 0.9, "label"
        else:
            pending.append(e)
    for e in list(pending):                                   # title search, only for entries whose number is not a known label
        idx = by_title(e)
        if idx is not None and e.number.isdigit():
            e.target, e.confidence, e.note = idx, 0.6, "found by title"
            anchors.append((int(e.number), idx))
            pending.remove(e)
    anchors.sort()
    for e in pending:
        idx = None
        if e.number.isdigit() and anchors:
            n = int(e.number)
            lab, anchor = min(anchors, key=lambda t: abs(t[0] - n))      # the nearest known page gives an offset
            guess = anchor + (n - lab)
            if abs(n - lab) <= 80 and 0 <= guess < n_pages and guess not in toc_pages:
                idx = guess
                e.target, e.confidence, e.note = guess, 0.5, f"offset from page {lab}"
        if idx is None:
            e.target, e.confidence, e.note = None, 0.0, "page not in the book (yet)"
    # refine: a title that matches clearly better on a neighbouring page (+-2) corrects folio errors and blank pages
    for e in entries:
        if e.target is None or e.note == "found by title":
            continue
        here = hocrs[e.target] if 0 <= e.target < len(hocrs) else None
        if _section_line(e, here):                            # the heading itself stands there, wherever on the page
            e.confidence = 1.0
            continue
        base = _title_score(e.title, here)
        whole = _words(" ".join(w[0] for w in here.words)) if here is not None else set()
        if _words(e.title) and _words(e.title) <= whole:      # in the lower half of the page: a mention on the next one is no reason to go there
            continue
        opens = [j for j in (e.target + d for d in (1, -1, 2, -2)) if 0 <= j < min(n_pages, len(hocrs)) and j not in toc_pages and _section_line(e, hocrs[j], below_head=True)]
        if len(opens) == 1:
            e.target, e.note, e.confidence = opens[0], f"{e.note}, corrected by the section number", 0.8
            continue
        best, best_s = e.target, base
        for d in (1, -1, 2, -2):
            j = e.target + d
            if 0 <= j < n_pages and j not in toc_pages and j < len(hocrs) and _title_score(e.title, hocrs[j]) > best_s + 0.34:
                best, best_s = j, _title_score(e.title, hocrs[j])
        if best != e.target:
            e.target, e.note, e.confidence = best, f"{e.note}, corrected by title match ({best_s:.0%})", 0.6
        elif base >= 0.34:
            e.confidence = min(1.0, e.confidence + 0.1)
    _resolve_plain(entries, hocrs, toc_pages)
    if any(e.number for e in entries):                        # a number that was not read: the page itself has it
        for e in entries:
            if not e.number and e.target is not None and labels[e.target]:
                e.number = str(labels[e.target])


def _page_words(h) -> set[str]:
    return _words(_page_text(h)) if h is not None else set()


def _fuzzy_score(words: set[str], page_words: set[str]) -> float:
    """Share of the title words found on the page, allowing small OCR slips (one or two letters)."""
    import difflib
    if not words:
        return 0.0
    hit = 0
    for w in words:
        if w in page_words or any(abs(len(w) - len(x)) <= 2 and difflib.SequenceMatcher(None, w, x).ratio() >= 0.85 for x in page_words):
            hit += 1
    return hit / len(words)


def _resolve_plain(entries: list[Entry], hocrs: list, toc_pages: set[int]) -> None:
    """Entries of a contents list without page numbers: in book order, each title is looked for on the pages after the
    previous entry's page (its first appearance is the chapter opener; later pages only repeat it in the running head)."""
    plain = [e for e in entries if not e.number]
    if not plain:
        return
    cache: dict[int, set[str]] = {}
    pos = max([i for i in toc_pages], default=-1)             # the chapters come after the contents pages
    for k, e in enumerate(entries):
        if e.number:                                          # a numbered neighbour says where to go on looking
            pos = max(pos, (e.target - 1) if e.target is not None else pos)
            continue
        words = _words(e.title)
        e.target, e.confidence = None, 0.0
        if not words:
            e.note = "title too short to search for"
            continue
        behind = next((x.target for x in entries[k + 1:] if x.number and x.target is not None and x.target > pos), None)
        reach = range(pos + 1, len(hocrs) if behind is None else behind + 1)      # not beyond the next entry that has its number
        exact = next((i for i in reach if i not in toc_pages and hocrs[i] is not None and _section_line(e, hocrs[i], below_head=True)), None)
        if exact is None and behind is not None:
            exact = next((i for i in reach if i not in toc_pages and hocrs[i] is not None and words <= _words(" ".join(w[0] for w in hocrs[i].words))), None)
        if exact is not None:
            e.target, e.confidence, e.note, pos = exact, 0.8, "found by its heading", exact - 1
            continue
        for i in reach:
            if i in toc_pages or hocrs[i] is None:
                continue
            if i not in cache:
                cache[i] = _page_words(hocrs[i])
            if _fuzzy_score(words, cache[i]) >= 0.8:
                e.target, e.confidence, e.note = i, 0.6, "found by title (the list has no page numbers)"
                pos = i - 1                                   # the next title may stand on the same page (chapter opener with its first section)
                break
        else:
            e.note = "title not found after the previous entry"


def refresh(cached: dict, hocrs: list, labels: list[str | None]) -> dict:
    """A list stored by an earlier export, brought up to the book as it is now: pages may have been moved or added since,
    which makes the stored positions point elsewhere. The entries themselves (read with a closer look than here) stay."""
    fresh = detect_pages(hocrs)
    if not cached.get("entries") or not fresh.pages:
        return dict(cached, entries=in_reading_order(cached.get("entries", [])))
    words = {i: _words(" ".join(w[0] for w in hocrs[i].words)) for i in fresh.pages}
    stored: dict[int, list] = {}
    for e in cached["entries"]:
        stored.setdefault(e["page_index"], []).append(e)
    def still_there(group: list) -> bool:
        """Is the page this list was read from still a page of the contents? An index that was once taken for one is not."""
        own = _words(" ".join(e["title"] for e in group))
        return not own or max(len(words[i] & own) for i in fresh.pages) >= 0.4 * len(own)
    stored = {old: group for old, group in stored.items() if still_there(group)}
    if not stored:
        return dict(cached, pages=fresh.pages, entries=[])
    moved = {old: max(words, key=lambda i: len(words[i] & _words(" ".join(e["title"] for e in group)))) for old, group in stored.items()}
    keys = ("title", "number", "level", "bbox")
    entries = [Entry(**{k: e[k] for k in keys}, page_index=moved[e["page_index"]]) for e in in_reading_order(cached["entries"]) if e["page_index"] in moved]
    resolve_targets(drop_misread_numbers(entries), labels, hocrs, set(fresh.pages))
    return dict(cached, pages=fresh.pages, entries=[asdict(e) for e in entries])


# ---------------------------------------------------------------- everything in one call
def build(hocrs: list, labels: list[str | None], forced: set[int] | None = None, excluded: set[int] | None = None) -> TocResult:
    toc = detect_pages(hocrs, forced, excluded)
    if toc.pages:
        toc.entries = parse_entries(hocrs, toc)
        resolve_targets(toc.entries, labels, hocrs, set(toc.pages))
    return toc


# ---------------------------------------------------------------- stage 4: PDF
def apply_to_pdf(pdf, toc: TocResult, rect_for, title: str = "Contents", bookmarks: bool = True) -> tuple[int, int]:
    """Add nested bookmarks and link annotations to an open pikepdf document.

    rect_for(page_index, bbox) -> (llx, lly, urx, ury) in PDF points for a hOCR box on that page.
    Returns (bookmarks, links)."""
    import pikepdf
    from pikepdf import Array, Dictionary, Name

    linked = [e for e in toc.entries if e.target is not None and 0 <= e.target < len(pdf.pages)]
    links = 0
    for e in linked:
        if e.bbox[2] <= e.bbox[0]:                  # a line added by hand stands nowhere on the contents page: bookmark only
            continue
        page = pdf.pages[e.page_index]
        rect = rect_for(e.page_index, e.bbox)
        annot = pdf.make_indirect(Dictionary(Type=Name.Annot, Subtype=Name.Link, Rect=Array(rect), Border=Array([0, 0, 0]), F=4,
                                             A=Dictionary(S=Name.GoTo, D=Array([pdf.pages[e.target].obj, Name.Fit]))))
        if "/Annots" not in page.obj:
            page.obj.Annots = pdf.make_indirect(Array())
        page.obj.Annots.append(annot)
        links += 1
    count = 0
    if linked and bookmarks:
        with pdf.open_outline() as ol:
            root = pikepdf.OutlineItem(title, toc.pages[0]) if toc.pages else None
            if root is not None:
                ol.root.append(root)
                count += 1
            stack: list[tuple[int, pikepdf.OutlineItem]] = []
            for e in linked:
                item = pikepdf.OutlineItem(e.title[:120], e.target)
                while stack and stack[-1][0] >= e.level:
                    stack.pop()
                (stack[-1][1].children if stack else ol.root).append(item)
                stack.append((e.level, item))
                count += 1
    return count, links


def gaps(entries: list[Entry]) -> list[tuple[str, str]]:
    """Places where the numbered contents skip whole chapters ("3.10 ..." followed by "8.2 ..."): a contents page is likely missing.

    Only entries that start with a dotted section number and a word count. A jump counts when its neighbours agree (a number
    misread by the text recognition, 7 as 1, stands between higher ones and is no gap).
    """
    rows = []
    for e in entries:
        m = re.match(r"\s*(\d{1,2})\.\d+(?:\.\d+)*\.?\s+[^\W\d_]", e.title or "")
        if m:
            rows.append((int(m.group(1)), e.title.strip()))
    out = []
    for i in range(1, len(rows)):
        if rows[i][0] - rows[i - 1][0] < 2:
            continue
        if (i >= 2 and rows[i - 2][0] > rows[i - 1][0]) or (i + 1 < len(rows) and rows[i + 1][0] < rows[i][0]):
            continue
        out.append((rows[i - 1][1], rows[i][1]))
    return out


def summary(toc: TocResult) -> str:
    if not toc.pages:
        return "no table of contents found"
    ok = sum(e.target is not None for e in toc.entries)
    return f"table of contents on {len(toc.pages)} page(s): {len(toc.entries)} entries, {ok} linked, {len(toc.entries) - ok} without target page"


def markdown(toc: TocResult, labels: list[str | None]) -> str:
    """The table of contents as nested markdown list with printed page numbers and (where resolved) the book position."""
    out = ["# " + (toc.heading or "Contents"), ""]
    for e in toc.entries:
        pos = f" -> position {e.target + 1}" if e.target is not None else " (page not in the book)"
        out.append(f"{'  ' * e.level}- {e.title}{' ... ' + e.number if e.number else ''}{pos}")
    return "\n".join(out) + "\n"
