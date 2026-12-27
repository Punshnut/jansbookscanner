"""Takes out of a page's recognised text what the recognition only thought it saw: letters read into pictures, covers,
ornaments and dirt. Works on the hOCR structure, so the PDF text layer and every text file get the same words."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from ..core import codeversion as CV
from ..core.memo import Memo, file_mark, key
from ..imaging.figures import figure_mask

SURE_IN_PICTURE = 80      # inside a printed picture (map, portrait with names) only words read this surely stay
SURE_ON_PICTURE_PAGE = 55 # covers, plates, maps: the whole page is picture, and place names on a map are read less surely
HOPELESS = 40             # below this a word only stays if it looks like one
WORDLIKE = re.compile(r"^[^\w]*([A-Za-zÄÖÜäöüßÀ-ÿ]{2,}|\d{1,4}|[IVXLC]{1,6}|[aAIoOà])[^\w]*$")
VOWEL = re.compile(r"[aeiouäöüyAEIOUÄÖÜY]")


def looks_like_word(text: str) -> bool:
    core = text.strip("„“»«\"'()[]{}.,;:!?-–—…")
    if not core:
        return False
    if any(c.isdigit() for c in core):
        return True
    return bool(WORDLIKE.match(core)) and (len(core) <= 2 or bool(VOWEL.search(core)))


@lru_cache(maxsize=1)
def _mask_code() -> str:
    return CV.version(Path(__file__).resolve().parent.parent / "imaging" / "figures.py", ["figure_mask"])


def picture_mask(flat_path: str, size: tuple[int, int], memo: Memo | None = None) -> np.ndarray | None:
    """Where pictures are printed on the page, in the coordinates of the recognised text (width, height). With a memo a page that is known to have none is not
    looked at again until its picture or the code changes."""
    if memo is not None and Path(flat_path).is_file():
        made = []

        def look() -> bool:
            made.append(picture_mask(flat_path, size))
            return made[0] is not None
        some = memo.get(key("picture_mask", _mask_code(), file_mark(flat_path)), look, keep_empty=True)
        return made[0] if made else picture_mask(flat_path, size) if some else None
    img = cv2.imread(flat_path)
    if img is None:
        return None
    mask = figure_mask(img)
    return cv2.resize(mask, size, interpolation=cv2.INTER_NEAREST) > 0 if mask.any() else None


def keep_word(text: str, conf: float, inside_picture: bool, picture_page: bool) -> bool:
    punct = not any(c.isalnum() for c in text)
    if picture_page:
        return not punct and conf >= SURE_ON_PICTURE_PAGE and looks_like_word(text) and len(text) > 2
    if inside_picture:
        return conf >= SURE_IN_PICTURE and looks_like_word(text)
    if punct:                                                # a dash or quote mark inside the text is fine, a stroke of dirt not
        return conf >= HOPELESS and len(text) <= 3 and all(c in "-–—.,;:!?…»«„“\"'()&§%/*+=" for c in text)
    return conf >= HOPELESS or looks_like_word(text)


def clean(hocr, mask: np.ndarray | None = None, picture_page: bool = False) -> int:
    """Removes the words that are not to be believed from hocr.words and hocr.lines (and lines that are left empty or
    are mostly litter). Returns how many words went."""
    dropped: set[int] = set()
    k = 0
    for line in hocr.lines:
        n = len(line["words"])
        items = hocr.words[k:k + n]
        kept = []
        for j, (text, conf, x0, y0, x1, y1) in enumerate(items):
            cy, cx = min(int((y0 + y1) / 2), mask.shape[0] - 1) if mask is not None else 0, min(int((x0 + x1) / 2), mask.shape[1] - 1) if mask is not None else 0
            inside = mask is not None and bool(mask[cy, cx])
            if keep_word(text, conf, inside, picture_page):
                kept.append(j)
        # a line that is mostly litter goes as a whole: the few survivors in it are chance finds
        words = [items[j] for j in range(n)]
        litter = n >= 3 and len(kept) < 0.5 * n and sum(w[1] for w in words) / n < 60
        for j in range(n):
            if litter or j not in kept:
                dropped.add(k + j)
        if "confs" in line:
            line["confs"] = [c for j, c in enumerate(line["confs"]) if k + j not in dropped]
        line["words"] = [w for j, w in enumerate(line["words"]) if k + j not in dropped]
        k += n
    hocr.words = [w for i, w in enumerate(hocr.words) if i not in dropped]
    hocr.lines = [ln for ln in hocr.lines if ln["words"]]
    return len(dropped)
