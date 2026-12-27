"""Reading across scans: a book scanned twice (two projects of one group, see core/scans.py) is read twice. A word that one reading
is unsure of is taken from the other reading of the same page when that one is clearly surer.

The pages of two scans are matched by the rare words they share (page numbers and labels differ between scans and are not needed);
the words of a matched page are lined up with difflib and only one-to-one differences are looked at."""
from __future__ import annotations

from difflib import SequenceMatcher
from pathlib import Path

from .ocr import _tok, parse_hocr

RARE = 5            # words of this many letters or more are used to find the same page in the other scan
MANY = 3            # a word that stands on more than this many pages of the other scan tells nothing about the page
SHARE = 0.4         # of the rare words of a page that must stand on the page it is matched with
UNSURE = 85         # confidence below which a reading may be replaced
BETTER = 12         # by how much the other reading must be surer
SURE = 80           # and at least this sure


def tokens(h) -> list[str]:
    return [_tok(w[0]) for w in h.words]


def match(mine: dict, other: dict) -> dict[str, str]:
    """{page key of this scan: page key of the other scan} for the pages that are the same page. Both: {page key: parsed hOCR}."""
    index: dict[str, set[str]] = {}
    for key, h in other.items():
        for t in {t for t in tokens(h) if len(t) >= RARE}:
            index.setdefault(t, set()).add(key)
    out: dict[str, str] = {}
    for key, h in mine.items():
        rare = {t for t in tokens(h) if len(t) >= RARE}
        if len(rare) < 8:
            continue
        votes: dict[str, int] = {}
        for t in rare:
            pages = index.get(t, ())
            if 0 < len(pages) <= MANY:
                for k in pages:
                    votes[k] = votes.get(k, 0) + 1
        if votes:
            best = max(votes, key=votes.get)
            if votes[best] >= SHARE * len(rare):
                out[key] = best
    return out


def improve(h, other) -> int:
    """Words of h that the other reading of the same page has surer: put in place (h.words and h.lines). Returns how many."""
    a, b = tokens(h), tokens(other)
    swaps: dict[int, tuple[str, float]] = {}
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag != "replace" or i2 - i1 != j2 - j1:
            continue
        for i, j in zip(range(i1, i2), range(j1, j2)):
            mine, theirs = h.words[i], other.words[j]
            if a[i] and b[j] and mine[1] < UNSURE and theirs[1] >= SURE and theirs[1] >= mine[1] + BETTER:
                swaps[i] = (theirs[0], theirs[1])
    if not swaps:
        return 0
    idx = 0
    for line in h.lines:
        for wi in range(len(line["words"])):
            if idx in swaps and idx < len(h.words):
                text, conf = swaps[idx]
                line["words"][wi] = text
                h.words[idx] = (text, conf, *h.words[idx][2:])
                if line.get("confs") and wi < len(line["confs"]):
                    line["confs"][wi] = conf
            idx += 1
    return len(swaps)


def others(project) -> dict[str, Path]:
    """The text caches (cache/ocr) of the other scans of this book that have been read, by project name."""
    from ..core import places, scans
    names = {m["name"] for m in scans.members(project)} - {project.name}
    return {d.name: d / "cache" / "ocr" for d in places.projects() if d.name in names and (d / "cache" / "ocr").is_dir()}


PAIRS = "scan_pairs.json"


def pairs_of(root: Path, key: str) -> list[dict]:
    """[{name, key}]: where the page `key` of the project at `root` stands in the other scans of the book (as found by the last export)."""
    import json
    try:
        data = json.loads((Path(root) / "cache" / PAIRS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [{"name": n, "key": m[key]} for n, m in data.items() if key in m]


def read_across(project, hocrs: dict) -> int:
    """Improve the readings of this scan from the other scans of the book (nothing if there are none). Returns the number of words changed."""
    import json
    total, pairs = 0, {}
    for name, folder in others(project).items():
        theirs = {}
        for f in folder.glob("*.hocr"):
            try:
                theirs[f.stem] = parse_hocr(f)
            except Exception:  # noqa: BLE001 - a page that cannot be read is no help
                continue
        pairs[name] = match(hocrs, theirs)
        for key, k2 in pairs[name].items():
            total += improve(hocrs[key], theirs[k2])
    try:
        (project.root / "cache" / PAIRS).write_text(json.dumps(pairs), encoding="utf-8")
    except OSError:
        pass
    return total
