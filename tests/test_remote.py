"""The phone remote (beta): code, lock after wrong tries, only the few actions, nothing else reachable."""
import http.client
import json
import socket
import sys

from bookscan.app.remote import Remote

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


class Eng:
    running = True
    log = []

    def snapshot(self):
        return {"project": "Book", "mode": "auto", "paused": False, "status": "Ready", "pages": 12, "captures": 6, "state": "idle", "light": {"text": "good", "level": "ok", "hints": []}}

    def trigger(self):
        self.log.append("trigger")

    def pause(self, on):
        self.log.append(f"pause {on}")

    def undo(self):
        self.log.append("undo")


s = socket.socket()
s.bind(("127.0.0.1", 0))
port = s.getsockname()[1]
s.close()
eng = Eng()
r = Remote(lambda: eng, port - 1)
st = r.start()
check("on, with a six digit code", st["on"] and len(st["pin"]) == 6 and st["port"] == port, st)


def call(method, path, body=None, cookie=None, header=True):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    h = {"Content-Type": "application/json"}
    if header:
        h["X-JBS"] = "1"
    if cookie:
        h["Cookie"] = cookie
    c.request(method, path, json.dumps(body) if body is not None else None, h)
    resp = c.getresponse()
    data = resp.read()
    return resp.status, resp.getheader("Set-Cookie"), data


code, _, page = call("GET", "/")
check("the page is served", code == 200 and b"jbs remote" in page)
check("no state without a code", call("GET", "/state")[0] == 401)
check("no action without a code", call("POST", "/do", {"action": "trigger"})[0] == 401)
check("a post without the header is refused", call("POST", "/login", {"pin": r.pin}, header=False)[0] == 403)
wrong = "000000" if r.pin != "000000" else "111111"
check("a wrong code", call("POST", "/login", {"pin": wrong})[0] == 401)
code, cookie, _ = call("POST", "/login", {"pin": r.pin})
check("the right code gives a cookie", code == 200 and cookie and "HttpOnly" in cookie and "SameSite=Strict" in cookie, cookie)
ck = cookie.split(";")[0]
code, _, data = call("GET", "/state", cookie=ck)
check("the state", code == 200 and json.loads(data)["pages"] == 12, data)
check("an action", call("POST", "/do", {"action": "trigger"}, cookie=ck)[0] == 200 and eng.log == ["trigger"], eng.log)
check("pause goes to the engine", call("POST", "/do", {"action": "pause"}, cookie=ck)[0] == 200 and "pause True" in eng.log)
check("nothing else can be done", call("POST", "/do", {"action": "stop"}, cookie=ck)[0] == 400)
check("no other path", call("GET", "/api/projects", cookie=ck)[0] == 404 and call("GET", "/../etc/passwd", cookie=ck)[0] == 404)
for _ in range(6):
    last = call("POST", "/login", {"pin": wrong})[0]
check("after five wrong tries even the right code waits", last == 429 and call("POST", "/login", {"pin": r.pin})[0] == 429)
eng.running = False
check("no scan running: the page is told", json.loads(call("GET", "/state", cookie=ck)[2]) == {"running": False})
check("and an action says so", call("POST", "/do", {"action": "trigger"}, cookie=ck)[0] == 400)
import tempfile
import cv2
import numpy as np
import sqlite3
from pathlib import Path
with tempfile.TemporaryDirectory() as td:
    root = Path(td)
    (root / "raw").mkdir()
    cv2.imwrite(str(root / "raw" / "a.jpg"), np.full((300, 400, 3), 200, np.uint8))
    con = sqlite3.connect(root / "project.db")
    con.execute("CREATE TABLE captures (id INTEGER PRIMARY KEY, file TEXT)")
    con.execute("INSERT INTO captures VALUES (7, 'raw/a.jpg')")
    con.commit()
    con.close()
    eng.p = type("P", (), {"root": root})()
    base = eng.snapshot
    eng.snapshot = lambda: {**base(), "last_scan": 7}
    eng.running = True
    check("the last picture is not given without the code", call("GET", "/last.jpg")[0] == 401)
    got = call("GET", "/last.jpg", cookie=ck)
    check("the last capture comes as a small picture", got[0] == 200 and got[2][:2] == b"\xff\xd8", got[2][:80])
    eng.snapshot = base
    eng.running = False
r.stop()
import bookscan.app.remote as RM
RM.IDLE_OFF_S = 0.2
eng.running = False
r2 = Remote(lambda: eng, port - 1)
r2.start()
import time
time.sleep(0.6)
check("a forgotten remote switches itself off", not r2.status()["on"])
r.stop()
check("off again", not r.status()["on"])
try:
    call("GET", "/")
    check("closed", False)
except OSError:
    check("closed", True)
sys.exit(0 if ok else 1)
