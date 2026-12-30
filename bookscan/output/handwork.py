"""What a file says about how its pictures came about: which pages were edited by hand, and for unaltered photo scans (imaging/unaltered.py) that nothing was, with
the pages for which that does not hold. Written into the PDFs, the quality report and the processing record."""
from __future__ import annotations

import json
import time
from pathlib import Path

LOG = "edits.jsonl"                                          # in the book: every change of a page made in the editor, with its time
WORDS = {"redact": "blacked out", "erase": "erased", "crop": "cropped", "picture": "marked as picture", "spots": "spots painted over", "recolor": "recoloured", "retype": "words set anew",
         "corners": "corners set", "tilt": "tilted", "bright": "brightness", "contrast": "contrast", "blackpt": "black point", "turn": "turned"}
CONTENT = ("redact", "erase", "crop", "spots", "recolor", "retype")                  # these change what the page shows, the others only how it lies and how light it is


def note(root: Path, key: str, before: dict | None, after: dict | None) -> None:
    """One line for every kind of edit that changed: when, which page, what it was and what it is."""
    before, after = before or {}, after or {}
    rows = [{"t": time.strftime("%Y-%m-%dT%H:%M:%S"), "page": key, "edit": k, "was": before.get(k), "now": after.get(k)} for k in WORDS if (before.get(k) or None) != (after.get(k) or None)]
    if rows:
        with open(Path(root) / LOG, "a", encoding="utf-8") as fh:
            fh.write("".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n" for r in rows))


def history(root: Path) -> list[dict]:
    out = []
    try:
        for line in (Path(root) / LOG).read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:                               # cut off by a crash
                continue
    except OSError:
        pass
    return out


def forget(root: Path, key: str) -> None:
    """A page blacked out for good: the lines about it may repeat its words."""
    f = Path(root) / LOG
    if f.is_file():
        kept = [r for r in history(root) if r.get("page") != key]
        f.write_text("".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n" for r in kept), encoding="utf-8")


def spans(positions: list[int]) -> str:
    """[3, 7, 8, 9] -> "3, 7-9" """
    out: list[list[int]] = []
    for n in sorted(positions):
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in out)


def edited(pages: list, kinds=CONTENT) -> str:
    """"erased: 3, 7; recoloured: 12", for the metadata; empty if nothing was."""
    found = {k: [i for i, p in enumerate(pages, 1) if (p.overrides or {}).get(k)] for k in kinds}
    return "; ".join(f"{WORDS[k]}: {spans(v)}" for k, v in found.items() if v)


def exceptions(pages: list, feats: dict) -> str:
    """The pages of an unaltered book for which the sentence does not hold, and why."""
    why: dict[str, list[int]] = {}
    for i, p in enumerate(pages, 1):
        ov, m = p.overrides or {}, (feats.get(p.key) or {}).get("measure") or {}
        if ov.get("redact"):
            why.setdefault("blacked out", []).append(i)
        if ov.get("stitch") or ov.get("stitch_into") or (m.get("shots") or 1) > 1 or (ov.get("mode") == "spine" and ov.get("glare_with")):
            why.setdefault("joined from several photographs", []).append(i)
        if (feats.get(p.key) or {}).get("spread"):
            why.setdefault("two pages of one photograph joined at the fold", []).append(i)
    captures = {p.capture_id for p in pages if (p.overrides or {}).get("mode") in ("foldout", "flap")}
    beside = [i for i, p in enumerate(pages, 1) if p.capture_id in captures and (p.overrides or {}).get("mode") not in ("foldout", "flap")]
    if beside:
        why["cut along a fold beside a flap or fold-out"] = beside
    return "; ".join(f"{k}: {spans(v)}" for k, v in why.items())


def statement(pages: list, feats: dict) -> str:
    but = exceptions(pages, feats)
    return ("Unaltered photo scan: every page is a photograph of the page, straightened and cropped, the light of the lamp evened out, exposure, white balance, contrast and sharpness adjusted. "
            "Nothing was removed, filled in, painted, recoloured or generated." + (f" Except pages - {but}." if but else ""))


def report_lines(project, pages: list, feats: dict) -> list[str]:
    if project.setting("unaltered"):
        left = edited(pages, [k for k in CONTENT if k != "redact"])
        return ["- " + statement(pages, feats)] + ([f"- Edits made by hand that were left out for this: pages - {left}"] if left else [])
    done = edited(pages)
    return [f"- Edited by hand: pages - {done}; the raw pictures are untouched"] if done else []
