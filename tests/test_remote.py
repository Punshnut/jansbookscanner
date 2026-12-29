"""The jbs Companion on the phone (beta): code, lock after wrong tries, only the few actions, nothing else reachable."""
import http.client
import json
import socket
import sys

from bookscan.app.remote import Remote, _parse_ifconfig, _parse_ip_addr, _parse_ipconfig, rank_addresses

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


# the address that is offered to the phone: the one of the network card, never the one of a VPN tunnel (the route to the outside often goes through that one,
# and no phone can reach it: "the browser does not load")
MAC = """lo0: flags=8049<UP,LOOPBACK,RUNNING,MULTICAST> mtu 16384
\tinet 127.0.0.1 netmask 0xff000000
en0: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500
\tinet 192.168.8.73 netmask 0xffffff00 broadcast 192.168.8.255
utun0: flags=8051<UP,POINTOPOINT,RUNNING,MULTICAST> mtu 1280
\tinet 10.162.92.41 --> 28.30.0.0 netmask 0xff000000
bridge100: flags=8863<UP> mtu 1500
\tinet 192.168.2.1 netmask 0xffffff00
"""
check("a VPN tunnel, loopback and a bridge are not offered, the network card is", rank_addresses(_parse_ifconfig(MAC)) == ["192.168.8.73"], rank_addresses(_parse_ifconfig(MAC)))
LIN = "2: eth0    inet 10.0.0.5/24 brd 10.0.0.255 scope global eth0\n3: wlan0    inet 192.168.1.20/24 brd 192.168.1.255 scope global wlan0\n4: docker0    inet 172.17.0.1/16 scope global docker0\n5: tun0    inet 10.8.0.2/24 scope global tun0\n"
check("Linux: Wi-Fi (192.168) before the cable (10.x), no docker, no tun", rank_addresses(_parse_ip_addr(LIN)) == ["192.168.1.20", "10.0.0.5"], rank_addresses(_parse_ip_addr(LIN)))
WIN = "Windows IP Configuration\n\nEthernet adapter vEthernet (WSL):\n   IPv4 Address. . . . . . . . . . . : 172.20.0.1\n\nWireless LAN adapter Wi-Fi:\n   IPv4 Address. . . . . . . . . . . : 192.168.178.23\n"
check("Windows: Wi-Fi, not the virtual adapter", rank_addresses(_parse_ipconfig(WIN)) == ["192.168.178.23"], rank_addresses(_parse_ipconfig(WIN)))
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
check("the page is served", code == 200 and b"jbs Companion" in page)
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
check("no scan running: the page is told", json.loads(call("GET", "/state", cookie=ck)[2]).get("running") is False and json.loads(call("GET", "/state", cookie=ck)[2]).get("layout") == "other")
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
# the phones that are connected: listed, one can be logged out, a new code logs all of them out
st0 = r.status()
check("the connected phone is listed", len(st0["devices"]) >= 1 and "ip" in st0["devices"][0] and "token" not in json.dumps(st0), st0["devices"])
dev = st0["devices"][0]["id"]
r.disconnect("nonexistent")
check("an unknown device changes nothing", r.status()["devices"] == st0["devices"])
check("a state request of a logged-in phone works", call("GET", "/state", cookie=ck)[0] == 200)
n = r.disconnect(dev)
check("one phone is logged out", n == 1 and call("GET", "/state", cookie=ck)[0] == 401, n)
r.fails.clear()                                          # (the wrong tries of the test above would still make it wait)
code, ck2, _ = call("POST", "/login", {"pin": r.pin})
ck2 = ck2.split(";")[0]
check("it can log in again with the code", code == 200 and call("GET", "/state", cookie=ck2)[0] == 200)
old_pin = r.pin
r.new_code()
check("a new code logs everybody out and the old code is of no use", r.pin != old_pin and call("GET", "/state", cookie=ck2)[0] == 401 and call("POST", "/login", {"pin": old_pin})[0] == 401)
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

# the phone follows what the computer shows: the layout, the language, and a few harmless requests for the view that is open
class Idle:
    running = False


