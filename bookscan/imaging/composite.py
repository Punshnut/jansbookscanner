"""Composite pages: double-page spreads as one image and multi-capture stitching of posters/maps."""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
from rich.console import Console

from .pageclean import fill_empty_corners, remove_edge_clamps
from .layout import measure_page
from ..core.project import Page, Project, is_extra
from ..core.utils import PARAMS_VERSION, stable_hash

console = Console()


def _joined_sheet(project: Project, head: Page, keys: list[str], pages: list[Page], proc_dir: Path) -> dict:
    """A fold-out or a flap whose pictures were taken as captures of their own: made from all of them at once, like one that was taken in one go."""
    from .pipeline import beside_page, GEOMETRY_VERSION
    by_key = {p.key: p for p in pages}
    files: list[Path] = []
    for p in (by_key[k] for k in keys if k in by_key):
        more = (p.overrides or {}).get("glare_with") or []
        files += [f for f in (project.root / p.file, *(project.root / x for x in ([more] if isinstance(more, str) else more))) if f.is_file() and f not in files]
    mode, turn, name = head.overrides["mode"], head.overrides.get("turn"), f"{head.key}_stitch"
    key = stable_hash([str(f) for f in files], [f.stat().st_mtime for f in files], GEOMETRY_VERSION, mode, turn, head.part)
    marker = proc_dir / f"{name}_flat.key"
    try:
        made = json.loads(marker.read_text())
        if made["key"] == key and Path(made["page"]["flat"]).is_file():
            return made["page"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    page, info = beside_page([im for im in (cv2.imread(str(f)) for f in files) if im is not None], mode, head.part, proc_dir, name, turn)
    if info.get("lost"):
        console.print(f"[yellow]{head.key}: {len(info['lost'])} of {info['shots']} pictures share too little with the others and were left out - overlap them by about a third.")
    page = {k: page[k] for k in ("flat", "measure", "light", "model")}
    page["measure"]["mode_reason"] = mode
    cv2.imwrite(str(proc_dir / f"{head.key}_imask.png"), np.zeros((page["measure"]["H"] // 4, page["measure"]["W"] // 4), np.uint8))
    marker.write_text(json.dumps({"key": key, "page": page}))
    return page


def stitch_groups(project: Project, pages: list[Page], feats: dict, proc_dir: Path, lamp: str | None) -> list[Page]:
    """Maps/posters/fold-outs from several slightly shifted captures: the dewarped page images are joined into one
    image by feature matching (OpenCV scans mode). Overlapping areas are blended.

    Fold-out stitching with OpenCV's scan mode; on failure the first capture stays usable and the parts are kept.
    """
    heads = [p for p in pages if (p.overrides or {}).get("stitch")]
    drop = {p.key for p in pages if (p.overrides or {}).get("stitch_into")}
    for hp in heads:
        keys = hp.overrides["stitch"]
        members = [feats.get(k) for k in keys]
        if not all(m and m.get("ok") for m in members):
            drop -= {p.key for p in pages if (p.overrides or {}).get("stitch_into") == hp.key}
            continue
        if is_extra(hp):
            feats[hp.key] = {**feats[hp.key], **_joined_sheet(project, hp, keys, pages, proc_dir), "stitched": keys}
            continue
        srcs = [Path(m["flat"]) for m in members]
        out = proc_dir / f"{hp.key}_stitch_flat.jpg"
        key = stable_hash([str(r) for r in srcs], [r.stat().st_mtime for r in srcs], PARAMS_VERSION)
        marker = out.with_suffix(".key")
        ok = out.exists() and marker.exists() and marker.read_text() == key
        if not ok:
            imgs = [cv2.imread(str(r)) for r in srcs]
            st = cv2.Stitcher_create(cv2.Stitcher_SCANS)
            st.setPanoConfidenceThresh(0.3)
            code, pano = st.stitch(imgs)
            if code != cv2.Stitcher_OK:
                console.print(f"[yellow]Map/poster {hp.key}: stitching not possible (code {code}) - too little overlap? "
                              "Only the first capture is used.")
                drop -= {p.key for p in pages if (p.overrides or {}).get("stitch_into") == hp.key}
                feats[hp.key] = {**feats[hp.key], "stitch_failed": True}
                continue
            g = cv2.cvtColor(pano, cv2.COLOR_BGR2GRAY)
            ys, xs = np.where(g > 8)
            pano = pano[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
            ph, pw = pano.shape[:2]
            pano = pano[int(ph * 0.012): ph - int(ph * 0.012), int(pw * 0.012): pw - int(pw * 0.012)]
            pano, _ = remove_edge_clamps(pano)
            pano = fill_empty_corners(pano)
            cv2.imwrite(str(out), pano, [cv2.IMWRITE_JPEG_QUALITY, 93])
            cv2.imwrite(str(proc_dir / f"{hp.key}_imask.png"), np.zeros((pano.shape[0] // 4, pano.shape[1] // 4), np.uint8))
            marker.write_text(key)
        pano = cv2.imread(str(out))
        meas = measure_page(pano)
        meas.update({"W": pano.shape[1], "H": pano.shape[0], "mode": "fullbleed", "mode_auto": "fullbleed",
                     "mode_reason": f"stitched from {len(keys)} captures", "mode_manual": True, "ptype": "image",
                     "text_box": None, "folio": None, "header": None, "image_boxes": []})
        feats[hp.key] = {**feats[hp.key], "flat": str(out), "measure": meas, "stitched": keys}
    for p in pages:
        if p.key in drop:
            feats[p.key] = {**(feats.get(p.key) or {"key": p.key}), "skip": True}
    return [p for p in pages if p.key not in drop]


def merge_spreads(project: Project, pages: list[Page], feats: dict, proc_dir: Path) -> list[Page]:
    """Join double pages with a picture running over the gutter (auto-detected or set manually) into ONE wide page.

    The left page carries the result, the right one is dropped. Returns the page list without the right halves.

    Spread merging is cached: a key file records the sources, so unchanged pairs are not joined again.
    """
    by_cap: dict[int, dict[str, Page]] = {}
    for p in pages:
        by_cap.setdefault(p.capture_id, {})[p.part] = p
    drop = set()
    for cid, d in by_cap.items():
        L, R = d.get("L"), d.get("R")
        if not (L and R):
            continue
        fl, fr = feats.get(L.key), feats.get(R.key)
        if not (fl and fr and fl.get("ok") and fr.get("ok")):
            continue
        ml, mr = fl["measure"], fr["measure"]
        manual = (L.overrides or {}).get("mode") or (R.overrides or {}).get("mode")
        auto = ml.get("mode_auto") == "spread?" and mr.get("mode_auto") == "spread?"
        want = (manual == "spread") or (auto and manual in (None, ""))
        if not want:
            continue
        out = proc_dir / f"{L.key}_spread_flat.jpg"
        src = (fl["flat"], fr["flat"])
        key = stable_hash([src, [Path(x).stat().st_mtime for x in src]])
        marker = out.with_suffix(".key")
        if not (out.exists() and marker.exists() and marker.read_text() == key):
            sf = fl.get("spread_flat")
            if sf and Path(sf).exists():
                wide = cv2.imread(sf)
                cv2.imwrite(str(out), wide, [cv2.IMWRITE_JPEG_QUALITY, 93])
                cv2.imwrite(str(proc_dir / f"{L.key}_imask.png"), np.zeros((wide.shape[0] // 4, wide.shape[1] // 4), np.uint8))
                marker.write_text(key)
        if not (out.exists() and marker.exists() and marker.read_text() == key):
            a, b = cv2.imread(src[0]), cv2.imread(src[1])
            h = max(a.shape[0], b.shape[0])
            if a.shape[0] != h:
                a = cv2.resize(a, (int(a.shape[1] * h / a.shape[0]), h), interpolation=cv2.INTER_CUBIC)
            if b.shape[0] != h:
                b = cv2.resize(b, (int(b.shape[1] * h / b.shape[0]), h), interpolation=cv2.INTER_CUBIC)
            wide = np.hstack([a, b])
            cv2.imwrite(str(out), wide, [cv2.IMWRITE_JPEG_QUALITY, 93])
            cv2.imwrite(str(proc_dir / f"{L.key}_imask.png"), np.zeros((wide.shape[0] // 4, wide.shape[1] // 4), np.uint8))
            marker.write_text(key)
        wide = cv2.imread(str(out))
        meas = dict(ml)
        meas.update({"W": wide.shape[1], "H": wide.shape[0], "mode": "spread", "ptype": "image" if ml["image_frac"] > 0.3 else "mixed",
                     "text_box": None, "folio": None, "header": None, "image_boxes": []})
        feats[L.key] = {**fl, "flat": str(out), "measure": meas, "spread": True}
        feats[R.key] = {**fr, "skip": True}
        drop.add(R.key)
    return [p for p in pages if p.key not in drop]
