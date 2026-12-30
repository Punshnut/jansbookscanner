"""Library features across projects: full-text search and EPUB export from the OCR full text."""
from __future__ import annotations

import html
import json
import re
import time
import uuid
import zipfile
from pathlib import Path

from ..core import places
from ..core import finished as FIN
from ..core import persons as PE
from ..core.config import SCANS_ROOT
from . import stamp as STAMP

PAGE_MARK = re.compile(r"^<!-- (?:Page|Seite) (.*?) -->$")


def _pages_of_markdown(md: str) -> list[tuple[str, str]]:
    """Split the full-text markdown into (printed page label, text) pairs."""
    pages, label, buf = [], None, []
    for line in md.splitlines():
        m = PAGE_MARK.match(line.strip())
        if m:
            if label is not None:
                pages.append((label, "\n".join(buf).strip()))
            label, buf = m.group(1), []
        elif label is not None and not line.startswith("<!--"):
            buf.append(line)
    if label is not None:
        pages.append((label, "\n".join(buf).strip()))
    return pages


def _fulltexts(root: Path):
    """(book, full text) of every book in this folder, wherever its finished files lie."""
    for d in (root.iterdir() if root.is_dir() else ()):
        if d.is_dir() and not d.name.startswith("."):
            for f in FIN.folder(d).glob("*_fulltext.md"):
                yield d.name, f


def search(query: str, base: Path | None = None, limit: int = 200, context: int = 70) -> list[dict]:
    """Case-insensitive search over the full text of the exports and over the notes of all projects. Returns hits with a snippet."""
    q = query.strip()
    if len(q) < 2:
        raise ValueError("query too short (minimum 2 characters)")
    roots = [base.expanduser()] if base else places.roots()
    rx = re.compile(re.escape(q), re.IGNORECASE)
    hits: list[dict] = [h for root in roots for h in _note_hits(root, rx, limit)][:limit]
    if len(hits) >= limit:
        return hits
    names = {f: name for root in roots for name, f in _fulltexts(root)}
    for proj in sorted(names):
        name = names[proj]
        for number, (label, text) in enumerate(_pages_of_markdown(proj.read_text(errors="replace"))):
            for m in rx.finditer(text):
                a, b = max(0, m.start() - context), min(len(text), m.end() + context)
                hits.append({"project": name, "page": label, "index": number, "snippet": text[a:b].replace("\n", " ")})
                if len(hits) >= limit:
                    return hits
    return hits


def one_per_book(hits: list[dict], group_of=None) -> list[dict]:
    """Several scans of one book give the same hit again and again: keep one hit per book and page label and name the other scans in "also"."""
    if group_of is None:
        from ..core import places, scans
        cache: dict[str, str] = {}

        def group_of(name: str) -> str:
            if name not in cache:
                path = places.find(name)
                cache[name] = scans._group_of_path(path) if path else name
            return cache[name]
    seen: dict[tuple, dict] = {}
    out = []
    for h in hits:
        if h.get("page") == "note":
            out.append(h)
            continue
        key = (group_of(h["project"]), h["page"], h["snippet"][:60].lower())
        if key in seen and seen[key]["project"] != h["project"]:
            seen[key].setdefault("also", []).append(h["project"])
            continue
        seen.setdefault(key, h)
        out.append(h)
    return out


def cite_hits(hits: list[dict], base: Path | None = None) -> list[dict]:
    """Add to every full-text hit the position of its page in the export and a ready citation of the book."""
    from . import cite
    from ..core.project import Project
    root, metas = (base or SCANS_ROOT).expanduser(), {}
    where = (lambda n: root / n) if base else (lambda n: places.find(n) or root / n)
    for h in hits:
        if h["page"] == "note":
            continue
        if h["project"] not in metas:
            p = Project(where(h["project"]))
            try:
                metas[h["project"]] = p.metadata()
            finally:
                p.db.close()
        m = metas[h["project"]]
        h["cite"] = cite.citation(m, None if h["page"] == "?" else h["page"]) if m.get("title") else ""
    return hits


