"""What changed since the last export: the files on disk then lack these changes. The export notes how every page stood;
the web UI compares that with today and says which changes on which pages are not in the files yet."""
from __future__ import annotations

import copy
import json
import os
from functools import lru_cache

from ..core import prefs, quick
from ..core.utils import stable_hash
from . import cleared
from ..core import finished as FIN

FILE = "export_state.json"
# page settings that change the finished page; "mark" (keep / retake) only sorts and is left out
ZONES = ("redact", "erase", "crop", "picture", "mode", "ptype", "label", "stitch", "stitch_into", "order", "doc_start", "doc_name", "doc_type", "cover_side",
         "recolor", "spots", "retype", "turn", "tilt", "corners", "bright", "contrast", "blackpt")
OUTPUT = ("out_dpi", "bw_dpi", "jpeg_out", "denoise", "sharpen", "bw_method", "keep_paper_tone", "keep_original", "unaltered", "paper_clean", "crop_to", "own_page_sizes",
          "paper_texture", "ocr", "ocr_langs", "notes_in_pdf", "reading_direction", "pdfa", "volume_pages", "skip_empty_pages")

# Settings that came with a later version, and what they stand at when nobody touched them: at that value they are left out, else every book exported
# before would count as out of date although its files are as they should be. A new output setting belongs in here too.
NEW = {"unaltered": False, "skip_empty_pages": True}


# The files of an export fall into two groups that can be renewed on their own: the PDFs (with everything made from the
# page pictures) and the text files (full text, table of contents, EPUB, tables, lists, extras). Most changes touch both;
# the settings of the picture (resolution, denoising, JPEG quality ...) touch the PDFs only.
GROUPS = ("pdf", "text")
LOOK = ("bright", "contrast", "blackpt", "tilt", "recolor", "spots")          # how a finished page looks: the text files hold nothing of it (the cover does, it is the picture of the EPUB)
SETTINGS_OF = {"pdf": OUTPUT, "text": ("ocr", "ocr_langs", "reading_direction")}


def _mark(f) -> int:
    """Tells one picture of a page from another put in its place (the raw files are never written otherwise)."""
    try:
        return f.stat().st_size
    except OSError:
        return 0


def _marks(project, pages: list) -> dict[str, int]:
    """key -> the size of its raw picture; read from the folder once, and again only when a picture came, went or was replaced."""
    folders: dict = {}
    out = {}
    for p in pages:
        f = project.root / p.file
        if f.parent not in folders:
            try:
                folders[f.parent] = quick.look(f.parent, "sizes", lambda d=f.parent: {e.name: e.stat().st_size for e in os.scandir(d) if e.is_file()})
            except OSError:
                folders[f.parent] = {}
        size = folders[f.parent].get(f.name)
        out[p.key] = _mark(f) if size is None else size
    return out


def _settings(project, group: str | None, whole: bool = False) -> str:
    """whole: with the settings of NEW at their usual value too, as one version noted them."""
    now = {k: project.setting(k) for k in SETTINGS_OF.get(group, OUTPUT)}
    return stable_hash({k: v for k, v in now.items() if whole or k not in NEW or v != NEW[k]})


def snapshot(project, group: str | None = None) -> dict:
    pages = project.pages()
    files = {f: (project.root / f) for f in ("corrections.json", "toc_edits.json", "table_edits.json", "formula_edits.json", "heading_edits.json")}
    notes = project.db.execute("SELECT name FROM sqlite_master WHERE name='notes'").fetchone()
    return {"order": [p.key for p in pages], "raw": _marks(project, pages),
            "pages": {p.key: {k: v for k, v in (p.overrides or {}).items() if k in ZONES} for p in pages},
            "meta": stable_hash(project.metadata()), "settings": _settings(project, group),
            "text": stable_hash((files["corrections.json"].read_text() if files["corrections.json"].is_file() else "")
                                + (files["table_edits.json"].read_text() if files["table_edits.json"].is_file() else "")
                                + (files["formula_edits.json"].read_text() if files["formula_edits.json"].is_file() else "")
                                + (files["heading_edits.json"].read_text() if files["heading_edits.json"].is_file() else "")),
            "toc": stable_hash((files["toc_edits.json"].read_text() if files["toc_edits.json"].is_file() else "")
                               + (files["heading_edits.json"].read_text() if files["heading_edits.json"].is_file() else "")),
            "notes": stable_hash([list(r) for r in project.db.execute("SELECT * FROM notes")]) if notes else ""}


