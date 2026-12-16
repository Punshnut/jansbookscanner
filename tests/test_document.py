"""The document profile: A4 sheets lying a little askew on a dark mat come out straight, in the right shape, all kept."""
import json
import os
import shutil
import tempfile
from pathlib import Path

tmp = Path(tempfile.mkdtemp())
os.environ["JBS_HOME"] = str(tmp / "Scans")
os.environ["JBS_NO_UPDATE_CHECK"] = "1"
import cv2                                    # noqa: E402
import numpy as np                            # noqa: E402
import pikepdf                                # noqa: E402

from bookscan.capture import importer         # noqa: E402
from bookscan.core import profiles            # noqa: E402
from bookscan.core.project import Project     # noqa: E402
from bookscan.output.export import export     # noqa: E402

A4 = (1240, 1754)          # 210 x 297 mm
bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


def photo(angle: float) -> np.ndarray:
    """A form-like sheet, turned by `angle` degrees, on a dark table."""
    sheet = np.full((A4[1], A4[0], 3), (236, 240, 242), np.uint8)
    cv2.putText(sheet, "Antrag auf Akteneinsicht", (110, 170), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (30, 30, 30), 4)
    for row in range(26):
        cv2.putText(sheet, "Die Akte liegt im Landesarchiv und wird dort gelesen", (110, 290 + row * 52), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (40, 40, 40), 2)
    table = np.full((2448, 3264, 3), (28, 30, 34), np.uint8)
    table[300:300 + A4[1], 1000:1000 + A4[0]] = sheet
    rot = cv2.getRotationMatrix2D((1000 + A4[0] / 2, 300 + A4[1] / 2), angle, 1.0)
    return cv2.warpAffine(table, rot, (3264, 2448), borderValue=(28, 30, 34))


def main() -> int:
    try:
        src = tmp / "in"
        src.mkdir(parents=True)
        for i, angle in enumerate((2.5, -3.0, 1.0), 1):
            cv2.imwrite(str(src / f"{i}.jpg"), photo(angle), [cv2.IMWRITE_JPEG_QUALITY, 95])
        p = Project.create("doc", base=tmp / "Scans", layout="single")
        profiles.apply(p, "document")
        plan = importer.plan(p, [str(src)], "single", "name")
        importer.run(p, plan["items"], "single", True)
        check("three look-alike sheets stay three pages", len(p.pages()) == 3, len(p.pages()))
        out = export(p, variants=["gray"], ocr=False, flipbook=False)
        feats = [x for f in sorted((p.root / "cache" / "geometry").glob("s*.json")) for x in json.loads(f.read_text())["pages"]]
        shapes = [x["measure"]["H"] / x["measure"]["W"] for x in feats if x.get("ok")]
        check("every sheet was found", len(shapes) == 3, len(shapes))
        check("the sheets keep the A4 shape within 3 %", all(abs(r / (297 / 210) - 1) < 0.03 for r in shapes), [round(r, 3) for r in shapes])
        skew = []
        for x in feats:
            g = cv2.cvtColor(cv2.imread(x["flat"]), cv2.COLOR_BGR2GRAY)
            ys, xs = np.nonzero(g[:int(g.shape[0] * 0.14)] < 110)          # the heading line
            skew.append(abs(float(np.degrees(np.arctan(np.polyfit(xs, ys, 1)[0])))) if len(xs) > 500 else 99.0)
        check("the text lines are level (under 0.5 degrees)", all(s < 0.5 for s in skew), [round(s, 2) for s in skew])
        with pikepdf.open(out["gray"]) as pdf:
            check("one PDF page per sheet", len(pdf.pages) == 3)
        p.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("Result:", "all ok" if not bad else f"{bad} failed")
    return 1 if bad else 0


if __name__ == "__main__":                    # the worker processes import this file again
    raise SystemExit(main())
