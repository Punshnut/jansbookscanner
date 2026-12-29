"""What is still open, over all books: missing pages first (they can only be scanned while the book is here), then
captures nobody could place, serious findings, pages marked for a retake and exports that lag behind the book."""
from __future__ import annotations

import json

from ..capture import fill as FILL
from ..core.project import EXTRA, OUTSIDE, Project
from . import stale
from ..core import finished as FIN
from ..core import goal as GOAL


def _loose(p: Project, pages: list) -> int:
    """Captures taken for a gap that have no place yet; a cover or the spine needs none."""
    outer = {x.capture_id for x in pages if (x.overrides or {}).get("mode") in (*OUTSIDE, *EXTRA)}
    return sum(1 for r in p.db.execute("SELECT id, info FROM captures WHERE status='ok'")
               if r[0] not in outer and json.loads(r[1] or "{}").get("fill") == "waiting")


def _checked(p: Project) -> tuple[float, dict[int, set]]:
    """(time of the last whole check, the codes it found per capture). The check sees the whole book and looks again at everything said during the
    scan, so what it no longer finds is settled."""
    f = p.root / "cache" / "issues.json"
    try:
        out: dict[int, set] = {}
        for i in json.loads(f.read_text(encoding="utf-8")):
            out.setdefault(int(i["capture"]), set()).add(i["code"])
        return f.stat().st_mtime, out
    except (OSError, ValueError, KeyError, TypeError):
        return 0.0, {}


def _gaps(p: Project) -> list[dict]:
    """The missing pages that are part of what is meant to be scanned."""
    return GOAL.only(p, FILL.gaps(p), FILL.wanted_pages(p))


def _short(p: Project, pages: list) -> tuple[bool, int, int]:
    """(whether the end is not there yet, last printed number, the number to reach)"""
    to, slack = GOAL.last(p)
    last = max((int(x.label) for x in pages if x.label and x.label.isdigit()), default=0)
    return bool(to and last < to - slack), last, to


def findings(p: Project, limit: int = 8) -> list[dict]:
    """The serious findings one by one, each with its picture and place, so that they can be settled from the list."""
    place: dict[int, tuple[int, str | None]] = {}
    for i, page in enumerate(p.pages(), 1):
        place.setdefault(page.capture_id, (i, page.label))
    out, seen = [], set()
    missing = {n for g in _gaps(p) for n in g["numbers"]}
    when, still = _checked(p)
    for r in p.db.execute("SELECT id, capture_id, code, message, action, params, created FROM advice WHERE dismissed=0 AND severity='error' ORDER BY capture_id"):
        cid = r["capture_id"]
        if cid not in place or cid in seen:
            continue
        if (r["created"] or 0) < when and r["code"] != "page_missing" and r["code"] not in still.get(cid, ()):
            continue
        params = json.loads(r["params"] or "{}")
        # "pages missing between a and b" written before they were scanned: the numbering of today decides
        if r["code"] == "page_missing" and str(params.get("a", "")).isdigit() and str(params.get("b", "")).isdigit() \
                and not missing & set(range(int(params["a"]) + 1, int(params["b"]))):
            continue
        seen.add(cid)
        out.append({"id": r["id"], "scan": cid, "pos": place[cid][0], "label": place[cid][1], "code": r["code"], "message": r["message"],
                    "action": r["action"], "params": params})
        if len(out) >= limit:
            break
    return out


def of_project(p: Project) -> list[dict]:
    from ..core import rawgone
    if rawgone.gone(p.root):                             # a closed book: nothing can be added or renewed
        return []
    pages = p.pages()
    out = []
    missing = [n for g in _gaps(p) for n in g["numbers"]]
    if missing:
        out.append({"kind": "missing", "level": "bad", "numbers": missing})
    short, last, expected = _short(p, pages)
    if short and last:                                   # the end of the book is not there yet
        out.append({"kind": "unfinished", "level": "warn", "last": last, "of": expected})
    loose = _loose(p, pages)
    if loose:
        out.append({"kind": "unplaced", "level": "warn", "count": loose})
    serious = findings(p, 1000)
    if serious:
        out.append({"kind": "quality", "level": "warn", "count": len(serious), "findings": serious[:8]})
    retake = sum(1 for x in pages if (x.overrides or {}).get("mark") == "retake")
    if retake:
        out.append({"kind": "retake", "level": "warn", "count": retake})
    changed = stale.changes(p)
    if changed:
        out.append({"kind": "export", "level": "info", "changes": changed})
    return out


def handover(p: Project) -> list[dict]:
    """The check before the book goes back: everything that can only be done while it is here. [{key, ok, ...}], what is
    not yet done first. "must" items are lost with the book; the others can be caught up on any time."""
    pages = p.pages()
    out = []

    def add(key, ok, must=True, **extra):
        out.append({"key": key, "ok": bool(ok), "must": must, **extra})
    found = _gaps(p)
    binned = sorted(n for v in FILL.in_bin(p, found).values() for n in v["numbers"])
    missing = [n for g in found for n in g["numbers"] if n not in binned]
    add("complete", not missing and not binned, numbers=missing, binned=binned)
    short, last, expected = _short(p, pages)
    whole = not GOAL.ranges(p)                           # only a part of the book is wanted: its covers are nice to have
    add("end", not short, last=last, of=expected)
    covers = [x for x in pages if (x.overrides or {}).get("mode") == "cover"]
    add("front_cover", covers, must=whole)
    add("back_cover", len({x.capture_id for x in covers}) >= 2, must=whole)
    add("spine", any((x.overrides or {}).get("mode") == "spine" for x in pages), must=whole)
    add("imprint", _has_imprint(p, pages), must=False)
    loose = _loose(p, pages)
    add("placed", not loose, count=loose)
    retake = sum(1 for x in pages if (x.overrides or {}).get("mark") == "retake")
    add("retakes", not retake, count=retake)
    heavy = [f for f in findings(p, 1000) if f["code"] != "page_missing"]          # (missing pages have their own line)
    add("findings", not heavy, count=len(heavy), findings=heavy)
    add("exported", list(FIN.folder(p.root).glob("*.pdf")) and not stale.changes(p), must=False)
    return sorted(out, key=lambda x: (x["ok"], not x["must"]))


def _has_imprint(p: Project, pages: list) -> bool:
    """The page with the ISBN or the copyright line, among the first and last pages of the book (from the text read so far)."""
    for page in pages[:14] + pages[-6:]:
        f = p.root / "cache" / "ocr" / f"{page.key}.hocr"
        try:
            text = f.read_text(encoding="utf-8", errors="replace") if f.is_file() else ""
        except OSError:
            continue
        if "ISBN" in text or "©" in text:
            return True
    return False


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
                out.append({"project": p.name, "return_by": p.setting("return_by"), "title": p.get_meta("title") or p.name.replace("_", " "), "items": items})
        except Exception:  # noqa: BLE001
            continue                                     # one damaged book must not hide the others
        finally:
            p.db.close()
    rank = {"bad": 0, "warn": 1, "info": 2}
    return sorted(out, key=lambda b: (b["return_by"] or "9999", min(rank[i["level"]] for i in b["items"])))
