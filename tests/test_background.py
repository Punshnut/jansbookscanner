"""Work while scanning: geometry and text of new captures are computed in the background, findings are stored,
the export finds everything in the cache. Uses a small synthetic book in a temporary project root.

Usage: .venv/bin/python -m tests.test_background
"""
import os
import sys
import tempfile
import threading
import time

TMP = tempfile.mkdtemp()
os.environ["JBS_HOME"] = TMP

from bookscan.app import background as B                 # noqa: E402
from bookscan.app.background import Background          # noqa: E402
from bookscan.core.project import Project                # noqa: E402
from bookscan.imaging import pipeline as P               # noqa: E402
from tests import synth                                   # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


def main():
    """Let the background processor work through a synthetic book, including invalidation, restart and dismissing."""
    global ok
    P.FREEZE_PAGES = 6
    synth.main("BG", 6, False, False)
    bg = Background(threading.Lock(), lambda: ("BG", "wait_turn", True))
    bg.watch("BG")
    t0 = time.time()
    # while the camera runs: the newest capture first and to its text, old captures and page pictures only when the scan rests
    p = Project.open("BG")
    bg._sync(p, p.settings())
    ids = [r[0] for r in p.db.execute("SELECT id FROM captures ORDER BY id")]
    was = {r[0]: r[1] for r in p.db.execute("SELECT id, ts FROM captures")}
    p.db.execute("UPDATE captures SET ts=?", (time.time(),))
    p.db.execute("UPDATE captures SET ts=? WHERE id=?", (time.time() - 5 * 3600, ids[0]))
    check("the newest captures come first", [r["capture_id"] for r in bg._next(p, 2, True)] == ids[-1:-3:-1])
    check("an old capture waits while pictures are taken", ids[0] not in [r["capture_id"] for r in bg._next(p, 99, True)] and bg.stat["later"] == 1, bg.stat.get("later"))
    p.db.execute("UPDATE tasks SET kind='ocr' WHERE capture_id=?", (ids[-1],))
    check("the text of the newest capture comes before the geometry of the others", [(r["kind"], r["capture_id"]) for r in bg._next(p, 2, True)] == [("ocr", ids[-1])])
    p.db.execute("DELETE FROM tasks")
    p.db.execute("UPDATE captures SET ts=?", (time.time() - B.REST_S - 1,))
    bg._sync(p, p.settings())
    check("a scan that rests works on everything", len(bg._next(p, 99, True)) == 6 and bg.stat["later"] == 0)
    p.db.executemany("UPDATE captures SET ts=? WHERE id=?", [(min(t, time.time() - B.REST_S - 1), i) for i, t in was.items()])
    p.close()
    heard, report = [], B.PG.report
    B.PG.report = lambda *a: (report(*a), heard.append(bg.stat.get("pages")))
    for _ in range(60):
        busy = bg._tick()
        p = Project.open("BG")
        left = p.db.execute("SELECT COUNT(*) FROM tasks WHERE state IN ('wait','run')").fetchone()[0]
        n = p.db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
        p.close()
        if n and not left and not busy:
            break
    p = Project.open("BG")
    rows = {(r["kind"], r["capture_id"]): r["state"] for r in p.db.execute("SELECT * FROM tasks")}
    check("geometry and text done for 6 captures", len(rows) == 13 and set(rows.values()) == {"done"}, rows)
    s = p.settings()
    lamp = P.lamp_profile(p)
    pages = p.pages()
    caps = {}
    for pg in pages:
        caps.setdefault(pg.capture_id, []).append(pg)
    valid = [P.read_geometry(p, cid, P.capture_job(p, s, pl, None, lamp)[1]) is not None for cid, pl in caps.items()]
    B.PG.report = report
    check("rendering counts its pages, not one step for the whole book", (n := max((h[1] for h in heard if h), default=0)) >= 10 and [1, n] in heard and [n, n] in heard, heard[-3:])
    check("rendered in the background", len(list((p.root / "cache" / "render").glob("*_color.jpg"))) >= 10)
    check("layout fixed while scanning", (p.root / "cache" / "layout_frozen.json").exists())
    check("results are in the export's cache", all(valid), valid)
    check("text read", len(list((p.root / "cache" / "ocr").glob("*.hocr"))) == 12)
    check("no big OCR inputs left", not list((p.root / "cache" / "ocr").glob("*_in.png")))
    check("estimated page numbers", (p.root / "cache" / "live_labels.json").exists())
    adv = Background.advice(p)
    print("   advice:", [(a["pos"], a["code"]) for a in adv])
    from bookscan.output.export import export
    before = {f.name: f.stat().st_mtime_ns for f in (p.root / "cache" / "ocr").glob("*.hocr")}
    geo_before = {f.name: f.stat().st_mtime_ns for f in (p.root / "cache" / "geometry").glob("*.json")}
    ren_before = {f.name: f.stat().st_mtime_ns for f in (p.root / "cache" / "render").glob("*.jpg")}
    export(p, variants=("color",), flipbook=False)
    ren_after = {f.name: f.stat().st_mtime_ns for f in (p.root / "cache" / "render").glob("*.jpg")}
    check("export reuses the renders", ren_before == ren_after)
    after = {f.name: f.stat().st_mtime_ns for f in (p.root / "cache" / "ocr").glob("*.hocr")}
    geo_after = {f.name: f.stat().st_mtime_ns for f in (p.root / "cache" / "geometry").glob("*.json")}
    changed = [k for k in before if before[k] != after.get(k)]
    check("export reuses the text read in the background (the merged double page is read anew)", len(changed) <= 2, changed)
    check("export reuses the geometry (weak pages may add a neighbour-model cache)", all(geo_after.get(k) == v for k, v in geo_before.items()))
    parts = {f.name: f.stat().st_mtime_ns for f in (p.root / "cache" / "pdfparts").glob("*.pdf")}
    export(p, variants=("color",), flipbook=False)
    parts2 = {f.name: f.stat().st_mtime_ns for f in (p.root / "cache" / "pdfparts").glob("*.pdf")}
    check("second export reuses the finished PDF blocks", parts and parts == parts2, (len(parts), len(parts2)))
    out = export(p, variants=("color",), flipbook=False, page_range=(3, 6))
    import pikepdf
    with pikepdf.open(out["color"]) as pdf:
        check("page range gives a PDF of just these pages", out["color"].name.endswith("_p3-6_color.pdf") and len(pdf.pages) == 4, len(pdf.pages))
    # a changed capture invalidates its tasks
    p.set_setting("focal_factor", 0.9)
    bg._last_sync = 0
    bg._sync(p, p.settings())
    st = [r["state"] for r in p.db.execute("SELECT state FROM tasks WHERE kind='geo'")]
    check("changed setting makes the geometry stale", set(st) == {"wait"}, st)
    bg.pause(True)
    check("user pause does nothing", bg._tick() is False and bg.status()["user_paused"])
    bg.pause(False)
    p.set_setting("background", "off")
    check("mode off does nothing", bg._tick() is False)
    # interrupted work is picked up again
    p.set_setting("background", "check")
    p.db.execute("UPDATE tasks SET state='run'")
    bg._sync(p, p.settings())
    check("'run' after a crash becomes 'wait'", not p.db.execute("SELECT 1 FROM tasks WHERE state='run'").fetchone())
    # dismissing
    if adv:
        Background.dismiss(p, advice_id=adv[0]["id"])
        check("dismissed finding is gone", all(a["id"] != adv[0]["id"] for a in Background.advice(p)))
    p.close()
    bg.stop()
    print(f"({time.time() - t0:.0f} s)")
    print("Result:", "all ok" if ok else "FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
