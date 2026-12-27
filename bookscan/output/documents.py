"""Several documents in one sitting: the finished PDFs are cut into one file per document.

A new document begins at a page marked so (button while scanning, or in the page window), or after a separator sheet:
a printed sheet with a QR code that is scanned between two documents. The sheet belongs to no document. The whole PDF
stays as it is beside the parts, separator sheets included.
"""
from __future__ import annotations

import shutil
from pathlib import Path

import cv2
import img2pdf
import pikepdf
from PIL import Image, ImageDraw

SEPARATOR = "jbs:new-document"


def is_separator(picture) -> bool:
    img = cv2.imread(str(picture), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return False
    scale = 1200 / max(img.shape)
    if scale < 1:
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    try:
        return cv2.QRCodeDetector().detectAndDecode(img)[0] == SEPARATOR
    except cv2.error:
        return False


def separators_of(root, pages: list, feats: dict) -> list[bool]:
    """is_separator for every page, remembered in cache/separators.json by the file and its time: looking for the code on every page at every export took about
    a sixth of a second a page (35 s for a book of 240 pages) and says the same unless the picture changed."""
    import json
    from pathlib import Path
    f = Path(root) / "cache" / "separators.json"
    try:
        known = json.loads(f.read_text())
    except (OSError, ValueError):
        known = {}
    out, dirty = [], False
    for p in pages:
        flat = Path(feats[p.key]["flat"])
        try:
            st = flat.stat()
            stamp = [st.st_mtime_ns, st.st_size]
        except OSError:
            out.append(False)
            continue
        rec = known.get(p.key)
        if rec and rec[:2] == stamp:
            out.append(bool(rec[2]))
            continue
        val = is_separator(flat)
        known[p.key] = stamp + [val]
        dirty = True
        out.append(val)
    if dirty:
        try:
            tmp = f.with_suffix(".tmp")
            tmp.write_text(json.dumps(known))
            tmp.replace(f)
        except OSError:
            pass
    return out


def ranges(starts: list[bool], separators: list[bool], force: bool = False) -> list[list[int]]:
    """The page numbers (from 0) of every document. An empty list of one document means: no cut anywhere (`force`: one document is one all the same)."""
    docs, current = [], []
    for n, (start, sep) in enumerate(zip(starts, separators)):
        if (start or sep) and current:
            docs.append(current)
            current = []
        if not sep:
            current.append(n)
    if current:
        docs.append(current)
    return docs if len(docs) > 1 or any(separators) or (force and docs) else []


def split(folder: Path, name: str, pdfs: dict[str, Path], docs: list[list[int]], names: list[str] | None = None, info: list[dict] | None = None, folders: list[str] | None = None) -> list[Path]:
    """Write <folder>/<name>_NN_<variant>.pdf for every document (with the document's own name: <its name>_<variant>.pdf), and an index of them
    all; the parts of an earlier export are removed first."""
    shutil.rmtree(folder, ignore_errors=True)
    if not docs:
        return []
    folder.mkdir(parents=True)
    out = []
    stems, used, subs = [], set(), []
    for k in range(1, len(docs) + 1):                     # a document with a name is called so (a second one with the same name gets a number)
        own = (names[k - 1] if names and k <= len(names) else "") or ""
        stem = own or f"{name}_{k:02d}"
        sub = (folders[k - 1] if folders and k <= len(folders) else "") or ""
        base, n = stem, 2
        while (sub, stem.lower()) in used:
            stem, n = f"{base} ({n})", n + 1
        used.add((sub, stem.lower()))
        stems.append(stem)
        subs.append(sub)
    for variant, pdf in pdfs.items():
        with pikepdf.open(pdf) as whole:
            for k, pages in enumerate(docs, 1):
                part = folder / subs[k - 1] / (f"{stems[k - 1]}_{variant}.pdf" if names and (names[k - 1] if k <= len(names) else "") else f"{name}_{k:02d}_{variant}.pdf")
                part.parent.mkdir(parents=True, exist_ok=True)
                with pikepdf.Pdf.new() as doc:
                    doc.pages.extend([whole.pages[n] for n in pages])
                    doc.save(part)
                out.append(part)
    if names is not None:
        import csv
        with open(folder / "index.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            cols = ("date", "due", "type", "sender", "number", "total", "currency", "net", "vat", "vat_rate", "iban", "region", "check")
            w.writerow(["document", "name", "pages", "first page in the book", *cols, "folder", "files"])
            for k, pages in enumerate(docs, 1):
                f = info[k - 1] if info and k <= len(info) else {}
                w.writerow([k, stems[k - 1], len(pages), pages[0] + 1, *[f.get(c, "") for c in cols], subs[k - 1],
                            " | ".join(x.name for x in out if x.parent == folder / subs[k - 1] and x.name.startswith(stems[k - 1] + "_"))])
    return out


def separator_sheet(out: Path) -> Path:
    """A4 with the separator code twice (so it is found whichever way up the sheet lies)."""
    from .labels import A4, _font, _qr
    page = Image.new("L", A4, 255)
    draw = ImageDraw.Draw(page)
    code = Image.fromarray(_qr(SEPARATOR, 700))
    for y in (350, A4[1] - 1050):
        page.paste(code, ((A4[0] - 700) // 2, y))
    text = "jansbookscanner - a new document begins after this sheet"
    draw.text(((A4[0] - draw.textlength(text, font=_font(52))) / 2, A4[1] // 2), text, font=_font(52), fill=0)
    png = out.with_suffix(".png")
    page.save(png, dpi=(300, 300))
    out.write_bytes(img2pdf.convert(str(png)))
    png.unlink()
    return out
