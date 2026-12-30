"""The library on the phone: only with the code, only reading, nothing kept by the browser, nothing shown that was blacked out."""
import http.client
import json
import os
import socket
import tempfile

import cv2
import numpy as np

os.environ.setdefault("JBS_HOME", tempfile.mkdtemp(prefix="jbs-test-"))          # also when the file is started directly: never between somebody's books
from bookscan.app.pocket import Shelf  # noqa: E402
from bookscan.app.remote import Remote  # noqa: E402
from bookscan.core import config  # noqa: E402
from bookscan.core.project import Project  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


p = Project.create("Pocketbook")
raw = cv2.imencode(".jpg", np.full((900, 700, 3), 200, np.uint8))[1].tobytes()
for _ in range(4):
    p.add_capture(raw, None, "single", "")
pages = p.pages()
keys = [pg.key for pg in pages]
(p.root / "cache" / "render").mkdir(parents=True, exist_ok=True)
for i, k in enumerate(keys[:3]):
    cv2.imwrite(str(p.root / "cache" / "processed" / f"{k}_flat.jpg"), np.full((900, 700, 3), 60 + 40 * i, np.uint8))
cv2.imwrite(str(p.root / "cache" / "render" / f"{keys[0]}_color.jpg"), np.full((1800, 1400, 3), 250, np.uint8))
line = lambda y, words: f"<span class='ocr_line' title='bbox 90 {y} 700 {y + 30}'>" + "".join(f"<span class='ocrx_word' title='bbox {90 + 110 * i} {y} {180 + 110 * i} {y + 30}; x_wconf 95'>{w}</span>" for i, w in enumerate(words.split())) + "</span>"  # noqa: E731
(p.root / "cache" / "ocr" / f"{keys[0]}.hocr").write_text("<html><body><div class='ocr_page' title='bbox 0 0 700 900'>" + line(200, "The White Rabbit") + line(320, "ran down the hole") + "</div></body></html>")
p.update_page(pages[2].id, overrides={"redact": [[0.1, 0.1, 0.5, 0.2]]})

s = socket.socket()
s.bind(("127.0.0.1", 0))
port = s.getsockname()[1]
s.close()
r = Remote(lambda: None, port - 1, Shelf())
r.start()


def call(method, path, body=None, cookie=None, header=True):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    h = {"Content-Type": "application/json", **({"X-JBS": "1"} if header else {}), **({"Cookie": cookie} if cookie else {})}
    c.request(method, path, json.dumps(body) if body is not None else None, h)
    a = c.getresponse()
    return a.status, dict(a.getheaders()), a.read()


B = "?b=Pocketbook"
ALL = ["/lib/books", "/lib/book" + B, f"/lib/page.jpg{B}&k={keys[0]}", f"/lib/text{B}&k={keys[0]}", "/lib/contents" + B, f"/lib/find{B}&q=Rabbit", f"/lib/boxes{B}&k={keys[0]}&q=Rabbit", "/lib/search?q=Rabbit", f"/lib/words{B}&k={keys[0]}", "/lib/marks" + B, "/lib/look"]
check("nothing of a book without the code", all(call("GET", u)[0] == 401 for u in ALL) and call("POST", "/lib/place", {"book": "Pocketbook", "key": keys[1], "at": 1})[0] == 401
      and call("POST", "/lib/mark", {"book": "Pocketbook", "action": "add", "kind": "page", "key": keys[1]})[0] == 401)
