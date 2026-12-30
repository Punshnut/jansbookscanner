"""OCR with Tesseract (deu+eng): once per flat page, result cached (hOCR, text, text PDF)."""
from __future__ import annotations

import hashlib
import math
import os
import html
import re
import subprocess
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from html.parser import HTMLParser
from pathlib import Path

import numpy as np
from rich.console import Console

from ..core import governor as GV
from ..core import progress as PG
from ..core.log import swallowed
from ..core.memo import key
from ..core.system import tool
from . import emphasis as EM

from ..core import term  # noqa: E402
console = Console()

ROMAN = re.compile(r"^(?=[ivxlc]+$)c{0,3}(xc|xl|l?x{0,3})(ix|iv|v?i{0,3})$")


def roman_to_int(s: str) -> int | None:
    s = s.lower()
    if not s or not ROMAN.match(s):
        return None
    vals = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}
    total, prev = 0, 0
    for ch in reversed(s):
        v = vals[ch]
        total = total - v if v < prev else total + v
        prev = max(prev, v)
    return total


def file_hash(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


EXTRA_MAX_S = 60            # a second try at a page (other contrast, turned) takes as long as the first, a second or two: one that takes longer is lost in noise, and the first reading stands
TESS_MAX_S = 900            # one page takes seconds, a full page of tiny print a minute: a call that takes longer hangs and must not hold the export for ever


def _tess(image: Path, out_base: Path, langs: str, dpi: float, psm: int = 3, limit: float = TESS_MAX_S) -> None:
    env = dict(os.environ, OMP_THREAD_LIMIT="1")
    cmd = [tool("tesseract"), str(image), str(out_base), "-l", langs, "--dpi", str(int(round(dpi))), "--oem", "1",
           "--psm", str(psm), "-c", "textonly_pdf=1", "-c", "preserve_interword_spaces=0",
           "-c", "tessedit_write_images=0", "hocr", "txt", "pdf"]
    r = subprocess.run(GV.lowered(cmd), capture_output=True, text=True, env=env, timeout=limit)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[-400:])


def _score(base: Path) -> tuple[float, int]:
    """Quality of an OCR run: sum(confidence x characters) / characters, and the number of characters."""
    try:
        h = parse_hocr(base.with_suffix(".hocr"))
    except Exception:  # noqa: BLE001
        return 0.0, 0
    tot = sum(len(w[0]) for w in h.words)
    if not tot:
        return 0.0, 0
    return sum(w[1] / 100.0 * len(w[0]) for w in h.words) / tot, tot


def _variant_b(src: Path, dst: Path) -> None:
    """Second variant for difficult pages: contrast (CLAHE), light denoising, binarisation with a soft edge."""
    import cv2
    g = cv2.imread(str(src), cv2.IMREAD_GRAYSCALE)
    g = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(g)
    g = cv2.fastNlMeansDenoising(g, None, 6, 7, 21)
    bw = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 41, 12)
    out = cv2.addWeighted(g, 0.35, bw, 0.65, 0)
    cv2.imwrite(str(dst), out)


def erase_leaders(img, dpi: float):
    """Table-of-contents dot leaders ("Kette ......... 161") are read as "nennen" and "eeeee" and spoil the text layer. Rows of at
    least six small, evenly spaced dots are painted over in a copy for recognition. Returns (picture, dots erased)."""
    import cv2
    import numpy as np
    k = dpi / 272.0
    bw = cv2.threshold(img, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]
    n, lab, st, cen = cv2.connectedComponentsWithStats(bw, connectivity=8)
    ok = [i for i in range(1, n) if 2 * k <= st[i, 2] <= 14 * k and 2 * k <= st[i, 3] <= 14 * k and 0.5 <= st[i, 2] / st[i, 3] <= 2.0]
    rows: dict[int, list[int]] = {}
    for i in sorted(ok, key=lambda i: cen[i][1]):
        y = int(cen[i][1])
        key = next((r for r in rows if abs(r - y) <= 3 * k), y)
        rows.setdefault(key, []).append(i)
    drop = []
    for members in rows.values():
        members.sort(key=lambda i: cen[i][0])
        run = [members[0]]
        for i in members[1:] + [None]:
            if i is not None and 6 * k <= cen[i][0] - cen[run[-1]][0] <= 40 * k:
                run.append(i)
                continue
            if len(run) >= 6:
                gaps = np.diff([cen[j][0] for j in run])
                if gaps.std() <= 0.35 * gaps.mean():
                    drop += run
            run = [i] if i is not None else []
    if not drop:
        return img, 0
    out = img.copy()
    out[np.isin(lab, drop)] = int(np.percentile(img, 90))            # the paper tone
    return out, len(drop)


def ocr_page(image: Path, out_base: Path, langs: str, dpi: float) -> Path:
    """Tesseract (LSTM) on the page. If recognition is uncertain a second variant (contrast/binarisation) is run
    and the better one is kept. The chosen variant is stored in <base>.variant."""
    import cv2
    gray = cv2.imread(str(image), cv2.IMREAD_GRAYSCALE)
    clean, dots = erase_leaders(gray, dpi) if gray is not None else (None, 0)
    if dots:
        image = out_base.with_name(out_base.name + "_nl.png")
        cv2.imwrite(str(image), clean)
    try:
        return _ocr_page(image, out_base, langs, dpi)
    finally:
        if dots:
            image.unlink(missing_ok=True)


def _ocr_page(image: Path, out_base: Path, langs: str, dpi: float) -> Path:
    import shutil
    _tess(image, out_base, langs, dpi)
    score, n = _score(out_base)
    variant = "A"
    if n and score < 0.93:
        b_img = out_base.with_name(out_base.name + "_b.png")
        b_base = out_base.with_name(out_base.name + "_b")
        try:
            _variant_b(image, b_img)
            _tess(b_img, b_base, langs, dpi, limit=EXTRA_MAX_S)
            s2, n2 = _score(b_base)
            if n2 and s2 > score + 0.01 and n2 > 0.85 * n:
                for ext in (".hocr", ".txt", ".pdf"):
                    shutil.copyfile(b_base.with_suffix(ext), out_base.with_suffix(ext))
                score, variant = s2, "B"
        except (RuntimeError, subprocess.TimeoutExpired):          # the first reading stands
            swallowed("ocr second try")
        finally:
            for ext in (".hocr", ".txt", ".pdf"):
                b_base.with_suffix(ext).unlink(missing_ok=True)
            b_img.unlink(missing_ok=True)
    if n >= SIDEWAYS_MIN_CHARS and score < SIDEWAYS_BELOW:
        try:
            if _sideways_pass(image, out_base, langs, dpi):
                variant += "+S"
        except Exception:  # noqa: BLE001 - a failed extra pass must never lose the page that was read
            swallowed("ocr sideways")
    out_base.with_suffix(".variant").write_text(f"{variant} {score:.3f}")
    return out_base


SIDEWAYS_MIN_CHARS = 40       # a page with hardly any text is no table
SIDEWAYS_BELOW = 0.78         # only pages that were read badly are tried turned
SIDEWAYS_GAIN = 1.5           # the turned reading must find this many times more good words (plus 15)


def _good_words(h: "_Hocr") -> list[int]:
    return [i for i, w in enumerate(h.words) if w[1] >= 75 and len(w[0]) >= 3 and w[0].isalpha()]


def _unturn(box: tuple, turn: int, W: int, H: int) -> tuple[int, int, int, int]:
    """A box found in the picture turned by `turn` (90 clockwise or 270), in the coordinates of the picture as it is."""
    x0, y0, x1, y1 = box
    if turn == 90:                                     # turned clockwise: (x, y) of the original became (H - y, x)
        return y0, H - x1, y1, H - x0
    return W - y1, x0, W - y0, x1                      # turned counter-clockwise: (x, y) became (y, W - x)


