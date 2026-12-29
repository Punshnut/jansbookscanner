"""The pictures of a book in its text: numbered once, book-wide, and named where they stand.

In the Markdown (and so in the plain text and the EPUB) a framed block takes the picture's place: its number, its caption
and the words that can clearly be read inside it. Those words leave the running text, which goes on around the picture.
In the PDF they stay where they are printed (searchable), and the number is added to the text layer at the picture."""
from __future__ import annotations

import copy
import tempfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from ..core import progress as PG
from ..core.log import swallowed
from ..core.project import is_named
from ..core import codeversion as CV
from ..core.memo import Memo, file_mark, key
from ..output.figures_out import boxes_of, caption_lines, drawings_of, litter, own_number, sliver
from .clean_read import looks_like_word
from .ocr import _tess, parse_hocr

WORDS = {"de": ("Abbildung", "Text in der Abbildung"), "en": ("Figure", "Text in the figure"), "es": ("Figura", "Texto en la figura"),
         "fr": ("Figure", "Texte dans la figure"), "it": ("Figura", "Testo nella figura"), "ga": ("Fíor", "Téacs san fhíor")}


PLURAL = {"de": "Abbildungen", "en": "Figures", "es": "Figuras", "fr": "Figures", "it": "Figure", "ga": "Fíorú"}


# a sheet that folds out has no page number: its place in the book is said by the page it follows
FOLDOUT = {"de": ("Ausklappseite nach Seite {n}", "Ausklappseite am Anfang"), "en": ("Fold-out after page {n}", "Fold-out at the front"),
           "es": ("Desplegable tras la página {n}", "Desplegable al principio"), "fr": ("Dépliant après la page {n}", "Dépliant en tête du livre"),
           "it": ("Pieghevole dopo la pagina {n}", "Pieghevole all'inizio"), "ga": ("Leathanach infhillte tar éis leathanach {n}", "Leathanach infhillte ag an tús")}


def place_foldouts(pages: list, labels: list, figures: dict, language: str | None) -> None:
    """The caption of a fold-out names its place, before what is printed there as a caption. (After the pages have their numbers.)"""
    after, front = FOLDOUT.get(str(language or "de")[:2].lower(), FOLDOUT["en"])
    last = None
    for p, (label, _) in zip(pages, labels):
        if (p.overrides or {}).get("mode") != "foldout":
            last = label if label and not is_named(label) else last
            continue
        for fig in figures.get(p.key, []):
            place = after.format(n=last) if last else front
            fig.caption = f"{fig.caption} ({place})" if fig.caption else place


@dataclass
class Figure:
    number: int
    page: str                   # page key
    box: tuple                  # on the recognised page (hOCR coordinates)
    share: tuple                # the same as shares of the page: x0, y0, x1, y1
    flat: str                   # the page picture it is cut from
    caption: str = ""
    words: str = ""
    part: str = ""              # "Cover" | "Spine" | "Back": a part around the pages, without a number
    lines: tuple = ()           # the lines of the caption, which leave the running text
    own: str = ""               # the number the book itself gives it ("Abb. 3")


# the parts around the pages are not numbered among the figures: they are what they are
OUTER = {"de": {"Cover": "Umschlag vorne", "Spine": "Buchrücken", "Back": "Umschlag hinten", "text": "Text darauf"},
         "en": {"Cover": "Front cover", "Spine": "Spine", "Back": "Back cover", "text": "Text on it"},
         "es": {"Cover": "Cubierta", "Spine": "Lomo", "Back": "Contracubierta", "text": "Texto"},
         "fr": {"Cover": "Couverture", "Spine": "Dos", "Back": "Quatrième de couverture", "text": "Texte"},
         "it": {"Cover": "Copertina", "Spine": "Dorso", "Back": "Quarta di copertina", "text": "Testo"},
         "ga": {"Cover": "Clúdach tosaigh", "Spine": "Droim", "Back": "Clúdach cúil", "text": "Téacs air"}}


def outer_names(language: str | None) -> dict[str, str]:
    return OUTER.get(str(language or "de")[:2].lower(), OUTER["en"])


def title_of(fig: Figure, language: str | None) -> str:
    return outer_names(language)[fig.part] if fig.part else f"{names(language)[0]} {fig.number}"


def names(language: str | None) -> tuple[str, str]:
    return WORDS.get(str(language or "de")[:2].lower(), WORDS["en"])


def _inside(box, x, y) -> bool:
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


def _line_text(line: dict) -> str:
    return " ".join(line["words"])


CLEARLY = 75              # confidence from which a word read inside a picture is believed
ZOOM_TO = 1800            # a small picture is enlarged to this width before it is read