ck = call("POST", "/login", {"pin": r.pin})[1]["Set-Cookie"].split(";")[0]
get = lambda u: call("GET", u, cookie=ck)  # noqa: E731
answers = [get(u) for u in ALL]
check("with it everything answers", all(a[0] == 200 for a in answers), [(u, a[0], a[2][:80]) for u, a in zip(ALL, answers) if a[0] != 200])
check("and tells the browser to keep nothing", all(a[1]["Cache-Control"] == "no-store" for a in answers))
book = json.loads(answers[1][2])
check("the book in its order", [x["key"] for x in book["pages"]] == keys and book["title"] == "Pocketbook", book)
size = lambda b: cv2.imdecode(np.frombuffer(b, np.uint8), 1).shape[:2]  # noqa: E731
check("the finished page, in the size asked for", size(answers[2][2])[1] == 1200 and size(get(f"/lib/page.jpg{B}&k={keys[0]}&w=300")[2])[1] == 320)
check("the straightened page before it is finished", cv2.imdecode(np.frombuffer(get(f"/lib/page.jpg{B}&k={keys[1]}")[2], np.uint8), 1).mean() < 120)
check("a page with something blacked out is only shown when it is finished", get(f"/lib/page.jpg{B}&k={keys[2]}")[0] == 404)
check("the photo before anything is made", get(f"/lib/page.jpg{B}&k={keys[3]}")[0] == 200)
check("the words as paragraphs", "White Rabbit" in " ".join(x["t"] for x in json.loads(answers[3][2])), answers[3][2])
check("a word is found, with its place on the page", json.loads(answers[5][2])[0]["key"] == keys[0] and len(json.loads(answers[6][2])["boxes"]) == 1, answers[5][2])
before = {f: f.read_bytes() for f in p.root.rglob("*") if f.is_file() and "db" not in f.name}
check("where somebody stopped is kept here", call("POST", "/lib/place", {"book": "Pocketbook", "key": keys[1], "at": 1, "look": {"night": True, "size": 99}}, cookie=ck)[0] == 200)
again = json.loads(get("/lib/books")[2])
check("and given back", again["books"][0]["place"]["at"] == 1 and again["look"] == {"text": False, "night": True, "size": 34, "big_s": False, "big_l": False, "flat": False} == json.loads(get("/lib/look")[2]), again)
check("nothing in the book was changed", {f: f.read_bytes() for f in p.root.rglob("*") if f.is_file() and "db" not in f.name} == before)
ink = lambda **b: call("POST", "/lib/mark", {"book": "Pocketbook", **b}, cookie=ck)  # noqa: E731
one = json.loads(ink(action="add", key=keys[0], **{"from": 1, "to": 2})[2])
check("words are marked from the phone, and a page", one["marks"][0]["text"] == "White Rabbit" and ink(action="add", kind="page", key=keys[1])[0] == 200 and len(json.loads(get("/lib/marks" + B)[2])["marks"]) == 2, one)
check("a mark that makes no sense is refused", ink(action="add", key=keys[0], text="nowhere")[0] == 400 and ink(action="remove", id="nobody")[0] == 404 and ink(action="add", key="../x")[0] == 404)
shot = r.shelf.shot("Pocketbook", pages[1].capture_id)
check("the last capture says which of its pages are straightened", shot["pages"][0]["key"] == keys[1] and shot["pages"][0]["made"] > 0 and r.shelf.shot("Pocketbook", pages[3].capture_id)["pages"][0]["made"] == 0, shot)
check("a post without the header is refused", call("POST", "/lib/place", {"look": {}}, cookie=ck, header=False)[0] == 403)
bad = [f"/lib/page.jpg{B}&k=../../project", "/lib/book?b=../Pocketbook", "/lib/book?b=/etc", "/lib/book?b=Nobody", "/lib/settings" + B, "/lib/../state", "/lib/", "/lib/place", f"/lib/page.jpg{B}"]
check("no way around it", all(get(u)[0] in (400, 404) for u in bad), [(u, get(u)[0]) for u in bad])
check("too short a word is said, not a fault", get(f"/lib/find{B}&q=a")[0] == 400)
(p.root / ".trashed").write_text("")
check("a book in the bin is not shown", get("/lib/book" + B)[0] == 404 and not json.loads(get("/lib/books")[2])["books"])
r.disconnect()
check("a disconnected phone gets nothing", get("/lib/books")[0] == 401)
r.stop()
check("no picture may come from elsewhere, the own ones may", "img-src 'self'" in answers[0][1]["Content-Security-Policy"])
assert str(config.SCANS_ROOT) in str(p.root)
print("Result:", "all ok" if ok else "FAILED")
raise SystemExit(not ok)
