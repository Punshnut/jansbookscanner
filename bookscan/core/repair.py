"""Check and repair: small, independent repairers look at the book and say what they would change.

Every repairer has a finder (what is wrong, how sure is it) and an applier (which also says how to take the change back).
A run has three steps: plan (changes nothing), apply (the chosen findings; the sure ones by themselves in "auto" mode,
all of them only on request in "ask" mode) and undo (every applied run is written to a journal).
What the changes leave out of date follows from output/stale.py, so the next export can be limited to that."""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2

from . import progress as PG
from .project import NAMED, is_extra, is_named

JOURNAL = Path("cache") / "repair" / "journal.json"
KEEP_RUNS = 20
SPECIAL = NAMED                                          # pages whose "label" is a name, not a number


@dataclass
class Finding:
    id: str                       # the same on every look at the same state, so that a choice can be applied later
    fixer: str
    title: str                    # one line: what (a template with {placeholders})
    detail: str                   # one line: why / before -> after (a template)
    positions: list[int] = field(default_factory=list)
    certain: bool = False         # sure enough to be applied without asking (in "auto" mode)
    affects: list[str] = field(default_factory=list)
    data: dict = field(default_factory=dict)
    params: dict = field(default_factory=dict)      # fills the {placeholders} of title and detail (the interface translates the templates)

    def public(self) -> dict:
        d = asdict(self)
        d["text"], d["why"] = self.title.format(**self.params), self.detail.format(**self.params)
        return d


def _numeric(pg) -> int | None:
    """The printed number of a page when it is a number the book can lean on."""
    if pg.label and pg.label.isdigit() and ((pg.label_conf or 0) >= 0.9 or (pg.overrides or {}).get("label")):
        return int(pg.label)
    return None


def _special(pg) -> bool:
    return (pg.overrides or {}).get("mode") in SPECIAL or is_named(pg.label)


# ---------------------------------------------------------------- the repairers

def find_labels(p) -> list[Finding]:
    """A page number that is no sure number ("x", "i", "v", a year) between numbers that run on evenly: the number the
    run gives is proposed. Sure when numbers stand on both sides and agree on the count; a lone neighbour only proposes."""
    place = {q.key: i for i, q in enumerate(p.pages(), 1)}
    pages = [q for q in p.pages() if not is_extra(q)]              # a fold-out between two pages is not counted
    nums = [None if _special(q) else _numeric(q) for q in pages]
    out = []
    for i, pg in enumerate(pages):
        if nums[i] is not None or not pg.label or (pg.overrides or {}).get("label") or _special(pg):
            continue
        if pg.label.isdigit() and int(pg.label) <= 2 * len(pages) + 20:
            continue                                            # a plausible number the reader was unsure of: the book may really jump here
        jb = next((j for j in range(i - 1, -1, -1) if nums[j] is not None), None)
        ja = next((j for j in range(i + 1, len(pages)) if nums[j] is not None), None)
        if jb is None:
            continue
        want = nums[jb] + (i - jb)
        if pg.label == str(want):
            continue
        sure = ja is not None and nums[ja] - nums[jb] == ja - jb
        out.append(Finding(f"labels:{pg.key}", "labels", "Page number at place {n}: {old} -> {new}",
                           "between {a} and {b}" if ja is not None else "after {a}", [place[pg.key]], sure, ["labels"],
                           {"page": pg.id, "old": pg.label, "new": str(want)}, {"n": place[pg.key], "old": pg.label, "new": want, "a": nums[jb], "b": nums[ja] if ja is not None else ""}))
    return out


def apply_labels(p, f: Finding) -> dict:
    pg = next(q for q in p.pages() if q.id == f.data["page"])
    ov = dict(pg.overrides or {})
    undo = {"page": pg.id, "had": ov.get("label")}
    ov["label"] = f.data["new"]
    p.update_page(pg.id, overrides=ov)
    return undo


def undo_labels(p, u: dict):
    pg = next(q for q in p.pages() if q.id == u["page"])
    ov = dict(pg.overrides or {})
    ov.pop("label", None) if u["had"] is None else ov.__setitem__("label", u["had"])
    p.update_page(pg.id, overrides=ov)


