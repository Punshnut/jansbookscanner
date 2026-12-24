"""Many documents in one project: letters, receipts, files. Scanning goes on without a break; "finish document" closes the one in hand,
a window asks for its name (a suggestion is made from what was scanned), and the next capture is the first page of the next document.

A document is the run of pages from one first page (marked `doc_start`) to the next. Its name is kept on its first page (`doc_name`).
"""
from __future__ import annotations

import json
import re
import tempfile
from datetime import date
from pathlib import Path

from . import docfields as DF

DEFAULT_TEMPLATE = "{date} {type} {sender}"
TOKENS = ("date", "type", "sender", "subject", "number", "total", "index")


def documents(project, full: bool = False) -> list[dict]:
    """[{index (from 1), name, first (position of the first page), pages (count), key (of the first page), id}] in book order. A separator sheet
    belongs to no document: it ends the one before and the next page begins the next. `full` adds the keys and positions of every page."""
    docs: list[dict] = []
    fresh = True
    for i, pg in enumerate(project.pages(), 1):
        ov = pg.overrides or {}
        if ov.get("separator"):
            fresh = True
            continue
        if fresh or ov.get("doc_start"):
            docs.append({"index": len(docs) + 1, "name": ov.get("doc_name") or "", "first": i, "pages": 0, "key": pg.key, "id": pg.id, "page_ids": [], "keys": [], "positions": []})
            fresh = False
        d = docs[-1]
        d["pages"] += 1
        d["page_ids"].append(pg.id)
        d["keys"].append(pg.key)
        d["positions"].append(i)
    if not full:
        for d in docs:
            for k in ("page_ids", "keys", "positions"):
                d.pop(k)
    return docs


def _page(project, page_id: int):
    return next(p for p in project.pages() if p.id == page_id)


def _mark(project, page_id: int, start: bool | None = None, name: str | None = None) -> None:
    pg = _page(project, page_id)
    ov = dict(pg.overrides or {})
    if start is not None:
        if start:
            ov["doc_start"] = True
        else:
            ov.pop("doc_start", None)
    if name is not None:
        if name:
            ov["doc_name"] = name
        else:
            ov.pop("doc_name", None)
    project.update_page(pg.id, overrides=ov)


def merge_previous(project, index: int) -> None:
    """The document and the one before it become one (the name of the later one goes)."""
    docs = documents(project, full=True)
    if not 2 <= index <= len(docs):
        raise ValueError("There is no earlier document to join")
    _mark(project, docs[index - 1]["page_ids"][0], start=False, name="")


def split_at(project, position: int) -> None:
    """A new document begins at this page."""
    pages = project.pages()
    if not 2 <= position <= len(pages):
        raise ValueError("A document cannot begin at the first page of the book again")
    pg = pages[position - 1]
    if (pg.overrides or {}).get("doc_start"):
        return
    _mark(project, pg.id, start=True)


def shift(project, index: int, edge: str) -> None:
    """The first page of a document goes to the one before it ("first"), or its last page to the one after it ("last"); the cut moves by one page."""
    docs = documents(project, full=True)
    if not 1 <= index <= len(docs):
        raise ValueError(f"There is no document {index}")
    d = docs[index - 1]
    if edge == "first":
        if index == 1:
            raise ValueError("The first document has no earlier one to give a page to")
        ids = d["page_ids"]
        _mark(project, ids[0], start=False, name="")
        if len(ids) > 1:                                          # the next page opens the document now, with its name
            _mark(project, ids[1], start=True, name=d["name"])
    elif edge == "last":
        if index == len(docs):
            raise ValueError("The last document has no later one to give a page to")
        nxt = docs[index]
        last, first_next = d["page_ids"][-1], nxt["page_ids"][0]
        _mark(project, first_next, start=False, name="")
        _mark(project, last, start=True, name=nxt["name"])
    else:
        raise ValueError("edge: first | last")


def set_name(project, index: int, name: str) -> dict:
    d = next((x for x in documents(project) if x["index"] == index), None)
    if d is None:
        raise ValueError(f"There is no document {index}")
    pg = next(p for p in project.pages() if p.id == d["id"])
    ov = dict(pg.overrides or {})
    name = clean_name(name)
    if name:
        ov["doc_name"] = name
    else:
        ov.pop("doc_name", None)
    project.update_page(pg.id, overrides=ov)
    d["name"] = name
    return d


