"""Export: 3 searchable PDFs (color/gray/bw), full text, folios, bookmarks, report, flipbook."""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
from collections import Counter
import subprocess
import time
import types
from datetime import datetime
from pathlib import Path

import cv2
import img2pdf
from PIL import Image
import numpy as np
import pikepdf
from rich.console import Console

from ..text import clean_read
from ..text import figures_text
from ..science import analyse as science, blocks as sblocks
from ..text import qrcodes as QR
from ..text import toc_edit as TE
from ..core import persons as PE
from . import cleared, covers, stale
from ..text import ocr as O
from ..text import toc as T
from ..core import progress as PG
from . import extras, figures_out
from . import pdfa, tagging
from . import chapters as CH
from . import emptypages as EMPTY
from . import notes as NT
from ..imaging import printkept, redact
from . import handwork
from ..imaging import pipeline as P
from ..imaging.render import unsharp
from ..core import refused
from ..core.system import free_gb, keeps_awake
from ..core.utils import stable_hash, workers
from ..core.config import APP_NAME, VARIANTS
from ..core.project import OUTSIDE, Project, is_extra
from ..capture.identity import repeated_pages_of
from ..text import outline as OL
from ..text import emphasis as EMPH
from ..core.log import swallowed
from ..core.memo import Memo

from ..core import term  # noqa: E402
from . import stamp as STAMP
from . import watermark as WM
from ..core import finished as FIN, goal, places
console = Console()
PT = 72.0
RUNNING = "export.running"      # file in cache/ while an export is under way


def _labels_to_pdf(pdf: pikepdf.Pdf, labels: list[str | None]):
    """PDF page labels: roman (r) / arabic (D), continued consecutively. A page without a number (a plate) has none here either: without an entry of its own
    the reader would go on counting over it, and the numbers behind the plates would come twice."""
    nums = []
    prev_style, prev_val, prev_i = None, None, 0
    for i, lab in enumerate(labels):
        style, val = None, None
        if lab:
            if lab.isdigit():
                style, val = "D", int(lab)
            else:
                r = O.roman_to_int(lab)
                if r:
                    style, val = "r", r
                elif lab.startswith(("Flap", "Foldout")):          # shown by its name; the numbers go on behind it
                    nums += [i, pikepdf.Dictionary(P=pikepdf.String(lab))]
                    prev_style = None
                    continue
        if style is None:
            if prev_style is not None:
                nums += [i, pikepdf.Dictionary()]
                prev_style = None
            continue
        if style != prev_style or prev_val is None or val != prev_val + (i - prev_i):
            nums += [i, pikepdf.Dictionary(S=pikepdf.Name("/" + style), St=val)]
            prev_style, prev_val, prev_i = style, val, i
    if nums:
        if nums[0] != 0:
            nums = [0, pikepdf.Dictionary()] + nums
        pdf.Root.PageLabels = pikepdf.Dictionary(Nums=pikepdf.Array(nums))


def _retouched(res, pages: list) -> str:
    """Positions of the pages on which objects were taken out and the paper filled in, e.g. "3, 7-12"; empty if none.
    Written into the PDFs, so that a reader knows where the picture is not what the camera saw."""
    hit = [i for i, p in enumerate(pages, 1) if (res.feats.get(p.key, {}).get("light") or {}).get("occluded", 0) > 0.002 or (p.overrides or {}).get("retype")]
    return handwork.spans(hit)


def language_code(name: str | None) -> str:
    """"deutsch", "German", "de-DE" -> "de-DE": the tag a PDF reader expects."""
    text = (name or "de").strip().lower()
    for start, code in (("de", "de-DE"), ("ger", "de-DE"), ("en", "en"), ("es", "es"), ("spa", "es"), ("fr", "fr"), ("it", "it"), ("ga", "ga"), ("ir", "ga")):
        if text.startswith(start):
            return code
    return text[:2]


def _set_metadata(pdf: pikepdf.Pdf, meta: dict, variant: str, n_pages: int):
    """Write the bibliographic metadata twice, as XMP and as the classic PDF info dictionary."""
    title = meta.get("title", "")
    with pdf.open_metadata(set_pikepdf_as_editor=False) as xmp:
        xmp["dc:title"] = title
        if meta.get("author"):
            xmp["dc:creator"] = PE.of(meta)
        others = [n for role in PE.ROLES if role != "author" for n in PE.of(meta, role)]
        if others:
            xmp["dc:contributor"] = set(others)
        if meta.get("language"):
            xmp["dc:language"] = [meta["language"]]
        if meta.get("keywords"):
            xmp["pdf:Keywords"] = meta["keywords"]
        if meta.get("publisher"):
            xmp["dc:publisher"] = [meta["publisher"]]
        isbn = "".join(c for c in (meta.get("isbn") or "") if c.isdigit() or c in "xX")
        if isbn:
            xmp["dc:identifier"] = f"urn:isbn:{isbn}"          # reference managers (Zotero) find the book by it
        if meta.get("year"):
            xmp["dc:date"] = [str(meta["year"])]
        if meta.get("rights"):
            xmp["dc:rights"] = meta["rights"]                    # public domain, private copy, licence ...
        desc = " · ".join(x for x in [meta.get("subtitle"), meta.get("edition"), meta.get("year") or meta.get("date"), meta.get("isbn") and f"ISBN {meta['isbn']}", meta.get("retouched") and f"areas filled in on pages {meta['retouched']}",
                                      f"{n_pages} pages", f"variant: {variant}"] if x)
        xmp["dc:description"] = desc
        xmp["xmp:CreatorTool"] = STAMP.tool()
        xmp["pdf:Producer"] = STAMP.producer("img2pdf, Tesseract, pikepdf")
    pdf.docinfo["/Title"] = title
    # for screen readers: the language of the text (they choose the voice by it) and the title instead of the file name
    pdf.Root.Lang = pikepdf.String(language_code(meta.get("language")))
    pdf.Root.ViewerPreferences = pikepdf.Dictionary(DisplayDocTitle=True)
    if meta.get("author"):
        pdf.docinfo["/Author"] = "; ".join(PE.of(meta))
    if meta.get("keywords"):
        pdf.docinfo["/Keywords"] = meta["keywords"]
    if meta.get("rights"):
        pdf.docinfo["/Rights"] = meta["rights"]
    pdf.docinfo["/Subject"] = desc
    if meta.get("retouched"):
        pdf.docinfo["/Retouched"] = f"areas filled in on pages {meta['retouched']}"
    if meta.get("edited"):
        pdf.docinfo["/EditedByHand"] = f"pages - {meta['edited']}"
    if meta.get("unaltered"):
        pdf.docinfo["/ImageProcessing"] = meta["unaltered"]
    pdf.docinfo["/Creator"] = STAMP.tool()
    pdf.docinfo["/Producer"] = STAMP.producer("img2pdf, Tesseract, pikepdf")


def _page_rect(e: dict, canvas, dpi: float) -> tuple[float, float, float, float]:
    """Rectangle (llx, lly, w, h) in PDF points where the flat page of entry `e` sits on its PDF page."""
    cw, ch = canvas
    dpi = dpi * e.get("nearer", 1.0)
    pl = e["place"]
    fw, fh = e["flat_size"]
    ch_e = (pl.get("canvas") or [cw, ch])[1]
    sy = pl.get("scale_y", pl["scale"])
    return (pl["dx"] * PT / dpi, (ch_e - pl["dy"] - fh * sy) * PT / dpi,
            fw * pl["scale"] * PT / dpi, fh * sy * PT / dpi)


def _toc_rect(entry: dict, h, bbox, canvas, dpi: float, pad: float = 2.0) -> tuple[float, float, float, float]:
    """hOCR box (pixels of the OCR image) -> PDF rectangle (llx, lly, urx, ury), same mapping as the invisible text layer."""
    llx, lly, w, hgt = _page_rect(entry, canvas, dpi)
    _, _, pw, ph = h.page
    x0, y0, x1, y1 = bbox
    return (llx + x0 / pw * w - pad, lly + (1 - y1 / ph) * hgt - pad, llx + x1 / pw * w + pad, lly + (1 - y0 / ph) * hgt + pad)


def _build_chunk(entries: list[dict], variant: str, canvas, dpi: float, out: Path):
    """Assemble a part of the PDF: one image page per entry plus the invisible text layer.

    The "compact" variant splits text and background where the page allows it and falls back to the colour image.
    """
    cw, ch = canvas
    pdf = pikepdf.new()
    for e in entries:
        if variant == "compact":
            from . import compact
            done = False
            if compact.usable(e.get("measure") or {}, e["renders"]):
                try:
                    compact.page(pdf, e["renders"], float(e["renders"].get("dpi_color", dpi)))
                    done = True
                except Exception:  # noqa: BLE001
                    done = False                          # a page the split does not suit keeps its colour image
            if done:
                _overlay_text(pdf, e, canvas, dpi)
                continue
        source = "color" if variant in ("compact", "clean") else variant
        image = e["renders"][source]
        vdpi = float(e["renders"].get(f"dpi_{source}", dpi))
        if variant == "clean":
            from . import compact
            image = compact.clean_jpeg(image, e.get("measure") or {}, vdpi)
            vdpi = min(vdpi, compact.CLEAN_DPI)
        data = img2pdf.convert(image, layout_fun=img2pdf.get_fixed_dpi_layout_fun((vdpi, vdpi)))
        src = pikepdf.open(io.BytesIO(data))
        pdf.pages.append(src.pages[0])
        _overlay_text(pdf, e, canvas, dpi)
    pdf.save(out)


def _overlay_text(pdf: pikepdf.Pdf, e: dict, canvas, dpi: float):
    """The invisible text layer of entry `e` on the last page of `pdf`."""
    page = pdf.pages[-1]
    tpdf = e.get("textpdf")
    if tpdf and Path(tpdf).exists():
        tp = pikepdf.open(tpdf)
        llx, lly, w, h = _page_rect(e, canvas, dpi)
        if "scale_y" in e["place"]:                       # a page with a height of its own: add_overlay would keep the proportions and lay the words beside the print
            form = pdf.copy_foreign(tp.pages[0].as_form_xobject())
            bx0, by0, bx1, by1 = (float(v) for v in form.BBox)
            a, d = w / (bx1 - bx0), h / (by1 - by0)
            name = page.add_resource(form, pikepdf.Name.XObject)
            page.contents_add(b"q", prepend=True)
            page.contents_add(f"Q q {a:.6f} 0 0 {d:.6f} {llx - bx0 * a:.4f} {lly - by0 * d:.4f} cm {name} Do Q".encode())
        else:
            page.add_overlay(tp.pages[0], pikepdf.Rectangle(llx, lly, llx + w, lly + h))


def _chunk_signature(entries: list[dict], variant: str, canvas, dpi: float) -> str:
    """What a PDF block depends on: the page images, the text layers (by content) and the placement."""
    h = hashlib.sha1(json.dumps([variant, list(canvas), dpi, PDF_PART_VERSION]).encode())
    for e in entries:
        img = Path(e["renders"]["color" if variant in ("compact", "clean") else variant])
        st = img.stat()
        h.update(json.dumps([e["key"], str(img), st.st_size, st.st_mtime_ns, e["renders"].get(f"dpi_{variant}"), e["place"],
                             e["flat_size"]], default=str).encode())
        h.update(str(e.get("textsig")).encode())
        if "nearer" in e:
            h.update(str(e["nearer"]).encode())
    return h.hexdigest()[:20]


PDF_PART_VERSION = 3


Image.MAX_IMAGE_PIXELS = 300_000_000      # our own renders: fold-outs and maps are larger than Pillow's guard expects

def split_volumes(pdf: Path, per: int) -> list[Path]:
    """A long book also as parts of at most `per` pages (<name>_t1.pdf, _t2 ...), beside the whole one. Parts of an
    earlier export are removed first. Page labels stay right; bookmarks and links are only in the whole file."""
    for old in pdf.parent.glob(f"{pdf.stem}_t*.pdf"):
        old.unlink()
    out = []
    with pikepdf.open(pdf) as whole:
        total = len(whole.pages)
        if total <= per:
            return []
        labels = [p.label for p in whole.pages]
        for n, a in enumerate(range(0, total, per), 1):
            part = pdf.with_name(f"{pdf.stem}_t{n}.pdf")
            with pikepdf.Pdf.new() as vol:
                vol.pages.extend(whole.pages[a:a + per])
                _labels_to_pdf(vol, labels[a:a + per])
                vol.save(part)
            out.append(part)
    return out


def write_master(out: Path, project: Project, pages: list) -> Path:
    """The master beside the access copies: every capture of the book whole, with its surroundings, nothing cropped,
    straightened or removed; the camera's JPEG as it is (not compressed again)."""
    files = list(dict.fromkeys(str(project.root / p.file) for p in pages))
    with open(out, "wb") as fh:
        img2pdf.convert(files, outputstream=fh, rotation=img2pdf.Rotation.ifvalid)
    return out


def outside_role(p) -> str | None:
    mode = (p.overrides or {}).get("mode")
    return mode if mode in OUTSIDE else None