def find_runs(p) -> list[Finding]:
    """A stretch of page numbers that counts on by itself but from the wrong number (one misread number, the rest filled in
    from it): after a sure number the numbers jump back, run on evenly and then meet the next sure number only after a gap
    that is far too big. Moved onto the sure number before it, the stretch leaves only the few pages that really are
    missing. This changes many numbers at once, so it is only ever proposed."""
    place = {q.key: i for i, q in enumerate(p.pages(), 1)}
    pages = [q for q in p.pages() if not is_extra(q)]
    sure = [None if _special(q) else _numeric(q) for q in pages]
    out, i, n = [], 0, len(pages)
    while i < n:
        if sure[i] is not None or not (pages[i].label or "").isdigit() or (pages[i].overrides or {}).get("label") or _special(pages[i]):
            i += 1
            continue
        j = i                                                  # the stretch of unsure numbers that follow each other by one
        while j + 1 < n and sure[j + 1] is None and (pages[j + 1].label or "").isdigit() and int(pages[j + 1].label) == int(pages[j].label) + 1 \
                and not (pages[j + 1].overrides or {}).get("label") and not _special(pages[j + 1]):
            j += 1
        jb = next((k for k in range(i - 1, -1, -1) if sure[k] is not None), None)
        ja = next((k for k in range(j + 1, n) if sure[k] is not None), None)
        if jb is not None and ja is not None and j - i + 1 >= 6:
            first = sure[jb] + (i - jb)
            missing = sure[ja] - (sure[jb] + (ja - jb))
            if int(pages[i].label) != first and 0 <= missing <= 8 and sure[ja] > sure[jb]:
                new = {pages[k].id: str(sure[jb] + (k - jb)) for k in range(i, j + 1)}
                out.append(Finding(f"runs:{pages[i].key}", "runs", "Page numbers at places {a}-{b} count on from the wrong number: {old}-{old2} -> {new}-{new2}",
                                   "after {x} the next sure number is {y}: {m} pages are missing there, not more", [place[pages[k].key] for k in range(i, j + 1)], False, ["labels"],
                                   {"labels": new, "old": {pages[k].id: pages[k].label for k in range(i, j + 1)}},
                                   {"a": place[pages[i].key], "b": place[pages[j].key], "old": pages[i].label, "old2": pages[j].label, "new": first, "new2": first + (j - i),
                                    "x": sure[jb], "y": sure[ja], "m": missing}))
        i = j + 1
    return out


def apply_runs(p, f: Finding) -> dict:
    byid = {q.id: q for q in p.pages()}
    undo = []
    for pid, new in f.data["labels"].items():
        pid = int(pid)
        ov = dict(byid[pid].overrides or {})
        undo.append({"page": pid, "had": ov.get("label")})
        ov["label"] = new
        p.update_page(pid, overrides=ov)
    return {"pages": undo}


def undo_runs(p, u: dict):
    for x in u["pages"]:
        undo_labels(p, x)


def _verdict(p, new: int, old: int) -> dict:
    """Which shot stays, which goes to the bin (the panel shows both pictures); nothing when it cannot be told."""
    try:
        from ..capture import fill
        return fill.verdict_of_pair(p, new, old)
    except Exception:  # noqa: BLE001
        return {}


def find_doubles(p) -> list[Finding]:
    """The same printed numbers on two captures and the same picture: one of them is a shot too many. Only a picture
    that agrees makes it sure; a number alone (it may be misread) makes nothing."""
    from ..capture import fill
    from ..capture.identity import SURE
    pages = p.pages()
    seen: dict[tuple, int] = {}
    where = {cid: [i + 1 for i, q in enumerate(pages) if q.capture_id == cid] for cid in dict.fromkeys(q.capture_id for q in pages)}
    out = []
    for cid in where:
        mine = [q for q in pages if q.capture_id == cid and _numeric(q) is not None and not _special(q)]
        if not mine:
            continue
        numbers = {q.part: _numeric(q) for q in mine}
        key = tuple(sorted(numbers.values()))
        if key not in seen:
            seen[key] = cid
            continue
        other = seen[key]
        if fill.same_print(p, cid, other) < SURE:
            continue
        out.append(Finding(f"doubles:{cid}:{other}", "doubles", "Pages {pages} were captured twice",
                           "places {a} and {b}: the better picture stays, the other goes to the trash",
                           where[other] + where[cid], True, ["pages", "labels", "order"], {"capture": cid, "other": other, "numbers": numbers, **_verdict(p, cid, other)},
                           {"pages": f"{key[0]}-{key[-1]}" if key[0] != key[-1] else str(key[0]), "a": where[other][0], "b": where[cid][0]}))
    return out


REPEAT = 0.30           # share of image features found again at consistent places: the same pages photographed twice (other pages stay below 0.1)
REPEAT_MAX_SHARE = 0.15  # more than this share of the captures found twice: nothing is done by itself, the repairer only asks
REPEAT_NEAR = 8         # a second shot lies within this many captures of the first


TEXT_SHARE, TEXT_WORDS, TEXT_OTHER = 0.7, 60, 0.12     # the text of two shots: this share of the words in common, at least this many words each


