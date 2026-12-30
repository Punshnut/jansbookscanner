"""The findings of the scan (table `advice`) that still stand: what the reading of the numbers or a whole check settled since is left out, and a kind of
note that was put away again and again in this book is only counted."""
from __future__ import annotations

import json
from pathlib import Path

from ..capture import fill as FILL
from ..core import goal as GOAL

PUT_AWAY = 5             # so many notes of one kind called fine by hand in this book, and it is a matter of taste here
AGAINST = 5              # as long as there are so many of them for each one that led to a new shot
_READ: dict[str, tuple[float, dict[int, set]]] = {}


def checked(root: Path) -> tuple[float, dict[int, set]]:
    """(time of the last whole check, the codes it found per capture). The check sees the whole book and looks again at everything said during the
    scan, so what it no longer finds is settled."""
    f = Path(root) / "cache" / "issues.json"
    try:
        when = f.stat().st_mtime
        if _READ.get(str(f), (0,))[0] != when:
            out: dict[int, set] = {}
            for i in json.loads(f.read_text(encoding="utf-8")):
                out.setdefault(int(i["capture"]), set()).add(i["code"])
            if len(_READ) > 50:
                _READ.clear()
            _READ[str(f)] = (when, out)
        return _READ[str(f)]
    except (OSError, ValueError, KeyError, TypeError):
        return 0.0, {}


def quiet_kinds(p, here: set[int]) -> set[str]:
    """Kinds of notes that were put away as fine nearly every time in this book. A new shot of such a page counts against it; errors are never quiet."""
    away: dict[str, int] = {}
    taken: dict[str, int] = {}
    loud = set()
    for r in p.db.execute("SELECT capture_id, code, severity, dismissed FROM advice"):
        if r["severity"] == "error":
            loud.add(r["code"])
        elif r["dismissed"]:
            away[r["code"]] = away.get(r["code"], 0) + 1
        elif r["capture_id"] not in here:
            taken[r["code"]] = taken.get(r["code"], 0) + 1
    return {c for c, n in away.items() if n >= PUT_AWAY and n >= AGAINST * taken.get(c, 0) and c not in loud | {"page_missing"}}


def notes(p, pages: list, where: str = "") -> list[dict]:
    """The notes nobody put away and nothing settled, newest capture first, "params" as a dict. `where`: one more condition in SQL.
    What was measured at the shot itself (not sharp) is not measured again by the check, so it stands until the page is taken again or called fine."""
    here = {x.capture_id for x in pages}
    numbered = {(x.capture_id, x.part) for x in pages if x.label and (x.label_conf or 0) >= 0.7}
    when, still = checked(p.root)
    missing = None
    out = []
    for r in p.db.execute(f"SELECT * FROM advice WHERE dismissed=0 {where} ORDER BY capture_id DESC, severity").fetchall():
        cid, code = r["capture_id"], r["code"]
        if cid not in here:
            continue
        params = json.loads(r["params"] or "{}")
        if code == "page_missing":                           # written before the pages were scanned: the numbering of today decides
            if str(params.get("a", "")).isdigit() and str(params.get("b", "")).isdigit():
                if missing is None:
                    missing = {n for g in GOAL.only(p, FILL.gaps(p), FILL.wanted_pages(p)) for n in g["numbers"]}
                if not missing & set(range(int(params["a"]) + 1, int(params["b"]))):
                    continue
        elif code == "number_covered" and (cid, r["part"]) in numbered:      # a guess from the shape of the page; its number is known by now
            continue
        elif r["kind"] != "shot" and (r["created"] or 0) < when and code not in still.get(cid, ()):
            continue
        out.append({**dict(r), "params": params})
    return out
