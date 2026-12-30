"""Processing orchestration: raw image -> flat, dewarped, illumination-corrected page -> book-wide layout -> 3 variants."""
from __future__ import annotations

import copy
import json
import math
import os
import hashlib
import shutil
import time
from contextlib import closing
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, ThreadPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass
from functools import partial
from pathlib import Path

import cv2
from PIL import Image
import numpy as np
from rich.console import Console

from . import geometry as G
from . import light as Lt
from . import objects as O
from ..core import governor as GV
from ..core import looked
from ..core import mended as MD
from ..core import progress as PG
from ..core import quick
from .closed import mark_covers
from . import covershot, foldout, printkept, redact, sheets, unaltered
from .upright import TURNS, upright
from .turned import lying, turn_of_page
from ..output.figures_out import boxes_of
from .composite import merge_spreads, stitch_groups
from .figures import figure_mask, print_mask
from ..capture.presence import _skin_from_outside
from .gloss import clear_cones, combine_glare, crop_to_colour, flatten_cover
from .spine import stitch_spine
from .layout import book_layout, measure_page
from .pageclean import (outside_to_paper, clamp_mask, wipe_above_band, wipe_foot_streaks, wipe_mat_strips, wipe_ruler_sides, wipe_ruler_strips, clean_fragments, clean_outer_edge, crop_to_pagemask, detect_mode, edge_ink, prune_interior,
                        remove_edge_clamps, trim_paper_strip, intruding_only, limit_removal, band_cover, attached_to_outside, gutter_squeeze, gutter_ink, text_columns)
from ..core.project import EXTRA, Page, Project
from .render import quality_params, render_page
from ..core.system import available_gb, keeps_awake, worker_init
from ..core.utils import COVER_VERSION, GEOMETRY_VERSION, MEASURE_VERSION, MEASURED, PARAMS_VERSION, RENDER_VERSION, stable_hash, workers

HAND_KEYS = ("erase", "picture", "crop", "bright", "recolor", "retype", "tilt", "contrast", "blackpt", "spots", "corners")      # what the editor sets by hand and the renderer applies
NO_GEOMETRY = (*HAND_KEYS, "label", "mark", "separator", "doc_start", "doc_name", "doc_type")      # said about a page, but nothing process_capture looks at: a corrected page number or a wiped spot must not straighten the capture again
from ..core.log import swallowed

from ..core import term  # noqa: E402
console = Console()


LOW_MEMORY_GB = 1.2          # below this much free memory only one task runs at a time


HANG_S = 600                 # one capture or page takes seconds, on a slow and busy computer a minute or two: after ten minutes its worker hangs
GIVE_UP = 3                  # after so many tasks that cost their worker every time the fault is not in the pictures


class Hung(BrokenProcessPool):
    """Workers that did not come back were ended; `keys` are the tasks they had."""
    def __init__(self, keys: list):
        super().__init__(f"no answer after {HANG_S} s")
        self.keys = keys


def end_workers(ex) -> None:
    """End the processes of a pool at once (shutdown() would wait for the one that hangs). The pool takes nothing more after that."""
    for proc in list((getattr(ex, "_processes", None) or {}).values()):
        try:
            proc.kill()
        except (OSError, ValueError):
            pass


def rolling(ex, items, nmax: int):
    """Runs tasks on the pool with at most `nmax` in flight and yields (key, future) as they finish. Unlike submitting everything at
    once this lets the number of parallel tasks shrink to one when the computer runs short of memory (a 2000 page book takes hours;
    other programs come and go), and grow again afterwards. items: iterable of (key, fn, args)."""
    pending: dict = {}
    since: dict = {}                      # when each task was given to a worker (never more tasks than workers: none waits in line)
    it = iter(items)
    exhausted = False

    def limit() -> int:
        free = available_gb()
        return 1 if (free is not None and free < LOW_MEMORY_GB) else GV.allowed(nmax)      # the scan comes first
    try:
        while pending or not exhausted:
            while not exhausted and len(pending) < limit():
                try:
                    key, fn, args = next(it)
                except StopIteration:
                    exhausted = True
                    break
                fu = ex.submit(fn, *args)
                pending[fu], since[fu] = key, time.monotonic()
            if not pending:
                break
            done, _ = wait(pending, timeout=2, return_when=FIRST_COMPLETED)
            PG.checkpoint()
            for f in done:
                since.pop(f)
                yield pending.pop(f), f
            hung = [k for f, k in pending.items() if time.monotonic() - since[f] > HANG_S and not f.done()]
            if hung:
                end_workers(ex)
                raise Hung(hung)
    except BaseException:                  # cancelled (or closed): what has not started yet is not computed any more
        for f in pending:
            f.cancel()
        raise


