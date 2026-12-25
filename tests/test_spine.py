"""Book spine: found in real captures, both ends tracked with spoken-style guidance, stitched, placed in the book.
Run: python -m tests.test_spine
"""
from __future__ import annotations
# The fixtures are real photographs and stay private (not in the public repository): without them this test has nothing to look at.
import sys as _sys
from pathlib import Path as _Path
if not (_Path(__file__).resolve().parent / "fixtures").is_dir():
    print("SKIP: tests/fixtures (real photos, kept private) is not in this checkout")
    _sys.exit(0)

import os
import tempfile
from pathlib import Path

import cv2

os.environ.setdefault("JBS_HOME", tempfile.mkdtemp(prefix="jbs-spine-"))

from bookscan.capture.engine import CameraHub, ScanEngine      # noqa: E402
from bookscan.core.project import Project                      # noqa: E402
from bookscan.imaging import spine as S                        # noqa: E402
from bookscan.output.export import book_order                  # noqa: E402

FIX = Path(__file__).parent / "fixtures"
BAD: list[str] = []


def check(name: str, ok: bool):
    print(("OK   " if ok else "FAIL ") + name)
    if not ok:
        BAD.append(name)


def main() -> int:
    img = {n: cv2.imread(str(FIX / "spine" / f"{n}.jpg")) for n in ("full", "bot", "top", "tilt")}
    for name, a in img.items():
        q = S.standing_spine(a)
        strip = S.flatten_spine(a, q) if q is not None else a
        check(f"{name}: spine found, tall and narrow ({strip.shape[1]}x{strip.shape[0]})", q is not None and strip.shape[0] > 4 * strip.shape[1])
    check("an open book is not a spine", S.standing_spine(cv2.imread(str(FIX / "gutter" / "text10.jpg"))) is None)
    covers = sorted((FIX.parent.parent / "internal" / "samples" / "123").glob("s00000[12]_*[0-9].jpg")) if (FIX.parent.parent / "internal").exists() else []
    for f in covers:                                              # local only (copyrighted book): a closed book lying flat is no spine
        check(f"flat cover {f.name[:7]} is not taken for a spine", S.standing_spine(cv2.imread(str(f))) is None)
    one, two = S.stitch_spine([img["full"]]), S.stitch_spine([img["full"], img["bot"]])
    check(f"two shots give a longer spine ({one.shape[0] / one.shape[1]:.1f} -> {two.shape[0] / two.shape[1]:.1f})",
          two.shape[0] / two.shape[1] > 1.04 * one.shape[0] / one.shape[1])

    p = Project.create("Spine", Path(os.environ["JBS_HOME"]), layout="double")
    e = ScanEngine(CameraHub(), p, mode="manual")
    e.sid = p.start_session("manual", "double")
    e._save(img["full"], None)                                   # recognised, but only suggested: saved as a normal page first
    check("a standing spine is suggested, not switched to silently", (e.suggest or {}).get("kind") == "spine" and not e.shift_pending
          and p.pages()[0].overrides.get("mode") is None)
    e.answer_suggestion(True)                                    # the user clicks "as spine"
    e._run_actions()
    pg = p.pages()
    check("accepted: stored as one spine page", len(pg) == 1 and pg[0].overrides.get("mode") == "spine" and e.pages_total == 1)
    check("asks for the missing upper end", (e.shift_pending or {}).get("step") == "upper")
    e._save(img["top"], None)
    check("then for the lower end", (e.shift_pending or {}).get("step") in ("lower", "glare"))
    e._save(img["bot"], None)
    check("both ends seen", e.shift_pending is None or e.shift_pending["step"] == "glare")
    check("further shots made no pages", len(p.pages()) == 1 and len(p.pages()[0].overrides["glare_with"]) == 2)
    check("back to normal pages, camera refocuses", e.kind == "page" and e.refocus)

    class Page:
        def __init__(self, key, mode=None):
            self.key, self.overrides = key, {"mode": mode} if mode else {}
    order, names = book_order([Page("front", "cover"), Page("p1"), Page("spine", "spine"), Page("p2"), Page("back", "cover")])
    check("order: front cover, pages, spine, back cover", [x.key for x in order] == ["front", "p1", "p2", "spine", "back"])
    check("outer parts are named, not numbered", names == {"front": "Cover", "spine": "Spine", "back": "Back"})
    print("Result:", "all ok" if not BAD else f"{len(BAD)} failures")
    return 1 if BAD else 0


if __name__ == "__main__":
    raise SystemExit(main())
