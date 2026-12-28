"""The small mark at the foot of a page: a voluntary recommendation, never a condition.

Setting `watermark`: "standard" (as delivered), "every" or "off". Standard decides by itself (`is_book`): a book gets it on two pages, the one
that names author and year and the last one; documents, private things and short pieces get none, and so does everything in doubt. Those two
pages carry the sign, "jbs" with a tiny "jansbookscanner" below; with "every" the other pages carry the word alone. The export views always show the choice, and one click counts for all books from then on.

The mark is drawn onto the finished PDF as outlines (no font, no words added to the text layer, "decoration" for screen readers); the page
pictures and the cached PDF blocks know nothing of it, so switching it costs nothing. It only goes where the paper is empty: a page
without a free place gets none. Covers, spine, flaps and fold-outs, the master copy and split documents (letters, receipts) never carry it.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import pikepdf
from pikepdf import Name

WEB = Path(__file__).resolve().parent.parent / "web"
IMPRINT = re.compile(r"\bISBN\b|©|\bcopyright\b", re.I)
GRAY = 0.66
LOOK = 3                 # goes up when the drawing changes: a reflowed PDF kept from an earlier export is then made again
MM = 72 / 25.4
MANY = 80                # from this many pages on a bound work is a book without further proof
FEW = 24                 # below that nothing is marked, whatever it is
OUTER = ("cover", "back", "spine", "flap", "foldout")
SPOTS = [(x, y) for y in ("foot", "head") for x in ("middle", "right", "left")]


@lru_cache(maxsize=2)
def _outline(name: str) -> tuple[bytes, float, float, float, float]:
    """A word mark ("wordmark-jbs", "wordmark") as PDF path commands (y down, as in the SVG) and its box x, y, width, height."""
    svg = (WEB / f"{name}.svg").read_text(encoding="utf-8")
    box = [float(v) for v in re.search(r'viewBox="([^"]+)"', svg)[1].split()]
    out, x, y = [], 0.0, 0.0
    for cmd, args in re.findall(r"([MLHVQCZ])([^MLHVQCZ]*)", re.search(r'<path[^>]* d="([^"]+)"', svg)[1]):
        n = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", args)]
        if cmd == "Z":
            out.append("h")
            continue
        for k in range(0, len(n), {"M": 2, "L": 2, "H": 1, "V": 1, "Q": 4, "C": 6}[cmd]):
            if cmd == "Q":                                               # PDF has no quadratic curves
                cx, cy, ex, ey = n[k:k + 4]
                out.append(f"{x + 2 / 3 * (cx - x):.1f} {y + 2 / 3 * (cy - y):.1f} {ex + 2 / 3 * (cx - ex):.1f} {ey + 2 / 3 * (cy - ey):.1f} {ex:g} {ey:g} c")
                x, y = ex, ey
            elif cmd == "C":
                out.append(" ".join(f"{v:g}" for v in n[k:k + 6]) + " c")
                x, y = n[k + 4:k + 6]
            else:
                x, y = (n[k], y) if cmd == "H" else (x, n[k]) if cmd == "V" else n[k:k + 2]
                out.append(f"{x:g} {y:g} {'m' if cmd == 'M' and k == 0 else 'l'}")
    return ("\n".join(out) + "\nf").encode(), *box


def _parts(kind: str, w: float, room: float = 0) -> list[tuple[str, float, float, float, float]]:
    """What the mark consists of on a page of width w, in points from its own top left corner: (outline, x, y, width, height).
    "sign": jbs with the tiny name centred below; "word": the name alone. `room`: the height there is (0 = enough); a mark that is higher is made smaller."""
    def height(name, width):
        _, _, _, bw, bh = _outline(name)
        return width * bh / bw
    if kind == "word":
        mw = min(max(0.19 * w, 19 * MM), 33 * MM, 0.5 * w)
        parts = [("wordmark", 0.0, 0.0, mw, height("wordmark", mw))]
    else:
        name = min(max(0.12 * w, 14 * MM), 20 * MM, 0.5 * w)
        jbs = 0.72 * name
        top = height("wordmark-jbs", jbs)
        parts = [("wordmark-jbs", (name - jbs) / 2, 0.0, jbs, top), ("wordmark", 0.0, top + 0.03 * name, name, height("wordmark", name))]
    high = parts[-1][2] + parts[-1][4]
    k = min(1.0, room / high) if room else 1.0
    return [(n, *(v * k for v in box)) for n, *box in parts]


def _room(margin: float, edge: float) -> float:
    return max(margin - edge - 1.5 * MM, 1.0) if margin else 0


def _box(place: tuple[str, str, str], w: float, h: float, margin: float = 0) -> tuple[float, float, float, float]:
    """Where the mark stands on a page of w x h points: left, top, width, height, measured from the top left corner.
    `margin`: the empty strip it has to stay in (0 = the picture was looked at)."""
    side, end, kind = place
    edge = min(5 * MM, 0.03 * h, 0.3 * margin or h)
    parts = _parts(kind, w, _room(margin, edge))
    mw, mh = max(p[1] + p[3] for p in parts), max(p[2] + p[4] for p in parts)
    x = {"middle": (w - mw) / 2, "left": 0.07 * w, "right": 0.93 * w - mw}[side]
    return x, (h - edge - mh if end == "foot" else edge), mw, mh


def free_spot(picture: str, w: float, h: float, kinds: tuple[str, ...] = ("word",)) -> tuple[str, str, str] | None:
    """The first place on the page picture that is light, empty paper; None if there is none (full-page pictures).
    `kinds`: the forms of the mark to try, the preferred one first."""
    import cv2
    img = cv2.imread(str(picture), cv2.IMREAD_REDUCED_GRAYSCALE_4)
    if img is None:
        return None
    ih, iw = img.shape
    quiet = 1.5 * MM
    for spot in [(*s, kind) for kind in kinds for s in SPOTS]:
        x, y, mw, mh = _box(spot, w, h)
        part = img[max(0, int((y - quiet) / h * ih)):int((y + mh + quiet) / h * ih) + 1, max(0, int((x - quiet) / w * iw)):int((x + mw + quiet) / w * iw) + 1]
        paper = float(sorted(part.ravel())[part.size // 2]) if part.size else 0
        if paper > 150 and (part < paper - 28).mean() < 0.001:
            return spot
    return None


def is_book(pages: list, settings: dict, meta: dict, text_of=lambda key: "") -> bool:
    """Does the standard setting mark this work? `pages`: all pages of the work (not only the exported ones); `text_of(key)`: recognised text.

    Proof of a printed book is an ISBN (details or imprint), a publisher, or a captured cover or spine. Never: letters and receipts, fewer than FEW
    pages. Loose sheets and works with blacked-out places need proof however many pages they have (a folder of files is thick too). Without text
    recognition (notebooks, albums) a cover says nothing, so only ISBN or publisher count. In doubt: no."""
    of = [p.overrides or {} for p in pages]
    if settings.get("bulk_documents") or any(o.get("doc_start") for o in of[1:]):
        return False
    inside = [p for p, o in zip(pages, of) if o.get("mode") not in OUTER]
    if len(inside) < FEW:
        return False
    loose = settings.get("layout") == "single" or settings.get("sheet_format", "off") != "off"
    reads = settings.get("ocr", True)
    hidden = any(o.get("redact") for o in of)
    if len(inside) >= MANY and reads and not loose and not hidden:
        return True
    if meta.get("isbn") or meta.get("publisher"):
        return True
    if reads and any(o.get("mode") in ("cover", "back", "spine") for o in of):
        return True
    return any("ISBN" in (text_of(p.key) or "") for p in [*inside[:14], *inside[-6:]])


def order(inside: list[int], imprint: int | None) -> list[list[int]]:
    """The two pages that get the sign, each as a list to try in turn (the next one counts when a page has no free place)."""
    if not inside:
        return []
    last = inside[-1]
    front = imprint if imprint is not None and imprint != last else inside[min(1, len(inside) - 1)]
    at = inside.index(front)
    if front == last:
        return [[last]]
    return [inside[at:at + 4], inside[::-1][:4]]


def imprint_of(inside: list[int], text_of) -> int | None:
    """The page with the copyright line or the ISBN, where author and year stand: among the first pages, else the last ones."""
    for i in inside[:14] + inside[-6:]:
        if IMPRINT.search(text_of(i) or ""):
            return i
    return None


def plan(mode: str, inside: list[int], text_of, picture_of, size_of) -> dict[int, tuple[str, str, str]]:
    """{page index: (side, end, form)} for a scanned book."""
    out: dict[int, tuple[str, str, str]] = {}
    if mode == "off":
        return out
    for tries in order(inside, imprint_of(inside, text_of)):
        for i in tries:
            place = None if i in out else free_spot(picture_of(i), *size_of(i), ("sign", "word"))
            if place:
                out[i] = place
                break
    for i in inside if mode == "every" else ():
        place = None if i in out else free_spot(picture_of(i), *size_of(i))
        if place:
            out[i] = place
    return out


def draw(pdf: pikepdf.Pdf, places: dict[int, tuple[str, str, str]], margin: float = 0) -> None:
    """Puts the mark on the pages of an open PDF."""
    forms = {}
    for i, place in places.items():
        page = pdf.pages[i]
        x0, y0, x1, y1 = (float(v) for v in page.mediabox)
        w, h = x1 - x0, y1 - y0
        x, y, _, high = _box(place, w, h, margin)
        marks = []
        for part, px, py, pw, _ in _parts(place[2], w, high):
            path, bx, by, bw, bh = _outline(part)
            if part not in forms:
                forms[part] = pdf.make_stream(path, Type=Name.XObject, Subtype=Name.Form, BBox=[bx, by, bx + bw, by + bh], Resources=pikepdf.Dictionary())
            k = pw / bw
            name = page.add_resource(forms[part], Name.XObject, Name.JbsSign if part == "wordmark-jbs" else Name.JbsMark)
            marks.append(f"q {GRAY} g {k:.6f} 0 0 {-k:.6f} {x0 + x + px - bx * k:.3f} {y1 - y - py + by * k:.3f} cm {name} Do Q")
        page.contents_add(b"q", prepend=True)
        page.contents_add(f"Q /Artifact <</Type /Pagination /Subtype /Watermark>> BDC {' '.join(marks)} EMC".encode())


def on_typeset(path: Path, mode: str, covers: tuple[bool, bool], margin_mm: float = 16) -> None:
    """The reflowed PDF: the margin is ours, so the place is fixed (the outer foot, beside the page number in the middle)
    and the mark is made to fit into the margin; one that is too narrow for the sign gets the word."""
    if mode == "off":
        return
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        inside = list(range(int(covers[0]), len(pdf.pages) - int(covers[1])))
        sign = "sign" if margin_mm >= 11 else "word"
        two = {*inside[:1], *inside[-1:]}
        draw(pdf, {i: ("left", "foot", sign if i in two else "word") for i in (inside if mode == "every" else sorted(two))}, margin_mm * MM)
        pdf.save(path)
