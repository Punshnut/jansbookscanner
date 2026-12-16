"""Import of existing pictures: plan (statuses), run (captures, order, same page by content, byte-exact JPEG)."""
import shutil
import tempfile
from pathlib import Path

import cv2
import numpy as np

from bookscan.capture import importer as I
from bookscan.core.project import Project

bad = 0


def check(name, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), name, "" if ok else detail)
    bad += not ok


def page(seed, w=1600, h=1200):
    """Synthetic picture with random words; the seed makes each page distinct."""
    rng = np.random.default_rng(seed)
    img = np.full((h, w, 3), 235, np.uint8)
    for _ in range(260):
        x, y = int(rng.integers(40, w - 120)), int(rng.integers(40, h - 40))
        cv2.putText(img, "".join(rng.choice(list("abcdefghnoprstu"), 7)), (x, y), cv2.FONT_HERSHEY_SIMPLEX, float(rng.uniform(.6, 1.3)), (30, 30, 30), 2)
    return img


tmp = Path(tempfile.mkdtemp())
try:
    src = tmp / "photos"
    src.mkdir()
    a, b = page(1), page(2)
    cv2.imwrite(str(src / "IMG_10.jpg"), b)
    cv2.imwrite(str(src / "IMG_2.jpg"), a)
    cv2.imwrite(str(src / "IMG_3.jpg"), cv2.GaussianBlur(a, (3, 3), 0))        # the same page again
    shutil.copy(src / "IMG_2.jpg", src / "zcopy.jpg")                          # the same file again
    cv2.imwrite(str(src / "tiny.jpg"), a[:200, :300])
    (src / "broken.jpg").write_bytes(b"not a picture")
    cv2.imwrite(str(src / "portrait.png"), page(3, 900, 1300))
    p = Project.create("imp", base=tmp / "proj", layout="double")
    pl = I.plan(p, [src], "auto", "name")
    st = {i["name"]: i["status"] for i in pl["items"]}
    check("natural order (2 before 10)", [i["name"] for i in pl["items"] if i["name"].startswith("IMG_")] == ["IMG_2.jpg", "IMG_3.jpg", "IMG_10.jpg"])
    check("tiny and broken files are flagged", st["tiny.jpg"] == "small" and st["broken.jpg"] == "unreadable")
    check("same file twice is a copy", "copy" in st.values())
    check("layout by shape", {i["name"]: i["layout"] for i in pl["items"]}["IMG_2.jpg"] == "double" and {i["name"]: i["layout"] for i in pl["items"]}["portrait.png"] == "single")
    res = I.run(p, pl["items"], "auto", True)
    check("same page by content is left out", len(res["same_page"]) == 1 and res["same_page"][0]["name"] in ("IMG_3.jpg",), )
    check("imported the rest (IMG_2, IMG_10, portrait)", res["imported"] == 3)
    check("pages created (2+2+1)", len(p.pages()) == 5)
    again = I.plan(p, [src], "auto", "name")
    check("a second plan sees what is imported", sum(1 for i in again["items"] if i["status"] == "imported") >= 3)
    row = p.db.execute("SELECT file FROM captures ORDER BY id LIMIT 1").fetchone()
    check("jpeg stored byte for byte", (p.root / row[0]).read_bytes() == (src / "IMG_2.jpg").read_bytes())
    # ---- other sources: 16 bit gray PNG, CMYK JPEG, RGBA PNG, multi-page TIFF, PDF of a scanner app
    from PIL import Image
    import img2pdf
    other = tmp / "other"
    other.mkdir()
    g = cv2.cvtColor(page(11), cv2.COLOR_BGR2GRAY)
    cv2.imwrite(str(other / "gray16.png"), g.astype(np.uint16) * 257)
    Image.fromarray(cv2.cvtColor(page(12), cv2.COLOR_BGR2RGB)).convert("CMYK").save(other / "cmyk.jpg")
    rgba = cv2.cvtColor(page(13), cv2.COLOR_BGR2BGRA)
    cv2.imwrite(str(other / "alpha.png"), rgba)
    t1, t2 = (Image.fromarray(cv2.cvtColor(page(s_), cv2.COLOR_BGR2RGB)) for s_ in (14, 15))
    t1.save(other / "two.tif", save_all=True, append_images=[t2])
    cv2.imwrite(str(other / "app1.jpg"), page(16, 1000, 1400))
    cv2.imwrite(str(other / "app2.jpg"), page(17, 1000, 1400))
    (other / "app.pdf").write_bytes(img2pdf.convert([str(other / "app1.jpg"), str(other / "app2.jpg")]))
    (other / "app1.jpg").unlink()
    (other / "app2.jpg").unlink()
    q = Project.create("imp2", base=tmp / "proj", layout="double")
    pl2 = I.plan(q, [other], "auto", "name")
    check("every format is readable", "unreadable" not in pl2["counts"], pl2["counts"])
    check("multi-page TIFF and PDF give one item per page", sum(1 for i in pl2["items"] if i["name"].startswith(("two.tif", "app.pdf"))) == 4)
    r2 = I.run(q, pl2["items"], "auto")
    check("all of them imported", r2["imported"] == 7 and not r2["failed"], r2)
    for c_ in q.db.execute("SELECT file FROM captures"):
        im = cv2.imread(str(q.root / c_[0]))
        if im is None or im.ndim != 3:
            check("stored as readable colour JPEG", False)
            break
    else:
        check("stored as readable colour JPEG", True)
    # a clearly better shot of a page already there replaces it, a worse one is dropped
    blurry = tmp / "blur"
    blurry.mkdir()
    sharp = page(21)
    cv2.imwrite(str(blurry / "a.jpg"), cv2.GaussianBlur(sharp, (0, 0), 1.0))
    r_ = Project.create("imp3", base=tmp / "proj", layout="single")
    I.run(r_, I.plan(r_, [blurry])["items"], "single")
    cv2.imwrite(str(blurry / "b.jpg"), sharp)
    res3 = I.run(r_, I.plan(r_, [blurry / "b.jpg"])["items"], "single")
    check("a better shot replaces the earlier one", res3["replaced"] == 1 and len(r_.pages()) == 1, res3)
    # watch: a file that appears in the folder is taken in
    import threading
    import time as _t
    w = tmp / "hot"
    w.mkdir()
    cv2.imwrite(str(w / "old.jpg"), page(31))
    s_ = Project.create("imp4", base=tmp / "proj", layout="single")
    ev, stop = [], threading.Event()
    th = threading.Thread(target=I.watch, args=(s_, w, "single", True), kwargs={"stop": stop, "interval": 0.2, "on_event": lambda k, d: ev.append(d)})
    th.start()
    _t.sleep(0.5)
    cv2.imwrite(str(w / "new.jpg"), page(32))
    for _ in range(40):
        if ev:
            break
        _t.sleep(0.2)
    stop.set()
    th.join(5)
    check("watch takes in new files only", len(ev) == 1 and ev[0]["files"] == ["new.jpg"] and len(s_.pages()) == 1, ev)
    c4 = Project.create("imp5", base=tmp / "proj", layout="double")
    pl5 = I.plan(c4, [src / "IMG_2.jpg", src / "IMG_10.jpg"])
    I.run(c4, pl5["items"], "auto", True, first_cover=True)
    lays = [r[0] for r in c4.db.execute("SELECT layout FROM captures ORDER BY id")]
    check("the first picture can be the cover (single page)", lays == ["single", "double"])
    p.db.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(1 if bad else 0)