def _saved(project) -> dict | None:
    """What every group stood at when it was last written: {group: snapshot}; None if never noted."""
    try:
        then = json.loads((project.root / "cache" / FILE).read_text())
    except (OSError, ValueError):
        return None
    return then["groups"] if "groups" in then else {g: {**then, "legacy": True} for g in GROUPS}      # an older file noted both at once, with one settings hash


def standing(project) -> dict:
    """How the book stands now, for record(): taken when an export begins to work on the pages, so that what is edited while it runs still counts as missing."""
    return {g: snapshot(project, g) for g in GROUPS}


def settled(project, stood: dict) -> dict:
    """What the processing itself found out about covers and spines (which side is the front, a closed book taken as one page) is in the files:
    it is taken over into the state noted before. Edits made by hand meanwhile stay out."""
    now = standing(project)
    out = {}
    for g, then in stood.items():
        outside = {k for k, v in now[g]["pages"].items() if v.get("mode") in ("cover", "spine")}
        if not outside <= set(then["pages"]):           # another cut of a capture: a first run, take it as it is now
            return now
        out[g] = {**then, "pages": {k: (now[g]["pages"][k] if k in outside else v) for k, v in then["pages"].items()}}
    return out


def with_meta(project, stood: dict | None) -> dict | None:
    """The details of the book are read long after the export began, right before the files are written: what was filled in until then is in them."""
    return {g: {**then, "meta": stable_hash(project.metadata())} for g, then in stood.items()} if stood else stood


def record(project, groups=GROUPS, stood: dict | None = None, read: bool = True):
    """Notes how the book stood for the groups that were just written; the other group keeps its old state. read: whether the text of the pages was read."""
    kept = _saved(project) or {}
    now = {g: ((stood or {}).get(g) or snapshot(project, g) if g in groups else kept.get(g) or snapshot(project, g)) for g in GROUPS}
    for g in groups:
        now[g] = {**now[g], "read": bool(read)}
    tmp = project.root / "cache" / (FILE + ".tmp")
    tmp.write_text(json.dumps({"groups": now}))
    os.replace(tmp, project.root / "cache" / FILE)
    if "pdf" in groups:
        cleared.done(project.root)


@lru_cache(maxsize=64)
def _pdf_has_text(path: str, _stamp: float) -> bool:
    """Whether a finished PDF carries text on any of a dozen pages spread over the book."""
    import pikepdf
    from .selfcheck import _has_text
    try:
        with pikepdf.open(path) as pdf:
            n = len(pdf.pages)
            return any(_has_text(pdf.pages[i]) for i in sorted({int(k * n / 13) for k in range(1, 13)}))
    except Exception:  # noqa: BLE001
        return True                                    # not readable: no complaint about the text


def _unread(project, then: dict) -> bool:
    """The book is to be read, but the last export wrote its files without the text. Not noted by older versions: the finished PDF tells."""
    if not project.setting("ocr"):
        return False
    if "read" in then:
        return not then["read"]
    f = next((f for v in ("bw", "gray", "color") if (f := FIN.folder(project.root) / f"{project.name}_{v}.pdf").is_file()), None)
    return f is not None and not _pdf_has_text(str(f), f.stat().st_mtime)