def hit_picture(root: Path, key: str, query: str) -> bytes | None:
    """The lines around the first place of `query` on the page `key`, cut from the picture the text was read from."""
    import cv2
    from ..text.ocr import parse_hocr
    hocr = root / "cache" / "ocr" / f"{key}.hocr"
    img = cv2.imread(str(root / "cache" / "processed" / f"{key}_flat.jpg"))       # what the text was read from, at its own size
    if img is None or not hocr.exists():
        return None
    read = parse_hocr(hocr)
    scale = img.shape[1] / read.page[2]
    lines = [ln for ln in read.lines if ln["words"]]
    q = query.strip().lower()
    for needle in (q, q.split(" ")[0]):
        for ln in lines:
            if needle and needle in " ".join(ln["words"]).lower():
                x0, y0, x1, y1 = (int(round(v * scale)) for v in ln["bbox"])
                h = max(1, y1 - y0)
                crop = img[max(0, y0 - 2 * h):y1 + 2 * h, max(0, x0 - h):x1 + h].copy()
                cv2.rectangle(crop, (min(h, x0), y0 - max(0, y0 - 2 * h)), (min(h, x0) + x1 - x0, y1 - max(0, y0 - 2 * h)), (40, 150, 230), 2)
                ok, jpg = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 85])
                return jpg.tobytes() if ok else None
    return None


def _note_hits(root: Path, rx: re.Pattern, limit: int) -> list[dict]:
    """Hits in notes.json of every project; the page is named by its position in the book."""
    hits: list[dict] = []
    for f in sorted(root.glob("*/notes.json")):
        try:
            found = [n for n in json.loads(f.read_text(encoding="utf-8")) if rx.search(f"{n.get('quote', '')} {n.get('text', '')}")]
        except (OSError, ValueError, AttributeError):
            continue
        for n in found:
            snippet = " - ".join(x for x in (n.get("quote"), n.get("text")) if x).replace("\n", " ")
            hits.append({"project": f.parent.name, "page": "note", "snippet": snippet[:200]})
            if len(hits) >= limit:
                return hits
    return hits


def nested(text: str) -> str:
    """Marks that overlap put one inside the other: stars that were read as text (addresses hidden as "*:*:9E") can open a bold run within an italic one
    and close it outside, and a reader of electronic books refuses the whole chapter then."""
    out, at, opened = [], 0, []
    for m in re.finditer(r"<(/?)(b|i|a)\b[^>]*>", text):
        out.append(text[at:m.start()])
        at = m.end()
        if not m.group(1):
            opened.append((m.group(2), m.group(0)))
            out.append(m.group(0))
            continue
        k = next((k for k in range(len(opened) - 1, -1, -1) if opened[k][0] == m.group(2)), None)
        if k is None:
            continue                                           # closes nothing
        above = opened[k + 1:]
        out += [f"</{t}>" for t, _ in reversed(above)] + [m.group(0)] + [tag for _, tag in above]
        opened[k:] = above
    return "".join([*out, text[at:], *(f"</{t}>" for t, _ in reversed(opened))])


