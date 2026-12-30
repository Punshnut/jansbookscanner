"""Finished page pictures are kept as long as they are right, and only then: nothing is made twice, nothing half-written or outdated ever passes for finished."""
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.imaging import pipeline as P  # noqa: E402

bad = 0


def check(name, ok, info=""):
    global bad
    bad += not ok
    print("OK  " if ok else "FAIL", name, "" if ok else info)


def rendering(tmp):
    root = Path(tmp)
    (root / "cache" / "processed").mkdir(parents=True)
    (root / "cache" / "render").mkdir()
    rng = np.random.default_rng(1)
    pages, feats, lay = [], {}, {"canvas": [420, 600], "place": {}}
    for i, key in enumerate(("s000001_L", "s000001_R", "s000002_L")):
        img = np.clip(rng.normal(238, 2, (600, 420, 3)), 0, 255).astype(np.uint8)
        for y in range(80, 520, 30):
            cv2.putText(img, f"line {y} of page {i}", (60, y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (20, 20, 20), 1, cv2.LINE_AA)
        flat = root / "cache" / "processed" / f"{key}_flat.jpg"
        cv2.imwrite(str(flat), img)
        pages.append(NS(key=key, overrides={}, sort_key=i))
        feats[key] = {"ok": True, "flat": str(flat), "light": {}, "measure": {"ptype": "text", "W": 420, "H": 600}}
        lay["place"][key] = {"scale": 1.0, "dx": 0.0, "dy": 0.0, "anchor": "text"}
    p = NS(root=root)
    s = {"keep_paper_tone": True, "workers": 2, "paper_clean": "light"}
    made = []
    P.PG.callback = lambda stage, done, total: made.append(total) if done == total else None

    def run(tone=None, **k):
        made.clear()
        r = P._render(p, s, pages, feats, lay, 250.0, 30.0, {}, tone or {}, False, 2, **k)
        return made[-1] if made else 0, r
    n, r = run()
    first = {k: Path(v["color"]).read_bytes() for k, v in r.items()}
    check("the first run makes all", n == 3 and len(r) == 3)
    check("the second makes none", run()[0] == 0)
    lay["place"]["s000001_L"]["dx"] = 0.5
    check("half a pixel of another place: kept", run()[0] == 0)
    lay["place"]["s000001_L"]["dx"] = 3.0
    check("three pixels: this page is made again, only this one", run()[0] == 1)
    lay["place"]["s000001_L"]["dx"] = 0.0
    run()
    for f in feats.values():
        os.utime(f["flat"], (1, 1))
    check("straightened again with the same outcome: kept", run()[0] == 0)
    flat = Path(feats["s000002_L"]["flat"])
    img = cv2.imread(str(flat))
    img[300:340, 100:300] = 60
    cv2.imwrite(str(flat), img)
    check("another straightened page: made again", run()[0] == 1)
    f = Path(run()[1]["s000001_R"]["color"])
    f.write_bytes(f.read_bytes()[: f.stat().st_size // 2])
    n, r = run(look=True)
    check("half a file is no finished page", n == 0 and set(r) == {"s000001_L", "s000002_L"} and run()[0] == 1 and f.read_bytes() == first["s000001_R"])
    n, r = run({"s000001_R": [0.98, 1.0, 0.97]})
    check("another evening out of the paper tone: made again", n == 1 and run({"s000001_R": [0.98, 1.0, 0.97]})[0] == 0)
    run()
    # what was found complete is not opened again, also by the next program run; what changed is
    from bookscan.core import looked
    opened, real_read, real_sign = [], P.open if hasattr(P, "open") else open, P._picture_sign
    P.open = lambda f, *a, **k: opened.append(str(f)) or real_read(f, *a, **k)
    P._picture_sign = lambda *f: opened.append("sign") or real_sign(*f)
    looked._books.clear()
    os.utime(feats["s000001_L"]["flat"], (5, 5))
    run()
    once = opened.count("sign")
    looked._books.clear()                                                              # another program run
    opened.clear()
    made_n = run()[0]
    check("a finished page is not opened again only to see that it is there", made_n == 0 and not opened and once == 1, [once, opened])
    g = Path(run()[1]["s000001_R"]["gray"])
    size = g.stat().st_size
    g.write_bytes(g.read_bytes()[:-12] + b"\0" * 12)
    check("damaged without another size: seen by its time, made again", g.stat().st_size == size and run()[0] == 1 and run()[0] == 0)
    (root / "cache" / looked.NAME).write_text("{half")
    looked._books.clear()
    check("a broken memory only means looking again", run()[0] == 0)
    looked.forget(root)
    check("and it can be thrown away", not (root / "cache" / looked.NAME).exists() and run()[0] == 0)
    del P.open
    P._picture_sign = real_sign
    # the book is moved to another disk: its finished pictures go with it and stay right, also when a page is straightened again there
    import shutil
    looked.of(root).save()
    there = root.with_name("moved")
    shutil.copytree(root, there)
    old_feats = json.loads(json.dumps(feats))
    root.rename(root.with_name("gone"))
    p.root = there
    kept = P._here(there, [dict(f) for f in feats.values()])
    check("a moved book finds its straightened pages", all(Path(x["flat"]).is_file() and there in Path(x["flat"]).parents for x in kept))
    for f, x in zip(feats.values(), kept):
        f["flat"] = x["flat"]
    n, r = run()
    check("and its finished pictures", n == 0 and len(r) == 3 and all(there in Path(v).parents for x in r.values() for v in x.values() if isinstance(v, str)), n)
    os.utime(feats["s000001_L"]["flat"], (9, 9))
    check("straightened again there with the same outcome: kept, now and later", run()[0] == 0 and run()[0] == 0)
    lay["place"]["s000001_L"]["dx"] = 3.0
    check("a real change is still seen", run()[0] == 1 and run()[0] == 0)
    lay["place"]["s000001_L"]["dx"] = 0.0
    run()
    root.with_name("gone").rename(root)
    shutil.copytree(there, root, dirs_exist_ok=True)
    p.root = root
    for k, f in feats.items():
        f["flat"] = old_feats[k]["flat"]
    check("and moved back", run()[0] == 0)
    # cut off while a page is being made: its record is gone before the first file is touched
    real, gone = P.pooled, []

    def cut(tasks, *a, **k):
        gone.extend(k_ for k_ in tasks if not (root / "cache" / "render" / f"{k_}.json").exists())
        raise KeyboardInterrupt
    P.pooled = cut
    lay["place"]["s000001_L"]["dx"] = 9.0
    try:
        run()
    except KeyboardInterrupt:
        pass
    P.pooled = real
    lay["place"]["s000001_L"]["dx"] = 0.0
    check("cut off in the middle: the page is not trusted afterwards", gone == ["s000001_L"] and run()[0] == 1)


def placing():
    pages, place, feats = [], {}, {}
    rng = np.random.default_rng(2)
    for i in range(60):
        for part in "LR":
            k = f"s{i:06d}_{part}"
            pages.append(NS(key=k, part=part))
            place[k] = {"scale": 1.0, "dx": float(rng.normal(40, 8)), "dy": float(rng.normal(50, 8)), "anchor": "text", "keep": [10, 20, 1600, 2500]}
    prev = {"dpi": 250.0, "format": "", "canvas": [1750, 2650], "place": place}

    def fresh(canvas, l=(2.0, 3.0), r=(1.5, 2.5)):  # noqa: E741
        out = json.loads(json.dumps(prev))
        for k, pl in out["place"].items():
            d = l if k.endswith("L") else r
            pl["dx"], pl["dy"] = pl["dx"] + d[0], pl["dy"] + d[1]
        out["place"]["s000005_L"]["dy"] += 12.0                     # this one really changed
        return {**out, "canvas": list(canvas), "frozen": False}
    lay = fresh((1753, 2653))
    got = P.keep_placing(lay, prev, pages, feats, fresh)
    off = {k: abs(got["place"][k]["dy"] - place[k]["dy"]) + abs(got["place"][k]["dx"] - place[k]["dx"]) for k in place}
    check("a few pages more: all others stay where they were", got["canvas"] == [1750, 2650] and sum(v > 0.01 for v in off.values()) == 1 and off["s000005_L"] > 11)
    a, b = lay["place"]["s000001_L"]["dy"] - lay["place"]["s000009_L"]["dy"], got["place"]["s000001_L"]["dy"] - got["place"]["s000009_L"]["dy"]
    check("and lie to each other exactly as worked out anew", abs(a - b) < 1e-6)
    place["s000007_R"]["keep"] = [10, -200, 1600, 2500]
    check("dirt above one page, outside the sheet anyway, does not cost the book its pictures", P.keep_placing(fresh((1753, 2653), l=(2.0, -3.0), r=(1.5, -2.5)), prev, pages, feats, lambda c: fresh(c, l=(2.0, -3.0), r=(1.5, -2.5)))["canvas"] == [1750, 2650])
    place["s000007_R"]["keep"] = [10, 20, 1600, 2500]
    far = fresh((1753, 2653), l=(2.0, 9.0), r=(2.0, 9.0))
    check("almost a millimetre: the new layout counts", P.keep_placing(far, prev, pages, feats, lambda c: {**far, "canvas": list(c)}) is far)
    skew = fresh((1750, 2650), l=(0.0, 4.0), r=(0.0, 0.0))
    check("facing pages never lose their common height", P.keep_placing(skew, prev, pages, feats, fresh) is skew)
    other = fresh((1800, 2650))
    check("another size of the page: the new layout counts", P.keep_placing(other, prev, pages, feats, fresh) is other)
    check("no layout yet: nothing to keep", P.keep_placing(lay, None, pages, feats, fresh) is lay)
    tight = json.loads(json.dumps(prev))
    for pl in tight["place"].values():
        pl["dx"] = -9.0
    now = json.loads(json.dumps(tight))
    for pl in now["place"].values():
        pl["dx"] = -6.0
    now["place"]["s000003_R"]["dx"] = -10.0
    now["frozen"] = False
    check("no print is pushed off the page for it", P.keep_placing(now, tight, pages, feats, fresh) is now)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        j = Path(tmp) / "a.jpg"
        cv2.imwrite(str(j), np.full((50, 50, 3), 200, np.uint8))
        n = j.stat().st_size
        ok = P.whole_file(j) and P.whole_file(j, n) and not P.whole_file(j, n + 1) and not P.whole_file(Path(tmp) / "none.jpg")
        j.write_bytes(j.read_bytes()[:-30])
        check("a complete file is told from a cut one", ok and not P.whole_file(j))
        rendering(Path(tmp) / "book")
    placing()
    print("Result:", "all ok" if not bad else f"{bad} failures")
    sys.exit(1 if bad else 0)
