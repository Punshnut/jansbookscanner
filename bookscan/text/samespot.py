"""The same thing elsewhere in the book: a name, an address, a sentence that comes back, or a stamp, a sticker, a signature.

An area is marked on one page (or a text is typed); the book is looked through for places that read or look alike, and they are shown beside the
original to be ticked. Nothing is changed by looking, and nothing about what was looked for is written to the disk: it is often the very thing
that must disappear.

Text is compared without spaces, case and punctuation, so a line break, a hyphen or a word the recognition cut in two makes no difference, and a few
misread letters do not either. Pictures are looked for small (askew, turned by a quarter, a little larger or smaller) and then laid over the place: only what
really looks the same there counts. Coordinates are shares of the straightened page, like those of the black areas.
"""
from __future__ import annotations

import json
import re
import threading
import time
import unicodedata
import uuid
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from ..core import clean
from ..core.log import swallowed
from . import ocr as O

SAME, ALIKE = 0.96, 0.88         # how much of a passage must agree: the same (ticked), alike (shown, to be decided)
SHORTEST = 4                     # letters and digits a text needs to be looked for
FIND, COMPARE = 32, 110          # longer side of a picture while it is searched for, and while it is compared
TURNS = (0, -7, 7, -14, 14, -21, 21, 90, 180, 270)      # a stamp is put down askew, a sticker any way round
SIZES = (0.92, 1.0, 1.08)
MAYBE = 0.55                     # correlation at the small size from which a place is looked at closely
LOOKS_SAME, LOOKS_ALIKE = 0.8, 0.72      # correlation with the original laid over it
MOST = 400                       # places shown at most
LINES = 8                        # a passage of more lines is running text: its single lines are not looked for on their own


def plain(text: str) -> str:
    """Letters and digits only, small, without accents."""
    text = unicodedata.normalize("NFKD", text.replace("ß", "ss")).lower()
    return "".join(c for c in text if c.isalnum())


def _words(hocr) -> list[tuple]:
    """[(plain text, rect in shares, height)] of a page."""
    _, _, W, H = hocr.page
    out = []
    for text, _conf, x0, y0, x1, y1 in hocr.words:
        s = plain(text)
        if s and W and H:
            out.append((s, (x0 / W, y0 / H, x1 / W, y1 / H)))
    return out


def _rows(rects: list[tuple]) -> list[list[float]]:
    """The words of a passage as one area per line."""
    rows: list[list[float]] = []
    for r in rects:
        last = rows[-1] if rows else None
        mid = (r[1] + r[3]) / 2
        if last and last[1] <= mid <= last[3] and r[0] >= last[0] - 0.01 and r[0] - last[2] < 0.12:
            rows[-1] = [min(last[0], r[0]), min(last[1], r[1]), max(last[2], r[2]), max(last[3], r[3])]
        else:
            rows.append(list(r))
    return rows


def _agree(a: str, b: str) -> float:
    """1.0 for the same; an ending added to it (Müllers) counts as the same."""
    if a == b or (len(a) >= 5 and b.startswith(a) and len(b) - len(a) <= 2):
        return 1.0
    m = SequenceMatcher(None, a, b, autojunk=False)
    if m.real_quick_ratio() < ALIKE or m.quick_ratio() < ALIKE:
        return 0.0
    digits = lambda s: [c for c in s if c.isdigit()]  # noqa: E731
    return m.ratio() if digits(a) == digits(b) else min(m.ratio(), SAME - 0.01)       # another number is another thing: never the same by itself