def _page_html(n: int, label: str, text: str, blocks: dict, cite_rx: list) -> list[str]:
    """XHTML of page `n` of the full text: the page break anchor and its paragraphs."""
    out = [f'<span epub:type="pagebreak" role="doc-pagebreak" id="p{n}" title="{html.escape(label)}" aria-label="{html.escape(label)}"></span>']
    if n in blocks:                                            # a register or bibliography page: page numbers and entries as links
        return out + list(blocks[n])
    for para in (t.strip() for t in text.split("\n\n")):
        if para:
            if para.startswith("|") and "\n|" in para:                  # a table
                rows = [[html.escape(c.strip().replace("\\|", "|")) for c in re.split(r"(?<!\\)\|", line.strip()[1:-1])] for line in para.splitlines()]
                head, body = rows[0], rows[2:]
                out.append("<table><thead><tr>" + "".join(f"<th>{c}</th>" for c in head) + "</tr></thead><tbody>"
                           + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in body) + "</tbody></table>")
                continue
            hm = re.match(r'(?:<a id="([\w-]+)"></a>\n)?(#{2,6}) (.+)$', para, re.S)
            if hm:                                                     # a heading of the book
                out.append(f'<h{len(hm.group(2))}{f" id=\"{hm.group(1)}\"" if hm.group(1) else ""}>{html.escape(hm.group(3).strip())}</h{len(hm.group(2))}>')
                continue
            esc = html.escape(para)
            for rx, anchor in cite_rx:                         # a short reference such as "Meier 2011" leads to its entry
                esc = rx.sub(lambda m, a=anchor: f'<a href="text.xhtml#{a}">{m.group(0)}</a>', esc)
            esc = re.sub(r"&lt;((?:https?://|mailto:|tel:)[^\s&]+(?:&amp;[^\s&]+)*)&gt;", lambda m: f'<a href="{m.group(1)}">{m.group(1)}</a>', esc)    # an address in <...> (a QR code)
            esc = esc.replace("  \n", "<br/>")                     # line under line (lists, contents, figure blocks)
            if para.startswith("&gt; ") or esc.startswith("&gt; "):   # a picture's place in the text
                esc = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", esc).replace("<br/>&gt; ", "<br/>")[5:]
                out.append(f'<aside class="figure"><p>{nested(esc)}</p></aside>')
                continue
            esc = re.sub(r"\*\*\*(\S|\S.*?\S)\*\*\*", r"<b><i>\1</i></b>", esc)           # the italic and bold runs of the full text
            esc = re.sub(r"\*\*(\S|\S.*?\S)\*\*", r"<b>\1</b>", esc)
            esc = re.sub(r"(?<![\w*])\*(\S|\S.*?\S)\*(?![\w*])", r"<i>\1</i>", esc)
            out.append(f"<p>{nested(esc)}</p>")
    return out


def _relink(body: str, here: str, where: dict[str, str]) -> str:
    """Point internal links at the file that holds their anchor once the text is split into several files."""
    def fix(m: re.Match) -> str:
        target = where.get(m.group(2), here)
        written = m.group(1) or here                           # a bare "#id" means the file it stands in
        return m.group(0) if target == written else f'href="{target}#{m.group(2)}"'
    return re.sub(r'href="([\w.]*)#([\w-]+)"', fix, body)


ACCESSIBILITY = (("accessMode", "textual"), ("accessModeSufficient", "textual"), ("accessibilityFeature", "pageBreakMarkers"), ("accessibilityFeature", "pageNavigation"),
                 ("accessibilityFeature", "tableOfContents"), ("accessibilityFeature", "readingOrder"), ("accessibilityHazard", "none"),
                 ("accessibilitySummary", "Text from optical character recognition, not proofread. Page numbers follow the printed edition."))


def _opf_details(meta: dict) -> str:
    """People with their role, publisher, date, series and subjects for the package file of an EPUB."""
    out, n = [], 0
    for role, code in PE.ROLES.items():
        for name in PE.of(meta, role):
            n += 1
            p, tag = PE.parts(name), "creator" if role == "author" else "contributor"
            out.append(f'<dc:{tag} id="p{n}">{html.escape(name)}</dc:{tag}><meta refines="#p{n}" property="role" scheme="marc:relators">{code}</meta>'
                       f'<meta refines="#p{n}" property="file-as">{html.escape(", ".join(x for x in (p["family"], p["given"]) if x))}</meta>')
    if meta.get("publisher"):
        out.append(f'<dc:publisher>{html.escape(meta["publisher"])}</dc:publisher>')
    if re.fullmatch(r"\d{4}(-\d\d-\d\d)?", str(meta.get("year") or meta.get("date") or "")):
        out.append(f'<dc:date>{meta.get("year") or meta.get("date")}</dc:date>')
    if meta.get("subtitle"):
        out.append(f'<dc:description>{html.escape(meta["subtitle"])}</dc:description>')
    out += [f"<dc:subject>{html.escape(w.strip())}</dc:subject>" for w in (meta.get("keywords") or "").split(",") if w.strip()]
    if meta.get("rights"):
        out.append(f'<dc:rights>{html.escape(meta["rights"])}</dc:rights>')
    if meta.get("series"):
        out.append(f'<meta property="belongs-to-collection" id="series">{html.escape(meta["series"])}</meta><meta refines="#series" property="collection-type">series</meta>'
                   + (f'<meta refines="#series" property="group-position">{html.escape(meta["volume"])}</meta>' if re.fullmatch(r"\d+(\.\d+)*", meta.get("volume") or "") else ""))
    return "".join(out)