def set_type(project, index: int, kind: str) -> None:
    """The kind of document as said in the mask (kept on the first page; empty takes it back to what the text says)."""
    d = next((x for x in documents(project) if x["index"] == index), None)
    if d is None:
        raise ValueError(f"There is no document {index}")
    pg = next(p for p in project.pages() if p.id == d["id"])
    ov = dict(pg.overrides or {})
    kind = clean_name(kind)
    if kind:
        ov["doc_type"] = kind
    else:
        ov.pop("doc_type", None)
    project.update_page(pg.id, overrides=ov)


def clean_name(name: str) -> str:
    """A name that is safe as a file name on every system; blank stays blank."""
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", str(name or ""))
    name = re.sub(r"\s+", " ", name).strip(" .")
    return name[:80]


def _lines(text: str) -> list[str]:
    return DF.clean_lines(text)


# thin names for what tests and other modules use
_amount = DF.amount


def _ctx(project=None) -> tuple[dict, dict]:
    """(the regions this project reads, its own words for kinds of documents) from the settings; everything when there is no project."""
    from ..core import regions as RG
    if project is None:
        return RG.active(None), {}
    return RG.active(list(project.setting("doc_regions") or [])), extra_types(str(project.setting("doc_type_words") or ""))


def extra_types(spec: str) -> dict[str, str]:
    """The setting doc_type_words ("Schadensmeldung=Schaden; Kita=Kindergarten") as {word: label}; a word without "=" is its own label."""
    out: dict[str, str] = {}
    for part in re.split(r"[;\n]", spec or ""):
        word, _, label = part.partition("=")
        word, label = word.strip().lower(), (label.strip() or word.strip())
        if word:
            out[word] = label
    return out


def fields(text: str, regions: dict | None = None, extra: dict | None = None) -> dict:
    """What the text says about the document (see capture/docfields.py): date, kind, sender, number, subject, total with currency, net, VAT, IBAN,
    due date and the region that fitted. Empty where not found; a start for the name and the list, to be looked at."""
    if regions is None:
        from ..core import regions as RG
        regions = RG.active(None)
    return DF.read(text, regions, extra)


def _date_in(text: str) -> str | None:
    return DF.read(text, _ctx()[0])["date"] or None


def check_sums(f: dict, rates: list[float] | None = None) -> str:
    return DF.check_sums(f, rates)


def rates_of(f: dict, regions: dict | None = None) -> list[float]:
    """The usual VAT rates of the region the document was read as."""
    from ..core import regions as RG
    d = (regions or RG.active(None)).get(f.get("region", ""))
    return [float(x) for x in (d or {}).get("vat_rates", [])]


def render(template: str, f: dict, index: int = 0) -> str:
    """A name from the template ({date} {type} {sender} {subject} {number} {total} {index}); what is missing leaves no gap."""
    data = {**f, "index": str(index or "")}
    if f.get("total"):
        data["total"] = f"{f['total']} {f.get('currency', '')}".strip()
    return clean_name(re.sub(r"\{(\w+)\}", lambda m: str(data.get(m.group(1), "")), template or DEFAULT_TEMPLATE))


def read_document(text: str, regions: dict | None = None, extra: dict | None = None, region: str | None = None, kind: str | None = None) -> dict:
    """The fields as `suggest` and the export see them: what the sender was named before is added, and what the user said in the mask
    (`region`: read as this one; `kind`: the type is this) wins over what the text says."""
    from ..core import regions as RG
    every = regions or RG.active(None)
    if region and region in RG.all_regions():
        every = {region: RG.all_regions()[region]}
    f = apply_learned(fields(text, every, extra))
    if kind:
        f["type"] = kind
    return f


