"""A block of scientific content on a page, its place in the full text and its files."""
from __future__ import annotations

import copy
import csv
import io
import re
from dataclasses import asdict, dataclass, field


@dataclass
class Block:
    kind: str                     # "table" | "formula" | "qr"
    page: str                     # page key
    box: tuple                    # on the recognised page (hOCR coordinates): x0, y0, x1, y1
    rows: list = field(default_factory=list)      # table: cells row by row
    text: str = ""                # what the text recognition read there
    latex: str = ""               # formula: from an engine, if one is set up
    tag: str = ""                 # the number the book gives it, such as "(3.14)"
    number: int = 0               # counted through the book, by kind
    image: str = ""               # formula: file name of its picture, relative to the export folder
    joins: int = 0                # table: the number of the table on the page before that this one goes on from

    def to_dict(self) -> dict:
        return asdict(self)


def inside(box, x: float, y: float) -> bool:
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


LINK = re.compile(r"^(https?://|mailto:|tel:)\S+$", re.I)


def clickable(text: str) -> bool:
    """An address a reader can follow: web, mail or phone. Other contents of a QR code are text."""
    return bool(LINK.match(text.strip()))


def _cell(text: str) -> str:
    return text.replace("|", "\\|").strip()


def markdown(block: Block) -> str:
    if block.kind == "qr":
        t = block.text.strip().replace("\n", " ")
        return f"QR code: <{t}>" if clickable(t) else f"QR code: {t}"
    if block.kind == "table":
        width = max(len(r) for r in block.rows)
        rows = [[_cell(c) for c in r] + [""] * (width - len(r)) for r in block.rows]
        head = "| " + " | ".join(rows[0]) + " |"
        return "\n".join([head, "|" + " --- |" * width] + ["| " + " | ".join(r) + " |" for r in rows[1:]])
    if block.latex:
        return f"$$ {block.latex}{' ' + chr(92) + 'tag{' + block.tag.strip('()') + '}' if block.tag else ''} $$"
    title = f"> **Formula {block.number}**{' ' + block.tag if block.tag else ''}"
    lines = [title] + ([f"> ![Formula {block.number}]({block.image})"] if block.image else []) + [f"> {block.text}"]
    return "  \n".join(lines)


def table_csv(block: Block) -> str:
    out = io.StringIO()
    csv.writer(out).writerows(block.rows)
    return out.getvalue()


def without(hocr, found: list[Block]):
    """The page as running text sees it: without the lines that stand in a table or a formula."""
    if not found:
        return hocr
    out = copy.copy(hocr)

    def stays(line):
        x0, y0, x1, y1 = line["bbox"]
        return not any(inside(b.box, (x0 + x1) / 2, (y0 + y1) / 2) for b in found)

    out.lines = [line for line in hocr.lines if stays(line)]
    return out


def insert(paragraphs: list[dict], found: list[Block]) -> list[dict]:
    """Puts each block before the first paragraph that starts below its upper edge."""
    out = list(paragraphs)
    for b in found:
        entry = {"text": markdown(b), "kind": "figure", "lines": 2, "indent": False, "y": b.box[1], "obj": b}       # "figure": taken over as it is
        at = next((i for i, p in enumerate(out) if p["kind"] != "running" and p.get("y", 0) > b.box[1]), len(out))
        out.insert(at, entry)
    return out