def find_text(words: list[tuple], needle: str) -> list[dict]:
    """Every place where the words of a page read like `needle` (already plain): [{rects, score}]."""
    n, out, i = len(needle), [], 0
    if n < SHORTEST:
        return out
    bits = {needle[k:k + 2] for k in range(n - 1)}
    begin = needle[:3]
    while i < len(words):
        first = words[i][0]
        if not (first[:3] == begin or needle.startswith(first) or any(first[k:k + 2] in bits for k in range(min(6, len(first) - 1)))):
            i += 1
            continue
        text, best = "", (0.0, i)
        for j in range(i, min(len(words), i + n)):
            text += words[j][0]
            if len(text) > 1.25 * n + 2:
                break
            if len(text) >= 0.8 * n:
                s = _agree(needle, text)
                if s > best[0]:
                    best = (s, j)
        if best[0] >= ALIKE:
            # a better beginning may be the next word: "der Müller" for "Müller"
            later = max((_agree(needle, "".join(w[0] for w in words[k:best[1] + 1])) for k in range(i + 1, best[1] + 1)), default=0.0)
            if later > best[0]:
                i += 1
                continue
            out.append({"rects": _rows([w[1] for w in words[i:best[1] + 1]]), "score": round(best[0], 3)})
            i = best[1] + 1
        else:
            i += 1
    return out


class Patch:
    """What is looked for as a picture, at two sizes: small to find where it may be, larger to lay it over the place and compare."""

    def __init__(self, img: np.ndarray, page_width: int):
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
        h, w = g.shape
        self.w, self.h, self.page_width = w, h, page_width
        self.small, self.large = min(1.0, FIND / max(h, w), 700 / page_width), min(1.0, COMPARE / max(h, w))
        self.usable = min(h, w) >= 16 and min(h, w) * self.small >= 6 and float(g.std()) > 9
        if not self.usable:
            return
        self.fine = _soft(_size(g, self.large))
        coarse = _size(g, self.small)
        self.turned = []                                      # (template, angle, size)
        for angle in TURNS:
            for size in SIZES:
                self.turned.append((_turn(coarse, angle, size), angle, size))


def _size(g: np.ndarray, scale: float) -> np.ndarray:
    return g if scale == 1.0 else cv2.resize(g, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)


def _soft(g: np.ndarray) -> np.ndarray:
    return cv2.GaussianBlur(g, (0, 0), 1.2).astype(np.float32)


def _lines(g: np.ndarray) -> np.ndarray:
    """Only the drawing, without light and dark areas: two signs in the same frame differ in nothing else."""
    d = g - cv2.GaussianBlur(g, (0, 0), 4.0)
    b = max(2, min(d.shape) // 10)
    d[:b], d[-b:], d[:, :b], d[:, -b:] = 0, 0, 0, 0            # the frame itself and what lies beside it say little
    return d


def _turn(g: np.ndarray, angle: float, size: float) -> np.ndarray:
    """Turned and scaled about its centre, in the frame it then needs; the corners get the tone of the edge."""
    h, w = g.shape
    M = cv2.getRotationMatrix2D((w / 2, h / 2), angle, size)
    c, s = abs(M[0, 0]), abs(M[0, 1])
    nw, nh = max(6, round(w * c + h * s)), max(6, round(w * s + h * c))
    M[0, 2] += nw / 2 - w / 2
    M[1, 2] += nh / 2 - h / 2
    rim = float(np.median(np.concatenate([g[0], g[-1], g[:, 0], g[:, -1]])))
    return cv2.warpAffine(g, M, (nw, nh), flags=cv2.INTER_AREA, borderValue=rim)


def find_picture(page: np.ndarray, patch: Patch) -> list[dict]:
    """Every place of a page picture (grey, any size) that looks like the patch: [{rects, score}]."""
    H, W = page.shape[:2]
    whole = patch.page_width / W                             # a page read at half size: its pixels in those of the page of the patch
    g = cv2.resize(page, (max(8, round(W * whole * patch.small)), max(8, round(H * whole * patch.small))), interpolation=cv2.INTER_AREA)
    best = np.full(g.shape, -1.0, np.float32)                # by the centre of the place: how well, and which turn it was
    which = np.zeros(g.shape, np.int32)
    for i, (t, _angle, _size_) in enumerate(patch.turned):
        th, tw = t.shape
        if th > g.shape[0] or tw > g.shape[1]:
            continue
        m = cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED)
        y, x = th // 2, tw // 2
        part = best[y:y + m.shape[0], x:x + m.shape[1]]
        better = m > part
        part[better] = m[better]
        which[y:y + m.shape[0], x:x + m.shape[1]][better] = i
    out, reach = [], max(3, round(0.5 * min(patch.w, patch.h) * patch.small))
    fine = None
    for _ in range(12):
        _, top, _, (x, y) = cv2.minMaxLoc(best)
        if top < MAYBE:
            break
        cv2.rectangle(best, (x - reach, y - reach), (x + reach, y + reach), -1.0, -1)
        if fine is None:
            fine = _soft(cv2.resize(page, (max(8, round(W * whole * patch.large)), max(8, round(H * whole * patch.large))), interpolation=cv2.INTER_AREA))
        _t, angle, size = patch.turned[which[y, x]]
        got = _lay_over(fine, patch, (x + 0.5) * patch.large / patch.small, (y + 0.5) * patch.large / patch.small, angle, size)
        if got and got["score"] >= LOOKS_ALIKE and not any(_overlap(got["rects"][0], o["rects"][0]) > 0.5 for o in out):
            out.append(got)
    return out


