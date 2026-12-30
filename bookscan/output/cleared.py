"""What was blacked out must be gone from everything made before - at once - and the next export proves that it stayed away.

`purge` runs the moment an area is blacked out: finished files, page pictures, recognised text and remembered readings of this page go. What
belongs to other pages stays, so that the files are made again quickly. `verify` runs at the end of an export: it opens the new PDFs and looks
whether the areas are black and no text lies under them. The words themselves are never noted anywhere, neither here nor in the record."""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import cv2
import numpy as np

from ..core.log import swallowed
from ..core.memo import Memo
from ..imaging.redact import blacken, remember
from ..core import copies as COPIES
from ..core import finished as FIN

WAITING = "cleared.json"            # the pages whose blacking out removed the finished files; gone when they are made again
PARTS = "pages.json"                # beside the PDF blocks: which pages each of them holds
RECORD = "redact_check.json"
DARK = 60                           # a blacked-out area is at most this bright on average (JPEG and scaling soften the edge)


def redacted(pages: list) -> list:
    return [p for p in pages if (p.overrides or {}).get("redact")]


# ---------------------------------------------------------------- PDF blocks and the pages in them
def part_pages(parts_dir: Path) -> dict[str, list[str]]:
    try:
        d = json.loads((parts_dir / PARTS).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def note_parts(parts_dir: Path, blocks: dict[str, list[str]]) -> None:
    """Notes the pages of the blocks in use and of those still lying there."""
    known = {n: k for n, k in {**part_pages(parts_dir), **blocks}.items() if (parts_dir / n).is_file()}
    tmp = parts_dir / (PARTS + ".tmp")
    tmp.write_text(json.dumps(known), encoding="utf-8")
    tmp.replace(parts_dir / PARTS)


def drop_parts(root: Path, keys: set[str]) -> int:
    """Removes the blocks that hold one of these pages, and every block of which that is not known."""
    parts, n = Path(root) / "cache" / "pdfparts", 0
    known = part_pages(parts)
    for f in parts.glob("*"):
        if f.name != PARTS and (f.name not in known or keys & set(known[f.name])):
            f.unlink(missing_ok=True)
            n += 1
    return n


# ---------------------------------------------------------------- blacked out: away with what was made before
def clear_files(root: Path, name: str, keys: set[str]) -> list[str]:
    """The finished files of the book (they can all be made again) and the PDF blocks with these pages. Other files and a saved project
    archive (.jbs) stay. Returns the names removed."""
    gone = []
    for f in sorted(FIN.folder(root).glob("*")):
        if not f.name.startswith((f"{name}.", f"{name}_")) or f.suffix == ".jbs":
            continue
        shutil.rmtree(f) if f.is_dir() else f.unlink()
        gone.append(f.name)
    drop_parts(root, keys)
    shutil.rmtree(Path(root) / "cache" / "pdfchunks", ignore_errors=True)
    return gone


def purge(root: Path, name: str, key: str, rects: list, raw: str = "", export_dir: str = "") -> list[str]:
    """Takes what is to be blacked out off every derived file at once, not only at the next export: the straightened page is painted over, and
    whatever was made from it before (renderings, recognised text, previews, finished files, also the copies in the export folder) is removed.
    The raw picture stays, it is what brings the page back if the area is removed. Returns what went."""
    root, gone = Path(root), []
    cache = root / "cache"
    for flat in (cache / "processed" / f"{key}_flat.jpg", cache / "processed" / "prior" / f"{key}_flat.jpg"):
        if flat.is_file():
            blacken(flat, rects)
    remember(root, key, cache / "processed" / f"{key}_flat.jpg")            # the areas are found again by it if the page comes out differently one day
    old = [f for d in ("ocr", "render", "preview", "emphasis", "reflow", "thumbs") for f in (cache / d).glob(f"{key}[._]*")]
    old += [cache / f"{n}.json" for n in ("science", "toc", "figures", "outline", "qr")]        # lists with words of all pages: made again by the next check or export
    old += [root / "debug" / n for n in ("overlay.jpg", "flipbook.mp4", "flipbook.txt")]
    if raw:
        old.append(root / "debug" / f"{Path(raw).stem}_geo.jpg")       # the analysis picture shows the page as it was taken
    for f in old:
        if f.is_file():
            f.unlink()
            gone.append(f.name)
    Memo(cache / "reads").forget(key)
    made = clear_files(root, name, {key})
    gone += made
    gone += COPIES.clear(root, name, export_dir)
    if made or waiting(root) or FIN.away(root):        # (files on a disk that is not connected go before the next export writes there)
        wait_for(root, {key})
    return gone


def waiting(root: Path) -> list[str]:
    """Pages whose blacking out took the finished files away: until the next export the book has none."""
    try:
        return list(json.loads((Path(root) / "cache" / WAITING).read_text(encoding="utf-8"))["pages"])
    except (OSError, ValueError, KeyError, TypeError):
        return []


def wait_for(root: Path, keys: set[str]) -> None:
    f = Path(root) / "cache" / WAITING
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"pages": sorted({*waiting(root), *keys})}), encoding="utf-8")


