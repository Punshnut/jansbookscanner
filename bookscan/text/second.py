"""Second opinion on the recognised text: the black-and-white picture of a page is read once more by Tesseract and compared with the
first reading (made on the sharpened grey page). Words the two readings disagree on are the likely mistakes."""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import ocr as O


def diff_for_page(project, page) -> list | None:
    """[[index of the word in the first reading, its text, the other reading]] or None if the page has not been read/rendered yet.

    The second reading is cached until the page is rendered again; boxes are mapped back to the flat page.
    """
    root = Path(project.root)
    prim = root / "cache" / "ocr" / f"{page.key}.hocr"
    bw = root / "cache" / "render" / f"{page.key}_bw.png"
    if not prim.is_file() or not bw.is_file():
        return None
    d2 = root / "cache" / "ocr2"
    d2.mkdir(parents=True, exist_ok=True)
    base2 = d2 / page.key
    if not base2.with_suffix(".hocr").is_file() or base2.with_suffix(".hocr").stat().st_mtime < bw.stat().st_mtime:
        O._tess(bw, base2, project.setting("ocr_langs"), float(project.setting("bw_dpi") or 600), psm=6)
    # the black-and-white picture is the page on the canvas (placed, scaled); the first reading is the flat page: map between them
    lay = json.loads((root / "cache" / "layout.json").read_text())
    place = lay["place"][page.key]
    geo = json.loads((root / "cache" / "geometry" / f"s{page.capture_id:06d}.json").read_text())
    meas = next(x for x in geo["pages"] if x.get("key") == page.key)["measure"]
    cw, ch = (place.get("canvas") or lay["canvas"])
    fw, fh = meas["W"] * place["scale"], meas["H"] * place.get("scale_y", place["scale"])
    to_flat = lambda x, y: ((x * cw - place["dx"]) / fw, (y * ch - place["dy"]) / fh)      # noqa: E731
    return O.compare_readings(O.parse_hocr(prim), O.parse_hocr(base2.with_suffix(".hocr")), to_flat)


def run_book(project, workers: int = 3, progress=None) -> dict[str, list]:
    """Second opinion for every page that has been read; the result is kept in cache/second.json (page key -> differences)."""
    pages = [p for p in project.pages() if (Path(project.root) / "cache" / "ocr" / f"{p.key}.hocr").is_file()]
    out: dict[str, list] = {}

    def one(p):
        try:
            return p.key, diff_for_page(project, p)
        except Exception:  # noqa: BLE001
            return p.key, None
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        for i, (k, d) in enumerate(ex.map(one, pages), 1):
            if d is not None:
                out[k] = d
            if progress:
                progress(i, len(pages))
    (Path(project.root) / "cache" / "second.json").write_text(json.dumps(out))
    return out
