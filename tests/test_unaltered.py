"""Unaltered photo scans: whatever is on the paper is still there, whatever was edited by hand is not, blacked-out areas stay black, and the files say it."""
import json
import os
import sys
from pathlib import Path

from tests import test_redact as R                                        # (sets JBS_HOME to an empty folder)

import cv2
import numpy as np

from bookscan.core.project import Project
from bookscan.imaging import pipeline as P, unaltered
from bookscan.output import handwork

bad = []


def check(name, ok, extra=""):
    print("OK  " if ok else "FAIL", name, extra)
    if not ok:
        bad.append(name)


def light():
    """Stains of every size keep their distance from the paper although one side of the page is darker."""
    for r in (12, 60, 200):
        im = np.full((1600, 1100, 3), (225, 235, 240), np.float32)
        cv2.circle(im, (550, 800), r, (160, 192, 215), -1)
        im = (im * np.linspace(0.75, 1, 1100)[None, :, None]).astype(np.uint8)
        out = unaltered.even_light(im, False).astype(float)
        gap = out[300:400, 500:600].mean() - out[795:805, 545:555].mean()
        check(f"a stain of {r} px stays", gap > 30, f"{gap:.0f}")
        check("the light is even", abs(out[100:200, 100:200].mean() - out[100:200, 900:1000].mean()) < 4)


def main():
    light()
    p = Project.create("Plain", Path(os.environ["JBS_HOME"]), layout="single")
    p.add_capture(R.page(), None, "auto", "single", {})
    pg = p.pages()[0]
    auto = dict(pg.overrides or {})
    p.set_setting("unaltered", True)
    check("the setting takes the others with it", p.settings()["paper_clean"] == "off" and p.setting("keep_original") is True and p.setting("watermark") == "off")

    def made(**over):
        p.update_page(pg.id, overrides={**auto, **over})
        res = P.run(p, progress=False)
        return res, {k: cv2.imread(res.renders[pg.key][k]) for k in ("color", "bw")}
    res, plain = made()
    for name, value in {"erase": [[0.1, 0.1, 0.6, 0.5]], "crop": [0.1, 0.1, 0.9, 0.7], "recolor": [{"rect": [0, 0, 1, 1], "mode": "ink", "color": "#c02020"}],
                        "spots": [{"pts": [[0.5, 0.4]], "r": 0.1}]}.items():
        _, now = made(**{name: value})
        check(f"{name} by hand is left out", all(now[k].shape == plain[k].shape and np.array_equal(now[k], plain[k]) for k in now))
    _, now = made(bright=1)
    check("brightness by hand counts", now["color"].mean() > plain["color"].mean() + 1)
    res, now = made(redact=[[0.2, 0.2, 0.5, 0.4]], erase=[[0.6, 0.6, 0.7, 0.7]])
    check("blacked-out areas are black in colour and in black and white", all((v.min(axis=2) == 0).mean() > (plain[k].min(axis=2) == 0).mean() + 0.02 for k, v in now.items()))
    pages = p.pages()
    said = handwork.statement(pages, res.feats)
    check("the statement names the exception", "Except pages - blacked out: 1." in said, said[-60:])
    check("the report says what was left out", "erased: 1" in "".join(handwork.report_lines(p, pages, res.feats)))
    log = handwork.history(p.root)
    check("every edit is in the log with its time", {"erase", "crop", "recolor", "spots", "bright", "redact"} <= {r["edit"] for r in log} and all(r["t"] and r["page"] == pg.key for r in log))
    p.set_setting("unaltered", False)
    check("other books name the pages edited by hand", handwork.report_lines(p, pages, res.feats)[0].startswith("- Edited by hand: pages - blacked out: 1; erased: 1"))
    handwork.forget(p.root, pg.key)
    check("blacked out for good: the lines are gone", not handwork.history(p.root))
    print("Result:", "all ok" if not bad else f"FAILED: {bad}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
