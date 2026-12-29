"""A page taken from much nearer comes out as large as the others; one whose paper alone looks larger is only brought nearer a little."""
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.imaging import layout as L  # noqa: E402

CW, CH = 1400, 2000


def feat(size=1.0, paper=None):
    s, h = size, (paper or size) * CH
    box = [200 * s, 250 * s, 1200 * s, 1750 * s]
    return {"model": {"edges": {"top": True, "bottom": True}},
            "measure": {"ptype": "text", "mode": "normal", "text_box": box, "body_box": box, "header": None, "pitch": 40 * s, "H": h, "W": CW * s}}


pages = [SimpleNamespace(key=f"s{i:06d}_L", part="L") for i in range(20)]
feats = {p.key: feat() for p in pages}
feats[pages[6].key] = feat(1.17)                    # print and paper larger: taken from nearer
feats[pages[14].key] = feat(1.0, 1.17)              # only the paper is larger: its edge was found wrong
place = L._anchor_side(pages, feats, CW, CH)
near, wrong = place[pages[6].key], place[pages[14].key]
bad = 0
for name, ok, info in [("the nearer page is brought to the size of the others", abs(near["scale"] * 1.17 - 1) < 0.01, near["scale"]),
                       ("and its column stands where theirs does", abs(near["dx"] + 200 * 1.17 * near["scale"] - (place[pages[5].key]["dx"] + 200)) < 4, near["dx"]),
                       ("a wrong paper edge does not shrink a page", wrong["scale"] >= 0.94, wrong["scale"])]:
    print("OK  " if ok else "FAIL", name, info)
    bad += not ok
sys.exit(1 if bad else 0)
