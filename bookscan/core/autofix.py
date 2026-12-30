"""What jbs settles by itself, and says so only once, in one place.

A note that needs nothing from the user (jbs already did what there was to do) is not a finding: it does not count in the check, does not
stand in the list of warnings and does not ask for a look. It is written to cache/autofix.json with what was done, so that nothing happens
unseen: the quality report counts them and the "Shots" window of the export tab lists them.

Changes to the book itself have a way back of their own (the survey of the shots, `jbs repair --undo`); this module only holds the
notes that changed nothing the user could want back.
"""
from __future__ import annotations

import json
from pathlib import Path

LIGHT_TOLERANCE = 0.06        # paper brightness within this share of the book's: the tones are evened out anyway

# code -> what was done about it
DONE = {
    "gutter_corrected": "the gutter was found wrongly at first; the other variant was tried and taken",
    "fragments_removed": "stray bits outside the print were wiped",
    "fullbleed_auto": "a page printed up to its edges was recognised and left without border cleanup",
    "spread_auto": "a double page was recognised and kept as one wide picture",
    "stitched": "several captures of one page were stitched",
}


def why(code: str, severity: str, params: dict) -> str | None:
    """What jbs did about this note, or None when somebody has to look."""
    if code in DONE and severity == "info":
        return DONE[code]
    if code == "fragments_left" and severity == "info":
        return "a printed head or foot band, not an object: it stays"
    if code == "size_deviates" and params.get("same_type_area"):
        return "the page is placed by its type area, which has the usual size; the size of the sheet does not change the result"
    if code == "cropped" and params.get("margin_ok"):
        return "the print lies well inside the picture; only blank margin is missing at the border"
    if code == "few_lines" and params.get("lines_ok"):
        return "few lines are normal on this page (chapter opener) or all page edges were found, so the straightening does not depend on the lines"
    if code == "text_compressed" and params.get("letters_ok"):
        return "the words beside the fold were compared with the others: their letters have the usual width"
    if code == "print_removed" and params.get("outside"):
        return "what was taken away lay outside the type area (the neighbouring page, the mat, the edge of the sheet); the text is untouched"
    if code == "large_removal" and float(params.get("pct") or 0) < 1.0:
        return "a large area looked like an object (a hand or a picture), was left as photographed, and no print lies under it"
    if code == "light_changed":
        b, ref = float(params.get("b") or 0), float(params.get("ref") or 0)
        if ref and abs(b - ref) / ref < LIGHT_TOLERANCE:
            return "the paper tone differs by less than 6 %: the tones are evened out over the book"
    return None


def split(issues: list) -> tuple[list, list[dict]]:
    """(findings that need a look, notes jbs settled by itself)."""
    shown, notes = [], []
    for i in issues:
        w = why(i.code, i.severity, i.params)
        if w is None:
            shown.append(i)
        else:
            notes.append({"code": i.code, "pos": i.pos, "key": i.key, "what": w, "message": i.message})
    return shown, notes


_PENDING: dict[str, list[dict]] = {}       # notes made before the check runs (the fold re-read), by project folder


def remember(project, note: dict) -> None:
    _PENDING.setdefault(str(project.root), []).append(note)


def save(project, notes: list[dict]) -> None:
    notes = notes + _PENDING.pop(str(project.root), [])
    try:
        (Path(project.root) / "cache" / "autofix.json").write_text(json.dumps(notes, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass


def load(root: Path) -> list[dict]:
    try:
        return json.loads((Path(root) / "cache" / "autofix.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def summary(root: Path) -> list[dict]:
    """By kind: {code, what, count, pages (the first few positions)}, the most frequent first."""
    by: dict[str, dict] = {}
    for n in load(root):
        e = by.setdefault(n["code"], {"code": n["code"], "what": n["what"], "count": 0, "pages": []})
        e["count"] += 1
        if len(e["pages"]) < 8:
            e["pages"].append(n["pos"])
    return sorted(by.values(), key=lambda e: -e["count"])


def lines(root: Path) -> list[str]:
    """For the quality report."""
    s = summary(root)
    if not s:
        return []
    total = sum(e["count"] for e in s)
    return [f"- Handled by itself ({total} notes, not counted as findings): " + "; ".join(f"{e['count']}x {e['what']}" for e in s[:6])]
