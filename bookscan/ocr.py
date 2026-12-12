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

from . import progress as PG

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


def _tess(image: Path, out_base: Path, langs: str, dpi: float, psm: int = 3) -> None:
    env = dict(os.environ, OMP_THREAD_LIMIT="1")
    cmd = ["tesseract", str(image), str(out_base), "-l", langs, "--dpi", str(int(round(dpi))), "--oem", "1",
           "--psm", str(psm), "-c", "textonly_pdf=1", "-c", "preserve_interword_spaces=0",
           "-c", "tessedit_write_images=0", "hocr", "txt", "pdf"]
    r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[-400:])


def _score(base: Path) -> tuple[float, int]:
    """Qualität eines OCR-Laufs: Summe (Konfidenz × Zeichen) / Zeichen, Anzahl Zeichen."""
    try:
        h = parse_hocr(base.with_suffix(".hocr"))
    except Exception:  # noqa: BLE001
        return 0.0, 0
    tot = sum(len(w[0]) for w in h.words)
    if not tot:
        return 0.0, 0
    return sum(w[1] / 100.0 * len(w[0]) for w in h.words) / tot, tot


def _variant_b(src: Path, dst: Path) -> None:
    """Zweite Fassung für schwierige Seiten: Kontrast (CLAHE), leichtes Entrauschen, Binarisierung mit weicher Kante."""
    import cv2
    import numpy as np
    g = cv2.imread(str(src), cv2.IMREAD_GRAYSCALE)
    g = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(g)
    g = cv2.fastNlMeansDenoising(g, None, 6, 7, 21)
    bw = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 41, 12)
    out = cv2.addWeighted(g, 0.35, bw, 0.65, 0)
    cv2.imwrite(str(dst), out)


def ocr_page(image: Path, out_base: Path, langs: str, dpi: float) -> Path:
    """Tesseract (LSTM) auf der Seite. Ist die Erkennung unsicher, läuft eine zweite Fassung (Kontrast/Binarisierung)
    und die bessere wird behalten. Gewählte Variante steht in <base>.variant."""
    import shutil
    _tess(image, out_base, langs, dpi)
    score, n = _score(out_base)
    variant = "A"
    if n and score < 0.93:
        b_img = out_base.with_name(out_base.name + "_b.png")
        b_base = out_base.with_name(out_base.name + "_b")
        try:
            _variant_b(image, b_img)
            _tess(b_img, b_base, langs, dpi)
            s2, n2 = _score(b_base)
            if n2 and s2 > score + 0.01 and n2 > 0.85 * n:
                for ext in (".hocr", ".txt", ".pdf"):
                    shutil.copyfile(b_base.with_suffix(ext), out_base.with_suffix(ext))
                score, variant = s2, "B"
        finally:
            for ext in (".hocr", ".txt", ".pdf"):
                b_base.with_suffix(ext).unlink(missing_ok=True)
            b_img.unlink(missing_ok=True)
    out_base.with_suffix(".variant").write_text(f"{variant} {score:.3f}")
    return out_base


def run_ocr(items: list[tuple[str, Path]], ocr_dir: Path, langs: str, dpi: float, workers: int) -> dict[str, Path]:
    """items: (key, flat_image). Gibt key → Basis-Pfad (…/key ohne Endung) zurück."""
    ocr_dir.mkdir(parents=True, exist_ok=True)
    out: dict[str, Path] = {}
    todo = []
    for key, img in items:
        base = ocr_dir / key
        hp = ocr_dir / f"{key}.hash"
        h = file_hash(img) + langs + "v2"
        if hp.exists() and hp.read_text() == h and base.with_suffix(".pdf").exists() and base.with_suffix(".hocr").exists():
            out[key] = base
            continue
        todo.append((key, img, base, hp, h))
    if todo:
        with ThreadPoolExecutor(workers) as ex, Progress(console=console) as prog:
            t = prog.add_task(f"Texterkennung ({langs})", total=len(todo))
            odone = 0
            PG.report("Texterkennung", 0, len(todo))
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
                odone += 1
                PG.report("Texterkennung", odone, len(todo))
    return out


