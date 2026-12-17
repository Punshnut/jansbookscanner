"""What changed since the last export: the files on disk then lack these changes. The export notes how every page stood;
the web UI compares that with today and says which changes on which pages are not in the files yet."""
from __future__ import annotations

import json
import os

from ..core.utils import stable_hash

FILE = "export_state.json"
# page settings that change the finished page; "mark" (keep / retake) only sorts and is left out
ZONES = ("redact", "erase", "crop", "picture", "mode", "ptype", "label", "stitch", "stitch_into", "order", "doc_start", "cover_side")
OUTPUT = ("out_dpi", "bw_dpi", "jpeg_out", "denoise", "sharpen", "bw_method", "keep_paper_tone", "keep_original", "crop_to", "own_page_sizes",
          "paper_texture", "ocr", "ocr_langs", "notes_in_pdf", "reading_direction", "pdfa", "volume_pages")


def snapshot(project) -> dict:
    pages = project.pages()
    files = {f: (project.root / f) for f in ("corrections.json", "toc_edits.json")}
    notes = project.db.execute("SELECT name FROM sqlite_master WHERE name='notes'").fetchone()
    return {"order": [p.key for p in pages],
            "pages": {p.key: {k: v for k, v in (p.overrides or {}).items() if k in ZONES} for p in pages},
            "meta": stable_hash(project.metadata()), "settings": stable_hash({k: project.setting(k) for k in OUTPUT}),
            "text": stable_hash(files["corrections.json"].read_text() if files["corrections.json"].is_file() else ""),
            "toc": stable_hash(files["toc_edits.json"].read_text() if files["toc_edits.json"].is_file() else ""),
            "notes": stable_hash([list(r) for r in project.db.execute("SELECT * FROM notes")]) if notes else ""}


def record(project):
    tmp = project.root / "cache" / (FILE + ".tmp")
    tmp.write_text(json.dumps(snapshot(project)))
    os.replace(tmp, project.root / "cache" / FILE)


def changes(project) -> list[dict]:
    """[{kind, positions}] - empty when the files are up to date (or nothing was ever exported)."""
    pdfs = list((project.root / "pdf").glob("*.pdf"))
    if not pdfs:
        return []
    try:
        then = json.loads((project.root / "cache" / FILE).read_text())
    except (OSError, ValueError):                      # exported before this was noted: only newer captures can be told
        made = max(f.stat().st_mtime for f in pdfs)
        newer = {r[0] for r in project.db.execute("SELECT id FROM captures WHERE ts>? AND status='ok'", (made,))}
        at = [i for i, p in enumerate(project.pages(), 1) if p.capture_id in newer]
        return [{"kind": "added", "positions": at}] if at else []
    now = snapshot(project)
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
        if now[name] != then.get(name):
            out[name] = []
    return [{"kind": k, "positions": sorted(v)} for k, v in out.items()]
