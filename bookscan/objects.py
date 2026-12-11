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


def print_regions(gn: np.ndarray, hull: np.ndarray, border: np.ndarray, k: int, book_angle: float) -> np.ndarray:
    """Gedruckte Abbildungen/Fotos: dichte, nicht-schwarze Tonflächen (Text ist dünn → geringe Dichte), rechteckig,
    am Buch ausgerichtet, nicht am Buchrand und nicht tiefschwarz (aufgelegte Gegenstände)."""
    H, W = gn.shape
    win = k * 7
    dens = cv2.blur((gn < 0.75).astype(np.float32), (win, win))
    cand = (dens > 0.33).astype(np.uint8) * 255
    cand[hull == 0] = 0
    cand = cv2.morphologyEx(cand, cv2.MORPH_CLOSE, np.ones((win, win), np.uint8))
    cand = cv2.morphologyEx(cand, cv2.MORPH_OPEN, np.ones((win, win), np.uint8))
    out = np.zeros((H, W), np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(cand)
    for i in range(1, n):
        a = st[i, cv2.CC_STAT_AREA]
        if a < 0.002 * H * W or a > 0.3 * H * W:
            continue
        comp = lab == i
        if (cv2.dilate(comp.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0)[border].any():
            continue
        ys, xs = np.nonzero(comp)
        (_, _), (w, h), ang = cv2.minAreaRect(np.stack([xs, ys], 1).astype(np.float32))
        fill = a / max(1.0, w * h)
        dev = abs(((ang - book_angle) + 45) % 90 - 45)
        vals = gn[comp]
        mostly_black = (vals < 0.25).mean() > 0.5
        if fill > 0.75 and dev < 6 and not mostly_black:
            out[comp] = 255
    return cv2.dilate(out, np.ones((k * 3, k * 3), np.uint8))


def detect_objects(small: np.ndarray, paper: np.ndarray) -> np.ndarray:
    """small: BGR-Analysebild, paper: Papiermaske (255 = Papier). Gibt Objektmaske (255) zurück."""
    H, W = paper.shape
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    v = hsv[..., 2].astype(np.float32)
    level = float(np.percentile(v[paper > 0], 90)) if (paper > 0).any() else 200.0
    # lokale Papierhelligkeit (Lampenkegel/Randabfall): Hülle der hellen Werte, größer als jeder Gegenstand
    f = 8
    vs = cv2.resize(v, (W // f, H // f), interpolation=cv2.INTER_AREA)
    ps = cv2.resize(paper, (W // f, H // f), interpolation=cv2.INTER_NEAREST)
    vs = np.where(ps > 0, vs, 0).astype(np.float32)
    env = cv2.dilate(vs, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (W // f // 6 * 2 + 1,) * 2))
    env = cv2.GaussianBlur(env, (0, 0), W // f // 12)
    env = np.maximum(env, 0.3 * level)
    lmap = cv2.resize(env, (W, H), interpolation=cv2.INTER_LINEAR)
    dark = v < 0.45 * lmap
    h, sat = hsv[..., 0], hsv[..., 1]
    skin = (((h < 20) | (h > 170)) & (sat > max(45.0, float(np.percentile(sat[paper > 0], 70)) + 28 if (paper > 0).any() else 45.0))
            & (sat < 190) & (v > 0.35 * lmap) & (v < 1.1 * lmap))
    psat = float(np.percentile(sat[paper > 0], 75)) + 8 if (paper > 0).any() else 40.0
    colored = (sat > max(70.0, psat + 45)) & (v > 0.15 * level)   # Holz, farbige Klammern (deutlich bunter als Papier)
    # glatte, hellere Nicht-Papier-Flächen (Lineal, helles Holz) – nur mit scharfen Kanten (Schatten sind weich)
    gn = v / np.maximum(lmap, 1.0)
    mu = cv2.blur(gn, (9, 9))
    sd = np.sqrt(np.maximum(cv2.blur(gn * gn, (9, 9)) - mu * mu, 0))
    light_obj = (gn < 0.88) & (gn > 0.3) & (sd < 0.03)
    # Haut großzügiger nachwachsen lassen (Nagel, Schattenseite): gleicher Farbton, geringere Sättigung genügt
    skin_soft = (((h < 22) | (h > 168)) & (sat > max(35.0, psat + 12)) & (v > 0.3 * lmap) & (v < 0.98 * lmap))
    sk_core = cv2.dilate(skin.astype(np.uint8), np.ones((5, 5), np.uint8))
    nsk, labsk, _, _ = cv2.connectedComponentsWithStats((skin_soft.astype(np.uint8) | sk_core))
    core_ids = np.unique(labsk[skin & (sk_core > 0)])
    skin_grown = np.isin(labsk, core_ids[core_ids > 0]) & skin_soft
    skin = skin | skin_grown
    skin = cv2.morphologyEx(skin.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8)) > 0
    k = max(3, W // 400)
    cand = ((dark | skin | colored).astype(np.uint8) * 255)
    k = max(3, W // 400)
    cand = cv2.morphologyEx(cand, cv2.MORPH_OPEN, np.ones((k, k), np.uint8))
    cand = cv2.morphologyEx(cand, cv2.MORPH_CLOSE, np.ones((k * 3, k * 3), np.uint8))

    # Buchumriss = konvexe Hülle des Papiers
    cnts, _ = cv2.findContours(paper, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        return np.zeros_like(paper)
    hull = np.zeros_like(paper)
    big = [c for c in cnts if cv2.contourArea(c) > 0.012 * H * W] or [max(cnts, key=cv2.contourArea)]
    cv2.fillPoly(hull, [cv2.convexHull(np.vstack(big))], 255)

    # nur auf dem Buch suchen (sonst verschmilzt ein dunkler Gegenstand mit dunklem Tisch);
    # was den Buchumriss berührt, ragt über den Rand → Klammer, Lineal, Holz
    cand[hull == 0] = 0
    pf = cv2.morphologyEx(paper, cv2.MORPH_CLOSE, np.ones((25, 25), np.uint8))
    pcs, _ = cv2.findContours(pf, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    paper_filled = np.zeros_like(paper)
    cv2.drawContours(paper_filled, pcs, -1, 255, -1)
    lo = light_obj.astype(np.uint8) * 255
    lo[hull == 0] = 0
    lo = cv2.morphologyEx(lo, cv2.MORPH_OPEN, np.ones((k * 2, k * 2), np.uint8))
    border = (hull > 0) & (cv2.erode(hull, np.ones((k * 2 + 1, k * 2 + 1), np.uint8)) == 0)
    gx = cv2.Sobel(gn, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gn, cv2.CV_32F, 0, 1, ksize=3)
    gmag = np.sqrt(gx * gx + gy * gy)
    n3, lab3, st3, _ = cv2.connectedComponentsWithStats(lo)
    for j in range(1, n3):
        a3 = st3[j, cv2.CC_STAT_AREA]
        if a3 < 0.002 * H * W:
            continue
        c3 = lab3 == j
        ring = cv2.morphologyEx(c3.astype(np.uint8), cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)) > 0
        sharp = float(np.mean(gmag[ring])) if ring.any() else 0.0
        ys3, xs3 = np.nonzero(c3)
        (_, _), (w3, h3), _ = cv2.minAreaRect(np.stack([xs3, ys3], 1).astype(np.float32))
        straight = a3 / max(1.0, w3 * h3) > 0.8
        if sharp > 0.08 and straight and (border[c3].any() or max(w3, h3) / max(1.0, min(w3, h3)) > 4):
            cand[c3] = 255
    out = np.zeros_like(paper)
    hc, _ = cv2.findContours(hull, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    book_angle = cv2.minAreaRect(max(hc, key=cv2.contourArea))[2] if hc else 0.0
    prints = print_regions(gn, hull, border, k, book_angle)
    n, lab, st, _ = cv2.connectedComponentsWithStats(cand, connectivity=8)
    for i in range(1, n):
        area = st[i, cv2.CC_STAT_AREA]
        if area < 0.002 * H * W:
            continue
        comp = lab == i
        # von einer nicht-weißen, nicht-schwarzen Fläche umgeben (z. B. bunte Punkte in einem gedruckten Foto) → Druckbild
        ring = cv2.dilate(comp.astype(np.uint8), np.ones((k * 8 + 1, k * 8 + 1), np.uint8)) & (1 - comp.astype(np.uint8))
        if ring.any() and border[comp].sum() == 0 and not skin[comp].mean() > 0.3 and np.median(gn[comp]) > 0.4:
            rg = gn[ring > 0]
            if (rg < 0.86).mean() > 0.75 and (rg > 0.3).mean() > 0.9 and np.median(rg) > 0.4:
                continue
        if (paper_filled[comp] > 0).mean() < 0.04:
            continue                       # liegt außerhalb der Seite (Buchrand/Tisch) – wird als „außerhalb“ behandelt
        if prints[comp].mean() > 0.15 and border[comp].sum() == 0 and skin[comp].mean() < 0.5:
            continue                       # Teil einer gedruckten Abbildung
        outside_frac = 0.05 if border[comp].sum() > 0.02 * np.sqrt(area) * 4 else 0.0
        ys, xs = np.nonzero(comp)
        pts = np.stack([xs, ys], 1).astype(np.float32)
        (_, _), (rw, rh), _ = cv2.minAreaRect(pts)
        rect = area / max(1.0, rw * rh)
        elong = max(rw, rh) / max(1.0, min(rw, rh))
        is_skin = skin[comp].mean() > 0.5
        very_dark = float(np.median(v[comp] / lmap[comp])) < 0.3
        crosses_edge = outside_frac > 0.04            # Klammer/Lineal/Holz ragt über den Buchrand
        hull_w = float(np.ptp(np.nonzero(hull)[1])) if hull.any() else W
        bar = elong > 4 and max(rw, rh) > 0.25 * hull_w   # Lineal/Holzleiste über die Seite
        # dünne Schatten (Falz, Schnittkanten) ignorieren, sofern sie nicht über den Rand ragen
        if min(rw, rh) < 0.012 * W and not crosses_edge:
            continue
        # dünne Streifen entlang des Buchrands (Seitenkante, Buchschnitt) sind keine Gegenstände – außer Haut
        if min(rw, rh) < 0.022 * W and crosses_edge and not is_skin and (paper_filled[comp] > 0).mean() < 0.5:
            continue
        cuts_text = False
        solid_black = False
        if not (crosses_edge or is_skin or bar):
            # Gegenstand vs. gedrucktes Foto: Fotos haben Struktur (Raster, Motiv), ein Gegenstand ist großflächig
            # glatt und tiefschwarz; oder er liegt quer über Textzeilen (Schrift links UND rechts abgeschnitten).
            rel = gn[comp]
            sm_ = sd[comp]
            solid_black = float(np.mean((rel < 0.2) & (sm_ < 0.03))) > 0.5
            # Gedruckte Bilder sind parallel zu Satzspiegel/Buchkante ausgerichtet; aufgelegte Gegenstände meist nicht.
            (_, _), (rw2, rh2), ang2 = cv2.minAreaRect(pts)
            dev = abs(((ang2 - book_angle) + 45) % 90 - 45)
            solid_black = solid_black and rect > 0.6 and area > 0.004 * H * W
            if not solid_black:
                gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
                cuts_text = _text_touches(gray, comp, (st[i, 0], st[i, 1], st[i, 2], st[i, 3])) >= 1
        # Bunte Flecken mitten auf der Seite, die den Rand nicht berühren, sind Teil eines gedruckten Bildes
        if colored[comp].mean() > 0.5 and np.median(gn[comp]) > 0.45 and not (crosses_edge or is_skin or bar):
            continue
        if crosses_edge or is_skin or bar or cuts_text or solid_black:
            out[comp & (hull > 0)] = 255
    if out.any():
        # Hellere, glatte Teile des Gegenstands (Kappen, Kanten, transparente Lineale) mitnehmen –
        # aber keine Schrift: nur texturarme Pixel direkt angrenzend. Schatten auf Papier werden nicht
        # maskiert, sondern von der Beleuchtungskorrektur aufgehellt (kein Textverlust).
        g = v / np.maximum(lmap, 1.0)
        mu = cv2.blur(g, (7, 7))
        sd = np.sqrt(np.maximum(cv2.blur(g * g, (7, 7)) - mu * mu, 0))
        smooth_nonpaper = (g < 0.8) & (sd < 0.04)
        zone = cv2.dilate(out, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k * 6 + 1, k * 6 + 1)))
        grow = (smooth_nonpaper & (zone > 0)).astype(np.uint8) * 255
        n2, lab2, st2, _ = cv2.connectedComponentsWithStats(grow)
        touch = np.unique(lab2[(out > 0) & (grow > 0)])
        keep = [t for t in touch if t > 0]
        if keep:
            out[np.isin(lab2, keep)] = 255
        out = cv2.morphologyEx(out, cv2.MORPH_CLOSE, np.ones((k * 2, k * 2), np.uint8))
        # Löcher füllen (Aufdrucke/Glanz auf dem Gegenstand)
        inv = (out == 0).astype(np.uint8)
        nh, labh, sth, _ = cv2.connectedComponentsWithStats(inv)
        for hidx in range(1, nh):
            x_, y_, w_, h_, a_ = sth[hidx]
            touches_border = x_ == 0 or y_ == 0 or x_ + w_ >= W or y_ + h_ >= H
            if not touches_border and a_ < 0.004 * H * W:
                out[labh == hidx] = 255      # nur kleine Löcher (Aufdrucke, Glanz) füllen
        # Teile knapp außerhalb des Buchumrisses mitnehmen (Klammer über der Kante)
        full = (dark | colored).astype(np.uint8) * 255
        band = cv2.dilate(hull, np.ones((k * 8 + 1, k * 8 + 1), np.uint8))
        n4, lab4, _, _ = cv2.connectedComponentsWithStats(((full > 0) & (band > 0) & (hull == 0)).astype(np.uint8) | (out > 0).astype(np.uint8))
        hit = np.unique(lab4[out > 0])
        hit = hit[hit > 0]
        if len(hit):
            out[np.isin(lab4, hit) & (band > 0)] = 255
        # Dünne Ringe/Streifen (Buchkante, Randschatten) sind keine Gegenstände: Teile, die beim Öffnen verschwinden,
        # nur behalten, wenn sie Haut oder weit über den Buchrand ragende Teile sind
        opened = cv2.morphologyEx(out, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k * 6 + 1, k * 6 + 1)))
        thin = (out > 0) & (opened == 0)
        nth, labth, stth, _ = cv2.connectedComponentsWithStats(thin.astype(np.uint8))
        for t in range(1, nth):
            cm = labth == t
            long_ = max(stth[t, cv2.CC_STAT_WIDTH], stth[t, cv2.CC_STAT_HEIGHT]) > 0.3 * W   # Ring/Randstreifen, kein Gegenstand
            if long_ and skin[cm].mean() < 0.3:
                out[cm] = 0
        out = cv2.dilate(out, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k + 1 | 1, k + 1 | 1)))
    return out


def border_junk(flat: np.ndarray) -> np.ndarray:
    """Dunkle, große Reste am Rand der flachen Seite (Tisch, Klammern, Buchblock-Kante außerhalb der Seite)."""
    g = cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY)
    H, W = g.shape
    paper = float(np.percentile(g, 85))
    hsv = cv2.cvtColor(flat, cv2.COLOR_BGR2HSV)
    sat, hue = hsv[..., 1], hsv[..., 0]
    red = (sat > 140) & ((hue < 10) | (hue > 170))          # rote/orange Klammern
    dark = ((g < 0.55 * paper) | red).astype(np.uint8) * 255
    dark = cv2.morphologyEx(dark, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(dark)
    out = np.zeros((H, W), np.uint8)
    for i in range(1, n):
        x, y, w, h, a = st[i]
        touches = x <= 2 or y <= 2 or x + w >= W - 2 or y + h >= H - 2
        if touches and a > 0.0004 * H * W and (w > 0.02 * W or h > 0.02 * H):
            # Text-Zeilen am Rand sind schmal und fragmentiert; hier nur große, zusammenhängende Flächen
            if a / max(1, w * h) > 0.25:
                out[lab == i] = 255
    return cv2.dilate(out, np.ones((9, 9), np.uint8))


def _fill_base(img: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """Glatte Papierfarbe in die Lücke fortsetzen (mehrstufig, normalisierte Faltung)."""
    f = img.astype(np.float32)
    v = valid.astype(np.float32)
    out = np.zeros_like(f)
    wsum_prev = None
    done = np.zeros(v.shape, bool)
    for sigma in (6, 20, 60, 160):
        num = cv2.GaussianBlur(f * v[..., None], (0, 0), sigma)
        den = cv2.GaussianBlur(v, (0, 0), sigma)[..., None]
        est = num / np.maximum(den, 1e-3)
        ok = (den[..., 0] > 0.12) & ~done
        out[ok] = est[ok]
        done |= ok
    out[~done] = np.median(f[valid > 0].reshape(-1, f.shape[-1]), axis=0) if (valid > 0).any() else 245
    return out


def _paper_texture(gray_hp: np.ndarray, valid: np.ndarray, shape: tuple[int, int], rng: np.random.Generator,
                   patch: int = 96) -> np.ndarray:
    """Papierstruktur nachbilden: Hochpass-Ausschnitte (Fasern, Körnung) echter Papierstellen, mit Überlappung
    und Hann-Fenster zu einer Fläche zusammengesetzt (kein sichtbares Muster, keine Wiederholungskanten)."""
    H, W = shape
    # geeignete Quellstellen: Papier ohne Text (kleine Hochpass-Werte), weit weg vom Loch
    ok = cv2.erode(valid.astype(np.uint8), np.ones((patch, patch), np.uint8)) > 0
    ys, xs = np.nonzero(ok)
    if len(ys) < 50:
        sd = float(np.std(gray_hp[valid > 0])) if (valid > 0).any() else 1.5
        return rng.normal(0, sd, (H, W)).astype(np.float32)
    # Kandidaten mit typischer (nicht zu hoher) Streuung: Text/Kanten ausschließen
    idx = rng.choice(len(ys), size=min(400, len(ys)), replace=False)
    cands = []
    for k in idx:
        y, x = ys[k], xs[k]
        pt = gray_hp[y - patch // 2: y + patch // 2, x - patch // 2: x + patch // 2]
        if pt.shape != (patch, patch):
            continue
        cands.append((float(pt.std()), pt))
    if not cands:
        return np.zeros((H, W), np.float32)
    sds = np.array([c[0] for c in cands])
    lim = np.percentile(sds, 60)
    pool = [c[1] for c in cands if c[0] <= lim]
    win = np.outer(np.hanning(patch), np.hanning(patch)).astype(np.float32) + 1e-3
    acc = np.zeros((H, W), np.float32)
    wsum = np.zeros((H, W), np.float32)
    step = patch // 2
    for y0 in range(-step, H, step):
        for x0 in range(-step, W, step):
            pt = pool[rng.integers(len(pool))]
            if rng.random() < 0.5:
                pt = pt[:, ::-1]
            if rng.random() < 0.5:
                pt = pt[::-1]
            ya, yb = max(0, y0), min(H, y0 + patch)
            xa, xb = max(0, x0), min(W, x0 + patch)
            if yb <= ya or xb <= xa:
                continue
            acc[ya:yb, xa:xb] += (pt * win)[ya - y0:yb - y0, xa - x0:xb - x0]
            wsum[ya:yb, xa:xb] += win[ya - y0:yb - y0, xa - x0:xb - x0]
    tex = acc / np.maximum(wsum, 1e-3)
    # Varianz wiederherstellen (Überblendung glättet): auf Quell-Streuung normieren
    src_sd = float(np.mean([p.std() for p in pool]))
    cur = float(tex.std())
    return tex * (src_sd / cur) if cur > 1e-3 else tex


def fill_objects(img: np.ndarray, mask: np.ndarray, paper_value: int = 245, texture: bool = True) -> np.ndarray:
    """Gegenstände entfernen: Rand säubern (dunkle Kanten/Striche), Papierfarbe glatt fortsetzen, Papierstruktur
    nachbilden, weich überblenden."""
    if mask is None or not mask.any():
        return img
    H, W = mask.shape[:2]
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    r = max(3, int(W * 0.003))
    m = (mask > 0).astype(np.uint8)
    # 1) Mask-Rand verfeinern: angrenzende dunkle, glatte Reste (Gegenstandskante, schwarze Striche) mitnehmen
    band = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * int(W * 0.012) + 1,) * 2)) & (1 - m)
    paper_lvl = float(np.percentile(g[(m == 0)], 80)) if (m == 0).any() else paper_value
    mu = cv2.blur(g, (7, 7))
    sd = np.sqrt(np.maximum(cv2.blur(g * g, (7, 7)) - mu * mu, 0))
    resid = ((g < 0.86 * paper_lvl) & (band > 0)).astype(np.uint8)
    # Schrift ist fein und texturreich; Gegenstandsreste sind flächig → erst öffnen
    resid = cv2.morphologyEx(resid, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(resid | m, connectivity=8)
    hit = np.unique(lab[m > 0])
    hit = hit[hit > 0]
    grow = np.isin(lab, hit) & (band > 0)
    # dünne Striche direkt am Rand: Schließen
    m2 = (m | grow.astype(np.uint8))
    m2 = cv2.morphologyEx(m2, cv2.MORPH_CLOSE, np.ones((2 * r + 1, 2 * r + 1), np.uint8))
    m2 = cv2.dilate(m2, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)))
    # 2) Schatten im weiteren Umfeld auf Papierhelligkeit heben (glatt, ohne Schrift)
    ring_r = max(8, int(W * 0.03))
    ring = cv2.dilate(m2, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * ring_r + 1,) * 2)) & (1 - m2)
    shadow = (ring > 0) & (sd < 6) & (g < paper_lvl - 8)
    out = img.astype(np.float32)
    if shadow.any():
        gain = np.clip(paper_lvl / np.maximum(cv2.GaussianBlur(np.where(shadow, g, paper_lvl), (0, 0), 6), 1), 1, 3)
        near = cv2.GaussianBlur((ring > 0).astype(np.float32), (0, 0), 4)
        out = np.clip(out * (1 + (gain - 1) * near)[..., None], 0, 255)
    # 3) Füllung: glatte Umgebungsfarbe + nachgebildete Struktur
    valid = ((m2 == 0) & (cv2.dilate(m2, np.ones((9, 9), np.uint8)) == 0)).astype(np.uint8)
    # Text und dunkle Stellen sind keine Papierquelle
    near_dark = cv2.dilate((g < 0.8 * paper_lvl).astype(np.uint8), np.ones((9, 9), np.uint8))
    valid &= ((g > 0.72 * paper_lvl) & (near_dark == 0)).astype(np.uint8)
    base = _fill_base(out, valid)
    fill = base
    if texture:
        rng = np.random.default_rng(7)
        hp = g - cv2.GaussianBlur(g, (0, 0), 2.0)
        tex = _paper_texture(hp, valid, (H, W), rng)
        fill = base + tex[..., None]
    # 4) weicher Übergang (Distanz zum Rand, Smoothstep)
    dist = cv2.distanceTransform(m2, cv2.DIST_L2, 3)
    feather = max(3.0, W * 0.004)
    t = np.clip(dist / feather, 0, 1)
    mf = (t * t * (3 - 2 * t))
    mf = np.maximum(mf, cv2.GaussianBlur(m2.astype(np.float32), (0, 0), 1.5) * (dist > 0))
    mf = mf[..., None]
    res = out * (1 - mf) + np.clip(fill, 0, 255) * mf
    res = np.clip(res, 0, 255).astype(np.uint8)
    # Poisson-Angleich: Helligkeit/Farbe der Füllung gleitend an die Umgebung anpassen (kein Glow, keine Kanten)
    try:
        pad = 24
        P = cv2.copyMakeBorder(res, pad, pad, pad, pad, cv2.BORDER_REPLICATE)
        Pm = cv2.copyMakeBorder((m2 * 255).astype(np.uint8), pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
        nn, labm, stm, _ = cv2.connectedComponentsWithStats(Pm)
        for i in range(1, nn):
            x, y, w, h, a = stm[i]
            if a < 200:
                continue
            x0, y0, x1, y1 = max(1, x - 6), max(1, y - 6), min(P.shape[1] - 1, x + w + 6), min(P.shape[0] - 1, y + h + 6)
            msk = ((labm[y0:y1, x0:x1] == i) * 255).astype(np.uint8)
            src = np.clip(base_fill_pad(fill, pad, P.shape), 0, 255).astype(np.uint8)[y0:y1, x0:x1]
            if msk.shape[0] < 8 or msk.shape[1] < 8:
                continue
            cen = ((x0 + x1) // 2, (y0 + y1) // 2)
            cloned = cv2.seamlessClone(src, P[:y1, :x1] if False else P, msk_full(msk, P.shape, x0, y0), cen_full(x0, y0, x1, y1), cv2.NORMAL_CLONE)
            P = cloned
        res = P[pad:-pad, pad:-pad]
    except Exception:
        pass
    return res


def base_fill_pad(fill: np.ndarray, pad: int, shape) -> np.ndarray:
    return cv2.copyMakeBorder(np.clip(fill, 0, 255).astype(np.uint8), pad, pad, pad, pad, cv2.BORDER_REPLICATE)


def msk_full(msk, shape, x0, y0):
    full = np.zeros(shape[:2], np.uint8)
    full[y0:y0 + msk.shape[0], x0:x0 + msk.shape[1]] = msk
    return full


def cen_full(x0, y0, x1, y1):
    return ((x0 + x1) // 2, (y0 + y1) // 2)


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
            if spec[j] > 15 * np.median(spec[sel]):
                periods.append(1.0 / freqs[j])
    if not periods:
        return None
    return float(np.median(periods))
