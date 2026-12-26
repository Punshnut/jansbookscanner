"""Language data loaded on a click: only the listed packs, checked by size and SHA-256, put together with the installed packs. A local server stands in for GitHub."""
import hashlib
import os
import sys
import tempfile
import threading
import urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["JBS_LANGDATA_TEST"] = "1"
from bookscan.core import langdata as LD

bad = 0


def ok(name, cond, detail=""):
    global bad
    print(("OK   " if cond else "FAIL ") + name + ("" if cond else f"  {detail}"))
    bad += 0 if cond else 1


GOOD = b"fake traineddata " * 500
FILES = {"/aaa.traineddata": GOOD, "/bbb.traineddata": b"changed on the way " * 400}


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        body = FILES.get(self.path)
        if body is None:
            self.send_response(404); self.end_headers(); return
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def log_message(self, *a):
        pass


srv = HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
with tempfile.TemporaryDirectory() as t:
    t = Path(t)
    LD.SCANS_ROOT = t / "Scans"
    base = t / "system"; base.mkdir()
    (base / "eng.traineddata").write_bytes(b"english")
    (base / "script").mkdir(); (base / "script" / "Latin.traineddata").write_bytes(b"latin")
    os.environ["JBS_BASE_TESSDATA"] = str(base)
    LD.manifest = lambda: {"base_url": f"http://127.0.0.1:{srv.server_port}", "packs": {
        "aaa": {"size": len(GOOD), "sha256": hashlib.sha256(GOOD).hexdigest()},
        "bbb": {"size": len(FILES['/bbb.traineddata']), "sha256": "0" * 64}}}
    saved = os.environ.get("TESSDATA_PREFIX")
    try:
        p = LD.download("aaa")
        ok("a listed pack is loaded and put in the folder of the Scans", p.read_bytes() == GOOD and p.parent == LD.user_dir())
        ok("it counts as installed", "aaa" in LD.installed_packs())
        merged = LD.user_dir() / "_all"
        ok("Tesseract is pointed at one folder holding both the installed packs and the loaded one", os.environ["TESSDATA_PREFIX"] == str(merged) and (merged / "eng.traineddata").exists() and (merged / "aaa.traineddata").exists() and (merged / "script" / "Latin.traineddata").exists())
        try:
            LD.download("bbb")
            ok("a file that does not match its checksum is refused", False)
        except OSError:
            ok("a file that does not match its checksum is refused", True)
        ok("and nothing of it is left", not (LD.user_dir() / "bbb.traineddata").exists() and not (LD.user_dir() / "bbb.part").exists())
        try:
            LD.download("../etc")
            ok("a name that is not in the list is refused", False)
        except ValueError:
            ok("a name that is not in the list is refused", True)
        ok("the status lists every pack with its size", {r["pack"] for r in LD.status()} == {"aaa", "bbb"})
        job = LD.get("aaa", wait=True)
        ok("the background job ends in done", job["state"] == "done")
    finally:
        srv.shutdown()
        if saved is None:
            os.environ.pop("TESSDATA_PREFIX", None)
        else:
            os.environ["TESSDATA_PREFIX"] = saved
sys.exit(1 if bad else 0)