def read_inside(img: np.ndarray, box: tuple, scale: tuple, hocr, langs: str, memo: Memo | None = None) -> int:
    """A second reading of one picture alone (the reading of the whole page passes over most of what is in it): clearly
    read words are added to the page's text at their places. box: on the page picture; scale: page picture -> hOCR."""
    crop = img[box[1]:box[3], box[0]:box[2]]
    zoom = min(3.0, max(1.0, ZOOM_TO / max(1, crop.shape[1])))
    gray = cv2.resize(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
    # as it is, and with each spot judged against its surroundings: print on a toned ground or a label is lost otherwise
    local = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 61, 12)
    return sum(_read_into(picture, box, zoom, scale, hocr, langs, memo or Memo(None)) for picture in (gray, local))


def _sparse_text(picture: np.ndarray, langs: str) -> dict | None:
    with tempfile.TemporaryDirectory() as tmp:
        probe = Path(tmp) / "figure.png"
        cv2.imwrite(str(probe), picture)
        try:
            _tess(probe, Path(tmp) / "read", langs, 300, psm=11)                  # sparse text, wherever it stands
            found = parse_hocr(Path(tmp) / "read.hocr")
        except Exception:  # noqa: BLE001
            swallowed("figures_text.read_inside")
            return None
    return {"words": [list(w) for w in found.words], "lines": [len(line["words"]) for line in found.lines]}


def _read_into(picture: np.ndarray, box: tuple, zoom: float, scale: tuple, hocr, langs: str, memo: Memo) -> int:
    found = memo.get(key("figure", picture.shape, picture.tobytes(), langs), lambda: _sparse_text(picture, langs))
    if not found:
        return 0

    def place(x, y):
        return (box[0] + x / zoom) * scale[0], (box[1] + y / zoom) * scale[1]

    have = [(w[2], w[3], w[4], w[5]) for w in hocr.words]
    said = [(str(w[0]).lower(), (w[2] + w[4]) / 2, (w[3] + w[5]) / 2, max(w[4] - w[2], w[5] - w[3])) for w in hocr.words]
    added, k = 0, 0
    for count in found["lines"]:
        items = found["words"][k:k + count]
        k += count
        new = []
        for text, conf, x0, y0, x1, y1 in items:
            text = text.strip("@®©°•*|<>~^_")                    # map symbols and dots read as signs
            (a, b), (c, d) = place(x0, y0), place(x1, y1)
            cx, cy = (a + c) / 2, (b + d) / 2
            if conf >= CLEARLY and (len(text) > 3 or (len(text) == 3 and conf >= 90)) and looks_like_word(text) and not any(_inside(h, cx, cy) for h in have) \
                    and not any(t == text.lower() and abs(cx - x) < 0.6 * big and abs(cy - y) < 0.6 * big for t, x, y, big in said):
                new.append((text, conf, int(a), int(b), int(c), int(d)))
        if new:
            hocr.words.extend(new)
            hocr.lines.append({"bbox": (min(w[2] for w in new), min(w[3] for w in new), max(w[4] for w in new), max(w[5] for w in new)),
                               "words": [w[0] for w in new], "confs": [w[1] for w in new], "par": -1})
            added += len(new)
    return added


@lru_cache(maxsize=1)
def _boxes_code() -> str:
    return CV.version(Path(__file__).resolve().parent.parent / "output" / "figures_out.py", ["boxes_of", "drawings_of", "litter", "sliver"]) + "1"      # 1: _look below


def _look(img, h) -> dict:
    """The pictures printed on a page of text, as {"size": [W, H], "boxes": [...]}."""
    H, W = img.shape[:2]
    _, _, PW, PH = h.page
    boxes = boxes_of(img)
    sure = [(w[2] * W / PW, w[3] * H / PH, w[4] * W / PW, w[5] * H / PH) for w in h.words if w[1] >= 60]
    boxes = sorted(boxes + drawings_of(img, sure, boxes), key=lambda b: (b[1], b[0]))
    boxes = [b for b in boxes if not litter(img[b[1]:b[3], b[0]:b[2]]) and not sliver(b, (W, H))]        # a rest of the underlay, a hand or the rim of the neighbouring picture is no picture
    return {"size": [W, H], "boxes": [[int(v) for v in b] for b in boxes]}


def _blacked_out(share: tuple, rects: list) -> bool:
    """A blacked-out area is no picture of the book: it gets no number, no place in the list and no word in the text layer."""
    size = max(1e-9, (share[2] - share[0]) * (share[3] - share[1]))
    return any(max(0.0, min(share[2], c) - max(share[0], a)) * max(0.0, min(share[3], d) - max(share[1], b)) > 0.5 * size for a, b, c, d in rects)