class _Hocr(HTMLParser):
    def __init__(self):
        super().__init__()
        self.words = []          # (text, conf, x0, y0, x1, y1)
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
            self._line = {"bbox": tuple(map(int, m.groups())), "words": [], "confs": [], "par": self.pars}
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
                    self._line["confs"].append(self._cur[1])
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


def correct_labels(raw: list[tuple[str | None, float, str | None]], idx: list[int] | None = None) -> list[tuple[str | None, float]]:
    """Plausibilisiert gedruckte Seitenzahlen über die Folge.

    raw: pro Position (ocr_label, conf, manual_label). Rückgabe: (label, conf); conf < 0.6 → unsicher.
    """
    n = len(raw)
    idx = idx or list(range(n))
    nums = []
    for i, (lab, c, man) in enumerate(raw):
        if man:
            nums.append((i, man, 1.0))
        elif lab and lab.isdigit():
            nums.append((i, lab, c))
    offsets = {i: int(l) - idx[i] for i, l, c in nums if c >= 0.5 and l.isdigit()}
    out = []
    for i, (lab, c, man) in enumerate(raw):
        if man:
            out.append((man, 1.0))
            continue
        win = [o for j, o in offsets.items() if abs(idx[j] - idx[i]) <= 8 and j != i]
        pred = None
        if len(win) >= 2:
            vals, counts = zip(*sorted({o: win.count(o) for o in win}.items(), key=lambda kv: -kv[1]))
            if counts[0] >= 2 and counts[0] >= 0.5 * len(win):
                pred = idx[i] + vals[0]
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


# ---------------------------------------------------------------- Volltext: Absätze, Silbentrennung, Seitenübergänge

LIGATURES = {"\ufb01": "fi", "\ufb02": "fl", "\ufb00": "ff", "\ufb03": "ffi", "\ufb04": "ffl", "\u00ad": ""}
END_PUNCT = tuple(".!?:;»«\"”“’)]…")


def _norm(t: str) -> str:
    for a, b in LIGATURES.items():
        t = t.replace(a, b)
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    return t.strip()


