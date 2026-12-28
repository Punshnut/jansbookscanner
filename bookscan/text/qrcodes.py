"""QR codes in the content of a book (a link to a video, a download, a web page): found on the straightened page, read, and
kept with their place. They are only read, never opened: the program does not visit an address by itself.

What they become: a clickable area over the code in the PDFs, a line "QR code: <address>" at its place in the full text and
the EPUB, a list file with every address of the book, and a word in the searchable text layer."""
from __future__ import annotations

import json
import re
from pathlib import Path

import cv2
import numpy as np

from ..core.log import swallowed
from ..core.memo import Memo, file_mark, key
from ..science.blocks import Block, clickable

MIN_SIDE = 40            # px: a code smaller than this on the page picture cannot be read anyway


def _detectors():
    out = []
    if hasattr(cv2, "QRCodeDetectorAruco"):
        out.append(cv2.QRCodeDetectorAruco())
    out.append(cv2.QRCodeDetector())
    return out


def decode(gray: np.ndarray) -> list[dict]:
    """[{"text", "box": (x0, y0, x1, y1)}] of the codes on a grey picture, each once."""
    found: dict[str, dict] = {}
    for det in _detectors():
        try:
            ok, texts, points = det.detectAndDecodeMulti(gray)[:3]
        except cv2.error:
            continue
        if not ok or points is None:
            continue
        for text, pts in zip(texts, points):
            if not text or text in found:
                continue
            xs, ys = pts[:, 0], pts[:, 1]
            box = (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))
            if min(box[2] - box[0], box[3] - box[1]) >= MIN_SIDE:
                found[text] = {"text": text, "box": box}
    return list(found.values())


def read_pages(pages: list, hocrs: dict, feats: dict, memo: Memo | None = None) -> dict[str, list[Block]]:
    """QR codes by page key as blocks of kind "qr" (box in the coordinates of the page's recognised text, text = what the code holds)."""
    out: dict[str, list[Block]] = {}
    memo = memo or Memo(None)
    for p in pages:
        f = feats.get(p.key)
        h = hocrs.get(p.key)
        if h is None or not f or not f.get("flat") or not Path(str(f["flat"])).is_file():
            continue
        try:
            def look(path=str(f["flat"])):
                gray = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
                return None if gray is None else {"size": list(gray.shape[:2]), "codes": decode(gray)}
            seen = memo.page(p.key).get(key("qr", 2, file_mark(f["flat"])), look)          # the page picture is opened once, not at every export
            if not seen:
                continue
            codes = seen["codes"]
            _, _, pw, ph = h.page
            sx, sy = pw / seen["size"][1], ph / seen["size"][0]
            for c in codes:
                x0, y0, x1, y1 = c["box"]
                out.setdefault(p.key, []).append(Block("qr", p.key, (x0 * sx, y0 * sy, x1 * sx, y1 * sy), text=c["text"]))
        except Exception:  # noqa: BLE001
            swallowed("qrcodes.read")                        # a page that trips the reader never stops the export
    return out


def listing(found: dict[str, list[Block]], pages: list, labels: dict[str, str], title: str) -> str | None:
    """The list file: every address that the book carries in a QR code, with the page."""
    rows = [(labels.get(p.key, "-"), b.text.strip()) for p in pages for b in found.get(p.key, [])]
    if not rows:
        return None
    lines = [f"# QR codes in {title}", "", "| Page | Content |", "| --- | --- |"]
    lines += [f"| {lab} | {('<' + t + '>') if clickable(t) else t.replace('|', chr(92) + '|')} |" for lab, t in rows]
    return "\n".join(lines) + "\n"


def apply_to_pdf(pdf, found_by_index: dict[int, list[Block]], rect_for) -> int:
    """A link over every code that holds an address (web, mail, phone); rect_for(page_index, bbox) -> PDF rectangle."""
    from pikepdf import Array, Dictionary, Name, String
    n = 0
    for index, blocks in found_by_index.items():
        if not 0 <= index < len(pdf.pages):
            continue
        for b in blocks:
            if not clickable(b.text):
                continue
            annot = pdf.make_indirect(Dictionary(Type=Name.Annot, Subtype=Name.Link, Rect=Array(rect_for(index, b.box)), Border=Array([0, 0, 0]), F=4,
                                                 A=Dictionary(S=Name.URI, URI=String(b.text.strip()))))
            page = pdf.pages[index]
            if "/Annots" not in page.obj:
                page.obj.Annots = pdf.make_indirect(Array())
            page.obj.Annots.append(annot)
            n += 1
    return n