def find(pages: list, hocrs: dict, feats: dict, langs: str = "", outer: dict | None = None, memo: Memo | None = None) -> dict[str, list[Figure]]:
    """pages: the pages of the book in order. Every printed picture gets the next number; the cover parts named in
    outer ({page key: "Cover" | "Spine" | "Back"}) are listed by name and not counted."""
    out: dict[str, list[Figure]] = {}
    number = 0
    for n, p in enumerate(pages):
        PG.report("Text and page numbers", n, len(pages))
        h, f = hocrs.get(p.key), feats.get(p.key)
        if h is None or not f or not f.get("flat"):
            continue
        if not Path(f["flat"]).is_file():
            continue
        _, _, PW, PH = h.page
        part = (outer or {}).get(p.key, "")
        if f["measure"].get("mode_reason") == "flap":          # text on a coloured ground: it stands in the full text, not in a list of pictures
            continue
        whole = bool(part) or (f["measure"].get("mode") in ("fullbleed", "spread") and not f["measure"].get("sheet"))          # a cover, map or plate: the page is the picture
        look, own = None, (memo or Memo(None)).page(p.key)
        if not whole:                                  # the page picture is opened only where it has not been looked at yet, or has pictures to read
            name = key("figures", _boxes_code(), file_mark(f["flat"]), [PW, PH], [[int(v) for v in w[2:6]] for w in h.words if w[1] >= 60])
            look = own.get(name, lambda: (lambda im: None if im is None else _look(im, h))(cv2.imread(f["flat"])))
            if look is None or not look["boxes"]:
                continue
        img = cv2.imread(f["flat"])
        if img is None:
            continue
        H, W = img.shape[:2]
        boxes = [(0, 0, W, H)] if whole else [tuple(b) for b in look["boxes"]]
        for box in boxes:
            share = (box[0] / W, box[1] / H, box[2] / W, box[3] / H)
            if not whole and _blacked_out(share, (getattr(p, "overrides", None) or {}).get("redact") or []):
                continue
            on_text = (share[0] * PW, share[1] * PH, share[2] * PW, share[3] * PH)
            number += 0 if part else 1
            fig = Figure(0 if part else number, p.key, on_text, share, f["flat"], part=part)
            if langs:
                read_inside(img, box, (PW / W, PH / H), h, langs, own)
            fig.lines = () if part else tuple(caption_lines([(_line_text(ln), ln["bbox"]) for ln in h.lines], on_text, PH))
            fig.caption = " ".join(fig.lines)
            fig.own = own_number(fig.caption)
            inside = [w[0] for w in h.words if _inside(on_text, (w[2] + w[4]) / 2, (w[3] + w[5]) / 2) and w[0] not in fig.caption.split()]
            fig.words = " · ".join(_phrases(h, on_text, fig.lines)) if inside else ""
            out.setdefault(p.key, []).append(fig)
    return out


def _phrases(h, box, caption: tuple) -> list[str]:
    """The text in a picture line by line, as it is grouped there (a label of two words stays together)."""
    found = []
    for ln in h.lines:
        x0, y0, x1, y1 = ln["bbox"]
        if _inside(box, (x0 + x1) / 2, (y0 + y1) / 2) and _line_text(ln) not in caption:
            found.append(" ".join(w.strip("@®©°•*|<>~^_") for w in ln["words"]).strip())
    return [t for t in found if t]


def without(hocr, figures: list[Figure]):
    """The page as running text sees it: without the words inside its pictures and without their captions."""
    if not figures:
        return hocr
    out = copy.copy(hocr)
    captions = {line for f in figures for line in f.lines}

    def stays(ln):
        x0, y0, x1, y1 = ln["bbox"]
        return _line_text(ln) not in captions and not any(_inside(f.box, (x0 + x1) / 2, (y0 + y1) / 2) for f in figures)

    out.lines = [ln for ln in hocr.lines if stays(ln)]
    return out


def block(fig: Figure, language: str | None) -> str:
    inside = outer_names(language)["text"] if fig.part else names(language)[1]
    lines = [f"> **{title_of(fig, language)}**" + (f" - {fig.caption}" if fig.caption else "")]
    if fig.words:
        lines.append(f"> {inside}: {fig.words}")
    return "  \n".join(lines)


def insert(paragraphs: list[dict], figures: list[Figure], language: str | None) -> list[dict]:
    """Puts the block of each picture before the first paragraph that starts below its upper edge."""
    out = list(paragraphs)
    for fig in figures:
        entry = {"text": block(fig, language), "kind": "figure", "lines": 2, "indent": False, "y": fig.box[1], "obj": fig}
        at = next((i for i, p in enumerate(out) if p["kind"] != "running" and p.get("y", 0) > fig.box[1]), len(out))
        out.insert(at, entry)
    return out


def label_layer(hocr, figures: list[Figure], language: str | None):
    """Adds "[Abbildung 3]" to the invisible text of the PDF, in the corner of each picture."""
    size = max(20, int(hocr.page[3] * 0.012))
    for fig in figures:
        x, y = int(fig.box[0]) + 2, int(fig.box[1]) + 2
        label = f"[{title_of(fig, language)}]"
        hocr.words.append((label, 100, x, y, x + size * len(label) // 2, y + size))