_WORDS: dict = {}          # (file, size, time) -> the words of a page: every page is compared with a few others, and reading the hOCR is the slow part


def _page_words(p, q) -> set[str]:
    """The longer words of a page as the text recognition read it (empty if it has not been read yet)."""
    from ..text import ocr as O
    f = p.root / "cache" / "ocr" / f"{q.key}.hocr"
    try:
        st = f.stat()
    except OSError:
        return set()
    key = (str(f), st.st_size, st.st_mtime_ns)
    hit = _WORDS.get(key)
    if hit is not None:
        return hit
    try:
        h = O.parse_hocr(f)
    except OSError:
        return set()
    words = {w[0].lower() for w in h.words if len(w[0]) > 3} if h else set()
    if len(_WORDS) > 1500:
        _WORDS.clear()
    _WORDS[key] = words
    return words


def same_text(p, pages, a: int, b: int) -> bool:
    """Whether every page of capture `a` reads like the page at the same side of capture `b` (one side clearly, the other not contradicting). Does not need the pictures to agree:
    a second shot that is tilted or badly straightened still carries the same words."""
    qa = {q.part: q for q in pages if q.capture_id == a}
    qb = {q.part: q for q in pages if q.capture_id == b}
    if not qa or set(qa) != set(qb):
        return False
    shares = []
    for part, q in qa.items():
        x, y = _page_words(p, q), _page_words(p, qb[part])
        shares.append(len(x & y) / len(x | y) if min(len(x), len(y)) >= TEXT_WORDS else 0.0)
    # one side reads clearly the same; the other may be badly straightened in the second shot, it only must not contradict (little in common is fine, none is not)
    return max(shares) >= TEXT_SHARE and min(shares) >= TEXT_OTHER


def find_repeats(p) -> list[Finding]:
    """The same pages photographed twice in a row, also where no page number is read (front matter, blank pages, drawings): the pictures
    agree clearly and the shots lie close to each other. Sure, because the better shot stays and the other is only put into the bin."""
    from ..capture import fill
    from ..capture.identity import FingerprintStore, fingerprint, half_repeat, match, other_view
    pages = [q for q in p.pages() if not _special(q)]
    order: list[int] = []
    parts: dict[int, list] = {}
    for q in pages:
        if q.capture_id not in parts:
            order.append(q.capture_id)
        parts.setdefault(q.capture_id, []).append(q.part)
    store, infos = FingerprintStore(p.root), fill._infos(p)
    numbered = {(f.data["capture"], f.data["other"]) for f in find_doubles(p)}            # pairs with the same numbers: the doubles repairer's
    where = {cid: [i + 1 for i, q in enumerate(p.pages()) if q.capture_id == cid] for cid in order}
    out, gone = [], set()
    for n, cid in enumerate(order):
        if PG.stopped():                                            # minutes in a long book the first time: what is compared is kept, then the job ends
            store.flush()
        PG.checkpoint()
        for other in order[max(0, n - REPEAT_NEAR): n]:
            if other in gone or parts[other] != parts[cid] or (cid, other) in numbered:
                continue
            for c in (cid, other):
                if store.get(c) is None:
                    file = next((q.file for q in pages if q.capture_id == c), None)
                    img = cv2.imread(str(p.root / file)) if file else None
                    if img is not None:
                        store.put(c, fingerprint(img))
            a, b = store.get(cid), store.get(other)
            score = store.pair(cid, other, a, b)
            by_text = not (a and b and score >= REPEAT)
            if not by_text and (half_repeat(a, b) or half_repeat(b, a)):
                continue                                                    # one page of the shot is the same, the other is not: a page would be lost
            if by_text and not same_text(p, pages, cid, other):
                continue
            cov = lambda c: ((infos.get(c) or {}).get("report") or {}).get("coverage")           # noqa: E731
            if other_view(cov(cid), cov(other)):
                continue                                                    # an unfolded flap is not a second shot
            gone.add(cid)
            out.append(Finding(f"repeats:{cid}:{other}", "repeats", "Capture {a} shows the same pages as capture {b}",
                               "places {pa} and {pb}: the sharper picture stays, the other goes to the bin (it can be taken back)",
                               where[other] + where[cid], True, ["pages", "labels", "order"], {"capture": cid, "other": other, "text": by_text, **_verdict(p, cid, other)},
                               {"a": cid, "b": other, "pa": where[other][0], "pb": where[cid][0]}))
            break
    store.flush()
    if len(out) > max(5, REPEAT_MAX_SHARE * len(order)):
        for f_ in out:                                                  # this many at once is more likely a mistake of the matching than 'a shot too many'
            f_.certain = False
    return out