def is_web(text: str) -> bool:
    return text.strip().lower().startswith(("http://", "https://"))


def save(root: Path, found: dict[str, list[Block]], position: dict[str, int]) -> None:
    """cache/qr.json: what the last export read, for `jbs links`."""
    rows = [{"page": position.get(k, 0), "key": k, "text": b.text.strip()} for k, blocks in found.items() for b in blocks]
    (Path(root) / "cache" / "qr.json").write_text(json.dumps(sorted(rows, key=lambda r: r["page"]), ensure_ascii=False), encoding="utf-8")


def saved(root: Path) -> list[dict]:
    try:
        return json.loads((Path(root) / "cache" / "qr.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _resolve(host: str) -> str | None:
    """The address to connect to, or None if the name does not lead to the open internet. A code in a book must not make the program
    ask something in the own network (the router, a printer, this program itself): loopback, private, link-local and reserved
    addresses are refused. The name is resolved ONCE; the connection goes to the address that was checked (no second look-up that
    could lead somewhere else: DNS rebinding)."""
    import ipaddress
    import socket
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return None
    first = None
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            return None
        first = first or str(ip)
    return first


def _public(host: str) -> bool:
    return _resolve(host) is not None


def _pinned(scheme: str, host: str, ip: str):
    """A connection class that connects to `ip` and speaks to `host` (Host header, certificate name)."""
    import http.client
    import socket
    import ssl

    class Plain(http.client.HTTPConnection):
        def connect(self):
            self.sock = socket.create_connection((ip, self.port), self.timeout)

    class Secure(http.client.HTTPSConnection):
        def connect(self):
            raw = socket.create_connection((ip, self.port), self.timeout)
            self.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=host)

    return Secure if scheme == "https" else Plain


def look_at(address: str, timeout: float = 8.0) -> dict:
    """Asks the address once (only on request): the answer code and the title of the page. Nothing of the book is sent. Addresses in
    the own network are refused, and so is a redirect into it (followed by hand, at most four times). The name is resolved once per
    address and the connection goes to that checked address."""
    import urllib.error
    import urllib.parse
    import urllib.request

    url = address.strip()
    for _ in range(5):
        parts = urllib.parse.urlsplit(url)
        if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
            return {"status": "-", "title": ""}
        ip = _resolve(parts.hostname)
        if ip is None:
            return {"status": "refused", "title": "an address in the own network is not asked"}
        cls = _pinned(parts.scheme.lower(), parts.hostname, ip)

        class Stay(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None

        class Http(urllib.request.HTTPHandler):
            def http_open(self, req):
                return self.do_open(cls, req)

        class Https(urllib.request.HTTPSHandler):
            def https_open(self, req):
                return self.do_open(cls, req)

        opener = urllib.request.build_opener(Stay, Http, Https)
        req = urllib.request.Request(url, headers={"User-Agent": "jansbookscanner"})
        try:
            with opener.open(req, timeout=timeout) as r:
                head = r.read(65536).decode("utf-8", errors="replace")
                m = re.search(r"<title[^>]*>(.*?)</title>", head, re.I | re.S)
                return {"status": str(r.status), "title": re.sub(r"\s+", " ", m.group(1)).strip()[:120] if m else ""}
        except urllib.error.HTTPError as e:
            where = e.headers.get("Location") if 300 <= e.code < 400 else None
            if not where:
                return {"status": str(e.code), "title": ""}
            url = urllib.parse.urljoin(url, where)
        except Exception as e:  # noqa: BLE001
            return {"status": "no answer", "title": str(e)[:80]}
    return {"status": "too many redirects", "title": ""}


def checked(root: Path) -> dict:
    """The answers of the last check by address: {address: {status, title, at}}."""
    try:
        return json.loads((Path(root) / "cache" / "qr_check.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def check_all(root: Path, addresses: list[str], workers: int = 6) -> dict:
    """Asks each web address once, a few at a time, and keeps the answers (cache/qr_check.json). Returns them."""
    import time
    from concurrent.futures import ThreadPoolExecutor
    web = sorted({a.strip() for a in addresses if a.strip().lower().startswith(("http://", "https://"))})
    with ThreadPoolExecutor(max(1, min(workers, len(web) or 1))) as pool:
        answers = list(pool.map(look_at, web))
    known = checked(root)
    now = time.strftime("%Y-%m-%d %H:%M")
    known.update({a: {**r, "at": now} for a, r in zip(web, answers)})
    (Path(root) / "cache" / "qr_check.json").write_text(json.dumps(known, ensure_ascii=False), encoding="utf-8")
    return known
