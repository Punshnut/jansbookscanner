"""Send targets: folder copy, Paperless upload against a local test server, Calibre through a stand-in program, targets file."""
import http.server
import os
import shutil
import stat
import tempfile
import threading
from pathlib import Path

tmp = Path(tempfile.mkdtemp())
os.environ["JBS_HOME"] = str(tmp / "Scans")                # before the import: SCANS_ROOT is read once
from bookscan.output import targets   # noqa: E402

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


GOT = {}


class H(http.server.BaseHTTPRequestHandler):
    """Stand-in for the Paperless upload endpoint: records the request and checks the token."""
    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        GOT["path"], GOT["auth"], GOT["ctype"] = self.path, self.headers.get("Authorization"), self.headers.get("Content-Type")
        GOT["body"] = self.rfile.read(n)
        self.send_response(200 if GOT["auth"] == "Token secret" else 403)
        self.end_headers()
        self.wfile.write(b'"ok"')

    def log_message(self, *a):
        pass


try:
    pdf = tmp / "b_gray.pdf"; pdf.write_bytes(b"%PDF-1.4 test")
    epub = tmp / "b.epub"; epub.write_bytes(b"PK epub")
    outputs = {"gray": pdf, "epub": epub}
    meta = {"title": "Der Bauernkrieg", "author": "Hans Meier", "isbn": "9783406123450"}
    targets.add("here", "folder", path=str(tmp / "out"), what=["pdf", "epub"])
    check("target is listed", [t["name"] for t in targets.load()] == ["here"])
    mode = stat.S_IMODE(os.stat(targets.file_path()).st_mode)
    check("targets file is private", mode & 0o077 == 0, oct(mode))
    msgs = targets.deliver("here", outputs, meta, "b")
    check("folder: files copied under the book's title", (tmp / "out" / "Der Bauernkrieg.pdf").read_bytes() == pdf.read_bytes() and (tmp / "out" / "Der Bauernkrieg.epub").is_file(), msgs)
    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    targets.add("pl", "paperless", url=f"http://127.0.0.1:{srv.server_port}", token="secret")
    m = targets.deliver("pl", outputs, meta, "b")
    check("paperless: document posted with token and title", GOT["path"] == "/api/documents/post_document/" and GOT["auth"] == "Token secret"
          and b"Der Bauernkrieg" in GOT["body"] and b"%PDF-1.4 test" in GOT["body"] and "accepted" in m[0], (GOT.get("path"), m))
    targets.add("bad", "paperless", url=f"http://127.0.0.1:{srv.server_port}", token="wrong")
    check("paperless: refusal is reported", "403" in targets.deliver("bad", outputs, meta, "b")[0])
    fake = tmp / "calibredb"
    fake.write_text("#!/bin/sh\necho \"Added book ids: 7 $@\" > " + str(tmp / "cal.txt") + "\necho Added\n")
    fake.chmod(0o755)
    targets.add("cal", "calibre", library=str(tmp / "lib"), tool=str(fake), what=["epub"])
    m = targets.deliver("cal", outputs, meta, "b")
    seen = (tmp / "cal.txt").read_text()
    check("calibre: epub added with title, author and isbn", "--title Der Bauernkrieg" in seen and "--authors Hans Meier" in seen and "--isbn 9783406123450" in seen, seen)
    try:
        targets.add("x", "folder"); check("folder without path is refused", False)
    except ValueError:
        check("folder without path is refused", True)
    try:
        targets.deliver("nope", outputs, meta, "b"); check("unknown target raises", False)
    except KeyError:
        check("unknown target raises", True)
    check("remove", targets.remove("here") and "here" not in [t["name"] for t in targets.load()])
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