def page_paragraphs(hocr: _Hocr, strip_running: bool = True) -> list[dict]:
    """Zeilen → Absätze einer Seite. Kopf-/Fußzeilen (Seitenzahl, Kolumnentitel) werden getrennt zurückgegeben.

    Absatzgrenze, wenn Tesseract einen neuen Absatz meldet, die Zeile eingerückt beginnt oder die vorige Zeile kurz
    endet. Rückgabe: Liste {"text", "kind": body|running, "lines": n, "indent": bool}.
    """
    _, _, PW, PH = hocr.page
    lines = [l for l in hocr.lines if l["words"]]
    if not lines:
        return []
    lines.sort(key=lambda l: (l["bbox"][1] // max(8, int(PH * 0.006)), l["bbox"][0]))
    # Zeilen auf gleicher Höhe (z. B. zwei Spalten) bleiben in Lesereihenfolge von Tesseract – hier einfach nach y
    heights = sorted(l["bbox"][3] - l["bbox"][1] for l in lines)
    lh = heights[len(heights) // 2]
    x0s = sorted(l["bbox"][0] for l in lines)
    left = x0s[len(x0s) // 5]                       # typischer linker Rand (20-%-Perzentil)
    rights = sorted(l["bbox"][2] for l in lines)
    right = rights[int(len(rights) * 0.8)]
    ragged = (rights[int(len(rights) * 0.8)] - rights[int(len(rights) * 0.2)]) > 6 * lh     # Flattersatz/Gedicht/Liste
    out, cur = [], None

    def flush():
        nonlocal cur
        if cur:
            out.append(cur)
            cur = None

    for k, l in enumerate(lines):
        x0, y0, x1, y1 = l["bbox"]
        txt = " ".join(l["words"])
        running = strip_running and ((y1 < PH * 0.085 and len(l["words"]) <= 9) or (y0 > PH * 0.915 and len(l["words"]) <= 4))
        if running:
            flush()
            out.append({"text": _norm(txt), "kind": "running", "lines": 1, "indent": False})
            continue
        indent = x0 - left > 0.9 * lh
        prev = lines[k - 1] if k else None
        gap = (y0 - prev["bbox"][3]) if prev is not None else 0
        new_par = cur is None or indent or gap > 0.9 * lh
        if not ragged and not new_par and prev is not None:
            if l["par"] != prev["par"] and (prev["bbox"][2] < right - 2.2 * lh or cur["text"].rstrip().endswith(END_PUNCT)):
                new_par = True
            if prev["bbox"][2] < right - 3.0 * lh and cur["text"].rstrip().endswith(END_PUNCT):
                new_par = True
        if new_par:
            flush()
            cur = {"text": txt, "kind": "body", "lines": 1, "indent": indent}
        else:
            t = cur["text"]
            if re.search(r"[A-Za-zÄÖÜäöüß]{2,}[-\u00ac]$", t) and txt[:1].islower():
                cur["text"] = t[:-1] + txt                      # Silbentrennung auflösen (Kleinschreibung folgt)
            elif t.endswith(("-", "\u00ac")) and txt[:1].isupper():
                cur["text"] = t + txt                           # Bindestrich bleibt (z. B. Baden-Württemberg)
            else:
                cur["text"] = t + " " + txt
            cur["lines"] += 1
    flush()
    for p in out:
        p["text"] = _norm(p["text"])
    return out


def assemble_fulltext(pages: list[tuple[str | None, list[dict]]]) -> list[dict]:
    """Seiten → zusammenhängender Text. Absätze, die über einen Seitenwechsel gehen, werden verbunden.

    pages: [(Seitenzahl, Absätze der Seite)]. Rückgabe: Liste {"label", "text", "kind"} (Kopfzeilen als eigener Typ).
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
        # Kopfzeile dieser Seite merken (für Marker)
        run = [p["text"] for p in paras if p["kind"] == "running"]
        if result:
            result[-1].setdefault("running", [])
        carry = result[-1] if result and result[-1]["kind"] == "body" else None
        # Absatz bleibt nur dann „offen“, wenn er nicht mit Satzzeichen endet
        if carry is not None and carry["text"].rstrip().endswith(END_PUNCT):
            carry = None
    return result


def fulltext_markdown(title: str, pages: list[tuple[str | None, list[dict]]]) -> str:
    """Markdown mit Seitenmarkern als HTML-Kommentare (<!-- Seite 114 -->) und fließenden Absätzen."""
    lines = [f"# {title}", ""]
    carry_open = None
    for label, paras in pages:
        lines.append(f"<!-- Seite {label or '?'} -->")
        body = [p for p in paras if p["kind"] == "body"]
        run = [p["text"] for p in paras if p["kind"] == "running"]
        if run:
            lines.append(f"<!-- Kopfzeile: {' | '.join(run)} -->")
        for idx, p in enumerate(body):
            t = p["text"]
            if idx == 0 and carry_open is not None and not p["indent"] and (t[:1].islower() or t[:1].isdigit()):
                # Fortsetzung des letzten Absatzes der vorigen Seite
                prev = lines[carry_open]
                if re.search(r"[A-Za-zÄÖÜäöüß]{2,}[-\u00ac]$", prev):
                    lines[carry_open] = prev[:-1] + t
                else:
                    lines[carry_open] = prev + " " + t
                continue
            lines.append(t)
            lines.append("")
            carry_open = len(lines) - 2
        if body and body[-1]["text"].rstrip().endswith(END_PUNCT):
            carry_open = None
    return "\n".join(lines).replace("\n\n\n", "\n\n")


# ---------------------------------------------------------------- Nachkorrektur typischer OCR-Verwechslungen

_SUBS = [("y", "v"), ("v", "y"), ("rn", "m"), ("m", "rn"), ("c", "e"), ("e", "c"), ("l", "I"), ("I", "l"),
         ("0", "o"), ("o", "0"), ("1", "l"), ("l", "1"), ("5", "s"), ("s", "5"), ("ii", "ü"), ("ä", "a"), ("a", "ä"),
         ("fi", "ﬁ"), ("tl", "tt"), ("ri", "n"), ("li", "h"), ("cl", "d")]
_WORD = re.compile(r"^([^\wÄÖÜäöüß]*)(.*?)([^\wÄÖÜäöüß]*)$", re.UNICODE)


def build_vocab(hocrs) -> set[str]:
    """Wortschatz aus sicher erkannten Wörtern des Dokuments (Konfidenz ≥ 92)."""
    v = set()
    for h in hocrs:
        for text, conf, *_ in h.words:
            core = _WORD.match(text).group(2)
            if conf >= 92 and len(core) >= 3 and core.isalpha():
                v.add(core.lower())
    return v


def fix_token(tok: str, conf: int, vocab: set[str], prev: str = "") -> str:
    m = _WORD.match(tok)
    lead, core, trail = m.group(1), m.group(2), m.group(3)
    if not core:
        return tok
    t = core.replace("ı", "i")                         # punktloses i gibt es im Deutschen nicht
    # Zahlen: 1000 wird als „rooo“/„Iooo“ gelesen
    if re.fullmatch(r"[0-9rIlLoO]{2,}", t) and (re.search(r"\d", t) or re.search(r"[oO]{2,}", t)) and not t.isalpha() or \
       re.fullmatch(r"[rIlL]?[oO]{3,}", t):
        t = t.translate(str.maketrans({"r": "1", "I": "1", "l": "1", "L": "1", "o": "0", "O": "0"}))
    # römische Zahl im Kapitelkopf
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
            # Endbuchstabe (häufig am Seitenrand abgeschnitten)
            for a, b in (("y", "v"), ("s", "v"), ("t", "r"), ("c", "e")):
                if low.endswith(a) and (low[:-1] + b) in vocab:
                    t = (low[:-1] + b)
                    t = t.capitalize() if core[:1].isupper() else t
                    break
    return lead + t + trail


def apply_corrections(h: _Hocr, vocab: set[str]) -> int:
    """Korrigiert Wörter in h.words und h.lines in-place. Gibt die Zahl der Änderungen zurück."""
    changed = 0
    idx = 0
    prev = ""
    for line in h.lines:
        for wi, w in enumerate(line["words"]):
            conf = h.words[idx][1] if idx < len(h.words) else 100
            new = fix_token(w, conf, vocab, prev)
            if new != w:
                line["words"][wi] = new
                if idx < len(h.words):
                    h.words[idx] = (new, *h.words[idx][1:])
                changed += 1
            prev = new
            idx += 1
    return changed


# ---------------------------------------------------------------- eigene, unsichtbare Textebene (korrigierter Text)

def text_layer_pdf(h: _Hocr, out: Path, dpi: float) -> None:
    """Erzeugt eine PDF-Seite nur mit unsichtbarem Text (Wortpositionen aus hOCR, korrigierter Text)."""
    import pikepdf
    _, _, PW, PH = h.page
    wpt, hpt = PW * 72.0 / dpi, PH * 72.0 / dpi
    k = 72.0 / dpi
    cmds = ["BT", "3 Tr"]
    from pikepdf import Pdf, Name, Dictionary, Array
    for text, conf, x0, y0, x1, y1 in h.words:
        try:
            t = text.encode("cp1252", errors="replace").decode("cp1252")
        except Exception:  # noqa: BLE001
            t = text
        bw = max(1.0, (x1 - x0) * k)
        bh = max(1.0, (y1 - y0) * k)
        size = max(2.0, bh * 0.85)
        # natürliche Breite in Helvetica ≈ 0.5·size pro Zeichen → horizontal skalieren, damit das Wort exakt passt
        nat = max(0.1, 0.5 * size * max(1, len(t)))
        tz = min(400.0, max(20.0, bw / nat * 100.0))
        esc = t.encode("cp1252", errors="replace").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
        cmds.append(f"/F1 {size:.2f} Tf {tz:.1f} Tz 1 0 0 1 {x0 * k:.2f} {(PH - y1) * k + bh * 0.2:.2f} Tm ({esc.decode('latin-1')} ) Tj")
    cmds.append("ET")
    pdf = Pdf.new()
    font = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica, Encoding=Name.WinAnsiEncoding))
    page = pdf.add_blank_page(page_size=(wpt, hpt))
    page.Resources = Dictionary(Font=Dictionary(F1=font))
    page.Contents = pdf.make_stream("\n".join(cmds).encode("latin-1", errors="replace"))
    pdf.save(out)
