"""The next book like the one before: settings, language and rights are handed on, title and page count are not."""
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


a = Project.create("Series one")
a.set_setting("ocr_langs", "eng")
a.set_setting("denoise", 9)
a.set_setting("expected_pages", 300)
a.set_meta("language", "en")
a.set_meta("rights", "Private copy")
a.set_meta("author", "Somebody")
a.db.close()
srv = S.Server(("127.0.0.1", 0), S.Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()


def post(body):
    c = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=20)
    c.request("POST", "/api/projects", json.dumps(body), {"Content-Type": "application/json", "X-JBS": "1"})
    r = c.getresponse()
    return r.status, json.loads(r.read() or b"{}")


code, d = post({"name": "Series two", "like": "Series_one"})
check("created", code == 201, (code, d))
b = Project.open("Series two")
check("settings taken over", b.own_settings().get("ocr_langs") == "eng" and b.own_settings().get("denoise") == 9, b.own_settings())
check("the page count of one book is not", "expected_pages" not in b.own_settings())
check("language and rights are, the author is not", b.get_meta("language") == "en" and b.get_meta("rights") == "Private copy" and not b.get_meta("author"))
b.db.close()
check("a book that does not exist is refused", post({"name": "Series three", "like": "Nothing_here"})[0] == 400)
srv.shutdown()
sys.exit(0 if ok else 1)
