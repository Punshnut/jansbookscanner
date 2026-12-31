"""Self-check: find anomalies per page/capture, report them and offer to rescan.

Stages:
  1. During processing (pipeline.process_capture): several gutter candidates, check for text cut apart,
     automatic retry with the best alternative.
  2. Here: assess all measurements of a page -> list of problems with severity, explanation and suggestion.
  3. Output: terminal table, report (markdown with links), `cache/issues.json`, offer "rescan now".

Every issue has a stable `code` and `params`; the message/action are English templates (TEXT) filled with the
params. The web UI translates by code, so the template placeholders are part of the contract.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2
import numpy as np
from rich.console import Console
from rich.table import Table

from ..text import ocr as O
from ..capture.presence import HAND_ON_TEXT
from ..core import codeversion as CV
from ..core import goal
from ..core.log import swallowed
from ..core.project import is_named
from ..imaging import printkept

console = Console()

SEV_ORDER = {"error": 0, "warn": 1, "info": 2}
SEV_ICON = {"error": "[red]x[/]", "warn": "[yellow]![/]", "info": "[cyan]i[/]"}

# code -> (message, action). Placeholders use str.format syntax and are filled from the issue params.
TEXT: dict[str, tuple[str, str]] = {
    "no_page": ("Page could not be detected (no book / too little paper in the image).", "Rescan"),
    "gutter_wrong": ("Page split uncertain: text is cut at the gutter ({pct:.0f} % of the lines affected{tried_txt}).",
                     "Lay the book straight/centred and rescan, keep the gutter visible"),
    "gutter_tight": ("Gutter tight: text reaches very close to the cut ({pct:.0f} %){better_txt}.",
                     "Check the page image; rescan if necessary"),
    "gutter_corrected": ("Gutter was first detected wrongly and corrected automatically (variant \"{variant}\").", ""),
    "large_removal": ("A large area looked like an object (hand or picture) and was left as photographed.",
                      "Check the page; rescan without hands if something covers it"),
    "object_on_text": ("An object covers {pct:.0f} % of the page (text underneath is missing).",
                       "Put weights at the edge and rescan"),
    "strongly_rotated": ("Book strongly rotated ({deg:.0f}°).", "Lay it straighter"),
    "few_lines": ("Only {n} text lines detected - dewarping is estimated.", "Check"),
    "lines_tilted": ("Part of the text lines still run uphill or downhill after dewarping (up to {deg:.0f} degrees in {cells} places of the page).", "Hold the page flat and rescan"),
    "print_outside": ("The print reaches beyond the edge of the page by {pct:.1f} % of its width: part of the text is cut off.", "The page was stretched by the straightening: hold it flat and rescan"),
    "wavy_lines": ("Lines not quite straight after dewarping (residual {rms:.1f} px).", "Let the book rest in its natural opening (a cradle helps) and rescan"),
    "size_deviates": ("Page size deviates from the others ({w}×{h} instead of ≈{ref_w:.0f}×{ref_h:.0f}).", "Make this page again (page view); if it stays odd, check edges and corners"),
    "fragments_removed": ("{n} stray fragment(s) outside text/picture removed ({area:.2f} % of the page).",
                          "Check the page image in case something is missing there"),
    "fragments_left": ("{n} larger fragment(s) outside text/picture not removed ({area:.1f} % of the page) - object or edge shadow?",
                       "Check the page; if it is content (poster/photo) set mode 'fullbleed', otherwise rescan"),
    "spread_possible": ("The picture runs up to the gutter - probably a double page / fold-out.",
                        "Set mode 'spread' (Pages -> detail -> mode) so it is not split at the gutter"),
    "spread_auto": ("Double page treated automatically as one wide image.", "On a false alarm set mode 'normal'"),
    "stitch_failed": ("The captures could not be stitched (too little overlap?) - only the first one is used.",
                      "Retake the second capture with about 30 % overlap"),
    "stitched": ("Stitched from {n} captures.", ""),
    "fullbleed_auto": ("Full-bleed detected automatically ({reason}): no border cleanup.", "On a false alarm set mode 'normal'"),
    "glare": ("Glare/reflections on {pct:.1f} % of the page.", "Lower the lamp or tilt the book slightly"),
    "uneven_light": ("Illumination uneven after correction ({pct:.1f} %).", "Check the light"),
    "text_at_gutter": ("Text runs up to the cut at the gutter ({pct:.0f} % of the margin strip): the last letters of the lines may be cut.",
                       "Lay the book with the gutter in the middle of the picture and retake"),
    "text_compressed": ("The letters at the gutter are squeezed to {pct:.0f} % of their width (the book is opened very wide or steeply).",
                        "Open the book less or put it in a cradle, so that the page does not drop steeply into the gutter; retake"),
    "edge_print": ("Something dark reaches the edge of the finished page ({side}): print may be cut off, or a rest of the background is left.",
                   "Look at the page; if print is missing, take it again - a rest of the background can be erased by hand."),
    "duplicate_image": ("This capture shows the same page as scan {other} (compared by content).",
                        "Keep the sharper one and delete the other in the Pages view"),
    "maybe_cover": ("The page split failed at the start or end of the book: this is probably a cover or spine taken as a double page.",
                    "Set the capture kind to Cover or Spine in the Pages view (a book too big for the picture: raise the scanner a little)"),
    "book_small": ("The book fills only {pct:.0f} % of the picture (a closed book or a spine taken as a normal double page?).",
                   "Cover or spine: set the capture kind in the Pages view; otherwise retake with the open book filling the picture"),
    "soft_shot": ("This capture is much softer than the ones around it (sharpness {pct:.0f} % of theirs).",
                  "Retake it: the focus was off or the book moved"),
    "blurred_shot": ("This capture is not sharp: the book or the camera moved, or the focus was off.", "Retake it and hold still until the sound"),
    "blurred_part": ("One part of this capture is not sharp: a page lies too steep or was still moving.",
                     "Put something flat under the thinner side so that the page lies level, and retake it"),
    "number_covered": ("No page number could be read here and the neighbouring pages do not tell it; something lies near the usual place ({pct:.0f} % of the strip).",
                       "Look at the page. If it has no printed number, mark this as done."),
    "light_changed": ("The light differs from the earlier captures (paper brightness {b:.0f} instead of about {ref:.0f}).",
                      "Set the lamp as before if you can; the pages are evened out, but check them"),
    "pages_swapped": ("The printed pages {a} to {b} seem to be scanned in the wrong order.", "Use \"Sort by page numbers\" in the Pages view (or drag the pages into place)"),
    "hand_in_picture": ("A hand covers text in this picture.", "Scan the page again with the hand beside the text"),
    "finger_left": ("A finger is still in the picture, beside the text.", "Rub it out in the page editor or scan the page again"),
    "text_lost_at_fold": ("The last characters at the fold are too narrow to read on this page ({pct:.0f} % of the lines): the page dives too steeply there.",
                          "Scan this page again while you still have the book: support the side with fewer pages so that both pages lie level and the page is flat at the fold"),
    "cropped": ("The book reaches the image border: {sides}.", "Move the book further towards the image centre"),
    "ocr_uncertain": ("Text recognition uncertain ({pct:.0f} %).", "Rescan sharper/brighter"),
    "crooked": ("The text margin is slanted - lines may be distorted or cut off.", "Let the page lie calmly and rescan"),
    "double_capture": ("Same text as page {other} - probably captured twice.", "Delete one of the two"),
    "folio_duplicate": ("Folio {v} occurs twice.", "Check the capture"),
    "print_removed": ("{pct:.1f} % of the print of this page is gone in the finished copy (filled or cut away).",
                      "Compare with the raw picture (Changes view); set the page to normal or scan it again"),
    "words_removed": ("{n} words that were read on this page are missing in the finished copy: {words}.",
                      "Compare with the raw picture (Changes view); set the page to normal or scan it again"),
    "number_gap": ("The numbering of the captions jumps: {kind} {missing} is not found (between {a} and {b}).",
                   "Check whether a page or a fold-out is missing there"),
    "page_missing": ("{gap} page(s) missing between page {a} and {b}.", "Scan the missing pages (Scan view, or: scan --after {pos})"),
    "folio_jump": ("The order between page {a} and {b} does not fit.", "Check the order"),
    "folio_backwards": ("Folio jumps backwards ({a} -> {b}).", "Check the order"),
    "uneven_read": ("Pages {first}-{last} were read less surely than the rest of the book ({value} % against {book} %).", "Check the light and focus there, or make these pages again"),
    "uneven_placed": ("Pages {first}-{last}: the type area stands {value} mm away from its usual place.", "Make these pages again (the check view has a button)"),
    "uneven_straightened": ("Pages {first}-{last} were straightened less exactly than the rest ({value} px against {book} px).", "Make these pages again or retake the worst ones"),
    "uneven_findings": ("Pages {first}-{last} have more findings than the rest of the book ({value} per page against {book}).", "Look at the findings of this stretch first"),
    "qr_dead": ("The address in a QR code on this page does not answer ({url}: {status}).", "Open the QR list and look at the address; the book may be older than the page"),
}


def describe(code: str, params: dict) -> tuple[str, str]:
    """English message and suggested action of an issue."""
    msg, act = TEXT.get(code, (code, ""))
    try:
        return msg.format(**params), act.format(**params)
    except (KeyError, IndexError, ValueError):
        return msg, act


@dataclass
class Issue:
    pos: int                       # position in the book (1-based)
    key: str                       # e.g. s000123_L
    capture: int
    severity: str                  # error | warn | info
    code: str
    message: str
    action: str = ""               # suggestion
    label: str | None = None       # printed folio
    files: dict = field(default_factory=dict)
    params: dict = field(default_factory=dict)


BLANK_SHARE = 0.0025       # share of dark marks below which a blank page is really blank (four books: blank pages up to 0.002, the emptiest page of text 0.0028)
PRINT_LOST = 0.01          # share of the print that may vanish in processing before it is reported (healthy pages: 0)
SIDES = {"L": {"left": "outer", "top": "top", "bottom": "bottom"}, "R": {"right": "outer", "top": "top", "bottom": "bottom"}}


def _page_cut(model: dict, touched: list) -> bool:
    """The book touching the image border is only a problem when the page itself is cut there: clamps, a hand or the
    side of the book also touch the border while the model still sees all page edges."""
    edges = model.get("edges") or {}
    if not edges:
        return True            # no edge knowledge (cover, flat): trust the capture report
    # only a border on this page's own side counts, and only if the page edge there was not found
    sides = SIDES.get(model.get("part"), {s: "outer" if s in ("left", "right") else s for s in touched})
    known = edges.get("from_partner") or []          # not seen on this page, but the other one says where it ends
    return any(not edges.get(sides[s], True) and sides[s] not in known for s in touched if s in sides)


def band_like(box, W: float, H: float) -> bool:
    """A wide, flat dark shape in the head or foot zone: a printed head band (many books print the running head on one), not an object.
    Such a page only gets a note, not a warning."""
    x0, y0, x1, y1 = box
    return (x1 - x0) > 0.5 * W and (y1 - y0) < 0.07 * H and (y0 < 0.14 * H or y1 > 0.86 * H)


def page_issues(f: dict, raw: dict | None, size_ref: tuple[float, float] | None, size: tuple[float, float] = (1.0, 1.0)) -> list[tuple[str, str, dict]]:
    """Assess one page. Returns a list of (severity, code, params).

    Rule set for a single page. Returns codes and parameters, not text, so the messages can be translated.
    size: what the layout multiplies width and height of this page with (the pages of a thick book lie at another distance from the camera from the first to
    the last; that is evened out and no finding).
    """
    out: list[tuple[str, str, dict]] = []
    if f and f.get("skip"):
        return []
    if not f or not f.get("ok"):
        return [("error", "no_page", {})]
    m, me, li = f["model"], f["measure"], f["light"]
    # gutter / cut
    sc = f.get("spine_score", 0.0)
    att = f.get("attempts") or []
    tried = len(att)
    if sc >= 0.45:
        out.append(("error", "gutter_wrong", {"pct": min(100.0, sc * 100), "tried": tried,
                                              "tried_txt": f", {tried} gutter variants tried" if tried > 1 else ""}))
    elif sc >= 0.25:
        out.append(("warn", "gutter_tight", {"pct": sc * 100, "variant": att[-1]["spine"] if tried > 1 else "",
                                             "better_txt": f"; a better variant was chosen automatically ({att[-1]['spine']})" if tried > 1 else ""}))
    elif tried > 1:
        out.append(("info", "gutter_corrected", {"variant": att[-1]["spine"]}))
    # objects
    slope = f.get("measure", {}).get("margin_slope", 0.0)
    if slope > 0.035 and f.get("measure", {}).get("mode") == "normal":
        out.append(("warn", "crooked", {}))
    # (a blank page has no print to lose: the few dark specks on it are the cut, the mat or a finger nail; the share is measured before anything is filled)
    if (li.get("print_lost") or 0.0) > PRINT_LOST and not (me["ptype"] == "blank" and (li.get("print_share") or 0.0) < BLANK_SHARE):
        out.append(("error", "print_removed", {"pct": li["print_lost"] * 100}))
    core = li.get("occluded_core", 0.0)
    if li.get("kept_back"):                      # hand or picture mistaken for an object: nothing was deleted
        out.append(("warn", "large_removal", {"pct": core * 100}))
    elif core > 0.06:
        out.append(("warn", "object_on_text", {"pct": core * 100}))
    if (li.get("edge_covered", 0.0) > 0.3 and me.get("folio") is None and me["ptype"] in ("text", "mixed", "chapter")
            and me.get("pictures", 0.0) <= 0.05 and not (core > 0.06 or li.get("kept_back"))):
        out.append(("warn", "number_covered", {"pct": li["edge_covered"] * 100}))
    sq = me.get("gutter_squeeze")
    if sq is not None and sq < 0.72 and me["ptype"] in ("text", "mixed") and me.get("mode") == "normal":
        out.append(("warn", "text_compressed", {"pct": sq * 100}))
    touching = me.get("gutter_ink")
    if touching is None:                                   # older results: the coarse edge measure
        touching = 0.5 * (me.get("edge_ink") or {}).get("right", 0.0)
    if f.get("key", "").endswith("_L") and touching > 0.04 and me["ptype"] in ("text", "mixed", "chapter") and me.get("mode") == "normal":
        out.append(("warn", "text_at_gutter", {"pct": touching * 100}))
    # geometry
    th = abs(m["pose"].get("theta", 0.0))
    if th > 10:
        out.append(("warn", "strongly_rotated", {"deg": th}))
    pictures = me.get("pictures", 0.0) > 0.05       # warnings about lines and paper do not apply to pictures
    if me["ptype"] in ("text", "mixed", "chapter") and not pictures:
        if m["n_lines"] < 5 and me.get("mode_reason") != "flap":
            out.append(("warn", "few_lines", {"n": m["n_lines"]}))
        elif (m.get("rms_typical") or m["rms"]) > 2.8:                       # the typical line, not the sum: a listing or a diagram on the page is no waviness
            out.append(("warn", "wavy_lines", {"rms": m.get("rms_typical") or m["rms"]}))
        lt = me.get("line_tilt") or {}
        if lt.get("cells", 0) >= 8 and lt.get("bad", 0) >= 2 and not any(c == "wavy_lines" for _, c, _ in out):
            out.append(("warn", "lines_tilted", {"deg": lt["max"], "cells": lt["bad"]}))
    # a page set sideways (a wide table) is landscape by nature: its size is not a deviation
    if size_ref and me.get("mode") not in ("fullbleed", "spread") and me["ptype"] != "blank" and not me.get("turned"):     # an empty page has no text box to size it by
        w, h = int(round(me["W"] * size[0])), int(round(me["H"] * size[1]))
        tb = me.get("text_box")
        tb = tb and [tb[0] * size[0], tb[1] * size[1], tb[2] * size[0], tb[3] * size[1]]
        # a sheet cut wider than the others is harmless (the margin is trimmed to the book page) unless its print is wider too
        wide = w > 1.18 * size_ref[0] and (not tb or tb[2] - tb[0] > 0.98 * size_ref[0])
        # the height of a sheet whose top or foot edge was not found is a guess, and the layout sets the print on the page of the book
        # anyway: only a height that was measured counts
        measured = bool((m.get("edges") or {}).get("top") and (m.get("edges") or {}).get("bottom"))
        # a sheet that is only taller (more paper below or above the print, the print itself as high as on the other pages) is set on the
        # page of the book like any other: a note, not a finding
        taller_only = not (w < 0.82 * size_ref[0] or wide) and h > size_ref[1] and bool(tb) and tb[3] - tb[1] <= 0.95 * size_ref[1]
        if w < 0.82 * size_ref[0] or wide or (measured and abs(h - size_ref[1]) / size_ref[1] > 0.12):
            out.append(("info" if taller_only else "warn", "size_deviates", {"w": w, "h": h, "ref_w": size_ref[0], "ref_h": size_ref[1]}))
    # double check before the PDF: fragments, mode
    fr = li.get("fragments") or {}
    if fr.get("removed") and fr.get("removed_area", 0) >= 0.004:          # a few specks are the normal clean-up, not worth a note
        out.append(("info", "fragments_removed", {"n": fr["removed"], "area": fr["removed_area"] * 100}))
    if fr.get("left"):
        W, H = me.get("W") or 0, me.get("H") or 0
        bars = bool(W and H and fr.get("boxes")) and all(band_like(b, W, H) for b in fr["boxes"])
        out.append(("info" if bars else "warn", "fragments_left", {"n": fr["left"], "area": fr["left_area"] * 100}))
    mode = me.get("mode", "normal")
    part_single = f.get("partner_not_spread", True)
    if me.get("mode_auto") == "spread?" and mode != "spread":
        sev = "info" if mode == "normal" and not me.get("mode_manual") and part_single else "warn"
        out.append((sev, "spread_possible", {}))
    if mode == "spread" and not me.get("mode_manual") and f.get("spread"):
        out.append(("info", "spread_auto", {}))
    if f.get("stitch_failed"):
        out.append(("warn", "stitch_failed", {}))
    if f.get("stitched"):
        out.append(("info", "stitched", {"n": len(f["stitched"])}))
    if mode == "fullbleed" and not me.get("mode_manual"):
        out.append(("info", "fullbleed_auto", {"reason": me.get("mode_reason") or ""}))
    # light
    if li.get("glare", 0) > 0.012:
        out.append(("warn", "glare", {"pct": li["glare"] * 100}))
    if li.get("unevenness_after", 0) > 0.07 and not pictures:
        out.append(("warn", "uneven_light", {"pct": li["unevenness_after"] * 100}))
    # capture: book cropped by the image border
    if raw:
        rep = raw.get("report") or {}
        if rep.get("touches") and _page_cut(m, rep["touches"]):
            out.append(("warn", "cropped", {"sides": ", ".join(rep["touches"])}))
        if (raw.get("hand_on_text") or 0) >= HAND_ON_TEXT:
            out.append(("error", "hand_in_picture", {}))
    return out


CAPTIONS = {"Figure": ("abb", "abbildung", "fig", "figure"), "Table": ("tab", "tabelle", "table"), "Map": ("karte", "map")}
MAX_NUMBER_GAP = 3        # more numbers gone at once: rather another counting (per chapter) than lost pages


def caption_gaps(hocrs: list) -> list[tuple[int, dict]]:
    """Numbers missing in the running count of figures, tables and maps, read from lines that begin like a caption.
    Returns (position of the next caption after the gap, params)."""
    words = {w: kind for kind, names in CAPTIONS.items() for w in names}
    seen: dict[str, dict[int, int]] = {}
    for pos, h in enumerate(hocrs, 1):
        for line in (h.lines if h is not None else []):
            m = re.match(r"\s*([A-Za-z]+)\.?\s*(\d{1,3})(?:\s*[.\-–—]\s?(\d{1,3})\b|\s*[:.\-–—])", " ".join(line["words"]))
            if m and m.group(3):                            # "Table 7.3": 7 is the chapter and not a table, and one caption overread per chapter would already be a gap
                continue
            if m and m.group(1).lower() in words:
                seen.setdefault(words[m.group(1).lower()], {}).setdefault(int(m.group(2)), pos)
    foot_seq: list[int] = []                               # every footnote number in page order: a step back means the count starts again
    for pos, h in enumerate(hocrs, 1):                     # footnotes, as far as their block is recognised
        for note in (p for p in (O.page_paragraphs(h) if h is not None and h.lines and getattr(h, "page", None) else []) if p["kind"] == "footnote"):
            m = re.match(r"\W{0,2}(\d{1,3})\b", note["text"])
            if m:
                seen.setdefault("Footnote", {}).setdefault(int(m.group(1)), pos)
                foot_seq.append(int(m.group(1)))
    out = []
    for kind, numbers in seen.items():
        found = sorted(numbers)
        if len(found) < 3:                                  # too few to call it a count
            continue
        if kind == "Footnote" and any(b < a for a, b in zip(foot_seq, foot_seq[1:])):
            continue                                        # footnotes that start again at 1 (per chapter or page) have no running count to break
        for a, b in zip(found, found[1:]):
            if 1 < b - a <= MAX_NUMBER_GAP + 1:
                out.append((numbers[b], {"kind": kind, "missing": ", ".join(str(n) for n in range(a + 1, b)), "a": a, "b": b}))
    return out


def label_issues(pages, labels) -> list[tuple[int, str, str, dict]]:
    """Folio sequence: jumps/duplicates. Returns (pos, severity, code, params)."""
    out = []
    prev = None   # (pos, value)
    n = 0         # pages that count: unnumbered plates and covers do not take part
    for i, (p, (lab, c)) in enumerate(zip(pages, labels), 1):
        if not lab or is_named(lab):
            continue
        n += 1
        if lab and lab.isdigit() and c >= 0.6:
            v = int(lab)
            if prev:
                dpos, dv = n - prev[2], v - prev[1]
                if dv == 0 and dpos == 1:
                    out.append((i, "warn", "folio_duplicate", {"v": v}))
                elif dv != dpos and dv > 0 and dpos > 0:
                    gap = dv - dpos
                    if gap > 0:
                        out.append((i, "warn", "page_missing", {"gap": gap, "a": prev[1], "b": v, "pos": prev[0]}))
                    else:
                        out.append((i, "warn", "folio_jump", {"a": prev[1], "b": v}))
                elif dv < 0:
                    out.append((i, "warn", "folio_backwards", {"a": prev[1], "b": v}))
            prev = (i, v, n)
    return _merge_swaps(out)


def light_shifts(reports: list[tuple[int, float, float]], window: int = 10, dist: float = 18.0, cast_dist: float = 0.08) -> list[tuple[int, dict]]:
    """(capture, brightness, red cast) in book order -> the captures where the light changed against the ones before
    (new day, other lamp). Only the first capture of a changed stretch is reported."""
    out, bad_before = [], False
    for i, (cid, b, c) in enumerate(reports):
        prev = reports[max(0, i - window):i]
        if len(prev) < 4 or not b:
            continue
        ref_b = float(np.median([x[1] for x in prev if x[1]]))
        ref_c = float(np.median([x[2] for x in prev]))
        bad = abs(b - ref_b) > dist or abs(c - ref_c) > cast_dist
        if bad and not bad_before:
            out.append((cid, {"b": b, "ref": ref_b}))
        bad_before = bad
    return out


def soft_shots(reports: list[tuple[int, float]], window: int = 10, share: float = 0.4) -> list[tuple[int, dict]]:
    """(capture, sharpness) in book order -> captures far softer than the median of those around them (blurred, focus hunting).
    Sparse pages are softer by nature, so only a large drop counts."""
    out = []
    for i, (cid, sh) in enumerate(reports):
        near = [x[1] for k, x in enumerate(reports[max(0, i - window): i + window + 1]) if x[1] and x[0] != cid]
        if len(near) < 5 or not sh:
            continue
        ref = float(np.median(near))
        if ref > 0 and sh < share * ref:
            out.append((cid, {"pct": 100 * sh / ref}))
    return out


def evenness(rows: list[dict]) -> dict | None:
    """How uniform the copy is: spread (5th to 95th percentile) of paper brightness, red cast and sharpness over all captures,
    and how many captures stand out from the median (more than 2 spreads away is not needed - a fixed step is easier to read)."""
    def vals(k):
        return [float(r[k]) for r in rows if r and r.get(k)]
    b, c, sh = vals("brightness"), vals("cast"), vals("sharpness")
    if len(b) < 5:
        return None
    pr = lambda v: float(np.percentile(v, 95) - np.percentile(v, 5)) if v else 0.0   # noqa: E731
    med = float(np.median(b))
    return {"n": len(b), "brightness": round(med), "brightness_spread": round(pr(b)), "cast_spread": round(pr(c), 3),
            "sharpness_spread_pct": round(100 * pr(sh) / (float(np.median(sh)) or 1.0)) if sh else 0,
            "outliers": sum(1 for x in b if abs(x - med) > 18)}


SWAP_REACH = 600        # a block taken later may sit far behind its place (caught up at the end of the book); the numbers must fit exactly


def _merge_swaps(out: list) -> list:
    """A block of pages scanned out of order (10 11 14 15 12 13 16) shows up as a gap, a step back and a second gap.
    Report it once, at the place where the gap began."""
    drop: set[int] = set()
    extra = []
    for ix, (pos, _, code, prm) in enumerate(out):
        if code != "page_missing" or ix in drop:
            continue
        for jx in range(ix + 1, len(out)):
            pos2, _, code2, prm2 = out[jx]
            if pos2 - pos > SWAP_REACH:
                break
            if code2 == "folio_backwards" and prm2["b"] == prm["a"] + 1:
                drop |= {ix, jx}
                for kx in range(jx + 1, len(out)):           # the gap that appears after the moved block is no real gap
                    c3, p3 = out[kx][2], out[kx][3]
                    if c3 == "page_missing" and p3["a"] == prm["b"] - 1 and p3["b"] == prm2["a"] + 1:
                        drop.add(kx)
                        break
                extra.append((pos, "warn", "pages_swapped", {"a": prm["a"] + 1, "b": prm["b"] - 1}))           # the numbers that are missing there: they stand somewhere else
                break
    return sorted([o for k, o in enumerate(out) if k not in drop] + extra, key=lambda o: o[0])


def repeated_pages(hocrs: list, near: int = 6, share: float = 0.7) -> list[tuple[int, int]]:
    """(position, earlier position) of pages whose text is almost the same as one shortly before (double capture)."""
    words = [{w[0].lower() for w in h.words if len(w[0]) > 3} if h else set() for h in hocrs]
    out = []
    for i, a in enumerate(words):
        for j in range(max(0, i - near), i):
            b = words[j]
            if len(a) >= 40 and len(b) >= 40 and len(a & b) / len(a | b) > share:
                out.append((i + 1, j + 1))
                break
    return out


FOLD_LOSS = 0.45        # share of full lines whose word at the fold can hardly be read, from which a page is reported (measured 2026-12-28 on four books, 1270 pages: complete pages
                        # reach 0.36, because hyphens, formulas and program windows at the line ends are read badly too; below 0.45 every single report was a false alarm)
FOLD_REST = 0.25        # ... while the rest of the same lines is read well: a sideways table or a screenshot is unsure everywhere


def fold_loss(h, part: str) -> tuple[float, float] | None:
    """How often the word at the fold can hardly be read: (share of unsure words at that end of the full lines, share
    among the other words of the same lines). None for a single page or if there are too few full lines.

    A page that dives steeply into the fold is seen almost edge-on there. Its lines stay complete in the picture, so no
    geometric measure notices, but the recognition does: the words at the fold fail and the rest of the line does not.
    """
    if h is None or part not in ("L", "R"):
        return None
    width = h.page[2]
    lines = [x for x in h.lines if len(x["words"]) >= 5]
    if len(lines) < 8:
        return None
    side, end = (2, -1) if part == "L" else (0, 0)
    edge = np.percentile([x["bbox"][side] for x in lines], 90 if part == "L" else 10)
    full = [x for x in lines if abs(x["bbox"][side] - edge) < 0.04 * width]
    if len(full) < 8:
        return None
    ends = [x["confs"][end] for x in full]
    others = [c for x in full for c in x["confs"][1:-1]]
    return float(np.mean(np.array(ends) < 70)), float(np.mean(np.array(others) < 70))


def fold_findings(h, part: str) -> list[tuple[str, str, dict]]:
    """The finding for `fold_loss`, in the form of page_issues."""
    got = fold_loss(h, part)
    if got is None or got[0] < FOLD_LOSS or got[1] > FOLD_REST:
        return []
    return [("warn", "text_lost_at_fold", {"pct": got[0] * 100})]


def edge_print(render_path: str) -> str | None:
    """The side of a finished page of print on which something dark touches the edge ("left", "right"), None if clean."""
    img = cv2.imread(render_path, cv2.IMREAD_REDUCED_GRAYSCALE_4)
    if img is None:
        return None
    h, w = img.shape
    dark = img[int(0.05 * h): int(0.95 * h)] < 140
    e = max(2, int(0.008 * w))
    sides = []
    for name, part in (("left", dark[:, :e]), ("right", dark[:, -e:])):
        col = part.mean(axis=1) > 0.5                      # rows where the edge strip is dark
        if part.mean() > 0.02 and _longest_run(col) >= EDGE_RUN * len(col):
            sides.append(name)                              # a rest of the background runs along the edge; a printed bar or tab is short
    return ", ".join(sides) or None


class _Edges:
    """The sides found on the finished pages (cache/edges.json): a picture that is still the same is not opened again."""

    def __init__(self, root: Path):
        self.file, self.new = Path(root) / "cache" / "edges.json", {}
        code = CV.version(Path(__file__), ["edge_print"])
        try:
            old = json.loads(self.file.read_text(encoding="utf-8"))
            self.old = old["pages"] if old["code"] == code else {}
        except (OSError, ValueError, KeyError, TypeError):
            self.old = {}
        self.code = code

    def of(self, page_key: str, render: str) -> str | None:
        try:
            st = Path(render).stat()
        except OSError:
            return None
        mark, hit = [st.st_size, st.st_mtime_ns], self.old.get(page_key)
        side = hit[1] if hit and hit[0] == mark else edge_print(render)
        self.new[page_key] = [mark, side]
        return side

    def save(self) -> None:
        try:
            self.file.write_text(json.dumps({"code": self.code, "pages": self.new}), encoding="utf-8")
        except OSError:
            pass                                             # only a memory: the next look opens the pictures again


EDGE_RUN = 0.06


def _longest_run(flags) -> int:
    best = cur = 0
    for f in flags:
        cur = cur + 1 if f else 0
        best = max(best, cur)
    return best


def dead_links(root, keys: list[str]) -> list[tuple[int, dict]]:
    """QR addresses that the last link check (asked for by hand, "check all") found dead: (position, {url, status}). Reads the saved
    answers only; it never asks the network itself."""
    from ..text import qrcodes
    answers = qrcodes.checked(root)
    if not answers:
        return []
    at = {k: i for i, k in enumerate(keys, 1)}
    out, seen = [], set()
    for row in qrcodes.saved(root):
        a = answers.get(row["text"].strip())
        status = (a or {}).get("status", "")
        if not a or row["key"] not in at or row["text"] in seen or status in ("-", "refused") or status[:1] in ("2", "3"):
            continue
        seen.add(row["text"])
        out.append((at[row["key"]], {"url": row["text"][:70], "status": status}))
    return out


def settled_labels(project, labels: list | None) -> list | None:
    """The page numbers the last export settled on (cache/labels_raw.json), for a check that runs without an export."""
    if labels:
        return labels
    try:
        rows = json.loads((project.root / "cache" / "labels_raw.json").read_text())
    except (OSError, ValueError):
        return None
    n = max((r.get("pos", 0) for r in rows), default=0)
    out = [(None, 0.0)] * n
    for r in rows:
        out[r["pos"] - 1] = (r.get("label"), r.get("conf_out") or 0.0)
    return out


def _print_outside(f, layout: dict, key: str, h=None) -> dict | None:
    """The text box of a page as it stands on the canvas of the book: where it runs beyond the edge, print is cut off in the pages (a page
    whose text is wider than the rest because the dewarping stretched it). Where the page has been read (`h`) its words say it, not the box: dirt or a
    piece of the mat above the page widens the box, and nothing of it is lost when it stays outside."""
    pl = (layout.get("place") or {}).get(key)
    cw_ch = (pl or {}).get("canvas") or layout.get("canvas")
    me = ((f or {}).get("measure") or {}) if f else {}
    tb = me.get("text_box")
    if pl and cw_ch and h is not None and len(h.words) > 20 and me.get("W") and me.get("mode") not in ("fullbleed", "spread") and not me.get("turned"):
        cw, ch = cw_ch
        sx, sy = pl["scale"] * me["W"] / max(1, h.page[2]), pl.get("scale_y", pl["scale"]) * me["H"] / max(1, h.page[3])
        far = []
        for t, conf, x0, y0, x1, y1 in h.words:
            if conf >= 70 and len(re.findall(r"[^\W\d_]", t)) >= 3:      # a word, not a figure on a ruler
                far.append(max(pl["dx"] + x1 * sx - cw, -(pl["dx"] + x0 * sx), pl["dy"] + y1 * sy - ch, -(pl["dy"] + y0 * sy)))
        out = sorted(v for v in far if v > 0.003 * cw)
        return {"mm": round(out[-1] / max(1.0, cw) * 133.0, 1), "pct": round(100.0 * out[-1] / max(1.0, cw), 1)} if len(out) >= 2 else None
    if not pl or not cw_ch or not tb or me.get("mode") in ("fullbleed", "spread") or me.get("turned") or me.get("ptype") in ("image", "blank"):      # (wide tables, plates and maps have a place of their own)
        return None
    cw, ch = cw_ch
    sc = pl["scale"]
    sy = pl.get("scale_y", sc)
    over = max(pl["dx"] + tb[2] * sc - cw, -(pl["dx"] + tb[0] * sc), pl["dy"] + tb[3] * sy - ch, -(pl["dy"] + tb[1] * sy))
    return {"mm": round(over / max(1.0, cw) * 133.0, 1), "pct": round(100.0 * over / max(1.0, cw), 1)} if over > 0.012 * cw else None


END_CAPTURES = 8          # the first and last captures of a book are where covers and spines are


def hands_on_print(project, pages: list) -> dict[int, float]:
    """capture -> share of the frame where a hand lies on the print, looked at in the raw picture of every capture (each once, kept in cache/hands.json):
    the same look for a capture taken by hand, by the automatic mode or imported."""
    from concurrent.futures import ThreadPoolExecutor
    from ..capture.presence import hand_look
    from ..core import governor as GV
    store = project.root / "cache" / "hands.json"
    try:
        known = json.loads(store.read_text())
    except (OSError, ValueError):
        known = {}
    want = {p.capture_id: p.file for p in pages if (p.overrides or {}).get("mode") not in ("cover", "spine", "flap", "foldout")}

    def look(item):
        cid, file = item
        try:
            st = (project.root / file).stat()
            stamp = [HANDS_VERSION, file, st.st_size, int(st.st_mtime)]
            old = known.get(str(cid))
            if old and old[0] == stamp:
                return cid, old
            img = cv2.imread(str(project.root / file), cv2.IMREAD_REDUCED_COLOR_2)
            return cid, [stamp, round(float(hand_look(img)["on_text"]), 4)] if img is not None else None
        except Exception:  # noqa: BLE001
            swallowed("verify.hands_on_print")
            return cid, None
    with ThreadPoolExecutor(max(1, GV.allowed(4))) as ex:
        got = {cid: v for cid, v in ex.map(look, want.items()) if v}
    try:
        tmp = store.with_suffix(".tmp")
        tmp.write_text(json.dumps({**known, **{str(c): v for c, v in got.items()}}))
        os.replace(tmp, store)
    except OSError:
        swallowed("verify.hands_on_print")
    return {cid: v[1] for cid, v in got.items()}


HANDS_VERSION = 1         # one more when the look at the hands changes


def _advise_hands(project, issues: list) -> None:
    """A hand on the print found by the check is kept like a finding of the scan, so that it stands in the list of what is open (and can be put away there)."""
    known = {r[0] for r in project.db.execute("SELECT capture_id FROM advice WHERE code='hand_in_picture'")}
    for i in issues:
        if i.code == "hand_in_picture" and i.capture not in known:
            project.db.execute("INSERT OR IGNORE INTO advice(capture_id, kind, part, code, severity, message, action, params, label, dismissed, created) VALUES (?,?,?,?,?,?,?,?,?,0,?)",
                               (i.capture, "hand", "", i.code, i.severity, i.message, i.action, "{}", i.label, time.time()))


def collect(project, res, hocrs: dict | None = None, labels: list | None = None) -> list[Issue]:
    """Collect all problems of a project (after process/export).

    Book-level pass over all pages: per-page assessment plus what needs context, such as the typical page size.
    """
    known = settled_labels(project, labels)             # (only for "is the number covered": the other number checks need the fresh labels of an export)
    numbers_read = bool(known) and any(l and l[0] for l in known)      # no number anywhere: the numbers were not read (no text recognition yet), so "covered" cannot be told
    pages = res.pages
    feats = res.feats
    from . import figures_out as _FO
    fig_boxes = _FO.boxes_by_page(project.root)
    sized = lambda pl: (float(pl.get("scale", 1.0)), float(pl.get("scale_y", pl.get("scale", 1.0))))      # noqa: E731
    sizes = {k: sized(pl) for k, pl in ((getattr(res, "layout", None) or {}).get("place") or {}).items()}
    def usual_size(of) -> tuple[float, float] | None:
        """Middle width and height of the straightened pages, each multiplied with what `of` says for its key."""
        got = [(feats[p.key]["measure"]["W"] * of(p.key)[0], feats[p.key]["measure"]["H"] * of(p.key)[1]) for p in pages if feats.get(p.key, {}).get("ok")]
        return (float(np.median([g[0] for g in got])), float(np.median([g[1] for g in got]))) if got else None
    on_sheet = lambda key: sizes.get(key, (1.0, 1.0))      # noqa: E731
    ref, ref_sheet = usual_size(lambda key: (1.0, 1.0)), usual_size(on_sheet)

    def judged(key: str, f, raw) -> list:
        """What `page_issues` finds, without a size that the layout has evened out."""
        got = page_issues(f, raw, ref)
        if any(c == "size_deviates" for _, c, _ in got) and not any(c == "size_deviates" for _, c, _ in page_issues(f, raw, ref_sheet, on_sheet(key))):
            got = [g for g in got if g[1] != "size_deviates"]
        return got
    issues: list[Issue] = []
    edges = _Edges(project.root)
    raw_cache: dict[int, dict] = {}
    hands = hands_on_print(project, pages)
    hand_seen: set[int] = set()
    gone = printkept.look(project, res, hocrs) if hocrs else {}      # words that were read and stand no longer on the finished page
    cropped_seen: set[int] = set()       # both halves of a double page share one capture: report it once
    for pos, p in enumerate(pages, 1):
        raw = raw_cache.get(p.capture_id)
        if raw is None:
            try:
                raw = json.loads((project.root / p.file).with_suffix(".json").read_text())
            except Exception:  # noqa: BLE001
                raw = {}
            if p.capture_id in hands:
                raw["hand_on_text"] = hands[p.capture_id]
            raw_cache[p.capture_id] = raw
        f = feats.get(p.key)
        files = {"raw": str(project.root / p.file)}
        dbg = list((project.root / "debug").glob(f"{Path(p.file).stem}_geo.jpg"))
        if dbg:
            files["analysis"] = str(dbg[0])
        if f and f.get("flat"):
            files["page"] = f["flat"]
        cut = _print_outside(f, (getattr(res, "layout", None) or {}), p.key, (hocrs or {}).get(p.key))
        for sev, code, params in judged(p.key, f, raw) + ([("warn", "print_outside", cut)] if cut else []) + (
                [("error", "words_removed", {"n": len(gone[p.key]), "words": ", ".join(gone[p.key][:6])})] if p.key in gone else []):
            # no printed number is normal (chapter openings, plates, empty pages); it only matters where the neighbours
            # do not tell the number either
            lab_now = known[pos - 1] if known and len(known) >= pos else (None, 0.0)      # the number as the export settled it (read, or counted from the neighbours)
            if code == "number_covered" and (not numbers_read or (p.label and (p.label_conf or 0) >= 0.7) or (lab_now[0] and lab_now[1] >= 0.7)):
                continue
            if code == "cropped":
                if p.capture_id in cropped_seen:
                    continue
                cropped_seen.add(p.capture_id)
            if code == "hand_in_picture":
                if p.capture_id in hand_seen:
                    continue
                hand_seen.add(p.capture_id)
            msg, act = describe(code, params)
            issues.append(Issue(pos, p.key, p.capture_id, sev, code, msg, act, p.label, files, params))
        done = (getattr(res, "renders", None) or {}).get(p.key)
        if done and f and f.get("ok") and f["measure"]["ptype"] in ("text", "chapter") and f["measure"].get("mode", "normal") == "normal":
            side = edges.of(p.key, done["color"])
            if side:
                params = {"side": side}
                msg, act = describe("edge_print", params)
                issues.append(Issue(pos, p.key, p.capture_id, "warn", "edge_print", msg, act, p.label, files, params))
        if hocrs and p.key in hocrs and f and f.get("ok") and f["measure"].get("mode") == "normal":
            for sev, code, params in fold_findings(hocrs[p.key], p.part):
                msg, act = describe(code, params)
                issues.append(Issue(pos, p.key, p.capture_id, sev, code, msg, act, p.label, files, params))
        if hocrs and p.key in hocrs and f and f.get("ok") and f["measure"]["ptype"] in ("text", "chapter"):
            conf = O.mean_conf(hocrs[p.key], fig_boxes.get(p.key))
            read = sum(len(w[0]) > 1 for w in hocrs[p.key].words)
            if conf < 0.7 and read >= 5 and not (read < 30 and (p.overrides or {}).get("redact")):      # (a page without words, or blacked out almost whole, says nothing about the reading)
                params = {"pct": conf * 100}
                msg, act = describe("ocr_uncertain", params)
                issues.append(Issue(pos, p.key, p.capture_id, "warn", "ocr_uncertain", msg, act, p.label, files, params))
    try:
        _advise_hands(project, issues)
    except Exception:  # noqa: BLE001
        swallowed("verify._advise_hands")
    try:                       # duplicates found by content while scanning (also covers and pictures without text)
        firsts = {}
        for pos, p in enumerate(pages, 1):
            firsts.setdefault(p.capture_id, (pos, p))
        for r in project.db.execute("SELECT capture_id, params FROM advice WHERE kind='dup'"):
            if r["capture_id"] in firsts:
                pos, p = firsts[r["capture_id"]]
                params = json.loads(r["params"] or "{}")
                if params.get("match", 1.0) < 0.25:             # advice of earlier versions: weak matches were blank shots of the same mat
                    continue
                if params.get("other") not in {q.capture_id for q in pages}:        # the other shot is gone (set aside or in the bin): settled
                    continue
                msg, act = describe("duplicate_image", params)
                issues.append(Issue(pos, p.key, p.capture_id, "warn", "duplicate_image", msg, act, p.label,
                                    {"raw": str(project.root / p.file)}, params))
    except Exception:  # noqa: BLE001
        swallowed("verify.collect")
    reps, first, softs = [], {}, []
    blurs = {r["id"]: json.loads(r["info"]).get("blur") for r in project.db.execute("SELECT id, info FROM captures WHERE info LIKE '%\"blur\"%'")}      # said by the scan
    for pos, p in enumerate(pages, 1):
        r = (raw_cache.get(p.capture_id) or {}).get("report") or {}
        if p.capture_id not in first:
            first[p.capture_id] = (pos, p)
            cov = float(r.get("coverage") or 0)
            if p.part in ("L", "R") and 0 < cov < 0.30 and not (p.overrides or {}).get("mode"):
                msg, act = describe("book_small", {"pct": cov * 100})
                issues.append(Issue(pos, p.key, p.capture_id, "warn", "book_small", msg, act, p.label, {"raw": str(project.root / p.file)}, {"pct": cov * 100}))
            reps.append((p.capture_id, float(r.get("brightness") or 0), float(r.get("cast") or 0)))
            softs.append((p.capture_id, float(r.get("sharpness") or 0)))
            blur = blurs.get(p.capture_id) or {}
            if blur.get("soft"):
                code = "blurred_part" if blur.get("partial") else "blurred_shot"
                msg, act = describe(code, {})
                issues.append(Issue(pos, p.key, p.capture_id, "warn", code, msg, act, p.label, {"raw": str(project.root / p.file)}, {"focusing": True} if blur.get("focusing") else {}))
    pictured = {p.capture_id for p in pages if p.ptype in ("image", "mixed", "blank", "chapter")}      # little fine print: the sharpness number is low by nature
    softs = [x for x in softs if x[0] not in pictured]
    for cid, params in soft_shots(softs):
        pos, p = first[cid]
        msg, act = describe("soft_shot", params)
        issues.append(Issue(pos, p.key, p.capture_id, "info", "soft_shot", msg, act, p.label, {"raw": str(project.root / p.file)}, params))
    for cid, params in light_shifts(reps):
        pos, p = first[cid]
        msg, act = describe("light_changed", params)
        issues.append(Issue(pos, p.key, cid, "warn", "light_changed", msg, act, p.label, {"raw": str(project.root / p.file)}, params))
    dup_seen: set[int] = set()
    for pos, other in repeated_pages([hocrs.get(p.key) if hocrs else None for p in pages]):
        p = pages[pos - 1]
        if p.capture_id in dup_seen:     # the second half of the same double page says the same
            continue
        dup_seen.add(p.capture_id)
        params = {"other": other}
        msg, act = describe("double_capture", params)
        issues.append(Issue(pos, p.key, p.capture_id, "warn", "double_capture", msg, act, p.label,
                            {"raw": str(project.root / p.file)}, params))
    for pos, params in caption_gaps([hocrs.get(p.key) if hocrs else None for p in pages]):
        p = pages[pos - 1]
        msg, act = describe("number_gap", params)
        issues.append(Issue(pos, p.key, p.capture_id, "warn", "number_gap", msg, act, p.label, {"raw": str(project.root / p.file)}, params))
    if labels:
        spans = goal.ranges(project)
        for pos, sev, code, params in label_issues(pages, labels):
            if code == "page_missing" and spans and not goal.between(spans, params["a"], params["b"]):
                continue                                         # not part of what is meant to be scanned
            p = pages[pos - 1]
            msg, act = describe(code, params)
            issues.append(Issue(pos, p.key, p.capture_id, sev, code, msg, act, p.label,
                                {"raw": str(project.root / p.file)}, params))
    for pos, params in dead_links(project.root, [p.key for p in pages]):
        p = pages[pos - 1]
        msg, act = describe("qr_dead", params)
        issues.append(Issue(pos, p.key, p.capture_id, "info", "qr_dead", msg, act, p.label, {"raw": str(project.root / p.file)}, params))
    small = {i.capture for i in issues if i.code == "book_small"}
    order = sorted({p.capture_id for p in pages})
    ends = set(order[:END_CAPTURES]) | set(order[-END_CAPTURES:])
    for i in [i for i in issues if i.code == "gutter_wrong" and i.severity == "error" and i.capture in ends and i.capture not in small]:
        msg, act = describe("maybe_cover", {})                       # a failed split among the first or last captures: a cover shot as a double page
        issues.append(Issue(i.pos, i.key, i.capture, "warn", "maybe_cover", msg, act, i.label, i.files, {}))
        small.add(i.capture)
    for i in issues:                                  # a closed book (cover, back) split as if it were a double page: the split is no error, the capture kind is what to set
        if i.code in ("gutter_wrong", "print_removed", "words_removed") and i.severity == "error" and i.capture in small:
            i.severity = "warn"
    from ..core import autofix as AF
    annotate(issues, feats, hocrs, getattr(res, "renders", None))
    issues, notes = AF.split(issues)                  # what jbs settled by itself is logged, not shown as a finding
    AF.save(project, notes)
    issues.sort(key=lambda i: (SEV_ORDER[i.severity], i.pos))
    (project.root / "cache" / "issues.json").write_text(json.dumps([asdict(i) for i in issues], indent=1, ensure_ascii=False))
    edges.save()
    return issues


def letters_at_fold(h, part: str) -> float | None:
    """How wide the letters of the words beside the fold are, compared with those in the rest of the lines (1 = the same); None with too few words to tell."""
    ws = [w for w in h.words if w[1] >= 60 and len(w[0]) >= 4 and w[0].isalpha()]
    if len(ws) < 40:
        return None
    left, right = np.percentile([w[2] for w in ws], 5), np.percentile([w[4] for w in ws], 95)
    band = 0.15 * (right - left)
    wide = lambda w: (w[4] - w[2]) / len(w[0])      # noqa: E731
    near = [wide(w) for w in ws if (w[4] > right - band if part == "L" else w[2] < left + band)]
    rest = [wide(w) for w in ws if not (w[4] > right - 2 * band if part == "L" else w[2] < left + 2 * band)]
    return float(np.median(near) / np.median(rest)) if len(near) >= 8 and len(rest) >= 20 else None


def finger_left(picture: str | None) -> bool:
    """Does the finished page still show a finger: a compact spot in the colour of skin beside the print?"""
    img = cv2.imread(picture, cv2.IMREAD_REDUCED_COLOR_8) if picture else None
    if img is None:
        return False
    hue, sat, val = cv2.split(cv2.cvtColor(img, cv2.COLOR_BGR2HSV))
    skin = (((hue < 18) | (hue > 172)) & (sat > 60) & (val > 90)).astype(np.uint8)
    skin = cv2.morphologyEx(skin, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    _n, _lab, st, _c = cv2.connectedComponentsWithStats(skin, connectivity=8)
    return any(a > 0.001 * skin.size and (x > 0.8 * skin.shape[1] or x + w < 0.2 * skin.shape[1]) for x, _y, w, _h, a in st[1:])


def annotate(issues: list[Issue], feats: dict, hocrs: dict | None = None, renders: dict | None = None) -> None:
    """Facts that decide whether a note needs a look (core/autofix.py): the sheet size does not matter when the type area has the usual size,
    a cut border does not matter when the print lies well inside, few text lines do not matter on a chapter page or when all page edges
    were found."""
    tbs = [m["text_box"] for f in feats.values() if f.get("ok") for m in [f.get("measure") or {}]
           if m.get("ptype") == "text" and m.get("mode") == "normal" and m.get("text_box")]
    mw = float(np.median([b[2] - b[0] for b in tbs])) if len(tbs) >= 10 else 0.0
    mh = float(np.median([b[3] - b[1] for b in tbs])) if len(tbs) >= 10 else 0.0
    for i in issues:
        me = (feats.get(i.key) or {}).get("measure") or {}
        tb, W, H = me.get("text_box"), me.get("W"), me.get("H")
        if i.code == "size_deviates" and tb and mw and abs((tb[2] - tb[0]) - mw) < 0.08 * mw and abs((tb[3] - tb[1]) - mh) < 0.08 * mh:
            i.params["same_type_area"] = True
        elif i.code == "cropped" and tb and W and H:
            part = i.key[-1:]
            margin = {"left": tb[0] / W, "right": (W - tb[2]) / W, "top": tb[1] / H, "bottom": (H - tb[3]) / H}
            own = SIDES.get(part, {})
            sides = [("left" if part == "L" else "right") if own.get(s.strip()) == "outer" else own[s.strip()]
                     for s in str(i.params.get("sides", "")).split(",") if s.strip() in own]
            if sides and all(margin[x] >= 0.03 for x in sides):
                i.params["margin_ok"] = True
        elif i.code == "few_lines":
            edges = me.get("edges") or {}
            if me.get("ptype") == "chapter" or (edges and all(edges.get(k) for k in ("top", "bottom", "left", "right"))):
                i.params["lines_ok"] = True
            elif (h := (hocrs or {}).get(i.key)) is not None and sum(len(w[0]) > 1 for w in h.words) >= 2 and O.mean_conf(h) >= 0.85:
                i.params["lines_ok"] = True                    # a short page, and every word of it was read well
        elif i.code == "text_compressed" and (hocrs or {}).get(i.key) is not None:
            pitch = letters_at_fold(hocrs[i.key], i.key[-1:])
            if pitch is not None and pitch >= 0.88:
                i.params["letters_ok"] = True
        elif i.code == "print_removed":
            light = (feats.get(i.key) or {}).get("light") or {}
            if float(light.get("occluded_core") or 0) < 0.02:              # nothing lay on the type area; what is gone stood beside it
                if finger_left(((renders or {}).get(i.key) or {}).get("color")):
                    i.severity, i.code, i.params = "warn", "finger_left", {}
                    i.message, i.action = describe("finger_left", {})
                else:
                    i.params["outside"] = True


def print_issues(project, issues: list[Issue], title: str = "Check result", limit: int = 40) -> None:
    """Show the findings as a console table with the most useful follow-up commands."""
    if not issues:
        console.print("[green]All clear - no problems found.[/]")
        return
    n_err = sum(i.severity == "error" for i in issues)
    n_warn = sum(i.severity == "warn" for i in issues)
    t = Table(title=f"{title}: {n_err} errors, {n_warn} warnings", show_lines=False)
    for c in ("", "Pos", "Page", "Scan", "Problem", "Suggestion"):
        t.add_column(c, overflow="fold")
    shown = [i for i in issues if i.severity != "info"][:limit]
    for i in shown:
        t.add_row(SEV_ICON[i.severity], str(i.pos), i.label or "-", f"s{i.capture:06d}", i.message, i.action)
    console.print(t)
    if len(issues) > len(shown):
        console.print(f"[dim]… {len([x for x in issues if x.severity != 'info']) - len(shown)} more, see the report.[/]")
    worst = next((i for i in issues if i.severity == "error"), None) or next((i for i in issues if i.severity == "warn"), None)
    if worst:
        console.print(f"Inspect: [bold]open {worst.files.get('analysis') or worst.files.get('raw')}[/]")
    console.print(f"Rescan: [bold]jbs scan {project.name} --replace <pos>[/]   "
                  f"(pos from the table)   ·   Recompute: [bold]jbs export {project.name} --force[/]")


def issues_markdown(issues: list[Issue], project_name: str, chapters: list[tuple[int, str]] | None = None) -> list[str]:
    """Findings as tables. In a long book (many findings, known chapters) they are grouped by chapter, in page order."""
    if not issues:
        return ["None - all in the green"]
    head = ["| | Pos. | Page | Scan | Problem | Suggestion | Files |", "|---|---|---|---|---|---|---|"]
    ico = {"error": "x", "warn": "!", "info": "i"}

    def row(i: Issue) -> str:
        links = " · ".join(f"[{k}]({v})" for k, v in i.files.items())
        redo = f"`jbs scan {project_name} --replace {i.pos}`" if i.severity != "info" else ""
        return f"| {ico[i.severity]} | {i.pos} | {i.label or '-'} | s{i.capture:06d} | {i.message} | {i.action} {redo} | {links} |"

    if not chapters or len(chapters) < 2 or len(issues) < 20:
        return head + [row(i) for i in issues]
    starts = sorted(chapters)
    groups: dict[int, list[Issue]] = {}
    for i in sorted(issues, key=lambda x: (x.pos, SEV_ORDER[x.severity])):
        k = max([n for n, (pos, _) in enumerate(starts) if pos <= i.pos], default=-1)
        groups.setdefault(k, []).append(i)
    md = []
    for k, items in sorted(groups.items()):
        title = starts[k][1] if k >= 0 else "Before the first chapter"
        first = starts[k][0] if k >= 0 else 1
        last = starts[k + 1][0] - 1 if k + 1 < len(starts) else None
        n_bad = sum(i.severity != "info" for i in items)
        md += ["", f"### {title} (from page {first}{f' to {last}' if last else ''}) - {n_bad} to check", ""] + head + [row(i) for i in items]
    return md


RESCAN = {"text_lost_at_fold": "the last characters at the fold are too narrow to read",
          "object_on_text": "an object covers print", "hand_in_picture": "a hand covers print in a picture",
          "gutter_wrong": "the page split at the gutter is uncertain", "no_page": "no page was found", "number_covered": "the page number is covered",
          "text_at_gutter": "text runs into the gutter"}


def rescan_lines(issues: list[Issue], pages, labels=None) -> list[str]:
    """Pages worth scanning again while the book is at hand, by what is wrong: with the printed number where it was read (a number that is
    only presumed - inferred from the neighbours or read unsurely - stands with a tilde) and the scan it came from."""
    by_pos = {i + 1: p for i, p in enumerate(pages)}
    out = []
    for code, why in RESCAN.items():
        hits = sorted({i.pos for i in issues if i.code == code and i.severity != "info"})
        if not hits:
            continue
        names = []
        for pos in hits:
            p = by_pos.get(pos)
            lab = getattr(p, "label", None)
            conf = getattr(p, "label_conf", None)
            if labels and len(labels) >= pos and labels[pos - 1][0]:
                lab, conf = labels[pos - 1]                              # the number the export settled on, with its sureness
            sure = lab and (getattr(p, "label_src", "") == "manual" or (conf is not None and conf >= 0.6))
            names.append((f"{lab}" if sure else f"~{lab}" if lab else f"no.{pos}") + f" (scan {p.capture_id})" if p is not None else f"no.{pos}")
        out.append(f"- Scan again while you still have the book ({why}, {len(hits)} page{'s' if len(hits) != 1 else ''}): " + ", ".join(names[:40])
                   + (" ..." if len(names) > 40 else "") + "; a page number with ~ is presumed, not read surely")
    return out


def offer_rescan(project, issues: list[Issue]) -> int | None:
    """Ask (in a terminal only) whether a problematic page should be rescanned right away."""
    errs = [i for i in issues if i.severity in ("error", "warn")]
    if not errs or not sys.stdin.isatty():
        return None
    from rich.prompt import Prompt
    ans = Prompt.ask("Rescan a page now? Enter the position (Enter = no)", default="")
    if ans.strip().isdigit():
        return int(ans)
    return None