def book_order(pages: list) -> tuple[list, dict[str, str]]:
    """Reading order of the finished book and the names of its outer parts: the first cover capture is the front,
    a further one the back; the spine sits just before the back, whatever the order of scanning. The text of the front flap follows
    the front cover, that of the back flap comes before the spine. A fold-out stays between the pages where it is bound in; it has a name instead of a page number."""
    closed = [p for p in pages if outside_role(p) == "cover"]
    spines = [p for p in pages if outside_role(p) == "spine"]
    # which side a cover is was found out by its content (output/covers.py); without that, the order of scanning says it
    side = lambda p: (p.overrides or {}).get("cover_side")          # noqa: E731
    front = [p for p in closed if side(p) == "front"]
    back = [p for p in closed if side(p) == "back"]
    unknown = [p for p in closed if p not in front and p not in back]
    if not front and unknown:
        front = [unknown.pop(0)]
    back += unknown
    flaps = covers.flap_sides(None, pages)
    flap_front, flap_back = ([p for p in pages if flaps.get(p.key) == name] for name in ("front", "back"))
    sheets = [p for p in pages if is_extra(p) and p.key not in flaps]
    outer = {p.key for p in front + flap_front + flap_back + spines + back}
    names = {p.key: n for group, n in ((front, "Cover"), (flap_front, "Flap front"), (flap_back, "Flap back"), (spines, "Spine"), (back, "Back")) for p in group}
    names.update({p.key: (p.overrides or {}).get("label") or f"Foldout {i}" for i, p in enumerate(sheets, 1)})
    return front + flap_front + [p for p in pages if p.key not in outer] + flap_back + spines + back, names