rv = Remote(lambda: Idle(), 8765)
check("no computer page: layout other", rv.state()["layout"] == "other" and not rv.state()["computer"])
rv.sync({"view": "read", "lang": "de", "project": "Book", "reader": {"at": 4, "total": 50, "label": "5", "single": False, "loupe": False}})
st = rv.state()
check("reading view: layout and language follow", st["layout"] == "read" and st["lang"] == "de" and st["reader"]["total"] == 50, st)
rv.act("page_next")
queued = rv.sync(None, 0)["cmds"]
check("a page turn is queued for the computer's page", [c["action"] for c in queued] == ["page_next"], queued)
check("taken ones are not given twice", rv.sync(None, queued[-1]["id"])["cmds"] == [])
try:
    rv.act("scroll_down")
    check("a request for another view is refused", False)
except ValueError:
    check("a request for another view is refused", True)
rv.sync({"view": "pages", "lang": "en"})
check("pages view: layout", rv.state()["layout"] == "pages")
rv.act("scroll_down")
rv.sync({"view": "export", "lang": "en", "job": {"kind": "export", "project": "Book", "pct": 41.5}})
st = rv.state()
check("another view: greyed scan layout, the work in progress is shown", st["layout"] == "other" and st["job"]["pct"] == 41.5, st)
try:
    rv.act("page_next")
    check("nothing can be turned outside the reader", False)
except ValueError:
    check("nothing can be turned outside the reader", True)
rv.sync({"view": "scan", "lang": "es", "calm": {"m": 0.4, "on": 6, "off": 1.8, "level": "green", "text": "ok"}})
check("scan view without a scan: idle layout with the calm gauge", rv.state()["layout"] == "scan_idle" and rv.state()["calm"]["m"] == 0.4)
rv.sync({"view": "read; <script>", "lang": "en<>", "reader": {"at": "x", "total": 10 ** 9}})
check("the report of the page is cleaned", rv.context["view"] == "readscript" and rv.context["lang"] == "en" and rv.context["reader"]["at"] == 0, rv.context)
rv.ctx_t -= 30
check("a closed page is noticed", rv.state()["layout"] == "other" and not rv.state()["computer"])

check("the phone is told when jbs is closing", rv.state()["closing"] is False and (setattr(rv, "closing", True) or rv.state()["closing"] is True))
check("scan messages follow the language of the computer", rv._tr("Turn the page", "de") == "Seite umblättern" and rv._tr("some unknown text", "de") == "some unknown text" and rv._tr("Turn the page", "en") == "Turn the page")
check("the phone page draws the logo and has a closing screen", 'id="wm-jbs"' in __import__("bookscan.app.remote", fromlist=["PAGE"]).PAGE and 'id="bye"' in __import__("bookscan.app.remote", fromlist=["PAGE"]).PAGE)

# several jbs pages are open: the phone follows the one that is visible and in use, and only that page gets the phone's requests
rm = Remote(lambda: Idle(), 8765)
rm.sync({"page": "aaa", "view": "read", "lang": "en", "visible": True, "focus": True, "idle": 2, "reader": {"at": 1, "total": 9}})
rm.sync({"page": "bbb", "view": "home", "lang": "en", "visible": False, "focus": False, "idle": 5})
check("the page in use decides, not the one that reported last", rm.state()["layout"] == "read", rm.state())
rm.act("page_next")
check("the request goes to that page only", [c["action"] for c in rm.sync({"page": "aaa", "view": "read", "lang": "en", "visible": True, "focus": True, "idle": 2, "reader": {"at": 1, "total": 9}}, 0)["cmds"]] == ["page_next"]
      and rm.sync({"page": "bbb", "view": "home", "lang": "en", "visible": False, "focus": False, "idle": 5}, 0)["cmds"] == [])
rm.sync({"page": "bbb", "view": "pages", "lang": "en", "visible": True, "focus": True, "idle": 0.5})
rm.sync({"page": "aaa", "view": "read", "lang": "en", "visible": True, "focus": False, "idle": 40, "reader": {"at": 1, "total": 9}})
check("when the other page is used now, the phone follows it", rm.state()["layout"] == "pages", rm.state())
rm.pages["bbb"]["t"] -= 30
rm.sync(None)
check("a closed page is forgotten and the next one takes over", rm.state()["layout"] in ("read", "other"), rm.state())
sys.exit(0 if ok else 1)
