"""Doing a part of the work again, on purpose: the results of chosen pages are forgotten from one stage on, and the next
run makes exactly those anew. Everything else stays as it is."""
from __future__ import annotations

import json

STAGES = ("geometry", "render", "ocr")          # forgetting a stage forgets everything made from it


def positions(project, pages: str = "", chapter: int = 0) -> list[int]:
    """"3,5-7" (positions in the book) or the number of a chapter of the table of contents -> positions."""
    n = len(project.pages())
    if chapter:
        from ..output import chapters as CH
        try:
            entries = json.loads((project.root / "cache" / "toc.json").read_text(encoding="utf-8"))["entries"]
        except (OSError, ValueError, KeyError):
            entries = []
        plan = CH.plan(entries, n)
        if not 1 <= chapter <= len(plan):
            raise ValueError(f"No chapter {chapter}: the table of contents has {len(plan)} (export once first)")
        return list(range(plan[chapter - 1]["from"], plan[chapter - 1]["to"] + 1))
    out: set[int] = set()
    for part in str(pages).split(","):
        a, _, b = part.strip().partition("-")
        if not a.isdigit() or (b and not b.isdigit()):
            raise ValueError(f"Pages: numbers and ranges such as 3,5-7, not {pages!r}")
        out.update(range(int(a), int(b or a) + 1))
    found = sorted(i for i in out if 1 <= i <= n)
    if not found:
        raise ValueError(f"No such pages (the book has {n})")
    return found


def forget(project, chosen: list[int], stage: str = "render") -> int:
    """Removes the cached results of these positions from `stage` on; returns how many files went."""
    if stage not in STAGES:
        raise ValueError(f"from: one of {', '.join(STAGES)}")
    pages = project.pages()
    cache, gone = project.root / "cache", []
    for i in chosen:
        p = pages[i - 1]
        if stage == "geometry":
            gone += cache.glob(f"geometry/s{p.capture_id:06d}*.json")
        if stage in ("geometry", "render"):
            gone += [*cache.glob(f"render/{p.key}.json"), *cache.glob(f"render/{p.key}_*")]
        gone += cache.glob(f"ocr/{p.key}[._]*")
    for f in set(gone):
        f.unlink(missing_ok=True)
    return len(set(gone))