def _sideways_pass(image: Path, out_base: Path, langs: str, dpi: float) -> bool:
    """Tables printed sideways on an upright page are read as noise. Turn the page both ways, and where one turn reads clearly more
    words, add those lines (with their angle) to the reading and drop the noise they replace. Returns whether the reading changed."""
    import cv2
    img = cv2.imread(str(image), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return False
    orig = parse_hocr(out_base.with_suffix(".hocr"))
    base_good = len(_good_words(orig))
    best = None
    for turn, code in ((90, cv2.ROTATE_90_CLOCKWISE), (270, cv2.ROTATE_90_COUNTERCLOCKWISE)):
        tmp_img = out_base.with_name(out_base.name + f"_r{turn}.png")
        tmp = out_base.with_name(out_base.name + f"_r{turn}")
        try:
            cv2.imwrite(str(tmp_img), cv2.rotate(img, code))
            _tess(tmp_img, tmp, langs, dpi, limit=EXTRA_MAX_S)
            h = parse_hocr(tmp.with_suffix(".hocr"))
        finally:
            for ext in (".hocr", ".txt", ".pdf"):
                tmp.with_suffix(ext).unlink(missing_ok=True)
            tmp_img.unlink(missing_ok=True)
        good = len(_good_words(h))
        if good > SIDEWAYS_GAIN * base_good + 15 and (best is None or good > best[0]):
            best = (good, turn, h)
    if best is None:
        return False
    _, turn, h = best
    W, H = orig.page[2], orig.page[3]
    keep = [i for i, w in enumerate(h.words) if w[1] >= 60]
    new = {i: _unturn(h.words[i][2:], turn, W, H) for i in keep}

    def covered(box) -> bool:
        a = max(1, (box[2] - box[0]) * (box[3] - box[1]))
        for nb in new.values():
            iw, ih = min(box[2], nb[2]) - max(box[0], nb[0]), min(box[3], nb[3]) - max(box[1], nb[1])
            if iw > 0 and ih > 0 and iw * ih > 0.3 * a:
                return True
        return False

    lines = []
    for ln in orig.lines:                                # what stays of the upright reading (headings, folio, running head)
        ws = [orig.words[ln["at"] + j] for j in range(len(ln["words"])) if ln["at"] + j < len(orig.words)]
        ws = [w for w in ws if w[1] >= 50 and not covered(w[2:])]        # the noise the sideways text made goes with it
        if ws:
            lines.append({"angle": 0, "words": ws})
    for ln in h.lines:
        ws = [(*h.words[ln["at"] + j][:2], *new[ln["at"] + j]) for j in range(len(ln["words"])) if ln["at"] + j in new]
        if ws:
            lines.append({"angle": 90 if turn == 90 else 270, "words": ws})
    _write_hocr(out_base.with_suffix(".hocr"), W, H, lines)
    out_base.with_suffix(".txt").write_text("\n".join(" ".join(w[0] for w in ln["words"]) for ln in lines) + "\n", encoding="utf-8")
    return True


def _write_hocr(path: Path, W: int, H: int, lines: list[dict]) -> None:
    """A small hOCR file: one paragraph per line, lines with their text angle."""
    from html import escape
    out = ["<?xml version=\"1.0\" encoding=\"UTF-8\"?>", "<html><body>", f"<div class='ocr_page' title='bbox 0 0 {W} {H}'>"]
    for i, ln in enumerate(lines):
        ws = ln["words"]
        bb = (min(w[2] for w in ws), min(w[3] for w in ws), max(w[4] for w in ws), max(w[5] for w in ws))
        ang = f"; textangle {ln['angle']}" if ln["angle"] else ""
        out.append(f"<p class='ocr_par'><span class='ocr_line' title='bbox {bb[0]} {bb[1]} {bb[2]} {bb[3]}{ang}'>")
        out += [f"<span class='ocrx_word' title='bbox {w[2]} {w[3]} {w[4]} {w[5]}; x_wconf {w[1]}'>{escape(w[0])}</span>" for w in ws]
        out.append("</span></p>")
    out.append("</div></body></html>")
    path.write_text("\n".join(out), encoding="utf-8")


SCALE_SAME, SCALE_NEAR = 0.004, 0.45     # a reading made on a picture this much larger or smaller (as a share, logarithm): the same; the same letters, only the places move


def fit_reading(hocr: Path, src: Path, dpi: float, page_dpi: float) -> bool:
    """A kept reading belongs to a picture of a certain size. When the scale of the book has changed since (the size of the field of view, no cutting mat any
    more), its places are moved to the size the page has now; False when the picture was so much larger or smaller that the letters must be read again."""
    from PIL import Image
    text = hocr.read_text(encoding="utf-8")
    m = re.search(r"class=['\"]ocr_page['\"][^>]*?bbox 0 0 (\d+) (\d+)", text)
    if not m:
        return True
    with Image.open(src) as im:
        width = int(im.width * (dpi / page_dpi if dpi / page_dpi > 1.01 else 1.0))
    k = width / max(1, int(m.group(1)))
    if abs(math.log(k)) <= SCALE_SAME:
        return True
    if abs(math.log(k)) > SCALE_NEAR:
        return False
    text = re.sub(r"\bbbox (-?\d+) (-?\d+) (-?\d+) (-?\d+)", lambda x: "bbox " + " ".join(str(round(int(v) * k)) for v in x.groups()), text)
    text = re.sub(r"\b(x_size|x_descenders|x_ascenders) (-?[\d.]+)", lambda x: f"{x.group(1)} {float(x.group(2)) * k:.4g}", text)
    text = re.sub(r"\bbaseline (-?[\d.]+) (-?[\d.]+)", lambda x: f"baseline {x.group(1)} {round(float(x.group(2)) * k)}", text)
    tmp = hocr.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, hocr)
    return True


def whole_text(hocr: Path) -> bool:
    """The text file of a page is there and was written to its end."""
    try:
        with open(hocr, "rb") as fh:
            fh.seek(-min(40, hocr.stat().st_size), os.SEEK_END)
            return fh.read().rstrip().endswith(b"</html>")
    except OSError:
        return False


def run_ocr(items: list[tuple], ocr_dir: Path, langs: str, dpi: float, workers: int, quiet: bool = False, page_dpi: float | None = None) -> dict[str, Path]:
    """items: (key, image) or (key, image, source, prepare). With a source the cache key comes from the source file and
    `prepare()` writes the (large) image only when the page really has to be read; the image is deleted afterwards.
    page_dpi: the resolution of the source; a kept reading from another scale is fitted or made again (`fit_reading`).
    Returns key -> base path (.../key without extension)."""
    ocr_dir.mkdir(parents=True, exist_ok=True)
    out: dict[str, Path] = {}
    todo = []
    prep: dict = {}
    for it in items:
        key, img = it[0], it[1]
        src, prepare = (it[2], it[3]) if len(it) > 2 else (None, None)
        base = ocr_dir / key
        hp = ocr_dir / f"{key}.hash"
        h = (file_hash(src) + f"@{dpi:g}" if src else file_hash(img)) + langs + ("v4" if src else "v3")
        if hp.exists() and hp.read_text() == h and base.with_suffix(".pdf").exists() and whole_text(base.with_suffix(".hocr")):
            if not (src and page_dpi) or fit_reading(base.with_suffix(".hocr"), src, dpi, page_dpi):
                out[key] = base
                continue
            Path(img).unlink(missing_ok=True)
        todo.append((key, img, base, hp, h))
        if prepare:
            prep[key] = prepare
    if todo:
        with ThreadPoolExecutor(workers) as ex, term.progress(console, disable=quiet) as prog:
            t = prog.add_task(f"OCR ({langs})", total=len(todo))
            odone = 0
            quiet or PG.report("OCR", 0, len(todo))
            def job(key, img, base):
                if key in prep:
                    prep[key]()                      # written just before reading, removed right after
                try:
                    ocr_page(img, base, langs, dpi)
                finally:
                    if key in prep:
                        Path(img).unlink(missing_ok=True)

            queue, futs = list(todo), {}
            while queue or futs:                     # only as many under way as workers: pause and cancel act between two pages
                PG.checkpoint()
                while queue and len(futs) < GV.allowed(workers):
                    key, img, base, hp, h = queue.pop(0)
                    hp.unlink(missing_ok=True)       # cut off while it is read: half a text never passes for a finished one
                    futs[ex.submit(job, key, img, base)] = (key, base, hp, h)
                for fu in wait(futs, timeout=1, return_when=FIRST_COMPLETED)[0]:
                    key, base, hp, h = futs.pop(fu)
                    try:
                        fu.result()
                        hp.write_text(h)
                        out[key] = base
                    except Exception as e:  # noqa: BLE001
                        console.print(f"[red]OCR {key}: {e}")
                    prog.advance(t)
                    odone += 1
                    quiet or PG.report("OCR", odone, len(todo))
    return out


class _Hocr(HTMLParser):
    """Streaming parser for Tesseract's hOCR: words with confidence and box, grouped into lines and paragraphs."""
    def __init__(self):
        super().__init__()
        self.words = []          # (text, conf, x0, y0, x1, y1)
        self.angles = []         # per word: 0, 90 (reads upwards) or 270 (reads downwards), from the hOCR "textangle" of its line
        self.page = (0, 0, 1, 1)
        self.lines = []          # {"bbox", "words", "par"}
        self.pars = 0
        self._cur = None
        self._line = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get("class", "")
        title = a.get("title", "")
        m = re.search(r"bbox (\d+) (\d+) (\d+) (\d+)", title)
        if cls == "ocr_page" and m:
            self.page = tuple(map(int, m.groups()))
        if cls == "ocr_par":
            self.pars += 1
        if cls in ("ocr_line", "ocr_header", "ocr_caption", "ocr_textfloat") and m:
            ang = re.search(r"textangle (\d+)", title)
            self._line = {"bbox": tuple(map(int, m.groups())), "words": [], "confs": [], "par": self.pars, "at": len(self.words),
                          "angle": int(ang.group(1)) % 360 if ang else 0}
            self.lines.append(self._line)
        if cls == "ocrx_word" and m:
            c = re.search(r"x_wconf (\d+)", title)
            self._cur = [None, int(c.group(1)) if c else 0, *map(int, m.groups())]

    def handle_data(self, data):
        if self._cur is not None and data.strip():
            self._cur[0] = (self._cur[0] or "") + data.strip()

    def handle_endtag(self, tag):
        if tag == "span" and self._cur is not None:
            if self._cur[0]:
                self.words.append(tuple(self._cur))
                self.angles.append(self._line["angle"] if self._line is not None else 0)
                if self._line is not None:
                    self._line["words"].append(self._cur[0])
                    self._line["confs"].append(self._cur[1])
            self._cur = None


def _tok(w: str) -> str:
    return re.sub(r"[^\w]+", "", w.lower(), flags=re.UNICODE)


def find_boxes(hocr: "_Hocr", query: str) -> list[list[float]]:
    """Where a word or phrase stands on the page, as boxes [x0, y0, x1, y1] in shares of the page size (0..1), so they fit the picture
    at any resolution. One word: the words that contain it. A phrase: consecutive words; the last one may be cut short."""
    q = [t for t in (_tok(x) for x in query.split()) if t]
    if not q:
        return []
    _, _, W, H = hocr.page
    W, H = max(1, W), max(1, H)
    toks = [_tok(w[0]) for w in hocr.words]
    out = []
    n = len(q)
    for i in range(len(toks) - n + 1):
        if n == 1:
            ok = q[0] in toks[i]
        else:
            ok = all(toks[i + k] == q[k] for k in range(n - 1)) and toks[i + n - 1].startswith(q[-1])
        if ok:
            for k in range(n):
                _, _, x0, y0, x1, y1 = hocr.words[i + k]
                out.append([round(x0 / W, 4), round(y0 / H, 4), round(x1 / W, 4), round(y1 / H, 4)])
    return out


_PIECE = re.compile(r"<(/?)([A-Za-z][A-Za-z0-9]*)([^>]*)>([^<]*)")
_CLASS = re.compile(r"""\bclass=(?:'([^']*)'|"([^"]*)")""")
_TITLE = re.compile(r"""\btitle=(?:'([^']*)'|"([^"]*)")""")
_LINES = ("ocr_line", "ocr_header", "ocr_caption", "ocr_textfloat")