def apply_repeats(p, f: Finding) -> dict:
    from ..capture import fill
    kept = fill.settle_pair(p, f.data["capture"], {}, f.data["other"], by_text=bool(f.data.get("text")))
    if not kept:
        raise ValueError("The two pictures are no longer the same - nothing was removed")
    return {"restore": kept[1]}


def apply_doubles(p, f: Finding) -> dict:
    from ..capture import fill
    kept = fill.settle_pair(p, f.data["capture"], f.data["numbers"], f.data["other"])
    if not kept:
        raise ValueError("The two pictures are no longer the same - nothing was removed")
    return {"restore": kept[1]}


def undo_doubles(p, u: dict):
    p.restore_capture(u["restore"])


def find_stitches(p) -> list[Finding]:
    """A page that is stitched into a page that is no longer there (it was turned into a cover, trashed or moved away): such a
    stitch cannot be made, and the page would show up as a stray full page. Sure: only the broken link is cleared."""
    pages = p.pages()
    keys = {q.key for q in pages}
    out = []
    for i, q in enumerate(pages, 1):
        ov = q.overrides or {}
        head, group = ov.get("stitch_into"), ov.get("stitch") or []
        if (head and head not in keys) or (group and sum(k in keys for k in group) < 2):
            out.append(Finding(f"stitches:{q.key}", "stitches", "Place {n} is stitched to a page that is no longer there",
                               "the link is taken out, the page stays", [i], True, ["pages", "order"], {"page": q.id}, {"n": i}))
    return out


def apply_stitches(p, f: Finding) -> dict:
    pg = next(q for q in p.pages() if q.id == f.data["page"])
    ov = dict(pg.overrides or {})
    was = dict(ov)
    for k in ("stitch", "stitch_into"):
        ov.pop(k, None)
    if ov.get("mode") == "fullbleed":                       # set by the stitching, not by anyone's choice for this page
        ov.pop("mode")
    p.update_page(pg.id, overrides=ov)
    return {"page": pg.id, "was": was}


def undo_stitches(p, u: dict):
    p.update_page(u["page"], overrides=u["was"])


def _outside_state(p) -> dict:
    return {"pages": [list(r) for r in p.db.execute("SELECT id, part, label, overrides, status, sort_key FROM pages")],
            "captures": [list(r) for r in p.db.execute("SELECT id, layout, status FROM captures")]}


def find_covers(p) -> list[Finding]:
    """Covers and spine were judged by an older rule (a thick spine was taken for a cover, the order was not put right):
    they are looked at again by the rule of today, as every processing does anyway."""
    legacy = [r[0] for r in p.db.execute("SELECT id, info FROM captures WHERE status='ok'") if r[1] and '"cover_checked": true' in r[1]]
    if not legacy:
        return []
    pages = p.pages()
    at = [i + 1 for i, q in enumerate(pages) if q.capture_id in legacy and (q.overrides or {}).get("mode") in ("cover", "spine")]
    return [Finding("covers:again", "covers", "Cover and spine are judged again ({n} captures were judged by an older rule)",
                    "a spine taken for a cover becomes the spine and goes to the end; two shots of one side keep the better one", at, True,
                    ["pages", "order"], {}, {"n": len(legacy)})]


def apply_covers(p, f: Finding) -> dict:
    from ..output import covers
    from ..imaging import pipeline
    before = _outside_state(p)
    pipeline.run(p, only_new=True, progress=False, upto="geometry")      # judges the covers and straightens what is new or changed: the sides are told by the straightened pictures
    covers.arrange(p)
    p.rebuild_pages_dir()
    return before


def undo_covers(p, u: dict):
    p.db.execute("BEGIN")
    for pid, part, label, ov, status, key in u["pages"]:
        p.db.execute("UPDATE pages SET part=?, label=?, overrides=?, status=?, sort_key=? WHERE id=?", (part, label, ov, status, key, pid))
    for cid, layout, status in u["captures"]:
        p.db.execute("UPDATE captures SET layout=?, status=? WHERE id=?", (layout, status, cid))
    p.db.execute("COMMIT")
    p.rebuild_pages_dir()


def find_order(p) -> list[Finding]:
    """Captures that stand out of the order of their printed numbers. Moving pages is never done unasked."""
    r = p.sort_by_numbers(False)
    if not r.get("enough") or not r.get("moved"):
        return []
    return [Finding("order:all", "order", "{n} captures are out of the order of the page numbers",
                    "they move to where their numbers say; nothing is processed again", [], False, ["order"], {"moved": r["moved"]}, {"n": r["moved"]})]


