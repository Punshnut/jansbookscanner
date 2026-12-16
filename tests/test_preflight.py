"""Pre-flight rules (pure functions of plain facts)."""
from bookscan.core import preflight as PF

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


S = {"ocr_langs": "deu+eng", "ocr": True, "camera_name": "ET13S", "expected_pages": 320, "sound": True, "speech": False}
M = {"title": "Der Bauernkrieg", "language": "de"}
F = {"free_gb": 30.0, "need_gb": 2.0, "enough": True}


def ev(**kw):
    a = dict(settings=S, meta=M, tess_langs=["deu", "eng", "lat"], cameras=["ET13S", "FaceTime"], forecast=F, lamp=True, pages=0)
    a.update(kw)
    return {i["key"]: i for i in PF.evaluate(**a)}


r = ev()
check("everything in place: no check or problem", PF.worst(list(r.values())) == "ok", r)
check("missing OCR language is a problem", ev(tess_langs=["eng"])["ocr"]["level"] == "bad")
check("book language not among the OCR languages warns, with the fix", ev(meta={**M, "language": "fr"})["ocr"]["level"] == "warn" and "fra" in ev(meta={**M, "language": "fr"})["ocr"]["fix"])
check("OCR off: no language complaint", ev(settings={**S, "ocr": False}, meta={**M, "language": "fr"})["ocr"]["level"] == "ok")
check("camera not connected is a problem", ev(cameras=["FaceTime"])["camera"]["level"] == "bad")
check("no camera list: only a note", ev(cameras=[])["camera"]["level"] == "warn")
check("length not set warns", ev(settings={**S, "expected_pages": 0})["length"]["level"] == "warn")
check("not enough disk is a problem", ev(forecast={"free_gb": 1.0, "need_gb": 5.0, "enough": False})["disk"]["level"] == "bad")
check("missing title warns", ev(meta={"language": "de"})["meta"]["level"] == "warn")
check("no lamp profile on an empty project is only a hint", ev(lamp=False)["lamp"]["level"] == "warn" and "lamp" not in ev(lamp=False, pages=10))
check("Tesseract missing is a problem", PF.evaluate(S, M, [], ["ET13S"], F, True, 0, have_tesseract=False)[0]["level"] == "bad")
from collections import Counter
check("Latin pages: the OCR languages fit", ev(scripts=Counter({"Latin": 5}))["script"]["level"] == "ok")
f = ev(scripts=Counter({"Fraktur": 4}), tess_langs=["deu", "eng", "frk"])["script"]
check("Fraktur pages with German + English only: warns and names the data and the profile", f["level"] == "warn" and "frk" in f["text"] and "oldprint" in f["fix"], f)
check("Fraktur pages with frk in use: fine", ev(scripts=Counter({"Fraktur": 4}), settings={**S, "ocr_langs": "frk+deu"})["script"]["level"] == "ok")
check("no pages looked at yet: no script line", "script" not in ev())
check("OCR switched off: no script line", "script" not in ev(scripts=Counter({"Fraktur": 4}), settings={**S, "ocr": False}))
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
