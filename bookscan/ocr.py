"""OCR mit Tesseract (deu+eng): einmal pro flacher Seite, Ergebnis gecacht (hOCR, Text, Text-PDF)."""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from html.parser import HTMLParser
from pathlib import Path

from rich.console import Console
from rich.progress import Progress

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


def ocr_page(image: Path, out_base: Path, langs: str, dpi: float) -> Path:
    env = dict(os.environ, OMP_THREAD_LIMIT="1")
    cmd = ["tesseract", str(image), str(out_base), "-l", langs, "--dpi", str(int(round(dpi))),
           "-c", "textonly_pdf=1", "hocr", "txt", "pdf"]
    r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[-400:])
    return out_base


def run_ocr(items: list[tuple[str, Path]], ocr_dir: Path, langs: str, dpi: float, workers: int) -> dict[str, Path]:
    """items: (key, flat_image). Gibt key → Basis-Pfad (…/key ohne Endung) zurück."""
    ocr_dir.mkdir(parents=True, exist_ok=True)
    out: dict[str, Path] = {}
    todo = []
    for key, img in items:
        base = ocr_dir / key
        hp = ocr_dir / f"{key}.hash"
        h = file_hash(img) + langs
        if hp.exists() and hp.read_text() == h and base.with_suffix(".pdf").exists() and base.with_suffix(".hocr").exists():
            out[key] = base
            continue
        todo.append((key, img, base, hp, h))
    if todo:
        with ThreadPoolExecutor(workers) as ex, Progress(console=console) as prog:
            t = prog.add_task(f"Texterkennung ({langs})", total=len(todo))
            futs = {ex.submit(ocr_page, img, base, langs, dpi): (key, base, hp, h) for key, img, base, hp, h in todo}
            for fu in as_completed(futs):
                key, base, hp, h = futs[fu]
                try:
                    fu.result()
                    hp.write_text(h)
                    out[key] = base
                except Exception as e:  # noqa: BLE001
                    console.print(f"[red]OCR {key}: {e}")
                prog.advance(t)
    return out


class _Hocr(HTMLParser):
    def __init__(self):
        super().__init__()
        self.words = []          # (text, conf, x0, y0, x1, y1)
        self.page = (0, 0, 1, 1)
        self.lines = []          # (text, y0)
        self._cur = None
        self._line = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get("class", "")
        title = a.get("title", "")
        m = re.search(r"bbox (\d+) (\d+) (\d+) (\d+)", title)
        if cls == "ocr_page" and m:
            self.page = tuple(map(int, m.groups()))
        if cls in ("ocr_line", "ocr_header", "ocr_caption", "ocr_textfloat") and m:
            self._line = {"bbox": tuple(map(int, m.groups())), "words": []}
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
                if self._line is not None:
                    self._line["words"].append(self._cur[0])
            self._cur = None


def parse_hocr(path: Path) -> _Hocr:
    p = _Hocr()
    p.feed(Path(path).read_text(errors="ignore"))
    return p


def page_label_candidate(hocr: _Hocr) -> tuple[str | None, float]:
    """Gedruckte Seitenzahl aus Kopf-/Fußbereich (arabisch oder römisch) + Konfidenz 0..1."""
    _, _, W, H = hocr.page
    best, bconf = None, 0.0
    for text, conf, x0, y0, x1, y1 in hocr.words:
        t = text.strip(".,;:-–—()[]·*")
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
        c = conf / 100.0
        if c > bconf:
            best, bconf = cand, c
    return best, bconf


def folio_ocr(image: Path, box: list[int], cache: Path) -> tuple[str | None, float]:
    """Liest eine einzelne Seitenzahl gezielt aus ihrem Bereich (Tesseract übersieht einzelne Ziffern oft)."""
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
    r = subprocess.run(["tesseract", str(tmp), "-", "--psm", "7", "-c",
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


def first_line(hocr: _Hocr, min_len: int = 3) -> str | None:
    """Erste aussagekräftige Zeile (z. B. Kapitelüberschrift)."""
    _, _, W, H = hocr.page
    for ln in sorted(hocr.lines, key=lambda l: l["bbox"][1]):
        txt = " ".join(ln["words"]).strip()
        if len(txt) >= min_len and ln["bbox"][1] > H * 0.08 and not re.fullmatch(r"[\divxlc .]+", txt.lower()):
            return txt[:80]
    return None


def mean_conf(hocr: _Hocr) -> float:
    c = [w[1] for w in hocr.words if w[0] and len(w[0]) > 1]
    return sum(c) / len(c) / 100.0 if c else 0.0


def correct_labels(raw: list[tuple[str | None, float, str | None]]) -> list[tuple[str | None, float]]:
    """Plausibilisiert gedruckte Seitenzahlen über die Folge.

    raw: pro Position (ocr_label, conf, manual_label). Rückgabe: (label, conf); conf < 0.6 → unsicher.
    """
    n = len(raw)
    nums = []
    for i, (lab, c, man) in enumerate(raw):
        if man:
            nums.append((i, man, 1.0))
        elif lab and lab.isdigit():
            nums.append((i, lab, c))
    offsets = {i: int(l) - i for i, l, c in nums if c >= 0.5 and l.isdigit()}
    out = []
    for i, (lab, c, man) in enumerate(raw):
        if man:
            out.append((man, 1.0))
            continue
        win = [o for j, o in offsets.items() if abs(j - i) <= 8 and j != i]
        pred = None
        if len(win) >= 2:
            vals, counts = zip(*sorted({o: win.count(o) for o in win}.items(), key=lambda kv: -kv[1]))
            if counts[0] >= 2 and counts[0] >= 0.5 * len(win):
                pred = i + vals[0]
        if lab and not lab.isdigit():  # römisch: übernehmen
            out.append((lab, c))
        elif lab and pred is not None and int(lab) == pred:
            out.append((lab, max(c, 0.95)))
        elif pred is not None and pred > 0:
            out.append((str(pred), 0.9 if (lab is None and len(win) >= 4) else 0.5))
        elif lab:
            out.append((lab, c))
        else:
            out.append((None, 0.0))
    return out