def parse_hocr(path: Path) -> _Hocr:
    """The text of a page as Tesseract wrote it. Files of Tesseract have one plain form and are read directly (six times as fast, the same outcome:
    tests/test_hocr_fast.py); any other file goes through the general HTML reader."""
    text = Path(path).read_text(errors="ignore")
    p = _Hocr()
    if "content='tesseract " not in text[:900] or "<!--" in text or "<![" in text:
        p.feed(text)
        return p
    for end, tag, attrs, data in _PIECE.findall(text):
        if end:
            if tag == "span":
                p.handle_endtag(tag)
        elif attrs and tag in ("span", "p", "div"):
            c, t = _CLASS.search(attrs), _TITLE.search(attrs)
            cls = (c.group(1) or c.group(2) or "") if c else ""
            if cls == "ocr_page" or cls == "ocr_par" or cls == "ocrx_word" or cls in _LINES:
                p.handle_starttag(tag, (("class", cls), ("title", (t.group(1) or t.group(2) or "") if t else "")))
        if p._cur is not None and data:
            p.handle_data(html.unescape(data) if "&" in data else data)
    return p


def page_label_candidate(hocr: _Hocr) -> tuple[str | None, float]:
    """Printed folio from the header/footer area (arabic or roman) + confidence 0..1."""
    _, _, W, H = hocr.page
    best, bconf = None, 0.0
    previous = ""
    inside = set()                                             # words in the middle of a line of three or more: a folio stands at an end of its line (or alone), a number in the middle of a line of code or text is none
    for ln in hocr.lines:
        at, n = ln.get("at", 0), len(ln["words"])
        inside.update(range(at + 1, at + n - 1))
    cands: list[tuple[float, str, bool]] = []
    for k, (text, conf, x0, y0, x1, y1) in enumerate(hocr.words):
        caption, previous = previous.rstrip(".").lower() in ("abb", "fig", "abbildung", "figure", "tafel", "plate"), text
        if caption:                                            # "Abb. 8" is the number of a picture, not of the page
            continue
        t = text.strip(".,;:-\u2013\u2014()[]·*")
        if not t:
            continue
        in_band = y1 < H * 0.11 or y0 > H * 0.89
        if not in_band:
            continue
        cand = None
        if re.fullmatch(r"\d{1,4}", t):
            cand = t
        elif re.fullmatch(r"[0-9OolIS]{1,4}", t) and any(ch.isdigit() for ch in t):
            cand = t.translate(str.maketrans("OolIS", "00115"))
            conf = conf * 0.6
        elif roman_to_int(t) is not None and len(t) <= 6 and t.islower():
            cand = t.lower()
        if cand is None:
            continue
        cands.append((conf / 100.0, cand, k in inside))
    alone = [c for c in cands if not c[2]]                     # (the last line of a full page of code can read "TLSv1. 2 enabled": it was taken for page 2)
    for c, cand, _ in (alone or cands):
        if c > bconf:
            best, bconf = cand, c
    return best, bconf


def folio_ocr(image: Path, box: list[int], cache: Path) -> tuple[str | None, float]:
    """Read a single folio specifically from its area (Tesseract often misses isolated digits)."""
    import cv2
    key = f"{file_hash(image)}:{box}"
    if cache.exists():
        k, _, rest = cache.read_text().partition("\n")
        if k == key:
            t, _, c = rest.partition("\t")
            return (t or None), float(c or 0)
    img = cv2.imread(str(image), cv2.IMREAD_GRAYSCALE)
    x0, y0, x1, y1 = box
    pad = max(20, (y1 - y0))
    crop = img[max(0, y0 - pad):y1 + pad, max(0, x0 - pad):x1 + pad]
    tmp = cache.with_suffix(".png")
    cv2.imwrite(str(tmp), crop)
    env = dict(os.environ, OMP_THREAD_LIMIT="1")
    r = subprocess.run([tool("tesseract"), str(tmp), "-", "--psm", "7", "-c",
                        "tessedit_char_whitelist=0123456789ivxlcIVXLC", "tsv"],
                       capture_output=True, text=True, env=env)
    tmp.unlink(missing_ok=True)
    best, bc = None, 0.0
    for line in r.stdout.splitlines()[1:]:
        parts = line.split("\t")
        if len(parts) >= 12 and parts[11].strip():
            t = parts[11].strip()
            c = float(parts[10]) / 100.0
            if t.isdigit() or roman_to_int(t.lower()) is not None:
                if c > bc:
                    best, bc = (t if t.isdigit() else t.lower()), c
    cache.write_text(f"{key}\n{best or ''}\t{bc}")
    return best, bc


def band_folio(image: Path, side: str, cache: Path) -> tuple[str | None, float]:
    """The page number printed in white on a dark head band ("142  9 Electronic Cash" in a grey bar): the word recognition does not read
    inverted print. The band is cut out, inverted, and the end of it where the number stands (outer end: left for a left page, right for a
    right page; both ends when the side is not known) is read as digits, in three ways that vote. (None, 0) where the page has no such band."""
    import cv2
    from ..imaging.layout import _head_band
    key = f"{file_hash(image)}:{side}:band3"
    if cache.exists():
        k, _, rest = cache.read_text().partition("\n")
        if k == key:
            t, _, c = rest.partition("\t")
            return (t or None), float(c or 0)
    img = cv2.imread(str(image), cv2.IMREAD_GRAYSCALE)
    best, bc = None, 0.0
    band = _head_band(cv2.resize(img, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)) if img is not None else None
    if band:
        H, W = img.shape
        y0, y1 = max(0, band[0] * 2 - 6), min(H, band[1] * 2 + 8)
        ends = {"L": [(0, int(0.36 * W))], "R": [(int(0.64 * W), W)]}.get(side, [(0, int(0.36 * W)), (int(0.64 * W), W)])
        for (x0, x1), outer in zip(ends, ("L", "R") if side not in ("L", "R") else (side,)):
            crop = 255 - img[y0:y1, x0:x1]
            crop = cv2.resize(crop, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
            votes: dict[str, float] = {}

            def look(pic, psm: str) -> bool:
                """The number at the outer end of the band (the first on a left page, the last on a right page) gets the confidence of this look as votes."""
                ok, png = cv2.imencode(".png", pic)
                r = subprocess.run([tool("tesseract"), "-", "-", "--psm", psm, "-c", "tessedit_char_whitelist=0123456789", "tsv"],
                                   input=png.tobytes(), capture_output=True, env=dict(os.environ, OMP_THREAD_LIMIT="1"))
                toks = []
                for line in r.stdout.decode("utf-8", "replace").splitlines()[1:]:
                    f = line.split("\t")
                    if len(f) >= 12 and re.fullmatch(r"\d{1,4}", f[11].strip()):
                        toks.append((int(f[6]), f[11].strip(), float(f[10]) / 100.0))
                if toks:
                    _, t, c = min(toks) if outer == "L" else max(toks)
                    votes[t] = votes.get(t, 0.0) + c
                return bool(toks)

            for pad in (0, 20):                        # with and without a frame: the recognition is fussy about either
                if look(cv2.copyMakeBorder(crop, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=255) if pad else crop, "7"):
                    break
            # a grey band (not near black): only what is lighter than its close surroundings, the paper above and below falls away
            big = cv2.resize(img[y0:y1, x0:x1], None, fx=2.5, fy=2.5, interpolation=cv2.INTER_CUBIC)
            light = cv2.morphologyEx(cv2.GaussianBlur(big, (3, 3), 0), cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (27, 27))).astype(np.float32)
            digits = np.clip(255 - light * 255 / max(25.0, float(np.percentile(light, 99.3))), 0, 255).astype(np.uint8)
            digits = cv2.copyMakeBorder(digits, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)
            for psm in ("7", "11"):
                look(digits, psm)
            if votes:
                t, c = max(votes.items(), key=lambda v: v[1])
                if c > bc:
                    best, bc = t, min(0.97, c)
    cache.write_text(f"{key}\n{best or ''}\t{bc}")
    return best, bc


def first_line(hocr: _Hocr, min_len: int = 3) -> str | None:
    """First meaningful line (e.g. chapter heading)."""
    _, _, W, H = hocr.page
    for ln in sorted(hocr.lines, key=lambda l: l["bbox"][1]):
        txt = " ".join(ln["words"]).strip()
        if len(txt) >= min_len and ln["bbox"][1] > H * 0.08 and not re.fullmatch(r"[\divxlc .]+", txt.lower()):
            return txt[:80]
    return None


def mean_conf(hocr: _Hocr, skip: list | None = None) -> float:
    """Mean confidence of the words; `skip` are boxes (shares of the page: x0, y0, x1, y1) of pictures: the labels of a circuit diagram
    are no measure of how well the text was read."""
    _, _, pw, ph = hocr.page
    def inside(w) -> bool:
        cx, cy = (w[2] + w[4]) / 2 / pw, (w[3] + w[5]) / 2 / ph
        return any(b[0] <= cx <= b[2] and b[1] <= cy <= b[3] for b in skip or ())
    c = [w[1] for w in hocr.words if w[0] and len(w[0]) > 1 and not inside(w)]
    return sum(c) / len(c) / 100.0 if c else 0.0


CONFUSED = {frozenset(p) for p in ("38", "58", "56", "68", "08", "69", "17", "14", "47", "23", "27", "35", "09", "49", "79", "13")}      # digits the reading mixes up


def _confusable(got: str, want: str) -> bool:
    """True if the two numbers differ in one digit only and that is a pair the reading often mixes up (3/8, 5/6, 1/7 ...): a smaller
    contradiction than a different number."""
    if len(got) != len(want):
        return False
    diff = [(a, b) for a, b in zip(got, want) if a != b]
    return len(diff) == 1 and frozenset(diff[0]) in CONFUSED


SPREAD_SKIPPED = 0.65    # what a jump over one or two double pages costs: less than two sure readings weigh, more than one misread number that is confirmed by none