def _lay_over(page: np.ndarray, patch: Patch, cx: float, cy: float, angle: float, size: float) -> dict | None:
    """The patch laid over a place exactly (moved, turned, scaled a little until it fits best), and how much the two look the same there."""
    h, w = patch.fine.shape
    H, W = page.shape
    M = cv2.getRotationMatrix2D((w / 2, h / 2), angle, size)
    M[0, 2] += cx - w / 2
    M[1, 2] += cy - h / 2
    M = M.astype(np.float32)
    flags = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
    seen = lambda m: cv2.warpAffine(page, m, (w, h), flags=flags, borderMode=cv2.BORDER_REPLICATE)  # noqa: E731
    like = lambda m: float(cv2.matchTemplate(seen(m), patch.fine, cv2.TM_CCOEFF_NORMED)[0, 0])  # noqa: E731
    score = like(M)
    try:
        _, N = cv2.findTransformECC(patch.fine, page, M.copy(), cv2.MOTION_AFFINE, (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 40, 1e-4), None, 5)
        grown = abs(float(np.linalg.det(N[:, :2])))
        if 0.6 * size * size < grown < 1.6 * size * size and like(N) > score:
            M, score = N, like(N)
    except cv2.error:
        pass                                                  # it does not settle: what was found first counts
    detail = float(cv2.matchTemplate(_lines(seen(M)), _lines(patch.fine), cv2.TM_CCOEFF_NORMED)[0, 0])
    score = min(score, detail)
    c = cv2.transform(np.float32([[[0, 0], [w, 0], [w, h], [0, h]]]), M)[0]
    rect = [max(0.0, float(c[:, 0].min()) / W), max(0.0, float(c[:, 1].min()) / H), min(1.0, float(c[:, 0].max()) / W), min(1.0, float(c[:, 1].max()) / H)]
    return {"rects": [rect], "score": round(score, 3)} if rect[2] > rect[0] and rect[3] > rect[1] else None


def _wider(r: list[float]) -> list[float]:
    """The box of a line of words, a little larger: the recognition cuts close, and nothing of a letter may look out of the black."""
    by = 0.16 * (r[3] - r[1])
    return [round(max(0.0, r[0] - 1.6 * by), 5), round(max(0.0, r[1] - by), 5), round(min(1.0, r[2] + 1.6 * by), 5), round(min(1.0, r[3] + by), 5)]


def _size_of(root: Path, key: str) -> tuple | None:
    """The size of the straightened page: another one means it was straightened anew, and its words no longer lie where they did."""
    try:
        with Image.open(root / "cache" / "processed" / f"{key}_flat.jpg") as im:       # (reads the head of the file only)
            return im.size
    except OSError:
        return None


