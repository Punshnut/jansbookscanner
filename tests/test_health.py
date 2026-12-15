"""Health card: ratings from findings, evenness and OCR confidence."""
from bookscan.output import health as H

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


def card(issues=(), ev=None, conf=None, n=100):
    return H.rate(list(issues), ev, conf, n)


def lv(c, k):
    return next(r["level"] for r in c["rows"] if r["key"] == k)


c = card([], {"brightness_spread": 8}, 0.95)
check("clean book: everything ok", c["overall"] == "ok" and all(r["level"] == "ok" for r in c["rows"]), c)
c = card([{"code": "page_missing", "params": {"gap": 1}}])
check("one missing page: complete warns", lv(c, "complete") == "warn" and c["overall"] == "warn")
c = card([{"code": "page_missing", "params": {"gap": 5}}])
check("five missing pages: complete is bad", lv(c, "complete") == "bad" and c["overall"] == "bad")
c = card([{"code": "soft_shot"}] * 10, n=100)
check("ten soft shots in a hundred: sharp is bad", lv(c, "sharp") == "bad")
c = card([{"code": "soft_shot"}], n=100)
check("one soft shot: sharp warns", lv(c, "sharp") == "warn")
check("light spread 45 is bad", lv(card(ev={"brightness_spread": 45}), "even") == "bad")
check("a light change makes even warn", lv(card([{"code": "light_changed"}], {"brightness_spread": 5}), "even") == "warn")
check("no evenness data: not measured", lv(card(), "even") == "none")
check("OCR 85 percent warns, 70 is bad", lv(card(conf=0.85), "readable") == "warn" and lv(card(conf=0.70), "readable") == "bad")
check("unmeasured rows do not spoil the overall rating", card()["overall"] == "ok")
c = H.rate([], None, None, 90, expected=93)
check("a little shorter than expected: complete warns", c["rows"][0]["level"] == "warn" and c["rows"][0]["value"] == 1, c["rows"][0])
check("much shorter than expected: complete is bad", H.rate([], None, None, 90, expected=100)["rows"][0]["level"] == "bad")
check("covers are slack: 99 of 100 is fine", next(r for r in H.rate([], None, None, 99, expected=100)["rows"] if r["key"] == "complete")["level"] == "ok")
md = "\n".join(H.markdown(card([{"code": "page_missing", "params": {"gap": 1}}], {"brightness_spread": 8}, 0.95)))
check("markdown names the rows", "Complete: check (1)" in md and "Readable: ok (95 %)" in md, md)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
