"""Verarbeitung: Rohbild → flache, entzerrte, beleuchtungskorrigierte Seite → buchweites Layout → 3 Varianten."""
from __future__ import annotations

import hashlib
import json
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from rich.console import Console
from rich.progress import Progress

from . import geometry as G
from . import progress as PG
from . import light as Lt
from . import objects as O
from .project import Page, Project

console = Console()
# Cache-Version: ändert sich automatisch, wenn sich der Verarbeitungscode ändert
PARAMS_VERSION = hashlib.sha1(b"".join((Path(__file__).parent / f).read_bytes()
                                       for f in ("geometry.py", "light.py", "pipeline.py", "objects.py"))).hexdigest()[:10]


def _workers(s: dict) -> int:
    w = int(s.get("workers") or 0)
    return w if w > 0 else max(1, (os.cpu_count() or 4) - 2)


def _hash(*parts) -> str:
    h = hashlib.sha1()
    for p in parts:
        h.update(json.dumps(p, sort_keys=True, default=str).encode())
    return h.hexdigest()[:16]


def clean_outer_edge(img: np.ndarray, meas: dict, part: str) -> np.ndarray:
    """Außenrand säubern: Seitenschnitt des Buchblocks (graue Streifen), Tischreste, Randschatten jenseits des Satzspiegels.

    Nur wenn die Seite Text hat und kein Bild bis zum Rand reicht. Der Bereich beginnt weit hinter dem Text
    (75 % des Weges zwischen Text und Seitenkante), also dort, wo normal nur leeres Papier ist.
    """
    tb = meas.get("text_box")
    if not tb or meas.get("ptype") not in ("text", "chapter", "mixed") or meas.get("image_frac", 0) > 0.2:
        return img
    H, W = img.shape[:2]
    if part == "R":
        edge = tb[2] + 0.30 * (W - tb[2])
        ramp = np.clip((np.arange(W) - edge) / max(8.0, 0.06 * W), 0, 1)
    elif part == "L":
        edge = tb[0] - 0.30 * tb[0]
        ramp = np.clip((edge - np.arange(W)) / max(8.0, 0.06 * W), 0, 1)
    else:
        return img
    if ramp.max() <= 0:
        return img
    w = (ramp * ramp * (3 - 2 * ramp))[None, :, None].astype(np.float32)
    paper = np.array([245.0, 245.0, 245.0], np.float32)
    # nur helle/glatte Pixel überblenden, damit nichts Dunkles (Schrift, Bild) verschwindet
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    keep_dark = (g < 90)[..., None]
    out = img.astype(np.float32) * (1 - w) + paper * w
    return np.where(keep_dark & (w < 0.999), img, out).astype(np.uint8)


def edge_ink(flat: np.ndarray, strip: float = 0.015) -> dict:
    """Anteil nicht-weißer Pixel in den vier Randstreifen (Vollbild-Erkennung) und am Falzrand."""
    g = cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY)
    H, W = g.shape
    sw, sh = max(3, int(W * strip)), max(3, int(H * strip))
    m = g < 215
    r0, r1, c0, c1 = int(H * 0.15), int(H * 0.85), int(W * 0.15), int(W * 0.85)
    return {"left": float(m[r0:r1, :sw].mean()), "right": float(m[r0:r1, W - sw:].mean()),
            "top": float(m[:sh, c0:c1].mean()), "bottom": float(m[H - sh:, c0:c1].mean())}


def detect_mode(meas: dict, ei: dict, part: str, colorful: bool = False) -> tuple[str, str]:
    """Automatische Einordnung: normal | fullbleed (Vollbild/Poster) | spread (Bild über den Falz)."""
    sides = sum(1 for v in ei.values() if v > 0.55)
    gut = ei["right"] if part == "L" else ei["left"] if part == "R" else 0.0
    if colorful:
        meas["ptype"] = "image"
        meas["image_frac"] = max(meas.get("image_frac", 0), 0.9)
        if part in ("L", "R") and gut > 0.6:
            return "spread?", "bunte Seite läuft bis zum Falz"
        return "fullbleed", "bunt bedruckte Vollbildseite"
    if meas["ptype"] == "image" and meas["image_frac"] > 0.55 and sides >= 2:
        return "fullbleed", "Bild reicht bis an die Ränder"
    if sides >= 3 and meas["ptype"] != "text":
        return "fullbleed", "Inhalt reicht bis an mehrere Ränder"
    if part in ("L", "R") and gut > 0.6 and meas["ptype"] in ("image", "mixed"):
        return "spread?", "Bild läuft bis zum Falz"
    return "normal", ""