def _overlap(a, b) -> float:
    """Share of the smaller of two areas that lies in the other."""
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    least = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return max(0.0, w) * max(0.0, h) / least if least > 0 else 0.0


class Search:
    """One look through a book; lives in the memory of the program only."""

    def __init__(self, project, key: str = "", rect: list | None = None, text: str = "", pictures: bool = True):
        self.id, self.born, self.book = uuid.uuid4().hex[:12], time.time(), str(project.root)
        self.root = Path(project.root)
        self.pages = [(i, p.key, p.label, [list(r) for r in (p.overrides or {}).get("redact") or []]) for i, p in enumerate(project.pages(), 1)]
        self.key, self.rect, self.patch, self.crop, self.needles, self.said = key, rect, None, b"", [], ""
        self.hits, self.done, self.state, self.stopped = [], 0, "running", False
        self.pictures = pictures                              # False: text at once, the picture (many times slower) when it is asked for
        self.looked, self.own = False, None                   # whether the picture was looked for; the marked page as it was
        self.added: list[tuple] = []                          # (key, rect, "redact" or "erase") of what was done from this list
        if rect:
            self._take_area()
        for part in re.split(r"[\n;]+", text or ""):          # several names or addresses at once
            if len(plain(part)) >= SHORTEST:
                self.needles.append((plain(part), True))
                self.said = (f"{self.said}, " if self.said else "") + part.strip()
        if not self.needles and self.patch is None:
            raise ValueError("Nothing to look for here: mark a text or a picture, or type at least four letters")

    def _flat(self, key: str) -> np.ndarray | None:
        img = cv2.imread(str(self.root / "cache" / "processed" / f"{key}_flat.jpg"))
        return img if img is not None else self._from_finished(key)

    def _from_finished(self, key: str) -> np.ndarray | None:
        """The straightened page was cleaned up: the same view cut out of the finished one, so that nobody has to choose without seeing it."""
        size = clean.flat_sizes(self.root).get(key)
        img = cv2.imread(str(self.root / "cache" / "render" / f"{key}_color.jpg")) if size else None
        try:
            lay = json.loads((self.root / "cache" / "layout.json").read_text(encoding="utf-8"))
            pl = lay["place"][key]
            w, h = pl.get("canvas") or lay["canvas"]
        except (OSError, ValueError, KeyError):
            return None
        if img is None or not w or not h:
            return None
        kx, ky, sc = img.shape[1] / w, img.shape[0] / h, pl.get("scale", 1.0)
        back = np.float32([[sc * kx, 0, pl.get("dx", 0.0) * kx], [0, pl.get("scale_y", sc) * ky, pl.get("dy", 0.0) * ky]])
        return cv2.warpAffine(img, back, tuple(size), flags=cv2.INTER_AREA | cv2.WARP_INVERSE_MAP, borderValue=(255, 255, 255))

    def _hocr(self, key: str):
        f = self.root / "cache" / "ocr" / f"{key}.hocr"
        if f.is_file():
            return O.parse_hocr(f)
        size, hocr = _read.get((self.book, key), (None, None))       # its text went when something on it was blacked out
        return hocr if hocr is not None and size == _size_of(self.root, key) else None

    def _keep(self, key: str) -> None:
        """The words of a page about to be blacked out stay in memory, so that the next name on it can still be looked for."""
        hocr = self._hocr(key)
        if hocr is not None:
            _read[(self.book, key)] = (_size_of(self.root, key), hocr)

    def _take_area(self) -> None:
        """Everything about the marked area is taken now: a moment later it may be black."""
        img = self._flat(self.key)
        if img is None:
            raise KeyError("Image not found")
        H, W = img.shape[:2]
        x0, y0, x1, y1 = self.rect
        px = [int(x0 * W), int(y0 * H), int(np.ceil(x1 * W)), int(np.ceil(y1 * H))]
        area = img[px[1]:px[3], px[0]:px[2]]
        if not area.size:
            raise ValueError("Not an area")
        self.crop = cv2.imencode(".jpg", area, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()
        hocr = self._hocr(self.key)
        self.own = (_words(hocr) if hocr is not None else [], cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)[::2, ::2])
        self._keep(self.key)
        inside = []
        if hocr is not None:
            _, _, w, h = hocr.page
            inside = [(t, (a / w, b / h, c / w, d / h)) for t, _conf, a, b, c, d in hocr.words
                      if w and h and x0 <= (a + c) / 2 / w <= x1 and y0 <= (b + d) / 2 / h <= y1 and plain(t)]
        whole = "".join(plain(t) for t, _ in inside)
        if len(whole) >= SHORTEST:
            self.said = " ".join(t for t, _ in inside)[:200]
            self.needles.append((whole, True))
            rows = _rows([r for _, r in inside])
            if 1 < len(rows) <= LINES:                                 # an address of several lines: a single line of it may stand alone elsewhere
                for row in rows:
                    line = "".join(plain(t) for t, r in inside if row[1] <= (r[1] + r[3]) / 2 <= row[3])
                    if len(line) >= 6 and (line, False) not in self.needles and line != whole:
                        self.needles.append((line, False))
        ink = _ink(area)
        for _t, (a, b, c, d) in inside:                       # what the words do not explain is a picture
            ink[max(0, int(b * H) - px[1] - 4):max(0, int(d * H) - px[1] + 4), max(0, int(a * W) - px[0] - 4):max(0, int(c * W) - px[0] + 4)] = 0
        if len(whole) < SHORTEST or ink.mean() > 0.012:
            patch = Patch(area, W)
            self.patch = patch if patch.usable else None

    def _look(self, page: tuple) -> list[dict]:
        pos, key, label, black = page
        found, own = [], self.own if key == self.key else None
        if self.needles and not self.looked:
            hocr = None if own else self._hocr(key)
            words = own[0] if own else _words(hocr) if hocr is not None else []
            for needle, whole in self.needles:
                for h in find_text(words, needle):
                    h["rects"] = [_wider(r) for r in h["rects"]]
                    found.append({**h, "how": "text" if whole else "part", "sure": whole and h["score"] >= SAME})
        if self.patch is not None and self.pictures:
            img = own[1] if own else cv2.imread(str(self.root / "cache" / "processed" / f"{key}_flat.jpg"), cv2.IMREAD_REDUCED_GRAYSCALE_2)
            if img is not None:
                for h in find_picture(img, self.patch):
                    found.append({**h, "how": "picture", "sure": h["score"] >= LOOKS_SAME})
        out: list[dict] = []
        for h in sorted(found, key=lambda h: (not h["sure"], -h["score"])):
            if key == self.key and self.rect and all(_overlap(r, self.rect) > 0.5 for r in h["rects"]):
                continue                                      # the marked place itself
            if all(any(_overlap(r, b) > 0.8 for b in black) for r in h["rects"]):
                continue                                      # black already
            if any(_overlap(r, s) > 0.5 for o in out for s in o["rects"] for r in h["rects"]):
                continue                                      # found as text and as picture
            out.append({"pos": pos, "key": key, "label": label, **h})
        return out

    def run(self) -> "Search":
        try:
            before = [h for h in self.hits if self.looked]    # a second look, for the picture: the text places are there already
            hits: list[dict] = []
            with ThreadPoolExecutor(4 if self.patch is not None and self.pictures else 2) as ex:        # OpenCV and the file system work without the lock of Python
                for got in ex.map(lambda pg: [] if self.stopped else self._safe(pg), self.pages):
                    hits += [h for h in got if not any(b["key"] == h["key"] and any(_overlap(r, s) > 0.5 for s in b["rects"] for r in h["rects"]) for b in before)]
                    self.done += 1
            hits = sorted(before + hits, key=lambda h: (not h["sure"], h["pos"] if h["sure"] else -h["score"]))[:MOST]
            for i, h in enumerate(hits):
                h["n"] = i
            self.hits, self.looked = hits, True
            self.state = "stopped" if self.stopped else "done"
        except Exception:  # noqa: BLE001
            swallowed("samespot.run")
            self.state = "failed"
        return self

    def _safe(self, page: tuple) -> list[dict]:
        try:
            return self._look(page)
        except Exception:  # noqa: BLE001 - one unreadable page does not end the search
            swallowed("samespot.look")
            return []

    def look_for_picture(self) -> None:
        """The second look, asked for by hand: only the picture."""
        if self.state == "running" or self.patch is None or self.pictures:
            return
        self.pictures, self.done, self.state = True, 0, "running"
        self.start()

    def picture(self, n: int | None = None) -> bytes:
        """What was marked, or place `n` with a little around it (the surroundings pale, so that the place itself stands out)."""
        if n is None:
            return self.crop
        hit = self.hits[n]
        img = self._flat(hit["key"])
        if img is None:
            raise KeyError("Image not found")
        H, W = img.shape[:2]
        px = [(int(a * W), int(b * H), int(np.ceil(c * W)), int(np.ceil(d * H))) for a, b, c, d in hit["rects"]]
        x0, y0, x1, y1 = min(r[0] for r in px), min(r[1] for r in px), max(r[2] for r in px), max(r[3] for r in px)
        by = max(int(0.02 * H), (y1 - y0) // 4)
        wide = max(int(0.42 * W), int(1.3 * (x1 - x0)))       # a word alone says little: about half a line comes with it
        a = min(max(0, (x0 + x1 - wide) // 2), max(0, W - wide))
        top, left = max(0, y0 - by), a
        part = img[top:min(H, y1 + by), left:min(W, a + wide)]
        pale = cv2.addWeighted(part, 0.45, np.full_like(part, 255), 0.55, 0)
        for r in px:
            box = np.s_[max(0, r[1] - top):max(0, r[3] - top), max(0, r[0] - left):max(0, r[2] - left)]
            pale[box] = part[box]
        if pale.shape[1] > 640:
            pale = cv2.resize(pale, (640, max(1, round(pale.shape[0] * 640 / pale.shape[1]))), interpolation=cv2.INTER_AREA)
        return cv2.imencode(".jpg", pale, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes()

    def _chosen(self, numbers: list[int]) -> dict[str, list]:
        if self.state == "running":
            raise ValueError("Still looking: wait until the search is done")
        chosen: dict[str, list] = {}
        for n in sorted(set(numbers)):
            if not 0 <= n < len(self.hits):
                raise ValueError("Not an area")
            if not self.hits[n].get("black"):
                chosen.setdefault(self.hits[n]["key"], []).append(self.hits[n])
        return chosen

    def rub_out(self, project, numbers: list[int], place: dict) -> dict:
        """The chosen places are erased on the finished pages. `place`: per page [sx, sy, ox, oy], where the finished page shows a place of the straightened
        one; a page without it was never finished and is left alone (`left` counts those places)."""
        pages, places, on, left = {p.key: p for p in project.pages()}, 0, 0, 0
        for key, hits in self._chosen(numbers).items():
            pg = pages.get(key)
            if pg is None:
                continue
            if key not in place:
                left += len(hits)
                continue
            sx, sy, ox, oy = place[key]
            rects = [[round(min(1.0, max(0.0, v)), 5) for v in (ox + sx * a, oy + sy * b, ox + sx * c, oy + sy * d)] for h in hits for a, b, c, d in h["rects"]]
            ov = dict(pg.overrides)
            old = ov.get("erase") or []
            rects = [r for r in rects if r[2] > r[0] and r[3] > r[1] and not any(_overlap(r, o) > 0.9 for o in old)]
            if rects:
                ov["erase"] = old + rects
                project.update_page(pg.id, overrides=ov)
                self.added += [(key, r, "erase") for r in rects]
            for h in hits:
                h["black"] = True
            places, on = places + len(hits), on + 1
        if left and not places:
            raise ValueError("These pages have to be finished once before something can be erased on them")
        return {"places": places, "pages": on, "left": left}

    def black_out(self, project, numbers: list[int], purge) -> dict:
        """The chosen places become black areas of their pages; `purge(page, areas)` takes them off every file at once."""
        chosen = self._chosen(numbers)
        pages, places = {p.key: p for p in project.pages()}, 0
        for key, hits in chosen.items():
            pg = pages.get(key)
            if pg is None:                                    # taken out of the book since
                continue
            self._keep(key)
            rects = [[round(v, 5) for v in r] for h in hits for r in h["rects"]]
            ov = dict(pg.overrides)
            ov["redact"] = (ov.get("redact") or []) + rects
            project.update_page(pg.id, overrides=ov)
            purge(pg, ov["redact"])
            self.added += [(key, r, "redact") for r in rects]
            for h in hits:
                h["black"] = True
            places += len(hits)
        return {"places": places, "pages": len(chosen)}

    def take_back(self, project) -> dict:
        """Removes the areas this list added, and only those (never one that was blacked out for good)."""
        pages, gone = {p.key: p for p in project.pages()}, 0
        for key in dict.fromkeys(k for k, _, _ in self.added):
            pg = pages.get(key)
            if pg is None:
                continue
            ov, final = dict(pg.overrides), (pg.overrides or {}).get("burned") or []
            for field in ("redact", "erase"):
                left = list(ov.get(field) or [])
                for k, r, what in self.added:
                    if k == key and what == field and r in left and (field == "erase" or r not in final):
                        left.remove(r)
                        gone += 1
                ov.__setitem__(field, left) if left else ov.pop(field, None)
            project.update_page(pg.id, overrides=ov)
        self.added = []
        for h in self.hits:
            h.pop("black", None)
        return {"areas": gone}

    def start(self) -> "Search":
        threading.Thread(target=self.run, daemon=True, name="samespot").start()
        return self

    def report(self) -> dict:
        ready = self.state != "running"
        return {"id": self.id, "state": self.state, "done": self.done, "total": len(self.pages), "text": self.said, "picture": self.patch is not None, "pictures": self.pictures,
                "area": bool(self.crop), "words": bool(self.needles), "unread": sum(not (self.root / "cache" / "ocr" / f"{k}.hocr").is_file() and (self.book, k) not in _read for _, k, _, _ in self.pages) if ready and self.needles else 0,
                "hits": self.hits if ready else []}


def _ink(area: np.ndarray) -> np.ndarray:
    """What is printed, stamped or stuck on the paper of an area: darker or more coloured than its background."""
    lab = cv2.cvtColor(area, cv2.COLOR_BGR2LAB).astype(np.float32)
    ground = np.median(lab.reshape(-1, 3), axis=0)
    return (np.abs(lab - ground).max(axis=2) > 28).astype(np.float32)


_kept: dict[str, Search] = {}
_read: dict[tuple, tuple] = {}                               # (book, page) -> (state of the page, its words): what blacking out took off the disk
_lock = threading.Lock()


def begin(project, **what) -> Search:
    """Starts a search; the one before it in the same book ends, and none is kept longer than an hour."""
    if len(_read) > MOST:
        _read.clear()
    s = Search(project, **what)
    with _lock:
        for k, o in list(_kept.items()):
            if o.book == s.book or time.time() - o.born > 3600:
                o.stopped = True
                del _kept[k]
        _kept[s.id] = s
    return s.start()


def get(project, sid: str) -> Search:
    s = _kept.get(sid)
    if s is None or s.book != str(project.root):
        raise KeyError("This search is over: start it again")
    return s


def forget(project) -> None:
    with _lock:
        for k in [k for k, o in _kept.items() if o.book == str(project.root)]:
            _kept[k].stopped = True
            del _kept[k]
        for k in [k for k in _read if k[0] == str(project.root)]:
            del _read[k]
