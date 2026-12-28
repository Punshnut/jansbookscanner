"""Runs the recognisers over the pages of a book and keeps what they found: cache/science.json for the program and the
API, one CSV per table and one picture per formula beside the exports."""
from __future__ import annotations

import os
import json
import shutil
from pathlib import Path

import cv2

from ..core import progress as PG
from ..core.log import swallowed
from ..core import codeversion as CV
from ..core.memo import Memo, file_mark, key
from . import chemistry, formulas, tables
from . import formula_edits, table_edits
from .blocks import Block, inside, markdown, table_csv

VERSION = 1


def _tables_code() -> str:
    return CV.version(Path(tables.__file__), ["find"])


def _gray(flat: str, hocr):
    img = cv2.imread(str(flat), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return None
    _, _, w, h = hocr.page
    return img if (img.shape[1], img.shape[0]) == (w, h) else cv2.resize(img, (w, h), interpolation=cv2.INTER_CUBIC)


def analyse(pages: list, hocrs: dict, feats: dict, settings: dict, memo: Memo | None = None, root: Path | None = None) -> dict[str, list[Block]]:
    """pages in book order; may correct words in `hocrs`. Returns the blocks by page key, numbered through the book."""
    langs = settings.get("ocr_langs", "")
    how = formulas.engine() if settings.get("formulas", True) else None
    out: dict[str, list[Block]] = {}
    count = {"table": 0, "formula": 0}
    edits = table_edits.load(root) if root else []
    fedits = formula_edits.load(root) if root else []
    tables_code = _tables_code() if memo else ""

    def look(p):
        """Everything that needs only this page: the chemistry, the tables and the places that may hold a formula (pages do not depend on one another here)."""
        h, f = hocrs.get(p.key), feats.get(p.key)
        if h is None or not f or not f.get("flat") or f["measure"].get("mode") in ("fullbleed", "spread"):
            return None
        if settings.get("chemistry", True):
            chemistry.apply(h)
        own = memo.page(p.key) if memo else None
        gray, found = None, []
        if settings.get("tables", True):
            # most pages have no table: that they have none is remembered, and the picture is not opened again for it
            name = key("no_table", tables_code, file_mark(f["flat"]), langs, list(h.page), [list(w) for w in h.words]) if own is not None and Path(str(f["flat"])).is_file() else ""
            if not name or not own.get(name, lambda: 0):
                gray = _gray(f["flat"], h)
                if gray is None:
                    return None
                before = [tuple(w) for w in h.words]
                found = tables.find(p.key, gray, h, langs, own)
                if name and not found and before == [tuple(w) for w in h.words]:
                    own.put(name, 1)
        if settings.get("formulas", True):
            found += [b for b in formulas.candidates(p.key, h)
                      if not any(inside(t.box, (b.box[0] + b.box[2]) / 2, (b.box[1] + b.box[3]) / 2) for t in found)]
        return gray, found

    from concurrent.futures import ThreadPoolExecutor
    from ..core import governor as GV
    ahead = max(2, min(8, GV.allowed(os.cpu_count() or 4)))                 # the pages are looked at a few at a time (the picture work lets go of the interpreter lock); numbering and reading formulas stay in book order
    with ThreadPoolExecutor(ahead) as ex:
        queue: list = []
        nxt = 0
        for n, p in enumerate(pages):
            while nxt < len(pages) and len(queue) < 2 * ahead:
                queue.append(ex.submit(look, pages[nxt]))
                nxt += 1
            fut = queue.pop(0)
            PG.report("Tables and formulas", n, len(pages))
            h = hocrs.get(p.key)
            try:
                got = fut.result()
                if got is None:
                    continue
                gray, found = got
                for b in sorted(found, key=lambda b: b.box[1]):
                    if b.kind == "table" and edits:                           # a table corrected by hand keeps the correction
                        rows = table_edits.for_table(edits, p.key, [b.box[0] / h.page[2], b.box[1] / h.page[3], b.box[2] / h.page[2], b.box[3] / h.page[3]])
                        if rows:
                            b.rows, b.text = rows, " ".join(c for r in rows for c in r if c)
                    count[b.kind] += 1
                    b.number = count[b.kind]
                    if b.kind == "formula" and how and gray is None:
                        gray = _gray(feats[p.key]["flat"], h)
                    if b.kind == "formula" and how and gray is not None:
                        b.latex = formulas.read(b, gray, how, memo.page(p.key) if memo else None)
                    if b.kind == "formula" and fedits:                         # LaTeX typed by hand wins over the reading
                        typed = formula_edits.for_formula(fedits, p.key, [b.box[0] / h.page[2], b.box[1] / h.page[3], b.box[2] / h.page[2], b.box[3] / h.page[3]])
                        if typed:
                            b.latex = typed
                    out.setdefault(p.key, []).append(b)
            except Exception:  # noqa: BLE001
                swallowed("science.analyse")                     # one page that trips a recogniser never stops the export
    _join_across_pages(pages, hocrs, out)
    PG.report("Tables and formulas", len(pages), len(pages))
    return out


def _join_across_pages(pages: list, hocrs: dict, found: dict) -> None:
    """A table that runs over the foot of a page and goes on at the head of the next: the second part is marked as the
    continuation (joins = number of the first), the same number of columns and the place at the edges are the signs."""
    def tables_of(key):
        return [b for b in found.get(key, []) if b.kind == "table"]

    for a, b in zip(pages, pages[1:]):
        first, second = tables_of(a.key), tables_of(b.key)
        ha, hb = hocrs.get(a.key), hocrs.get(b.key)
        if not first or not second or ha is None or hb is None:
            continue
        tail = max(first, key=lambda t: t.box[3])
        head = min(second, key=lambda t: t.box[1])
        def width(t):
            return max(len(r) for r in t.rows)
        if tail.box[3] >= 0.8 * ha.page[3] and head.box[1] <= 0.25 * hb.page[3] and width(tail) == width(head) and not head.joins:
            head.joins = tail.joins or tail.number           # a table over three pages stays one


def write(root: Path, pdf_dir: Path, name: str, found: dict, pages: list, hocrs: dict, feats: dict, labels: dict) -> dict:
    """<name>_tables.md with <name>_tables/*.csv, <name>_formulas.md with <name>_formulas/*.png, cache/science.json. Returns the output files."""
    outputs, rows = {}, []
    folders = {"table": pdf_dir / f"{name}_tables", "formula": pdf_dir / f"{name}_formulas"}
    for folder in folders.values():
        shutil.rmtree(folder, ignore_errors=True)
    listing, table_list = [], []
    whole: dict[int, Block] = {}              # the first part of a table that goes on over the page: with all its rows
    last_page: dict[int, str] = {}
    for p in pages:
        for b in found.get(p.key, []):
            if b.kind == "table" and b.joins and b.joins in whole:
                more = b.rows[1:] if b.rows and whole[b.joins].rows and b.rows[0] == whole[b.joins].rows[0] else b.rows    # a repeated head line
                whole[b.joins] = Block(**{**whole[b.joins].to_dict(), "rows": whole[b.joins].rows + more})
                last_page[b.joins] = labels.get(p.key, "-")
            elif b.kind == "table":
                whole[b.number] = b
    first_page = {}
    for p in pages:
        for b in found.get(p.key, []):
            folder = folders[b.kind]
            folder.mkdir(parents=True, exist_ok=True)
            if b.kind == "table":
                if b.joins and b.joins in whole:               # its rows are in the table it goes on from: only recorded
                    rows.append({**b.to_dict(), "label": labels.get(p.key, ""), "size": list(hocrs[p.key].page[2:]) if p.key in hocrs else None})
                    continue
                first_page[b.number] = labels.get(p.key, "-")
                whole_b = whole.get(b.number, b)
                span = first_page[b.number] + (f"-{last_page[b.number]}" if b.number in last_page else "")
                (folder / f"table{b.number:03d}.csv").write_text(table_csv(whole_b), encoding="utf-8")
                table_list.append(f"## Table {b.number}, page {span}\n\n[{folder.name}/table{b.number:03d}.csv]({folder.name}/table{b.number:03d}.csv)\n\n{markdown(whole_b)}\n")
            else:
                gray = _gray(feats[p.key]["flat"], hocrs[p.key])
                if gray is not None:
                    cv2.imwrite(str(folder / f"formula{b.number:03d}.png"), formulas.picture(gray, b.box))
                    b.image = f"{folder.name}/formula{b.number:03d}.png"
                listing.append(f"## Formula {b.number}{' ' + b.tag if b.tag else ''}, page {labels.get(p.key, '-')}\n\n{markdown(b)}\n")
            rows.append({**b.to_dict(), "label": labels.get(p.key, ""), "size": list(hocrs[p.key].page[2:]) if p.key in hocrs else None})
    if table_list:
        outputs["tables"] = pdf_dir / f"{name}_tables.md"
        outputs["tables"].write_text("# Tables\n\n" + "\n".join(table_list), encoding="utf-8")
    if listing:
        outputs["formulas"] = pdf_dir / f"{name}_formulas.md"
        outputs["formulas"].write_text("# Formulas\n\n" + "\n".join(listing), encoding="utf-8")
    (root / "cache" / "science.json").write_text(json.dumps({"version": VERSION, "blocks": rows}, ensure_ascii=False), encoding="utf-8")
    return outputs


def saved(root: Path) -> list[dict]:
    """What the last export found (empty before the first one)."""
    try:
        return json.loads((Path(root) / "cache" / "science.json").read_text(encoding="utf-8"))["blocks"]
    except (OSError, ValueError, KeyError):
        return []


def search_words(found: dict, hocrs: dict):
    """The LaTeX of a formula goes into the hidden text of the PDF at its place, so that it can be searched and copied."""
    for key, blocks in found.items():
        for b in blocks:
            if b.kind == "formula" and b.latex:
                x0, y0 = int(b.box[0]), int(b.box[1])
                size = max(12, int(hocrs[key].page[3] * 0.01))
                hocrs[key].words.append((b.latex, 100, x0, y0, x0 + size * len(b.latex) // 3, y0 + size))
