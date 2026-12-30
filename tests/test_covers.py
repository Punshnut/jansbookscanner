"""Front cover, spine and back cover find their places, however often and in whatever order they are scanned."""
import os
import sys
import tempfile
from pathlib import Path

TMP = tempfile.TemporaryDirectory()
os.environ["JBS_HOME"] = TMP.name
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from bookscan.core.project import Project  # noqa: E402
from bookscan.output import covers  # noqa: E402
from bookscan.output.export import book_order  # noqa: E402

bad = 0


def check(name, got, want):
    global bad
    bad += got != want
    print("OK  " if got == want else "FAIL", name, "" if got == want else got)


def art(seed: int) -> np.ndarray:
    """A picture with its own print: what tells one cover from another."""
    rng = np.random.default_rng(seed)
    img = np.full((900, 640, 3), (120, 70, 30), np.uint8)
    for _ in range(140):
        x, y = int(rng.integers(20, 560)), int(rng.integers(30, 870))
        cv2.putText(img, "".join(chr(int(c)) for c in rng.integers(65, 90, 4)), (x, y), cv2.FONT_HERSHEY_SIMPLEX, float(rng.uniform(0.5, 1.4)), (240, 240, 240), 2)
    return img


p = Project.create("Covers")


def capture(img, mode=None, score=50.0, layout="single"):
    ok, jpg = cv2.imencode(".jpg", img)
    cid = p.add_capture(jpg.tobytes(), None, "manual", layout, {"report": {"score": score}})[0]
    if mode:
        for page in [x for x in p.pages() if x.capture_id == cid]:
            p.update_page(page.id, overrides={"mode": mode})
    return cid


def order():
    return [(x.capture_id, (x.overrides or {}).get("cover_side")) for x in p.pages()]


front = capture(art(1), "cover", 60)                     # scanned first
pages = capture(art(7), layout="double")
back = capture(art(2), "cover", 60)
covers.arrange(p)
check("front first, back last", [c for c, _ in order()], [front, pages, pages, back])
later = capture(art(8), layout="double")                 # more pages afterwards: they belong before the back cover
covers.arrange(p)
check("later pages go before the back cover", [c for c, _ in order()], [front, pages, pages, later, later, back])
M = cv2.getRotationMatrix2D((320, 450), 2, 1.02)
better = capture(cv2.warpAffine(art(1), M, (640, 900), borderValue=(20, 20, 20)), "cover", 90)
result = covers.arrange(p)
check("a better scan of the front replaces the first", ([c for c, _ in order()][:1], result["superseded"]), ([better], [front]))
check("and the back stays the back", order()[-1], (back, "back"))
worse = capture(art(2), "cover", 10)
check("a weaker scan of the back is put aside", covers.arrange(p)["superseded"], [worse])
again = covers.arrange(p)
check("nothing moves when nothing is new", (again["changed"], again["superseded"]), (False, []))
page = next(x for x in p.pages() if x.capture_id == better)
p.update_page(page.id, overrides={**page.overrides, "cover_side": "back", "cover_side_by": "hand"})
covers.arrange(p)
check("what is said by hand stays", next(x for x in p.pages() if x.capture_id == better).overrides["cover_side"], "back")
check("the export follows the same order", book_order(p.pages())[0][-1].capture_id in (better, back), True)
p.db.close()

# bold lettering on the front looks striped to the search for barcodes: without a number that can be read it is no back cover
p = Project.create("Stripes")
code, covers._barcode = covers._barcode, lambda img: "seen"
front = capture(art(1), "cover", 60)
inner = capture(art(7), layout="double")
back = capture(art(2), "cover", 60)
covers.arrange(p)
check("stripes before the first page make no back cover", [x for x in order() if x[0] != inner], [(front, "front"), (back, "back")])
covers._barcode = code
p.db.close()
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