def export_epub(fulltext_md: Path, out: Path, meta: dict, blocks: dict | None = None, cites: list | None = None, nav_items: list | None = None,
                chapters: list | None = None, cover: Path | None = None, rtl: bool = False, book_id: str = "") -> Path:
    """Write a simple reflowable EPUB 3 from the full-text markdown, with the printed page numbers as page-list.

    Each chapter (title, page number in the text) starts a file of its own, what precedes the first one is text.xhtml.
    `cover` is a JPEG for the cover page, `rtl` sets the reading direction to right-to-left. `nav_items` are further
    entries of the table of contents, such as the index or the bibliography. `book_id`: the same text for the same book gives
    the same identifier at every export, so that a reader takes a new edition for the book it knows (place, bookmarks).

    Dependency-free EPUB 3 writer: the XHTML, navigation and package files are built by hand and zipped.
    """
    title = meta.get("title") or fulltext_md.stem
    lang = (meta.get("language") or "de")[:2]
    pages = _pages_of_markdown(fulltext_md.read_text(errors="replace"))
    cite_rx = [(re.compile(r"(" + re.escape(sn) + r")([^<>]{0,22}?)(" + re.escape(yr) + r"[a-z]?\)?)"), anchor) for sn, yr, anchor in (cites or [])]

    heads = {n: t for t, n in (chapters or []) if 1 < n <= len(pages)}      # page 1 is in the first file anyway
    files: list[tuple[str, str, list[str]]] = [("text.xhtml", title, [])]
    where: dict[str, str] = {}                                   # anchor id -> file
    for n, (label, text) in enumerate(pages, 1):
        if n in heads:
            files.append((f"chap{len(files):03d}.xhtml", heads[n], []))
        name, _, body = files[-1]
        part = _page_html(n, label, text, blocks or {}, cite_rx)
        body.extend(part)
        for anchor in re.findall(r' id="([\w-]+)"', "".join(part)):
            where[anchor] = name

    ns = 'xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"'
    direction = ' dir="rtl"' if rtl else ""

    def document(head: str, body: str) -> str:
        return (f'<?xml version="1.0" encoding="utf-8"?>\n<html {ns} lang="{lang}"{direction}>'
                f'<head><title>{html.escape(head)}</title></head><body>{body}</body></html>')

    def link(n: int, caption: str) -> str:
        return f'<li><a href="{where.get(f"p{n}", "text.xhtml")}#p{n}">{html.escape(caption)}</a></li>'

    contents = [(t, n) for t, n in (chapters or []) if 1 <= n <= len(pages)] + [(t, n) for t, n in nav_items or [] if t not in {c for c, _ in chapters or []}]
    contents = sorted(dict.fromkeys((t, n) for t, n in contents), key=lambda c: c[1])         # in the order of the book, each place once
    nav = document("Navigation", f'<nav epub:type="toc"><ol><li><a href="text.xhtml">{html.escape(title)}</a></li>'
                   + "".join(link(n, t) for t, n in contents) + '</ol></nav>'
                   + f'<nav epub:type="page-list" hidden="hidden"><ol>{"".join(link(n, label) for n, (label, _) in enumerate(pages, 1))}</ol></nav>')

    items = ['<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>']
    spine = []
    has_cover = cover is not None and Path(cover).is_file()
    if has_cover:
        items += ['<item id="cover-image" href="cover.jpg" media-type="image/jpeg" properties="cover-image"/>',
                  '<item id="cover" href="cover.xhtml" media-type="application/xhtml+xml"/>']
        spine.append('<itemref idref="cover"/>')
    for k, (name, _, _) in enumerate(files):
        items.append(f'<item id="text{k}" href="{name}" media-type="application/xhtml+xml"/>')
        spine.append(f'<itemref idref="text{k}"/>')
    uid = f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_OID, 'jbs:' + book_id) if book_id else uuid.uuid4()}"
    opf = (f'<?xml version="1.0" encoding="utf-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">'
           f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="id">{uid}</dc:identifier>'
           f'<dc:title>{html.escape(title)}</dc:title><dc:language>{lang}</dc:language>'
           + _opf_details(meta)
           + ('<meta name="cover" content="cover-image"/>' if has_cover else "")         # for readers that predate EPUB 3
           # the printed edition the page numbers come from, and what a reading system may rely on (EPUB Accessibility 1.1)
           + f'<dc:source id="src">{html.escape("urn:isbn:" + meta["isbn"] if meta.get("isbn") else title + " (print edition)")}</dc:source>'
           + '<meta property="source-of" refines="#src">pagination</meta>'
           + "".join(f'<meta property="schema:{k}">{v}</meta>' for k, v in ACCESSIBILITY)
           + f'<meta property="schema:producer">{html.escape(STAMP.line())}</meta>'
           + f'<meta property="dcterms:modified">{time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}</meta></metadata>'
           + f'<manifest>{"".join(items)}</manifest>'
           + ('<spine page-progression-direction="rtl">' if rtl else "<spine>") + "".join(spine) + "</spine></package>")
    container = ('<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                 '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)   # must be first and uncompressed
        z.writestr("META-INF/container.xml", container, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/content.opf", opf, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/nav.xhtml", nav, compress_type=zipfile.ZIP_DEFLATED)
        if has_cover:
            z.write(cover, "OEBPS/cover.jpg", compress_type=zipfile.ZIP_STORED)
            z.writestr("OEBPS/cover.xhtml", document(title, f'<img src="cover.jpg" alt="{html.escape(title)}" style="max-width:100%;max-height:100%"/>'),
                       compress_type=zipfile.ZIP_DEFLATED)
        for k, (name, head, body) in enumerate(files):
            heading = f"<h1>{html.escape(title)}</h1>\n" if k == 0 else ""
            z.writestr(f"OEBPS/{name}", document(head, heading + _relink("\n".join(body), name, where)), compress_type=zipfile.ZIP_DEFLATED)
    return out


