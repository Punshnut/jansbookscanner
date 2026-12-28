"""Equal precision: the program works on every page and every chapter of a book with the same care. This looks for the places where
that did not hold: stretches of the book (chapters, else blocks of pages) that were straightened, placed or read clearly less exactly
than the rest. It changes nothing; it makes unequal treatment visible so that it can be mended (a page made again, a retake, a rule fixed)."""
from __future__ import annotations

import json
import statistics
from pathlib import Path

BLOCK = 25                     # pages per block when the book has no chapters of its own
CONF_GAP = 0.08                # reading confidence below the book's median by this much
TOP_GAP_MM = 2.0               # median distance of the type area's top from the book's usual place
RMS_FACTOR = 2.0               # straightening residual (typical line) against the book's median, and at least RMS_MIN px
RMS_MIN = 1.5
ISSUE_FACTOR = 2.0             # findings per page against the book's average (plus 0.3)


def blocks(n_pages: int, chapters: list[tuple[int, str]] | None) -> list[tuple[int, int, str]]:
    """(first, last, title) in 1-based positions: from chapter to chapter, or blocks of BLOCK pages."""
    starts = sorted({c for c, _ in (chapters or []) if 1 <= c <= n_pages})
    if len(starts) >= 3:
        names = dict(chapters)
        edges = [1] + [s for s in starts if s > 1] + [n_pages + 1]
        return [(a, b - 1, (names.get(a) or "").strip()[:40]) for a, b in zip(edges, edges[1:]) if b > a]
    return [(a, min(n_pages, a + BLOCK - 1), "") for a in range(1, n_pages + 1, BLOCK)]


def chapters_of(root: Path) -> list[tuple[int, str]]:
    """The chapters of the book: the headings of the outline (the same ones as the bookmarks, top two levels), else the entries of the table
    of contents that carry a whole number ("8 Title", not "8.2 Title"): (page position, title)."""
    import re
    try:
        from ..text import heading_edits as HE
        from ..text import outline as OL
        rows = OL.effective(OL.load(Path(root)), HE.load(Path(root)))
        out = {}
        for r in rows:
            if r["level"] <= 2 and r.get("pos"):
                out.setdefault(int(r["pos"]), r["text"].strip())
        if len(out) >= 3:
            return sorted(out.items())
    except Exception:  # noqa: BLE001 - the outline is a convenience; the table of contents is the fallback
        pass
    try:
        entries = json.loads((Path(root) / "cache" / "toc.json").read_text(encoding="utf-8")).get("entries", [])
    except (OSError, ValueError):
        return []
    out = {}
    for e in entries:
        m = re.match(r"^\s*(\d{1,2})\s+(\S.*)$", e.get("title") or "")
        if m and e.get("target"):
            out.setdefault(int(e["target"]), e["title"].strip())
    return sorted(out.items())


HEAD_NEAR_MM = 3.0           # a first line this close to where the heads stand is a head