def ocr_input_png(src: Path, dst: Path, dpi: float, ocr_dpi: float) -> Path:
    """Upscaled, sharpened grayscale page for Tesseract; big, so it only exists while it is needed."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not dst.exists() or dst.stat().st_mtime < src.stat().st_mtime:
        g = cv2.imread(str(src), cv2.IMREAD_GRAYSCALE)
        f_ = ocr_dpi / dpi
        if f_ > 1.01:
            g = cv2.resize(g, (int(g.shape[1] * f_), int(g.shape[0] * f_)), interpolation=cv2.INTER_LANCZOS4)
        g = unsharp(g, 1.0 * f_, 0.8)
        tmp = dst.with_name(dst.stem + ".tmp.png")
        cv2.imwrite(str(tmp), g)
        os.replace(tmp, dst)
    return dst


@keeps_awake
def _log_cleanup(pages: list, res) -> None:
    """Summary of the automatic clean-up and the special pages, printed before the PDFs are written."""
    # double check before PDF creation: summary of the automatic cleanup and special pages
    n_frag = sum((res.feats[p.key]["light"].get("fragments") or {}).get("removed", 0) for p in pages if res.feats.get(p.key, {}).get("ok") and not res.feats[p.key].get("spread"))
    n_left = sum((res.feats[p.key]["light"].get("fragments") or {}).get("left", 0) for p in pages if res.feats.get(p.key, {}).get("ok") and not res.feats[p.key].get("spread"))
    n_spec = [(i, res.feats[p.key]["measure"]["mode"]) for i, p in enumerate(pages, 1) if res.feats.get(p.key, {}).get("ok") and res.feats[p.key]["measure"].get("mode") in ("fullbleed", "spread")]
    console.print(f"[dim]Pre-PDF check: {n_frag} stray fragments removed, {n_left} unresolved · special pages: "
                  + (", ".join(f"{i} ({m})" for i, m in n_spec) or "none") + "[/]")


def _ocr_input(res, root: Path, key: str, ocr_dpi: float) -> Path:
    """The picture Tesseract reads for page `key`: the flat page, upscaled and sharpened."""
    return ocr_input_png(Path(res.feats[key]["flat"]), root / "cache" / "ocr" / f"{key}_in.png", res.dpi, ocr_dpi)


def _recognise(root: Path, s: dict, res, pages: list, ocr: bool, ocr_dpi: float) -> tuple[dict, dict]:
    """Run OCR on every page (cached, on the flat page, independent of the layout); returns (result files, parsed hOCR) by page key."""
    ocr_out = {}
    hocrs = {}
    if ocr:
        items = [(p.key, root / "cache" / "ocr" / f"{p.key}_in.png", Path(res.feats[p.key]["flat"]),
                  (lambda p=p: _ocr_input(res, root, p.key, ocr_dpi))) for p in pages]
        ocr_out = O.run_ocr(items, root / "cache" / "ocr", s["ocr_langs"], ocr_dpi, workers(s) + 1, page_dpi=res.dpi)
        for p in pages:
            if p.key in ocr_out:
                try:
                    hocrs[p.key] = O.parse_hocr(ocr_out[p.key].with_suffix(".hocr"))
                except Exception:  # noqa: BLE001
                    swallowed("export.export")
        lost = [p.key for p in pages if p.key not in hocrs]
        if lost and len(lost) == len(pages):          # an export with "text recognition on" that read nothing is a failure, not an export without text
            raise RuntimeError("Text recognition delivered nothing for any page (is Tesseract installed and does it have the languages "
                               f"{s['ocr_langs']}?). Nothing was written; no page numbers, no full text, no search layer could be made.")
        if lost:
            console.print(f"[red]No text for {len(lost)} of {len(pages)} pages (first: {', '.join(lost[:5])}): they will have no text layer and no page number")
    return ocr_out, hocrs


def _correct_text(project: Project, res, pages: list, hocrs: dict, ocr_dpi: float, outer: dict):
    """Post-correct the recognised words, find the table of contents and write the invisible text layers.

    Changes `hocrs` in place and returns (table of contents, the book's vocabulary, text layer PDFs by page key).
    """
    root = project.root
    # post-correct typical OCR errors (ü/ii, ı, 1000/rooo, truncated final letters) using the book's own vocabulary,
    # then build our own invisible text layer from the corrected text
    toc = T.TocResult()
    vocab: set[str] = set()
    ocr_text_pdf = {}
    if hocrs:
        from ..text import corrections as CO
        manual = CO.load(project)
        by_you = sum(O.apply_manual(hocrs[p.key], manual["pages"].get(p.key, {})) for p in pages if p.key in hocrs)
        if by_you:
            console.print(f"[dim]{by_you} words corrected by hand[/]")
        try:
            from ..text import cross
            across = cross.read_across(project, hocrs)          # another scan of the same book was read surer in places
        except Exception:  # noqa: BLE001 - reading across is a help; the export goes on without it
            swallowed("export.read_across")
            across = 0
        if across:
            console.print(f"[dim]Reading across scans: {across} unsure words taken from another scan of this book[/]")
        vocab = O.build_vocab(hocrs.values()) | {n.lower() for n in manual["names"]}
        fixed = 0
        for p in pages:
            if p.key in hocrs:
                fixed += O.apply_corrections(hocrs[p.key], vocab)
        if fixed:
            console.print(f"[dim]OCR post-correction: {fixed} words adjusted[/]")
        from ..core import autofix as AF
        from . import verify as verify_mod
        reread, memo = 0, Memo(root / "cache" / "reads")
        for p in pages:                      # a page that dives into the fold: the strip along the fold is read again, stretched sideways
            h = hocrs.get(p.key)
            if h is not None and p.part in ("L", "R") and verify_mod.fold_findings(h, p.part):
                try:
                    png = _ocr_input(res, root, p.key, ocr_dpi)
                    n = O.reread_fold(h, png, p.part, project.settings()["ocr_langs"], ocr_dpi, memo.page(p.key))
                    png.unlink(missing_ok=True)
                except Exception:  # noqa: BLE001 - a try that fails leaves the first reading
                    swallowed("export.reread_fold")
                    continue
                if n:
                    reread += n
                    AF.remember(project, {"code": "fold_reread", "pos": pages.index(p) + 1, "key": p.key, "what": "words at the fold were read again, stretched sideways", "message": f"{n} words"})
        if reread:
            console.print(f"[dim]Fold: {reread} words read again[/]")
        for p in pages:                      # the print next to the fold came out too narrow: the columns were stretched back (imaging/foldfix)
            px = int((((res.feats.get(p.key) or {}).get("model") or {}).get("pose") or {}).get("fold_stretch_px") or 0)
            if px > 0:
                AF.remember(project, {"code": "fold_stretched", "pos": pages.index(p) + 1, "key": p.key,
                                      "what": "the print next to the fold was too narrow and was stretched back to the pitch of the rest of the page", "message": f"{px} px"})
        # table of contents: find its pages first (page types set by hand win), re-read the page-number column,
        # so that the recovered numbers also end up in the PDF text layer
        order = [hocrs.get(p.key) for p in pages]
        forced = {i for i, p in enumerate(pages) if (p.overrides or {}).get("ptype") == "toc"}
        excluded = {i for i, p in enumerate(pages) if (p.overrides or {}).get("ptype") not in (None, "toc")}
        toc = T.detect_pages(order, forced, excluded)
        for i in toc.pages:
            if order[i] is not None and i not in toc.unnumbered:
                png = _ocr_input(res, root, pages[i].key, ocr_dpi)
                T.rescan_number_column(order[i], png, memo=memo.page(pages[i].key))
                png.unlink(missing_ok=True)
        litter = 0                        # what was read into pictures and dirt goes, from the text layer and every text file
        for i, p in enumerate(pages):
            if p.key in hocrs and i not in toc.pages:
                feat = res.feats[p.key]
                flap = feat["measure"].get("mode_reason") == "flap"            # print on a coloured ground, no picture
                whole = not flap and (feat["measure"]["ptype"] == "image" or (feat["measure"].get("mode") in ("fullbleed", "spread") and not feat["measure"].get("sheet")))
                mask = None if whole or flap else clean_read.picture_mask(feat["flat"], (hocrs[p.key].page[2], hocrs[p.key].page[3]), memo.page(p.key))
                litter += clean_read.clean(hocrs[p.key], mask, whole)
        if litter:
            console.print(f"[dim]{litter} misread fragments (pictures, dirt) left out of the text")
        lang = project.metadata().get("language")
        around = {p.key: {"cover": "Cover", "spine": "Spine"}[outside_role(p)] for p in pages if outside_role(p)}
        around.update({k: name for k, name in outer.items() if name in figures_text.OUTER["en"]})          # the front, spine and back as the book has them; a fold-out is a numbered picture like any other
        project.science = science.analyse(pages, hocrs, res.feats, project.settings(), memo, root)
        project.figures = figures_text.find(pages, hocrs, res.feats, project.setting("ocr_langs"), around, memo)
        for key, found in project.science.items():                     # a table is not also a drawing
            project.figures[key] = [f for f in project.figures.get(key, []) if not any(sblocks.inside(b.box, (f.box[0] + f.box[2]) / 2, (f.box[1] + f.box[3]) / 2) for b in found)]
        science.search_words(project.science, hocrs)
        project.qrs = QR.read_pages(pages, hocrs, res.feats, memo) if project.setting("qr_codes") else {}
        QR.save(root, project.qrs, {p.key: i + 1 for i, p in enumerate(pages)})
        for key, found in project.qrs.items():                           # the address is searchable and copyable like the rest of the text
            for b in found:
                x0, y0, x1, y1 = (int(v) for v in b.box)
                hocrs[key].words.append((b.text.strip(), 100, x0, y0, x1, y1))
        for p in pages:
            if p.key in hocrs:
                if project.figures.get(p.key):
                    figures_text.label_layer(hocrs[p.key], project.figures[p.key], lang)
                tl = root / "cache" / "ocr" / f"{p.key}_text.pdf"
                O.text_layer_pdf(hocrs[p.key], tl, ocr_dpi)
                ocr_text_pdf[p.key] = tl
    return toc, vocab, ocr_text_pdf


def _number_pages(project: Project, res, pages: list, outer: dict, hocrs: dict, ocr: bool) -> list[tuple]:
    """Read and reconcile the printed page numbers, store them on the pages and return (label, confidence) per page."""
    root = project.root
    # page numbers
    def read_number(p):
        man = p.overrides.get("label") if p.overrides else None
        if p.key in hocrs:
            lab, c = O.page_label_candidate(hocrs[p.key])
        else:
            lab, c = None, 0.0
        folio = res.feats[p.key]["measure"].get("folio")
        if ocr and folio and (lab is None or c < 0.8):
            fl, fc = O.folio_ocr(Path(res.feats[p.key]["flat"]), folio, root / "cache" / "ocr" / f"{p.key}.folio")
            if fl and fc > c:
                lab, c = fl, fc
        if ocr and not man:                                               # a number in white on a dark head band is not read as a word: look at the band itself
            try:
                bl, bc = O.band_folio(Path(res.feats[p.key]["flat"]), p.part, root / "cache" / "ocr" / f"{p.key}.band")
                if bl and bc >= (0.3 if lab is None else 0.75):          # an unsure number is better than none: the count weighs it by its confidence
                    lab, c = bl, bc
            except Exception:  # noqa: BLE001
                swallowed("export.band_folio")
        return lab, c, man

    from concurrent.futures import ThreadPoolExecutor
    from ..core import governor as GV
    with ThreadPoolExecutor(max(2, min(8, GV.allowed(os.cpu_count() or 4)))) as ex:       # every page is read alone (the reading runs in Tesseract's own process), the answers come back in book order
        raw = []
        for n, r in enumerate(ex.map(read_number, pages)):
            PG.report("Text and page numbers", n, len(pages))
            raw.append(r)
    again = repeated_pages_of(project, pages)                              # second shots of a page are not counted
    PG.report("Text and page numbers", len(pages), len(pages))
    pos_idx, c_ = [], 0
    for i, p in enumerate(pages):        # a merged double page counts as two printed pages
        pos_idx.append(c_)
        if i not in again and not is_extra(p):          # a flap or a fold-out between two pages does not move the count
            c_ += 2 if res.feats[p.key]["measure"].get("mode") == "spread" else 1
    inner = [i for i, p in enumerate(pages) if p.key not in outer and i not in again]      # covers and spine carry no page number
    found = O.correct_labels([raw[i] for i in inner], [pos_idx[i] for i in inner], [pages[i].part for i in inner],
                             [res.feats[pages[i].key]["measure"].get("mode") == "fullbleed" or pages[i].ptype in ("image", "mixed")
                              or res.feats[pages[i].key]["measure"].get("pictures", 0.0) > 0.05 for i in inner])
    try:                                                                  # what was read and what came out: the evidence when a number looks wrong
        (root / "cache" / "labels_raw.json").write_text(json.dumps(
            [{"pos": i + 1, "idx": pos_idx[i], "part": pages[i].part, "read": raw[i][0], "conf": round(raw[i][1], 2), "manual": raw[i][2], "label": f_[0], "conf_out": round(f_[1], 2)}
             for i, f_ in zip(inner, found)], ensure_ascii=False), encoding="utf-8")
    except OSError:
        swallowed("export.labels_raw")
    by_page = dict(zip(inner, found))
    labels = [by_page.get(again.get(i, i), (outer.get(p.key), 1.0)) for i, p in enumerate(pages)]
    for p, (lab, c) in zip(pages, labels):
        p.label = lab                       # report and checks show the new numbers
        project.update_page(p.id, label=lab, label_conf=c, label_src="manual" if (p.overrides or {}).get("label") else "ocr")
    project.rebuild_pages_dir()
    return labels


def _resolve_contents(project: Project, toc, vocab: set, pages: list, hocrs: dict, labels: list) -> None:
    """Parse the entries of the table of contents and link each one to its page."""
    root = project.root
    edits = TE.load(root)
    if toc.pages or edits:
        toc.entries = T.parse_entries([hocrs.get(p.key) for p in pages], toc) if toc.pages else []
        for e in toc.entries:       # repair OCR slips in the titles with the book's own vocabulary (the bookmarks show them)
            e.title = " ".join(O.fix_token(w, 60, vocab) for w in e.title.split())
        if edits is not None:
            TE.apply(toc, edits)
        T.resolve_targets(toc.entries, [l for l, _ in labels], [None if outside_role(p) else hocrs.get(p.key) for p in pages], set(toc.pages))      # (a back cover often lists the chapters as well)
        if T.refine_titles(toc.entries, [hocrs.get(p.key) for p in pages]):
            console.print("[dim]Contents: titles taken from the pages they point to where those read better[/]")
        toc.entries = [e for e in toc.entries if e.title]
        (root / "cache" / "toc.json").write_text(json.dumps(toc.to_dict(), ensure_ascii=False, indent=1))
        console.print(f"[dim]Contents: {T.summary(toc)}[/]")
    project.toc = toc


def _interactive_lists(project: Project, s: dict, res, pages: list, hocrs: dict, labels: list, partial: bool):
    """Analyse index, bibliography, figures and timelines; returns the link plan or None."""
    # the other lists of a non-fiction book: index and registers, bibliography, figures, timelines - every page number a link
    reg_plan = None
    if hocrs and s.get("interactive_lists", True) and not partial:
        try:
            from ..text import register as RG
            reg_plan = RG.build([hocrs.get(p.key) for p in pages], [l for l, _ in labels], [res.feats[p.key]["measure"]["ptype"] for p in pages])
            project.reg_plan = reg_plan
            console.print(f"[dim]Lists: {RG.summary(reg_plan)}[/]")
        except Exception as e:  # noqa: BLE001
            console.print(f"[yellow]Lists skipped: {e}")
    return reg_plan


def _pdf_entries(res, pages: list, hocrs: dict, ocr_out: dict, ocr_text_pdf: dict) -> list[dict]:
    """Per page what the PDF builder needs: renderings, placement, size and text layer."""
    lay = res.layout
    # entries for the PDFs
    entries = []
    for p in pages:
        f = res.feats[p.key]
        entries.append({"key": p.key, "renders": res.renders[p.key], "place": lay["place"][p.key],
                        "flat_size": (f["measure"]["W"], f["measure"]["H"]), "measure": f["measure"],
                        "textsig": stable_hash(hocrs[p.key].words, hocrs[p.key].page) if p.key in hocrs else None,
                        "textpdf": str(ocr_text_pdf.get(p.key) or (ocr_out[p.key].with_suffix(".pdf") if p.key in ocr_out else "")) or None})
    return _true_height(entries, [outside_role(p) for p in pages], lay["canvas"][1])


def _true_height(entries: list[dict], roles: list, page_height: float) -> list[dict]:
    """A spine is held up to the camera and so comes out larger than the book lying below it. In the PDF it gets the height of the cover; the picture keeps every pixel.
    Several spine pictures share one factor: a piece of a spine does not grow to the height of a whole one."""
    heights = {role: [e["flat_size"][1] * e["place"].get("scale_y", e["place"]["scale"]) for e, x in zip(entries, roles) if x == role] for role in ("cover", "spine")}
    if not heights["spine"]:
        return entries
    nearer = max(heights["spine"]) / (heights["cover"][0] if heights["cover"] else page_height)
    if nearer <= 1.02:                                    # shorter than the cover: perhaps only a part of it is in the picture
        return entries
    for i, (e, role) in enumerate(zip(entries, roles)):
        if role == "spine":
            entries[i] = {**e, "nearer": round(nearer, 4), "renders": {k: v * nearer if k.startswith("dpi_") else v for k, v in e["renders"].items()}}
    return entries


def _descriptions(project: Project, meta: dict, key: str) -> list[str]:
    """What a screen reader says for the pictures of one page: number, caption and the words read inside."""
    out = []
    for fig in getattr(project, "figures", {}).get(key, []):
        out.append(". ".join(x for x in (figures_text.title_of(fig, meta.get("language")), fig.caption, fig.words) if x))
    return out


def _blocks(entries: list, chunk: int, starts: set[int]) -> list[tuple[int, list]]:
    """(first index, pages) of each PDF block: at most `chunk` pages, a new one where a chapter begins."""
    out, a = [], 0
    for i in range(1, len(entries) + 1):
        if i == len(entries) or i - a >= chunk or (i in starts and i - a >= 4):
            out.append((a, entries[a:i]))
            a = i
    return out


BLOCKS = {"built": 0, "reused": 0}       # PDF blocks made / found again by the export that ran last (the job says so when it ends)


def _watermark(s: dict, pages: list, entries: list, hocrs: dict, canvas, dpi: float) -> dict:
    """Which of the pages of this file carry the small word mark, and where (output/watermark.py)."""
    mode = s["watermark"]
    if mode == "off":
        return {}
    try:
        by_key = {p.key: p for p in pages}
        inside = [i for i, e in enumerate(entries) if not outside_role(by_key[e["key"]]) and not is_extra(by_key[e["key"]])]

        def text_of(i):
            h = hocrs.get(entries[i]["key"])
            return "\n".join(" ".join(ln["words"]) for ln in h.lines) if h is not None else ""

        def picture_of(i):
            r = entries[i]["renders"]
            return r.get("color") or r.get("gray") or r.get("bw")

        def size_of(i):                                               # points; the picture fills the page
            w, h = Image.open(picture_of(i)).size
            r = entries[i]["renders"]
            d = float(r.get("dpi_color" if r.get("color") else "dpi_gray" if r.get("gray") else "dpi_bw", dpi))
            return w * 72 / d, h * 72 / d
        return WM.plan(mode, inside, text_of, picture_of, size_of)
    except Exception:  # noqa: BLE001 - a mark is never worth an export
        swallowed("export.watermark")
        return {}


def _save_giving_way(pdf, out: Path, stage: str, total: int) -> None:
    """Writes the PDF so that the rest of the program goes on meanwhile. The library holds the interpreter while it writes, which with a big book on a slow disk
    stopped every answer of the web interface for more than a minute; at every percent it calls back, and there the others get their turn (and a cancel its effect)."""
    half = total // 2

    def turn(percent: int) -> None:
        time.sleep(0.002)
        PG.report(stage, half + (total - half) * min(100, int(percent)) // 100, total)
    try:
        pdf.save(out, compress_streams=True, object_stream_mode=pikepdf.ObjectStreamMode.generate, progress=turn)
    except BaseException:
        out.unlink(missing_ok=True)
        raise


def _write_pdfs(project: Project, s: dict, variants: list, entries: list, labels_pdf: list, outline: list, toc, reg_plan, pages: list,
                hocrs: dict, canvas, dpi: float, meta: dict, suffix: str, heads: list | None = None, empty: set[int] = frozenset()) -> tuple[dict, set]:
    """Assemble one PDF per variant from cached blocks and add metadata, page labels, links, bookmarks and notes.

    empty: positions of the pages that are left out of the files; everything is furnished with them in place, then they go, so that links and bookmarks fit.
    A `suffix` marks a page range: those PDFs get no links. Returns (outputs, names of the blocks in use).
    """
    name, root = project.name, project.root
    partial = bool(suffix)
    shutil.rmtree(root / "cache" / "pdfchunks", ignore_errors=True)      # (earlier versions joined the blocks there first)
    parts_dir = root / "cache" / "pdfparts"          # finished blocks stay: a later export only builds what changed
    parts_dir.mkdir(parents=True, exist_ok=True)
    keep_parts: set[str] = set()
    chunk = int(s["pdf_chunk"])
    outputs = {}
    marked = _watermark(s, pages, entries, hocrs, canvas, dpi) if variants else {}
    held: dict[str, list[str]] = {}
    for v in variants:
        parts = []
        with term.progress(console) as prog:
            t = prog.add_task(f"PDF {v}", total=len(entries))
            starts = {e.target for e in toc.entries if e.level == 0 and e.target is not None} | {i for _, i in outline}
            PG.report(f"PDF {v}", 0, len(entries))
            for ci, block in _blocks(entries, chunk, starts):
                out = parts_dir / f"{v}_{_chunk_signature(block, v, canvas, dpi)}.pdf"
                if not out.exists():
                    part_tmp = out.with_suffix(".tmp")
                    _build_chunk(block, v, canvas, dpi, part_tmp)
                    os.replace(part_tmp, out)
                    BLOCKS["built"] += 1
                else:
                    BLOCKS["reused"] += 1
                keep_parts.add(out.name)
                held[out.name] = [e["key"] for e in block]
                parts.append(out)
                prog.advance(t, len(entries[ci:ci + chunk]))
                PG.report(f"PDF {v}", (ci + len(block)) // 2, len(entries))      # half of the work: the other half is writing the file
        sources = [pikepdf.open(part) for part in parts]           # must stay open until the whole is saved
        final = FIN.folder(root) / f"{name}{suffix}_{v}.pdf"
        with pikepdf.Pdf.new() as pdf:                             # joined and furnished in one go: a big book is written to a slow disk once, not twice
            for src in sources:
                pdf.pages.extend(src.pages)
            _set_metadata(pdf, meta, v, len(entries) - len(empty))
            linked = any(e.target is not None for e in toc.entries) and not partial
            tree = bool(heads) and len(heads) >= 3 and not partial        # the bookmarks are the headings of the book, nested (the same as in the text)
            toc_name = "Inhaltsverzeichnis" if (meta.get("language") or "de").startswith("de") else "Contents"
            if linked:                 # clickable table of contents: link rectangles on the TOC pages (and bookmarks, where there are no headings)
                T.apply_to_pdf(pdf, toc, lambda pi, bb: _toc_rect(entries[pi], hocrs[pages[pi].key], bb, canvas, dpi), toc_name, bookmarks=not tree)
            if tree:
                OL.apply_to_pdf(pdf, heads, (toc_name, toc.pages[0]) if linked and toc.pages else None)
            elif not linked and outline:
                with pdf.open_outline() as ol:
                    for title, idx in outline:
                        ol.root.append(pikepdf.OutlineItem(title, idx))
            if reg_plan and reg_plan.sections and not partial:
                from ..text import register as RG
                RG.apply_to_pdf(pdf, reg_plan, lambda pi, bb: _toc_rect(entries[pi], hocrs[pages[pi].key], bb, canvas, dpi))
            if not partial and s.get("figure_bookmarks", True):
                _figure_bookmarks(pdf, project, pages, meta.get("language"))
            if not partial and getattr(project, "qrs", None):
                QR.apply_to_pdf(pdf, {i: project.qrs[pg.key] for i, pg in enumerate(pages) if pg.key in project.qrs and i < len(entries)},
                                lambda pi, bb: _toc_rect(entries[pi], hocrs[pages[pi].key], bb, canvas, dpi, pad=0.0))
            if s.get("notes_in_pdf", True):
                NT.annotate(pdf, NT.exportable(project), [x["key"] for x in entries])
            EMPTY.take_out(pdf, empty)
            stay = [i for i in range(len(entries)) if i not in empty]
            kept_labels = [labels_pdf[i] for i in stay]
            _labels_to_pdf(pdf, kept_labels)
            tagging.tag(pdf, [_descriptions(project, meta, entries[i]["key"]) for i in stay])
            WM.draw(pdf, {n: marked[i] for n, i in enumerate(stay) if i in marked})
            _save_giving_way(pdf, final.with_suffix(".tmp"), f"PDF {v}", len(entries))
        for src in sources:
            src.close()
        os.replace(final.with_suffix(".tmp"), final)
        outputs[v] = final
        if s.get("pdfa") and not suffix:
            try:
                outputs[f"{v}_pdfa"] = pdfa.convert(final, final.with_name(f"{final.stem}_pdfa.pdf"))
            except Exception as e:  # noqa: BLE001
                console.print(f"[yellow]PDF/A copy skipped: {e}")
        per = int(s.get("volume_pages") or 0)
        if per and not suffix:
            outputs.update({f"{v}_t{n}": f for n, f in enumerate(split_volumes(final, per), 1)})
    cleared.note_parts(parts_dir, held)
    if not partial:
        EMPTY.note(root, [outputs[v].name for v in variants], [entries[i]["key"] for i in sorted(empty)])
    return outputs, keep_parts


def _write_list_files(pdf_dir: Path, name: str, reg_plan, labels: list) -> dict:
    """Sources (with where they are cited) and timeline as files of their own."""
    outputs = {}
    if reg_plan:
        try:
            from ..text import register as RG
            if reg_plan.entries:
                (pdf_dir / f"{name}_sources.md").write_text(RG.sources_markdown(reg_plan, labels), encoding="utf-8")
                outputs["sources"] = pdf_dir / f"{name}_sources.md"
            if reg_plan.timeline:
                (pdf_dir / f"{name}_timeline.csv").write_text(RG.timeline_csv(reg_plan, labels), encoding="utf-8")
                outputs["timeline"] = pdf_dir / f"{name}_timeline.csv"
        except Exception as e:  # noqa: BLE001
            console.print(f"[yellow]List files skipped: {e}")
    return outputs


def _write_text(project: Project, s: dict, pages: list, entries: list, hocrs: dict, labels: list, ocr_out: dict, toc, reg_plan, outline: list, meta: dict, res=None) -> dict:
    """Full text (Markdown and plain), table of contents and EPUB; nothing without recognised text."""
    name, pdf_dir = project.name, FIN.folder(project.root)
    outputs = {}
    if not ocr_out:
        return outputs
    pg, whole = [], []
    for p, (lab, c) in zip(pages, labels):
        if p.key in hocrs:
            found = getattr(project, "figures", {}).get(p.key, [])
            blocks = sorted(getattr(project, "science", {}).get(p.key, []) + getattr(project, "qrs", {}).get(p.key, []), key=lambda b: b.box[1])
            marks = None
            if res is not None and s.get("fulltext_emphasis", True) and res.feats.get(p.key, {}).get("flat") and p.key in ocr_out:
                try:                                                  # italic and bold words, read from the shape of the print
                    marks = EMPH.load(project.root, p.key, Path(ocr_out[p.key]).with_suffix(".hocr"), Path(res.feats[p.key]["flat"]), hocrs[p.key])
                except Exception:  # noqa: BLE001
                    swallowed("export.emphasis")
            paras = O.reorder(O.page_paragraphs(sblocks.without(figures_text.without(hocrs[p.key], found), blocks), strip_running=(p.overrides or {}).get("mode") != "flap", marks=marks), (p.overrides or {}).get("order"))
            pg.append((lab, sblocks.insert(figures_text.insert(paras, found, meta.get("language")), blocks)))
            whole.append(False)
    pg = O.tidy_pages(pg, whole, {i: [e for e in toc.entries if e.page_index == i] for i in toc.pages},
                      [p.key for p in pages if p.key in hocrs], [p.key for p in pages])
    toc_by_key: dict = {}
    for e_ in toc.entries:                                            # the headings of the book are headings of the text
        if e_.target is not None and 0 <= e_.target < len(pages):
            toc_by_key.setdefault(pages[e_.target].key, []).append(e_)
    pg = O.mark_headings(pg, [p.key for p in pages if p.key in hocrs], toc_by_key, {pages[i].key for i in toc.pages if 0 <= i < len(pages)}, O.build_vocab(hocrs.values()))
    from ..text import heading_edits as HE
    pg = HE.apply(pg, HE.load(project.root))                        # what was corrected by hand wins
    project._reflow = {"pg": pg, "keys": [p.key for p in pages if p.key in hocrs]}        # the paragraphs, for the reflowed PDF (after the pictures are written)
    from . import cite as CITE
    md = O.fulltext_markdown(meta.get("title", name), pg, meta.get("language"), bool(s.get("fulltext_page_marks", False)),
                             CITE.cite_key(meta, name) if s.get("fulltext_cite_keys", False) else "")
    if s.get("fulltext_frontmatter", True):
        from . import fulltext_extras as FX
        from .. import __version__ as jbs_version
        md = FX.front_matter(meta, len(pg), jbs_version) + md
    (pdf_dir / f"{name}_fulltext.md").write_text(md)
    try:
        from . import fulltext_extras as FX
        if s.get("fulltext_html"):
            from . import htmlbook
            outputs["html"] = htmlbook.write(md, pdf_dir / f"{name}.html", meta.get("title", name))
        if s.get("fulltext_chunks", True):
            FX.write_chunks(md, meta.get("title", name), pdf_dir / f"{name}_chunks.jsonl", [p.key for p in pages if p.key in hocrs])
            outputs["chunks"] = pdf_dir / f"{name}_chunks.jsonl"
        if s.get("fulltext_chapters", False):
            made = FX.split_chapters(md, pdf_dir / f"{name}_chapters_md", meta.get("title", name))
            if made:
                outputs["chapters_md"] = pdf_dir / f"{name}_chapters_md"
    except Exception as e_:  # noqa: BLE001
        console.print(f"[yellow]Text extras skipped: {e_}")
    outputs["fulltext"] = pdf_dir / f"{name}_fulltext.md"
    if toc.entries:
        (pdf_dir / f"{name}_toc.md").write_text(T.markdown(toc, [l for l, _ in labels]))
        outputs["toc"] = pdf_dir / f"{name}_toc.md"
    try:
        from .library import find_isbns
        ends = [p.key for p in pages[:12] + pages[max(12, len(pages) - 4):] if p.key in hocrs]      # the imprint and the covers: any other number belongs to a book that is cited
        project.isbn_candidates = find_isbns("\n".join(" ".join(ln["words"]) for k in ends for ln in hocrs[k].lines))[:3]
    except Exception:  # noqa: BLE001
        project.isbn_candidates = []
    try:
        from .library import export_epub
        epub_blocks, epub_cites, epub_nav = {}, [], []
        epub_no, n_ep = {}, 0
        for i_, p_ in enumerate(pages):                              # book position -> page number inside the EPUB text
            if p_.key in hocrs:
                n_ep += 1
                epub_no[i_] = n_ep
        if reg_plan is not None and reg_plan.sections:
            from ..text import register as RG
            epub_blocks, epub_cites, epub_nav = RG.epub_blocks(reg_plan, [hocrs.get(p_.key) for p_ in pages], [l for l, _ in labels], epub_no)
        # chapters: from the table of contents if there is one, else the detected chapter pages
        starts = [(c_["title"], c_["from"] - 1) for c_ in CH.plan(toc.to_dict()["entries"], len(pages))] if toc.entries else []
        epub_chapters = []
        for t_, i_ in starts or outline:
            first = next((epub_no[j] for j in range(i_, len(pages)) if j in epub_no), None)      # a title page may have no text
            if first:
                epub_chapters.append((t_, first))
        cover = next((x["renders"].get("color") or x["renders"].get("gray") for x, p_ in zip(entries, pages) if outside_role(p_) == "cover"), None)
        born = project.db.execute("SELECT MIN(ts) FROM captures").fetchone()[0]       # the first picture ever taken of this book, wherever it is now
        outputs["epub"] = export_epub(pdf_dir / f"{name}_fulltext.md", pdf_dir / f"{name}.epub", meta, epub_blocks, epub_cites, epub_nav,
                                      chapters=epub_chapters, cover=cover, rtl=s.get("reading_direction") == "rtl", book_id=str(born or ""))
    except Exception as e:  # noqa: BLE001
        console.print(f"[yellow]EPUB skipped: {e}")
    body_md = re.sub(r"\A---\n.*?\n---\n", "", md, flags=re.S)                  # no front matter in the plain text
    plain = "\n\n".join(re.sub(r'<!--.*?-->|<a id="[\w-]+"></a>\n?|\*\*|^> |^#{2,6} |  $', "", b, flags=re.M).strip() for b in body_md.split("\n\n")
                         if not b.startswith("# ") and b.strip() and b.strip() not in {f"## {w}" for w in O.CONTENTS.values()} and not re.match(r"^\s*(?:- )?\[.*\]\(#[\w-]+\)", b))
    (pdf_dir / f"{name}_fulltext.txt").write_text(re.sub(r"\n{3,}", "\n\n", plain))
    return outputs


def _write_vitrine(pdf_dir: Path, name: str, s: dict, meta: dict, pages: list, entries: list, hocrs: dict, labels: list, canvas, outline: list, reg_plan, iiif_base: str | None) -> dict:
    """The folder to hand on (with a IIIF manifest if a web address is given)."""
    outputs = {}
    try:
        from . import vitrine as VT
        if not meta.get("rights"):
            console.print("[yellow]No rights statement in the metadata (jbs meta {0} --rights \"public domain\" ...): the folder will say 'not stated'.[/]".format(name))
        idx = VT.build(pdf_dir / f"{name}_vitrine", meta, pages, entries, hocrs, labels, canvas, outline, rtl=s.get("reading_direction") == "rtl",
                       links=(reg_plan.links if reg_plan else None), made=s["watermark"] != "off")
        outputs["vitrine"] = idx
        if iiif_base:
            from . import iiif
            outputs["iiif_manifest"] = iiif.write(idx.parent, iiif_base, meta, labels)
    except Exception as e:  # noqa: BLE001
        console.print(f"[yellow]Vitrine skipped: {e}")
    return outputs


def _write_companions(project: Project, pages: list, hocrs: dict, labels: list, ocr_out: dict, meta: dict) -> dict:
    """Files that travel with the book: notes and cards, hOCR and page texts, citation data."""
    name, pdf_dir = project.name, FIN.folder(project.root)
    outputs = {}
    try:
        mine = NT.exportable(project)
        if mine:
            (pdf_dir / f"{name}_notes.md").write_text(NT.markdown(meta, mine, pages, labels), encoding="utf-8")
            (pdf_dir / f"{name}_cards.tsv").write_text(NT.anki_csv(meta, mine, pages, labels), encoding="utf-8")
            outputs["notes"], outputs["cards"] = pdf_dir / f"{name}_notes.md", pdf_dir / f"{name}_cards.tsv"
    except Exception as e:  # noqa: BLE001
        console.print(f"[yellow]Notes skipped: {e}")
    if hocrs:
        try:
            from . import ocrpack
            hz = ocrpack.hocr_zip(pdf_dir / f"{name}_hocr.zip", pages, ocr_out, labels)
            if hz:
                outputs["hocr_zip"] = hz
            (pdf_dir / f"{name}_pages.txt").write_text(ocrpack.pages_text(pages, hocrs, labels), encoding="utf-8")
            outputs["pages_txt"] = pdf_dir / f"{name}_pages.txt"
        except Exception as e:  # noqa: BLE001
            console.print(f"[yellow]hOCR package skipped: {e}")
    try:
        from . import cite
        m = project.metadata()
        (pdf_dir / f"{name}.bib").write_text(cite.bibtex(m, name), encoding="utf-8")
        (pdf_dir / f"{name}.csl.json").write_text(cite.csl_json(m, name), encoding="utf-8")
        outputs["bibtex"], outputs["csl_json"] = pdf_dir / f"{name}.bib", pdf_dir / f"{name}.csl.json"
    except Exception as e:  # noqa: BLE001
        console.print(f"[yellow]Citation files skipped: {e}")
    return outputs


SHOTS_FILE = "shots_sorted.json"


def _shots_state(project: Project) -> str:
    """Everything that decides which shots of the book stay: the captures, their order and what is known about them, the kept pictures, the text read
    so far, the settings and the code that sorts. As long as it is the same, sorting them again would change nothing."""
    from ..core import codeversion as CV
    from ..core.utils import MEASURE_VERSION
    root, here = project.root, Path(__file__).resolve().parent.parent
    look = {"label", "redact", *P.HAND_KEYS}                    # edits on a page that say nothing about its shot
    size = lambda f: f.stat().st_size if f.is_file() else -1      # noqa: E731
    caps = [[r["id"], r["file"], r["status"], r["info"], size(root / r["file"])] for r in project.db.execute("SELECT id, file, status, info FROM captures ORDER BY id")]
    rows = [[r["capture_id"], r["part"], r["status"], r["sort_key"], {k: v for k, v in json.loads(r["overrides"] or "{}").items() if k not in look}]
            for r in project.db.execute("SELECT capture_id, part, status, sort_key, overrides FROM pages ORDER BY id")]
    kept = sorted([f.name, f.stat().st_size] for f in refused.folder(root).glob("*") if f.is_file()) if refused.folder(root).is_dir() else []
    text = sorted([f.name, f.stat().st_size, f.stat().st_mtime_ns] for f in (root / "cache" / "ocr").glob("*.hocr"))
    code = [CV.version(here / f) for f in ("capture/survey.py", "capture/recall.py", "core/refused.py", "core/repair.py")]
    return stable_hash(caps, rows, kept, text, code, MEASURE_VERSION, {k: v for k, v in project.settings().items() if k not in ("scan_range", "return_by")})


def _shots_seen(project: Project) -> str | None:
    try:
        return json.loads((project.root / "cache" / SHOTS_FILE).read_text(encoding="utf-8"))["state"]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _note_shots(project: Project) -> None:
    (project.root / "cache" / SHOTS_FILE).write_text(json.dumps({"state": _shots_state(project)}), encoding="utf-8")


def _sort_shots(project: Project) -> None:
    """Before the pages are made: refused pictures that show missing pages come in, of several shots of a page the best stays."""
    taken = refused.reconcile(project)                     # no page is lost to a refusal of the automatic mode
    if taken:
        console.print(f"[yellow]{len(taken)} kept pictures show pages the book did not have: taken over (scans {', '.join(map(str, taken))})")
    from ..capture import survey
    sv = survey.run(project)                              # every shot of the book, also those in the bin: the best of each page stays, or they are calculated into one
    if sv["groups"]:
        console.print(f"[dim]Survey of the shots: {len(sv['groups'])} pages photographed more than once, {sv['restored']} taken out of the bin, "
                      f"{sv['set_aside']} put aside, {sv['mended']} calculated from several shots[/]")
    from ..capture import recall
    back = recall.run(project)                            # what the book lacks and the bin has: the printed numbers and the halves of the double pages say so
    if back:
        console.print(f"[green]{len(back)} shots taken out of the bin, they show pages the book did not have (scans {', '.join(str(b['scan']) for b in back)})")
    aside = refused.set_aside_covered(project)             # of two shots of a page, the one with the hand over it leaves
    if aside:
        console.print(f"[yellow]{len(aside)} shots with a hand over the print set aside, a free shot of the same page is in the book "
                      f"(scans {', '.join(map(str, aside))}; in the bin, can be restored)")
    if project.setting("drop_duplicates"):                # the same pages photographed twice: the sharper shot stays, the other goes to the bin
        from ..core import repair
        fixed = repair.auto_apply(project, only=("doubles", "repeats"))
        if fixed.get("asked"):
            console.print("[yellow]Duplicate shots are left in (repair mode ask): `jbs repair` shows them")
        elif fixed["applied"]:
            project.duplicates_set_aside = [d["text"] for d in fixed["applied"]]
            console.print(f"[yellow]{len(fixed['applied'])} pages photographed twice: the sharper shot stays, the other is in the bin (`jbs repair --undo` takes it back)")
        for d in fixed["failed"]:
            console.print(f"[yellow]Duplicate not removed: {d['text']}: {d['error']}")


def _prepare(project: Project, page_range) -> "P.ProcessResult":
    """Before anything is written: room on the disk, refused pictures that show missing pages taken over, shots with a hand over the
    print set aside, the pictures processed, covers told apart, files of blacked-out pages removed. Returns the result of processing."""
    project.need_raw()
    n_pages, files = len(project.pages()), FIN.ready(project)
    work = project.root / "cache"
    if work.stat().st_dev != project.root.stat().st_dev:               # the work files lie on another disk: the PDFs' blocks and the room to work are needed there
        need_gb = {work: n_pages * (4.5 if files.stat().st_dev != work.stat().st_dev else 3.0 + project.PEAK_MB) / 1000 + 1.0}
        if files.stat().st_dev != work.stat().st_dev:
            need_gb[files] = n_pages * 4.0 / 1000 + 1.0
    else:
        need_gb = {project.root: n_pages * (3.0 + project.PEAK_MB) / 1000 + 1.0}  # the PDFs and their kept blocks, a second copy while joining, room to work
    if work.stat().st_dev == project.root.stat().st_dev != files.stat().st_dev:              # the finished files lie on another disk: each one needs room for its part
        need_gb = {project.root: n_pages * 4.5 / 1000 + 1.0, files: n_pages * 4.0 / 1000 + 1.0}
    for place, gb in need_gb.items():
        if free_gb(place) < gb:
            raise RuntimeError(f"Not enough disk space for the export: {free_gb(place):.1f} GB free, about {gb:.1f} GB needed" + (f" ({places.disk_name(place.resolve())})" if places.disk_name(place.resolve()) else ""))
    if _shots_state(project) != _shots_seen(project):      # captures came, went or were changed since they were sorted last (an edit on a page does not)
        _sort_shots(project)
        _note_shots(project)
    project.stood = stale.standing(project)
    from ..capture import recall
    res = P.run(project, upto="layout")                    # first every page finds its place, then the pages are drawn - once
    if not page_range and recall.maybe_late(project) and read_for_check(project, res)[0]:      # pages caught up later and appended: read now (kept for the export), then into their gap
        moved = recall.late(project)
        if moved:
            console.print(f"[green]{len(moved)} captures taken later moved to the place of their page numbers: {', '.join('-'.join(map(str, m['numbers'])) for m in moved)}")
            project.stood = stale.standing(project)
            res = P.run(project, upto="layout")
    unfold = recall.fold_outs(project, res)
    if covers.arrange(project)["changed"] or unfold:      # covers and sheets that fold out are told apart once their pictures are straightened
        project.stood = stale.standing(project)
    res = P.run(project)
    project.stood = stale.settled(project, project.stood)
    if any((p.overrides or {}).get("redact") for p in res.pages) and not page_range:
        # earlier files may show what is blacked out now, so they go before new ones are written - once per state of the blacked-out areas: the files written since were
        # made with them, and removing them again at every export only made all of it (the PDF blocks too) again for nothing
        mark = project.root / "cache" / "redact_state.json"
        sig = stable_hash(sorted([p.key, (p.overrides or {}).get("redact")] for p in res.pages if (p.overrides or {}).get("redact")))
        try:
            done = json.loads(mark.read_text()).get("sig") == sig
        except (OSError, ValueError):
            done = False
        if not done:
            gone = cleared.clear_files(project.root, project.name, {p.key for p in cleared.redacted(res.pages)})
            if gone:
                console.print(f"[yellow]Blacked-out pages: {len(gone)} earlier export files removed before writing new ones")
            try:
                mark.write_text(json.dumps({"sig": sig}))
            except OSError:
                pass
    return res


def _reflow_signature(project: Project, pg: list, o, covers: dict, meta: dict, res, pdf_dir: Path, name: str, preview: int) -> str | None:
    """What the reflowed PDF is made from, as one mark: the text and its structure, the options, the covers, the files of the pictures and the straightened pages that
    tables and formulas are cut from, and the code of the typesetting. None where that cannot be said safely (then the file is made again)."""
    if preview:
        return None
    try:
        from ..core import codeversion as CV
        from . import reflow as RFL
        fig_dir = pdf_dir / f"{name}_figures"
        files = []
        for _label, paras in pg:
            for p in paras:
                obj = p.get("obj")
                if p.get("kind") != "figure" or obj is None:
                    continue
                path = p.get("obj_path") if hasattr(obj, "part") else (res.feats.get(getattr(obj, "page", None)) or {}).get("flat")
                if path:
                    if hasattr(obj, "part"):                        # (the files of the pictures are written again at every export: what counts is what is in them)
                        files.append([str(path), hashlib.sha1(Path(path).read_bytes()).hexdigest()])
                    else:
                        st = Path(path).stat()
                        files.append([str(path), st.st_size, st.st_mtime_ns])
        cover_files = {k: [Path(v).stat().st_size, Path(v).stat().st_mtime_ns] for k, v in covers.items()}
        code = CV.version(Path(RFL.__file__), None)
        text = json.dumps([[label, [{k: v for k, v in p.items() if k != "obj_path"} for p in paras]] for label, paras in pg], default=str, sort_keys=True)
        if " object at 0x" in text:                                 # a value with no steady text of its own: not safe to compare
            return None
        return stable_hash(text, repr(o), files, cover_files, {k: meta.get(k) for k in ("title", "author", "language")}, code, PDF_PART_VERSION)
    except Exception:  # noqa: BLE001
        swallowed("export.reflow_signature")
        return None


def _write_reflow(project: Project, s: dict, pages: list, entries: list, res, meta: dict, pdf_dir: Path, name: str) -> dict:
    """The reflowed PDF (`<name>_reflow.pdf`: pages of the chosen format) and/or the long-page one (`<name>_long.pdf`), plus a list of the references
    that were followed to the new pages (`<name>_reflow_refs.md`). Pictures come from the files of the pictures, tables and formulas are cut from the pages."""
    import cv2

    from . import reflow as RFL
    st = project._reflow
    pg, keys = st["pg"], st["keys"]
    preview = int(getattr(project, "_reflow_preview", 0) or 0)           # a look at the first pages only: `jbs export --reflow-preview N`
    if preview:
        pg, keys = pg[:preview], keys[:preview]
    cache = project.root / "cache" / "reflow"
    cache.mkdir(parents=True, exist_ok=True)
    fig_dir = pdf_dir / f"{name}_figures"
    lang = (meta.get("language") or "de")[:2]
    word = {"table": "Tabelle" if lang == "de" else "Table", "formula": "Formel" if lang == "de" else "Formula"}
    n_cut = 0
    for (label, paras), key in zip(pg, keys):
        for p in paras:
            obj = p.get("obj")
            if p["kind"] != "figure" or obj is None:
                continue
            if hasattr(obj, "part"):                                    # a picture of the book (a table or a formula has a number as well, but no part): its file
                f = fig_dir / (f"{obj.part.lower()}.jpg" if obj.part else f"figure{obj.number:03d}.jpg")
                if f.is_file():
                    p["obj_path"] = str(f)
            else:                                                       # a table or a formula: cut out of the straightened page
                flat = (res.feats.get(obj.page) or {}).get("flat")
                size = getattr(obj, "size", None)
                img = cv2.imread(flat) if flat else None
                if img is not None and size and size[0] and size[1]:
                    h, w = img.shape[:2]
                    x0, y0, x1, y1 = (int(max(0, v)) for v in (obj.box[0] / size[0] * w, obj.box[1] / size[1] * h, obj.box[2] / size[0] * w, obj.box[3] / size[1] * h))
                    if x1 - x0 > 8 and y1 - y0 > 8:
                        f = cache / f"{key}_{n_cut:04d}.jpg"
                        cv2.imwrite(str(f), img[y0:y1, x0:x1], [cv2.IMWRITE_JPEG_QUALITY, 90])
                        p["obj_path"] = str(f)
                        n_cut += 1
                p["text"] = word.get(getattr(obj, "kind", ""), "")
    mode = s.get("reflow", "pages") if not preview else ("pages" if s.get("reflow", "off") in ("off", "long") else s.get("reflow"))
    covers = {}
    for x, p_ in zip(entries, pages):
        role = outside_role(p_)
        img = (x.get("renders") or {}).get("color") or (x.get("renders") or {}).get("gray")
        if role in ("cover", "back") and img and not covers.get("front" if role == "cover" else "back"):
            covers["front" if role == "cover" else "back"] = img
    out, rows = {}, []
    for which in ("pages", "long"):
        if mode not in (which, "both"):
            continue
        o = RFL.Opts(mode=which, format=str(s.get("reflow_format", "a5")), margin=float(s.get("reflow_margin", 16)), size=float(s.get("reflow_size", 10.5)),
                     justify=bool(s.get("reflow_justify", True)), hyphenate=bool(s.get("reflow_hyphenate", True)), marks=bool(s.get("reflow_marks", True)), lang=lang,
                     title=meta.get("title", ""), author="; ".join(PE.of(meta)))
        f = pdf_dir / (f"{name}_reflow.pdf" if which == "pages" else f"{name}_long.pdf")
        if preview:
            f = pdf_dir / f"{name}_{'reflow' if which == 'pages' else 'long'}_preview.pdf"          # never in place of the real file
        sig = _reflow_signature(project, pg, o, covers, meta, res, pdf_dir, name, preview)
        sig = sig and f"{sig}:{s['watermark']}:{WM.LOOK}"
        sig_file = project.root / "cache" / "reflow_sig.json"
        try:
            kept = json.loads(sig_file.read_text())
        except (OSError, ValueError):
            kept = {}
        hit = kept.get(f.name)
        if sig and hit and hit.get("sig") == sig and f.is_file():          # the same text, pictures, options and code as when the file was written: it is the same file
            r = {"pages": hit["pages"], "changes": hit["changes"]}
            console.print(f"[green]Reflowed PDF:[/] {f.name}: unchanged, kept ({r['pages']} pages)")
        else:
            r = RFL.write(pg, f, o, covers, meta, memory=project.root / "cache" / f"breaks_{which}.json")
            WM.on_typeset(f, s["watermark"], ("front" in covers, "back" in covers), o.margin)
            console.print(f"[green]Reflowed PDF:[/] {f.name}: {r['pages']} pages, {len(r['changes'])} references looked at")
            if sig:
                kept[f.name] = {"sig": sig, "pages": r["pages"], "changes": r["changes"]}
                try:
                    sig_file.write_text(json.dumps(kept, default=str))
                except OSError:
                    pass
        out["reflow" if which == "pages" else "long"] = f
        rows = r["changes"] or rows
    if rows:
        count: dict[str, int] = {}
        for c in rows:
            count[c["state"]] = count.get(c["state"], 0) + 1
        lines = [f"# References in the reflowed PDF - {meta.get('title') or name}", "",
                 f"{len(rows)} references looked at: " + ", ".join(f"{n} {k}" for k, n in sorted(count.items(), key=lambda kv: -kv[1])) + ".",
                 "Check the ones that are not `done` (the number stays as printed there, but it may now point to another page).", "",
                 "| Was | Now | Kind | State |", "| --- | --- | --- | --- |"]
        seen = set()
        for c in sorted(rows, key=lambda c: c["state"] == "done"):          # the ones to check first
            key = (c["old"], c["new"], c["state"])
            if key in seen:
                continue
            seen.add(key)
            lines.append(f"| {c['old']} | {c['new'] or '-'} | {c['kind']} | {c['state']} ({c['why']}) |")
        (pdf_dir / f"{name}_reflow_refs.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        out["reflow_refs"] = pdf_dir / f"{name}_reflow_refs.md"
    return out


def _figure_bookmarks(pdf, project: Project, pages: list, language) -> int:
    """A bookmark group with every picture of the book (its number and caption), each leading to its page."""
    items = [(i, f) for i, pg in enumerate(pages) for f in getattr(project, "figures", {}).get(pg.key, []) if not f.part]
    if not items or len(items) > 400:
        return 0
    word = figures_text.names(language)[0]
    group = pikepdf.OutlineItem(figures_text.PLURAL.get(str(language or "de")[:2].lower(), "Figures"), 0)
    for i, f in items:
        title = (f.own or f"{word} {f.number}") + (f" - {f.caption[len(f.own):].strip(' .:-')[:70]}" if f.caption and f.own and len(f.caption) > len(f.own) + 2 else (f" - {f.caption[:70]}" if f.caption and not f.own else ""))
        group.children.append(pikepdf.OutlineItem(title.strip(), min(i, len(pdf.pages) - 1)))
    with pdf.open_outline() as ol:
        ol.root.append(group)
    return len(items)


def _optional_outputs(run, outputs: dict, want_master: bool, wanted: set, want_cbz: bool, want_proof: bool, keep_parts) -> None:
    """What the book gets besides the PDFs and the text: the master copy, ALTO, marked passages, the record, the time-lapse, CBZ,
    the list files and the correction package; then the PDF blocks that are no longer used are removed. Each one may fail alone."""
    (
        project, s, pages, entries, hocrs, labels, reg_plan, meta, root, pdf_dir, name, res, do_pdf, do_text
    ) = (
        run.project, run.s, run.pages, run.entries, run.hocrs, run.labels, run.reg_plan, run.meta, run.root,
        run.pdf_dir, run.name, run.res, run.do_pdf, run.do_text
    )
    if want_master and do_pdf:
        if any((p.overrides or {}).get("redact") for p in pages):
            console.print("[yellow]Master copy skipped: it shows the untouched captures, and this book has blacked-out pages")
        else:
            outputs["master"] = write_master(pdf_dir / f"{name}_master.pdf", project, pages)
    for kind in sorted(wanted):
        if (kind == "timelapse" and not do_pdf) or (kind != "timelapse" and not do_text):
            continue
        try:
            if kind == "alto":
                outputs["alto"] = extras.write_alto(pdf_dir / f"{name}_alto.zip", pages, hocrs, labels, meta.get("title") or name)
            elif kind == "marks":
                from . import marks
                quotes = marks.harvest([(labels[n][0] or str(n + 1), Path(res.feats[p.key]["flat"])) for n, p in enumerate(pages)
                                        if not (p.overrides or {}).get("redact") and res.feats[p.key]["measure"].get("mode") == "normal"], project.setting("ocr_langs"))   # maps and full pictures are not read for marks
                (pdf_dir / f"{name}_marks.md").write_text(marks.markdown(meta.get("title") or name, quotes), encoding="utf-8")
                (pdf_dir / f"{name}_marks.tsv").write_text(marks.anki(meta.get("title") or name, quotes), encoding="utf-8")
                (pdf_dir / f"{name}_marks.json").write_text(json.dumps(quotes, ensure_ascii=False), encoding="utf-8")
                outputs["marks"] = pdf_dir / f"{name}_marks.md"
            elif kind == "protocol":
                outputs["protocol"] = extras.write_protocol(pdf_dir / f"{name}_protocol.json", project, pages, res, labels)
            elif any((p.overrides or {}).get("redact") for p in pages):
                console.print("[yellow]Time-lapse skipped: it shows the untouched captures, and this book has blacked-out pages")
            else:
                outputs["timelapse"] = extras.write_timelapse(pdf_dir / f"{name}_timelapse.mp4", list(dict.fromkeys(project.root / p.file for p in pages)))
        except Exception as e:  # noqa: BLE001
            console.print(f"[yellow]{kind} skipped: {e}")
    if want_cbz and do_pdf:
        try:
            from . import cbz
            outputs["cbz"] = cbz.build(pdf_dir / f"{name}.cbz", {**meta, "title": meta.get("title") or name},
                                       [e["renders"]["color"] for i, e in enumerate(entries) if i not in run.empty], s.get("reading_direction") == "rtl")
        except Exception as e:  # noqa: BLE001
            console.print(f"[yellow]CBZ skipped: {e}")
    if reg_plan and do_text:
        try:
            outputs.update(_write_list_files(pdf_dir, name, reg_plan, [l for l, _ in labels]))
        except Exception as e:  # noqa: BLE001
            console.print(f"[yellow]List files skipped: {e}")
    if want_proof and do_pdf:
        try:
            from . import ocrpack
            outputs["proof_pack"] = ocrpack.proof_zip(pdf_dir / f"{name}_proof.zip", pages, entries, hocrs, labels)
        except Exception as e:  # noqa: BLE001
            console.print(f"[yellow]Correction package skipped: {e}")
    if keep_parts is not None:
        for old in (root / "cache" / "pdfparts").glob("*.pdf"):
            if old.name not in keep_parts:
                old.unlink(missing_ok=True)
        for old in (root / "cache" / "pdfparts").glob("*.tmp"):
            old.unlink(missing_ok=True)



def _finish(run, outputs: dict) -> dict:
    """The last small pieces (tables and formulas, full text, pictures, the folder to hand on, the flipbook, companion files, the
    report), then the record of what is up to date. Returns the files."""
    (
        project, s, pages, entries, hocrs, labels, ocr_out, toc, reg_plan, outline, meta, root, pdf_dir, name, canvas,
        res, vitrine, iiif_base, do_pdf, do_text, flipbook, page_range, t0, left_out, groups, marker
    ) = (
        run.project, run.s, run.pages, run.entries, run.hocrs, run.labels, run.ocr_out, run.toc, run.reg_plan,
        run.outline, run.meta, run.root, run.pdf_dir, run.name, run.canvas, run.res, run.vitrine, run.iiif_base,
        run.do_pdf, run.do_text, run.flipbook, run.page_range, run.t0, run.left_out, run.groups, run.marker
    )
    steps = max(6, len(pages))       # the small pieces at the end (files for programs, text, pictures, shelf files, report) in as many units as the book has pages, since their work grows with the book: the bar and the time then are right for a small and for a large one
    at = lambda k: round(k * steps / 6)      # noqa: E731 - the six pieces in units of pages
    PG.report("Full text and extras", 0, steps)
    if ocr_out and do_text:
        try:
            outputs.update(science.write(root, pdf_dir, name, getattr(project, "science", {}), pages, hocrs, res.feats,
                                         {p.key: labels[i][0] or "-" for i, p in enumerate(pages)}))
        except Exception as e:  # noqa: BLE001
            console.print(f"[yellow]Tables and formulas skipped: {e}")
    if do_text and getattr(project, "qrs", None):
        try:
            listed = QR.listing(project.qrs, pages, {p.key: labels[i][0] or "-" for i, p in enumerate(pages)}, meta.get("title") or name)
            if listed:
                (pdf_dir / f"{name}_links.md").write_text(listed, encoding="utf-8")
                outputs["links"] = pdf_dir / f"{name}_links.md"
        except Exception as e:  # noqa: BLE001
            console.print(f"[yellow]List of QR codes skipped: {e}")
    PG.report("Full text and extras", at(1), steps)
    if do_text:
        outputs.update(_write_text(project, s, pages, entries, hocrs, labels, ocr_out, toc, reg_plan, outline, meta, res))
    PG.report("Full text and extras", at(2), steps)
    try:
        found = [f for p in pages for f in getattr(project, "figures", {}).get(p.key, [])] if do_text else []
        listed = figures_out.write(FIN.folder(root), name, found, {p.key: labels[i][0] or "-" for i, p in enumerate(pages)}, root / "cache") if not page_range and do_text else None
        if listed:
            outputs["figures"] = listed
    except Exception as e:  # noqa: BLE001
        console.print(f"[yellow]Pictures skipped: {e}")
    if do_text and not page_range and (s.get("reflow", "off") != "off" or getattr(project, "_reflow_preview", 0)) and getattr(project, "_reflow", None):
        try:
            outputs.update(_write_reflow(project, s, pages, entries, res, meta, pdf_dir, name))
        except Exception as e:  # noqa: BLE001
            console.print(f"[yellow]Reflowed PDF skipped: {e}")
            swallowed("export.reflow")
    if (vitrine or iiif_base) and do_text:
        outputs.update(_write_vitrine(pdf_dir, name, s, meta, pages, entries, hocrs, labels, canvas, outline, reg_plan, iiif_base))
    # flipbook + overlay
    if flipbook and do_pdf:
        try:
            outputs.update(_flipbook(root, pages, res.renders))
        except Exception as e:  # noqa: BLE001
            console.print(f"[yellow]Flipbook skipped: {e}")

    PG.report("Full text and extras", at(4), steps)
    if do_text:
        outputs.update(_write_companions(project, pages, hocrs, labels, ocr_out, meta))
    PG.report("Full text and extras", at(5), steps)
    from ..core import flight
    flight.pages(project, pages, hocrs, labels)               # FLIGHT
    project.empty_pages = [i + 1 for i in sorted(run.empty)]
    rep = _report(project, pages, res, labels, hocrs, outputs, time.time() - t0)
    try:
        from . import summary as _SUM
        outputs["summary"] = _SUM.write(project)                 # one page about the book, from what the export left
    except Exception:  # noqa: BLE001
        swallowed("export.summary")
    outputs["report"] = rep
    outputs["page_count"] = str(len(entries) - len(run.empty))                  # what the PDFs hold: a double page shown as one picture takes two pages of the book but one page of the file
    project.write_json_mirror()
    if run.empty:
        outputs["empty_pages"] = str(len(run.empty))
    if left_out:
        outputs["left_out"] = ", ".join(map(str, left_out))
    if not page_range:
        stale.record(project, groups, getattr(project, "stood", None), read=bool(run.hocrs) or not run.pages)
    marker.unlink(missing_ok=True)
    PG.report("Full text and extras", steps, steps)
    return outputs


def read_for_check(project: Project, res) -> tuple[dict | None, list | None]:
    """The text and the printed page numbers for a check: the same reading the export does (cached in cache/ocr, so an export after it reads nothing twice),
    so that the check can tell number gaps, repeats and covered numbers too. (None, None) where text recognition is switched off or fails."""
    s = project.settings()
    if not s.get("ocr", True):
        return None, None
    try:
        pages, outer = book_order([p for p in res.pages if (res.feats.get(p.key) or {}).get("ok")])      # (the text is read from the straightened page: a check makes no finished pictures)
        if not pages:
            return None, None
        _, hocrs = _recognise(project.root, s, res, pages, True, max(res.dpi, float(s.get("out_dpi") or 400)))
        return hocrs, _number_pages(project, res, pages, outer, hocrs, True)
    except Exception:  # noqa: BLE001
        swallowed("export.read_for_check")
        return None, None


def export(project: Project, variants=VARIANTS, ocr: bool = True, flipbook: bool = True,
           page_range: tuple[int, int] | None = None, vitrine: bool = False, iiif_base: str | None = None, only=None) -> dict:
    """page_range (first, last), 1-based: only these pages go into the PDFs (named ..._p<first>-<last>_<variant>.pdf); no
    full text, EPUB or report then.

    only: a set of groups to renew, "pdf" (the PDFs and what is made from the page pictures) and/or "text" (full text, table
    of contents, EPUB, tables, lists, extras). The files of the other group stay as they are. Default: both."""
    groups = {g for g in (only or stale.GROUPS) if g in stale.GROUPS} or set(stale.GROUPS)
    do_pdf, do_text = "pdf" in groups, "text" in groups
    t0 = time.time()
    s = project.settings()
    ocr = bool(s.get("ocr", True)) if ocr is None else ocr      # not said: as the book is set, never "without text"
    res = _prepare(project, page_range)
    root = project.root
    marker = root / "cache" / RUNNING            # stays behind if the export is cut off; the web UI says so
    marker.write_text(time.strftime("%Y-%m-%d %H:%M"))
    canvas = res.layout["canvas"]
    dpi = res.dpi
    left_out = [i for i, p in enumerate(res.pages, 1) if p.key not in res.renders]
    if left_out:                                  # a book with pages missing must never look complete
        console.print(f"[red]Not in the export (could not be processed): position {', '.join(map(str, left_out))}")
    pages, outer = book_order([p for p in res.pages if p.key in res.renders])
    if not pages:
        raise RuntimeError("No processable pages.")

    _log_cleanup(pages, res)

    ocr_dpi = max(dpi, float(s.get("out_dpi") or 400))
    ocr_out, hocrs = _recognise(root, s, res, pages, ocr, ocr_dpi)
    if hocrs:                                             # words that were read and are gone from the finished page: drawn again without cleaning its margins
        back = printkept.heal(project, res, hocrs, lambda: P.run(project))
        if back:
            console.print(f"[green]{len(back)} pages drawn again: cleaning their margins had taken print away[/]")
    exposed = redact.leaks(pages, hocrs)                  # rather no export than one that shows what must not be shown
    if exposed:
        marker.unlink(missing_ok=True)
        raise RuntimeError(f"Text was read under a blacked-out area ({', '.join(exposed)}): nothing was written. Look at the blacked-out area of this page and export again.")
    toc, vocab, ocr_text_pdf = _correct_text(project, res, pages, hocrs, ocr_dpi, outer)
    exposed = redact.leaks(pages, hocrs)                  # corrections by hand, second readings and QR codes came in since
    if exposed:
        marker.unlink(missing_ok=True)
        raise RuntimeError(f"Text was read under a blacked-out area ({', '.join(exposed)}): nothing was written. Look at the blacked-out area of this page and export again.")
    labels = _number_pages(project, res, pages, outer, hocrs, ocr)
    figures_text.place_foldouts(pages, labels, getattr(project, "figures", {}), project.metadata().get("language"))
    _resolve_contents(project, toc, vocab, pages, hocrs, labels)
    reg_plan = _interactive_lists(project, s, res, pages, hocrs, labels, bool(page_range))
    entries = _pdf_entries(res, pages, hocrs, ocr_out, ocr_text_pdf)

    project.stood = stale.with_meta(project, getattr(project, "stood", None))
    meta = project.metadata()
    meta.setdefault("language", "de")
    meta["retouched"] = "" if project.setting("unaltered") else _retouched(res, pages)
    meta["edited"] = "" if project.setting("unaltered") else handwork.edited(pages)
    meta["unaltered"] = handwork.statement(pages, res.feats) if project.setting("unaltered") else ""
    name = project.name
    pdf_dir = FIN.folder(root)
    # bookmarks: chapter starts
    outline = []
    for i, p in enumerate(pages):
        if res.feats[p.key]["measure"]["ptype"] == "chapter" and p.key in hocrs and outside_role(p) is None:       # (the list of chapters on a back cover starts none)
            t = O.first_line(hocrs[p.key])
            if t:
                outline.append((t, i))
    labels_pdf = [l for l, _ in labels]
    heads = []
    if hocrs:                                                         # the headings of the book: bookmarks of the PDFs, contents of the reader
        try:
            from ..text import heading_edits as HE
            raw = OL.detect(pages, hocrs, labels_pdf, toc)
            OL.save(root, raw)
            heads = OL.effective(raw, HE.load(root))
        except Exception as e_:  # noqa: BLE001
            console.print(f"[yellow]Headings for the bookmarks skipped: {e_}")
    suffix = ""
    if page_range:
        a, b = max(1, int(page_range[0])), min(len(entries), int(page_range[1]))
        if a > b:
            raise ValueError(f"Page range {page_range[0]}-{page_range[1]} is outside the book (1-{len(entries)})")
        entries, labels_pdf = entries[a - 1:b], labels_pdf[a - 1:b]
        outline = [(t, i - (a - 1)) for t, i in outline if a - 1 <= i < b]
        suffix = f"_p{a}-{b}"
    want_cbz, want_proof, want_master = "cbz" in variants, "proof" in variants, "master" in variants
    wanted = set(variants) & {"alto", "protocol", "timelapse", "marks"}
    variants = [v for v in variants if v not in ("cbz", "proof", "master", "alto", "protocol", "timelapse", "marks")]
    if project.setting("unaltered"):                     # these two make the paper anew behind the letters: the photograph instead
        variants = list(dict.fromkeys("color" if v in ("compact", "clean") else v for v in variants))
    from . import documents
    bulk = bool(project.setting("bulk_documents"))
    docs = documents.ranges([bool((p.overrides or {}).get("doc_start")) for p in pages], documents.separators_of(root, pages, res.feats), force=bulk)
    if docs:                                        # letters and receipts are records: nothing is printed onto them
        s = {**s, "watermark": "off"}
    elif s["watermark"] == "standard":              # judged by the whole work, so an excerpt or a trial gets what the book gets
        def text_of(key):
            return "\n".join(" ".join(ln["words"]) for ln in hocrs[key].lines) if key in hocrs else ""
        s = {**s, "watermark": "two" if WM.is_book(project.pages(), s, project.metadata(), text_of) else "off"}
    empty: set[int] = set()
    if s.get("skip_empty_pages", True) and not docs and not bulk:      # (the sheets of documents are counted: an empty back stays)
        shown = pages[a - 1:b] if page_range else pages
        empty = EMPTY.find(shown, entries, hocrs, {n["key"] for n in NT.exportable(project)})
        if empty and do_pdf:
            console.print(f"[dim]{len(empty)} empty pages left out of the PDFs (setting skip_empty_pages)[/]")
    if do_pdf:
        outputs, keep_parts = _write_pdfs(project, s, variants, entries, labels_pdf, outline, toc, reg_plan, pages, hocrs, canvas, dpi, meta, suffix, heads, empty)
        if not page_range:                          # the proof: the files are opened again and every blacked-out area is looked at
            project.redact_check = cleared.verify(project, pages, entries, canvas, dpi, {v: outputs[v] for v in variants if v in outputs}, empty)
            if project.redact_check:
                rc = project.redact_check
                console.print(f"[yellow]Blacked out: please look at position {', '.join(sorted({str(d['pos']) for d in rc['doubt']}))}, it could not be confirmed there" if rc["doubt"] else
                              f"[dim]Blacked out: {rc['areas']} areas on {rc['pages']} pages checked in {len(rc['files'])} PDFs, black everywhere and no text below[/]")
    else:                                           # the PDFs stay; the report and the list of files still name them
        outputs, keep_parts = {v: pdf_dir / f"{name}_{v}.pdf" for v in variants if (pdf_dir / f"{name}_{v}.pdf").is_file()}, None
    if not page_range and do_pdf:
        pdfs = {v: outputs[v] for v in ("color", "gray", "bw", "compact") if v in outputs}
        names = [(pages[d[0]].overrides or {}).get("doc_name") or "" for d in docs] if bulk else None      # the names given while scanning
        info = folders = None
        if bulk:                                       # date, type, sender, number, total and VAT as far as the text says (to be looked at, not promised)
            from ..capture import bulk as BK

            def text_of(i):
                h = hocrs.get(pages[i].key)
                return "\n".join(" ".join(ln["words"]) for ln in h.lines) if h is not None else ""
            regions, extra = BK._ctx(project)
            info = [BK.fields("\n".join(text_of(i) for i in d), regions, extra) for d in docs]
            for f, d in zip(info, docs):
                BK.apply_learned(f)
                own = (pages[d[0]].overrides or {}).get("doc_type")          # what was said in the mask wins
                if own:
                    f["type"] = own
                f["check"] = BK.check_sums(f, BK.rates_of(f, regions))
            mode = str(project.setting("doc_folders") or "none")
            folders = [BK.folder_for(mode, f) for f in info] if mode != "none" else None
            BK.save_fields(project.root, [n or "" for n in names], info)
            off = [(k, f["check"]) for k, f in enumerate(info, 1) if f["check"].startswith("differs")]
            if off:
                console.print(f"[yellow]{len(off)} documents whose total does not fit net and VAT (see index.csv): " + ", ".join(str(k) for k, _ in off[:12]) + "[/]")
        for n, part in enumerate(documents.split(pdf_dir / f"{name}_documents", name, pdfs, docs, names, info, folders), 1):
            outputs[f"document{n}"] = part
    if page_range:                                  # only the PDFs: no full text, EPUB or report
        marker.unlink(missing_ok=True)
        return outputs
    run = types.SimpleNamespace(project=project, s=s, pages=pages, entries=entries, hocrs=hocrs, labels=labels, ocr_out=ocr_out, toc=toc,
                                reg_plan=reg_plan, outline=outline, meta=meta, root=root, pdf_dir=pdf_dir, name=name, canvas=canvas, res=res,
                                vitrine=vitrine, iiif_base=iiif_base, do_pdf=do_pdf, do_text=do_text, flipbook=flipbook, page_range=page_range,
                                t0=t0, left_out=left_out, groups=groups, marker=marker, empty=empty)
    _optional_outputs(run, outputs, want_master, wanted, want_cbz, want_proof, keep_parts)
    return _finish(run, outputs)


def _flipbook(root: Path, pages, renders) -> dict:
    """Debug aids: an average of all page thumbnails (shows drift) and, with ffmpeg, a flip-through video."""
    dbg = root / "debug"
    thumbs = [renders[p.key]["thumb"] for p in pages if "thumb" in renders[p.key]]
    if not thumbs:
        return {}
    imgs = [cv2.imread(t, cv2.IMREAD_GRAYSCALE) for t in thumbs]
    imgs = [i for i in imgs if i is not None]
    w, h = Counter((i.shape[1], i.shape[0]) for i in imgs).most_common(1)[0][0]      # covers and maps have other sizes
    imgs = [i for i in imgs if i.shape == (h, w)]
    acc = np.mean(np.stack(imgs[: 400]).astype(np.float32), axis=0)
    ov = dbg / "overlay.jpg"
    cv2.imwrite(str(ov), acc.astype(np.uint8))
    out = {"overlay": ov}
    if shutil.which("ffmpeg"):
        lst = dbg / "flipbook.txt"
        lst.write_text("".join(f"file '{t}'\nduration 0.2\n" for t in thumbs))
        mp4 = dbg / "flipbook.mp4"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                        "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p", "-r", "5", str(mp4)], check=True)
        out["flipbook"] = mp4
    return out


def _geometry_lines(pages: list, res) -> list[str]:
    """How straight the lines came out."""
    md: list[str] = []
    try:
        rms = [float(res.feats[p.key]["measure"]["rms"]) for p in pages
               if res.feats[p.key].get("ok") and res.feats[p.key]["measure"].get("rms") is not None]
        if rms:
            md.append(f"- Geometry: lines straight to a median of {np.median(rms):.2f} px (95 % of the pages within {np.percentile(rms, 95):.2f} px; "
                      f"{sum(1 for r in rms if r > 2.8)} above 2.8 px)")
    except Exception as e:  # noqa: BLE001
        console.print(f"[yellow]Geometry figures skipped: {e}")
    return md


def _hand_lines(pages: list) -> list[str]:
    """Pages where something was set into the picture or recoloured in the editor: said in the report, the words with what they replaced."""
    out: list[str] = []
    typed = [(i, p.overrides["retype"]) for i, p in enumerate(pages, 1) if (p.overrides or {}).get("retype")]
    if typed:
        out.append(f"- Words set into the picture by hand on {len(typed)} pages ({', '.join(str(i) for i, _ in typed[:12])}{' ...' if len(typed) > 12 else ''}): "
                   + "; ".join(f"p. {i} \"{z.get('was', '')}\" -> \"{z.get('text', '')}\"" for i, zs in typed[:6] for z in zs[:2])
                   + " - set in the look of the book; the raw pictures are untouched")
    tinted = [i for i, p in enumerate(pages, 1) if (p.overrides or {}).get("recolor")]
    if tinted:
        out.append(f"- Recoloured by hand on {len(tinted)} pages ({', '.join(str(i) for i in tinted[:12])}{' ...' if len(tinted) > 12 else ''})")
    return out


PRINT_WORTH = 0.01      # share of a page that must be print before "print may have been covered" is said about it


def _retouch_lines(project: Project, pages: list, res) -> list[str]:
    """Where areas were filled in by imitating the paper."""
    md: list[str] = []
    try:
        occ = [(float(res.feats[p.key]["light"].get("occluded") or 0), i) for i, p in enumerate(pages, 1) if res.feats[p.key].get("ok")]
        touched = [(o, i) for o, i in occ if o > 0.01]          # under 1 % is edge residue on nearly every page: not worth a line
        if touched:
            md.append(f"- Retouching: on {len(touched)} of {len(occ)} pages areas were filled in (objects such as clamps, fingers or weights, or residue at the edge) by imitating the paper; "
                      f"most on page {max(touched)[1]} ({max(touched)[0] * 100:.1f} % of the picture). Everything else is the camera picture, straightened and evened out; "
                      "the raw pictures are untouched" + (" (paper texture off: plain paper)" if not project.settings().get("paper_texture", True) else ""))
            # a hand or clamp on the empty margin is the usual case and loses nothing: only a page where print went with the fill, or where
            # a large area inside the type area was imitated, is named (and the number of the others is said once)
            def risk(i):
                lt = res.feats[pages[i - 1].key]["light"]
                # a page with next to no print (an empty left page with a thumb) has nothing to cover: figures of old runs lack the share
                if float(lt.get("print_share", 1.0)) < PRINT_WORTH:
                    return 0.0, 0.0
                return float(lt.get("print_lost") or 0), float(lt.get("occluded_core") or 0)
            big = sorted(((max(pl * 10, oc), i) for o, i in touched if o > 0.05 for pl, oc in [risk(i)] if (pl > 0.004 or oc > 0.05) and res.feats[pages[i - 1].key]["measure"].get("ptype") != "blank"), reverse=True)
            wide = sum(1 for o, i in touched if o > 0.05)
            if wide:
                md.append(f"- Large fills ({wide} pages over 5 %): mostly hands, clamps and the mat on the empty margin"
                          + (f"; on {len(big)} of them print may have been covered:" if big else ", with no print lost"))
            if big:
                md[-1] += " " + ", ".join(f"{i}" for _, i in big[:12]) + (" ..." if len(big) > 12 else "") + " - look at them against the raw picture"
        else:
            md.append("- Retouching: no objects had to be taken out; the pages are the camera pictures, straightened and evened out")
    except Exception as e:  # noqa: BLE001
        console.print(f"[yellow]Retouching figures skipped: {e}")
    return md


def _list_lines(project: Project) -> list[str]:
    """The registers and lists that became links."""
    md: list[str] = []
    try:
        rp = getattr(project, "reg_plan", None)
        if rp is not None and rp.sections:
            from ..text import register as RG
            md.append(f"- Lists made interactive: {RG.summary(rp)}")
        toc_ = getattr(project, "toc", None)
        if toc_ is not None and toc_.entries:
            for a_, b_ in T.gaps(toc_.entries)[:3]:
                md.append(f"- The table of contents jumps from \"{a_}\" to \"{b_}\": a contents page may be missing from the scan")
    except Exception:  # noqa: BLE001
        swallowed("export._report")
    return md


def _pdfa_lines(outputs: dict) -> list[str]:
    """Whether the PDFs are fit for an archive."""
    md: list[str] = []
    try:
        from . import pdfa as PA
        for k_, f_ in outputs.items():
            if k_ in ("color", "gray", "bw", "compact") and Path(f_).is_file():
                seen = PA.check(Path(f_))                       # once: the validator takes seconds
                md.append(f"- PDF/A ({k_}): {PA.summary(seen)}" + ("" if seen["ok"] else "; `jbs pdfa <project> --convert` writes archive copies"))
                break                                           # the PDFs share their construction: one line is enough
    except Exception as e:  # noqa: BLE001
        console.print(f"[yellow]PDF/A check skipped: {e}")
    return md


def _ocr_lines(pages: list, res, hocrs: dict, root: Path | None = None) -> tuple[list[str], list]:
    """How sure the text recognition was; also returns (confidence, page) of the text pages. Words inside a picture (the labels of a
    diagram) do not count: they say nothing about how the text was read."""
    md: list[str] = []
    from . import figures_out as FO
    boxes = FO.boxes_by_page(root) if root is not None else {}
    confs = [(O.mean_conf(hocrs[p.key], boxes.get(p.key)), i) for i, p in enumerate(pages, 1)
             if p.key in hocrs and res.feats[p.key]["measure"]["ptype"] in ("text", "chapter", "mixed")]
    confs = [(c, i) for c, i in confs if c > 0]                   # a page without a single word read (a back cover) says nothing
    if confs:
        low = sorted(confs)[:5]
        md.append(f"- Text recognition: mean confidence **{sum(c for c, _ in confs) / len(confs) * 100:.0f} %**; lowest pages: "
                  + ", ".join(f"{i} ({c * 100:.0f} %)" for c, i in low))
        md.append(f"- Pages read below 80 %: {sum(1 for c, _ in confs if c < 0.8)} of {len(confs)}")
    return md, confs


def _evenness_lines(project: Project) -> tuple[list[str], dict | None]:
    """Whether the book looks alike from the first page to the last."""
    from . import verify as V
    md: list[str] = []
    ev = None
    try:
        rows = [json.loads(r[0] or "{}").get("report") for r in project.db.execute("SELECT info FROM captures WHERE status='ok'")]
        ev = V.evenness(rows)
        if ev:
            md.append(f"- Evenness: paper brightness {ev['brightness']} (spread {ev['brightness_spread']}), colour cast spread {ev['cast_spread']}, "
                      f"sharpness spread {ev['sharpness_spread_pct']} %, {ev['outliers']} of {ev['n']} captures differ clearly in brightness")
    except Exception as e:  # noqa: BLE001
        console.print(f"[yellow]Evenness skipped: {e}")
        ev = None
    level = str(project.setting("paper_clean") or "light")
    if project.setting("keep_original"):
        level = "off"
    md.append(f"- Paper clean-up: {level}" + ("" if level == "off" else " (stains, tint, shading and light halos around the print evened out; the grain of the paper and the print are kept; the raw pictures are untouched)"))
    return md, ev


def _report(project: Project, pages, res, labels, hocrs, outputs, dur) -> Path:
    """Write the Markdown quality report.

    Collects overview, geometry, retouching, PDF/A, OCR confidence, evenness, health card and files. Each optional
    section is guarded on its own, so one failing statistic never costs the report.
    """
    from . import verify as V
    lay = res.layout
    types = {}
    for p in pages:
        t = res.feats[p.key]["measure"]["ptype"]
        types[t] = types.get(t, 0) + 1
    issues = V.collect(project, res, hocrs, labels)
    project.last_issues = issues
    n_err = sum(i.severity == "error" for i in issues)
    n_warn = sum(i.severity == "warn" for i in issues)
    md = [f"# Quality report - {project.get_meta('title', project.name)}", "",
          f"Created: {datetime.now():%Y-%m-%d %H:%M} · duration: {dur / 60:.1f} min", "",
          "## Overview", "",
          f"- Pages: **{len(pages)}** · page size: {lay['canvas'][0]}x{lay['canvas'][1]} px at {res.dpi:.0f} dpi "
          f"({lay['canvas'][0] / res.dpi * 25.4:.0f}x{lay['canvas'][1] / res.dpi * 25.4:.0f} mm)",
          "- Page types: " + ", ".join(f"{k}: {v}" for k, v in sorted(types.items())),
          f"- Text-box offset (jitter): median {lay.get('jitter_median_mm') or 0:.2f} mm, 95 % {lay.get('jitter_p95_mm') or 0:.2f} mm",
          f"- Check: **{n_err} errors, {n_warn} warnings**"]
    if getattr(project, "empty_pages", None):
        md.append(f"- Empty pages left out of the PDFs: {len(project.empty_pages)} (position {', '.join(map(str, project.empty_pages))} of the book, counted with them; the setting `skip_empty_pages` keeps them)")
    md += V.rescan_lines(issues, pages, labels)
    for line in getattr(project, "duplicates_set_aside", []):
        md.append(f"- Duplicate shot left out: {line}")
    md += _geometry_lines(pages, res)
    md += _retouch_lines(project, pages, res)
    md += handwork.report_lines(project, pages, res.feats)
    if not project.setting("unaltered"):
        md += _hand_lines(pages)
    try:
        from ..text import register as _RG
        if _RG.unverified_language(project.get_meta("language") or ""):
            md.append(f"- Headings: the words that start an index, bibliography or list of figures were not checked against real books of this language ({project.get_meta('language')}) yet; check these sections")
    except Exception:  # noqa: BLE001
        pass
    from ..capture import survey as _SV
    from ..core import autofix as _AF
    md += _SV.lines(project.root)
    md += _AF.lines(project.root)
    from ..capture import bulk as _BK
    md += _BK.report_lines(project.root)
    try:
        from ..core import fatigue as FT
        for h in FT.slackened(project.root / "events.jsonl"):
            md.append(f"- Scanning: in session {h['session']} the quality slackened after capture {h['capture']} (capture score {h['drop']} points below the best stretch); "
                      "pages scanned from there on are worth a look, and a pause may have helped")
    except Exception:  # noqa: BLE001
        swallowed("export._report")
    try:
        from ..core import scanreport as _SR
        md += _SR.lines(project.root)
    except Exception:  # noqa: BLE001
        swallowed("export._report")
    md += _list_lines(project)
    md += _pdfa_lines(outputs)
    lines, confs = _ocr_lines(pages, res, hocrs, project.root)
    md += lines
    lines, ev = _evenness_lines(project)
    md += lines
    try:
        from . import health
        conf = sum(c for c, _ in confs) / len(confs) if confs else None
        cf = project.root / "cache" / "ocr_conf.json"
        before = json.loads(cf.read_text()).get("mean") if cf.exists() else None
        cf.write_text(json.dumps({"mean": conf, "before": before}))
        if conf is not None and before is not None and abs(conf - before) >= 0.002:
            md.insert(md.index("## Overview") + 5 if "## Overview" in md else len(md),
                      f"- Text recognition run again: mean confidence {before * 100:.1f} % before, {conf * 100:.1f} % now")
        md += health.markdown(health.rate([{"code": i.code, "params": i.params} for i in issues], ev, conf, len(pages), goal.length(project)))
    except Exception as e:  # noqa: BLE001
        console.print(f"[yellow]Health card skipped: {e}")
    md += ["", "## Files", ""]
    for k, v in outputs.items():
        md.append(f"- {k}: `{v}`")
    made, home = {Path(v).name for v in outputs.values()}, FIN.folder(project.root)      # only one group was renewed: the other files are there as well
    kept = sorted(f.name for f in home.iterdir() if f.is_file() and f.name.startswith((f"{project.name}.", f"{project.name}_")) and f.name not in made
                  and not f.name.endswith(("_report.md", "_summary.md", ".part"))) if home.is_dir() else []
    if kept:
        md += ["", "Unchanged since an earlier export:", ""] + [f"- `{n}`" for n in kept]
    isbns = getattr(project, "isbn_candidates", [])
    if isbns and not project.get_meta("isbn"):
        md.insert(md.index("## Files") - 1, f"- ISBN found in the text (not yet in the metadata): {', '.join(isbns)}  ->  `jbs meta {project.name} --isbn {isbns[0]}`")
    try:
        from . import cite
        md += cite.methods(project, res, pages, project.settings().get("ocr_langs") if hocrs else None, read=bool(hocrs))
    except Exception as e:  # noqa: BLE001
        console.print(f"[yellow]Methods text skipped: {e}")
    chapters = [(i, O.first_line(hocrs[p.key])) for i, p in enumerate(pages, 1)
                if res.feats[p.key]["measure"]["ptype"] == "chapter" and p.key in hocrs and O.first_line(hocrs[p.key])]
    try:
        from . import figures_out as FO, precision
        chapters = precision.chapters_of(project.root) or chapters          # the headings of the outline, also for the findings by chapter
        pr = precision.measure(pages, res.feats, lay, res.dpi, hocrs, issues, chapters, FO.boxes_by_page(project.root))
        precision.save(project.root, pr)
        extra = precision.as_issues(pr, pages, project.root, V.describe, V.Issue)
        if extra:
            from dataclasses import asdict
            issues.extend(extra)
            issues.sort(key=lambda i: (V.SEV_ORDER[i.severity], i.pos))
            (project.root / "cache" / "issues.json").write_text(json.dumps([asdict(i) for i in issues], indent=1, ensure_ascii=False))
        md += precision.markdown(pr)
    except Exception as e:  # noqa: BLE001
        console.print(f"[yellow]Equal-precision look skipped: {e}")
    md += ["", "## Findings (with reference to the scan and an option to repeat)", ""]
    md += V.issues_markdown(issues, project.name, chapters)
    path = FIN.folder(project.root) / f"{project.name}_report.md"
    try:                                                              # how the scanning itself went, kept beside the quality report
        from ..core import scanreport as _SR2
        sr = _SR2.markdown(project.root, project.get_meta("title", project.name))
        (FIN.folder(project.root) / f"{project.name}_scan_report.md").write_text(sr, encoding="utf-8")
    except Exception:  # noqa: BLE001
        swallowed("export._report")
    path.write_text("\n".join(md) + "\n")
    return path