def clean_fragments(img: np.ndarray, meas: dict) -> tuple[np.ndarray, dict]:
    """Doppelcheck der fertigen Seite: dunkle Fragmente außerhalb von Text, Kopf-/Fußzeile, Seitenzahl und Bildern entfernen.

    Geschützt (mit Toleranz) sind: Satzspiegel, Kolumnentitel, Seitenzahl, Bildbereiche. Alles andere Dunkle ist Rest
    von Gegenständen, Schatten oder Buchkante. Kleine Reste werden entfernt, große nur gemeldet.
    Rückgabe: (Bild, {"removed": n, "removed_area": Anteil, "left": n, "left_area": Anteil, "boxes": [...]})
    """
    H, W = img.shape[:2]
    info = {"removed": 0, "removed_area": 0.0, "left": 0, "left_area": 0.0, "boxes": []}
    tb = meas.get("text_box")
    if meas.get("ptype") in ("image", "blank") or meas.get("mode") in ("fullbleed", "spread") or not tb:
        return img, info
    f = 2
    g = cv2.cvtColor(cv2.resize(img, (W // f, H // f), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    h, w = g.shape
    prot = np.zeros((h, w), np.uint8)
    mx, my = int(0.03 * w), int(0.02 * h)

    def add(box, px=mx, py=my):
        x0, y0, x1, y1 = [int(v / f) for v in box]
        prot[max(0, y0 - py): min(h, y1 + py), max(0, x0 - px): min(w, x1 + px)] = 1

    add(tb, int(0.05 * w), int(0.03 * h))
    # Kolumnentitel/Seitenzahl-Bänder oben und unten, in der Breite des Satzspiegels (auch wenn nicht einzeln erkannt)
    x0b, x1b = max(0, int(tb[0] / f - 0.05 * w)), min(w, int(tb[2] / f + 0.05 * w))
    prot[int(0.03 * h): int(0.12 * h), x0b:x1b] = 1
    prot[int(0.88 * h): int(0.97 * h), x0b:x1b] = 1
    for key in ("header", "folio"):
        if meas.get(key):
            add(meas[key], int(0.06 * w), int(0.015 * h))
    for b in meas.get("image_boxes") or []:
        add(b, mx, my)
    dark = (g < 150).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(dark, connectivity=8)
    rm = np.zeros((h, w), np.uint8)
    for i in range(1, n):
        x, y, bw, bh, a = st[i]
        if a < 14:
            continue
        sub = prot[y:y + bh, x:x + bw]
        inside = float(sub.mean())
        if inside > 0.5:
            continue
        frac = a / (h * w)
        box = [int(x * f), int(y * f), int((x + bw) * f), int((y + bh) * f)]
        if frac < 0.012:
            rm[lab == i] = 1
            info["removed"] += 1
            info["removed_area"] += frac
        else:
            info["left"] += 1
            info["left_area"] += frac
            info["boxes"].append(box)
    if info["removed"]:
        m = cv2.dilate(rm, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
        m = cv2.resize(m, (W, H), interpolation=cv2.INTER_NEAREST)
        out = cv2.inpaint(img, m, 5, cv2.INPAINT_TELEA) if m.mean() < 0.004 else np.where(m[..., None] > 0, 245, img).astype(np.uint8)
        # weiche Kante, damit keine Konturen sichtbar bleiben
        soft = cv2.GaussianBlur(m.astype(np.float32), (0, 0), 2.0)[..., None]
        out = (img * (1 - soft) + out * soft).astype(np.uint8)
        return out, info
    return img, info


# ---------------------------------------------------------------- Seitenvermessung (flach)



def prune_interior(obj: np.ndarray, inset: float = 0.12) -> tuple[np.ndarray, int]:
    """Beschwerer/Klammern/Finger liegen am Rand, nie mitten in Text oder Bild: Kandidaten, die komplett im Innenbereich
    liegen (Abstand zum Seitenrand > inset), sind sehr wahrscheinlich Bildinhalt und werden nicht maskiert."""
    if obj is None or not obj.any():
        return obj, 0
    H, W = obj.shape[:2]
    n, lab, st, _ = cv2.connectedComponentsWithStats((obj > 0).astype(np.uint8), 8)
    out = obj.copy()
    dropped = 0
    mx, my = W * inset, H * inset
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if x > mx and y > my and x + w < W - mx and y + h < H - my:
            out[lab == i] = 0
            dropped += 1
    return out, dropped

def crop_to_pagemask(flat: np.ndarray, pm: np.ndarray, max_cut: float = 0.15) -> tuple[np.ndarray, np.ndarray]:
    """Vollbild/Karte: Tisch/Matte am Rand abschneiden – nur Zeilen/Spalten, die überwiegend Seitenfläche sind, begrenzt."""
    H, W = flat.shape[:2]
    if pm is None or pm.shape[:2] != (H, W) or not pm.any():
        return flat, pm
    cols = (pm > 0).mean(axis=0) > 0.6
    rows = (pm > 0).mean(axis=1) > 0.6
    if not cols.any() or not rows.any():
        return flat, pm
    x0, x1 = np.where(cols)[0][[0, -1]]
    y0, y1 = np.where(rows)[0][[0, -1]]
    x0, x1 = min(x0, int(W * max_cut)), max(x1, int(W * (1 - max_cut)))
    y0, y1 = min(y0, int(H * max_cut)), max(y1, int(H * (1 - max_cut)))
    return flat[y0:y1 + 1, x0:x1 + 1], pm[y0:y1 + 1, x0:x1 + 1]


def remove_edge_clamps(flat: np.ndarray) -> tuple[np.ndarray, int]:
    """Klammern/Gewichte am Rand einer bunten Seite: kräftig rote oder fast schwarze Flecken, die den Bildrand berühren."""
    H, W = flat.shape[:2]
    f = 4
    sm = cv2.resize(flat, (W // f, H // f), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(sm, cv2.COLOR_BGR2HSV)
    h, s_, v = hsv[..., 0].astype(int), hsv[..., 1].astype(int), hsv[..., 2].astype(int)
    red = ((h < 8) | (h > 172)) & (s_ > 150) & (v > 90)
    dark = v < 55
    cand = (red | dark).astype(np.uint8)
    cand = cv2.morphologyEx(cand, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(cand, 8)
    hh, ww = cand.shape
    zone = np.zeros_like(cand)
    kill = np.zeros_like(cand)
    cnt = 0
    for i in range(1, n):
        x, y, w, hgt, a = st[i]
        if a < 0.002 * hh * ww or a > 0.12 * hh * ww:
            continue
        near = x < 0.04 * ww or y < 0.04 * hh or x + w > 0.96 * ww or y + hgt > 0.96 * hh
        if not near or a / max(1, w * hgt) < 0.35:
            continue
        kill[lab == i] = 1
        cnt += 1
    if not cnt:
        return flat, 0
    kill = cv2.dilate(kill, np.ones((9, 9), np.uint8))
    km = cv2.resize(kill, (W, H), interpolation=cv2.INTER_NEAREST)
    return cv2.inpaint(flat, km * 255, 9, cv2.INPAINT_TELEA), cnt

def measure_page(flat: np.ndarray) -> dict:
    """Satzspiegel, Kopf/Fuß, Seitenzahlbereich, Seitentyp auf der flachen, korrigierten Seite."""
    H, W = flat.shape[:2]
    f = 2
    g = cv2.cvtColor(cv2.resize(flat, (W // f, H // f), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    h, w = g.shape
    # Rand ignorieren (Schnittkanten, Restschatten)
    mx, my = int(w * 0.025), int(h * 0.02)
    bw = (g < 150).astype(np.uint8) * 255
    bw[:my] = 0
    bw[-my:] = 0
    bw[:, :mx] = 0
    bw[:, -mx:] = 0
    n, lab, st, _ = cv2.connectedComponentsWithStats(bw, connectivity=8)
    area = st[:, cv2.CC_STAT_AREA]
    hh, ww = st[:, cv2.CC_STAT_HEIGHT], st[:, cv2.CC_STAT_WIDTH]
    big = (hh > h * 0.05) | (ww > w * 0.3) | (area > h * w * 0.003)
    big[0] = False
    small = (area >= 6) & (hh >= 3) & ~big
    small[0] = False
    ink = float(area[small].sum() / (h * w))
    img_frac = float(area[big].sum() / (h * w))
    # Bildbereiche als Boxen (zur groben Flächenabschätzung)
    img_box_area = 0.0
    for i in np.nonzero(big)[0]:
        img_box_area += ww[i] * hh[i]
    img_frac = max(img_frac, float(img_box_area / (h * w)) * 0.8)
    text = np.isin(lab, np.nonzero(small)[0]).astype(np.uint8)
    rows = text.sum(axis=1)
    rows_on = rows > max(2, 0.004 * w)
    res = {"W": W, "H": H, "ink": ink, "image_frac": img_frac, "text_box": None, "folio": None,
           "header": None, "pitch": None, "ptype": "blank",
           "image_boxes": [[int(st[i, 0] * f), int(st[i, 1] * f), int((st[i, 0] + st[i, 2]) * f), int((st[i, 1] + st[i, 3]) * f)]
                           for i in np.nonzero(big)[0] if area[i] > 0.0004 * h * w][:40]}
    if rows_on.sum() < 3 or ink < 0.0015:
        res["ptype"] = "image" if img_frac > 0.2 else "blank"
        if img_frac > 0.05:
            ys, xs = np.nonzero(np.isin(lab, np.nonzero(big)[0]))
            res["image_box"] = [int(xs.min() * f), int(ys.min() * f), int(xs.max() * f), int(ys.max() * f)]
        return res
    # Zeilen-Segmente
    segs, start = [], None
    for y, on in enumerate(rows_on):
        if on and start is None:
            start = y
        elif not on and start is not None:
            segs.append([start, y])
            start = None
    if start is not None:
        segs.append([start, len(rows_on)])
    # Störungen (einzelne Punkte, Schmutz) verwerfen: zu flach oder zu wenig Tinte
    segs = [sg for sg in segs if sg[1] - sg[0] >= 3 and text[sg[0]:sg[1]].sum() >= 0.01 * w]
    if not segs:
        res["ptype"] = "blank" if img_frac < 0.2 else "image"
        return res
    heights = [b - a for a, b in segs]
    pitch = float(np.median(np.diff([a for a, _ in segs]))) if len(segs) > 2 else float(np.median(heights) * 2)
    res["pitch"] = pitch * f
    # Seitenzahl: erste/letzte Zeile, schmal und im Kopf-/Fußbereich
    for seg in (segs[-1], segs[0]):
        sub = text[seg[0]:seg[1]]
        cols = np.nonzero(sub.sum(axis=0))[0]
        if len(cols) and (cols.max() - cols.min()) < w * 0.12 and (seg[0] > h * 0.85 or seg[1] < h * 0.12):
            res["folio"] = [int(cols.min() * f), int(seg[0] * f), int(cols.max() * f), int(seg[1] * f)]
            segs = [x for x in segs if x is not seg]
            break
    if not segs:
        return res
    # Blöcke (Abstand > 2.2 Zeilen)
    blocks = []
    cur = [segs[0][0], segs[0][1]]
    for a, b in segs[1:]:
        if a - cur[1] > 2.2 * pitch:
            blocks.append(cur)
            cur = [a, b]
        else:
            cur[1] = b
    blocks.append(cur)

    def bx(block):
        sub = text[block[0]:block[1]]
        cols = np.nonzero(sub.sum(axis=0))[0]
        return [int(cols.min()), int(block[0]), int(cols.max()), int(block[1])] if len(cols) else None

    boxes = [bx(b) for b in blocks]
    items = [(b, x) for b, x in zip(blocks, boxes) if x]
    body = []
    for b, x in items:
        bwid = x[2] - x[0]
        bh = b[1] - b[0]
        is_edge = x[1] < h * 0.12 or x[3] > h * 0.88
        if is_edge and bwid < w * 0.2 and bh < pitch * 1.8:
            # Seitenzahl
            if res["folio"] is None:
                res["folio"] = [v * f for v in x]
            continue
        if x[1] < h * 0.1 and bh < pitch * 1.8 and len(items) > 2:
            res["header"] = [v * f for v in x]
            continue
        body.append(x)
    if not body:
        res["ptype"] = "blank" if img_frac < 0.2 else "image"
        return res
    tb = [min(b[0] for b in body), min(b[1] for b in body), max(b[2] for b in body), max(b[3] for b in body)]
    if res["header"]:
        # Kolumnentitel gehört zum Satzspiegel (stabiler Anker, unabhängig davon, ob er als eigener Block erkannt wurde)
        tb[1] = min(tb[1], res["header"][1] // f)
    res["text_box"] = [v * f for v in tb]
    # Breite der Hauptzeilen (robust): Median der rechten Ränder breiter Zeilen
    if img_frac > 0.35:
        res["ptype"] = "image"
    elif img_frac > 0.06:
        res["ptype"] = "mixed"
    elif tb[1] > h * 0.18:
        res["ptype"] = "chapter"
    else:
        res["ptype"] = "text"
    return res


# ---------------------------------------------------------------- Worker: eine Aufnahme

def process_capture(raw_path: str, out_dir: str, keys: list[str], layout: str, settings: dict,
                    priors: dict | None, lamp_profile_path: str | None, overrides: dict) -> list[dict]:
    """Läuft im Unterprozess. Erzeugt für jede Seite ein flaches, korrigiertes Bild + Kennzahlen."""
    cv2.setNumThreads(2)
    img = cv2.imread(raw_path, cv2.IMREAD_COLOR)
    if img is None:
        raise RuntimeError(f"Rohbild nicht lesbar: {raw_path}")
    if lamp_profile_path:
        d = np.load(lamp_profile_path)
        img = Lt.apply_profile(img, d["profile"])
    out = []
    od = Path(out_dir)
    # --- Stufe 1 mit Selbstprüfung: Falzkandidaten der Reihe nach probieren, bis der Schnitt keinen Text zerteilt ---
    cands = [None]
    if layout == "double":
        try:
            cands = [(a, b, st, nm) for a, b, st, nm in G.capture_spine_candidates(img)]
        except Exception:  # noqa: BLE001
            cands = [None]
    attempts, runs = [], []
    EXT = 0.06        # Überlappung über den Falz hinaus (Anteil der Seitenbreite), dann Schnitt im Bundsteg

    def evaluate(cand):
        models, dbg, objmask, pagemask = G.analyze_capture(img, layout, settings.get("focal_factor", 0.85), priors=priors,
                                                           debug=True, spine=cand)
        stage, cut, widths, gaps = [], 0.0, [], []
        for key, m in zip(keys, models):
            if not m.ok:
                stage.append(None)
                continue
            ext = EXT if layout == "double" else 0.0
            flat, (obj, pm) = G.unwrap_page(img, m, extra_small=[objmask, pagemask], ext=ext)
            ext_px = int(round(ext * flat.shape[1] / (1 + ext)))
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
        att = {"spine": cand[3] if cand else "keine", "cut": round(cut, 3), "imbalance": round(imb, 3),
               "score": round(score, 3), "gutter_gap_px": [g for g in gaps]}
        return score, models, dbg, objmask, stage, att

    for ci, cand in enumerate(cands[:4]):
        score, models, dbg, objmask, stage, att = evaluate(cand)
        attempts.append(att)
        runs.append((score, models, dbg, objmask, stage))
        if score < 0.25 and att["imbalance"] < 0.3:
            break          # gut genug: erster Kandidat gewinnt, solange er nicht auffällig ist
    # Immer noch auffällig → Falzlinie systematisch verschieben (feine Suche um den besten Kandidaten)
    if layout == "double" and min(r[0] for r in runs) >= 0.25 and cands and cands[0] is not None:
        base = min(zip([r[0] for r in runs], cands[:len(runs)]), key=lambda t: t[0])[1]
        for off in (-12, 12, -24, 24, -40, 40):
            cand = (base[0], base[1] + off, base[2], f"{base[3]}{off:+d}")
            score, models, dbg, objmask, stage, att = evaluate(cand)
            attempts.append(att)
            runs.append((score, models, dbg, objmask, stage))
            if score < 0.15:
                break
    # Alternative nur wählen, wenn sie deutlich besser ist als der erste Kandidat
    best = runs[0]
    for r in runs[1:]:
        if r[0] < best[0] - 0.15:
            best = r
    score, models, dbg, objmask, stage = best
    if dbg is not None:
        cv2.imwrite(str(od.parent.parent / "debug" / f"{Path(raw_path).stem}_geo.jpg"), dbg, [cv2.IMWRITE_JPEG_QUALITY, 70])
    pages = []
    for key, m, sg in zip(keys, models, stage):
        if sg is None:
            pages.append(None)
            continue
        m, flat, obj, skew, pm = sg
        ovm = (overrides.get(key) or {}).get("mode")
        fcol = G.flat_colorfulness(flat)
        m.pose["flat_colorful"] = round(fcol, 3)
        if fcol > 0.30:
            m.pose["colorful"] = True
        special = (ovm in ("fullbleed", "spread")) or (bool(m.pose.get("colorful")) and ovm != "normal")
        if special:
            # Vollbild/Poster/Doppelbild: Inhalt ist nicht Papier – keine Beleuchtungs-/Gegenstandskorrektur, nur kleine Reste
            # außerhalb der Seitenfläche bleiben unangetastet
            illum, imask, lst = np.full(flat.shape, 245, np.float32), np.zeros(flat.shape[:2], np.uint8), {
                "paper_mean": 0.0, "unevenness": 0.0, "shadow_depth": 0.0, "image_frac": 1.0, "special": True}
            flat_s, pm_s = flat, pm
            flat_s, pm_s = crop_to_pagemask(flat_s, pm_s)
            flat_s, nrem = remove_edge_clamps(flat_s)
            lst["edge_objects_removed"] = nrem
            imask = np.zeros(flat_s.shape[:2], np.uint8)
            pages.append([m, flat_s, np.zeros(flat_s.shape[:2], np.uint8), imask, lst, flat_s.copy(), skew])
            continue
        obj, n_int = prune_interior(obj)
        junk = O.border_junk(flat)
        if junk.any():
            obj = np.maximum(obj, junk)
        # Außerhalb der Seite (Tisch, Klammern, Buchblock-Kante): nur Randbereiche, damit nichts Echtes verschwindet
        out_page = (pm == 0).astype(np.uint8) * 255
        Hq, Wq = out_page.shape
        edge_zone = np.zeros_like(out_page)
        bx, by = int(Wq * 0.15), int(Hq * 0.15)
        edge_zone[:, :bx] = edge_zone[:, Wq - bx:] = 255
        edge_zone[:by] = edge_zone[Hq - by:] = 255
        out_page = cv2.erode(out_page, np.ones((5, 5), np.uint8)) & edge_zone
        if out_page.any():
            obj = np.maximum(obj, out_page)
        illum, imask, lst = Lt.estimate_illumination(flat, exclude=obj)
        corr = Lt.correct(flat, illum, keep_tone=settings.get("keep_paper_tone", False))
        corr = O.fill_objects(corr, obj, texture=bool(settings.get("paper_texture", True)))
        pages.append([m, flat, obj, imask, lst, corr, skew])

    # Trapez/Scherung: gilt für die ganze Aufnahme (Kamera-Neigung) – beide Seiten gemeinsam schätzen
    ks = [G.margin_lines(p[5]) for p in pages if p is not None]
    keystone = [g for g in (k.get("g") for k in ks) if g is not None]
    g_shared = float(np.median(keystone)) if keystone else None
    ki = 0
    for key, m, pg in zip(keys, models, pages):
        ov = overrides.get(key, {})
        if pg is None:
            out.append({"key": key, "ok": False})
            continue
        m, flat, obj, imask, lst, corr, skew = pg
        corr, shear, (imask, obj) = G.apply_margin_rect(corr, ks[ki], g_shared, [imask, obj])
        ki += 1
        lst["occluded"] = float((obj > 0).mean())
        hh_, ww_ = obj.shape[:2]
        core = obj[int(hh_ * 0.08): int(hh_ * 0.92), int(ww_ * 0.08): int(ww_ * 0.92)]
        lst["occluded_core"] = float((core > 0).mean()) if core.size else 0.0
        meas = measure_page(corr)
        ei = edge_ink(corr)
        auto_mode, why = detect_mode(meas, ei, m.part, bool(m.pose.get("colorful")))
        mode = ov.get("mode") or ("normal" if auto_mode == "spread?" else auto_mode)
        if not ov.get("mode") and lst.get("special") and mode == "normal":
            mode = "fullbleed"      # bunte Seite (Karte, Foto): nie als Textseite behandeln
        meas.update({"mode": mode, "mode_auto": auto_mode, "mode_reason": why, "edge_ink": ei,
                     "mode_manual": bool(ov.get("mode"))})
        frag = {"removed": 0, "removed_area": 0.0, "left": 0, "left_area": 0.0, "boxes": []}
        if mode == "normal":
            corr = clean_outer_edge(corr, meas, m.part)
            corr, frag = clean_fragments(corr, meas)
        if ov.get("ptype"):
            meas["ptype"] = ov["ptype"]
        lst["fragments"] = frag
        after = cv2.cvtColor(corr, cv2.COLOR_BGR2GRAY)
        paper = after[(imask == 0) & (after > 150)]
        lst["unevenness_after"] = float(np.std(paper) / max(1.0, np.mean(paper))) if paper.size else 0.0
        lst["glare"] = Lt.glare_fraction(flat)
        fp = od / f"{key}_flat.jpg"
        cv2.imwrite(str(fp), corr, [cv2.IMWRITE_JPEG_QUALITY, 93])
        mp = od / f"{key}_imask.png"
        cv2.imwrite(str(mp), cv2.resize(imask, (imask.shape[1] // 4, imask.shape[0] // 4), interpolation=cv2.INTER_NEAREST))
        out.append({"key": key, "ok": True, "model": {k: v for k, v in m.to_dict().items()},
                    "skew": skew, "shear": shear, "light": lst, "measure": meas, "flat": str(fp),
                    "attempts": attempts, "spine_score": round(score, 3)})
    # Doppelseite als EIN Bild entzerren (gemeinsamer Falz/Höhe), wenn Modus spread (manuell oder automatisch auf beiden Hälften)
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
                pass
    return out


# ---------------------------------------------------------------- Buchweites Layout

def _rolling_median(vals: list, idx: int, radius: int = 6):
    lo, hi = max(0, idx - radius), min(len(vals), idx + radius + 1)
    w = [v for v in vals[lo:hi] if v is not None]
    return float(np.median(w)) if w else None


def book_layout(pages: list[Page], feats: dict[str, dict], dpi: float) -> dict:
    """Berechnet Zielgröße und Platzierung (Skalierung, Versatz) aller Seiten, damit nichts springt."""
    special = [p for p in pages if feats.get(p.key, {}).get("ok") and feats[p.key]["measure"].get("mode") in ("fullbleed", "spread")]
    sp_keys = {p.key for p in special}
    ok = [p for p in pages if feats.get(p.key, {}).get("ok") and p.key not in sp_keys]
    if not ok:
        place0 = {p.key: {"scale": 1.0, "dx": 0.0, "dy": 0.0, "anchor": feats[p.key]["measure"]["mode"],
                          "canvas": [feats[p.key]["measure"]["W"], feats[p.key]["measure"]["H"]]} for p in special}
        return {"canvas": [0, 0], "place": place0}
    sizes = [(feats[p.key]["measure"]["W"], feats[p.key]["measure"]["H"]) for p in ok]
    good_sizes = [sz for p, sz in zip(ok, sizes)
                  if feats[p.key]["model"]["edges"].get("top") and feats[p.key]["model"]["edges"].get("bottom")]
    base = good_sizes if len(good_sizes) >= max(1, len(ok) // 4) else sizes
    cw = int(np.median([s[0] for s in base]))
    ch = int(np.median([s[1] for s in base]))
    place = {}
    groups: dict[str, list[Page]] = {}
    for p in ok:
        groups.setdefault(p.part, []).append(p)
    for part, plist in groups.items():
        n = len(plist)
        scale, tx, ty, ty2 = [], [], [], []
        for p in plist:
            m = feats[p.key]["measure"]
            edges = feats[p.key]["model"]["edges"]
            sc = 1.0
            if edges.get("top") and edges.get("bottom"):
                sc = float(np.clip(ch / max(1, m["H"]), 0.94, 1.06))
            scale.append(sc)
            tb = m.get("text_box")
            if tb and m["ptype"] in ("text", "mixed"):
                tx.append(tb[0] * sc)
                ty.append(tb[1] * sc)
                ty2.append(tb[3] * sc)
            else:
                tx.append(None)
                ty.append(None)
                ty2.append(None)
        # Ziel = gleitender Median (langsame Trends erlaubt, Ausreißer ignoriert)
        gx = [v for v in tx if v is not None]
        gy = [v for v in ty if v is not None]
        if gx:
            medx, medy = float(np.median(gx)), float(np.median(gy))
            madx = float(np.median(np.abs(np.array(gx) - medx))) + 1
            mady = float(np.median(np.abs(np.array(gy) - medy))) + 1
        offs_x, offs_y, kinds = [None] * n, [None] * n, [None] * n
        # Pass 1: Textseiten (Anker = Satzspiegel oben links)
        for i, p in enumerate(plist):
            if tx[i] is None:
                continue
            # Ausreißer (z. B. kurze Seite, eingerückter Block) nicht als Anker verwenden
            if abs(tx[i] - medx) > 6 * madx + 0.03 * cw:
                continue
            Tx = _rolling_median([v if v is None or abs(v - medx) < 6 * madx + 0.03 * cw else None for v in tx], i)
            Ty = _rolling_median([v if v is None or abs(v - medy) < 6 * mady + 0.03 * ch else None for v in ty], i)
            target_x = float(np.median(gx)) if Tx is None else 0.5 * (Tx + medx)
            target_y = float(np.median(gy)) if Ty is None else 0.5 * (Ty + medy)
            offs_x[i] = target_x - tx[i]
            if abs(ty[i] - medy) < 6 * mady + 0.03 * ch:
                offs_y[i] = target_y - ty[i]
            kinds[i] = "text"
        # Pass 2: alle anderen übernehmen den Versatz der Nachbarn (Seitenkanten-Anker)
        for i, p in enumerate(plist):
            m = feats[p.key]["measure"]
            sc = scale[i]
            if offs_x[i] is None:
                offs_x[i] = _rolling_median(offs_x, i, 8)
                kinds[i] = kinds[i] or "nachbarn"
            if offs_y[i] is None:
                if m["ptype"] == "chapter" and m.get("folio") and False:
                    pass
                offs_y[i] = _rolling_median(offs_y, i, 8)
            if offs_x[i] is None:
                offs_x[i] = (cw - m["W"] * sc) / 2
                kinds[i] = "mitte"
            if offs_y[i] is None:
                offs_y[i] = (ch - m["H"] * sc) / 2
            # Begrenzen
            offs_x[i] = float(np.clip(offs_x[i], -0.15 * cw, 0.15 * cw))
            offs_y[i] = float(np.clip(offs_y[i], -0.15 * ch, 0.15 * ch))
            place[p.key] = {"scale": sc, "dx": offs_x[i], "dy": offs_y[i], "anchor": kinds[i]}
    # Leinwand so groß wählen, dass kein Text abgeschnitten wird (Seiten mit breiterem Zuschnitt)
    ext = []
    for p in ok:
        tb = feats[p.key]["measure"].get("text_box")
        pl = place.get(p.key)
        if tb and pl:
            sc = pl["scale"]
            ext.append((pl["dx"] + tb[0] * sc, pl["dy"] + tb[1] * sc, pl["dx"] + tb[2] * sc, pl["dy"] + tb[3] * sc))
    if ext:
        E = np.array(ext)
        mx, my = 0.06 * cw, 0.04 * ch
        sx = max(0.0, mx - float(np.percentile(E[:, 0], 2)))
        sy = max(0.0, my - float(np.percentile(E[:, 1], 2)))
        for pl in place.values():
            pl["dx"] += sx
            pl["dy"] += sy
        cw = int(max(cw, np.percentile(E[:, 2], 98) + sx + mx))
        ch = int(max(ch, np.percentile(E[:, 3], 98) + sy + my))
    # Jitter (Abweichung des Satzspiegels vom Gruppen-Median, in mm)
    px_mm = dpi / 25.4
    jit = []
    for part, plist in groups.items():
        pos = []
        for p in plist:
            tb = feats[p.key]["measure"].get("text_box")
            if tb and feats[p.key]["measure"]["ptype"] == "text":
                pl = place[p.key]
                pos.append((p.key, pl["dx"] + tb[0] * pl["scale"], pl["dy"] + tb[1] * pl["scale"]))
        if pos:
            mx = np.median([q[1] for q in pos])
            my = np.median([q[2] for q in pos])
            for k, x, y in pos:
                j = float(np.hypot(x - mx, y - my) / px_mm)
                place[k]["jitter_mm"] = j
                jit.append(j)
    for p in special:   # Vollbild/Doppelseite: eigene Größe, keine Verschiebung, nicht Teil der Satzspiegel-Statistik
        place[p.key] = {"scale": 1.0, "dx": 0.0, "dy": 0.0, "anchor": feats[p.key]["measure"]["mode"],
                        "canvas": [feats[p.key]["measure"]["W"], feats[p.key]["measure"]["H"]]}
    return {"canvas": [cw, ch], "place": place, "dpi": dpi,
            "jitter_median_mm": float(np.median(jit)) if jit else None,
            "jitter_p95_mm": float(np.percentile(jit, 95)) if jit else None}


# ---------------------------------------------------------------- Rendern der 3 Varianten

def render_page(flat_path: str, imask_path: str, canvas: tuple[int, int], pl: dict, out_base: str,
                black: float, keep_tone: bool, q: dict) -> dict:
    cv2.setNumThreads(2)
    flat = cv2.imread(flat_path, cv2.IMREAD_COLOR)
    cw, ch = canvas
    sc = pl["scale"]
    if abs(sc - 1.0) > 1e-3:
        flat = cv2.resize(flat, (int(round(flat.shape[1] * sc)), int(round(flat.shape[0] * sc))), interpolation=cv2.INTER_AREA if sc < 1 else cv2.INTER_CUBIC)
    # Randstreifen säubern: Restschatten (Falz/Schnitt) am äußersten Rand auf Papierweiß ziehen
    fh0, fw0 = flat.shape[:2]
    band = 0 if pl.get("anchor") in ("fullbleed", "spread") else max(4, int(0.03 * fw0))
    if band == 0:
        band = 1
    g0 = flat.mean(axis=2)
    for sl, ramp in ((np.s_[:, :band], np.linspace(1, 0, band)[None, :]),
                     (np.s_[:, fw0 - band:], np.linspace(0, 1, band)[None, :]),
                     (np.s_[:band // 2, :], np.linspace(1, 0, band // 2)[:, None]),
                     (np.s_[fh0 - band // 2:, :], np.linspace(0, 1, band // 2)[:, None])):
        reg = flat[sl].astype(np.float32)
        light_px = (g0[sl] > 120)[..., None]
        w = (ramp[..., None] * light_px)
        if pl.get("anchor") not in ("fullbleed", "spread"):
            flat[sl] = (reg * (1 - w) + 245.0 * w).astype(np.uint8)
    paper = np.median(flat[flat.mean(axis=2) > 200].reshape(-1, 3), axis=0) if (flat.mean(axis=2) > 200).any() else np.array([245, 245, 245])
    if not keep_tone:
        paper = np.array([245, 245, 245])
    canvas_img = np.empty((ch, cw, 3), np.uint8)
    canvas_img[:] = paper.astype(np.uint8)
    dx, dy = int(round(pl["dx"])), int(round(pl["dy"]))
    fh, fw = flat.shape[:2]
    x0, y0 = max(0, dx), max(0, dy)
    x1, y1 = min(cw, dx + fw), min(ch, dy + fh)
    if x1 > x0 and y1 > y0:
        canvas_img[y0:y1, x0:x1] = flat[y0 - dy:y1 - dy, x0 - dx:x1 - dx]
    # Bildbereichsmaske auf die Leinwand bringen
    mcan = np.zeros((ch, cw), np.uint8)
    im = cv2.imread(imask_path, cv2.IMREAD_GRAYSCALE)
    if im is not None and im.any():
        im = cv2.resize(im, (int(round(im.shape[1] * 4 * sc)), int(round(im.shape[0] * 4 * sc))), interpolation=cv2.INTER_NEAREST)
        ih, iw = im.shape
        xa, ya = max(0, dx), max(0, dy)
        xb, yb = min(cw, dx + iw), min(ch, dy + ih)
        if xb > xa and yb > ya:
            mcan[ya:yb, xa:xb] = im[ya - dy:yb - dy, xa - dx:xb - dx]
    return enhance_and_save(canvas_img, mcan, out_base, black, q)


def _unsharp(img: np.ndarray, sigma: float, amount: float, thresh: float = 2.0) -> np.ndarray:
    """Unscharf maskieren mit Schwelle (Rauschen wird nicht verstärkt)."""
    f = img.astype(np.float32)
    bl = cv2.GaussianBlur(f, (0, 0), sigma)
    d = f - bl
    d = np.where(np.abs(d) > thresh, d, 0)
    return np.clip(f + amount * d, 0, 255).astype(np.uint8)


def enhance_and_save(color: np.ndarray, imgmask: np.ndarray, out_base: str, black: float, q: dict) -> dict:
    """Moderne Scan-Nachbearbeitung je Variante, in Zielauflösung.

    Farbe:  Entrauschen → Tonwerte (Schwarz-/Weißpunkt) → leichte Sättigung in Bildern → Hochskalieren (Lanczos) → Schärfen
    Grau:   aus der aufbereiteten Farbe → Tonwerte/Gamma → Hochskalieren → kräftiger schärfen
    S/W:    600 dpi aus Grau → adaptive Schwelle (glatte Kanten durch Hochskalieren vor der Schwelle) → Entflecken;
            Bilder werden gerastert (Dithering)
    """
    out = {}
    ch, cw = color.shape[:2]
    up_c = q["up_color"]
    up_b = q["up_bw"]
    # Riesenformate (Ausklapper, Poster): Pixelzahl begrenzen, sonst sprengt es Speicher und PDF-Werkzeuge
    Hc, Wc = color.shape[:2]
    cap = lambda up, limit: max(1.0, min(up, (limit / max(1, Hc * Wc)) ** 0.5))  # noqa: E731
    up_c, up_b = cap(up_c, 90e6), cap(up_b, 120e6)
    # Entrauschen (Kamerarauschen, v. a. aus aufgehellten Schattenbereichen)
    den = cv2.fastNlMeansDenoisingColored(color, None, q["denoise"], q["denoise"], 5, 15) if q["denoise"] > 0 else color
    # Tonwerte: buchweiter Schwarzpunkt → 12, Papier → 252
    f = den.astype(np.float32)
    f = np.clip((f - black) / (245.0 - black), 0, 1.1) * 240.0 + 12.0
    # Bildbereiche: etwas mehr Farbe
    if imgmask.any():
        hsv = cv2.cvtColor(np.clip(f, 0, 255).astype(np.uint8), cv2.COLOR_BGR2HSV).astype(np.float32)
        mm = cv2.GaussianBlur((imgmask > 0).astype(np.float32), (0, 0), 4)
        hsv[..., 1] = np.clip(hsv[..., 1] * (1 + 0.12 * mm), 0, 255)
        f = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR).astype(np.float32)
    col = np.clip(f, 0, 255).astype(np.uint8)
    W2, H2 = int(round(cw * up_c)), int(round(ch * up_c))
    col_up = cv2.resize(col, (W2, H2), interpolation=cv2.INTER_LANCZOS4) if up_c != 1 else col
    col_up = _unsharp(col_up, 1.0 * up_c, q["sharpen"])
    p_color = out_base + "_farbe.jpg"
    cv2.imwrite(p_color, col_up, [cv2.IMWRITE_JPEG_QUALITY, q["jpeg"], cv2.IMWRITE_JPEG_OPTIMIZE, 1])
    out["farbe"] = p_color
    # Graustufen
    g = cv2.cvtColor(col, cv2.COLOR_BGR2GRAY).astype(np.float32)
    g = 255.0 * (np.clip(g, 0, 255) / 255.0) ** 1.08
    g8 = g.astype(np.uint8)
    g_up = cv2.resize(g8, (W2, H2), interpolation=cv2.INTER_LANCZOS4) if up_c != 1 else g8
    g_up = _unsharp(g_up, 1.0 * up_c, q["sharpen"] * 1.3)
    p_gray = out_base + "_grau.jpg"
    cv2.imwrite(p_gray, g_up, [cv2.IMWRITE_JPEG_QUALITY, q["jpeg"], cv2.IMWRITE_JPEG_OPTIMIZE, 1])
    out["grau"] = p_gray
    # Schwarz/Weiß in hoher Auflösung
    W3, H3 = int(round(cw * up_b)), int(round(ch * up_b))
    gb = cv2.resize(g8, (W3, H3), interpolation=cv2.INTER_LANCZOS4)
    gb = cv2.GaussianBlur(gb, (0, 0), 0.6 * up_b)          # Treppen/Rauschen glätten vor der Schwelle
    block = int(0.12 * q["dpi_bw"]) | 1                   # ~3 mm Umgebung
    bw = cv2.adaptiveThreshold(gb, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, block, 14)
    bw = np.where(gb < 100, 0, bw).astype(np.uint8)
    # Entflecken: winzige schwarze Punkte entfernen
    n, lab, st, _ = cv2.connectedComponentsWithStats(255 - bw, connectivity=8)
    tiny = np.nonzero(st[:, cv2.CC_STAT_AREA] < max(4, int((q["dpi_bw"] / 600) ** 2 * 6)))[0]
    tiny = tiny[tiny > 0]
    if len(tiny):
        bw[np.isin(lab, tiny)] = 255
    if imgmask.any():
        mb = cv2.resize(imgmask, (W3, H3), interpolation=cv2.INTER_NEAREST)
        gd = cv2.resize(g8, (W3, H3), interpolation=cv2.INTER_CUBIC)
        dith = np.asarray(Image.fromarray(gd).convert("1"), dtype=np.uint8) * 255
        bw = np.where((mb > 0) & (gd < 235), dith, bw).astype(np.uint8)
    p_bw = out_base + "_sw.png"
    Image.fromarray(bw).convert("1").save(p_bw, optimize=True)
    out["sw"] = p_bw
    th = cv2.resize(g8, (cw // 6, ch // 6), interpolation=cv2.INTER_AREA)
    p_th = out_base + "_thumb.jpg"
    cv2.imwrite(p_th, th, [cv2.IMWRITE_JPEG_QUALITY, 80])
    out["thumb"] = p_th
    out["dpi_farbe"] = out["dpi_grau"] = q["dpi"] * up_c
    out["dpi_sw"] = q["dpi"] * up_b
    return out


def quality_params(s: dict, dpi: float) -> dict:
    out_dpi = float(s.get("out_dpi") or 400)
    bw_dpi = float(s.get("bw_dpi") or 600)
    return {"dpi": dpi, "up_color": max(1.0, out_dpi / dpi), "up_bw": max(1.0, bw_dpi / dpi),
            "dpi_bw": max(dpi, bw_dpi), "denoise": int(s.get("denoise", 3)), "sharpen": float(s.get("sharpen", 0.6)),
            "jpeg": int(s.get("jpeg_out", 90))}


# ---------------------------------------------------------------- Orchestrierung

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



def stitch_groups(project: Project, pages: list[Page], feats: dict, proc_dir: Path, lamp: str | None) -> list[Page]:
    """Mehrteilige Ausklapper: Rohaufnahmen per Merkmalsabgleich (Scans-Modus) zu einem großen Bild verbinden."""
    heads = [p for p in pages if (p.overrides or {}).get("stitch")]
    drop = {p.key for p in pages if (p.overrides or {}).get("stitch_into")}
    by_cap = {}
    for p in pages:
        by_cap.setdefault(p.capture_id, p)
    for hp in heads:
        cids = hp.overrides["stitch"]
        raws = [project.root / by_cap[c].file for c in cids if c in by_cap]
        out = proc_dir / f"{hp.key}_stitch_flat.jpg"
        key = _hash([str(r) for r in raws], [r.stat().st_mtime for r in raws], lamp, PARAMS_VERSION)
        marker = out.with_suffix(".key")
        if not (out.exists() and marker.exists() and marker.read_text() == key):
            imgs = [cv2.imread(str(r)) for r in raws]
            if lamp:
                d = np.load(lamp)
                imgs = [Lt.apply_profile(i, d["profile"]) for i in imgs]
            st = cv2.Stitcher_create(cv2.Stitcher_SCANS)
            st.setPanoConfidenceThresh(0.3)
            code, pano = st.stitch(imgs)
            if code != cv2.Stitcher_OK:
                console.print(f"[yellow]Ausklapper {hp.key}: Zusammensetzen nicht möglich (Code {code}) – Aufnahmen überlappen zu wenig?")
                drop -= {p.key for p in pages if (p.overrides or {}).get("stitch_into") == hp.key}
                continue
            g = cv2.cvtColor(pano, cv2.COLOR_BGR2GRAY)
            ys, xs = np.where(g > 8)
            pano = pano[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
            pano, _ = remove_edge_clamps(pano)
            cv2.imwrite(str(out), pano, [cv2.IMWRITE_JPEG_QUALITY, 93])
            cv2.imwrite(str(proc_dir / f"{hp.key}_imask.png"), np.zeros((pano.shape[0] // 4, pano.shape[1] // 4), np.uint8))
            marker.write_text(key)
        pano = cv2.imread(str(out))
        meas = measure_page(pano)
        meas.update({"W": pano.shape[1], "H": pano.shape[0], "mode": "fullbleed", "mode_auto": "fullbleed", "mode_reason": "Ausklapper aus mehreren Aufnahmen",
                     "mode_manual": True, "ptype": "image", "text_box": None, "folio": None, "header": None, "image_boxes": []})
        base = feats.get(hp.key) or {}
        model = base.get("model") or G.PageModel(part=hp.part).to_dict()
        feats[hp.key] = {"key": hp.key, "ok": True, "model": model, "skew": 0.0, "shear": 0.0, "flat": str(out), "measure": meas, "stitched": cids,
                         "light": {"paper_mean": 0.0, "unevenness": 0.0, "shadow_depth": 0.0, "image_frac": 1.0, "special": True,
                                   "occluded": 0.0, "occluded_core": 0.0, "fragments": {"removed": 0, "left": 0, "boxes": []}, "glare": 0.0,
                                   "unevenness_after": 0.0},
                         "attempts": [], "spine_score": 0.0}
    for p in pages:
        if p.key in drop:
            feats[p.key] = {**(feats.get(p.key) or {"key": p.key}), "skip": True}
    return [p for p in pages if p.key not in drop]

def merge_spreads(project: Project, pages: list[Page], feats: dict, proc_dir: Path) -> list[Page]:
    """Doppelseiten, über deren Falz ein Bild läuft (automatisch erkannt oder per Schalter), zu EINER breiten Seite verbinden.

    Die linke Seite trägt das Ergebnis, die rechte entfällt. Rückgabe: Seitenliste ohne die rechten Hälften.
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
        key = _hash([src, [Path(x).stat().st_mtime for x in src]])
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


def run(project: Project, only_new: bool = True, progress: bool = True, upto: str = "render") -> ProcessResult:
    s = project.settings()
    root = project.root
    proc_dir = root / "cache" / "processed"
    geo_dir = root / "cache" / "geometry"
    rnd_dir = root / "cache" / "render"
    rnd_dir.mkdir(parents=True, exist_ok=True)
    pages = project.pages()
    if not pages:
        raise RuntimeError("Projekt hat noch keine Seiten.")
    # Aufnahmen gruppieren
    caps: dict[int, list[Page]] = {}
    for p in pages:
        caps.setdefault(p.capture_id, []).append(p)
    lamp_dir = root / "calibration"
    profiles = {f.stem: f for f in lamp_dir.glob("lamp_*.npz")}
    lamp = str(next(iter(profiles.values()))) if len(profiles) == 1 else None
    feats: dict[str, dict] = {}

    def cap_job(cid, plist, priors):
        raw = root / plist[0].file
        st = raw.stat()
        layout_c = "double" if any(p.part in ("L", "R") for p in plist) else "single"
        keys_all = [f"s{cid:06d}_{x}" for x in (("L", "R") if layout_c == "double" else ("F",))]
        ov = {p.key: p.overrides for p in plist}
        h = _hash(PARAMS_VERSION, raw.name, st.st_size, int(st.st_mtime), layout_c, priors, ov,
                  s["focal_factor"], s["keep_paper_tone"], lamp, s.get("paper_texture", True))
        return (str(raw), str(proc_dir), keys_all, layout_c, s, priors, lamp, ov), h

    def run_jobs(jobs: dict, label: str):
        todo = {}
        for cid, (args, h) in jobs.items():
            gp = geo_dir / f"s{cid:06d}.json"
            if only_new and gp.exists():
                d = json.loads(gp.read_text())
                if d.get("hash") == h and all(Path(x.get("flat", "")).exists() for x in d["pages"] if x.get("ok")):
                    for x in d["pages"]:
                        feats[x["key"]] = x
                    continue
            todo[cid] = (args, h)
        if not todo:
            return
        with ProcessPoolExecutor(_workers(s)) as ex, Progress(console=console, disable=not progress) as prog:
            t = prog.add_task(label, total=len(todo))
            done_n = 0
            PG.report(label, 0, len(todo))
            futs = {ex.submit(process_capture, *args): (cid, h) for cid, (args, h) in todo.items()}
            for fu in as_completed(futs):
                cid, h = futs[fu]
                try:
                    res = fu.result()
                except Exception as e:  # noqa: BLE001
                    console.print(f"[red]Scan s{cid:06d}: {e}")
                    res = []
                for x in res:
                    feats[x["key"]] = x
                (geo_dir / f"s{cid:06d}.json").write_text(json.dumps({"hash": h, "pages": res}, default=float))
                prog.advance(t)
                done_n += 1
                PG.report(label, done_n, len(todo))

    # Durchgang 1: jede Aufnahme für sich
    jobs = {cid: cap_job(cid, pl, None) for cid, pl in caps.items()}
    run_jobs(jobs, "Seiten entzerren")

    # Durchgang 2: schwache Seiten bekommen das Krümmungsmodell der Nachbarn (gleiche Seite L/R)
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
        jobs2 = {cid: cap_job(cid, caps[cid], pri) for cid, pri in weak_caps.items()}
        run_jobs(jobs2, "Schwache Seiten mit Nachbar-Modell")

    if upto == "geometry":
        return ProcessResult(pages=pages, feats=feats, layout={}, renders={}, dpi=0.0)

    # Durchgang 3: buchweites Layout
    # Maßstab: Schneidematte (1-cm-Raster) neben dem Buch → echte DPI; sonst Einstellung/Schätzung
    mats = [f["model"]["pose"].get("mat_dpi") for f in feats.values() if f.get("ok") and f["model"]["pose"].get("mat_dpi")
            and 120 <= f["model"]["pose"]["mat_dpi"] <= 500]
    if len(mats) < max(1, len(feats) // 3):
        mats = []        # nur wenn die Mehrheit der Aufnahmen ein Raster zeigt
    if s.get("dpi"):
        dpi = float(s["dpi"])
    elif mats:
        dpi = float(np.median(mats))
    else:
        dpi = s["width"] / s["field_width_mm"] * 25.4
    pages = merge_spreads(project, pages, feats, proc_dir)
    pages = stitch_groups(project, pages, feats, proc_dir, lamp)
    lay = book_layout(pages, feats, dpi)
    # Schwarzpunkt buchweit
    blacks = []
    for p in pages[:: max(1, len(pages) // 40)]:
        f = feats.get(p.key)
        if f and f.get("ok") and f["measure"]["ptype"] == "text":
            g = cv2.imread(f["flat"], cv2.IMREAD_GRAYSCALE)
            if g is not None:
                g = g[::4, ::4]
                blacks.append(float(np.percentile(g[g < 140], 5)) if (g < 140).any() else 30.0)
    black = float(np.clip(np.median(blacks) if blacks else 30.0, 0, 60))

    # Durchgang 4: rendern (Zielauflösung, Nachbearbeitung)
    qp = quality_params(s, dpi)
    renders = {}
    todo = []
    for p in pages:
        f = feats.get(p.key)
        if not f or not f.get("ok"):
            continue
        pl = lay["place"][p.key]
        h = _hash(PARAMS_VERSION, f.get("flat"), Path(f["flat"]).stat().st_mtime, pl.get("canvas") or lay["canvas"], pl, black, s["keep_paper_tone"], qp)
        base = rnd_dir / p.key
        man = rnd_dir / f"{p.key}.json"
        if man.exists():
            d = json.loads(man.read_text())
            if d.get("hash") == h and all(Path(v).exists() for v in d["files"].values() if isinstance(v, str)):
                renders[p.key] = d["files"]
                continue
        todo.append((p, f, pl, h, base, man))
    if todo:
        with ProcessPoolExecutor(_workers(s)) as ex, Progress(console=console, disable=not progress) as prog:
            t = prog.add_task("Seiten setzen (3 Varianten)", total=len(todo))
            rdone = 0
            PG.report("Seiten setzen (3 Varianten)", 0, len(todo))
            futs = {ex.submit(render_page, f["flat"], str(proc_dir / f"{p.key}_imask.png"), tuple(pl.get("canvas") or lay["canvas"]), pl,
                              str(base), black, s["keep_paper_tone"], qp): (p, h, man) for p, f, pl, h, base, man in todo}
            for fu in as_completed(futs):
                p, h, man = futs[fu]
                files = fu.result()
                renders[p.key] = files
                man.write_text(json.dumps({"hash": h, "files": files}))
                prog.advance(t)
                rdone += 1
                PG.report("Seiten setzen (3 Varianten)", rdone, len(todo))
    for p in pages:
        f = feats.get(p.key)
        if f and f.get("ok"):
            project.update_page(p.id, ptype=f["measure"]["ptype"])
    (root / "cache" / "layout.json").write_text(json.dumps(lay, default=float, indent=1))
    return ProcessResult(pages=pages, feats=feats, layout=lay, renders=renders, dpi=dpi)