def suggest(text: str, fallback: str = "", template: str = DEFAULT_TEMPLATE, index: int = 0, regions: dict | None = None, extra: dict | None = None,
            region: str | None = None, kind: str | None = None) -> list[str]:
    """Up to three names from the text of the first page: by the template ("2025-03-14 Rechnung Telekom"), and two other ways (subject, number,
    the first line). The date comes first by default so that a folder of them sorts by time."""
    f = read_document(text, regions, extra, region, kind)
    lines = _lines(text)[:25]
    out: list[str] = []

    def add(name: str) -> None:
        name = clean_name(name)
        if name and name not in out and len(name) > 3:
            out.append(name)

    seen = learned(f["sender"])
    if seen and seen.get("pattern"):                       # how this sender's documents were named before comes first
        add(render(seen["pattern"], f, index))
    add(render(template, f, index))
    if f["subject"]:
        add(render("{date} {subject}", f))
    if f["type"] and f["number"]:
        add(render("{date} {type} {number}", f))
    add(render("{date} {x}", {**f, "x": lines[0] if lines else ""}))
    if not out and fallback:
        out.append(clean_name(fallback))
    return out[:3]


def first_page_text(project, doc: dict) -> str:
    """What the first page of a document says: the text that is already read (the background work), or a quick reading of the picture."""
    key = doc["key"]
    if (str(project.root), key) in _TEXTS:
        return _TEXTS[(str(project.root), key)]
    done = project.root / "cache" / "ocr" / f"{key}.txt"
    if done.is_file():
        return _TEXTS.setdefault((str(project.root), key), done.read_text(encoding="utf-8", errors="replace"))
    page = next((p for p in project.pages() if p.key == key), None)
    if page is None:
        return ""
    import cv2

    from ..text import ocr as O
    img = cv2.imread(str(project.root / page.file), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return ""
    if page.part in ("L", "R"):
        half = img.shape[1] // 2
        img = img[:, :half] if page.part == "L" else img[:, half:]
    sc = 1800 / max(img.shape)
    if sc < 1:
        img = cv2.resize(img, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA)
    with tempfile.TemporaryDirectory() as tmp:
        png, base = Path(tmp) / "p.png", Path(tmp) / "p"
        cv2.imwrite(str(png), img)
        try:
            O._tess(png, base, project.settings().get("ocr_langs") or "deu+eng", 150)
            return _TEXTS.setdefault((str(project.root), key), base.with_suffix(".txt").read_text(encoding="utf-8", errors="replace"))
        except Exception:  # noqa: BLE001 - no name is better than no scan
            return ""


def suggestions(project, index: int, region: str | None = None, kind: str | None = None) -> list[str]:
    return reading(project, index, region, kind)["names"]


def reading(project, index: int, region: str | None = None, kind: str | None = None) -> dict:
    """{"names": [...], "read": the fields, "region": id, "regions": what the project reads} for the mask that asks for a name."""
    d = next((x for x in documents(project) if x["index"] == index), None)
    if d is None:
        return {"names": [], "read": {}, "region": "", "regions": []}
    regions, extra = _ctx(project)
    text = first_page_text(project, d)
    names = suggest(text, fallback=f"{date.today().isoformat()} Document {index}", template=str(project.setting("doc_name_template") or DEFAULT_TEMPLATE),
                    index=index, regions=regions, extra=extra, region=region, kind=kind)
    f = read_document(text, regions, extra, region, kind)
    return {"names": names, "read": {k: f.get(k, "") for k in ("region", "type", "sender", "date", "total", "currency")}, "region": f.get("region", ""), "regions": list(regions)}


def default_name(index: int, taken: set[str]) -> str:
    base = f"{date.today().isoformat()} Document {index}"
    name, n = base, 2
    while name in taken:
        name, n = f"{base} ({n})", n + 1
    return name


def save_fields(root: Path, names: list[str], info: list[dict]) -> None:
    """What the last export read from the documents (for the report and for a look in the browser)."""
    import json
    rows = [{"document": k, "name": n, **f} for k, (n, f) in enumerate(zip(names, info), 1)]
    (Path(root) / "cache" / "documents_fields.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


def report_lines(root: Path) -> list[str]:
    import json
    try:
        rows = json.loads((Path(root) / "cache" / "documents_fields.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not rows:
        return []
    off = [r for r in rows if str(r.get("check", "")).startswith("differs")]
    md = [f"- Documents: {len(rows)}; total read for {sum(1 for r in rows if r.get('total'))}, date for {sum(1 for r in rows if r.get('date'))}, sender for {sum(1 for r in rows if r.get('sender'))} "
          "(read from the text, to be looked at)"]
    if off:
        md.append(f"  - {len(off)} documents whose total does not fit net and VAT: " + "; ".join(f"{r['document']} {r['name'] or ''} ({r['check']})" for r in off[:8]))
    return md


# ---------------------------------------------------------------- senders jbs has learned
_TEXTS: dict[tuple[str, str], str] = {}


def _store() -> Path:
    from ..core.config import SCANS_ROOT
    return Path(SCANS_ROOT).expanduser() / "doc_senders.json"


def _sender_key(sender: str) -> str:
    return " ".join(re.sub(r"[^a-zäöüß ]", "", sender.lower()).split()[:3])


def _senders() -> dict:
    try:
        return json.loads(_store().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def learned(sender: str) -> dict | None:
    """What was made of this sender's earlier documents: {"pattern": "{date} {type} Telekom", "type": "Rechnung", "count": n}."""
    return _senders().get(_sender_key(sender)) if sender else None


def to_pattern(name: str, f: dict) -> str:
    """The name that was confirmed, turned back into a template: what the text said becomes a token, what the user wrote stays."""
    out = name
    for value, token in sorted(((f[k], k) for k in ("date", "type", "sender", "number", "subject") if f.get(k)), key=lambda kv: -len(kv[0])):
        out = out.replace(value, "{" + token + "}")
    return out if "{" in out else ""


def learn(project, index: int, name: str) -> dict | None:
    """The user confirmed a name: remember how this sender's documents are named, so the next one gets that name at once. Kept for all projects."""
    d = next((x for x in documents(project) if x["index"] == index), None)
    if d is None or not name:
        return None
    regions, extra = _ctx(project)
    f = fields(first_page_text(project, d), regions, extra)
    if not f["sender"]:
        return None
    data = _senders()
    key = _sender_key(f["sender"])
    old = data.get(key, {})
    entry = {"sender": f["sender"], "pattern": to_pattern(name, f) or old.get("pattern", ""), "type": f["type"] or old.get("type", ""), "count": int(old.get("count", 0)) + 1,
             "last": date.today().isoformat()}
    data[key] = entry
    try:
        _store().parent.mkdir(parents=True, exist_ok=True)
        _store().write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        return None
    return entry


def apply_learned(f: dict) -> dict:
    """The type of a sender that was seen before, where the text itself names none."""
    seen = learned(f.get("sender", ""))
    if seen and not f.get("type") and seen.get("type"):
        f["type"] = seen["type"]
    return f


def folder_for(mode: str, f: dict) -> str:
    """The sub-folder of a document by the setting doc_folders: "type", "year" or "year/type" ("" for none)."""
    kind = clean_name(f.get("type") or "") or "Other"
    year = (f.get("date") or "")[:4] or "Undated"
    return {"type": kind, "year": year, "year/type": f"{year}/{kind}"}.get(mode, "")


def after_import(project, capture_ids: list[int], progress=None) -> dict:
    """Documents that came in from files: separator sheets among the new pages are marked (they belong to no document) and every document
    that has no name yet gets the first suggestion of its first page, so a folder of 300 scans needs no one to sit and type."""
    from ..output import documents as DOC
    marked = 0
    ids = set(capture_ids)
    for pg in project.pages():
        if pg.capture_id in ids and not (pg.overrides or {}).get("separator") and DOC.is_separator(project.root / pg.file):
            project.update_page(pg.id, overrides={**(pg.overrides or {}), "separator": True})
            marked += 1
    docs = [d for d in documents(project) if not d["name"]]
    named = 0
    for n, d in enumerate(docs):
        if progress:
            progress("naming documents", n, len(docs))
        got = suggestions(project, d["index"])
        f = fields(first_page_text(project, d), *_ctx(project))
        if got and (f["sender"] or f["type"] or f["date"]):       # a name from nothing at all would only be noise
            set_name(project, d["index"], got[0])
            named += 1
    if progress:
        progress("naming documents", len(docs), len(docs))
    return {"separators": marked, "named": named, "documents": len(documents(project))}