def measure(pages: list, feats: dict, layout: dict, dpi: float, hocrs: dict, issues: list, chapters: list | None = None, fig_boxes: dict | None = None) -> dict:
    """{"book": {...}, "blocks": [{first, last, title, pages, conf, top_dev_mm, rms, issues_per_page, flags: [...]}]}"""
    from ..text import ocr as O
    place = layout.get("place") or {}
    mm = 25.4 / dpi
    per = []
    for i, p in enumerate(pages, 1):
        f = feats.get(p.key) or {}
        me, mo = f.get("measure") or {}, f.get("model") or {}
        text = f.get("ok") and me.get("ptype") in ("text", "chapter", "mixed") and me.get("mode") == "normal"
        row = {"pos": i, "conf": None, "top": None, "rms": None, "kind": None}
        if text and p.key in hocrs and len(hocrs[p.key].words) > 20:
            row["conf"] = O.mean_conf(hocrs[p.key], (fig_boxes or {}).get(p.key))
        tb, pl = me.get("text_box"), place.get(p.key)
        if text and tb and pl:
            hd = me.get("header")
            row["top"] = ((hd[1] if hd else tb[1]) * pl.get("scale_y", pl["scale"]) + pl["dy"]) * mm      # where the page was held: by its running head or by its first line
            row["kind"] = "head" if hd else "text"
        if text and mo.get("rms_typical") is not None:
            row["rms"] = float(mo["rms_typical"])
        per.append(row)
    # a running head and a first line of body are two anchors: each page is compared with the pages held by the same anchor (a head the
    # page analysis missed, standing where the heads stand, counts as a head)
    heads = [r["top"] for r in per if r.get("kind") == "head"]
    if len(heads) >= 6:
        mh = statistics.median(heads)
        for r in per:
            if r.get("kind") == "text" and abs(r["top"] - mh) < HEAD_NEAR_MM:
                r["kind"] = "head"
    ref = {}
    for kind in ("head", "text"):
        v = [r["top"] for r in per if r.get("kind") == kind]
        if len(v) >= 6:
            ref[kind] = statistics.median(v)
    for r in per:
        r["dev"] = abs(r["top"] - ref[r["kind"]]) if r["top"] is not None and r["kind"] in ref else None
    tops = [r["top"] for r in per if r["top"] is not None]
    confs = [r["conf"] for r in per if r["conf"] is not None]
    rmss = [r["rms"] for r in per if r["rms"] is not None]
    top0 = statistics.median(tops) if tops else None
    book = {"conf": statistics.median(confs) if confs else None, "top_mm": top0, "rms": statistics.median(rmss) if rmss else None,
            "issues_per_page": 0.0}
    # cover, spine and back are photographed under other conditions than the pages (the book at the image border, another light): their
    # findings are listed, but they do not make a stretch of pages look worse
    is_page = {i: not p.key.endswith("_F") for i, p in enumerate(pages, 1)}
    by_page: dict[int, int] = {}
    for it in issues:
        if is_page.get(it.pos, True):
            by_page[it.pos] = by_page.get(it.pos, 0) + 1
    book["issues_per_page"] = sum(by_page.values()) / max(1, sum(is_page.values()))
    out = []
    for a, b, title in blocks(len(pages), chapters):
        rows = per[a - 1: b]
        c = [r["conf"] for r in rows if r["conf"] is not None]
        body = rows[1:] if title and len(rows) > 3 else rows            # the first page of a chapter starts lower or higher by design (a chapter title above the text)
        t = [r["dev"] if r["dev"] is not None else abs(r["top"] - top0) for r in body if r["top"] is not None] if top0 is not None else []
        r_ = [r["rms"] for r in rows if r["rms"] is not None]
        n_issues = sum(by_page.get(q, 0) for q in range(a, b + 1))
        blk = {"first": a, "last": b, "title": title, "pages": b - a + 1, "conf": statistics.mean(c) if c else None,
               "top_dev_mm": statistics.median(t) if t else None, "rms": statistics.median(r_) if r_ else None, "issues_per_page": n_issues / max(1, sum(is_page[q] for q in range(a, b + 1))), "flags": []}
        if blk["conf"] is not None and book["conf"] is not None and blk["conf"] < book["conf"] - CONF_GAP and len(c) >= 3:
            blk["flags"].append("read")
        front = a == 1 and b - a + 1 <= 12              # title, dedication and contents stand where the designer put them: no usual place to compare with
        if blk["top_dev_mm"] is not None and blk["top_dev_mm"] > TOP_GAP_MM and len(t) >= 3 and not front:
            blk["flags"].append("placed")
        if blk["rms"] is not None and book["rms"] is not None and blk["rms"] > max(RMS_MIN, RMS_FACTOR * book["rms"]) and len(r_) >= 3:
            blk["flags"].append("straightened")
        if blk["issues_per_page"] > ISSUE_FACTOR * book["issues_per_page"] + 0.3 and sum(is_page[q] for q in range(a, b + 1)) >= 3:
            blk["flags"].append("findings")
        out.append(blk)
    return {"book": book, "blocks": out}


FLAG_TEXT = {"read": "read less surely", "placed": "type area off its usual place", "straightened": "straightened less exactly", "findings": "more findings than elsewhere"}


def markdown(res: dict) -> list[str]:
    bk = res["book"]
    md = ["", "## Equal precision (every chapter is held to the same standard)", ""]
    if not res["blocks"]:
        return md + ["- nothing to compare"]
    md += ["| Pages | Chapter | Reading | Top offset (mm) | Line residual (px) | Findings per page | Note |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for b in res["blocks"]:
        f = lambda v, k: "-" if v is None else f"{v:.{k}f}"          # noqa: E731
        md.append(f"| {b['first']}-{b['last']} | {b['title'] or ''} | {f(None if b['conf'] is None else b['conf'] * 100, 0)} % | {f(b['top_dev_mm'], 1)} | {f(b['rms'], 1)} | "
                  f"{b['issues_per_page']:.1f} | {', '.join(FLAG_TEXT[x] for x in b['flags'])} |")
    odd = [b for b in res["blocks"] if b["flags"]]
    md += ["", f"- Book: reading {0 if bk['conf'] is None else bk['conf'] * 100:.0f} %, line residual {0 if bk['rms'] is None else bk['rms']:.1f} px, "
               f"{bk['issues_per_page']:.1f} findings per page; stretches that stand out: **{len(odd)}** of {len(res['blocks'])}"]
    return md


CODES = {"read": "uneven_read", "placed": "uneven_placed", "straightened": "uneven_straightened", "findings": "uneven_findings"}


def as_issues(res: dict, pages: list, project_root: Path, describe, Issue) -> list:
    """The stretches that stand out as findings of the check list (info: they are a hint where to look, not a defect of one page)."""
    bk, out = res["book"], []
    for b in res["blocks"]:
        for flag in b["flags"]:
            p = pages[b["first"] - 1]
            value = {"read": None if b["conf"] is None else round(b["conf"] * 100), "placed": None if b["top_dev_mm"] is None else round(b["top_dev_mm"], 1),
                     "straightened": None if b["rms"] is None else round(b["rms"], 1), "findings": round(b["issues_per_page"], 1)}[flag]
            ref = {"read": None if bk["conf"] is None else round(bk["conf"] * 100), "straightened": None if bk["rms"] is None else round(bk["rms"], 1),
                   "findings": round(bk["issues_per_page"], 1)}.get(flag)
            params = {"first": b["first"], "last": b["last"], "value": value, "book": ref}
            msg, act = describe(CODES[flag], params)
            out.append(Issue(b["first"], p.key, p.capture_id, "info", CODES[flag], msg, act, p.label, {"raw": str(Path(project_root) / p.file)}, params))
    return out


def save(root: Path, res: dict) -> None:
    (Path(root) / "cache" / "precision.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
