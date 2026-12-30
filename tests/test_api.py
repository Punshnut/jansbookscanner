"""End-to-end API test: starts the real server (fake camera, temporary project root) and drives it over HTTP.

Covers project handling, validation and security (Host/Origin check, path traversal, bad JSON, bad settings),
scanning with the fake camera (start/trigger/undo/stop, second capture for maps), page editing, jobs
(process/export), images, search, EPUB and the SSE stream.

Usage: .venv/bin/python -m tests.test_api
"""
from __future__ import annotations
# The fixtures are real photographs and stay private (not in the public repository): without them this test has nothing to look at.
import sys as _sys
from pathlib import Path as _Path
if not (_Path(__file__).resolve().parent / "fixtures").is_dir():
    print("SKIP: tests/fixtures (real photos, kept private) is not in this checkout")
    _sys.exit(0)

import http.client
import json
import numpy as np
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures"
BAD: list[str] = []


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Client:
    """Small HTTP client for the server under test."""
    def __init__(self, port: int):
        self.port = port

    def call(self, method: str, path: str, body=None, headers: dict | None = None, raw: bytes | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        h = dict(headers or {})
        data = raw
        if body is not None:
            data = json.dumps(body).encode()
            h.setdefault("Content-Type", "application/json")
        conn.request(method, path, body=data, headers=h)
        r = conn.getresponse()
        payload = r.read()
        conn.close()
        try:
            return r.status, json.loads(payload)
        except Exception:  # noqa: BLE001
            return r.status, payload

    def get(self, path, **kw): return self.call("GET", path, **kw)
    def post(self, path, body=None, **kw): return self.call("POST", path, body if body is not None else {}, **kw)
    def patch(self, path, body, **kw): return self.call("PATCH", path, body, **kw)


def check(name: str, cond: bool, detail=""):
    print(("OK  " if cond else "FAIL"), name, "" if cond else f"-> {detail}"[:240])
    if not cond:
        BAD.append(name)


def wait_for(fn, timeout=60.0, step=0.3):
    """Poll fn until it returns something truthy or the timeout passes."""
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(step)
    return None


def main() -> int:
    """Start the server on a temporary project root with the fake camera, run all checks, shut it down."""
    tmp = Path(tempfile.mkdtemp(prefix="jbs-test-"))
    cam_dir = tmp / "cam"
    cam_dir.mkdir()
    for name in ("real4.jpg", "real5.jpg", "erster.jpg"):
        shutil.copy(FIX / name, cam_dir / name)
    env = {**os.environ, "JBS_HOME": str(tmp / "Scans"), "JBS_FAKE_CAMERA": str(cam_dir), "JBS_REPORT_DIR": str(tmp)}

    def start_server():
        port = free_port()
        proc = subprocess.Popen([sys.executable, "-m", "bookscan", "ui", "--port", str(port), "--no-browser"], cwd=ROOT, env=env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        client = Client(port)
        if not wait_for(lambda: _alive(port) and client.get("/api/health")[0] == 200, 30):
            raise RuntimeError("server did not start: " + proc.stderr.read().decode()[-500:])
        return proc, client

    srv, c = start_server()
    try:
        run_checks(c, tmp)
        srv = crash_recovery(srv, start_server, c, tmp / "Scans")
    finally:
        srv.terminate()
        try:
            srv.wait(10)
        except subprocess.TimeoutExpired:
            srv.kill()
        shutil.rmtree(tmp, ignore_errors=True)
    print("Result:", "all ok" if not BAD else f"{len(BAD)} failures: {', '.join(BAD)}")
    return 1 if BAD else 0


def crash_recovery(srv, start_server, c: Client, root: Path):
    """Parallel load, then kill the server in the middle of a scan: restart must work and the lock must not block."""
    from concurrent.futures import ThreadPoolExecutor
    name = "API_Test"
    base = f"/api/projects/{name}"
    with ThreadPoolExecutor(16) as ex:
        codes = list(ex.map(lambda i: c.get(f"{base}/pages" if i % 2 else "/api/health")[0], range(48)))
    check("48 parallel requests", all(x == 200 for x in codes), set(codes))
    two = [c.post(f"{base}/jobs", {"kind": "process"})[1]["id"] for _ in range(2)]
    check("queued jobs both finish", wait_for(lambda: all(any(j["id"] == i and j["state"] in ("done", "error") for j in c.get("/api/jobs")[1]) for i in two), 240) is not None)
    n_before = len(c.get(f"{base}/pages")[1])
    c.post("/api/scan/start", {"project": name, "mode": "manual"})
    time.sleep(1.5)
    c.post("/api/scan/trigger")
    time.sleep(2.5)
    srv.kill()                                    # simulated crash (SIGKILL): the lock file stays behind
    srv.wait(10)
    check("stale lock left behind by the crash", (root / name / ".lock").exists())
    srv, c = start_server()
    st, info = c.get(base)
    check("project opens after crash", st == 200 and info["pages"] >= n_before, (st, info))
    check("no half-written raw file", not list((root / name / "raw").rglob("*.tmp")))
    st, s = c.post("/api/scan/start", {"project": name, "mode": "manual"})
    check("scan restarts despite stale lock", st in (200, 202) and s.get("running"), (st, s))
    c.post("/api/scan/stop")
    wait_for(lambda: not c.get("/api/scan")[1]["running"], 15)
    check("consistent after crash", len(c.get(f"{base}/pages")[1]) >= n_before)
    return srv


def _alive(port: int) -> bool:
    """Is something listening on the port?"""
    try:
        socket.create_connection(("127.0.0.1", port), 0.5).close()
        return True
    except OSError:
        return False


def run_checks(c: Client, tmp: Path):
    """The API scenario in order: security, projects, scanning, pages, import, export jobs, search and events."""
    # ---- basics, static files, security
    st, h = c.get("/api/health")
    check("health", st == 200 and h.get("motto") and "tools" in h, h)
    st, cams = c.get("/api/cameras")
    check("camera list", st == 200 and isinstance(cams, list), cams)
    for f in ("/", "/app.js", "/i18n.js", "/style.css"):
        check(f"static {f}", c.get(f)[0] == 200)
    check("host header check", c.get("/api/health", headers={"Host": "evil.example.com"})[0] == 403)
    check("origin check on POST", c.post("/api/projects", {"name": "x"}, headers={"Origin": "http://evil.example.com"})[0] == 403)
    check("unknown endpoint -> 404", c.get("/api/nope")[0] == 404)
    check("static traversal blocked", c.get("/../core/project.py")[0] in (403, 404) and c.get("/%2e%2e/core/project.py")[0] in (403, 404))
    check("invalid JSON -> 400", c.call("POST", "/api/projects", raw=b"{not json", headers={"Content-Type": "application/json"})[0] == 400)
    check("JSON array body -> 400", c.call("POST", "/api/projects", raw=b"[1,2]", headers={"Content-Type": "application/json"})[0] == 400)
    try:     # the server may refuse before the whole body is sent (broken pipe) or answer 400/413
        big = c.call("POST", "/api/projects", raw=b"{" + b" " * 1_100_000 + b"}", headers={"Content-Type": "application/json"})[0] in (400, 413)
    except (BrokenPipeError, ConnectionResetError):
        big = True
    check("oversized body refused", big)

    # ---- projects: create, validate, traversal
    st, sh = c.post("/api/projects", {"name": "Sheets", "profile": "sheet"})
    check("create with a material profile", st == 201 and sh["settings"]["layout"] == "single" and sh["settings"]["ocr"] is True, sh)
    check("create with an unknown profile -> 400", c.post("/api/projects", {"name": "Nope", "profile": "zzz"})[0] == 400)
    check("create without name -> 400", c.post("/api/projects", {"name": ""})[0] == 400)
    st, p = c.post("/api/projects", {"name": "API Test", "layout": "double", "author": "Tester", "year": "2026"})
    check("create project", st == 201 and p["name"] == "API_Test", (st, p))
    name = p["name"]
    st, p2 = c.post("/api/projects", {"name": "..", "base": "/tmp"})
    check("name '..' cannot escape", st == 201 and p2["name"] not in ("..", "") and (tmp / "Scans" / p2["name"] / "project.db").exists(), (st, p2))
    check("project listed", any(x["name"] == name for x in c.get("/api/projects")[1]))
    check("traversal in project name", c.get("/api/projects/..%2F..%2Fetc")[0] in (400, 404))
    check("absolute path as project", c.get("/api/projects/%2Ftmp")[0] in (400, 404))
    check("leading dot rejected", c.get("/api/projects/.hidden")[0] in (400, 404))
    check("unknown project -> 404", c.get("/api/projects/DoesNotExist")[0] == 404)
    base = f"/api/projects/{name}"
    # settings validation
    check("unknown setting -> 400", c.patch(base, {"settings": {"evil": 1}})[0] == 400)
    check("wrong type -> 400", c.patch(base, {"settings": {"out_dpi": "abc"}})[0] == 400)
    check("out of range -> 400", c.patch(base, {"settings": {"out_dpi": 99999}})[0] == 400)
    check("bad choice -> 400", c.patch(base, {"settings": {"layout": "triple"}})[0] == 400)
    check("bool as number -> 400", c.patch(base, {"settings": {"auto_shots": True}})[0] == 400)
    check("atomic: nothing saved on error", c.get(base)[1]["settings"]["out_dpi"] == 400)
    check("unknown metadata -> 400", c.patch(base, {"metadata": {"hack": "x"}})[0] == 400)
    st, info = c.patch(base, {"settings": {"auto_shots": 1, "mode": "manual", "settle_s": 0.2, "out_dpi": 200, "bw_dpi": 300, "page_identity": False}, "metadata": {"title": "API Test Book"}})
    check("valid settings saved", st == 200 and info["settings"]["out_dpi"] == 200 and info["metadata"]["title"] == "API Test Book", info)
    check("delete project refused", c.call("DELETE", base)[0] == 400)

    # ---- scanning with the fake camera
    check("camera snapshot", c.get("/api/camera/snapshot.jpg")[0] == 200)
    st, ov = c.post("/api/camera/overlay", {"objects": False, "book": True})
    check("overlay config", st == 200 and ov.get("config", {}).get("objects") is False, ov)
    check("trigger without scan -> 400", c.post("/api/scan/trigger")[0] == 400)
    check("start: bad 'after' -> 400", c.post("/api/scan/start", {"project": name, "after": 99})[0] == 400)
    st, s = c.post("/api/scan/start", {"project": name, "mode": "manual"})
    check("scan start", st in (200, 202) and s.get("running"), (st, s))
    check("second start refused", c.post("/api/scan/start", {"project": name})[0] == 400)
    check("other project refused while scanning", c.post("/api/scan/start", {"project": p2["name"]})[0] == 400)
    time.sleep(1.5)
    for n in (1, 2):
        c.post("/api/scan/trigger")
        for _ in range(60):          # wait for the capture instead of a fixed pause (slow machines, parallel runs)
            time.sleep(0.5)
            if c.get("/api/scan")[1].get("captures", 0) >= n and c.get("/api/scan")[1].get("state") != "capturing":
                break
        time.sleep(0.6)
    st, s = c.get("/api/scan")
    check("two captures saved (4 pages)", s["pages"] == 4 and s["captures"] == 2, s)
    check("undo", c.post("/api/scan/undo")[0] in (200, 202) and wait_for(lambda: c.get("/api/scan")[1]["pages"] == 2, 10) is not None)
    c.post("/api/scan/trigger")
    time.sleep(2.2)
    c.post("/api/scan/pause")
    check("pause", c.get("/api/scan")[1]["paused"] is True)
    c.post("/api/scan/resume")
    check("mode switch", c.post("/api/scan/mode", {"mode": "auto"})[0] in (200, 202))
    c.post("/api/scan/mode", {"mode": "manual"})
    check("stop", c.post("/api/scan/stop")[0] in (200, 202) and wait_for(lambda: not c.get("/api/scan")[1]["running"], 15) is not None)
    check("lock released after stop", not (tmp / "Scans" / name / ".lock").exists())

    # ---- pages
    st, pages = c.get(f"{base}/pages")
    check("pages listed", st == 200 and len(pages) == 4, len(pages) if isinstance(pages, list) else pages)
    check("bad position -> 400", c.post(f"{base}/pages/99/label", {"label": "1"})[0] == 400)
    check("bad action -> 404", c.post(f"{base}/pages/1/explode")[0] == 404)
    check("label", c.post(f"{base}/pages/1/label", {"label": "IV"})[0] == 200)
    check("bad type -> 400", c.post(f"{base}/pages/1/type", {"type": "nonsense"})[0] == 400)
    check("type", c.post(f"{base}/pages/1/type", {"type": "chapter"})[0] == 200)
    check("bad mode -> 400", c.post(f"{base}/pages/1/mode", {"mode": "weird"})[0] == 400)
    check("mode", c.post(f"{base}/pages/2/mode", {"mode": "fullbleed"})[0] == 200)
    check("stitch needs 2 pages -> 400", c.post(f"{base}/pages/1/stitch", {"positions": []})[0] == 400)
    check("stitch bad position -> 400", c.post(f"{base}/pages/1/stitch", {"positions": [77]})[0] == 400)
    check("stitch", c.post(f"{base}/pages/2/stitch", {"positions": [4]})[0] == 200)
    st, pages = c.get(f"{base}/pages")
    check("stitch recorded", pages[1]["overrides"].get("stitch") and pages[3]["overrides"].get("stitch_into"), pages[1])
    check("unstitch", c.post(f"{base}/pages/2/stitch", {"clear": True})[0] == 200 and not c.get(f"{base}/pages")[1][3]["overrides"].get("stitch_into"))
    check("move", c.post(f"{base}/pages/4/move", {"after": 1})[0] == 200)
    check("move bad value -> 400", c.post(f"{base}/pages/4/move", {"after": "x"})[0] == 400)
    check("delete", c.post(f"{base}/pages/4/delete", {})[0] == 200 and len(c.get(f"{base}/pages")[1]) == 3)
    check("trash listed", len(c.get(f"{base}/trash")[1]) >= 1)
    trash = c.get(f"{base}/trash")[1]
    check("restore", c.post(f"{base}/restore", {"scan": trash[0]["id"]})[0] == 200 and len(c.get(f"{base}/pages")[1]) >= 3)
    c.post(f"{base}/pages/1/type", {"type": "image"})
    st, ap = c.post(f"{base}/pages/1/apply", {"scope": "following", "fields": ["type"]})
    check("apply: the type of the first page goes to the following pages", st == 200 and len(ap["changed"]) == len(ap["pages"]) - 1 and all(x["overrides"].get("ptype") == "image" for x in ap["pages"][1:]), ap if st != 200 else ap["changed"])
    check("apply with a wrong scope -> 400", c.post(f"{base}/pages/1/apply", {"scope": "sideways"})[0] == 400)
    c.post(f"{base}/pages/1/type", {"type": "auto"})
    c.post(f"{base}/pages/1/apply", {"scope": "all", "fields": ["type"]})
    st, mk = c.post(f"{base}/pages/1/mark", {"value": "retake"})
    check("mark a page for retake", st == 200 and mk["pages"][0]["overrides"].get("mark") == "retake", mk)
    check("bad mark -> 400", c.post(f"{base}/pages/1/mark", {"value": "maybe"})[0] == 400)
    st, mk = c.post(f"{base}/pages/1/mark", {"value": "none"})
    check("clear the mark", st == 200 and "mark" not in mk["pages"][0]["overrides"])
    before = c.get(f"{base}/pages")[1]
    pg0 = before[0]
    c.post(f"{base}/pages/1/delete", {})
    check("one page deleted", len(c.get(f"{base}/pages")[1]) == len(before) - 1)
    check("undo: restore just that page", c.post(f"{base}/restore", {"scan": pg0["scan"], "part": pg0["part"]})[0] == 200
          and [x["key"] for x in c.get(f"{base}/pages")[1]] == [x["key"] for x in before])
    check("restore bad scan -> 400/404", c.post(f"{base}/restore", {"scan": "x"})[0] in (400, 404))

    # ---- images
    st, pages = c.get(f"{base}/pages")
    p1 = pages[0]
    check("thumb", c.get(f"{base}/images/thumb/{p1['scan']}")[0] == 200)
    check("raw image", c.get(f"{base}/images/raw/{p1['scan']}?w=400")[0] == 200)
    check("bad scan id -> 4xx", c.get(f"{base}/images/raw/999")[0] in (400, 404))
    check("garbage image key -> 4xx", c.get(f"{base}/images/page/..%2F..%2Fproject")[0] in (400, 404))
    check("unknown image kind -> 404", c.get(f"{base}/images/evil/1")[0] == 404)

    # ---- import of existing pictures: upload -> plan -> job
    import cv2 as _cv
    _rng = np.random.default_rng(7)
    _img = np.full((900, 1300, 3), 235, np.uint8)
    for _i in range(200):
        _cv.putText(_img, "".join(_rng.choice(list("abcdefgnoprstu"), 6)), (int(_rng.integers(30, 1100)), int(_rng.integers(40, 860))), _cv.FONT_HERSHEY_SIMPLEX, float(_rng.uniform(.6, 1.2)), (30, 30, 30), 2)
    _jpg = _cv.imencode(".jpg", _img)[1].tobytes()
    st, up = c.call("POST", f"{base}/import/upload?name=a.jpg&batch=t1", raw=_jpg)
    check("import upload", st == 200 and "path" in up, up)
    check("import upload refuses other files", c.call("POST", f"{base}/import/upload?name=a.exe&batch=t1", raw=b"x")[0] == 400)
    st, pl = c.post(f"{base}/import/plan", {"paths": [up["path"]]})
    check("import plan sees the picture as a double page", st == 200 and pl["pages"] == 2, pl)
    st, th = c.get(f"{base}/import/thumb?file=" + urllib.parse.quote(pl["items"][0]["file"]))
    check("import thumbnail of a planned file", st == 200 and isinstance(th, bytes) and th[:2] == b"\xff\xd8", st)
    check("import thumbnail refuses other files", c.get(f"{base}/import/thumb?file=%2Fetc%2Fpasswd")[0] == 404)
    c.patch(base, {"settings": {"repair_mode": "ask"}})            # the picture is the same one as the pages before: only asking keeps it from being made once by itself
    n0 = len(c.get(f"{base}/pages")[1])
    st, job = c.post(f"{base}/jobs", {"kind": "import", "paths": [up["path"]]})
    done = wait_for(lambda: next((j for j in c.get("/api/jobs")[1] if j["id"] == job["id"] and j["state"] in ("done", "error")), None), 120)
    check("import job done", done and done["state"] == "done" and done["result"]["imported"] == 1, done)
    check("import added two pages", len(c.get(f"{base}/pages")[1]) == n0 + 2)

    st, dl = c.get(f"{base}/documents")
    check("documents are listed (one, until a document is marked)", st == 200 and len(dl["documents"]) >= 1 and dl["bulk"] is False, dl)
    st, fin = c.post(f"{base}/documents/finish", {})
    check("finishing a document says which one and what it could be called", st == 200 and fin["document"]["index"] == dl["documents"][-1]["index"] and fin["default"], fin)
    st, again = c.post(f"{base}/documents/finish", {})
    check("finishing twice without a new page is refused", st == 400, again)
    st, nm = c.post(f"{base}/documents/name", {"index": fin["document"]["index"], "name": "2025-03-14 Test/Brief"})
    check("the name is kept (and made safe)", st == 200 and nm["document"]["name"] == "2025-03-14 Test Brief", nm)
    st, full = c.get(f"{base}/documents?full=1")
    check("the documents come with their pages", st == 200 and full["documents"] and full["documents"][0]["keys"], full)
    st, sp = c.post(f"{base}/documents/split", {"position": 2})
    check("a new document can begin at a page", st == 200 and len(sp["documents"]) >= 2, sp)
    st, mg = c.post(f"{base}/documents/merge", {"index": 2})
    check("and be joined again", st == 200 and len(mg["documents"]) == len(sp["documents"]) - 1, mg)
    st, sg = c.post(f"{base}/documents/suggest", {"index": fin["document"]["index"]})
    check("a suggestion call answers, with what was read and the regions", st == 200 and isinstance(sg["names"], list) and "read" in sg and isinstance(sg["regions"], list), sg)
    st, rg = c.get("/api/regions?lang=de")
    check("the regions are listed in the language asked for", st == 200 and any(r["id"] == "de" and r["title"].startswith("Deutschland") for r in rg), rg)
    st, ch = c.patch(base, {"settings": {"doc_regions": ["fr", "es"], "doc_type_words": "Kita=Kindergarten"}})
    check("the regions and the own words are settings", st == 200, ch)
    st, sg2 = c.post(f"{base}/documents/suggest", {"index": fin["document"]["index"], "region": "fr", "kind": "Facture"})
    check("the mask can say how to read, and what kind it is", st == 200 and sg2["read"]["type"] == "Facture" and sg2["regions"] == ["fr", "es"], sg2)
    c.patch(base, {"settings": {"doc_regions": []}})

    st, pr = c.get("/api/profiles?lang=de")
    check("profiles listed in German", st == 200 and any(x["name"] == "research" and x["title"] == "Forschung" for x in pr), pr)
    st, ch = c.post(f"{base}/profile", {"name": "small"})
    check("profile applies", st == 200 and "out_dpi" in ch["changed"], ch)
    check("unknown profile -> 400", c.post(f"{base}/profile", {"name": "nope"})[0] == 400)
    c.post(f"{base}/profile", {"name": "research"})                  # back to all three PDFs for the exports below
    st, hl = c.get(f"{base}/health")
    check("health card endpoint", st == 200 and hl["overall"] in ("ok", "warn", "bad", "none") and len(hl["rows"]) == 6, hl)
    pk = c.get(f"{base}/pages")[1][0]["key"]
    st, nt = c.post(f"{base}/notes", {"key": pk, "text": "Merken", "quote": "ein Satz"})
    check("add a note", st == 201 and nt["id"], nt)
    check("note on an unknown page -> 400", c.post(f"{base}/notes", {"key": "s999_F", "text": "x"})[0] == 400)
    check("notes listed", len(c.get(f"{base}/notes")[1]) == 1)
    check("delete a note", c.call("DELETE", f"{base}/notes/{nt['id']}")[0] == 200 and c.get(f"{base}/notes")[1] == [])
    check("coach endpoint answers (empty when nothing is said)", c.get(f"{base}/coach")[0] == 200)
    st, pf = c.get(f"{base}/preflight")
    check("preflight endpoint", st == 200 and pf["overall"] in ("ok", "warn", "bad") and any(i["key"] == "length" for i in pf["items"]), pf)
    st, cl = c.get("/api/cleanup")
    check("cleanup overview lists the projects with sizes", st == 200 and cl["free_gb"] > 0 and any(x["name"] for x in cl["projects"]), cl)
    st, cr = c.post(f"{base}/cleanup", {"level": "light"})
    check("clear temporary files of a project", st == 200 and "freed_mb" in cr, cr)
    check("unknown cleanup level -> 400", c.post(f"{base}/cleanup", {"level": "x"})[0] == 400)
    st, fk = c.get(f"{base}/fsck")
    check("fsck endpoint", st == 200 and fk["errors"] == [] and "sealed" in fk, fk)
    st, rp = c.post(f"/api/report?project={name}")
    check("report endpoint", st == 200 and rp["path"].endswith(".zip"), rp)
    st, ev = c.get(f"{base}/evenness")
    check("evenness endpoint", st == 200 and "captures" in ev and "summary" in ev, ev)
    # ---- find in the book, chapters
    st, rows = c.get(f"{base}/find?q=wasser")
    check("find without OCR text gives an empty list", st == 200 and rows == [])
    check("find needs two characters", c.get(f"{base}/find?q=a")[0] == 400)
    check("hits of an unknown page are empty", c.get(f"{base}/hits?key=nope&q=wasser")[1] == {"boxes": []})
    check("hits refuse path tricks", c.get(f"{base}/hits?key=..%2F..%2Fproject&q=wasser")[1] == {"boxes": []})
    check("chapters without a table of contents", c.get(f"{base}/chapters") == (200, []))

    # ---- jobs: process + export (no OCR to keep the test fast)
    check("bad job kind -> 400", c.post(f"{base}/jobs", {"kind": "format-disk"})[0] == 400)
    st, job = c.post(f"{base}/jobs", {"kind": "process"})
    check("process job accepted", st == 202, (st, job))
    done = wait_for(lambda: next((j for j in c.get("/api/jobs")[1] if j["id"] == job["id"] and j["state"] in ("done", "error")), None), 240)
    check("process job done", bool(done) and done["state"] == "done", done)
    st, job = c.post(f"{base}/jobs", {"kind": "export", "ocr": False})
    done = wait_for(lambda: next((j for j in c.get("/api/jobs")[1] if j["id"] == job["id"] and j["state"] in ("done", "error")), None), 300)
    check("export job done", bool(done) and done["state"] == "done", done)
    files = c.get(base)[1]["files"]
    for ext in ("color.pdf", "gray.pdf", "bw.pdf", "report.md"):
        check(f"export file {ext}", any(f.endswith(ext) for f in files), list(files))
    rep = next(f for f in files if f.endswith("report.md"))
    st, data = c.get(f"{base}/files/{rep}")
    check("report has the health card", st == 200 and b"## Health of this copy" in data, st)
    pdf = next(f for f in files if f.endswith("color.pdf"))
    st, data = c.get(f"{base}/files/{pdf}")
    check("download PDF", st == 200 and data[:5] == b"%PDF-", st)
    import urllib.request as UR

    def part(rng, **more):
        try:
            with UR.urlopen(UR.Request(f"http://127.0.0.1:{c.port}{base}/files/{pdf}", headers={"Range": rng, **more}), timeout=20) as a:
                return a.status, a.read(), dict(a.headers)
        except UR.HTTPError as e:
            return e.code, b"", dict(e.headers)
    a, b, z, whole = part("bytes=0-99"), part("bytes=100-"), part("bytes=-50"), part("bytes=0-99", **{"If-Range": '"old"'})
    check("a PDF comes in parts when asked", a[0] == b[0] == z[0] == 206 and a[1] + b[1] == data and z[1] == data[-50:] and a[2]["Content-Range"] == f"bytes 0-99/{len(data)}", (a[0], b[0], z[0]))
    check("a changed file comes whole, a part behind its end not at all", whole[0] == 200 and whole[1] == data and part(f"bytes={len(data)}-")[0] == 416, whole[0])
    check("file traversal blocked", c.get(f"{base}/files/..%2Fproject.db")[0] in (400, 404) and c.get(f"{base}/files/%2e%2e%2fproject.db")[0] in (400, 404))
    check("issues endpoint", c.get(f"{base}/issues")[0] == 200)
    check("page image after processing", c.get(f"{base}/images/page/{p1['key']}?w=300")[0] == 200)

    st, shot = c.post("/api/camera/test", {})
    check("set-up test reports light, size and a detail picture", st == 200 and shot["width"] > 0 and shot["detail"].startswith("data:image/jpeg") and "light" in shot, st)
    check("a finished export leaves no 'interrupted' note", c.get(base)[1].get("export_interrupted") is False)
    # ---- search + EPUB + library
    check("search too short -> 400", c.get("/api/search?q=a")[0] == 400)
    check("search works", c.get("/api/search?q=zzzzqq")[0] == 200)
    from bookscan.output.library import _pages_of_markdown, export_epub
    md = tmp / "t_fulltext.md"
    md.write_text("# T\n\n<!-- Page 1 -->\nHello needle world.\n\n<!-- Page 2 -->\nSecond page.\n")
    check("markdown pages parsed", _pages_of_markdown(md.read_text()) == [("1", "Hello needle world."), ("2", "Second page.")])
    epub = export_epub(md, tmp / "t.epub", {"title": "T"})
    import zipfile
    z = zipfile.ZipFile(epub)
    check("epub structure", z.namelist()[0] == "mimetype" and "OEBPS/content.opf" in z.namelist() and z.testzip() is None)

    from bookscan.output.library import find_isbns
    check("ISBN detection with checksum", find_isbns("ISBN 978-3-16-148410-0 / 978-3-16-148410-1 / ISBN-10: 0-306-40615-2") == ["9783161484100", "0306406152"])

    # ---- SSE
    conn = http.client.HTTPConnection("127.0.0.1", c.port, timeout=10)
    conn.request("GET", "/api/events")
    r = conn.getresponse()
    first = r.fp.readline().decode()
    conn.close()
    check("SSE stream", r.status == 200 and first.startswith(("event:", ":", "data:", "retry:")), first)


if __name__ == "__main__":
    sys.exit(main())
