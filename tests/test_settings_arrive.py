"""Every setting of the output, and the type of a page set by hand, reaches the finished picture of a page that was already made, and taking it back does too."""
import os
import sys
from pathlib import Path

from tests import test_redact as R                                        # (sets JBS_HOME to an empty folder)

import cv2
import numpy as np

from bookscan.core.config import DEFAULTS
from bookscan.core.project import Project
from bookscan.imaging import pipeline as P
from bookscan.output import stale

VALUES = {"out_dpi": 200, "bw_dpi": 300, "jpeg_out": 60, "denoise": 9, "sharpen": 3.0, "bw_method": "otsu", "keep_paper_tone": True, "keep_original": True, "unaltered": True,
          "paper_clean": "strong", "crop_to": "paper"}
ELSEWHERE = {"own_page_sizes", "paper_texture", "ocr", "ocr_langs", "notes_in_pdf", "reading_direction", "pdfa", "volume_pages", "skip_empty_pages"}      # not in the picture of an ordinary page: fold-outs, filled places, text, PDF


def page() -> bytes:
    """The sheet of test_redact on tinted, grainy paper with a stain and pale marks from the other side."""
    img = cv2.imdecode(np.frombuffer(R.page(), np.uint8), cv2.IMREAD_COLOR).astype(np.float32)
    sheet = img.mean(axis=2) > 200
    img[sheet] *= (0.90, 0.97, 1.0)
    cv2.circle(img, (1700, 1600), 40, (170, 195, 208), -1)
    for x in range(800, 1500, 60):
        cv2.rectangle(img, (x, 1500), (x + 30, 1530), (190, 205, 212), -1)
    img += np.random.default_rng(1).normal(0, 5, img.shape)
    return cv2.imencode(".jpg", np.clip(img, 0, 255).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tobytes()


def main():
    ok = set(stale.OUTPUT) == set(VALUES) | ELSEWHERE
    print("OK  " if ok else "FAIL", "every output setting is listed here", sorted(set(stale.OUTPUT) ^ (set(VALUES) | ELSEWHERE)))
    p = Project.create("Arrive", Path(os.environ["JBS_HOME"]), layout="single")
    p.add_capture(page(), None, "auto", "single", {})
    pid, auto = p.pages()[0].id, dict(p.pages()[0].overrides or {})

    def made():
        r = P.run(p, progress=False).renders[p.pages()[0].key]
        return {k: Path(r[k]).read_bytes() for k in ("color", "bw")}

    plain = made()
    m = P.run(p, progress=False).feats[p.pages()[0].key]["measure"]
    print("the page is taken for", m["mode"], m["ptype"], m.get("mode_reason"))
    for name, value in VALUES.items():
        p.set_setting(name, value)
        there = made() != plain
        p.set_setting(name, DEFAULTS[name])
        back = made() == plain
        print("OK  " if there and back else "FAIL", name, "" if there and back else f"arrives: {there}, taken back: {back}")
        ok &= there and back
    for kind in ("mode", "ptype"):
        p.update_page(pid, overrides={**auto, kind: {"mode": "fullbleed", "ptype": "image"}[kind]})
        there = made() != plain
        p.update_page(pid, overrides=auto)
        back = made() == plain
        print("OK  " if there and back else "FAIL", f"{kind} of the page", "" if there and back else f"arrives: {there}, taken back: {back}")
        ok &= there and back
    print("Result:", "all ok" if ok else "FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