def correct_labels(raw: list[tuple[str | None, float, str | None]], idx: list[int] | None = None,
                   parts: list[str] | None = None, unpaged: list[bool] | None = None) -> list[tuple[str | None, float]]:
    """Page numbers follow from the whole sequence, not from a single page.

    Printed number = running index + offset. The offset is chosen for all positions together (dynamic programming):
    - a page without a visible number (blank, chapter opener, clamp over it) still counts;
    - a single misread number does not move the offset, several agreeing ones do (pages not scanned);
    - a page flagged `unpaged` (map, plate) may be left out of the count if the numbers around it say so;
    - on double pages left numbers are even and right ones odd.

    raw: per position (ocr_label, conf, manual_label); idx: running index (a merged double page takes two).
    Returns (label, conf); conf < 0.6 -> uncertain.
    """
    n = len(raw)
    idx = idx or list(range(n))
    parts = parts or ["F"] * n
    unpaged = unpaged or [False] * n
    reads: list[tuple[int, float] | None] = []
    for lab, c, man in raw:
        val = man or lab
        reads.append((int(val), 50.0 if man else c) if val and str(val).isdigit() and (man or c >= 0.2) else None)
    # a number that stands on several pages nearby is the chapter number of a running head ("3 Cryptology" on every left page), not a page number
    for i, r in enumerate(reads):
        if r and not raw[i][2] and sum(1 for j in range(max(0, i - 12), min(n, i + 13)) if j != i and reads[j] and reads[j][0] == r[0] and idx[j] != idx[i]) >= 2:
            reads[i] = None
    # a number no neighbour confirms (a year, a figure out of a table) is not allowed to move the count
    if sum(1 for r in reads if r) >= 6:
        def confirmed(i: int) -> bool:
            near = [j for j in range(max(0, i - 8), min(n, i + 9)) if j != i and reads[j]]
            if reads[i][1] >= 50 or any(reads[j][0] - idx[j] == reads[i][0] - idx[i] for j in near):
                return True
            # two sure numbers with one or two double pages missing between them (7 and, four pages later, 13) confirm each other as well
            return reads[i][1] >= 0.9 and any(reads[j][1] >= 0.9 and (reads[j][0] - idx[j] - reads[i][0] + idx[i]) * (1 if j > i else -1) in (2, 4) for j in near)
        trusted = [r if r and confirmed(i) else None for i, r in enumerate(reads)]
        reads = trusted if any(trusted) else reads
    offsets = {r[0] - idx[i] for i, r in enumerate(reads) if r}
    if not offsets:
        return [(man or lab, 1.0 if man else c) for lab, c, man in raw]
    # an uncounted page shifts the offset down by one
    width = [max(1, idx[i + 1] - idx[i]) if i + 1 < n else 1 for i in range(n)]       # a merged double page takes two numbers; left out it takes both
    offsets |= {o - k for o in offsets for k in range(1, sum(w for w, u in zip(width, unpaged) if u) + 1)}

    def cost(i: int, off: int) -> float:
        c = 0.0
        if reads[i] and reads[i][0] - idx[i] != off:
            got, want = str(reads[i][0]), str(idx[i] + off)
            # a clamp or finger often hides a digit: "1" read where "11" is expected is hardly a contradiction
            clipped = len(got) < len(want) and (want.startswith(got) or want.endswith(got))
            leaves = reads[i][1] >= 0.95 and abs(int(want) - int(got)) in (2, 4)       # read surely, and off by whole double pages: rather a leaf that is missing than a misread digit
            c += reads[i][1] * (0.15 if clipped else 0.45 if _confusable(got, want) and not leaves else 1.0)
        if parts[i] in ("L", "R") and (idx[i] + off) % 2 != (0 if parts[i] == "L" else 1):
            c += 0.3
        return c

    change, skip = 1.5, 0.1        # leaving out a whole section of plates must be cheaper than one jump
    best = {(o, False): cost(0, o) for o in offsets}          # (offset, page left out of the count) -> cost
    back: list[dict] = [{}]
    for i in range(1, n):
        cur, ptr = {}, {}
        cheapest = min(best, key=best.get)
        for o in offsets:
            stay = min(((best[k], k) for k in ((o, False), (o, True)) if k in best), default=(1e9, None))
            halves = parts[i - 1] == "L" and parts[i] == "R" and idx[i] == idx[i - 1] + 1
            back_by = max(0, cheapest[0] - o - sum(w for w, u in zip(width, unpaged) if u))             # labels going backwards by more than the unnumbered pages allow
            jump = (best[cheapest] + change + (2.0 if halves else 0.0) + min(4.0, 0.25 * back_by), cheapest)
            if not halves and parts[i] == "L" and parts[i - 1] == "R":           # one or two whole double pages were not scanned (two leaves turned at once): the likeliest gap of all, and one that must not be counted over
                for few in (2, 4):
                    skipped = min(((best[k], k) for k in ((o - few, False), (o - few, True)) if k in best), default=None)
                    if skipped:
                        jump = min(jump, (skipped[0] + SPREAD_SKIPPED, skipped[1]), key=lambda t: t[0])
            val, prev = min(stay, jump, key=lambda t: t[0])
            cur[(o, False)], ptr[(o, False)] = val + cost(i, o), prev
            if unpaged[i] and not reads[i]:
                left = min(((best[k], k) for k in ((o + width[i], False), (o + width[i], True)) if k in best), default=None)
                if left:
                    cur[(o, True)], ptr[(o, True)] = left[0] + skip, left[1]
        best, back = cur, back + [ptr]
    state = min(best, key=best.get)
    path = [state]
    for i in range(n - 1, 0, -1):
        state = back[i][state]
        path.append(state)
    path.reverse()
    support = [bool(reads[i]) and reads[i][0] - idx[i] == path[i][0] for i in range(n)]
    out: list[tuple[str | None, float]] = []
    for i, ((off, left_out), (lab, c, man)) in enumerate(zip(path, raw)):
        num = idx[i] + off
        if man:
            out.append((man, 1.0))
        elif lab and not str(lab).isdigit() and not (any(support[j] and path[j][0] == off for j in range(max(0, i - 40), i)) and any(support[j] and path[j][0] == off for j in range(i + 1, min(n, i + 41)))):
            out.append((lab, c))                               # roman numbers of the front matter; not in the middle of a count that runs on past the page (a stray "x" read on page 454)
        elif left_out or num <= 0:
            out.append((None, 0.0))
        elif support[i]:
            out.append((str(num), max(c, 0.95)))
        else:
            before = any(support[j] and path[j][0] == off for j in range(i))
            after = any(support[j] and path[j][0] == off for j in range(i + 1, n))
            out.append((str(num), 0.9 if before and after else 0.7 if sum(support) >= 3 else 0.5))
    return _fill_gap_blocks(out, reads, idx, support, raw)


def _fill_gap_blocks(out: list, reads: list, idx: list[int], support: list[bool], raw: list) -> list:
    """Pages taken later and put at the end (or anywhere far from their place) are read by their own numbers when those numbers are the
    ones missing exactly there: 154 155 read surely at the end of the book, the sequence jumps from 153 to 156. Counting from the
    neighbours would call them 242 243, and the check would then report a gap of two and a second one at the end."""
    n = len(out)
    nums = [int(o[0]) if o[0] and str(o[0]).isdigit() else None for o in out]
    i = 0
    while i < n:
        if support[i] or not reads[i] or reads[i][1] < 0.9 or raw[i][2]:
            i += 1
            continue
        j = i
        while j + 1 < n and not support[j + 1] and (reads[j + 1] is None or raw[j + 1][2] is None):
            j += 1
        run = [k for k in range(i, j + 1)]
        seen = [k for k in run if reads[k] and reads[k][1] >= 0.9]
        offs = {reads[k][0] - idx[k] for k in seen}
        if len(seen) >= 2 and len(offs) == 1:
            off = offs.pop()
            wanted = [idx[k] + off for k in run]
            others = sorted(v for k, v in enumerate(nums) if v is not None and not i <= k <= j)
            hole = any(b - a - 1 == len(wanted) and a < wanted[0] and wanted[-1] < b and wanted == list(range(a + 1, b)) for a, b in zip(others, others[1:]))
            if hole and not set(wanted) & set(others):
                for k, w in zip(run, wanted):
                    out[k] = (str(w), 0.95 if k in seen else 0.9)
        i = j + 1
    return out


# ---------------------------------------------------------------- full text: paragraphs, hyphenation, page transitions

LIGATURES = {"\ufb01": "fi", "\ufb02": "fl", "\ufb00": "ff", "\ufb03": "ffi", "\ufb04": "ffl", "\u00ad": ""}
END_PUNCT = tuple(".!?:;»«\"”“’)]…")


def _norm(t: str) -> str:
    for a, b in LIGATURES.items():
        t = t.replace(a, b)
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    return t.strip()


def column_gap(lines: list[dict], PW: int, PH: int) -> tuple[float, float] | None:
    """x range (pixels) of a free vertical gutter between two text columns, or None for single-column pages.
    The gap lies in the middle part of the page; a few lines (title, wide figure caption) may cross it."""
    body = [l for l in lines if PH * 0.085 < l["bbox"][1] and l["bbox"][3] < PH * 0.915]
    if len(body) < 8:
        return None
    n = 100
    cover = np.zeros(n, int)
    for l in body:
        a, b = int(l["bbox"][0] / PW * n), int(l["bbox"][2] / PW * n)
        cover[max(0, a):min(n, b + 1)] += 1
    lo, hi = int(n * 0.3), int(n * 0.7)
    limit = max(1, int(len(body) * 0.12))
    best, run = None, None
    for x in range(lo, hi + 1):
        if x < hi and cover[x] <= limit:
            run = x if run is None else run
        else:
            if run is not None and (best is None or x - run > best[1] - best[0]):
                best = (run, x)
            run = None
    if not best or best[1] - best[0] < 2:
        return None
    g0, g1 = best[0] * PW / n, best[1] * PW / n
    left = sum(1 for l in body if l["bbox"][2] <= g1)
    right = sum(1 for l in body if l["bbox"][0] >= g0)
    if left < 4 or right < 4:
        return None
    return g0, g1


