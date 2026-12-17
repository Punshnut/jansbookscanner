"""What is still open, over all books: missing pages first (they can only be scanned while the book is here), then
captures nobody could place, serious findings, pages marked for a retake and exports that lag behind the book."""
from __future__ import annotations

import json

from ..capture import fill as FILL
from ..core.project import Project
from . import stale


def of_project(p: Project) -> list[dict]:
    pages = p.pages()
    out = []
    missing = [n for g in FILL.gaps(p) for n in g["numbers"]]
    if missing:
        out.append({"kind": "missing", "level": "bad", "numbers": missing})
    expected = int(p.setting("expected_pages") or 0)
    last = max((int(x.label) for x in pages if x.label and x.label.isdigit()), default=0)
    if expected and last and last < expected - 4:        # the end of the book is not there yet
        out.append({"kind": "unfinished", "level": "warn", "last": last, "of": expected})
    loose = sum(1 for r in p.db.execute("SELECT info FROM captures WHERE status='ok'") if json.loads(r[0] or "{}").get("fill") == "waiting")
    if loose:
        out.append({"kind": "unplaced", "level": "warn", "count": loose})
    heavy = p.db.execute("SELECT COUNT(DISTINCT capture_id) FROM advice WHERE dismissed=0 AND severity='error' AND capture_id IN (SELECT id FROM captures WHERE status='ok')").fetchone()[0]
    if heavy:
        out.append({"kind": "quality", "level": "warn", "count": heavy})
    retake = sum(1 for x in pages if (x.overrides or {}).get("mark") == "retake")
    if retake:
        out.append({"kind": "retake", "level": "warn", "count": retake})
    changed = stale.changes(p)
    if changed:
        out.append({"kind": "export", "level": "info", "changes": changed})
    return out


def everything() -> list[dict]:
    out = []
    for path in Project.list_all():
        try:
            p = Project(path)
        except Exception:  # noqa: BLE001
            continue
        try:
            items = of_project(p)
            if items:
                out.append({"project": p.name, "title": p.get_meta("title") or p.name, "items": items})
        except Exception:  # noqa: BLE001
            continue                                     # one damaged book must not hide the others
        finally:
            p.db.close()
    rank = {"bad": 0, "warn": 1, "info": 2}
    return sorted(out, key=lambda b: min(rank[i["level"]] for i in b["items"]))
