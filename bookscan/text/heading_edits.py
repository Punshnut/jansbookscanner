"""Corrections to the headings that were found: a heading that is none ("drop"), another depth ("level"), a line that is a heading after all ("add": text -> depth), kept over exports in
`heading_edits.json` of the project. The key is the text of the heading as the export wrote it."""
from __future__ import annotations

import json
from pathlib import Path

FILE = "heading_edits.json"


def load(root: Path) -> dict:
    try:
        d = json.loads((Path(root) / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    add = {str(k).strip(): int(v) for k, v in (d.get("add") or {}).items() if str(k).strip() and str(v).isdigit() and 1 <= int(v) <= 5}
    return {"add": add, "drop": [str(x) for x in d.get("drop", [])], "level": {str(k): int(v) for k, v in (d.get("level") or {}).items() if str(v).isdigit() and 1 <= int(v) <= 5}}


def save(root: Path, edits: dict) -> None:
    f = Path(root) / FILE
    if not edits.get("drop") and not edits.get("level") and not edits.get("add"):
        f.unlink(missing_ok=True)
        return
    f.write_text(json.dumps(edits, ensure_ascii=False, indent=1), encoding="utf-8")


def apply(pg: list, edits: dict) -> list:
    """The edits on pages [(folio, paragraphs)]: dropped headings are text again, others get their depth."""
    if not edits or not (edits.get("drop") or edits.get("level") or edits.get("add")):
        return pg
    add = {" ".join(k.split()): v for k, v in (edits.get("add") or {}).items()}
    out = []
    for label, paras in pg:
        new = []
        for p in paras:
            if p["kind"] == "body" and " ".join(p["text"].split()) in add:       # a line the user named: it is a heading of this depth
                p = {**p, "kind": "heading", "level": add[" ".join(p["text"].split())]}
            elif p["kind"] == "heading":
                if p["text"] in edits["drop"]:
                    p = {**p, "kind": "body"}
                elif p["text"] in edits["level"]:
                    p = {**p, "level": edits["level"][p["text"]]}
            new.append(p)
        out.append((label, new))
    return out