def reading_order(lines: list[dict], PW: int, PH: int) -> list[dict]:
    """Lines in reading order. One column: top to bottom. Two columns: block by block - full-width lines (title, running
    head, footer) separate blocks; inside a block the left column is read before the right one."""
    step = max(8, int(PH * 0.006))
    simple = sorted(lines, key=lambda l: (l["bbox"][1] // step, l["bbox"][0]))
    gap = column_gap(lines, PW, PH)
    if gap is None:
        return simple
    g0, g1 = gap
    mid = (g0 + g1) / 2
    out, block = [], []

    def flush():
        block.sort(key=lambda l: (0 if (l["bbox"][0] + l["bbox"][2]) / 2 < mid else 1, l["bbox"][1]))
        out.extend(block)
        block.clear()

    for l in sorted(lines, key=lambda l: l["bbox"][1]):
        x0, y0, x1, y1 = l["bbox"]
        wide = (x0 < g0 and x1 > g1) or y1 < PH * 0.085 or y0 > PH * 0.915
        if wide:
            flush()
            out.append(l)
        else:
            block.append(l)
    flush()
    return out


FOOTNOTE_START = re.compile(r"^\W{0,2}(\d{1,3}|\*{1,3}|†)\s*[\]\).:]?\s+\S")
FOOTNOTE_SIZE = 0.86      # footnotes are set smaller than the running text


def split_footnotes(lines: list[dict], PH: int) -> tuple[list[dict], list[dict]]:
    """(the page without its footnotes, the footnote lines): the block of small print at the foot of the page, set apart
    from the text above and starting with a number or a star."""
    body_lines = [l for l in lines if PH * 0.085 < l["bbox"][1] and l["bbox"][3] < PH * 0.93]
    if len(body_lines) < 6:
        return lines, []
    sizes = sorted(l["bbox"][3] - l["bbox"][1] for l in body_lines)
    size = sizes[int(len(sizes) * 0.7)]
    ordered = sorted(body_lines, key=lambda l: l["bbox"][1])
    start = len(ordered)
    while start > 0 and ordered[start - 1]["bbox"][3] - ordered[start - 1]["bbox"][1] <= FOOTNOTE_SIZE * size:
        start -= 1
    block = ordered[start:]
    # the block begins with its first numbered line that stands apart from what is above it
    for i, l in enumerate(block):
        above = ordered[start + i - 1] if start + i else None
        if FOOTNOTE_START.match(" ".join(l["words"])) and above is not None and l["bbox"][1] - above["bbox"][3] > 0.6 * size \
                and l["bbox"][1] > 0.5 * PH:
            notes = block[i:]
            return [x for x in lines if x not in notes], notes
    return lines, []


def footnote_paragraphs(notes: list[dict]) -> list[dict]:
    out: list[dict] = []
    for l in notes:
        text = " ".join(l["words"])
        if FOOTNOTE_START.match(text) or not out:
            out.append({"text": _norm(text), "kind": "footnote", "lines": 1, "indent": False, "y": l["bbox"][1], "box": tuple(l["bbox"])})
        else:
            last = out[-1]["text"]
            joined = last[:-1] + text if re.search(r"[A-Za-zÄÖÜäöüß]{2,}-$", last) and text[:1].islower() else last + " " + text
            bx, lb = out[-1]["box"], l["bbox"]
            out[-1].update(text=_norm(joined), lines=out[-1]["lines"] + 1,
                           box=(min(bx[0], lb[0]), min(bx[1], lb[1]), max(bx[2], lb[2]), max(bx[3], lb[3])))
    return out


def page_paragraphs(hocr: _Hocr, strip_running: bool = True, marks: dict | None = None) -> list[dict]:
    """Lines -> paragraphs of one page. Header/footer lines (folio, running head) are returned separately.

    Paragraph boundary when Tesseract reports a new paragraph, the line starts indented, or the previous line ends
    short. Returns a list of {"text", "kind": body|running, "lines": n, "indent": bool}. With `marks` (box of a word -> "i", "b" or
    "bi", see text/emphasis.py) a body paragraph also has "md": the same text with *italic* and **bold** runs.
    """
    _, _, PW, PH = hocr.page
    lines = [l for l in hocr.lines if l["words"]]
    if not lines:
        return []
    lines, notes = split_footnotes(lines, PH)
    lines = reading_order(lines, PW, PH)
    heights = sorted(l["bbox"][3] - l["bbox"][1] for l in lines)
    lh = heights[len(heights) // 2]
    x0s = sorted(l["bbox"][0] for l in lines)
    left = x0s[len(x0s) // 5]                       # typical left margin (20th percentile)
    rights = sorted(l["bbox"][2] for l in lines)
    right = rights[int(len(rights) * 0.8)]
    ragged = (rights[int(len(rights) * 0.8)] - rights[int(len(rights) * 0.2)]) > 6 * lh     # ragged setting, poem or list
    out, cur = [], None

    def line_md(l: dict) -> str:
        """The line with its italic and bold runs marked (None: nothing is marked on this page)."""
        at, ws = l.get("at", 0), hocr.words
        boxes = [tuple(ws[at + j][2:6]) if at + j < len(ws) and ws[at + j][0] == w else None for j, w in enumerate(l["words"])]
        return EM.marked(l["words"], boxes, marks)

    def flush():
        nonlocal cur
        if cur:
            out.append(cur)
            cur = None

    def beside(k: int) -> int:
        """The line this one is set against: the next one if it follows closely, else the one before."""
        for j in (k + 1, k - 1):
            if 0 <= j < len(lines) and abs(lines[j]["bbox"][1] - lines[k]["bbox"][1]) < 2.2 * lh:
                return lines[j]["bbox"][0]
        return left

    for k, l in enumerate(lines):
        x0, y0, x1, y1 = l["bbox"]
        txt = " ".join(l["words"])
        running = strip_running and ((y1 < PH * 0.085 and len(l["words"]) <= 9) or (y0 > PH * 0.915 and len(l["words"]) <= 4))
        if running:
            flush()
            out.append({"text": _norm(txt), "kind": "running", "lines": 1, "indent": False, "box": tuple(l["bbox"])})
            continue
        # indented against its neighbour, not against the page: text set beside a picture is shifted as a whole
        indent = x0 - min(left, beside(k)) > 0.9 * lh and x0 - beside(k) > 0.9 * lh
        prev = lines[k - 1] if k else None
        gap = (y0 - prev["bbox"][3]) if prev is not None else 0
        # a gap (picture, box) does not end a sentence: it goes on where a small letter follows unfinished words
        goes_on = cur is not None and txt[:1].islower() and not cur["text"].rstrip().endswith(END_PUNCT)
        new_par = cur is None or (not goes_on and (indent or gap > 0.9 * lh))
        if not ragged and not new_par and prev is not None:
            if l["par"] != prev["par"] and (prev["bbox"][2] < right - 2.2 * lh or cur["text"].rstrip().endswith(END_PUNCT)):
                new_par = True
            near = max(ln["bbox"][2] for ln in lines[max(0, k - 3): k + 2])       # the measure here: narrower beside a picture
            if prev["bbox"][2] < min(right, near) - 3.0 * lh and cur["text"].rstrip().endswith(END_PUNCT):
                new_par = True
        if new_par:
            flush()
            cur = {"text": txt, "kind": "body", "lines": 1, "indent": indent, "y": y0, "box": (x0, y0, x1, y1)}
            if marks:
                cur["md"] = line_md(l)
        else:
            t = cur["text"]
            if "md" in cur:
                lm, m = line_md(l), cur["md"]
                if re.search(r"[A-Za-zÄÖÜäöüß]{2,}[-\u00ac]$", t) and txt[:1].islower():
                    cur["md"] = re.sub(r"[-\u00ac]([\u0002\u0004]*)$", r"\1", m) + lm
                elif t.endswith(("-", "\u00ac")) and txt[:1].isupper():
                    cur["md"] = m + lm
                else:
                    cur["md"] = m + " " + lm
            if re.search(r"[A-Za-zÄÖÜäöüß]{2,}[-\u00ac]$", t) and txt[:1].islower():
                cur["text"] = t[:-1] + txt                      # resolve hyphenation (lowercase follows)
            elif t.endswith(("-", "\u00ac")) and txt[:1].isupper():
                cur["text"] = t + txt                           # hyphen stays (e.g. Baden-Württemberg)
            else:
                cur["text"] = t + " " + txt
            cur["lines"] += 1
            bx = cur["box"]
            cur["box"] = (min(bx[0], x0), min(bx[1], y0), max(bx[2], x1), max(bx[3], y1))
    flush()
    for p in out:
        p["text"] = _norm(p["text"])
        if "md" in p:                                   # only where the marks and the text still agree word for word
            md = _norm(p["md"])
            if EM.plain(md) == p["text"] and (EM.I_OPEN in md or EM.B_OPEN in md):
                p["md"] = EM.to_markdown(md)
            else:
                del p["md"]
    return out + footnote_paragraphs(notes)


LIST_LINE = re.compile(r"(?:^|\s)\d{1,4}(?:\s*(?:f\.|ff\.)|[,\-–]\s*\d{1,4})*\s*$")      # ends in page numbers or a year


def tidy_pages(pg: list, whole: list[bool], contents: dict, keys: list, all_keys: list) -> list:
    """Page paragraphs as they read best: a picture page (cover, map) as one block, and a page of the table of contents
    from the recognised entries, one line each, instead of the loose lines of title and number.

    contents: {index of the page in the book: its entries}; keys: the pages of `pg`; all_keys: every page of the book."""
    at = {all_keys[i]: found for i, found in contents.items() if found and i < len(all_keys)}
    out = []
    for (label, paras), picture, key in zip(pg, whole, keys):
        running = [p for p in paras if p["kind"] == "running"]
        if key in at:
            paras = running + [{"text": f"{'  ' * e.level}{e.title} {e.number}".rstrip(), "kind": "body", "lines": 1, "indent": False}
                               for e in at[key]]
        elif picture:
            text = " ".join(p["text"] for p in paras if p["kind"] == "body")
            paras = running + ([{"text": text, "kind": "body", "lines": 2, "indent": True}] if text else [])
        out.append((label, paras))
    return out


def reorder(paragraphs: list[dict], order: list | None) -> list[dict]:
    """The body paragraphs in the reading order set by hand (their numbers as recognised); what is not named follows in
    its own order. Heads and footnotes stay where they are."""
    if not order:
        return paragraphs
    body = [p for p in paragraphs if p["kind"] == "body"]
    named = [body[i] for i in dict.fromkeys(order) if isinstance(i, int) and 0 <= i < len(body)]
    ids = {id(p) for p in named}
    queue = iter(named + [p for p in body if id(p) not in ids])
    return [next(queue) if p["kind"] == "body" else p for p in paragraphs]


def assemble_fulltext(pages: list[tuple[str | None, list[dict]]]) -> list[dict]:
    """Pages -> continuous text. Paragraphs that run across a page break are joined.

    pages: [(folio, paragraphs of the page)]. Returns a list of {"label", "text", "kind"} (running heads as a type of their own).
    """
    result: list[dict] = []
    carry = None
    for label, paras in pages:
        body = [p for p in paras if p["kind"] == "body"]
        for idx, p in enumerate(body):
            t = p["text"]
            if idx == 0 and carry is not None and not p["indent"] and (t[:1].islower() or t[:1].isdigit()):
                prev = carry["text"]
                if re.search(r"[A-Za-zÄÖÜäöüß]{2,}[-\u00ac]$", prev):
                    carry["text"] = prev[:-1] + t
                else:
                    carry["text"] = prev + " " + t
                carry["pages"].append(label)
                continue
            carry = {"label": label, "text": t, "kind": "body", "pages": [label]}
            result.append(carry)
        if result:
            result[-1].setdefault("running", [])
        carry = result[-1] if result and result[-1]["kind"] == "body" else None
        # a paragraph only stays "open" if it does not end with punctuation
        if carry is not None and carry["text"].rstrip().endswith(END_PUNCT):
            carry = None
    return result


NUM_HEAD = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2}){0,3})\.?\s+\S")
HEAD_RATIO = 1.12            # a heading is set larger than the running text (height of a line against the median of the book's paragraphs)
CONTENTS = {"de": "Inhaltsübersicht", "en": "Contents", "es": "Contenido", "fr": "Sommaire", "ga": "Clár"}


def _depth(title: str, level: int = 0) -> int:
    """How deep a heading stands: "8" 1, "8.2" 2, "8.2.1" 3; without a number the level of the table of contents entry plus one."""
    m = re.match(r"^\s*(\d{1,2}(?:\.\d{1,2})*)", title or "")
    return len(m.group(1).split(".")) if m else level + 1


def _same_title(text: str, title: str) -> bool:
    import difflib

    def norm(x):
        return re.sub(r"[^\w]+", "", x.lower())
    a, b = norm(text), norm(title)
    return bool(b) and len(b) >= 3 and difflib.SequenceMatcher(None, a[:len(b) + 4], b).ratio() >= 0.82


def _mixed(token: str) -> bool:
    """A capital after a small letter inside a word, or a bar inside it: noise ("MOAS|YRJaQ"), not a word."""
    return bool(re.search(r"[a-zäöüß][A-ZÄÖÜ]|\|", token))


def _headlike(text: str) -> bool:
    """Whether the words after the number read like a title and not like noise: a capital, mostly letters, few one-letter bits."""
    rest = NUM_HEAD.sub("", text, count=1) if NUM_HEAD.match(text) else text
    m = re.match(r"^\s*(\d{1,2}(?:\.\d{1,2}){0,3})\.?\s+(.*)$", text)
    rest = m.group(2) if m else rest
    toks = rest.split()
    if not toks or not rest[:1].isupper() or len(toks) > 14:
        return False
    letters = sum(ch.isalpha() for ch in rest.replace(" ", ""))
    return (letters >= 0.7 * len(rest.replace(" ", "")) and sum(len(t_) <= 1 for t_ in toks) <= max(1, len(toks) // 5)
            and any(sum(ch.isalpha() for ch in t_) >= 4 for t_ in toks) and not any(_mixed(t_) for t_ in toks))


def _trim_to_title(text: str, title: str) -> str:
    """Noise in front of a heading (a bit of the head band) goes: the text starts where the title's number starts."""
    m = re.match(r"\s*(\d{1,2}(?:\.\d{1,2})*\.?)\s", title or "")
    if m:
        i = text.find(m.group(1))
        if 0 < i <= 6:
            return text[i:].strip()
    return text


CAPTION = re.compile(r"^\s*(?:(?:Abb|Tab|Fig)\.|(?:Abbildung|Tabelle|Figure|Table|Bild)\b)", re.I)      # a caption is no heading
SIZE_GAP = 0.08              # sizes of title lines closer than this (as a share of the body line) belong to one class
MAX_CLASS_SHARE = 0.12       # a size class that holds more of the paragraphs than this is not made of titles


def _titlelike(text: str) -> bool:
    """A title without a number: short, a capital or all capitals, mostly letters, no sentence end."""
    t_ = text.strip()
    toks = t_.split()
    if not toks or len(toks) > 10 or not t_[:1].isupper() or t_.endswith((".", ",", ";", ":")) and not t_.isupper():
        return False
    letters = sum(ch.isalpha() for ch in t_.replace(" ", ""))
    return (letters >= 0.85 * len(t_.replace(" ", "")) and any(sum(ch.isalpha() for ch in k) >= 4 for k in toks)
            and not any(_mixed(k) for k in toks) and sum(len(k) <= 2 for k in toks) <= max(1, len(toks) // 5))


def _classes(ratios: list[float]) -> list[list[int]]:
    """Indexes of `ratios` in size classes, the largest class first."""
    order = sorted(range(len(ratios)), key=lambda k: -ratios[k])
    out: list[list[int]] = []
    for k in order:
        if out and ratios[out[-1][-1]] - ratios[k] <= SIZE_GAP:
            out[-1].append(k)
        else:
            out.append([k])
    return out


def mark_headings(pg: list, keys: list, toc_by_key: dict | None = None, skip_keys: set | None = None, vocab: set | None = None) -> list:
    """Headings of the book as headings of the text. Three sources: a paragraph that is a table of contents entry of its page (by its words);
    a short numbered paragraph set larger than the running text ("8.2 Title"); and, for titles without a number ("EINFÜHRUNG", "Vorwort"),
    the size classes of the whole book: lines set larger than the text fall into a few sizes, the largest is the highest level. Where a
    book has such unnumbered titles above its numbered chapters (parts), the chapters stand one level lower.
    pg: [(folio, paragraphs)] with `keys` for the pages; toc_by_key: {page key: [entries with title and level]}; skip_keys: pages of the
    contents itself, whose lines are entries and not headings. vocab: the words the book reads with confidence; a title the book does not
    know (half of its longer words unknown) is recognition noise, not a title - only lines found by their look are asked, not contents entries."""
    import statistics

    def known(text: str) -> bool:
        words = [w.lower() for w in re.findall(r"[^\W\d_]{4,}", text)]
        return not vocab or len(vocab) < 300 or not words or sum(w in vocab for w in words) >= 0.5 * len(words)
    sizes = [(p["box"][3] - p["box"][1]) / max(1, p["lines"]) for _, paras in pg for p in paras if p["kind"] == "body" and p.get("box") and p["lines"] >= 3]
    body_h = statistics.median(sizes) if sizes else None
    seen: dict[str, int] = {}
    for _, paras in pg:
        for p in paras:
            seen[p["text"]] = seen.get(p["text"], 0) + 1
    found: dict[tuple[int, int], dict] = {}
    loose: list[tuple[tuple[int, int], float]] = []
    synth: dict[int, list] = {}          # contents entries whose page is known but whose title the OCR did not give back: the heading still belongs there
    for pi, ((label, paras), key) in enumerate(zip(pg, keys)):
        entries = list((toc_by_key or {}).get(key, []))
        if str(label or "").lower().startswith(("cover", "spine", "back", "flap", "foldout")) or key in (skip_keys or ()):
            continue                                                  # a cover, a spine, a flap, the contents: no headings of the text
        for qi, p in enumerate(paras):
            if not (p["kind"] == "body" and p["lines"] <= 3 and len(p["text"]) <= 120) or CAPTION.match(p["text"]):
                continue
            ratio = ((p["box"][3] - p["box"][1]) / max(1, p["lines"]) / body_h) if body_h and p.get("box") else None
            hit = next((e for e in entries if _headlike(e.title) and _same_title(p["text"], e.title)), None)
            if hit is not None:
                entries.remove(hit)
                cut = _trim_to_title(p["text"], hit.title)
                found[(pi, qi)] = {"depth": _depth(hit.title, hit.level), "text": cut[:len(hit.title) + 8].rstrip() if len(cut) > 1.3 * len(hit.title) + 8 else cut, "numbered": True}
            elif ratio and ratio >= HEAD_RATIO:
                if NUM_HEAD.match(p["text"]):
                    if _headlike(p["text"]) and known(p["text"]) and not p["text"].rstrip().endswith((",", ";", ":")) and (p["lines"] == 1 or not p["text"].rstrip().endswith(".")):
                        found[(pi, qi)] = {"depth": _depth(p["text"]), "text": p["text"], "numbered": True}
                elif _titlelike(p["text"]) and known(p["text"]) and seen.get(p["text"], 0) < 4:
                    loose.append(((pi, qi), ratio))
        left = [e for e in entries if _headlike(e.title)]
        if left:
            synth[pi] = left[:3]
    n_paras = sum(1 for _, paras in pg for p in paras if p["kind"] == "body") or 1
    ranked = 0
    for rank, members in enumerate(_classes([r for _, r in loose]), 1):
        if rank > 3 or len(members) < 2 or len(members) > max(8, MAX_CLASS_SHARE * n_paras):
            continue
        ranked += 1
        for k in members:
            (pi, qi), _ = loose[k]
            found[(pi, qi)] = {"depth": rank, "text": pg[pi][1][qi]["text"], "numbered": False}
    parts = any(not v["numbered"] and v["depth"] == 1 for v in found.values()) and any(v["numbered"] for v in found.values())
    out = []
    for pi, (label, paras) in enumerate(pg):
        new = []
        for qi, p in enumerate(paras):
            m = found.get((pi, qi))
            if m:
                depth = m["depth"] + (1 if parts and m["numbered"] else 0)
                p = dict(p, kind="heading", text=m["text"], level=min(5, depth))
            new.append(p)
        if pi in synth:                                              # from the contents: at the top of the page, before its first paragraph
            top = next((i for i, q in enumerate(new) if q["kind"] in ("body", "figure", "heading")), len(new))
            for e in reversed(synth[pi]):
                depth = _depth(e.title, e.level) + (1 if parts and NUM_HEAD.match(e.title) else 0)
                new.insert(top, {"text": e.title, "kind": "heading", "lines": 1, "indent": False, "box": None, "level": min(5, depth), "from_contents": True})
        out.append((label, new))
    return out


def _slug(text: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:48] or "part"


FOOT_NO = re.compile(r"^\(?(\d{1,3})[).]?\s+(\S.*)$", re.S)


def _footnote_tag(text: str, lines: list[str], start: int, label: str | None, taken: set[str]) -> tuple[str, str] | None:
    """A footnote that starts with its number and whose number stands (set small) behind a word on this page: the mark in the
    text becomes [^id] and (id, text without the number) is returned for the definition. None when the mark is not found: the
    note then stays a quotation at the foot of the page. A number after a capital letter (CO2) or after a space is no mark."""
    m = FOOT_NO.match(text)
    if not m:
        return None
    n = m.group(1)
    mark = re.compile(r"(?<=[a-zäöüß.,;:!?)\"\u201d\u00bb])" + n + r"(?=[\s.,;:!?)]|$)")
    for i in range(start, len(lines)):
        line = lines[i]
        if not line or line.startswith(("<", "#", ">", "[^", "*[")):
            continue
        hit = mark.search(line)
        if hit:
            tag = f"{label}-{n}" if label else n
            while tag in taken:
                tag += "x"
            taken.add(tag)
            lines[i] = line[:hit.start()] + f"[^{tag}]" + line[hit.end():]
            return tag, m.group(2).strip()
    return None


def fulltext_markdown(title: str, pages: list[tuple[str | None, list[dict]]], language: str | None = None, page_marks: bool = False, cite_key: str = "") -> str:
    """Markdown with page markers as HTML comments (<!-- Page 114 -->) and flowing paragraphs."""
    lines = [f"# {title}", ""]
    carry_open = None
    contents: list[tuple[int, str, str, str | None]] = []
    taken: set[str] = set()
    for label, paras in pages:
        lines.append(f"<!-- Page {label or '?'} -->")
        page_start = len(lines)
        if page_marks and label:                                     # also visible, to quote by: *[S. 114]* (p. in other languages)
            where = f"{'S.' if (language or 'de')[:2].lower() == 'de' else 'p.'} {label}"
            lines += [f"*[@{cite_key}, {where}]*" if cite_key else f"*[{where}]*", ""]               # with the key of the BibTeX file: a citation that Pandoc and Obsidian resolve
        body = [p for p in paras if p["kind"] in ("body", "figure", "heading")]
        run = [p["text"] for p in paras if p["kind"] == "running"]
        if run:
            lines.append(f"<!-- Header: {' | '.join(run)} -->")
        for idx, p in enumerate(body):
            t = p["text"]
            if p["kind"] == "body" and p.get("md") and p["md"].replace("*", "") == t.replace("*", ""):
                t = p["md"]                                           # with the italic and bold runs (only while it still says what the text says)
            if p["kind"] == "figure":
                lines += [t, ""]
                continue
            if p["kind"] == "heading":                                # an anchor first, so that the contents (and other texts) can link to it
                anchor = f"{_slug(t)}-{len(contents) + 1}"
                contents.append((p["level"], t, anchor, label))
                lines += [f'<a id="{anchor}"></a>', f'{"#" * (p["level"] + 1)} {t}', ""]
                carry_open = None
                continue
            # a sentence that goes on: lower case after an unfinished line (also within a page, where a slanted
            # margin looks like an indent); a number only counts as continuation across the page break
            open_end = carry_open is not None and not lines[carry_open].rstrip().endswith(END_PUNCT)
            if open_end and (t[:1].islower() or (idx == 0 and not p["indent"] and t[:1].isdigit())):
                # continuation of the last paragraph
                prev = lines[carry_open]
                if re.search(r"[A-Za-zÄÖÜäöüß]{2,}[-\u00ac]$", prev):
                    lines[carry_open] = prev[:-1] + t
                else:
                    lines[carry_open] = prev + " " + t
                continue
            entry = p["lines"] == 1 and bool(LIST_LINE.search(t))
            if entry and len(lines) > 2 and lines[-1] == "" and LIST_LINE.search(lines[-2]):
                lines[-2] += "  "                     # entries of a list stand line under line, not a paragraph apart
                lines.pop()
            lines.append(t)
            lines.append("")
            carry_open = None if entry else len(lines) - 2
        text = [p for p in body if p["kind"] == "body"]
        for note in (p for p in paras if p["kind"] == "footnote"):
            tag = _footnote_tag(note["text"], lines, page_start, label, taken)
            lines += [f"[^{tag[0]}]: {tag[1]}" if tag else f"> {note['text']}", ""]
        if text and text[-1]["text"].rstrip().endswith(END_PUNCT):
            carry_open = None
    if len(contents) >= 3:                                            # a clickable overview of the chapters at the start
        word = CONTENTS.get((language or "de")[:2].lower(), "Contents")
        top = min(c[0] for c in contents)
        block = [f"## {word}", ""] + [f"{'  ' * (lv - top)}- [{t}](#{a}){f' ({lab})' if lab else ''}" for lv, t, a, lab in contents if lv <= top + 1] + [""]
        lines[2:2] = block
    return "\n".join(lines).replace("\n\n\n", "\n\n")


# ---------------------------------------------------------------- post-correction of typical OCR confusions

_SUBS = [("y", "v"), ("v", "y"), ("rn", "m"), ("m", "rn"), ("c", "e"), ("e", "c"), ("l", "I"), ("I", "l"),
         ("0", "o"), ("o", "0"), ("1", "l"), ("l", "1"), ("5", "s"), ("s", "5"), ("ii", "ü"), ("ä", "a"), ("a", "ä"),
         ("fi", "ﬁ"), ("tl", "tt"), ("ri", "n"), ("li", "h"), ("cl", "d")]
_WORD = re.compile(r"^([^\wÄÖÜäöüß]*)(.*?)([^\wÄÖÜäöüß]*)$", re.UNICODE)


def build_vocab(hocrs) -> set[str]:
    """Vocabulary from the confidently recognised words of the document (confidence >= 92)."""
    v = set()
    for h in hocrs:
        for text, conf, *_ in h.words:
            core = _WORD.match(text).group(2)
            if conf >= 92 and len(core) >= 3 and core.isalpha():
                v.add(core.lower())
    return v


def fix_token(tok: str, conf: int, vocab: set[str], prev: str = "") -> str:
    """Conservative post-correction of one OCR word.

    Fixes typical confusions (digits read as letters, "ii" for u-umlaut, cut-off final letters). Uncertain words are
    only changed if the result occurs in the book's own vocabulary.
    """
    m = _WORD.match(tok)
    lead, core, trail = m.group(1), m.group(2), m.group(3)
    if not core:
        return tok
    t = core.replace("ı", "i")                         # a dotless i does not exist in German
    # numbers: 1000 is read as "rooo"/"Iooo"
    if re.fullmatch(r"[0-9rIlLoO]{2,}", t) and (re.search(r"\d", t) or re.search(r"[oO]{2,}", t)) and not t.isalpha() or \
       re.fullmatch(r"[rIlL]?[oO]{3,}", t):
        t = t.translate(str.maketrans({"r": "1", "I": "1", "l": "1", "L": "1", "o": "0", "O": "0"}))
    # roman numeral in the chapter head
    if prev.upper().startswith("KAPITEL") and re.fullmatch(r"[IlL|]{2,4}", t):
        t = "I" * len(t)
    low = t.lower()
    if re.search(r"[A-Za-zäöüÄÖÜß]ii[a-zäöüß]|^ii[a-zäöüß]", t) and not re.fullmatch(r"[IiLl]+", t):
        t = re.sub(r"(?<=[A-Za-zäöüÄÖÜß])ii(?=[a-zäöüß])|^ii(?=[a-zäöüß])", "ü", t)      # Wiirttemberg → Württemberg
        low = t.lower()
    elif re.match(r"^II[a-zäöüß]", t):
        t = "Ü" + t[2:]
        low = t.lower()
    if low.endswith("iy") and len(low) > 4:
        t = t[:-1] + "v"                                                           # Archiy → Archiv
        low = t.lower()
    if conf < 92 and low not in vocab and len(low) >= 4 and t.isalpha():
        for a, b in _SUBS:
            if a in low:
                cand = low.replace(a, b)
                if cand in vocab:
                    t = cand.capitalize() if core[:1].isupper() else cand
                    break
        else:
            # final letter (often cut off at the page edge)
            for a, b in (("y", "v"), ("s", "v"), ("t", "r"), ("c", "e")):
                if low.endswith(a) and (low[:-1] + b) in vocab:
                    t = (low[:-1] + b)
                    t = t.capitalize() if core[:1].isupper() else t
                    break
            else:
                # first letter: a capital T in a display face is read as I (Iruchsess → Truchsess)
                if low[0] == "i" and ("t" + low[1:]) in vocab:
                    t = "T" + low[1:]
    return lead + t + trail


FOLD_STRIP = 0.26        # share of the page width on the fold side that is read again
FOLD_STRETCH = 1.7       # a page that dives into the fold is seen edge-on: its letters are squeezed, so the strip is stretched sideways


def fold_ends(h: "_Hocr", part: str) -> list[tuple[int, int]]:
    """The words at the fold end of the full lines that were read with low confidence: [(line index, word index in the line)].
    Same lines as verify.fold_loss looks at; empty for a single page or when there are too few full lines."""
    if h is None or part not in ("L", "R"):
        return []
    width = h.page[2]
    lines = [(i, x) for i, x in enumerate(h.lines) if len(x["words"]) >= 5]
    if len(lines) < 8:
        return []
    side, end = (2, -1) if part == "L" else (0, 0)
    edge = np.percentile([x["bbox"][side] for _, x in lines], 90 if part == "L" else 10)
    full = [(i, x) for i, x in lines if abs(x["bbox"][side] - edge) < 0.04 * width]
    if len(full) < 8:
        return []
    return [(i, len(x["words"]) - 1 if end == -1 else 0) for i, x in full if x["confs"][end] < 70]


def reread_fold(h: "_Hocr", image: Path, part: str, langs: str, dpi: float, memo=None) -> int:
    """The words at the fold of a page that dives steeply: the strip along the fold is stretched sideways and read again; a word that comes
    out clearly surer replaces the old reading (in the words and the lines, so the text layer and the full text have it). Returns the number
    of words changed."""
    import tempfile

    import cv2
    ends = fold_ends(h, part)
    if not ends:
        return 0
    img = cv2.imread(str(image), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return 0
    PW = h.page[2]
    x0 = int(PW * (1 - FOLD_STRIP)) if part == "L" else 0
    x1 = PW if part == "L" else int(PW * FOLD_STRIP)
    strip = cv2.resize(img[:, x0:x1], None, fx=FOLD_STRETCH, fy=1.0, interpolation=cv2.INTER_CUBIC)

    def read() -> list:
        with tempfile.TemporaryDirectory() as tmp:
            png, base = Path(tmp) / "fold.png", Path(tmp) / "fold"
            cv2.imwrite(str(png), strip)
            _tess(png, base, langs, dpi, psm=6)
            return [list(w[:6]) for w in parse_hocr(base.with_suffix(".hocr")).words]
    words = memo.get(key("fold", strip.shape, strip.tobytes(), langs, dpi, 6), read) if memo is not None else read()        # the same strip is read once
    new = [(w[0], w[1], x0 + w[2] / FOLD_STRETCH, x0 + w[4] / FOLD_STRETCH, w[3], w[5]) for w in words if w[0].strip()]
    changed = 0
    for li, wi in sorted(ends, reverse=True):                   # from the back: replacing words shifts the ones after them
        ln = h.lines[li]
        k = ln.get("at", -1) + wi
        if ln.get("at") is None or k >= len(h.words) or h.words[k][0] != ln["words"][wi]:
            continue
        old = h.words[k]
        mid = (old[3] + old[5]) / 2
        near = [w for w in new if w[4] <= mid <= w[5] and w[3] > old[2] and w[2] < old[4] and any(c.isalnum() for c in w[0])]
        if not near:
            continue
        best = max(near, key=lambda w: w[1])
        # the old words that the new one covers: it may be one word where the first reading had broken it into pieces
        covered = [j for j, t in enumerate(ln["words"]) if h.words[ln["at"] + j][2] >= best[2] - 4 and h.words[ln["at"] + j][4] <= best[3] + 4]
        if not covered or wi not in covered:
            continue
        old_conf = sum(h.words[ln["at"] + j][1] for j in covered) / len(covered)
        if best[1] >= old_conf + 12 and best[1] >= 60:
            _replace_span(h, li, covered[0], covered[-1], best[0], best[1], (best[2], min(h.words[ln["at"] + j][3] for j in covered), best[3], max(h.words[ln["at"] + j][5] for j in covered)))
            changed += 1
    return changed


def _replace_span(h: "_Hocr", li: int, a: int, b: int, text: str, conf: int, box: tuple) -> None:
    """Words a..b of line li become one word; the flat list, the angles and the positions of the later lines follow."""
    ln = h.lines[li]
    k0, k1 = ln["at"] + a, ln["at"] + b
    h.words[k0:k1 + 1] = [(text, conf, int(box[0]), int(box[1]), int(box[2]), int(box[3]))]
    h.angles[k0:k1 + 1] = [h.angles[k0]]
    ln["words"][a:b + 1] = [text]
    ln["confs"][a:b + 1] = [conf]
    for later in h.lines[li + 1:]:
        later["at"] -= b - a


def compare_readings(a: "_Hocr", b: "_Hocr", map_b=None) -> list[list]:
    """Second opinion: two readings of the same page (the pictures may have different sizes). For every word of `a` the words of `b`
    whose centres lie inside its box are joined; where that differs from the word (ignoring case and punctuation) the pair is
    returned as [index in a, word of a, other reading]. Words nobody else read are not disagreements.
    `map_b(x, y)` turns a position on picture b (fractions) into a position on picture a when the two pictures show the page differently."""
    _, _, aw, ah = a.page
    _, _, bw, bh = b.page
    cent = [(*(map_b(c[0], c[1]) if map_b else c[:2]), w[0]) for w in b.words for c in [((w[2] + w[4]) / 2 / bw, (w[3] + w[5]) / 2 / bh)]]
    out = []
    for i, w in enumerate(a.words):
        x0, y0, x1, y1 = w[2] / aw, w[3] / ah, w[4] / aw, w[5] / ah
        inside = sorted(((cx, t) for cx, cy, t in cent if x0 <= cx <= x1 and y0 <= cy <= y1), key=lambda c: c[0])
        other = " ".join(t for _, t in inside)
        if other and _tok(other) != _tok(w[0]):
            out.append([i, w[0], other])
    return out


def apply_manual(h: _Hocr, fixes: dict) -> int:
    """Your own corrections ({"<index>": [read as, correct text, words around it]}) into h.words and h.lines, each at the word it was made for (corrections.placed);
    one whose word is not there any more does not apply. Corrected words count as sure (confidence 100)."""
    from . import corrections
    fixes = {str(i): f for i, f in corrections.placed(fixes, [w for line in h.lines for w in line["words"]]).items()} if fixes else fixes
    done = 0
    idx = 0
    for line in h.lines:
        for wi, w in enumerate(line["words"]):
            f = fixes.get(str(idx))
            if f and w == f[0]:
                line["words"][wi] = f[1]
                if idx < len(h.words):
                    h.words[idx] = (f[1], 100, *h.words[idx][2:])
                done += 1
            idx += 1
    if any(f[1] == "" for f in fixes.values() if f):                   # words taken out by hand (a paragraph edited as a whole): gone from the words and the lines
        gone = {int(i) for i, f in fixes.items() if f and f[1] == "" and int(i) < len(h.words) and h.words[int(i)][0] == ""}
        if gone:
            idx = 0
            for line in h.lines:
                n = len(line["words"])
                keep = [k for k in range(n) if idx + k not in gone]
                line["at"] = idx - sum(1 for g in gone if g < idx)
                line["words"] = [line["words"][k] for k in keep]
                if line.get("confs"):
                    line["confs"] = [line["confs"][k] for k in keep if k < len(line["confs"])]
                idx += n
            if len(h.angles) == len(h.words):
                h.angles[:] = [a for i, a in enumerate(h.angles) if i not in gone]
            h.words[:] = [w for i, w in enumerate(h.words) if i not in gone]
    return done


def apply_corrections(h: _Hocr, vocab: set[str]) -> int:
    """Correct words in h.words and h.lines in place. Returns the number of changes."""
    changed = 0
    idx = 0
    prev = ""
    for line in h.lines:
        for wi, w in enumerate(line["words"]):
            conf = h.words[idx][1] if idx < len(h.words) else 100
            new = fix_token(w, conf, vocab, prev)
            after = line["words"][wi + 1] if wi + 1 < len(line["words"]) else ""
            if new == "$" and after[:1].isdigit():
                new = "§"                            # "§ 44b" is read as a dollar sign
            if new != w:
                line["words"][wi] = new
                if idx < len(h.words):
                    h.words[idx] = (new, *h.words[idx][1:])
                changed += 1
            prev = new
            idx += 1
    return changed


# ---------------------------------------------------------------- our own invisible text layer (corrected text)

def text_layer_pdf(h: _Hocr, out: Path, dpi: float) -> None:
    """Create a PDF page containing only invisible text (word positions from hOCR, corrected text)."""
    _, _, PW, PH = h.page
    wpt, hpt = PW * 72.0 / dpi, PH * 72.0 / dpi
    k = 72.0 / dpi
    cmds = ["BT", "3 Tr"]
    from pikepdf import Pdf, Name, Dictionary
    for wi, (text, conf, x0, y0, x1, y1) in enumerate(h.words):
        try:
            t = text.encode("cp1252", errors="replace").decode("cp1252")
        except Exception:  # noqa: BLE001
            t = text
        bw = max(1.0, (x1 - x0) * k)
        bh = max(1.0, (y1 - y0) * k)
        ang = h.angles[wi] if wi < len(h.angles) else 0
        if ang in (90, 270):                                   # sideways text: the box is as wide as the text is high
            size = max(2.0, bw * 0.85)
            nat = max(0.1, 0.5 * size * max(1, len(t)))
            tz = min(400.0, max(20.0, bh / nat * 100.0))
            esc = t.encode("cp1252", errors="replace").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
            if ang == 90:                                      # reads upwards: from the bottom of the box
                tm = f"0 1 -1 0 {x1 * k - bw * 0.2:.2f} {(PH - y1) * k:.2f}"
            else:                                              # reads downwards: from the top of the box
                tm = f"0 -1 1 0 {x0 * k + bw * 0.2:.2f} {(PH - y0) * k:.2f}"
            cmds.append(f"/F1 {size:.2f} Tf {tz:.1f} Tz {tm} Tm ({esc.decode('latin-1')} ) Tj")
            continue
        size = max(2.0, bh * 0.85)
        # natural width in Helvetica ≈ 0.5*size per character -> scale horizontally so the word fits exactly
        nat = max(0.1, 0.5 * size * max(1, len(t)))
        tz = min(400.0, max(20.0, bw / nat * 100.0))
        esc = t.encode("cp1252", errors="replace").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
        cmds.append(f"/F1 {size:.2f} Tf {tz:.1f} Tz 1 0 0 1 {x0 * k:.2f} {(PH - y1) * k + bh * 0.2:.2f} Tm ({esc.decode('latin-1')} ) Tj")
    cmds.append("ET")
    pdf = Pdf.new()
    try:
        from ..output import glyphless
        font = glyphless.make(pdf)                                 # embedded, so the PDF can be an archive copy (PDF/A)
    except Exception:  # noqa: BLE001
        swallowed("ocr.glyphless")
        font = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica, Encoding=Name.WinAnsiEncoding))
    page = pdf.add_blank_page(page_size=(wpt, hpt))
    page.Resources = Dictionary(Font=Dictionary(F1=font))
    page.Contents = pdf.make_stream("\n".join(cmds).encode("latin-1", errors="replace"))
    pdf.save(out)