def pooled(tasks: dict, nw: int, init):
    """Runs the tasks {key: (fn, args)} in worker processes and yields (key, future). A worker that was killed (usually memory) or hangs costs neither
    the other tasks nor the run: a new pool with fewer workers takes what is left. A task that costs its worker twice while it runs alone (or hangs
    twice) is given up and yielded with None. Use it with closing(), so that the workers end with the loop."""
    tasks, now, strikes, given_up = dict(tasks), nw, {}, 0
    while tasks:
        try:
            with ProcessPoolExecutor(now, initializer=init) as ex:
                for key, fu in rolling(ex, [(k, *t) for k, t in tasks.items()], now):
                    if isinstance(fu.exception(), BrokenProcessPool):
                        raise fu.exception()
                    tasks.pop(key)
                    yield key, fu
        except BrokenProcessPool as e:
            swallowed("pipeline.pool_broken")
            blamed = e.keys if isinstance(e, Hung) else [next(iter(tasks))] if now == 1 else []       # alone at work: it was this one
            for key in blamed:
                strikes[key] = strikes.get(key, 0) + 1
                if strikes[key] >= 2:
                    given_up += 1
                    if given_up > GIVE_UP:
                        raise
                    tasks.pop(key)
                    yield key, None
                    now = nw
            if not blamed:
                now = max(1, now // 2)
            if tasks:
                console.print(f"[yellow]A worker was lost ({len(tasks)} left): going on with {now} worker{'s' if now > 1 else ''}")


def black_points(pages, per_page: dict[str, float], book: float, window: int = 12, step: float = 2.5) -> dict[str, float]:
    """Black point per page: the median of the text pages around it (+-window), so that a stretch scanned in other light does not
    drag the rest of the book along. Where it stays within `step` of the book-wide value, the book-wide value is used (stable,
    and the render cache stays valid). Pages without a measurement (pictures, covers) take the value of their neighbours."""
    keys = [p.key for p in pages]
    vals = [per_page.get(k) for k in keys]
    out: dict[str, float] = {}
    for i, k in enumerate(keys):
        near = [v for v in vals[max(0, i - window): i + window + 1] if v is not None]
        loc = float(np.clip(np.median(near), 0, 60)) if near else book
        out[k] = book if abs(loc - book) < step else round(loc, 1)
    return out


def tone_gains(pages, feats: dict, window: int = 60) -> dict[str, list[float]]:
    """keep_paper_tone keeps the natural paper tone of each page, which drifts with the daylight. Evens it out over the book:
    each text page is pulled to the median tone of the text pages around it (+-window, wide: the paper of one book is one tone); small differences are left alone
    (below 1 %), large ones are limited to +-10 %. Returns key -> channel gains (B, G, R); pages without a tone get nothing."""
    keys = [p.key for p in pages]
    tones = []
    for k in keys:
        f = feats.get(k) or {}
        t = (f.get("light") or {}).get("tone")
        tones.append(np.array(t, np.float32) if t and f.get("ok") and f["measure"]["ptype"] == "text" else None)
    out = {}
    for i, k in enumerate(keys):
        if tones[i] is None:
            continue
        near = [t for t in tones[max(0, i - window): i + window + 1] if t is not None]
        gain = np.median(np.stack(near), axis=0) / np.maximum(tones[i], 1e-3)
        gain = gain / gain.max() if gain.max() > 1.0 else gain                  # never brighten beyond white
        if np.abs(gain - 1).max() >= 0.01:
            out[k] = [round(float(x), 3) for x in np.clip(gain, 0.9, 1.1)]
    return out


def brighten_print(img: np.ndarray) -> np.ndarray:
    """Maps and posters are not light-corrected (their colours are content), but the scanner photographs them dim
    and tinted: stretch so that the brightest paper becomes white, the same gain in the whole picture."""
    top = np.percentile(img.reshape(-1, 3), 98.5, axis=0)          # per channel: also removes the colour cast
    gain = np.clip(238.0 / np.maximum(top, 1.0), 1.0, 1.4)
    gain = np.minimum(gain, gain.min() * 1.15)                     # correct a cast, but never recolour a blue cover
    return np.clip(img.astype(np.float32) * gain, 0, 255).astype(np.uint8)


def auto_erase(pl: dict, f: dict, canvas: tuple) -> dict:
    """The placement of a page with the strip above its running head wiped out where the measuring found marks of the cutting mat there (`junk_top`, in the straightened page):
    as an area to be rubbed out, in shares of the finished page, so that it is part of what the render hash looks at."""
    jt = (f.get("measure") or {}).get("junk_top")
    if not jt or not canvas or not canvas[1]:
        return pl
    share = (float(jt) * float(pl.get("scale_y", pl.get("scale", 1.0))) + float(pl.get("dy", 0.0))) / float(canvas[1])
    if not 0.0 < share < 0.3:
        return pl
    return {**pl, "erase": list(pl.get("erase") or []) + [[0.0, 0.0, 1.0, round(share + 0.002, 4)]]}


def write_same(path: Path, img: np.ndarray, params: list | None = None) -> None:
    """Writes a picture only if the file is not the same already: a straightening that comes out as before keeps the file (and its time), so that what was made from
    it (the finished pages) is found in the cache instead of made again."""
    ext = Path(path).suffix or ".jpg"
    ok, buf = cv2.imencode(ext, img, params or [])
    if not ok:
        raise OSError(f"could not encode {path}")
    data = buf.tobytes()
    try:
        if Path(path).stat().st_size == len(data) and Path(path).read_bytes() == data:
            return
    except OSError:
        pass
    Path(path).write_bytes(data)


def cover_page(img: np.ndarray, out: Path, key: str, flat_already: bool = False, reason: str = "cover") -> dict:
    """Closed book: straightened to its outline, colours kept, no paper processing."""
    flat = brighten_print(img if flat_already else flatten_cover(img))
    fp = out / f"{key}_flat.jpg"
    write_same(fp, flat, [cv2.IMWRITE_JPEG_QUALITY, 93])
    write_same(out / f"{key}_imask.png", np.zeros((flat.shape[0] // 4, flat.shape[1] // 4), np.uint8))
    meas = {"W": flat.shape[1], "H": flat.shape[0], "ink": 0.0, "image_frac": 1.0, "folio": None, "header": None,
            "pitch": None, "ptype": "image", "text_box": None, "image_boxes": [], "mode": "fullbleed",
            "mode_auto": "fullbleed", "mode_reason": reason, "mode_manual": True, "margin_slope": 0.0, "edge_ink": {}}
    model = G.PageModel(part="F", ok=True, scale=1.0, source="cover", edges={})
    return {"key": key, "ok": True, "model": model.to_dict(), "skew": 0.0, "shear": 0.0, "measure": meas,
            "light": {"special": True, "occluded": 0.0, "occluded_core": 0.0, "glare": 0.0}, "flat": str(fp)}


LOPSIDED = 0.5            # imbalance of the two halves from which the first gutter candidate is doubted
UNEVEN, EVEN = 0.33, 0.2  # two pages of print whose widths differ by more than the first: another fold is looked for that brings them below the second
PRINTED = 5               # lines of text that make a page one of print (a flap, a fold-out map or a blank page is as wide as it likes)
EXT = 0.06                # overlap beyond the gutter (share of the page width), then cut in the gutter margin


def _try_gutter(img: np.ndarray, keys: list[str], layout: str, settings: dict, priors: dict | None, cand):
    """Try one gutter candidate end to end: fit, unwrap, deskew, crop.

    The score (lower is better) combines text cut at the gutter with the width imbalance of the two halves.
    """
    models, dbg, objmask, pagemask = G.analyze_capture(img, layout, settings.get("focal_factor", 0.85), priors=priors,
                                                       debug=True, spine=cand)
    # both halves of a book bulge about alike: a page that comes out far more magnified than its partner is a
    # fit gone wrong (it would be printed too small) - fit it again, starting from the partner
    if len(models) == 2 and all(m.ok for m in models):
        mag = [float(np.median(m.k(np.linspace(m.x_spine, m.x_outer, 9), 0.5 * (m.y_top + m.y_bottom)))) for m in models]
        for i in (0, 1):
            if mag[i] > 1.12 * mag[1 - i]:
                start = {models[i].part: list(models[1 - i].coef)}
                again = G.analyze_capture(img, layout, settings.get("focal_factor", 0.85), priors=start, spine=cand)[0][i]
                if again.ok and float(np.median(again.k(np.linspace(again.x_spine, again.x_outer, 9),
                                                        0.5 * (again.y_top + again.y_bottom)))) < mag[i] - 0.05:
                    models[i] = again
    stage, cut, widths, gaps = [], 0.0, [], []
    for key, m in zip(keys, models):
        if not m.ok:
            stage.append(None)
            continue
        ext = EXT if layout == "double" else 0.0
        try:
            flat, (obj, pm) = G.unwrap_page(img, m, extra_small=[objmask, pagemask], ext=ext)
        except (cv2.error, ValueError):        # a degenerate model asks for a huge or empty page: this page fails, the capture goes on
            stage.append(None)
            continue
        ext_px = m.pose.get("fold_px", 0) if ext else 0
        flat, skew = G.residual_deskew(flat)
        if skew:
            Hh, Ww = obj.shape[:2]
            rm = cv2.getRotationMatrix2D((Ww / 2, Hh / 2), skew, 1.0)
            obj = cv2.warpAffine(obj, rm, (Ww, Hh), flags=cv2.INTER_NEAREST)
            pm = cv2.warpAffine(pm, rm, (Ww, Hh), flags=cv2.INTER_NEAREST)
        flat, (obj, pm), cinfo = G.crop_to_gutter(flat, m.part, ext_px, [obj, pm])
        gaps.append(cinfo.get("gap"))
        c = G.spine_cut_metric(flat, m.part, obj) if layout == "double" else 0.0
        cut = max(cut, c)
        widths.append(flat.shape[1])
        stage.append([m, flat, obj, skew, pm])
    imb = abs(widths[0] - widths[1]) / max(1, np.mean(widths)) if len(widths) == 2 else 0.0
    score = cut + max(0.0, imb - 0.25)
    att = {"spine": cand[3] if cand else "none", "cut": round(cut, 3), "imbalance": round(imb, 3),
           "score": round(score, 3), "gutter_gap_px": [g for g in gaps]}
    return score, models, dbg, (objmask, pagemask), stage, att


def _sideways(stage: list) -> bool:
    """Do the lines of print run down a page of this run (a wide table set sideways)?"""
    for st in stage or []:
        if st and lying(cv2.cvtColor(st[1], cv2.COLOR_BGR2GRAY)):
            return True
    return False


def _fit_gutter(img: np.ndarray, keys: list[str], layout: str, settings: dict, priors: dict | None) -> tuple:
    """Try the gutter candidates in turn until the cut does not split any text.

    The first candidate is the fold found in the picture. Another one only replaces it if it splits clearly less text:
    unequal halves alone are no reason, a fold-out map makes them unequal and a line through the map would "even" them.
    Two pages of print are as wide as each other, though: there an even fold that cuts no print is the right one.

    Returns (best run = (score, models, debug picture, masks, stage per page), what was tried).
    """
    cands = [None]
    if layout == "double":
        try:
            cands = [(a, b, st, nm) for a, b, st, nm in G.capture_spine_candidates(img)]
        except Exception:  # noqa: BLE001
            cands = [None]
    attempts, runs, doubt, uneven = [], [], False, False
    for ci, cand in enumerate(cands[:5]):
        score, models, dbg, objmask, stage, att = _try_gutter(img, keys, layout, settings, priors, cand)
        attempts.append(att)
        runs.append((score, models, dbg, objmask, stage, att["cut"]))
        if ci == 0:
            doubt = att["imbalance"] >= LOPSIDED and _sideways(stage)          # sideways tables and rules fool the search for the fold
            uneven = (layout == "double" and att["imbalance"] >= UNEVEN and att["cut"] < 0.25 and len(models) == 2 and all(stage)
                      and all(m.n_lines >= PRINTED for m in models))
        if uneven and ci:
            if all(stage) and att["imbalance"] < EVEN and att["imbalance"] < attempts[0]["imbalance"] - 0.2 and att["cut"] <= max(0.02, attempts[0]["cut"]):
                return runs[-1][:5], attempts
            if not doubt:
                continue
        if att["cut"] < 0.25 and stage and all(stage) and not uneven and (not doubt or att["imbalance"] < 0.25):
            break          # good enough: the first candidate wins as long as it splits no text and both pages came out
        if ci >= 3 and not doubt:
            break
    if uneven and not doubt:
        return runs[0][:5], attempts[:1]       # nothing better was found: the fold seen in the picture stays (and nothing was corrected)
    # still suspicious -> shift the gutter line systematically (fine search around the best candidate)
    if layout == "double" and min(r[5] for r in runs) >= 0.25 and cands and cands[0] is not None and cands[0][3] != "fold":
        base = min(zip([r[0] for r in runs], cands[:len(runs)]), key=lambda t: t[0])[1]
        for off in (-12, 12, -24, 24, -40, 40):
            cand = (base[0], base[1] + off, base[2], f"{base[3]}{off:+d}")
            score, models, dbg, objmask, stage, att = _try_gutter(img, keys, layout, settings, priors, cand)
            attempts.append(att)
            runs.append((score, models, dbg, objmask, stage, att["cut"]))
            if att["cut"] < 0.15:
                break
    # choose an alternative only if it is clearly better than the first candidate
    best = runs[0]
    for r in runs[1:]:
        pages_lost = not all(best[4]) and all(r[4])                 # the first one could not even flatten a page
        if pages_lost or r[5] < best[5] - 0.15:
            best = r
    first = attempts[0]["imbalance"]                       # a fold that leaves one page twice as wide as the other is a wrong fold
    if doubt and best is runs[0]:
        even = [(a["imbalance"], i) for i, a in enumerate(attempts) if a["cut"] < 0.25 and a["imbalance"] < first - 0.3 and all(runs[i][4])]
        if even:
            best = runs[min(even)[1]]
    return best[:5], attempts


PLATE_PAPER = 0.35        # share of blank paper from which a coloured page counts as a plate with margins (a map has none)


def lines_run_to(words: np.ndarray, edge: int) -> int:
    """How far the lines of print that begin inward of column `edge` run on beyond it: a caption is often wider than its picture, and its one or
    two lines are too little ink to count as a column of print."""
    H, W = words.shape
    joined = cv2.morphologyEx(words.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((1, max(3, W // 40)), np.uint8))
    _n, _lab, st, _ = cv2.connectedComponentsWithStats(joined, connectivity=8)
    x0, w, h = st[1:, cv2.CC_STAT_LEFT], st[1:, cv2.CC_STAT_WIDTH], st[1:, cv2.CC_STAT_HEIGHT]
    over = (x0 < edge) & (x0 + w > edge) & (w > 0.08 * W) & (h < 0.05 * H)
    return int((x0 + w)[over].max()) if over.any() else edge


def clear_plate_margin(flat: np.ndarray, part: str) -> np.ndarray:
    """A colour plate has white margins. What lies in the outer one beyond the pictures and their captions (a hand holding
    the page, the block of pages, the table) becomes paper. Maps and full-bleed pages are left as they are."""
    if part not in ("L", "R"):
        return flat
    gray = cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY)
    if float((gray > 180).mean()) < PLATE_PAPER:
        return flat
    mirrored = part == "L"                                     # from here on the outer edge is on the right
    page = np.ascontiguousarray(flat[:, ::-1] if mirrored else flat)
    H, W = gray.shape
    skin = _skin_from_outside(page, reach=0.82)
    reached = np.nonzero(skin.sum(axis=0) > 0.02 * skin.shape[0])[0]
    reached = reached[reached > 0.55 * skin.shape[1]]
    stop = int(reached[0] / skin.shape[1] * W) if len(reached) else W
    # a hand can look like a picture: only what stands mostly inward of it counts
    boxes = [b for b in boxes_of(page) if (b[0] + b[2]) / 2 < stop]
    if not boxes:
        return flat
    edge = max(min(x1, stop) for _x0, _y0, x1, _y1 in boxes)
    words = print_mask(page) > 0
    columns = np.nonzero(words.mean(axis=0) > 0.03)[0]
    columns = columns[columns < stop]
    if len(columns):
        edge = max(edge, int(columns[-1]))
    edge = max(edge, min(stop, lines_run_to(words, edge)))
    cut = int(edge + 0.025 * W)
    if cut >= W - 2:
        return flat
    out = page.copy()
    paper = np.median(page[gray[:, ::-1 if mirrored else 1] > 180].reshape(-1, 3), axis=0)
    out[:, cut:] = paper.astype(np.uint8)
    return out[:, ::-1].copy() if mirrored else out


def _special_page(img: np.ndarray, m, flat, pm, skew, objmask, pagemask, layout: str, ovm: str | None, faithful: bool = False) -> list:
    """A page whose content is not paper (map, photo, full-bleed): no illumination or object correction.

    Returns [model, flat, object mask, picture mask, light figures, corrected, skew].
    """
    # full-bleed/poster/double picture: content is not paper - no illumination/object correction;
    # small remnants outside the page area are left untouched
    lst = {"paper_mean": 0.0, "unevenness": 0.0, "shadow_depth": 0.0, "image_frac": 1.0, "special": True}
    if layout == "double" and m.part in ("L", "R") and ovm != "spread":
        # Re-unwrap without the gutter overlap but with a little extra at the outer edge (nothing of the map is lost)
        flat2, (obj2, pm2) = G.unwrap_page(img, m, extra_small=[objmask, pagemask], ext=EXT, outer_pad=MAP_OUTER_PAD)
        flat, _sk = G.residual_deskew(flat2)
        pm = pm2
        if _sk:
            hh2, ww2 = pm.shape[:2]
            pm = cv2.warpAffine(pm, cv2.getRotationMatrix2D((ww2 / 2, hh2 / 2), _sk, 1.0), (ww2, hh2), flags=cv2.INTER_NEAREST)
    flat_s, pm_s = flat, pm
    flat_s, pm_s = crop_to_pagemask(flat_s, pm_s)
    if layout == "double" and m.part in ("L", "R") and ovm != "spread":
        flat_s = trim_paper_strip(flat_s, "right" if m.part == "L" else "left")
    nrem = 0
    if not faithful:
        flat_s, nrem = remove_edge_clamps(flat_s)
    flat_s = brighten_print(flat_s)
    if not faithful:
        flat_s = clear_plate_margin(flat_s, m.part)
    lst["edge_objects_removed"] = nrem
    imask = np.zeros(flat_s.shape[:2], np.uint8)
    return [m, flat_s, np.zeros(flat_s.shape[:2], np.uint8), imask, lst, flat_s.copy(), skew]


def hands_to_the_edge(flat: np.ndarray, part: str) -> tuple[np.ndarray, np.ndarray]:
    """Fingers that reach into a flat page from its outer, upper or lower edge, as two masks: the skin itself, and what
    to fill - the skin widened (nail, plaster, its shadow) and continued to the outer edge. Beside a finger there is only
    margin, page stack and table, and a finger seen only as far as the paper leaves its other half standing."""
    H, W = flat.shape[:2]
    mirrored = part == "L"                                     # from here on the outer edge is on the right
    skin = _skin_from_outside(flat[:, ::-1] if mirrored else flat, reach=0.82 if part in ("L", "R") else None)
    sh, sw = skin.shape
    fill = np.zeros_like(skin)
    n, lab, st, _ = cv2.connectedComponentsWithStats(skin, 8)
    keep = np.zeros_like(skin)
    pad = max(3, int(0.035 * sw))
    for i in range(1, n):
        x, y, w, h, _a = st[i]
        outer = part in ("L", "R") and x + w >= 0.82 * sw and x > 0.45 * sw
        low_or_high = (y <= 1 or y + h >= sh - 2) and h < 0.25 * sh
        if not (outer or low_or_high):
            continue
        blob = (lab == i).astype(np.uint8)
        keep |= blob
        wide = cv2.dilate(blob, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * pad + 1, 2 * pad + 1)))
        if outer:
            tip = int(0.07 * sw)                               # a plaster or nail beyond the skin, towards the text
            wide[:, :-tip] |= wide[:, tip:]
            wide = np.maximum.accumulate(wide, axis=1)
        fill |= wide
    if part == "L":
        keep, fill = keep[:, ::-1], fill[:, ::-1]
    if part in ("L", "R"):                                     # mat or clamp showing through at the outer edge
        small = cv2.resize(flat, (sw, sh), interpolation=cv2.INTER_AREA)
        dark = (cv2.cvtColor(small, cv2.COLOR_BGR2GRAY) < 70).astype(np.uint8)
        n, lab, st, _ = cv2.connectedComponentsWithStats(dark, 8)
        for i in range(1, n):
            x, _y, w, _h, a = st[i]
            at_edge = x + w >= sw - 1 if part == "R" else x <= 1
            inside = x > 0.8 * sw if part == "R" else x + w < 0.2 * sw
            if at_edge and inside and a > 0.001 * sw * sh:
                fill |= cv2.dilate((lab == i).astype(np.uint8), np.ones((5, 5), np.uint8))

    def full(a):
        return cv2.resize((a * 255).astype(np.uint8), (W, H), interpolation=cv2.INTER_NEAREST)

    return full(keep), full(fill)


def pictures_without_hands(figures: np.ndarray, skin: np.ndarray, hands: np.ndarray) -> np.ndarray:
    """A hand reaching in looks like a picture (large, textured, coloured) and must not be protected as one: drop every
    "picture" that lies nearly all inside the hand's fill and is skin to a good part. A painting with skin tones is far
    larger than any hand fill on it and stays."""
    n, lab, _, _ = cv2.connectedComponentsWithStats((figures > 0).astype(np.uint8), 8)
    out = figures.copy()
    for i in range(1, n):
        part = lab == i
        if (hands[part] > 0).mean() > 0.7 and (skin[part] > 0).mean() > 0.2:
            out[part] = 0
    return out


def outside_type_area(fill: np.ndarray, words: np.ndarray, part: str) -> np.ndarray:
    """The hand fill without the lines of print: a column where print stands in many rows belongs to the text, and so
    does everything on the inner side of the outermost such column (with room for a hyphen or a full stop)."""
    if part not in ("L", "R"):
        return fill
    columns = np.nonzero((words > 0).mean(axis=0) > 0.03)[0]
    if len(columns):
        # a narrow stripe far from everything else is the edge of the page stack or of a finger, not a column of text
        W = fill.shape[1]
        blocks = np.split(columns, np.nonzero(np.diff(columns) > 0.08 * W)[0] + 1)
        wide = [b for b in blocks if b[-1] - b[0] >= 0.05 * W]
        columns = np.concatenate(wide) if wide else columns
    if not len(columns):
        return fill
    out, room = fill.copy(), int(0.02 * fill.shape[1])
    if part == "R":
        out[:, : min(fill.shape[1], int(columns[-1]) + room)] = 0
    else:
        out[:, max(0, int(columns[0]) - room):] = 0
    return out


def print_lost(before: np.ndarray, after: np.ndarray, skin: np.ndarray) -> float:
    return print_lost_share(before, after, skin)[0]


def print_lost_share(before: np.ndarray, after: np.ndarray, skin: np.ndarray) -> tuple[float, float]:
    """(share of the printed marks of the dewarped page that are gone (painted over) on the finished one, share of the page
    that is print): the guard against a filling or cropping step that eats text. Skin is left out: a finger filled away is no
    lost print. The second figure lets a report say "print may be covered" only on pages that have print worth speaking of."""
    marks = (print_mask(before) > 0) & (cv2.dilate(skin, np.ones((31, 31), np.uint8)) == 0)
    marks &= cv2.cvtColor(before, cv2.COLOR_BGR2GRAY) < 120                  # ink, not the grain of the paper
    n = int(marks.sum())
    share = n / max(1, marks.size)
    if n < 2000 or before.shape != after.shape:
        return 0.0, share
    return float((cv2.cvtColor(after, cv2.COLOR_BGR2GRAY)[marks] > 225).mean()), share


def _faithful_page(m, flat, pm, skew, settings: dict) -> list:
    """A paper page with everything left on it: only the light is evened out, nothing is removed, filled or cleared."""
    illum, imask, lst = Lt.estimate_illumination(flat)
    corr = Lt.correct(flat, illum, keep_tone=settings.get("keep_paper_tone", False))
    if settings.get("keep_paper_tone", False):
        tn = np.median(illum.reshape(-1, 3), axis=0)
        lst["tone"] = [round(float(x), 4) for x in tn / tn.max()]
    lst.update({"faithful": True, "kept_back": False, "print_lost": 0.0, "core_without_hands": 0.0})
    return [m, flat, np.zeros(flat.shape[:2], np.uint8), imask, lst, corr, skew]


def _keep_head_strip(flat: np.ndarray, corr: np.ndarray, band: np.ndarray) -> np.ndarray:
    """The band is ink, not shadow or a thing on the page: it stays a clear grey (lightened less than the paper),
    so that the white letters on it stay readable."""
    if band.any():
        H, W = band.shape
        paper = float(np.percentile(cv2.cvtColor(flat[H // 8: H // 3, W // 5: W * 4 // 5], cv2.COLOR_BGR2GRAY), 80))
        corr[band] = np.clip(flat[band].astype(np.float32) * (205.0 / max(60.0, paper)), 0, 255).astype(np.uint8)
        above = (np.cumsum(band, axis=0) == 0) & band.any(axis=0)[None, :]                  # beyond the head edge: no mat
        above[H // 8:] = False
        corr[above] = 245
    return corr


def _paper_page(m, flat, obj, pm, skew, settings: dict) -> list:
    """An ordinary page on paper: take out objects and remnants, even the light.

    Returns [model, flat, object mask, picture mask, light figures, corrected, skew].
    """
    if settings.get("keep_original"):
        return _faithful_page(m, flat, pm, skew, settings)
    attached = attached_to_outside(obj, pm)                   # a clamp lying on the mat with its head on the page
    flat, (obj, pm, attached) = G.trim_beyond_paper(flat, m.part, [obj, pm, attached], hidden=hands_to_the_edge(flat, m.part)[0])
    clamps = clamp_mask(obj, flat)                              # kept through the steps below that protect pictures
    obj, n_int = prune_interior(obj, flat=flat)
    junk = O.border_junk(flat)
    if junk.any():
        obj = np.maximum(obj, junk)
    # outside the page (table, clamps, book-block edge): border zones only, so that nothing real vanishes
    out_page = (pm == 0).astype(np.uint8) * 255
    Hq, Wq = out_page.shape
    edge_zone = np.zeros_like(out_page)
    bx, by = int(Wq * 0.15), int(Hq * 0.15)
    edge_zone[:, :bx] = edge_zone[:, Wq - bx:] = 255
    edge_zone[:by] = edge_zone[Hq - by:] = 255
    out_page = cv2.erode(out_page, np.ones((5, 5), np.uint8)) & edge_zone
    if out_page.any():
        obj = np.maximum(obj, out_page)
    obj = intruding_only(obj)
    obj = np.maximum(obj, attached)
    skin, hands = hands_to_the_edge(flat, m.part)
    figures = pictures_without_hands(figure_mask(flat), skin, hands)
    head = Lt.printed_head(flat)                                           # the head band with the box of the chapter's number: dark, but printed
    obj = np.where((figures > 0) | head, 0, obj).astype(np.uint8)           # never paint over a picture
    obj = np.maximum(obj, clamps)                                           # (a red and black clamp is none)
    # a hand beside the text is filled away, but it is no "object on the page": the findings look at everything else
    illum, imask, lst = Lt.estimate_illumination(flat, exclude=np.maximum(obj, hands))
    lst_net = limit_removal(obj)[1]
    corr = Lt.correct(flat, illum, keep_tone=settings.get("keep_paper_tone", False))
    if settings.get("keep_paper_tone", False):
        tn = np.median(illum.reshape(-1, 3), axis=0)
        lst["tone"] = [round(float(x), 4) for x in tn / tn.max()]            # the paper tone of this page (for the book-wide evening out)
    obj, kept_back = limit_removal(obj)
    words = print_mask(flat) > 0
    if pm is not None and pm.shape[:2] == words.shape:
        words &= pm > 0                      # what looks like letters outside the page (digits of the mat's ruler) is no print
    lst["kept_back"] = lst_net or kept_back
    hands = outside_type_area(hands, words & (skin == 0), m.part)          # hyphens and full stops are print too
    hh, ww = obj.shape[:2]
    core = (obj > 0) & (hands == 0) & (words == 0)
    lost, share = print_lost_share(flat, corr, skin)
    lst["print_lost"] = round(lost, 4)
    lst["print_share"] = round(share, 4)
    lst["core_without_hands"] = float(core[int(hh * 0.08): int(hh * 0.92), int(ww * 0.08): int(ww * 0.92)].mean())
    lst["_core"] = core.astype(np.uint8)                                   # where it counts: inside the type area (see _finish_page)
    hands = np.where(figures > 0, 0, hands).astype(np.uint8)                 # skin tones in a painting are no hand
    lst["hand_edge"] = round(float((skin > 0).mean()), 4)                    # how much of the page is skin of a hand at the edge (it is filled away; a clamp is not counted)
    obj = np.maximum(obj, hands)                                            # a finger is never "left as photographed"
    words &= skin == 0                                                      # nail, plaster and creases are no letters
    obj = np.where(words, 0, obj).astype(np.uint8)
    clean = corr.copy()
    corr = O.fill_objects(corr, obj, texture=bool(settings.get("paper_texture", True)))
    corr[words] = clean[words]                                  # the fill may grow; letters stay
    corr = clear_plate_margin(corr, m.part)                     # pictures with wide margins: a hand or the page block there goes
    corr = _keep_head_strip(flat, corr, head)
    corr = outside_to_paper(corr, pm, flat)                    # what the mask puts outside the page along the borders and is black (the mat): paper - the white numerals of its ruler were left
    return [m, flat, obj, imask, lst, corr, skew]


def _prepare_page(img: np.ndarray, stage: list, objmask, pagemask, layout: str, settings: dict, ovm: str | None) -> list:
    """Route one unwrapped page to the treatment its content needs."""
    m, flat, obj, skew, pm = stage
    fcol = G.flat_colorfulness(flat)
    m.pose["flat_colorful"] = round(fcol, 3)
    # a colour plate has wide white margins: less colour already counts where a large picture stands (text pages: under 0.01)
    inner = flat[int(flat.shape[0] * 0.08): int(flat.shape[0] * 0.92), int(flat.shape[1] * 0.12): int(flat.shape[1] * 0.88)]
    hsv = cv2.cvtColor(cv2.resize(inner, (300, max(1, int(inner.shape[0] * 300 / inner.shape[1])))), cv2.COLOR_BGR2HSV)
    coloured_px = (hsv[..., 1] > 80) & (hsv[..., 2] > 50)
    paper = np.ones(coloured_px.shape, bool)                  # only the page counts: a hand, a clamp or the mat beside it is no colour plate
    for mk, want in ((pm, True), (obj, False)):
        if mk is not None and mk.shape[:2] == flat.shape[:2]:
            sub = mk[int(flat.shape[0] * 0.08): int(flat.shape[0] * 0.92), int(flat.shape[1] * 0.12): int(flat.shape[1] * 0.88)]
            sub = cv2.resize(sub, (coloured_px.shape[1], coloured_px.shape[0]), interpolation=cv2.INTER_NEAREST) > 0
            paper &= sub if want else ~sub
    colour_area = float(coloured_px[paper].mean()) if paper.mean() > 0.15 else float(coloured_px.mean())     # colour pictures inside the margins
    if fcol > 0.12 or colour_area > 0.12 or (fcol > 0.06 and float((figure_mask(flat) > 0).mean()) > 0.2):
        m.pose["colorful"] = True
    special = (ovm in ("fullbleed", "spread", "glossy")) or (bool(m.pose.get("colorful")) and ovm != "normal")
    if special:
        return _special_page(img, m, flat, pm, skew, objmask, pagemask, layout, ovm, bool(settings.get("keep_original")))
    return _paper_page(m, flat, obj, pm, skew, settings)


def _tighten_boxes(img: np.ndarray, meas: dict) -> None:
    """The measured boxes took the grey stripes of the book block (the cut edge of the other pages) and the blocks filled in over a hand or
    sleeve for print; the cleaning has removed them, so the sides of the boxes go back to where lines of print really stand.
    A box is only ever made smaller (the bottom and the sides)."""
    tb = meas.get("text_box")
    if not tb or meas.get("ptype") not in ("text", "chapter", "mixed") or meas.get("image_frac", 0) > 0.2:
        return
    H, W = img.shape[:2]
    fresh = measure_page(img).get("text_box")                 # the glyphs of the cleaned page: sparse pages are measured the same way
    if not fresh:
        return
    x0, x1 = max(tb[0], fresh[0]), min(tb[2], fresh[2])
    y1 = min(tb[3], fresh[3])                                 # (the top is left: a running head or head band counts there, as on every other page)
    wide = x1 - x0 >= 0.2 * W and (x0 - tb[0] >= 0.03 * W or tb[2] - x1 >= 0.03 * W)
    high = y1 - tb[1] >= 0.1 * H and tb[3] - y1 >= 0.03 * H
    if not (wide or high):
        return                                                # nothing worth moving
    for k in ("text_box", "print_box"):
        b = meas.get(k)
        if b:
            meas[k] = [max(b[0], x0) if wide else b[0], b[1], min(b[2], x1) if wide else b[2], min(b[3], y1) if high else b[3]]
    meas["tightened"] = True


def _finish_page(key: str, pg: list, lines: dict, g_shared: tuple, ov: dict, od: Path, attempts: list, score: float) -> dict:
    """Straighten the margins, measure, clean up and write the flat page; returns the result entry of the page."""
    m, flat, obj, imask, lst, corr, skew = pg
    cmask = lst.pop("_core", None)
    extra = [imask, obj] + ([cmask] if cmask is not None else [])
    corr, shear, extra = G.apply_margin_rect(corr, lines, g_shared[0], extra, g_shared[1])
    imask, obj = extra[0], extra[1]
    cmask = extra[2] if len(extra) > 2 else None
    lst["occluded"] = float((obj > 0).mean())
    lst.setdefault("kept_back", False)
    hh_, ww_ = obj.shape[:2]
    core = obj[int(hh_ * 0.08): int(hh_ * 0.92), int(ww_ * 0.08): int(ww_ * 0.92)]
    lst["occluded_core"] = lst.pop("core_without_hands", float((core > 0).mean()) if core.size else 0.0)
    lst["edge_covered"] = round(band_cover(obj), 3)
    meas = measure_page(corr)
    tb = meas.get("text_box")
    if cmask is not None and tb and cmask.shape[:2] == corr.shape[:2]:
        # an object only costs text where text stands: the type area plus a little margin, not the mat below the page
        x0, y0, x1, y1 = tb
        mx, my = int(0.03 * ww_), int(0.02 * hh_)
        inner = cmask[max(0, y0 - my): y1 + my, max(0, x0 - mx): x1 + mx]
        lst["occluded_core"] = min(lst["occluded_core"], float((inner > 0).sum()) / cmask.size)
    ml = G.margin_lines(corr)                  # how straight did the page come out? (both margins should be vertical)
    sl = [abs(ml[k][0]) for k in ("cl", "cr") if ml.get(k)]
    # a page that came out crooked has both margins slanted; one slanted margin is an indent, a list or a figure caption
    meas["margin_slope"] = round(min(sl) if len(sl) == 2 else 0.5 * max(sl, default=0.0), 4)
    meas["pictures"] = round(float((figure_mask(corr) > 0).mean()), 3)
    sq = gutter_squeeze(corr, m.part)
    meas["gutter_squeeze"] = None if sq is None else round(sq, 3)
    meas["gutter_ink"] = round(gutter_ink(corr, m.part), 3) if m.part == "L" else 0.0
    if meas.get("ptype") in ("text", "mixed", "chapter"):
        meas["columns"] = text_columns(corr)
    ei = edge_ink(corr)
    auto_mode, why = detect_mode(meas, ei, m.part, bool(m.pose.get("colorful")))
    mode = ov.get("mode") or ("normal" if auto_mode == "spread?" else auto_mode)
    mode = "fullbleed" if mode in ("glossy", "cover", "spine", "flap", "foldout") else mode      # laid out like a full page
    if not ov.get("mode") and lst.get("special") and mode == "normal":
        mode = "fullbleed"      # coloured page (map, photo): never treat as a text page
    meas.update({"mode": mode, "mode_auto": auto_mode, "mode_reason": why, "edge_ink": ei,
                 "mode_manual": bool(ov.get("mode"))})
    frag = {"removed": 0, "removed_area": 0.0, "left": 0, "left_area": 0.0, "boxes": []}
    if mode == "normal" and not lst.get("faithful"):
        pictures, before = (figure_mask(corr) > 0) | (Lt.head_strip(corr) > 0) | Lt.printed_head(corr), corr.copy()
        corr = clean_outer_edge(corr, meas, m.part)
        corr, frag = clean_fragments(corr, meas)
        corr[pictures] = before[pictures]                  # cleanup is for paper only
        corr, mats = wipe_mat_strips(corr, figure_mask(corr))
        if meas.get("ptype") in ("text", "mixed", "chapter") and meas.get("image_frac", 0) < 0.2:
            corr, rulers = wipe_ruler_strips(corr)
            mats += rulers
        elif meas.get("ptype") in ("image", "mixed"):          # a page with pictures: the mat's ruler above it all the same, but only a low, sparse strip of marks that ends in paper (the pictures are put back below)
            corr, rulers = wipe_ruler_strips(corr, strict=True)
            mats += rulers
        corr[pictures] = before[pictures]
        if meas.get("ptype") in ("text", "mixed", "chapter"):
            corr, ruler_above = wipe_above_band(corr)          # the mat's ruler above a printed head band
            mats += ruler_above
            corr, foot = wipe_foot_streaks(corr)               # dashes of the sheet's or the mat's edge below the last print
            mats += foot
        frag["mat_strips"] = mats
        _tighten_boxes(corr, meas)
    if ov.get("ptype") and ov["ptype"] != "toc":      # "toc" is read by the export (toc.py), the layout keeps the measured type
        meas["ptype"] = ov["ptype"]
    lst["fragments"] = frag
    if mode == "normal" and meas.get("ptype") in ("text", "mixed", "chapter"):
        try:
            meas["line_tilt"] = G.line_tilt(corr)
        except Exception:  # noqa: BLE001
            swallowed("pipeline.line_tilt")
    after = cv2.cvtColor(corr, cv2.COLOR_BGR2GRAY)
    paper = after[(imask == 0) & (after > 150)]
    lst["unevenness_after"] = float(np.std(paper) / max(1.0, np.mean(paper))) if paper.size else 0.0
    lst["glare"] = Lt.glare_fraction(flat)
    fp = od / f"{key}_flat.jpg"
    write_same(fp, corr, [cv2.IMWRITE_JPEG_QUALITY, 93])
    write_same(od / f"{key}_omask.png", (obj > 0).astype(np.uint8)[::2, ::2] * 255)      # what was filled, for "Changes"
    mp = od / f"{key}_imask.png"
    write_same(mp, cv2.resize(imask, (imask.shape[1] // 4, imask.shape[0] // 4), interpolation=cv2.INTER_NEAREST))
    return {"key": key, "ok": True, "model": {k: v for k, v in m.to_dict().items()},
                "skew": skew, "shear": shear, "light": lst, "measure": meas, "flat": str(fp),
                "attempts": attempts, "spine_score": round(score, 3)}


def _add_spread(img: np.ndarray, out: list, models: list, keys: list[str], layout: str, overrides: dict, od: Path) -> None:
    """Dewarp a double page as ONE picture (shared gutter and height) if its mode is spread (by hand, or detected on both halves)."""
    if layout == "double" and len(out) == 2 and all(o.get("ok") for o in out) and all(models[i].ok for i in (0, 1)):
        ms = [o["measure"] for o in out]
        ovs = [(overrides.get(k) or {}).get("mode") for k in keys]
        manual = next((v for v in ovs if v), None)
        want = manual == "spread" or (manual is None and all(x.get("mode_auto") == "spread?" for x in ms))
        if want:
            try:
                wide = G.unwrap_spread(img, models[0], models[1])
                sp = od / f"{keys[0]}_spreadraw.jpg"
                cv2.imwrite(str(sp), wide, [cv2.IMWRITE_JPEG_QUALITY, 93])
                out[0]["spread_flat"] = str(sp)
            except Exception:  # noqa: BLE001
                swallowed("pipeline.process_capture")


def sheet_page(flat: np.ndarray, info: dict, od: Path, key: str, settings: dict) -> dict:
    """A straightened single sheet: the light evened out, nothing else moved or removed; its own size in the PDF."""
    illum, _imask, lst = Lt.estimate_illumination(flat)
    out = Lt.correct(flat, illum, keep_tone=settings.get("keep_paper_tone", False))
    fp = od / f"{key}_flat.jpg"
    write_same(fp, out, [cv2.IMWRITE_JPEG_QUALITY, 93])
    write_same(od / f"{key}_imask.png", np.zeros((out.shape[0] // 4, out.shape[1] // 4), np.uint8))
    meas = measure_page(out)
    meas.update({"mode": "fullbleed", "mode_auto": "fullbleed", "mode_reason": "single sheet", "mode_manual": False, "edge_ink": {},
                 "sheet": info["mm"], "sheet_dpi": sheets.DPI, "margin_slope": 0.0})
    if meas.get("ptype") == "image" and meas.get("ink", 0) < 0.2:
        meas["ptype"] = "text"
    model = G.PageModel(part="F", ok=True, scale=1.0, source="sheet", edges={})
    lst.update({"occluded": 0.0, "occluded_core": 0.0, "glare": Lt.glare_fraction(flat), "special": False})
    return {"key": key, "ok": True, "model": model.to_dict(), "skew": 0.0, "shear": 0.0, "measure": meas, "light": lst, "flat": str(fp)}


def beside_page(images: list, mode: str, part: str, out: Path, key: str, turn=None) -> tuple[dict, dict]:
    """A flap or a fold-out from all its pictures: (the page as `process_capture` gives it, what is known about the sheet)."""
    flat, info = foldout.make(images, mode, part if part in ("L", "R") else None)
    if turn is not None and int(turn) in TURNS:
        flat = cv2.rotate(flat, TURNS[int(turn)])
    page = cover_page(flat, out, key, flat_already=True, reason=mode)
    page["measure"]["sheet_side"], page["measure"]["shots"] = info["side"], len(info["used"])
    if mode == "flap":
        page["measure"]["ptype"] = "text"                          # its text is read and written like that of a page
    return page, info


def _beside_pages(raw_path, img, others, beside, out_dir, keys, layout, settings, priors, lamp_profile_path, overrides) -> list[dict]:
    """A capture with a flap or a fold-out in it. What lies beside it in an open book is a page like any other: it is made as if it lay there alone."""
    out, shown = {}, img
    for key in beside:
        part = key.rsplit("_", 1)[1] if layout == "double" else "F"
        out[key], info = beside_page([img, *others], overrides[key]["mode"], part, Path(out_dir), key, overrides[key].get("turn"))
        fold = info.get("gutter") if info["shots"] == 1 else foldout.gutter(img, overrides[key]["mode"], part)
        shown = foldout.cover_up(shown, fold, part)
    rest = [k for k in keys if k not in out]
    if rest:
        for page in process_capture(raw_path, out_dir, rest, "single", {**settings, "sheet_format": "off"}, priors, lamp_profile_path,
                                    {k: {n: v for n, v in (overrides.get(k) or {}).items() if n != "glare_with"} for k in rest}, picture=shown):
            out[page["key"]] = _clean_at_fold(page) if layout == "double" else page
    return [out[k] for k in keys]


FOLD_RIM = 0.03           # share of the page: slivers of what lies beyond the fold are looked for in a strip of this width


def _clean_at_fold(page: dict) -> dict:
    """The page beside a flap or a fold-out ends at a bent fold: what still shows of the other side there lies as a sliver along the rim. Only what lies wholly in the rim goes, print never."""
    flat = cv2.imread(page["flat"]) if page.get("ok") else None
    if flat is None or page["measure"].get("mode") not in (None, "", "normal"):
        return page
    H, W = flat.shape[:2]
    d = int(W * FOLD_RIM)
    view = flat if page["key"].endswith("_R") else flat[:, ::-1]        # (the fold lies on the left of a right page)
    paper = np.median(view[:, d: 4 * d].reshape(-1, 3), axis=0)
    dark = (view[:, : 2 * d].astype(np.int16).max(axis=2) < paper.max() - 60).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(dark, connectivity=8)
    gone = [i for i in range(1, n) if st[i, 0] + st[i, 2] <= d]
    if not gone:
        return page
    view[:, : 2 * d][cv2.dilate(np.isin(lab, gone).astype(np.uint8), np.ones((9, 9), np.uint8)) > 0] = paper
    cv2.imwrite(page["flat"], flat, [cv2.IMWRITE_JPEG_QUALITY, 93])
    fresh = measure_page(flat)
    page["measure"].update({k: fresh[k] for k in ("W", "H", *MEASURED) if k in fresh})
    return page


def process_capture(raw_path: str, out_dir: str, keys: list[str], layout: str, settings: dict,
                    priors: dict | None, lamp_profile_path: str | None, overrides: dict, picture: np.ndarray | None = None) -> list[dict]:
    """Runs in a worker process. Produces a flat, corrected image plus measurements for every page. picture: instead of the file (then already upright)."""
    cv2.setNumThreads(2)
    img = cv2.imread(raw_path, cv2.IMREAD_COLOR) if picture is None else picture
    if img is None:
        raise RuntimeError(f"Raw image not readable: {raw_path}")
    if settings.get("auto_turn", True) and picture is None:
        img = upright(img, sideways=layout != "double" and not any((o or {}).get("mode") in EXTRA for o in overrides.values()))
    more = next((o.get("glare_with") for o in overrides.values() if o and o.get("glare_with")), [])
    more = [more] if isinstance(more, str) else more
    others = [x for x in (cv2.imread(str(Path(raw_path).parents[2] / f), cv2.IMREAD_COLOR) for f in more) if x is not None]
    beside = [k for k in keys if (overrides.get(k) or {}).get("mode") in EXTRA]
    if beside:
        return _beside_pages(raw_path, img, others, beside, out_dir, keys, layout, settings, priors, lamp_profile_path, overrides)
    cover = any((o or {}).get("mode") == "cover" for o in overrides.values()) and layout != "double"
    if layout != "double" and any((o or {}).get("mode") == "spine" for o in overrides.values()):
        return [cover_page(crop_to_colour(stitch_spine([img, *others])), Path(out_dir), keys[0], flat_already=True, reason="spine")]
    if others and (cover or any((o or {}).get("mode") in ("glossy", "spine") for o in overrides.values())):
        img, _ = combine_glare([img, *others], cover=cover)         # a cover comes back straightened
    elif others:
        for other in others:                                        # pages: take the lamp cones off the pictures
            img = clear_cones(img, other)
    if cover:
        return [cover_page(img, Path(out_dir), keys[0], flat_already=bool(others))]
    if layout != "double" and settings.get("sheet_format", "off") != "off":
        found = sheets.straighten(img, settings["width"] / settings["field_width_mm"], settings["sheet_format"])
        if found:                                          # no sheet found: the usual way, which keeps everything
            return [sheet_page(found[0], found[1], Path(out_dir), keys[0], settings)]
    if lamp_profile_path:
        d = np.load(lamp_profile_path)
        img = Lt.apply_profile(img, d["profile"])
    od = Path(out_dir)
    (score, models, dbg, (objmask, pagemask), stage), attempts = _fit_gutter(img, keys, layout, settings, priors)
    if dbg is not None:
        cv2.imwrite(str(od.parent.parent / "debug" / f"{Path(raw_path).stem}_geo.jpg"), dbg, [cv2.IMWRITE_JPEG_QUALITY, 70])
    pages = [None if sg is None else _prepare_page(img, sg, objmask, pagemask, layout, settings, (overrides.get(key) or {}).get("mode"))
             for key, sg in zip(keys, stage)]

    # keystone/shear: applies to the whole capture (camera tilt) - estimate both pages together
    ks = [G.margin_lines(p[5]) for p in pages if p is not None]
    keystone = [g for g in (k.get("g") for k in ks) if g is not None]
    g_shared = float(np.median(keystone)) if keystone else None
    widths = [k["w0"] for k in ks if k.get("cl") and k.get("cr") and k.get("w0")]
    w_shared = float(np.median(widths)) if widths else None
    lines = iter(ks)
    out = [{"key": key, "ok": False} if pg is None else _finish_page(key, pg, next(lines), (g_shared, w_shared), overrides.get(key, {}), od, attempts, score)
           for key, pg in zip(keys, pages)]
    _add_spread(img, out, models, keys, layout, overrides, od)
    for o in out:
        _turn_content(o, settings, overrides.get(o["key"], {}), od)
    return out


def _turn_content(o: dict, settings: dict, ov: dict, od: Path) -> None:
    """A page printed sideways (or turned by hand) is turned as a whole and measured again: the book shows it upright."""
    if not o.get("ok") or o["measure"].get("mode") == "spread":
        return
    said = ov.get("turn")
    if said is None and (not settings.get("turn_content", True) or o["measure"].get("mode") == "fullbleed" or o.get("source") == "cover"):
        return
    flat = cv2.imread(o["flat"])
    if flat is None:
        return
    turn = int(said) if said is not None else turn_of_page(flat)
    if turn not in TURNS:
        return
    turned = cv2.rotate(flat, TURNS[turn])
    turned, _ = wipe_ruler_sides(turned)                      # the mat's ruler now lies beside the page
    turned, _ = wipe_ruler_strips(turned, gap_min=0.012)        # and the ruler that was beside the page lies above it now
    cv2.imwrite(o["flat"], turned, [cv2.IMWRITE_JPEG_QUALITY, 93])
    for suffix in ("imask", "omask"):
        f = od / f"{o['key']}_{suffix}.png"
        mask = cv2.imread(str(f), cv2.IMREAD_GRAYSCALE)
        if mask is not None:
            cv2.imwrite(str(f), cv2.rotate(mask, TURNS[turn]))
    fresh = measure_page(turned)
    o["measure"].update({k: fresh[k] for k in ("W", "H", *MEASURED) if k in fresh})
    o["measure"]["turned"] = turn


@dataclass
class ProcessResult:
    pages: list[Page]
    feats: dict
    layout: dict
    renders: dict
    dpi: float


def _strong(f: dict) -> bool:
    m = f.get("model", {})
    return f.get("ok") and m.get("source") in ("lines", "edges") and (m.get("n_lines", 0) >= 6 or (m["edges"].get("top") and m["edges"].get("bottom")))


def lamp_profile(project: Project) -> str | None:
    profiles = {f.stem: f for f in (project.root / "calibration").glob("lamp_*.npz")}
    return str(next(iter(profiles.values()))) if len(profiles) == 1 else None


def work_of(args: tuple):
    """What makes the pages of a capture from these arguments (`capture_job`): covers have a way of their own, unaltered scans too."""
    if len(args) > 7 and args[4].get("unaltered"):
        return unaltered.straighten
    return covershot.straighten if len(args) > 7 and covershot.is_cover(args[3], args[7]) else process_capture


def capture_job(project: Project, s: dict, plist: list, priors, lamp: str | None):
    """(arguments for process_capture, cache hash) of one capture. Shared by the export and the background worker, so
    that both find each other's results in the cache."""
    cid = plist[0].capture_id
    raw = project.root / plist[0].file
    raw = (None if s.get("unaltered") else MD.path_for(project.root, cid, raw)) or raw            # shots of one page calculated into one (capture/survey.py)
    st = raw.stat()
    layout_c = "double" if any(p.part in ("L", "R") for p in plist) else "single"
    keys_all = [f"s{cid:06d}_{x}" for x in (("L", "R") if layout_c == "double" else ("F",))]
    ov = {p.key: {k: v for k, v in (p.overrides or {}).items() if k not in NO_GEOMETRY} for p in plist}
    if s.get("unaltered"):
        ov = unaltered.geometry(ov)
    h = stable_hash(COVER_VERSION if covershot.is_cover(layout_c, ov) else GEOMETRY_VERSION, raw.name, st.st_size, int(st.st_mtime), layout_c, priors, ov,
                    s["focal_factor"], s["keep_paper_tone"], lamp, s.get("paper_texture", True), bool(s.get("keep_original")), s.get("turn_content", True), *(("unaltered", unaltered.VERSION) if s.get("unaltered") else ()))
    out = project.root / "cache" / "processed"
    if priors is not None:                  # the second pass keeps its pictures apart: neither pass overwrites the other's
        out = out / "prior"
        out.mkdir(parents=True, exist_ok=True)
    return (str(raw), str(out), keys_all, layout_c, s, priors, lamp, ov), h


def _as_before(project: Project, cid: int, pages: list) -> bool:
    """Whether a capture straightened again came out as it was kept (what is measured tells it)."""
    try:
        old = json.loads((project.root / "cache" / "geometry" / f"s{cid:06d}.json").read_text(encoding="utf-8"))["pages"]
        return [x.get("model") for x in old] == [x.get("model") for x in json.loads(json.dumps(pages, default=float))]
    except (OSError, ValueError, KeyError, TypeError):
        return False


def outdated(project: Project) -> set[int]:
    """The captures whose straightened pages were made from something else than what counts now (settings, edits, image code): a quick look at the marks of
    the kept results, for the time a job will take."""
    s, lamp = project.settings(), lamp_profile(project)
    caps: dict[int, list] = {}
    for p in project.pages():
        caps.setdefault(p.capture_id, []).append(p)
    folder = project.root / "cache" / "geometry"

    def heads() -> dict[str, str]:
        found = {}
        for e in os.scandir(folder):
            if e.name.endswith(".json"):
                with open(e.path, encoding="utf-8") as f:
                    found[e.name] = f.read(80)
        return found

    try:
        marks = quick.look(folder, "geometry", heads)
    except OSError:                                      # nothing straightened yet, or a file went while looking
        marks = {}
    return {cid for cid, plist in caps.items() if capture_job(project, s, plist, None, lamp)[1] not in marks.get(f"s{cid:06d}.json", "")}


def _here(root: Path, pages: list) -> list:
    """The kept records name their pictures with the whole path: a book that was moved since took them along."""
    for x in pages:
        if x.get("flat"):
            f = Path(x["flat"])
            x["flat"] = str(Path(root) / "cache" / "processed" / ("prior" if f.parent.name == "prior" else "") / f.name)
    return pages


def read_geometry(project: Project, cid: int, h: str, suffix: str = "") -> list | None:
    """Cached result of one capture if it is valid for hash h. Where only the measuring of pages has changed since, the
    straightened pages are measured again (a fraction of a second each) instead of straightened again."""
    gp = project.root / "cache" / "geometry" / f"s{cid:06d}{suffix}.json"
    try:
        d = json.loads(looked.of(project.root).text(gp))
    except (OSError, ValueError):
        return None
    _here(project.root, d.get("pages") or [])
    if d.get("hash") != h or not d.get("pages") or not all(Path(x.get("flat", "")).exists() for x in d["pages"] if x.get("ok")):
        return None
    if d.get("measure") != MEASURE_VERSION:
        for x in d["pages"]:
            if not x.get("ok") or x["measure"].get("mode") in ("fullbleed", "spread"):
                continue
            img = cv2.imread(x["flat"])
            if img is None:
                return None
            fresh = measure_page(img)
            x["measure"].update({k: fresh[k] for k in MEASURED if k in fresh})
        write_geometry(project, cid, h, d["pages"], suffix)
    return d["pages"]


def _publish(project: Project, res: list) -> list:
    """Pictures of the second pass to their usual place (the pages view, the search and the export read them there)."""
    home = project.root / "cache" / "processed"
    out = []
    for x in res:
        flat = Path(x.get("flat") or "")
        if x.get("ok") and flat.parent.name == "prior":
            for f in flat.parent.glob(f"{x['key']}_*"):
                to = home / f.name
                if not to.exists() or to.stat().st_mtime_ns != f.stat().st_mtime_ns:
                    shutil.copy2(f, to)                  # the same time stamp: nothing rendered from it is redone
            x = {**x, "flat": str(home / flat.name)}
        out.append(x)
    return out


def write_geometry(project: Project, cid: int, h: str, res: list, suffix: str = ""):
    gp = project.root / "cache" / "geometry" / f"s{cid:06d}{suffix}.json"
    tmp = gp.with_suffix(".tmp")
    tmp.write_text(json.dumps({"hash": h, "measure": MEASURE_VERSION, "pages": res}, default=float))
    os.replace(tmp, gp)               # a reader never sees half a file (the background worker and the export share it)


def whole_file(f, size: int | None = None, seen: looked.Looked | None = None) -> bool:
    """A kept picture is there and complete (its end was written, its size is the one noted): what a crash, a full disk or a lost connection left behind is made again.
    seen: the memory of the book, so that a file found complete is opened only once."""
    try:
        f = Path(f)
        st = f.stat()
        n = st.st_size
        if n < 64 or (size is not None and n != size):
            return False
        if seen is not None and seen.known(f, st) == looked.WHOLE:
            return True
        with open(f, "rb") as fh:
            fh.seek(-12, os.SEEK_END)
            tail = fh.read()
    except OSError:
        return False
    whole = tail.endswith(b"\xff\xd9") if f.suffix.lower() in (".jpg", ".jpeg") else tail[4:8] == b"IEND" if f.suffix.lower() == ".png" else True
    if whole and seen is not None:
        seen.keep(f, st, looked.WHOLE)
    return whole


def _picture_sign(*files) -> str:
    """What the pictures show, not when they were written: a page that was straightened again and came out the same keeps its finished pictures."""
    h = hashlib.blake2b(digest_size=8)
    for f in files:
        try:
            h.update(Path(f).read_bytes())
        except OSError:
            h.update(b"-")
    return h.hexdigest()


def _low_priority():
    worker_init(10)


def _start_priority():
    worker_init(GV.niceness())            # an export that starts while scanning gives way from the first page on


MAP_OUTER_PAD = 0.03       # extra width beyond the detected outer edge of a full page (maps lose nothing)
FREEZE_PAGES = 20        # text pages needed before the layout is fixed while scanning
RENDER_TOL = 0.75        # a finished render stays valid if its placement moved by less than this many pixels


@keeps_awake
def _run_jobs(project: Project, s: dict, jobs: dict, feats: dict, label: str, suffix: str = "", only_new: bool = True,
              progress: bool = True, nworkers: int | None = None, weight: dict[int, int] | None = None) -> None:
    """Run the pending captures in a process pool, reusing cached geometry whose input hash still matches; fills `feats`."""
    todo = {}
    for cid, (args, h) in jobs.items():
        PG.checkpoint()
        have = read_geometry(project, cid, h, suffix) if only_new else None       # (measures the straightened pages again where only the measuring changed)
        if have is not None and not all(whole_file(x["flat"], seen=looked.of(project.root)) for x in have if x.get("ok")):
            have = None                                 # half a picture: made again
        if have is not None:
            for x in _publish(project, have) if suffix else have:       # (the same places as after making them: with another path the pages were rendered again at the next run)
                feats[x["key"]] = x
            continue
        todo[cid] = (args, h)
    if not todo:
        return
    if len(todo) > 1:                                           # first the captures nobody has seen yet, then those whose picture is only made anew
        seen = lambda cid: any((project.root / "cache" / "processed" / f"{k}_flat.jpg").exists() for k in todo[cid][0][2])  # noqa: E731
        todo = dict(sorted(todo.items(), key=lambda kv: seen(kv[0])))
    hs = {cid: h for cid, (args, h) in todo.items()}
    wt = lambda cid: (weight or {}).get(cid, 1)                 # progress counts pages (a capture is one or two), like the other stages  # noqa: E731
    total_w = sum(wt(cid) for cid in todo)
    PG.report(label, 0, total_w)
    done_w = 0
    with term.progress(console, disable=not progress) as prog, closing(
            pooled({cid: (work_of(args), args) for cid, (args, h) in todo.items()}, nworkers or workers(s), _low_priority if nworkers else _start_priority)) as work:
        t = prog.add_task(label, total=len(todo))
        for cid, fu in work:
            h, res = hs[cid], []
            try:
                if fu is None:
                    console.print(f"[red]Scan s{cid:06d}: its worker was lost or did not answer several times - left out of this run")
                else:
                    res = fu.result()
            except Exception as e:  # noqa: BLE001
                console.print(f"[red]Scan s{cid:06d}: {e}")
                try:
                    res = work_of(todo[cid][0])(*todo[cid][0])          # once more, here
                except Exception as again:  # noqa: BLE001
                    console.print(f"[red]Scan s{cid:06d} again: {again}")
                    swallowed("pipeline.run_jobs")
            if res:                                     # a failure is never kept: the next run tries again
                if not suffix:
                    PG.meter.again = [a + b for a, b in zip(PG.meter.again, (len(res), 0 if _as_before(project, cid, res) else len(res)))]
                write_geometry(project, cid, h, res, suffix)
            for x in _publish(project, res) if suffix else res:
                feats[x["key"]] = x
            prog.advance(t)
            done_w += wt(cid)
            PG.report(label, done_w, total_w)


def _dewarp(project: Project, s: dict, pages: list, only_new: bool, progress: bool, nworkers: int | None) -> dict:
    """Geometry of every capture in two passes; returns the measurements by page key.

    The second pass refits weak pages with the curvature of strong neighbours on the same side.
    """
    geo_dir = project.root / "cache" / "geometry"
    # group by capture
    caps: dict[int, list[Page]] = {}
    for p in pages:
        caps.setdefault(p.capture_id, []).append(p)
    lamp = lamp_profile(project)
    feats: dict[str, dict] = {}

    page_count: dict[int, int] = {}
    for p in pages:
        page_count[p.capture_id] = page_count.get(p.capture_id, 0) + 1

    def run_jobs(jobs: dict, label: str, suffix: str = ""):
        _run_jobs(project, s, jobs, feats, label, suffix, only_new, progress, nworkers, page_count)

    # pass 1: every capture on its own
    jobs = {cid: capture_job(project, s, pl, None, lamp) for cid, pl in caps.items()}
    run_jobs(jobs, "Dewarping pages")

    # pass 2: weak pages get the curvature model of their neighbours (same side L/R)
    order = [p for p in pages]
    by_part: dict[str, list[Page]] = {}
    for p in order:
        by_part.setdefault(p.part, []).append(p)
    weak_caps: dict[int, dict] = {}
    for part, plist in by_part.items():
        for i, p in enumerate(plist):
            f = feats.get(p.key)
            if not f or not f.get("ok") or _strong(f):
                continue
            neigh = []
            for j in range(max(0, i - 4), min(len(plist), i + 5)):
                fj = feats.get(plist[j].key)
                if j != i and fj and _strong(fj):
                    neigh.append(fj["model"]["coef"])
            if neigh:
                weak_caps.setdefault(p.capture_id, {})[part] = [float(v) for v in np.median(np.array(neigh), axis=0)]
    if weak_caps:
        jobs2 = {cid: capture_job(project, s, caps[cid], pri, lamp) for cid, pri in weak_caps.items()}
        run_jobs(jobs2, "Weak pages with neighbour model", "_prior")      # own cache: must not evict pass 1

    stale = {cid: jobs[cid] for cid in caps if cid not in weak_caps and (geo_dir / f"s{cid:06d}_prior.json").exists()}
    if stale:
        for cid in stale:
            (geo_dir / f"s{cid:06d}_prior.json").unlink()
            (geo_dir / f"s{cid:06d}.json").unlink(missing_ok=True)
        run_jobs(stale, "Dewarping pages")
    return feats


def book_dpi(s: dict, feats: dict) -> float:
    """Resolution of the book: the setting, else the field width of the camera. What lies around the book (also the grid of a cutting mat) does not count:
    the same book has the same size on every table."""
    if any((f.get("measure") or {}).get("sheet") for f in feats.values() if f.get("ok")):
        return float(sheets.DPI)                              # sheets are made at this resolution, in their true size
    return float(s["dpi"]) if s.get("dpi") else s["width"] / s["field_width_mm"] * 25.4


def fit_to_book_page(lay: dict) -> None:
    """Pages with a size of their own (fold-outs, maps) are shrunk, never enlarged, onto the page of the book and centred."""
    cw, ch = lay["canvas"]
    for pl in lay["place"].values():
        own = pl.pop("canvas", None)
        if own:
            sc = min(cw / own[0], ch / own[1], 1.0)
            pl.update(scale=sc, dx=(cw - own[0] * sc) / 2, dy=(ch - own[1] * sc) / 2)


KEEP_SHIFT_MM = 0.5         # pages added later: all pages of the book may lie this much beside the freshly computed place, together, so that the finished pictures stay valid
KEEP_FACING_MM = 0.2        # and the left pages may differ from the right ones in height by no more than this


def keep_placing(lay: dict, prev: dict | None, pages: list, feats: dict, make) -> dict:
    """The layout of a book that got a few more pages, on the canvas and at the place of the last one. The place of the type area is a median over all pages: with every
    page added it moves by hundredths of a millimetre, and every finished picture of the book would be made again for that. The new layout is worked out completely, then all
    pages of a side, old and new, are moved together by that small common difference: they lie as exactly to each other as before. Pages whose own place changed are made
    anew. Where the difference is larger, the canvas is another one or a page would lose print, the new layout counts as it is."""
    place = (prev or {}).get("place") or {}
    mm = float(lay.get("dpi") or 0) / 25.4
    if not place or not mm or abs(float(prev.get("dpi") or 0) / 25.4 / mm - 1) > 0.001 or prev.get("format") != lay.get("format") or prev.get("crop_to") != lay.get("crop_to"):
        return lay
    if any(abs(a - b) > mm for a, b in zip(prev["canvas"], lay["canvas"])):
        return lay
    new = make(prev["canvas"]) if list(prev["canvas"]) != list(lay["canvas"]) else copy.deepcopy(lay)
    if list(new["canvas"]) != list(prev["canvas"]):
        return lay
    sides: dict[str, list[str]] = {}
    for p in pages:
        if p.key in new["place"] and not new["place"][p.key].get("canvas"):
            sides.setdefault(p.part, []).append(p.key)
    move = {}
    for part, keys in sides.items():
        both = [k for k in keys if k in place and not place[k].get("canvas") and place[k].get("anchor") == new["place"][k].get("anchor")]
        if len(both) < 20 or len(both) < 0.5 * len(keys):
            return lay
        d = np.median([[place[k][a] - new["place"][k][a] for a in ("dx", "dy")] for k in both], axis=0)
        if np.abs(d).max() > KEEP_SHIFT_MM * mm:
            return lay
        move[part] = [float(v) for v in d]
    if max(m[1] for m in move.values()) - min(m[1] for m in move.values()) > KEEP_FACING_MM * mm:
        return lay
    cw, ch = new["canvas"]
    for part, keys in sides.items():
        for k in keys:
            pl, box = new["place"][k], new["place"][k].get("keep")
            before = _room(pl, box, cw, ch)
            pl["dx"], pl["dy"] = pl["dx"] + move[part][0], pl["dy"] + move[part][1]
            if before >= 0.0 and _room(pl, box, cw, ch) < -1.0:      # print would leave the page (a box that reached over the edge before holds dirt beside the page, not print)
                return lay
    new["frozen"] = lay.get("frozen")
    return new


def _room(pl: dict, box, cw: int, ch: int) -> float:
    """Pixels between the print of a page and the nearest edge of the canvas (negative: outside)."""
    if not box:
        return 0.0
    sc, sy = pl["scale"], pl.get("scale_y", pl["scale"])
    x0, y0, x1, y1 = box[0] * sc, box[1] * sy, box[2] * sc, box[3] * sy
    return float(min(pl["dx"] + x0, pl["dy"] + y0, cw - pl["dx"] - x1, ch - pl["dy"] - y1))


def _layout_and_tones(project: Project, s: dict, pages: list, feats: dict, dpi: float, freeze: bool) -> tuple:
    """Book-wide layout, black point and paper tone.

    Returns (layout, dpi, black, black per page, tone gain per page); a frozen canvas keeps finished renders valid.
    """
    root = project.root
    frozen_path = root / "cache" / "layout_frozen.json"
    frozen = None
    if frozen_path.exists():
        try:
            frozen = json.loads(frozen_path.read_text())
        except (OSError, ValueError):
            frozen = None
    if frozen and abs(frozen["dpi"] / dpi - 1) <= 0.03:
        dpi = float(frozen["dpi"])
    lay = book_layout(pages, feats, dpi, frozen["canvas"] if frozen else None, s.get("crop_to", "text"), s.get("snap_format", "auto"))
    if frozen and not lay.get("frozen"):
        frozen = None                     # something no longer fits: back to the layout of the whole book
        frozen_path.unlink(missing_ok=True)
    # black point: one value for the whole book, but a stretch with other light (new day, other lamp) gets its own (match_pages)
    per_page: dict[str, float] = {}
    for p in pages:
        f = feats.get(p.key)
        if f and f.get("ok") and f["measure"]["ptype"] == "text":
            g = cv2.imread(f["flat"], cv2.IMREAD_REDUCED_GRAYSCALE_4)
            if g is not None:
                per_page[p.key] = float(np.percentile(g[g < 140], 5)) if (g < 140).any() else 30.0
    black = float(np.clip(np.median(list(per_page.values())) if per_page else 30.0, 0, 60))
    if frozen and abs(frozen["black"] - black) <= 3:
        black = float(frozen["black"])
    page_black = black_points(pages, per_page, black) if s.get("match_pages", True) else {}
    page_tone = tone_gains(pages, feats) if s.get("keep_paper_tone") and s.get("match_pages", True) else {}
    n_text = sum(1 for p in pages if feats.get(p.key, {}).get("ok") and feats[p.key]["measure"]["ptype"] == "text")
    if freeze and not frozen and n_text >= FREEZE_PAGES:
        cw0, ch0 = lay["canvas"]
        grow = 1.0 if lay.get("format") else 1.01                 # a canvas of a book format is kept exactly
        frozen = {"canvas": [int(np.ceil(cw0 * grow)), int(np.ceil(ch0 * grow))], "dpi": dpi, "black": black, "pages": n_text}
        lay = book_layout(pages, feats, dpi, frozen["canvas"], s.get("crop_to", "text"), s.get("snap_format", "auto"))
        if lay.get("frozen"):
            frozen_path.write_text(json.dumps(frozen))
    if not frozen:
        lay = keep_placing(lay, _read_manifest(root / "cache" / "layout.json"), pages, feats,
                           lambda canvas: book_layout(pages, feats, dpi, canvas, s.get("crop_to", "text"), s.get("snap_format", "auto")))
    if not s.get("own_page_sizes", True):
        fit_to_book_page(lay)
    return lay, dpi, black, page_black, page_tone


def _read_manifest(path: Path, seen: looked.Looked | None = None) -> dict | None:
    """The record of a finished rendering; None if there is none or an interrupted run left half of it."""
    try:
        return json.loads(seen.text(path) if seen is not None else path.read_text())
    except (OSError, ValueError):
        return None


def _write_manifest(path: Path, d: dict):
    part = path.with_suffix(".tmp")
    part.write_text(json.dumps(d))
    os.replace(part, path)


def _whole_files(keys: list, folder: Path, seen: looked.Looked, tell: bool = False) -> dict:
    """page key -> (its record, are its finished pictures there and complete). Several at a time: on a slow disk every look into a file waits, and a big book has thousands."""
    def one(key):
        d = _read_manifest(folder / f"{key}.json", seen)
        if not d:
            return key, None
        sizes = d.get("sizes") or {}
        files = {k: Path(v) for k, v in d["files"].items() if isinstance(v, str)}
        if any(f.parent != folder for f in files.values()):     # the book was moved, its pictures with it; the marks in the record were made at the old place
            d.setdefault("home", str(next(iter(files.values())).parent.parent / "processed"))
            d["files"] = {**d["files"], **{k: str(folder / f.name) for k, f in files.items()}}
        return key, (d, all(whole_file(v, sizes.get(k), seen) for k, v in d["files"].items() if isinstance(v, str)))
    out = {}
    with ThreadPoolExecutor(8) as ex:
        for n, (key, got) in enumerate(ex.map(one, keys), 1):
            out[key] = got
            if tell and (n % 10 == 0 or n == len(keys)):
                PG.report("Looking at the finished pages", n, len(keys))
    return out


def _render(project: Project, s: dict, pages: list, feats: dict, lay: dict, dpi: float, black: float, page_black: dict, page_tone: dict,
            progress: bool, nworkers: int | None, limit: int | None = None, give_way=None, look: bool = False) -> dict:
    """Render the pages whose inputs changed (in a process pool); returns the files by page key.
    `limit`: at most that many pages in this call, the ones never rendered first, then the newest (work while scanning: a pass must not hold the
    machine, and the pages of the next captures wait for it); what is left is counted in `project._render_left`.
    `look`: only says which finished pictures are still right, makes none.
    `give_way`: asked after every page; when it says yes the call ends early (somebody waits for the book)."""
    proc_dir = project.root / "cache" / "processed"
    rnd_dir = project.root / "cache" / "render"
    qp = quality_params(s, dpi)
    draw = render_page
    if s.get("unaltered"):
        qp, draw = {**qp, "unaltered": unaltered.VERSION}, unaltered.render
    renders = {}
    todo = []
    known = printkept.placer(project.root)                        # where the cleaning took print away, the page is drawn with more care
    heads = printkept.heads(project.root)                         # above the line of their head stands print, not the mat
    whole = _whole_files([p.key for p in pages], rnd_dir, looked.of(project.root), progress and not look)
    for p in pages:
        f = feats.get(p.key)
        if not f or not f.get("ok"):
            continue
        pl = known(p.key, lay["place"][p.key])
        zones = unaltered.by_hand(p.overrides, HAND_KEYS) if s.get("unaltered") else {k: p.overrides[k] for k in HAND_KEYS if p.overrides.get(k)}
        if zones:
            pl = dict(pl, **zones)
        if zones.get("retype"):                                   # the line the new words stand in is read from the words of the page
            pl = dict(pl, retype_words=retype_words(project.root, p.key, f["flat"], pl, pl.get("canvas") or lay["canvas"]))
        if p.overrides.get("redact"):                             # the black is in the straightened page already; nothing that cleans or brightens may touch it
            pl = dict(pl, redact=p.overrides["redact"])
        canvas_p = pl.get("canvas") or lay["canvas"]
        if not s.get("unaltered") and p.key not in heads:
            pl = auto_erase(pl, f, canvas_p)
        bp = page_black.get(p.key, black)
        imask_f = proc_dir / f"{p.key}_imask.png"
        stamp = (Path(f["flat"]).stat().st_mtime, imask_f.stat().st_mtime if imask_f.exists() else 0)      # the straightened page and its mask of what is not paper
        h = stable_hash(RENDER_VERSION, f.get("flat"), stamp, canvas_p, pl, bp, s["keep_paper_tone"], qp, page_tone.get(p.key))
        tone = page_tone.get(p.key)
        fixed_of = lambda st, flat=f.get("flat"), canvas_p=canvas_p, pl=pl: stable_hash(RENDER_VERSION, flat, st, canvas_p, s["keep_paper_tone"], qp,  # noqa: E731     (bound here: the mark of the picture is worked out later, when the page is drawn)
                            pl.get("anchor") in ("fullbleed", "spread"), pl.get("erase"), pl.get("picture"), pl.get("crop"), pl.get("recolor"), pl.get("retype"), [pl.get(k) for k in HAND_KEYS[6:]],
                            *([pl["bright"]] if pl.get("bright") else []), *([pl["redact"]] if pl.get("redact") else []), *(["gentle"] if pl.get("gentle") else []), *(["pale"] if pl.get("pale") else []))      # (only where it is set: the pages without it keep their pictures)
        fixed = fixed_of(stamp)
        ctx = {"fixed": fixed, "tone": tone, "pl": {**{k: float(pl.get(k, 0.0)) for k in ("scale", "dx", "dy")}, "scale_y": float(pl.get("scale_y", pl.get("scale", 0.0)))}, "black": bp,
               "clean": [k for k in ("cover", "empty", "keep", "plate") if pl.get(k)]}          # how the margins are cleaned: another way, another picture
        base = rnd_dir / p.key
        man = rnd_dir / f"{p.key}.json"
        d, files_ok = whole.get(p.key) or (None, False)
        if d:
            old = d.get("ctx")
            then = str(Path(d["home"]) / Path(f["flat"]).name) if d.get("home") else f["flat"]      # where the page lay when it was drawn
            fixed = fixed_of(stamp, then)
            same = bool(old and old.get("fixed") == fixed)
            if old and not same and files_ok and old.get("sign") and old.get("sign") == fixed_of(_picture_sign(f["flat"], imask_f), then):
                same = True                                       # the straightened page was made again and is the same to the last bit
                old["fixed"] = fixed                              # written down, so that the next run need not read both pictures again
                _write_manifest(man, d)
            near = bool(same and old.get("clean", ctx["clean"]) == ctx["clean"] and _tone_near(old.get("tone"), tone) and abs(old["black"] - bp) <= 2 and abs(old["pl"]["scale"] - ctx["pl"]["scale"]) < 0.002
                        and abs(old["pl"].get("scale_y", old["pl"]["scale"]) - ctx["pl"]["scale_y"]) < 0.002
                        and abs(old["pl"]["dx"] - ctx["pl"]["dx"]) < RENDER_TOL and abs(old["pl"]["dy"] - ctx["pl"]["dy"]) < RENDER_TOL)
            if files_ok and (d.get("hash") == h or near):
                renders[p.key] = d["files"]
                continue
        if look:
            continue
        ctx["sign"] = partial(lambda flat, mask, of: of(_picture_sign(flat, mask)), f["flat"], imask_f, fixed_of)      # worked out when the page is drawn: its file has just been read then
        todo.append((p, f, pl, h, base, man, ctx))
    project._render_left = 0
    if limit and len(todo) > limit:
        todo.sort(key=lambda t: (t[5].exists(), -t[0].sort_key if hasattr(t[0], "sort_key") else 0))      # never rendered first, then the newest
        project._render_left = len(todo) - limit
        todo = todo[:limit]
    looked.of(project.root).save()
    if todo:
        for t_ in todo:                                       # while a page is being made its record is gone: cut off in the middle, its half-new files never pass for finished ones
            t_[5].unlink(missing_ok=True)
        info = {p.key: (h, man, ctx) for p, f, pl, h, base, man, ctx in todo}
        tasks = {p.key: (draw, (f["flat"], str(proc_dir / f"{p.key}_imask.png"), tuple(pl.get("canvas") or lay["canvas"]), pl,
                                       str(base), page_black.get(p.key, black), s["keep_paper_tone"], qp, page_tone.get(p.key))) for p, f, pl, h, base, man, ctx in todo}
        with term.progress(console, disable=not progress) as prog, closing(
                pooled(tasks, nworkers or workers(s), _low_priority if nworkers else _start_priority)) as work:
            t = prog.add_task("Rendering pages (3 variants)", total=len(todo))
            rdone = 0
            PG.report("Rendering pages (3 variants)", 0, len(todo))
            for key, fu in work:
                if fu is None:                                       # a book must not come out with a page missing
                    raise RuntimeError(f"Page {key} could not be rendered: its worker was lost or did not answer several times")
                h, man, ctx = info[key]
                renders[key] = files = fu.result()
                sizes = {k: Path(v).stat().st_size for k, v in files.items() if isinstance(v, str)}
                if not all(whole_file(v, seen=looked.of(project.root)) for v in files.values() if isinstance(v, str)):
                    raise RuntimeError(f"Page {key} was not written completely (disk full?)")
                ctx["sign"] = ctx["sign"]()
                _write_manifest(man, {"hash": h, "files": files, "ctx": ctx, "sizes": sizes})
                prog.advance(t)
                rdone += 1
                PG.report("Rendering pages (3 variants)", rdone, len(todo))
                if give_way and rdone < len(todo) and give_way():
                    project._render_left += len(todo) - rdone
                    break
    return renders


def _tone_near(a, b) -> bool:
    """The evening out of the paper tone (keep_paper_tone) is the same to the eye: less than half a grey level."""
    if a is None or b is None:
        return a is None and b is None
    return max(abs(float(x) - float(y)) for x, y in zip(a, b)) < 0.002


def retype_words(root: Path, key: str, flat: str, pl: dict, canvas) -> list:
    """The recognised words of a page as [text, x0, y0, x1, y1] in shares of the finished picture (the editor's "set into the picture" reads the line from them)."""
    f = Path(root) / "cache" / "ocr" / f"{key}.hocr"
    if not f.is_file():
        return []
    from ..text import ocr as OCR
    h = OCR.parse_hocr(f)
    _, _, pw, ph = h.page
    w, hh = canvas
    try:
        with Image.open(flat) as im:
            fw, fh = im.size
    except OSError:
        return []
    if not pw or not ph:
        return []
    sc = pl.get("scale", 1.0)
    sx, sy, dx, dy = fw * sc / w, fh * pl.get("scale_y", sc) / hh, pl.get("dx", 0.0) / w, pl.get("dy", 0.0) / hh
    from .render import hand_transform
    m = hand_transform(fw, fh, pl)                    # corners and tilt by hand move the print: the words are placed where it went
    out = []
    for t, _c, x0, y0, x1, y1 in h.words:
        a, b, c, d = x0 / pw * fw, y0 / ph * fh, x1 / pw * fw, y1 / ph * fh
        if m is not None:
            pts = np.array([[a, b, 1], [c, b, 1], [c, d, 1], [a, d, 1]], np.float64) @ m.T
            pts = pts[:, :2] / pts[:, 2:3]
            a, b, c, d = pts[:, 0].min(), pts[:, 1].min(), pts[:, 0].max(), pts[:, 1].max()
        out.append([t, dx + a / fw * sx, dy + b / fh * sy, dx + c / fw * sx, dy + d / fh * sy])
    return out


def paper_preview_file(project: Project, key: str, level: str) -> Path:
    """Where the page at one paper level is kept: the name carries a stamp of the hand edits and the tone setting, so a changed page is made anew."""
    page = next((p for p in project.pages() if p.key == key), None)
    stamp = hashlib.md5(json.dumps([page.overrides if page else None, project.settings().get("keep_paper_tone")], sort_keys=True, default=str).encode()).hexdigest()[:8]
    return project.root / "cache" / "preview" / f"{key}_pp{level}_{stamp}_color.jpg"


def preview_page(project: Project, key: str, paper: str | None = None) -> str:
    """One page as it will be exported, from what the last run of the book worked out (its layout and straightened page):
    a matter of a second, for looking at changes made by hand. Written to cache/preview/, the book's files stay.
    With `paper` (off, light, normal, strong) the page is made at that paper clean-up level instead of the book's setting, for comparing the levels."""
    s = project.settings()
    if paper:
        s = {**s, "paper_clean": paper}
    root = project.root
    page = next((p for p in project.pages() if p.key == key), None)
    lay_file = root / "cache" / "layout.json"
    geo = root / "cache" / "geometry" / f"s{page.capture_id:06d}.json" if page else None
    if page is None or not lay_file.is_file() or not geo.is_file():
        raise ValueError("Process or export the book first, then single pages can be previewed")
    lay = json.loads(lay_file.read_text())
    f = next((x for x in _here(root, json.loads(geo.read_text())["pages"]) if x["key"] == key and x.get("ok")), None)
    if f is None or key not in lay["place"]:
        raise ValueError("Process or export the book first, then single pages can be previewed")
    pl = dict(lay["place"][key], **(unaltered.by_hand(page.overrides, HAND_KEYS) if s.get("unaltered") else {k: page.overrides[k] for k in HAND_KEYS if page.overrides.get(k)}))
    pl = printkept.placer(root)(key, pl)
    if page.overrides.get("redact"):
        pl["redact"] = page.overrides["redact"]
    if not s.get("unaltered") and key not in printkept.heads(root):
        pl = auto_erase(pl, f, pl.get("canvas") or lay["canvas"])
    if pl.get("retype"):
        pl = dict(pl, retype_words=retype_words(root, key, f["flat"], pl, pl.get("canvas") or lay["canvas"]))
    out = root / "cache" / "preview"
    out.mkdir(parents=True, exist_ok=True)
    flat = f["flat"]
    if page.overrides.get("redact"):                  # on a copy: the book's own page is blacked out by the next run
        flat = str(out / f"{key}_flat.jpg")
        shutil.copy(f["flat"], flat)
        redact.blacken(Path(flat), page.overrides["redact"])
    old = _read_manifest(root / "cache" / "render" / f"{key}.json") or {}
    black = (old.get("ctx") or {}).get("black", 30.0)
    files = (unaltered.render if s.get("unaltered") else render_page)(flat, str(root / "cache" / "processed" / f"{key}_imask.png"), tuple(pl.get("canvas") or lay["canvas"]), pl,
                        str(out / (f"{key}_pp{paper}" if paper else key)), black, s["keep_paper_tone"], quality_params(s, float(lay["dpi"])))
    if paper:
        shutil.move(files["color"], paper_preview_file(project, key, paper))
        return str(paper_preview_file(project, key, paper))
    return files["color"]


def has_barcode(img: np.ndarray) -> bool:
    """A barcode that can be read anywhere on the picture (the back of a book, a price label)."""
    if not hasattr(cv2, "barcode"):
        return False
    small = cv2.resize(img, (1200, int(img.shape[0] * 1200 / img.shape[1])), interpolation=cv2.INTER_AREA)
    try:
        codes = cv2.barcode.BarcodeDetector().detectAndDecodeWithType(small)[1]
    except cv2.error:
        return False
    return any(codes or ())                              # (stripes that cannot be read may be bold lettering)


def _cover_sides(project: Project, pages: list, feats: dict):
    """Two covers were captured: the one with the barcode is the back, whichever was scanned first. Set by hand it stays."""
    covers = [p for p in pages if (p.overrides or {}).get("mode") == "cover" and feats.get(p.key, {}).get("ok")]
    if len(covers) < 2 or any((p.overrides or {}).get("cover_side") for p in covers):
        return
    coded = []
    for p in covers:
        img = cv2.imread(feats[p.key]["flat"])
        coded.append(img is not None and has_barcode(img))
    if sum(coded) != 1:
        return
    for p, barcode in zip(covers, coded):
        p.overrides = {**(p.overrides or {}), "cover_side": "back" if barcode else "front"}
        project.update_page(p.id, overrides=p.overrides)


def run(project: Project, only_new: bool = True, progress: bool = True, upto: str = "render", nworkers: int | None = None,
        freeze: bool = False, render_limit: int | None = None, give_way=None) -> ProcessResult:
    """freeze: fix the page canvas, scale and black point once enough pages exist (work while scanning), so that later
    pages fit in and the finished renders stay valid."""
    project.need_raw()
    s = project.settings()
    root = project.root
    proc_dir = root / "cache" / "processed"
    (root / "cache" / "render").mkdir(parents=True, exist_ok=True)
    if project.settings().get("layout") == "double" and mark_covers(project):
        console.print("Closed book in the picture: taken as cover")
    pages = project.pages()
    if not pages:
        raise RuntimeError("The project has no pages yet.")
    redact.before(root, pages)
    feats = _dewarp(project, s, pages, only_new, progress, nworkers)
    looked.of(root).save()
    redact.apply(pages, feats, root, project.update_page)
    _cover_sides(project, pages, feats)
    if upto == "geometry":
        return ProcessResult(pages=pages, feats=feats, layout={}, renders={}, dpi=0.0)

    # pass 3: book-wide layout
    dpi = book_dpi(s, feats)
    pages = merge_spreads(project, pages, feats, proc_dir)
    pages = stitch_groups(project, pages, feats, proc_dir, lamp_profile(project))
    redact.apply(pages, feats, root, project.update_page)                    # before anything is made from the pages: pictures and text
    lay, dpi, black, page_black, page_tone = _layout_and_tones(project, s, pages, feats, dpi, freeze)
    if upto == "layout":                          # a check: the pictures that are finished and still right are looked at, none are made
        return ProcessResult(pages=pages, feats=feats, layout=lay, dpi=dpi,
                             renders=_render(project, s, pages, feats, lay, dpi, black, page_black, page_tone, progress, nworkers, look=True))

    # pass 4: render (target resolution, post-processing)
    renders = _render(project, s, pages, feats, lay, dpi, black, page_black, page_tone, progress, nworkers, render_limit, give_way)
    looked.of(root).save()
    for p in pages:
        f = feats.get(p.key)
        if f and f.get("ok"):
            project.update_page(p.id, ptype=f["measure"]["ptype"])
    (root / "cache" / "layout.json").write_text(json.dumps(lay, default=float, indent=1))
    return ProcessResult(pages=pages, feats=feats, layout=lay, renders=renders, dpi=dpi)