def done(root: Path) -> None:
    (Path(root) / "cache" / WAITING).unlink(missing_ok=True)


# ---------------------------------------------------------------- the proof
def _rect_on_page(entry: dict, rect: list, canvas, dpi: float) -> tuple[float, float, float, float]:
    """Area (shares of the straightened page) -> (left, bottom, right, top) in points on its PDF page."""
    from .export import _page_rect
    llx, lly, w, h = _page_rect(entry, canvas, dpi)
    x0, y0, x1, y1 = rect
    return llx + x0 * w, lly + (1 - y1) * h, llx + x1 * w, lly + (1 - y0) * h


def _look(page, box: tuple) -> tuple[bool, bool]:
    """(black, free of text) for one area of an open PDF page; the outermost edge is left out, there the area is blended with the paper."""
    W, H = page.get_size()
    x0, y0, x1, y1 = max(0.0, box[0]), max(0.0, box[1]), min(W, box[2]), min(H, box[3])
    if x1 - x0 < 2 or y1 - y0 < 2:                                      # cut off with the margin: not on the page at all
        return True, True
    ex, ey = min(2.0, (x1 - x0) / 4), min(2.0, (y1 - y0) / 4)
    x0, y0, x1, y1 = x0 + ex, y0 + ey, x1 - ex, y1 - ey
    text = page.get_textpage()
    words = "".join(c for c in text.get_text_bounded(x0, y0, x1, y1) if c.isalnum())
    text.close()
    zoom = 1.5
    img = page.render(scale=zoom, grayscale=True).to_numpy()
    img = img[..., 0] if img.ndim == 3 else img
    part = img[int((H - y1) * zoom):max(int((H - y1) * zoom) + 1, int((H - y0) * zoom)), int(x0 * zoom):max(int(x0 * zoom) + 1, int(x1 * zoom))]
    return bool(part.size == 0 or float(np.mean(part)) <= DARK), len(words) < 2


def verify(project, pages: list, entries: list, canvas, dpi: float, pdfs: dict[str, Path], empty: set[int] = frozenset()) -> dict | None:
    """Opens every new PDF and looks at each blacked-out area. {areas, pages, files, doubt: [{pos, file, why}]}, kept as a record; None for a
    book without such areas. empty: positions of the pages the files leave out."""
    marked = [(i, p) for i, p in enumerate(pages) if (p.overrides or {}).get("redact")]
    if not marked:
        (project.root / "cache" / RECORD).unlink(missing_ok=True)
        return None
    import pypdfium2 as pdfium
    doubt, files = [], []
    for f in pdfs.values():
        doc = None
        try:
            doc = pdfium.PdfDocument(str(f))
            files.append(Path(f).name)
            for i, p in marked:
                page = doc[i - sum(k < i for k in empty)]
                for rect in p.overrides["redact"]:
                    black, clear = _look(page, _rect_on_page(entries[i], rect, canvas, dpi))
                    if not (black and clear):
                        doubt.append({"pos": i + 1, "file": Path(f).name, "why": "text" if not clear else "picture"})
                page.close()
        except Exception:  # noqa: BLE001 - what could not be looked at is not confirmed
            swallowed("cleared.verify")
            doubt.append({"pos": 0, "file": Path(f).name, "why": "unread"})
        finally:
            if doc is not None:
                doc.close()
    out = {"at": time.strftime("%Y-%m-%d %H:%M"), "areas": sum(len(p.overrides["redact"]) for _, p in marked), "pages": len(marked), "files": files, "doubt": doubt}
    (project.root / "cache" / RECORD).write_text(json.dumps(out), encoding="utf-8")
    return out


def record(root: Path) -> dict | None:
    try:
        return json.loads((Path(root) / "cache" / RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
