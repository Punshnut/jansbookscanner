"""Pictures, tables and formulas for the reader: where they stand, and the enlarged part of the page."""
import http.client
import json
import sys
import threading

import cv2
import numpy as np

from bookscan.app import server as S
from bookscan.core.project import Project

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


p = Project.create("Figbook")
(p.root / "cache" / "processed").mkdir(parents=True, exist_ok=True)
cv2.imwrite(str(p.root / "cache" / "processed" / "s000001_R_flat.jpg"), np.full((2000, 1000, 3), 200, np.uint8))
(p.root / "cache" / "figures.json").write_text(json.dumps([
    {"number": 1, "part": "", "page": "s000001_R", "share": [0.1, 0.5, 0.9, 0.7], "file": "Figbook_figures/figure001.jpg", "caption": "Abb. 1 X", "own": "Abb. 1", "size": [800, 400]},
    {"number": 0, "part": "cover", "page": "s000001_R", "share": [0, 0, 1, 1], "file": "Figbook_figures/cover.jpg", "caption": "", "own": "", "size": [1, 1]}]))
(p.root / "cache" / "science.json").write_text(json.dumps({"version": 1, "blocks": [
    {"kind": "table", "page": "s000001_R", "box": [100, 200, 900, 600], "number": 2, "tag": "", "label": "5", "size": [1000, 2000], "rows": [["a", "b"], ["1", "2"]]},
    {"kind": "formula", "page": "s000001_R", "box": [100, 100, 500, 150], "number": 1, "tag": "(3.1)", "label": "5", "size": None}]}))
p.db.close()
srv = S.Server(("127.0.0.1", 0), S.Handler)
port = srv.server_port
threading.Thread(target=srv.serve_forever, daemon=True).start()


def get(path):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    c.request("GET", path)
    r = c.getresponse()
    return r.status, r.read()


code, data = get("/api/projects/Figbook/figures")
items = json.loads(data)["figures"]
check("a picture, a table, no cover part, no block without a size", [(i["kind"], i["number"]) for i in items] == [("figure", 1), ("table", 2)], items)
check("the table's place as shares of the page", items[1]["share"] == [0.1, 0.1, 0.9, 0.3], items[1])
code, data = get("/api/projects/Figbook/" + items[1]["src"])
img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
check("the enlarged table is a crop at full size", code == 200 and abs(img.shape[1] - 800 - 12) <= 4 and abs(img.shape[0] - 400 - 12) <= 4, None if img is None else img.shape)
check("a wrong key is refused", get("/api/projects/Figbook/images/crop/..%2Fx?b=0,0,1,1")[0] in (400, 404))
check("a wrong box is refused", get("/api/projects/Figbook/images/crop/s000001_R?b=0.5,0.5,0.2,0.2")[0] in (400, 404))
def post(path, body):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    c.request("POST", path, json.dumps(body), {"Content-Type": "application/json", "X-JBS": "1"})
    r = c.getresponse()
    return r.status, json.loads(r.read() or b"{}")


check("the table's rows come with it", items[1]["rows"] == [["a", "b"], ["1", "2"]], items[1])
code, d = post("/api/projects/Figbook/tables/edit", {"page": "s000001_R", "share": items[1]["share"], "rows": [["a", "b"], ["1", "22"], ["3", "4"]]})
check("a corrected table is kept", code == 200 and d["rows"][1] == ["1", "22"], d)
code, data = get("/api/projects/Figbook/science/table/2.csv")
check("and the CSV shows it at once", code == 200 and b"1,22" in data and b"3,4" in data, data)
check("a wrong page is refused", post("/api/projects/Figbook/tables/edit", {"page": "nope", "share": [0, 0, 1, 1], "rows": [["x"]]})[0] == 400)
check("a table without cells is refused", post("/api/projects/Figbook/tables/edit", {"page": "s000001_R", "share": [0.1, 0.1, 0.9, 0.3], "rows": []})[0] == 400)
from bookscan.science import table_edits as TE  # noqa: E402
edits = TE.load(p.root)
check("it is found again at the place of the table", TE.for_table(edits, "s000001_R", [0.11, 0.11, 0.9, 0.31])[1] == ["1", "22"] and TE.for_table(edits, "s000001_R", [0.0, 0.8, 0.3, 0.9]) is None)
srv.shutdown()
sys.exit(0 if ok else 1)
