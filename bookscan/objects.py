"""Gegenstände auf dem Buch erkennen (Beschwerer, Finger, Klammern) und aus den Seiten herausrechnen.

Idee: Ein Beschwerer ist kein Papier und kein gedrucktes Bild. Er
  - ist dunkel oder hautfarben,
  - ragt meist über den Buchrand hinaus (liegt *auf* dem Buch, Teil außerhalb des Buchumrisses),
  - oder ist unregelmäßig geformt (gedruckte Bilder sind fast immer rechteckig).
Erkannte Bereiche werden in der flachen Seite mit Papier gefüllt und im Bericht vermerkt.
Text, der darunter liegt, lässt sich nicht zurückholen – dafür gibt es den Hinweis „verdeckt“.
"""
from __future__ import annotations

import cv2
import numpy as np


def _text_touches(gray: np.ndarray, comp: np.ndarray, bbox) -> int:
    """Zählt, an wie vielen Seiten (links/rechts) Schrift direkt an den Bereich grenzt.

    Gedruckte Bilder haben einen weißen Abstand zum Text; ein aufgelegter Gegenstand schneidet Zeilen ab.
    """
    H, W = gray.shape
    x, y, w, h = bbox
    bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 15) > 0
    band = max(4, int(W * 0.012))
    rows = np.arange(y + h // 6, y + h - h // 6)
    if len(rows) < 5:
        return 0
    touches = 0
    for side in (-1, 1):
        hits = 0
        for r in rows[:: max(1, len(rows) // 40)]:
            xs = np.nonzero(comp[r])[0]
            if not len(xs):
                continue
            edge = xs[0] if side < 0 else xs[-1]
            a, b = (edge - band, edge - 2) if side < 0 else (edge + 2, edge + band)
            a, b = max(0, a), min(W, b)
            if b > a and bw[max(0, r - 3):r + 4, a:b].mean() > 0.06:
                hits += 1
        if hits >= 0.35 * min(40, len(rows)):
            touches += 1
    return touches


def detect_objects(small: np.ndarray, paper: np.ndarray) -> np.ndarray:
    """small: BGR-Analysebild, paper: Papiermaske (255 = Papier). Gibt Objektmaske (255) zurück."""
    H, W = paper.shape
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    v = hsv[..., 2].astype(np.float32)
    level = float(np.percentile(v[paper > 0], 90)) if (paper > 0).any() else 200.0
    dark = v < 0.45 * level
    h, sat = hsv[..., 0], hsv[..., 1]
    skin = (((h < 20) | (h > 170)) & (sat > 45) & (sat < 190) & (v > 0.35 * level) & (v < 0.97 * level))
    cand = ((dark | skin).astype(np.uint8) * 255)
    k = max(3, W // 400)
    cand = cv2.morphologyEx(cand, cv2.MORPH_OPEN, np.ones((k, k), np.uint8))
    cand = cv2.morphologyEx(cand, cv2.MORPH_CLOSE, np.ones((k * 3, k * 3), np.uint8))

    # Buchumriss = konvexe Hülle des Papiers
    cnts, _ = cv2.findContours(paper, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        return np.zeros_like(paper)
    hull = np.zeros_like(paper)
    big = [c for c in cnts if cv2.contourArea(c) > 0.05 * H * W] or [max(cnts, key=cv2.contourArea)]
    cv2.fillPoly(hull, [cv2.convexHull(np.vstack(big))], 255)

    # nur in Buchnähe suchen (sonst verschmilzt ein dunkler Gegenstand mit dunklem Tisch)
    near = cv2.dilate(hull, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (W // 25 * 2 + 1, W // 25 * 2 + 1)))
    cand[near == 0] = 0
    out = np.zeros_like(paper)
    n, lab, st, _ = cv2.connectedComponentsWithStats(cand, connectivity=8)
    for i in range(1, n):
        area = st[i, cv2.CC_STAT_AREA]
        if area < 0.002 * H * W:
            continue
        comp = lab == i
        inside = (comp & (hull > 0)).sum()
        if inside < 0.15 * area:
            continue                       # liegt nicht auf dem Buch (Tisch, Hintergrund)
        outside_frac = 1.0 - inside / area
        ys, xs = np.nonzero(comp)
        pts = np.stack([xs, ys], 1).astype(np.float32)
        (_, _), (rw, rh), _ = cv2.minAreaRect(pts)
        rect = area / max(1.0, rw * rh)
        is_skin = skin[comp].mean() > 0.5
        # dünne lange Schatten (Falz) ausschließen
        if min(rw, rh) < 0.03 * W:
            continue
        very_dark = float(np.median(v[comp])) < 0.3 * level
        cuts_text = False
        if very_dark and outside_frac <= 0.04 and rect >= 0.8:
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            cuts_text = _text_touches(gray, comp, (st[i, 0], st[i, 1], st[i, 2], st[i, 3])) >= 1
        if outside_frac > 0.04 or rect < 0.8 or is_skin or cuts_text:
            out[comp & (hull > 0)] = 255
    if out.any():
        # hellere Teile des Gegenstands (Kappen, Kanten, Schatten) mitnehmen: alles Nicht-Papier direkt daneben
        zone = cv2.dilate(out, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k * 10 + 1, k * 10 + 1)))
        greyish = ((v < 0.85 * level) & (zone > 0)).astype(np.uint8) * 255
        greyish = cv2.morphologyEx(greyish, cv2.MORPH_CLOSE, np.ones((k * 2, k * 2), np.uint8))
        n2, lab2, st2, _ = cv2.connectedComponentsWithStats(greyish)
        touch = np.unique(lab2[(out > 0) & (greyish > 0)])
        big = [t for t in touch if t > 0 and st2[t, cv2.CC_STAT_AREA] > 0.0005 * H * W]
        if big:
            out[np.isin(lab2, big)] = 255
        out[hull == 0] = 0
        out = cv2.dilate(out, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k * 4 + 1, k * 4 + 1)))
    return out


def fill_objects(img: np.ndarray, mask: np.ndarray, paper_value: int = 245) -> np.ndarray:
    """Objektbereiche mit Papier füllen, Rand weich überblenden."""
    if mask is None or not mask.any():
        return img
    m = (mask > 0).astype(np.float32)
    m = cv2.GaussianBlur(m, (0, 0), 3)[..., None]
    paper = np.full_like(img, paper_value)
    return (img.astype(np.float32) * (1 - m) + paper.astype(np.float32) * m).astype(np.uint8)


def mat_grid_period(small: np.ndarray, paper: np.ndarray) -> float | None:
    """Rasterabstand einer Schneidematte (px im Analysebild), gemessen neben dem Buch.

    Liefert den Maßstab (1 Rasterfeld = 1 cm bei üblichen Matten) → echte DPI, auch wenn die
    Scannerhöhe verstellt wurde. None, wenn kein regelmäßiges Raster sichtbar ist.
    """
    g = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.float32)
    H, W = g.shape
    bg = cv2.dilate(paper, np.ones((41, 41), np.uint8)) == 0
    periods = []
    for axis in (0, 1):
        prof_list = []
        if axis == 0:   # Spalten-Profil (senkrechte Linien) aus Zeilen ohne Buch
            rows = np.nonzero(bg.mean(axis=1) > 0.95)[0]
            if len(rows) > 30:
                prof_list.append(g[rows].mean(axis=0))
        else:
            cols = np.nonzero(bg.mean(axis=0) > 0.95)[0]
            if len(cols) > 30:
                prof_list.append(g[:, cols].mean(axis=1))
        for prof in prof_list:
            p = prof - cv2.GaussianBlur(prof.reshape(1, -1), (0, 0), 25).ravel()
            n = len(p)
            spec = np.abs(np.fft.rfft(p * np.hanning(n)))
            freqs = np.fft.rfftfreq(n)
            sel = (freqs > 1 / 200) & (freqs < 1 / 12)
            if not sel.any():
                continue
            j = np.argmax(spec * sel)
            if spec[j] > 6 * np.median(spec[sel]):
                periods.append(1.0 / freqs[j])
    if not periods:
        return None
    return float(np.median(periods))