def _diff(project, then: dict, group: str) -> dict[str, list[int]]:
    now = snapshot(project, group)
    place = {k: i for i, k in enumerate(now["order"], 1)}
    looks = group == "text" and "protocol" not in (project.setting("variants") or [])          # (asked once, not for every page)
    out: dict[str, list[int]] = {}
    for key, settings in now["pages"].items():
        if key not in then["pages"]:
            out.setdefault("added", []).append(place[key])
            continue
        old = then["pages"][key]
        for name in ZONES:
            if looks and name in LOOK and settings.get("mode") != "cover":
                continue
            if settings.get(name) != old.get(name):
                out.setdefault(name, []).append(place[key])
    raw = then.get("raw") or {}                        # (not noted by older versions)
    shot = [place[k] for k, size in now["raw"].items() if k in raw and raw[k] != size]
    if shot:
        out["shot"] = shot
    gone = [i for i, k in enumerate(then["order"], 1) if k not in place]
    if gone:
        out["removed"] = gone
    if [k for k in now["order"] if k in then["pages"]] != [k for k in then["order"] if k in place]:
        out["moved"] = []
    for name in ("meta", "settings", "text", "toc", "notes"):
        if name == "settings" and then.get("legacy") and group != "pdf":
            continue                                   # the old file has one hash over all picture settings: it cannot tell for the text files
        if now[name] != then.get(name) and not (name == "settings" and then.get(name) == _settings(project, group, whole=True)):
            out[name] = []
    if _unread(project, then):
        out["ocr"] = []
    return out


_told: dict[str, tuple] = {}


def _state(project) -> tuple:
    """Everything the answer of by_group hangs on, told from the state of the files: the database, the notes of the last export, the hand edits, the
    finished files, the raw pictures and the settings for all books. A few looks at the disk instead of one for every page."""
    root = project.root
    seen = []
    for f in (*(root / f"project.db{end}" for end in ("", "-wal")), root / "cache" / FILE, root / "cache" / cleared.WAITING, root / "raw", root / "raw_gone.json", FIN.folder(root),
              *(root / f for f in ("corrections.json", "toc_edits.json", "table_edits.json", "formula_edits.json", "heading_edits.json"))):
        try:
            st = f.stat()
            seen.append((st.st_mtime_ns, st.st_size) if st.st_size else None)          # (an empty log of the database is made by every look at the book)
        except OSError:
            seen.append(None)
    return (*seen, stable_hash(prefs.load()))


def by_group(project) -> dict[str, list[dict]]:
    """{group: [{kind, positions}]} - what the PDFs lack, what the text files lack. Empty when nothing was exported."""
    state, name = _state(project), str(project.root)
    known = _told.get(name)
    if known is None or known[0] != state or project.db.in_transaction:
        found = _by_group(project)
        if len(_told) > 200:
            _told.clear()
        known = _told[name] = (state, found)          # (the state from before the look: what changes meanwhile is looked at again)
    return copy.deepcopy(known[1])


def _by_group(project) -> dict[str, list[dict]]:
    pdfs = list(FIN.folder(project.root).glob("*.pdf"))
    from ..core import rawgone
    if rawgone.gone(project.root):                     # nothing can be exported any more
        return {g: [] for g in GROUPS}
    saved = _saved(project)
    if not pdfs:
        gone = set(cleared.waiting(project.root))      # blacking out took the files away: they have to be made again, or the book is left without any
        if not gone:
            return {g: [] for g in GROUPS}
        at = sorted(i for i, p in enumerate(project.pages(), 1) if p.key in gone)
        out = {}
        for g in GROUPS:
            found = _diff(project, saved[g], g) if saved else {}
            found["redact"] = sorted({*found.get("redact", []), *at})
            out[g] = [{"kind": k, "positions": sorted(v)} for k, v in found.items()]
        return out
    if saved is None:                                  # exported before this was noted: only newer captures can be told
        made = max(f.stat().st_mtime for f in pdfs)
        newer = {r[0] for r in project.db.execute("SELECT id FROM captures WHERE ts>? AND status='ok'", (made,))}
        at = [i for i, p in enumerate(project.pages(), 1) if p.capture_id in newer]
        one = [{"kind": "added", "positions": at}] if at else []
        return {g: list(one) for g in GROUPS}
    return {g: [{"kind": k, "positions": sorted(v)} for k, v in _diff(project, saved[g], g).items()] for g in GROUPS}


def changes(project) -> list[dict]:
    """[{kind, positions}] over both groups - empty when the files are up to date (or nothing was ever exported)."""
    merged: dict[str, set[int]] = {}
    for items in by_group(project).values():
        for c in items:
            merged.setdefault(c["kind"], set()).update(c["positions"])
    return [{"kind": k, "positions": sorted(v)} for k, v in merged.items()]
