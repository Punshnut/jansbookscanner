"""What changed since the last export: the files on disk then lack these changes. The export notes how every page stood;
the web UI compares that with today and says which changes on which pages are not in the files yet."""
from __future__ import annotations

import json
import os

from ..core.utils import stable_hash

FILE = "export_state.json"
# page settings that change the finished page; "mark" (keep / retake) only sorts and is left out
ZONES = ("redact", "erase", "crop", "picture", "mode", "ptype", "label", "stitch", "stitch_into", "order", "doc_start", "doc_name", "cover_side")
OUTPUT = ("out_dpi", "bw_dpi", "jpeg_out", "denoise", "sharpen", "bw_method", "keep_paper_tone", "keep_original", "paper_clean", "crop_to", "own_page_sizes",
          "paper_texture", "ocr", "ocr_langs", "notes_in_pdf", "reading_direction", "pdfa", "volume_pages")


# The files of an export fall into two groups that can be renewed on their own: the PDFs (with everything made from the
# page pictures) and the text files (full text, table of contents, EPUB, tables, lists, extras). Most changes touch both;
# the settings of the picture (resolution, denoising, JPEG quality ...) touch the PDFs only.
GROUPS = ("pdf", "text")
SETTINGS_OF = {"pdf": OUTPUT, "text": ("ocr", "ocr_langs", "reading_direction")}


def snapshot(project, group: str | None = None) -> dict:
    pages = project.pages()
    files = {f: (project.root / f) for f in ("corrections.json", "toc_edits.json", "table_edits.json", "formula_edits.json", "heading_edits.json")}
    notes = project.db.execute("SELECT name FROM sqlite_master WHERE name='notes'").fetchone()
    return {"order": [p.key for p in pages],
            "pages": {p.key: {k: v for k, v in (p.overrides or {}).items() if k in ZONES} for p in pages},
            "meta": stable_hash(project.metadata()), "settings": stable_hash({k: project.setting(k) for k in SETTINGS_OF.get(group, OUTPUT)}),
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


def record(project, groups=GROUPS):
    """Notes how the book stood for the groups that were just written; the other group keeps its old state."""
    kept = _saved(project) or {}
    now = {g: (snapshot(project, g) if g in groups else kept.get(g) or snapshot(project, g)) for g in GROUPS}
    tmp = project.root / "cache" / (FILE + ".tmp")
    tmp.write_text(json.dumps({"groups": now}))
    os.replace(tmp, project.root / "cache" / FILE)


def _diff(project, then: dict, group: str) -> dict[str, list[int]]:
    now = snapshot(project, group)
    place = {k: i for i, k in enumerate(now["order"], 1)}
    out: dict[str, list[int]] = {}
    for key, settings in now["pages"].items():
        if key not in then["pages"]:
            out.setdefault("added", []).append(place[key])
            continue
        old = then["pages"][key]
        for name in ZONES:
            if settings.get(name) != old.get(name):
                out.setdefault(name, []).append(place[key])
    gone = [i for i, k in enumerate(then["order"], 1) if k not in place]
    if gone:
        out["removed"] = gone
    if [k for k in now["order"] if k in then["pages"]] != [k for k in then["order"] if k in place]:
        out["moved"] = []
    for name in ("meta", "settings", "text", "toc", "notes"):
        if name == "settings" and then.get("legacy") and group != "pdf":
            continue                                   # the old file has one hash over all picture settings: it cannot tell for the text files
        if now[name] != then.get(name):
            out[name] = []
    return out


def by_group(project) -> dict[str, list[dict]]:
    """{group: [{kind, positions}]} - what the PDFs lack, what the text files lack. Empty when nothing was exported."""
    pdfs = list((project.root / "pdf").glob("*.pdf"))
    if not pdfs:
        return {g: [] for g in GROUPS}
    saved = _saved(project)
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