ISBN_RX = re.compile(r"(?<![\d-])(?:ISBN(?:-1[03])?:?\s*)?((?:97[89][- ]?)?\d{1,5}[- ]?\d{1,7}[- ]?\d{1,7}[- ]?[\dXx])(?![\d-])")


def _isbn_ok(digits: str) -> bool:
    """Checksum test for ISBN-10 / ISBN-13."""
    if len(digits) == 13 and digits.isdigit():
        return sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(digits)) % 10 == 0
    if len(digits) == 10 and digits[:9].isdigit() and (digits[9].isdigit() or digits[9] in "Xx"):
        total = sum((10 - i) * int(d) for i, d in enumerate(digits[:9])) + (10 if digits[9] in "Xx" else int(digits[9]))
        return total % 11 == 0
    return False


def find_isbns(text: str) -> list[str]:
    """ISBN candidates (valid checksum only) found in OCR text, in order of appearance, without duplicates."""
    found: list[str] = []
    for m in ISBN_RX.finditer(text):
        digits = re.sub(r"[- ]", "", m.group(1))
        marked = "ISBN" in m.group(0).upper() or bool(re.search(r"[- ]", m.group(1)))        # a bare run of digits is rarely an ISBN (2147483648 passes the sum by chance)
        plausible = len(set(digits)) > 3 and (digits[:3] in ("978", "979") if len(digits) == 13 else marked)
        if plausible and _isbn_ok(digits) and digits not in found:
            found.append(digits)
    return found
