"""Single pictures by hand (space bar without a scan): each one is taken and it ends, whatever is on it. A shiny or colourful cover used to keep the scan open,
and the next press counted as a second shot of the same page (2026-12-29)."""
import os
import tempfile
import time

import cv2
import numpy as np

TMP = tempfile.mkdtemp(prefix="jbs-test-")
os.environ["JBS_HOME"] = TMP
PIC = os.path.join(TMP, "cover.jpg")
os.environ["JBS_FAKE_CAMERA"] = PIC
from bookscan.capture import engine as E  # noqa: E402
from bookscan.core.project import Project  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


def cover(x, y, text):
    img = np.full((2000, 2700, 3), 25, np.uint8)
    cv2.rectangle(img, (700, 150), (2000, 1850), (30, 30, 205), -1)
    cv2.putText(img, text, (800, 600), cv2.FONT_HERSHEY_DUPLEX, 4, (240, 240, 240), 10)
    light = np.zeros(img.shape[:2], np.float32)
    cv2.circle(light, (x, y), 190, 1.0, -1)
    light = cv2.GaussianBlur(light, (0, 0), 30)[..., None]
    return (img * (1 - light) + 255 * light).astype(np.uint8)


def single(p, img, kind="page"):
    cv2.imwrite(PIC, img)
    eng = E.ScanEngine(E.CameraHub(), p, once=True)
    eng.kind = kind
    eng.start()
    end = time.time() + 12
    while eng.running and time.time() < end:
        time.sleep(0.05)
    left = eng.running
    if left:
        eng.stop()
        time.sleep(1)
    return not left, eng


shots = [cover(1300, 1000, "FRONT"), cover(1500, 1300, "FRONT"), cover(1200, 900, "BACK"), cover(1500, 1400, "BACK")]
check("the pictures shine as the real ones do", all(max(E.glare_share(s, "double").values()) >= E.GLARE_WORTH_IT for s in shots))
p = Project.create("Singles")
done = [single(p, s) for s in shots]
check("each ends by itself, nothing is asked for", all(d[0] and d[1].shift_pending is None for d in done), [(d[0], d[1].shift_pending, d[1].status) for d in done])
check("four presses, four pictures", len({pg.capture_id for pg in p.pages()}) == 4, len(p.pages()))
check("none was joined to another", not any({"stitch", "stitch_into", "glare_with"} & set(pg.overrides or {}) for pg in p.pages()))
ended, eng = single(p, shots[0], "cover")
check("a cover chosen by hand still asks for the second shot", not ended and eng.event is not None)
p.db.close()
print("Result:", "all ok" if ok else "FAILED")
raise SystemExit(not ok)
