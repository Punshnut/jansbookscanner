"""About how long a job will take, from what the book still lacks and what each stage cost on this computer before.
One place for the web UI (queue, time left) and the terminal."""
from __future__ import annotations

from . import progress as PG
from ..core.config import VARIANTS


def units_for(p, kind: str, params: dict | None = None) -> dict[str, int]:
    """{stage: units it will have to do}: captures not yet straightened, pages not yet rendered or read, PDF blocks that are out of date."""
    params = params or {}
    pages = p.pages()
    n, root, force = len(pages), p.root, bool(params.get("force"))
    cids = {pg.capture_id for pg in pages}
    geo = len(cids) if force else sum(1 for c in cids if not (root / "cache" / "geometry" / f"s{c:06d}.json").is_file())
    render = n if force else sum(1 for pg in pages if not (root / "cache" / "render" / f"{pg.key}_color.jpg").is_file())
    ocr_n = n if (force or params.get("redo_ocr")) else sum(1 for pg in pages if not (root / "cache" / "ocr" / f"{pg.key}.hocr").is_file())
    units = {"Dewarping pages": geo, "Rendering pages (3 variants)": render}
    if kind == "export":
        from ..output import stale
        only = {g for g in (params.get("only") or []) if g in stale.GROUPS} or set(stale.GROUPS)
        exported = any((root / "pdf").glob("*.pdf")) if (root / "pdf").is_dir() else False
        by = stale.by_group(p) if exported else {}
        full_pdf = force or not exported or bool(by.get("pdf"))
        variants = [v for v in (params.get("variants") or p.setting("variants") or VARIANTS) if v in ("color", "gray", "bw")]
        units.update({"OCR": ocr_n, "Tables and formulas": n if (force or not exported) else 0, "Text and page numbers": 2 * n,
                      "Full text and extras": 6 if "text" in only else 0,
                      **{f"PDF {v}": (n if full_pdf else max(1, n // 20)) if "pdf" in only else 0 for v in variants}})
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
