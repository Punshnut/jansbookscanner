"""QR codes in the content of a book: read from the page, a link over them in the PDF, a line in the full text, a list file."""
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS

import cv2
import numpy as np
import pikepdf

from bookscan.core import qr
from bookscan.science import blocks as B
from bookscan.text import qrcodes as Q

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


def code(text, px):
    m = qr.matrix(text)
    n = len(m)
    sc = px // n + 1
    img = np.full(((n + 6) * sc, (n + 6) * sc), 255, np.uint8)
    for y, row in enumerate(m):
        for x, dark in enumerate(row):
            if dark:
                img[(y + 3) * sc:(y + 4) * sc, (x + 3) * sc:(x + 4) * sc] = 0
    return img


page = np.full((3000, 1800), 245, np.uint8)
for i in range(30):
    cv2.putText(page, "Lorem ipsum dolor sit amet consectetur " * 2, (150, 200 + i * 60), cv2.FONT_HERSHEY_SIMPLEX, 0.9, 30, 2)
c = code("https://example.org/video?id=42", 170)
page[2300:2300 + c.shape[0], 1300:1300 + c.shape[1]] = c
c2 = code("just some text", 150)
page[2400:2400 + c2.shape[0], 700:700 + c2.shape[1]] = c2
page = cv2.GaussianBlur(page, (0, 0), 1.2)
blank = np.full((3000, 1800), 245, np.uint8)

with tempfile.TemporaryDirectory() as tmp:
    cv2.imwrite(f"{tmp}/a.png", page)
    cv2.imwrite(f"{tmp}/b.png", blank)
    pages = [NS(key="a"), NS(key="b")]
    hocrs = {"a": NS(page=(0, 0, 900, 1500), words=[]), "b": NS(page=(0, 0, 900, 1500), words=[])}       # the text was read at half size
    feats = {"a": {"flat": f"{tmp}/a.png"}, "b": {"flat": f"{tmp}/b.png"}}
    found = Q.read_pages(pages, hocrs, feats)
    check("both codes on the page, none on the blank one", len(found.get("a", [])) == 2 and "b" not in found, found)
    web = next(b for b in found["a"] if b.text.startswith("https"))
    check("the box is in the coordinates of the text reading", 600 < web.box[0] < 700 and 1100 < web.box[1] < 1200, web.box)
    check("markdown of an address", B.markdown(web) == "QR code: <https://example.org/video?id=42>", B.markdown(web))
    check("markdown of other text", B.markdown(next(b for b in found["a"] if not b.text.startswith("http"))) == "QR code: just some text")
    lst = Q.listing(found, pages, {"a": "12", "b": "13"}, "Book")
    check("the list names page and address", "| 12 | <https://example.org/video?id=42> |" in lst and "| 12 | just some text |" in lst, lst)
    check("no list without codes", Q.listing({}, pages, {}, "Book") is None)
    paras = B.insert([{"kind": "body", "text": "above", "y": 10}, {"kind": "body", "text": "below", "y": 2000}], found["a"])
    check("the line stands at its place in the text", [p["text"] for p in paras][1].startswith("QR code: <https://") or [p["text"] for p in paras][1].startswith("QR code: just"), paras)

    pdf = pikepdf.new()
    pdf.add_blank_page(page_size=(600, 800))
    n = Q.apply_to_pdf(pdf, {0: found["a"]}, lambda pi, bb: (bb[0] / 3, 800 - bb[3] / 3, bb[2] / 3, 800 - bb[1] / 3))
    ann = pdf.pages[0].obj.Annots
    check("one link, for the address only", n == 1 and len(ann) == 1 and str(ann[0].A.URI) == "https://example.org/video?id=42", n)
check("what is clickable", B.clickable("https://a.b/c") and B.clickable("mailto:a@b.c") and not B.clickable("just text") and not B.clickable("javascript:alert(1)"))
from bookscan.output.library import _page_html  # noqa: E402

html_ = "".join(_page_html(1, "1", "QR code: <https://example.org/a?x=1&y=2>", {}, []))
check("an address is a link in the EPUB", '<a href="https://example.org/a?x=1&amp;y=2">' in html_, html_)
check("other brackets are not", "<a " not in "".join(_page_html(1, "1", "QR code: <javascript:alert(1)>", {}, [])))
# the check: an address in the own network is refused, also as the goal of a redirect
import threading  # noqa: E402
from http.server import BaseHTTPRequestHandler, HTTPServer  # noqa: E402


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/go":
            self.send_response(302)
            self.send_header("Location", "http://localhost:%d/page" % self.server.server_port)
            self.end_headers()
        else:
            body = b"<html><head><title> A  page </title></head></html>"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    def log_message(self, *a):
        pass


srv = HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
port_ = srv.server_port
check("the own network is refused", Q.look_at(f"http://127.0.0.1:{port_}/page")["status"] == "refused")
real_resolve = Q._resolve
Q._resolve = lambda host: "127.0.0.1" if host == "127.0.0.1" else None                 # pretend this host is out on the internet
check("an open address answers with its title", Q.look_at(f"http://127.0.0.1:{port_}/page") == {"status": "200", "title": "A page"})
check("a redirect into the own network is refused", Q.look_at(f"http://127.0.0.1:{port_}/go")["status"] == "refused")
with tempfile.TemporaryDirectory() as t2:
    (Path(t2) / "cache").mkdir()
    got = Q.check_all(Path(t2), [f"http://127.0.0.1:{port_}/page", "mailto:a@b.c"])
    check("check_all keeps the answers, web addresses only", list(got) == [f"http://127.0.0.1:{port_}/page"] and Q.checked(Path(t2)) == got, got)
Q._resolve = real_resolve
import socket
import http.client
real_gai = socket.getaddrinfo
socket.getaddrinfo = lambda host, *a, **k: [(2, 1, 6, "", ("93.184.216.34", 0)), (2, 1, 6, "", ("192.168.0.1", 0))]
check("a name that also leads into the own network is refused", Q._resolve("mixed.example") is None)
socket.getaddrinfo = lambda host, *a, **k: [(2, 1, 6, "", ("93.184.216.34", 0))]
check("a public name gives the address that was checked", Q._resolve("ok.example") == "93.184.216.34")
socket.getaddrinfo = real_gai
conn = Q._pinned("http", "name.invalid", "127.0.0.1")("name.invalid", port_)           # the name does not resolve: the connection goes to the checked address
conn.request("GET", "/page")
check("the connection goes to the pinned address, not to a new look-up", conn.getresponse().status == 200)
srv.shutdown()
sys.exit(0 if ok else 1)
