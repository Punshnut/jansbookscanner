"""Profiles: built-in data files are valid, apply cleanly, user profiles override, wrong values change nothing."""
import json
import os
import shutil
import tempfile
from pathlib import Path

tmp = Path(tempfile.mkdtemp())
os.environ["JBS_HOME"] = str(tmp)                        # before the imports: SCANS_ROOT is read at import time
from bookscan.core import profiles                       # noqa: E402
from bookscan.core.config import validate_setting        # noqa: E402
from bookscan.core.project import Project                # noqa: E402

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


try:
    names = set(profiles.all_profiles())
    check("four built-in profiles", {"reading", "research", "archive", "small"} <= names, names)
    for name, d in profiles.all_profiles().items():
        ok = all(validate_setting(k, v) is not None or v is None for k, v in d["settings"].items())
        check(f"{name}: every setting is valid", ok)
        check(f"{name}: texts in four languages", all(set(d[k]) >= {"en", "de", "es", "ga"} for k in ("title", "description")))
    check("ten profiles in two groups", len(names) >= 10 and {d["group"] for d in profiles.describe()} == {"material", "quality"}, names)
    p = Project.create("pr", base=tmp, layout="single")
    ch = profiles.apply(p, "archive")
    check("archive changes resolution and tone", p.setting("out_dpi") == 600 and p.setting("keep_paper_tone") is True and p.setting("variants") == ["color", "gray", "bw"], ch)       # quality never changes which PDFs are written
    check("applying again changes nothing", profiles.apply(p, "archive") == {})
    fresh = Project.create("pr2", base=tmp, layout="double")
    ch = profiles.apply(fresh, "sheet")
    check("material profile on an empty project sets the layout", fresh.setting("layout") == "single" and fresh.setting("auto_spine") is False and "_skipped" not in ch, ch)
    sid = fresh.start_session("manual", "single")
    import cv2
    import numpy as np
    fresh.add_capture(cv2.imencode(".jpg", np.full((40, 40, 3), 200, np.uint8))[1].tobytes(), sid, "manual", "single", {})
    ch = profiles.apply(fresh, "book")
    check("a scanned book keeps its layout", fresh.setting("layout") == "single" and ch.get("_skipped") == ["layout"] and fresh.setting("auto_spine") is True, ch)
    ch = profiles.apply(fresh, "notebook")
    check("notebook switches the text recognition off", fresh.setting("ocr") is False and fresh.setting("keep_paper_tone") is True)
    fresh.db.close()
    try:
        profiles.apply(p, "nope"); check("unknown profile raises", False)
    except KeyError:
        check("unknown profile raises", True)
    try:
        validate_setting("variants", ["pink"]); check("bad variant refused", False)
    except ValueError:
        check("bad variant refused", True)
    (tmp / "profiles").mkdir()
    (tmp / "profiles" / "reading.json").write_text(json.dumps({"title": {"en": "Mine"}, "description": {"en": "x"}, "settings": {"out_dpi": 200}}))
    mine = [d for d in profiles.describe("de") if d["name"] == "reading"][0]
    fresh2 = Project.create("series", base=tmp, layout="double")
    fresh2.set_setting("out_dpi", 500); fresh2.set_setting("keep_paper_tone", True)
    pth = profiles.save_from_project(fresh2, "series1", "material")
    nxt = Project.create("series2", base=tmp, layout="double")
    profiles.apply(nxt, "series1")
    check("a project's settings become a profile for the next volume", pth.is_file() and nxt.setting("out_dpi") == 500 and nxt.setting("keep_paper_tone") is True
          and any(d["name"] == "series1" and d["group"] == "material" for d in profiles.describe()))
    try:
        profiles.save_from_project(fresh2, "../evil"); check("a profile name with slashes is refused", False)
    except ValueError:
        check("a profile name with slashes is refused", True)
    check("own profile replaces the built-in one, English as fallback", mine["title"] == "Mine" and mine["settings"] == {"out_dpi": 200})
    p.db.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
