"""The survey: two shots of one page, the sharp one with a hand over the print, the free one soft - the free one is taken out of the bin
or the two are calculated into one; the raw pictures stay."""
import os
import sys
import tempfile
from pathlib import Path

os.environ["JBS_HOME"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from bookscan.capture import survey  # noqa: E402
from bookscan.core import mended  # noqa: E402
from bookscan.core.project import Project  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


def scene(hand: bool, shift: int = 0) -> np.ndarray:
    rng = np.random.default_rng(7)
    img = np.full((900, 1200, 3), 25, np.uint8)                                  # the mat
    page = np.full((700, 900, 3), 235, np.uint8)
    for y in range(40, 660, 22):                                                  # lines of "text" with texture
        for x in range(40, 860, 38):
            w = int(rng.integers(14, 34))
            cv2.rectangle(page, (x, y), (x + w, y + 9), (30, 30, 30), -1)
    img[100 + shift:800 + shift, 150:1050] = page
    if hand:                                                                      # skin coming in from the bottom edge over the page
        cv2.ellipse(img, (600, 899), (220, 360), 0, 180, 360, (120, 140, 205), -1)
    return img


p = Project.create("Survey", Path(os.environ["JBS_HOME"]), layout="single")
sharp_hand = cv2.imencode(".jpg", scene(True))[1].tobytes()
soft_free = cv2.imencode(".jpg", cv2.GaussianBlur(scene(False, 6), (0, 0), 2.0))[1].tobytes()
a, _ = p.add_capture(sharp_hand, None, "auto", "single", {"report": {"sharpness": 900.0, "score": 80.0}})
b, _ = p.add_capture(soft_free, None, "auto", "single", {"report": {"sharpness": 300.0, "score": 70.0}})
p.trash_capture(b)
raw_a = (p.root / p.pages()[0].file).read_bytes()

res = survey.run(p)
g = res["groups"]
check("the two shots form one group", len(g) == 1 and {s["id"] for s in g[0]["shots"]} == {a, b}, g)
check("the shot with the hand is seen as covered", g and next(s for s in g[0]["shots"] if s["id"] == a)["covered"])
check("the free shot is not", g and not next(s for s in g[0]["shots"] if s["id"] == b)["covered"])
made = g and g[0]["mended"]
if made:
    check("the shots are calculated into one", made["filled"] >= survey.FILLED, made)
    img = mended.path_for(p.root, a, p.root / p.pages()[0].file)
    check("the calculated picture is found for the capture", img is not None)
    out = cv2.imread(str(img))
    check("the hand is gone from it", float(survey._hand_mask(out).mean()) < 0.01, float(survey._hand_mask(out).mean()))
else:
    check("else the free shot is the one that stays", g and g[0]["keep"] == b and g[0]["restored"], g)
again = survey.run(p)
check("a second run changes nothing and does not calculate again", again["groups"][0]["keep"] == a and again["groups"][0]["mended"] and not again["set_aside"] and not again["restored"])
from bookscan.imaging import pipeline  # noqa: E402
args, _h = pipeline.capture_job(p, p.settings(), [pg for pg in p.pages() if pg.capture_id == a], None, None)
check("the geometry reads the calculated picture", "mended" in args[0], args[0])
check("the raw picture is untouched", (p.root / p.pages()[0].file).read_bytes() == raw_a if p.pages() else True)
# the sharp shot is free and lay in the bin, the soft one is in the book: the sharp one comes back and takes the place
q = Project.create("Survey2", Path(os.environ["JBS_HOME"]), layout="single")
soft_in, _ = q.add_capture(cv2.imencode(".jpg", cv2.GaussianBlur(scene(False, 4), (0, 0), 2.0))[1].tobytes(), None, "auto", "single", {"report": {"sharpness": 300.0}})
sharp_bin, _ = q.add_capture(cv2.imencode(".jpg", scene(False))[1].tobytes(), None, "auto", "single", {"report": {"sharpness": 900.0}})
q.trash_capture(sharp_bin)
r2 = survey.run(q)
check("the sharp free shot is taken out of the bin and the soft one goes", r2["restored"] == 1 and r2["set_aside"] == 1 and [pg.capture_id for pg in q.pages()] == [sharp_bin], r2)
# half sharp, half soft in opposite halves: the zones of the other shot are taken, no hand is needed
def half(sharp_left: bool) -> np.ndarray:
    im = scene(False, 0 if sharp_left else 5)
    blur = cv2.GaussianBlur(im, (0, 0), 1.2)
    out = im.copy()
    if sharp_left:
        out[:, 600:] = blur[:, 600:]
    else:
        out[:, :600] = blur[:, :600]
    return out
r = Project.create("Survey3", Path(os.environ["JBS_HOME"]), layout="single")
c1, _ = r.add_capture(cv2.imencode(".jpg", half(True), [cv2.IMWRITE_JPEG_QUALITY, 97])[1].tobytes(), None, "auto", "single", {"report": {"sharpness": 700.0}})
c2, _ = r.add_capture(cv2.imencode(".jpg", half(False), [cv2.IMWRITE_JPEG_QUALITY, 97])[1].tobytes(), None, "auto", "single", {"report": {"sharpness": 650.0}})
r3 = survey.run(r)
m3 = r3["groups"] and r3["groups"][0]["mended"]
check("a page that is soft in one half is completed from the other shot", m3 and m3["sharpened"] >= survey.SOFT_MIN, r3["groups"][0]["mended"] if r3["groups"] else r3)
# undo brings the group back as it was, and it is left alone afterwards
key = r3["groups"][0]["key"]
survey.undo(r, key)
check("undo restores both shots and removes the calculated picture", [pg.capture_id for pg in r.pages()] == [c1, c2] and mended.path_for(r.root, c1, r.root / r.pages()[0].file) is None)
r4 = survey.run(r)
check("a group taken back stays as it is", [pg.capture_id for pg in r.pages()] == [c1, c2] and r4["groups"][0].get("locked"))
# something furry lies over the page in the other shot (a cat): it is no sharper print and is never taken over
base_ = cv2.GaussianBlur(scene(False), (0, 0), 1.6)
fur = scene(False, 4)
rngf = np.random.default_rng(3)
blob = (rngf.integers(120, 200, (330, 260, 3))).astype(np.uint8)
blob[..., 2] = np.clip(blob[..., 2] + 40, 0, 255)                                 # beige, noisy
fur[250:580, 300:560] = blob
res_ = survey.mend(base_, [fur])
cat_ok = res_ is None or float(np.abs(res_[0][300:540, 330:530].astype(int) - base_[300:540, 330:530].astype(int)).mean()) < 12
check("the fur of the other shot is not taken over", cat_ok)


# two pages of a manual with the same window on them, other text around it: alike enough to be laid over each other, never calculated into one
def manual(seed: int) -> np.ndarray:
    img, own, win = np.full((900, 1200, 3), 25, np.uint8), np.random.default_rng(seed), np.random.default_rng(3)
    img[100:800, 150:1050] = 235
    for (y, end), rng in (((130, 330), own), ((350, 480), win), ((500, 770), own)):
        while y < end:
            x = 180 + int(rng.integers(0, 60))
            while x < 960:
                w = int(rng.integers(10, 60))
                cv2.rectangle(img, (x, y), (x + w, y + 7), (30, 30, 30), -1)
                x += w + int(rng.integers(8, 40))
            y += int(rng.integers(18, 34))
    return img


one = manual(1)
moved = cv2.warpAffine(cv2.GaussianBlur(one, (0, 0), 1.0), np.float32([[1, 0.01, 4], [-0.01, 1, 6]]), (1200, 900))
check("the print of two shots of one page agrees", survey.print_agrees(one, moved) >= survey.AGREES, survey.print_agrees(one, moved))
check("that of two pages with the same window does not", survey._align(one, manual(2)) is not None and survey.print_agrees(one, manual(2)) < survey.AGREES, survey.print_agrees(one, manual(2)))
old_ = mended.dir_of(p.root) / "s000099.jpg"
old_.write_bytes(b"x"), old_.with_suffix(".json").write_text("{}")
survey.run(p)
check("a calculated picture nobody stands behind goes, the others stay", not old_.exists() and not old_.with_suffix(".json").exists() and mended.path_for(p.root, a, p.root / p.pages()[0].file) is not None)
# a reflection on one shot is filled from the other (the book moved a little between the shots)
from bookscan.imaging.gloss import glare_map  # noqa: E402
glassy = scene(False)
cv2.circle(glassy, (550, 420), 70, (255, 255, 255), -1)                           # blown out
halo_ = np.zeros(glassy.shape[:2], np.float32)
cv2.circle(halo_, (550, 420), 110, 1.0, -1)
halo_ = cv2.GaussianBlur(halo_, (0, 0), 25)[..., None]
glassy = np.clip(glassy.astype(np.float32) * (1 - 0.5 * halo_) + 255 * 0.5 * halo_, 0, 255).astype(np.uint8)
cv2.circle(glassy, (550, 420), 70, (255, 255, 255), -1)
clean_ = scene(False, 5)
before_ = int((glare_map(glassy) > 0).sum())
res_g = survey.mend(glassy, [clean_])
check("a reflection is filled from another shot", res_g is not None and before_ > 0 and res_g[3] >= 0.5 and int((glare_map(res_g[0]) > 0).sum()) < 0.5 * before_,
      None if res_g is None else (before_, res_g[3]))
# five shots of one page, each with a reflection of its own in another place: calculated into one without any
def with_glare(x, y, shift):
    g = scene(False, shift)
    halo = np.zeros(g.shape[:2], np.float32)
    cv2.circle(halo, (x, y), 100, 1.0, -1)
    halo = cv2.GaussianBlur(halo, (0, 0), 22)[..., None]
    g = np.clip(g.astype(np.float32) * (1 - 0.5 * halo) + 255 * 0.5 * halo, 0, 255).astype(np.uint8)
    cv2.circle(g, (x, y), 60, (255, 255, 255), -1)
    return g
spots = [(450, 300), (750, 300), (450, 600), (750, 600), (1000, 450)]
shots5 = [with_glare(x, y, i) for i, (x, y) in enumerate(spots)]
res5 = survey.mend(shots5[0], shots5[1:])
left5 = None if res5 is None else int((glare_map(res5[0]) > 0).sum())
check("up to five shots are calculated into one", res5 is not None and left5 < 0.2 * int((glare_map(shots5[0]) > 0).sum()), (left5, None if res5 is None else res5[3]))
# a coloured cover is no "paper": its features still identify it, from another distance
from bookscan.capture.identity import SAME, fingerprint, match
rng_ = np.random.default_rng(5)
cover = np.zeros((900, 1200, 3), np.uint8)
cover[:] = (25, 20, 15)
art = np.full((520, 400, 3), (30, 110, 235), np.uint8)
for _ in range(60):
    x_, y_ = int(rng_.integers(0, 340)), int(rng_.integers(0, 460))
    cv2.rectangle(art, (x_, y_), (x_ + int(rng_.integers(15, 60)), y_ + int(rng_.integers(15, 60))), tuple(int(v) for v in rng_.integers(60, 255, 3)), -1)
cv2.putText(art, "Assembler", (30, 250), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (255, 255, 255), 4)
cover[190:710, 380:780] = art
cm = match(fingerprint(cover, colour=True), fingerprint(cv2.resize(cover, (1100, 825)), colour=True))
check("a coloured cover is recognised in a second shot", cm >= SAME, cm)
# covers: compared only among the shots in the book; a shot in the bin never replaces the one that stands
pc = Project.create("Covers", Path(os.environ["JBS_HOME"]), layout="single")
c1, _ = pc.add_capture(cv2.imencode(".jpg", scene(False))[1].tobytes(), None, "auto", "single", {"report": {"sharpness": 500.0, "score": 80.0}})
c2, _ = pc.add_capture(cv2.imencode(".jpg", scene(False, 4))[1].tobytes(), None, "auto", "single", {"report": {"sharpness": 900.0, "score": 80.0}})
for cid in (c1, c2):
    pc.db.execute("UPDATE pages SET overrides=? WHERE capture_id=?", ('{"mode": "cover", "cover_side": "back"}', cid))
pc.trash_capture(c2)
check("a cover shot in the bin is no candidate", survey.groups(pc) == [], [[x["id"] for x in g] for g in survey.groups(pc)])
pc.restore_capture(c2)
check("two cover shots in the book are compared", len(survey.groups(pc)) == 1)
# the cover that stands first keeps its own settings when a later shot of it is put aside (it must not take over the other's page number)
pc.db.execute("UPDATE pages SET label='Cover' WHERE capture_id=?", (c1,))
pc.db.execute("UPDATE pages SET label='16', overrides=? WHERE capture_id=?", ('{"mode": "fullbleed", "stitch_into": "x"}', c2))
pc.db.execute("UPDATE captures SET info=json_set(info, '$.report.sharpness', 1500.0) WHERE id=?", (c1,))
survey.run(pc)
rows = {r[0]: (r[1], r[2]) for r in pc.db.execute("SELECT capture_id, label, status FROM pages WHERE part='F' OR 1 ORDER BY id")}
check("the first cover keeps its own label and stays", rows.get(c1, (None,))[0] == "Cover" and rows[c1][1] == "ok", rows)
# two shots whose reading gives the same words are the same page, even where the features link them only weakly
(pc.root / "cache" / "ocr").mkdir(parents=True, exist_ok=True)
words_ = ["wort" + chr(97 + i // 26) + chr(97 + i % 26) for i in range(120)]
(pc.root / "cache" / "ocr" / "s000901_L.txt").write_text(" ".join(words_))
(pc.root / "cache" / "ocr" / "s000902_L.txt").write_text(" ".join(words_[:-12] + ["fehlera", "fehlerb", "fehlerc"]))
(pc.root / "cache" / "ocr" / "s000903_L.txt").write_text(" ".join("anders" + chr(97 + i // 26) + chr(97 + i % 26) for i in range(120)))
check("the same words make the same page", survey._same_text(pc, 901, 902) and not survey._same_text(pc, 901, 903))
# the survey is stopped (or the program ends) after the first group: what was done can still be taken back
from bookscan.core import progress as PG  # noqa: E402
ps = Project.create("Stopped", Path(os.environ["JBS_HOME"]), layout="single")


def sheet(seed):
    img = scene(False)
    rng_ = np.random.default_rng(seed)
    for y in range(150, 760, 30):
        for x in range(180, 1000, 60):
            cv2.rectangle(img, (x, y), (x + int(rng_.integers(10, 55)), y + int(rng_.integers(6, 24))), (int(rng_.integers(0, 120)),) * 3, -1)
    return img


for seed in (1, 2):
    for sharp, blur in ((900.0, 0.0), (300.0, 2.0)):
        img_ = sheet(seed)
        ps.add_capture(cv2.imencode(".jpg", cv2.GaussianBlur(img_, (0, 0), blur) if blur else img_)[1].tobytes(), None, "auto", "single", {"report": {"sharpness": sharp, "score": 80.0}})
real_settle, seen = survey.settle, []


def once(*a_, **k_):
    seen.append(1)
    return real_settle(*a_, **k_)


survey.settle, PG.stopped = once, lambda: len(seen) >= 1
try:
    survey.run(ps)
    stopped = False
except PG.Cancelled:
    stopped = True
survey.settle, PG.stopped = real_settle, lambda: False
kept = survey._load(ps).get("groups", [])
n_before = len(ps.pages())
check("the survey can be stopped between two groups", stopped and len(seen) == 1, (stopped, len(seen)))
check("the way back is kept at once", len(kept) == 1 and kept[0].get("before") and len(kept[0]["set_aside"]) == 1, kept)
if kept:
    survey.undo(ps, kept[0]["key"])
    check("and works", len(ps.pages()) == n_before + 1, (n_before, len(ps.pages())))
# a shot told to be a cover takes the place of one that was not: it stays a cover
pc = Project.create("Told", Path(os.environ["JBS_HOME"]), layout="double")
for _ in range(2):
    pc.add_capture(cv2.imencode(".jpg", np.full((300, 400, 3), 200 + _, np.uint8))[1].tobytes(), None, "auto", "double", {})
ids = [r[0] for r in pc.db.execute("SELECT id FROM captures ORDER BY id")]
pc.db.execute("UPDATE pages SET part='F', overrides='{\"mode\": \"cover\", \"cover_side\": \"back\"}' WHERE capture_id=? AND part='L'", (ids[1],))
survey._take_place(pc, {"id": ids[1]}, [{"id": ids[0]}])
kept_ov = next(q.overrides for q in pc.pages() if q.capture_id == ids[1] and q.part == "F")
check("the shot that stays a cover keeps its kind", kept_ov.get("mode") == "cover" and kept_ov.get("cover_side") == "back", kept_ov)
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
