"""The links of the book over the API: listed with what is known, one address asked only on request, never one that is not in the book
and never one in the own network."""
import http.client
import json
import sys
import threading

from bookscan.app import server as S
from bookscan.core.project import Project

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


p = Project.create("Linkbook")
rows = [{"page": 3, "key": "s000002_L", "text": "http://127.0.0.1:9/x"}, {"page": 5, "key": "s000003_R", "text": "mailto:a@b.c"}]
(p.root / "cache").mkdir(exist_ok=True)
(p.root / "cache" / "qr.json").write_text(json.dumps(rows), encoding="utf-8")
p.db.close()
srv = S.Server(("127.0.0.1", 0), S.Handler)
port = srv.server_port
threading.Thread(target=srv.serve_forever, daemon=True).start()


def call(method, path, body=None, header=True):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    h = {"Content-Type": "application/json"}
    if header:
        h["X-JBS"] = "1"
    c.request(method, path, json.dumps(body) if body is not None else None, h)
    r = c.getresponse()
    return r.status, json.loads(r.read() or b"{}")


code, d = call("GET", "/api/projects/Linkbook/links")
check("the list with what is known (nothing yet)", code == 200 and [x["web"] for x in d["links"]] == [True, False] and d["links"][0]["check"] is None, d)
check("a check needs the page's own header", call("POST", "/api/projects/Linkbook/links/check", {"address": rows[0]["text"]}, header=False)[0] == 403)
check("an address that is not in the book is not asked", call("POST", "/api/projects/Linkbook/links/check", {"address": "https://example.org/"})[0] == 400)
check("a mail address is not asked", call("POST", "/api/projects/Linkbook/links/check", {"address": "mailto:a@b.c"})[0] == 400)
code, d = call("POST", "/api/projects/Linkbook/links/check", {"address": rows[0]["text"]})
check("an address in the own network is refused, and the answer is kept", code == 200 and d["links"][0]["check"]["status"] == "refused", d)
srv.shutdown()
sys.exit(0 if ok else 1)
