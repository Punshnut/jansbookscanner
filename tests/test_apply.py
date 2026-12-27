"""Take the mode and type of one page over to others."""
import shutil
import tempfile
from pathlib import Path

import cv2
import numpy as np

from bookscan.core.project import Project

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


tmp = Path(tempfile.mkdtemp())
try:
    p = Project.create("ap", base=tmp, layout="double")
    sid = p.start_session("manual", "double")
    j = cv2.imencode(".jpg", np.full((40, 40, 3), 200, np.uint8))[1].tobytes()
    for _ in range(4):
        p.add_capture(j, sid, "manual", "double", {})
    check("eight pages", len(p.pages()) == 8)

    def types():
        return [(q.overrides or {}).get("ptype") for q in p.pages()]
    pg = p.pages()[2]
    p.update_page(pg.id, overrides={"ptype": "image"})
    ch = p.apply_overrides(3, "following", ["type"])
    check("following: this page and all after it carry the type", types() == [None, None, "image", "image", "image", "image", "image", "image"] and ch == [4, 5, 6, 7, 8], (types(), ch))
    for q in p.pages():
        p.update_page(q.id, overrides={})
    p.update_page(p.pages()[0].id, overrides={"ptype": "text"})
    ch = p.apply_overrides(1, "every_other", ["type"])
    check("every other page from here", ch == [3, 5, 7] and types() == ["text", None, "text", None, "text", None, "text", None], (ch, types()))
    p.update_page(p.pages()[1].id, overrides={"ptype": "blank"})
    ch = p.apply_overrides(2, "same_side", ["type"])
    check("same side from here on", ch == [4, 6, 8] and [t for t in types()][1::2] == ["blank"] * 4, (ch, types()))
    p.set_page_mode(1, "spread")
    ch = p.apply_overrides(1, "all", ["mode"])
    check("mode: a double-page picture for every capture", all((q.overrides or {}).get("mode") == "spread" for q in p.pages()), [q.overrides for q in p.pages()][:3])
    p.set_page_mode(1, "auto")
    ch = p.apply_overrides(1, "all", ["mode"])
    check("auto takes the mode override away again", all("mode" not in (q.overrides or {}) for q in p.pages()))
    ch = p.apply_overrides(1, "selection", ["type"], [2, 5, 99])
    check("selection: only the named pages that exist", ch == [2, 5], ch)
    for q in p.pages():
        p.update_page(q.id, overrides={})
    p.update_page(p.pages()[0].id, overrides={"turn": 90, "bright": 1, "contrast": -1})
    ch = p.apply_overrides(1, "all", ["turn", "tone"])
    got = [(q.overrides or {}).get("turn") for q in p.pages()]
    check("the turn and the tone of a page go to the others", ch == [2, 3, 4, 5, 6, 7, 8] and got == [90] * 8 and (p.pages()[5].overrides or {}).get("bright") == 1, (ch, got))
    p.update_page(p.pages()[0].id, overrides={})
    ch = p.apply_overrides(1, "all", ["turn", "tone"])
    check("a page without them takes them away from the others", all(not (q.overrides or {}).get("turn") and not (q.overrides or {}).get("bright") for q in p.pages()), [q.overrides for q in p.pages()][:2])
    for bad_args in (("sideways", ["type"]), ("all", ["colour"]), ("all", [])):
        try:
            p.apply_overrides(1, *bad_args); check(f"refused: {bad_args}", False)
        except ValueError:
            check(f"refused: {bad_args}", True)
    p.db.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
