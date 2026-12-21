"""Runs the recognisers over the pages of a book and keeps what they found: cache/science.json for the program and the
API, one CSV per table and one picture per formula beside the exports."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import cv2

from ..core import progress as PG
from ..core.log import swallowed
from ..core.memo import Memo
from . import chemistry, formulas, tables
from .blocks import Block, inside, markdown, table_csv

VERSION = 1


def _gray(flat: str, hocr):
    img = cv2.imread(str(flat), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return None
    _, _, w, h = hocr.page
    return img if (img.shape[1], img.shape[0]) == (w, h) else cv2.resize(img, (w, h), interpolation=cv2.INTER_CUBIC)


def analyse(pages: list, hocrs: dict, feats: dict, settings: dict, memo: Memo | None = None) -> dict[str, list[Block]]:
    """pages in book order; may correct words in `hocrs`. Returns the blocks by page key, numbered through the book."""
    langs = settings.get("ocr_langs", "")
    how = formulas.engine() if settings.get("formulas", True) else None
    out: dict[str, list[Block]] = {}
    count = {"table": 0, "formula": 0}
    for n, p in enumerate(pages):
        PG.report("Tables and formulas", n, len(pages))
        h, f = hocrs.get(p.key), feats.get(p.key)
        if h is None or not f or not f.get("flat") or f["measure"].get("mode") in ("fullbleed", "spread"):
            continue
        try:
            if settings.get("chemistry", True):
                chemistry.apply(h)
            gray = _gray(f["flat"], h)
            if gray is None:
                continue
            found = tables.find(p.key, gray, h, langs, memo) if settings.get("tables", True) else []
            if settings.get("formulas", True):
                found += [b for b in formulas.candidates(p.key, h)
                          if not any(inside(t.box, (b.box[0] + b.box[2]) / 2, (b.box[1] + b.box[3]) / 2) for t in found)]
            for b in sorted(found, key=lambda b: b.box[1]):
                count[b.kind] += 1
                b.number = count[b.kind]
                if b.kind == "formula" and how:
                    b.latex = formulas.read(b, gray, how, memo)
                out.setdefault(p.key, []).append(b)
        except Exception:  # noqa: BLE001
            swallowed("science.analyse")                     # one page that trips a recogniser never stops the export
    PG.report("Tables and formulas", len(pages), len(pages))
    return out


def write(root: Path, pdf_dir: Path, name: str, found: dict, pages: list, hocrs: dict, feats: dict, labels: dict) -> dict:
    """<name>_tables.md with <name>_tables/*.csv, <name>_formulas.md with <name>_formulas/*.png, cache/science.json. Returns the output files."""
    outputs, rows = {}, []
    folders = {"table": pdf_dir / f"{name}_tables", "formula": pdf_dir / f"{name}_formulas"}
    for folder in folders.values():
        shutil.rmtree(folder, ignore_errors=True)
    listing, table_list = [], []
    for p in pages:
        for b in found.get(p.key, []):
            folder = folders[b.kind]
            folder.mkdir(parents=True, exist_ok=True)
            if b.kind == "table":
                (folder / f"table{b.number:03d}.csv").write_text(table_csv(b), encoding="utf-8")
                table_list.append(f"## Table {b.number}, page {labels.get(p.key, '-')}\n\n[{folder.name}/table{b.number:03d}.csv]({folder.name}/table{b.number:03d}.csv)\n\n{markdown(b)}\n")
            else:
                gray = _gray(feats[p.key]["flat"], hocrs[p.key])
                if gray is not None:
                    cv2.imwrite(str(folder / f"formula{b.number:03d}.png"), formulas.picture(gray, b.box))
                    b.image = f"{folder.name}/formula{b.number:03d}.png"
                listing.append(f"## Formula {b.number}{' ' + b.tag if b.tag else ''}, page {labels.get(p.key, '-')}\n\n{markdown(b)}\n")
            rows.append({**b.to_dict(), "label": labels.get(p.key, "")})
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
