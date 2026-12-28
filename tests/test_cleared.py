"""Blacked out: gone from everything at once, the work done for the other pages stays, the book says that files are missing, and the export proves the result."""
import os
import sys
from pathlib import Path

from tests import test_redact as R                                        # (sets JBS_HOME to an empty folder)

import cv2
import numpy as np

from bookscan.core.project import Project
from bookscan.output import cleared as C, export as E, stale

ok = True
SECRET = R.SECRET


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


def holding(root: Path) -> list[str]:
    """Files of the project, apart from the raw picture and the database, in which the word can be read."""
    out = []
    for f in sorted(root.rglob("*")):
        if f.is_file() and "raw" not in f.relative_to(root).parts and not f.name.startswith("project.") and f.suffix not in (".jpg", ".png", ".npz", ".npy"):
            try:
                t = R.text_of(f).lower()
            except Exception:  # noqa: BLE001
                t = f.read_bytes().decode("latin1").lower()
            if SECRET.lower() in t or SECRET.encode("utf-16-be").hex() in t:
                out.append(str(f.relative_to(root)))
    return out


def second_page():
    img = np.full((2000, 2600, 3), 40, np.uint8)
    cv2.rectangle(img, (600, 150), (2000, 1850), (232, 236, 238), -1)
    for i, line in enumerate(["Next day the wind had turned", "and nobody went to the quay.", "The old man stayed at home", "and mended his nets by the fire.", "Later the children came in", "and asked him for a story."]):
        cv2.putText(img, line, (720, 450 + 150 * i), cv2.FONT_HERSHEY_COMPLEX, 1.9, (25, 25, 25), 4, cv2.LINE_AA)
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tobytes()


def main():
    p = Project.create("Quay", Path(os.environ["JBS_HOME"]), layout="single")
    p.add_capture(R.page(), None, "auto", "single", {})
    p.add_capture(second_page(), None, "auto", "single", {})
    E.export(p, variants=("color", "bw"), flipbook=False)
    root = p.root
    check("exported: nothing is missing in the files", not stale.changes(p), stale.changes(p))
    check("the word is in files before (otherwise the test proves nothing)", any(f.startswith("cache/ocr") for f in holding(root)) and any(f.startswith("pdf/") for f in holding(root)))
    a, b = p.pages()
    held = C.part_pages(root / "cache" / "pdfparts")
    check("the PDF blocks know their pages", held and all(k in ([a.key], [b.key], [a.key, b.key]) for k in held.values()), held)

    # an edit while an export runs is not in its files
    real = E._correct_text

    def edited(*args, **kw):
        p.update_page(p.pages()[1].id, overrides={**(p.pages()[1].overrides or {}), "bright": 1})
        return real(*args, **kw)
    E._correct_text = edited
    E.export(p, variants=("color", "bw"), flipbook=False)
    E._correct_text = real
    check("an edit made during an export still counts as missing", [(c["kind"], c["positions"]) for c in stale.changes(p)] == [("bright", [2])], stale.changes(p))
    p.update_page(p.pages()[1].id, overrides={k: v for k, v in p.pages()[1].overrides.items() if k != "bright"})
    for name, value in (("recolor", [{"rect": [0, 0, 1, 1]}]), ("tilt", 1.5), ("spots", [{"pts": [[0, 0]]}]), ("retype", [{"index": 1}])):
        was = p.pages()[1].overrides or {}
        p.update_page(b.id, overrides={**was, name: value})
        check(f"the list of changes knows: {name}", [c["kind"] for c in stale.changes(p)] == [name], stale.changes(p))
        p.update_page(b.id, overrides=was)

    # blacked out, as the interface does it
    flat = cv2.imread(str(root / "cache" / "processed" / f"{a.key}_flat.jpg"), 0)
    h, w = flat.shape
    rows = np.nonzero((flat < 120).sum(axis=1) > 0.02 * w)[0]
    line = np.split(rows, np.nonzero(np.diff(rows) > 5)[0] + 1)[3]
    rect = [0.0, (line[0] - 15) / h, 1.0, (line[-1] + 15) / h]
    reads = {f for f in (root / "cache" / "reads").rglob("*.json") if f.parent.name == b.key}
    p.update_page(a.id, overrides={**(a.overrides or {}), "redact": [rect]})
    C.purge(root, p.name, a.key, [rect], a.file)
    check("at once: the word is in no file of the project", not holding(root), holding(root))
    check("the finished files are gone", not list((root / "pdf").glob("Quay*")))
    check("text, picture and readings of the other page stay", (root / "cache" / "ocr" / f"{b.key}.hocr").is_file() and (root / "cache" / "render" / f"{b.key}_color.jpg").is_file() and all(f.is_file() for f in reads))
    by = stale.by_group(p)
    check("the book says that its files have to be made again, and why", all({"kind": "redact", "positions": [1]} in by[g] for g in stale.GROUPS), by)

    E.export(p, variants=("color", "bw"), flipbook=False)
    rec = C.record(root)
    check("the export looked at the area in every PDF", rec and rec["areas"] == 1 and len(rec["files"]) == 2 and not rec["doubt"], rec)
    check("afterwards nothing is missing and nobody waits", not stale.changes(p) and not C.waiting(root))
    check("and the word came back nowhere", not holding(root), holding(root))

    # the look finds what is not black, and text below a black area
    pages = p.pages()
    entries = [{"place": {"dx": 0, "dy": 0, "scale": 1.0}, "flat_size": (595 * 4, 842 * 4)}]
    from PIL import Image
    white = root / "white.pdf"
    Image.new("RGB", (595, 842), "white").save(white, resolution=72)
    seen = C.verify(p, pages[:1], entries, (595 * 4, 842 * 4), 72 * 4, {"color": white})
    check("an area that is not black is not confirmed", [d["why"] for d in seen["doubt"]] == ["picture"], seen)
    print("Result:", "all ok" if ok else "FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