def apply_order(p, f: Finding) -> dict:
    before = [(q.id, q.sort_key) for q in p.pages()]
    p.sort_by_numbers(True)
    return {"keys": before}


def undo_order(p, u: dict):
    p.db.execute("BEGIN")
    for pid, key in u["keys"]:
        p.db.execute("UPDATE pages SET sort_key=? WHERE id=?", (key, pid))
    p.db.execute("COMMIT")


# order matters: doubles first (they change what the others see), then the numbers, then the order
FIXERS = {"stitches": (find_stitches, apply_stitches, undo_stitches), "covers": (find_covers, apply_covers, undo_covers),
          "doubles": (find_doubles, apply_doubles, undo_doubles), "repeats": (find_repeats, apply_repeats, undo_doubles), "labels": (find_labels, apply_labels, undo_labels),
          "runs": (find_runs, apply_runs, undo_runs),
          "order": (find_order, apply_order, undo_order)}

# which parts of an export a change leaves out of date
OUTPUTS = {"pages": ["PDF", "EPUB", "text", "contents"], "labels": ["contents", "page labels", "text"], "order": ["PDF", "EPUB", "text", "contents"]}


# ---------------------------------------------------------------- plan, apply, undo

def plan(p) -> dict:
    """What the repairers would change, changing nothing."""
    found: list[Finding] = []
    for name, (find, _a, _u) in FIXERS.items():
        try:
            found += find(p)
        except Exception as e:  # noqa: BLE001 - one repairer failing must not hide the others
            found.append(Finding(f"error:{name}", name, "The look for '{name}' failed", "{why}", params={"name": name, "why": f"{type(e).__name__}: {e}".replace("{", "(").replace("}", ")")}))
    mode = p.setting("repair_mode") if p.setting("repair_mode") in ("auto", "ask") else "auto"
    return {"mode": mode, "findings": [f.public() for f in found], "sure": sum(f.certain for f in found),
            "outputs": sorted({o for f in found for a in f.affects for o in OUTPUTS.get(a, [])})}


def _journal(p) -> list[dict]:
    try:
        return json.loads((p.root / JOURNAL).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def apply(p, ids: list[str] | str, only: tuple | None = None) -> dict:
    """Applies the findings with these ids ("sure" = all the sure ones). A finding that is no longer there is skipped,
    one that fails is reported and does not stop the others. Writes the journal for undo."""
    done, failed, undo = [], [], []
    for name, (find, do, _u) in FIXERS.items():
        if only is not None and name not in only:
            continue
        for f in find(p):                                       # looked at again: the state may have moved on
            if not (f.certain if ids == "sure" else f.id in ids):
                continue
            try:
                undo.append({"fixer": name, "undo": do(p, f)})
                done.append({"id": f.id, "title": f.title, "params": f.params, "text": f.title.format(**f.params)})
            except Exception as e:  # noqa: BLE001
                failed.append({"id": f.id, "title": f.title, "params": f.params, "text": f.title.format(**f.params), "error": str(e)})
    if undo:
        jr = _journal(p)
        jr.append({"ts": time.time(), "items": undo, "titles": [d["text"] for d in done]})
        (p.root / JOURNAL).parent.mkdir(parents=True, exist_ok=True)
        (p.root / JOURNAL).write_text(json.dumps(jr[-KEEP_RUNS:]), encoding="utf-8")
    return {"applied": done, "failed": failed, "stale": _stale(p), "stale_by": _stale_by(p)}


def undo_last(p) -> dict:
    jr = _journal(p)
    if not jr:
        raise ValueError("Nothing to take back")
    run = jr.pop()
    for item in reversed(run["items"]):
        FIXERS[item["fixer"]][2](p, item["undo"])
    (p.root / JOURNAL).write_text(json.dumps(jr), encoding="utf-8")
    return {"undone": run["titles"], "stale": _stale(p), "stale_by": _stale_by(p)}


def last_run(p) -> dict | None:
    jr = _journal(p)
    return {"ts": jr[-1]["ts"], "titles": jr[-1]["titles"]} if jr else None


def _stale(p) -> list[dict]:
    from ..output import stale
    return stale.changes(p)


def _stale_by(p) -> dict:
    from ..output import stale
    return stale.by_group(p)


def auto_apply(p, only: tuple | None = None) -> dict:
    """The "auto" mode: apply what is sure (only these repairers, if given); the rest stays a proposal."""
    if p.setting("repair_mode") == "ask":
        return {"applied": [], "failed": [], "stale": _stale(p), "asked": True}
    return apply(p, "sure", only)
