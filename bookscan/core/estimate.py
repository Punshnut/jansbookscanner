"""About how long a job will take, from what the book still lacks and what each stage cost on this computer before.
One place for the web UI (queue, time left) and the terminal."""
from __future__ import annotations

import os

from . import progress as PG
from . import quick
from ..core.config import VARIANTS
from . import finished as FIN


def fingerprint() -> str:
    """What decides whether the pictures (and so their cached text) come out the same as at the last run: the versions of the code that straightens, measures
    and draws the pages."""
    from .utils import RENDER_VERSION
    return f"{_first_fingerprint()}|{RENDER_VERSION}"


def _first_fingerprint() -> str:
    """The first form of the mark (geometry and measuring versions only): runs made with it still count as made with the same image code."""
    from .utils import GEOMETRY_VERSION, MEASURE_VERSION
    return f"{GEOMETRY_VERSION}|{MEASURE_VERSION}"


def last_run(root) -> dict | None:
    """The newest run measured in this project: {fp, stages: {stage: units}}."""
    import json
    try:
        rows = json.loads((root / "cache" / "perf.json").read_text(encoding="utf-8"))
        r = rows[-1]
        return {"fp": r.get("fp", ""), "stages": {s["stage"]: s["units"] for s in r["stages"]}}
    except (OSError, ValueError, IndexError, KeyError, TypeError):
        return None


def expected_units(p, kind: str, params: dict | None, units: dict[str, int]) -> dict[str, int]:
    """Corrections to the "at most" counts for stages that a repeated run skips: a forced export draws the pages again, but the text of pages whose picture
    came out the same is not read again. When the last run of this book was made with the same image code, only the pages without text are the best
    guess (the pages without text; none, when all have it); otherwise (a new version, a first run) every page is counted. Before this the time left started at an hour for a book
    that was done in a quarter of it, and fell at the last stage."""
    params = params or {}
    if kind != "export" or params.get("redo_ocr"):
        return {}
    pages = p.pages()
    n = len(pages)
    read = names(p.root / "cache" / "ocr")
    missing = sum(1 for pg in pages if f"{pg.key}.hocr" not in read)
    last = last_run(p.root)
    same = bool(last and (last["fp"] in (fingerprint(), _first_fingerprint()) or (not last["fp"] and missing == 0 and not last["stages"].get("OCR"))))      # (runs from before the fingerprint: trusted when they read nothing)
    if same:                                    # the pictures come out as before, so the text read before is found in the cache: only pages without text are read
        return {"OCR": missing}
    if last and last["fp"] and not params.get("force"):             # newer image code than at the last run: nearly every picture changes, so nearly every page is read again
        return {"OCR": n}
    return {"OCR": missing} if (missing < n and not params.get("force")) else {"OCR": n}


def names(folder) -> set[str]:
    """What lies in a folder, in one look, kept until something in it changes (the list of a folder with thousands of files takes seconds on an external disk)."""
    try:
        return set(quick.look(folder, "names", lambda: os.listdir(folder)))
    except OSError:
        return set()


def same_drawing(p, params: dict | None = None) -> bool:
    """Whether the pages were last drawn by the same code: then a page that comes out of the straightening as it was keeps its picture."""
    last = last_run(p.root)
    return bool(last and last["fp"].count("|") == 2 and last["fp"].split("|")[2] == fingerprint().split("|")[2] and not (params or {}).get("force"))


def _to_draw(p, missing: int, straighten: int) -> int:
    """How many pages will be drawn. A book that is as it was at its last run keeps its pictures; where captures came since or the image code is another one, the
    layout of the whole book is worked out anew, and then nearly every page moves a little."""
    last = last_run(p.root)
    if last and last["fp"] == fingerprint() and straighten <= missing <= 2:
        return missing
    return len(p.pages()) if straighten or missing or not last or last["fp"] != fingerprint() else 0


def units_for(p, kind: str, params: dict | None = None) -> dict[str, int]:
    """{stage: units it will have to do}: pages not yet straightened, drawn or read, PDF blocks that are out of date. Every stage counts pages, as it reports them."""
    params = params or {}
    pages = p.pages()
    n, root, force = len(pages), p.root, bool(params.get("force"))
    cids = {pg.capture_id for pg in pages}
    flat, made, read = (names(root / "cache" / d) for d in ("geometry", "render", "ocr"))
    if force:
        old = cids
    else:
        from ..imaging import pipeline
        old = {c for c in cids if f"s{c:06d}.json" not in flat} | pipeline.outdated(p)
    geo = sum(1 for pg in pages if pg.capture_id in old)
    render = n if force else _to_draw(p, sum(1 for pg in pages if f"{pg.key}_color.jpg" not in made), geo)
    ocr_n = n if (force or params.get("redo_ocr")) else sum(1 for pg in pages if f"{pg.key}.hocr" not in read)
    if kind == "export":
        ocr_n = expected_units(p, kind, params, {}).get("OCR", ocr_n)
        if not (force or params.get("redo_ocr")):            # a page that is not straightened again keeps its text
            ocr_n = min(ocr_n, geo + sum(1 for pg in pages if f"{pg.key}.hocr" not in read))
    units = {"Dewarping pages": geo, "Rendering pages (3 variants)": render}
    if kind == "check":                                  # a check looks and reads, it makes no finished pictures
        units["Rendering pages (3 variants)"] = 0
    if kind == "export":
        from ..output import stale
        only = {g for g in (params.get("only") or []) if g in stale.GROUPS} or set(stale.GROUPS)
        exported = FIN.exported(root)
        by = stale.by_group(p) if exported else {}
        full_pdf = force or not exported or bool(by.get("pdf"))
        variants = [v for v in (params.get("variants") or p.setting("variants") or VARIANTS) if v in ("color", "gray", "bw")]
        units.update({"OCR": ocr_n, "Tables and formulas": n if (force or not exported) else 0, "Text and page numbers": n,
                      "Full text and extras": max(6, n) if "text" in only else 0,
                      **{f"PDF {v}": (n if full_pdf else max(1, n // 20)) if "pdf" in only else 0 for v in variants}})
    elif kind == "check" and p.setting("ocr") is not False:           # a check reads the text and the page numbers too (the export then finds them in the cache)
        units.update({"OCR": ocr_n, "Text and page numbers": n})
    return units


def seconds(units: dict[str, int], history: dict | None = None) -> float:
    past = PG.history() if history is None else history
    return round(sum(units.get(st, 0) * float(past.get(st) or PG.SECONDS[st]) for st in PG.PHASES), 1)


def minutes_text(s: float) -> str:
    """"less than a minute", "12 min", "1 h 05 min" """
    if s < 90:
        return "less than a minute"
    if s >= 3600:
        return f"{int(s // 3600)} h {int(round((s % 3600) / 60)):02d} min"
    return f"{int(round(s / 60))} min"


def left_text(s: float) -> str:
    """"less than a minute left" or "about 12 min left" """
    return "less than a minute left" if s < 90 else f"about {minutes_text(s)} left"
