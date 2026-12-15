"""Drawing of the live preview overlay (book outline, gutter, objects) in three styles the user can switch between:

  calm     thin light outline, soft tint inside the book, a fine glowing gutter line, amber tint on objects
  hud      corner brackets around the book, small readouts (share of the frame, rotation), crosshair on the gutter,
           brackets around objects
  minimal  one thin outline for the book, one line for the gutter, plain outlines for objects

Pure drawing: no text in a language (numbers only), so the picture needs no translation. All coordinates are relative."""
from __future__ import annotations

import cv2
import numpy as np

STYLES = ("calm", "hud", "minimal")
ACCENT = (242, 176, 143)         # BGR of the accent used in the interface (light ink blue)
AMBER = (79, 182, 232)           # objects: something on the book that is removed later
INK = (250, 245, 238)


class Smooth:
    """Eases the outline towards the latest measurement (the measurement comes about once a second)."""

    def __init__(self, rate: float = 0.3):
        self.rate, self.store = rate, {}

    def __call__(self, key: str, pts) -> np.ndarray:
        new = np.asarray(pts, np.float32)
        old = self.store.get(key)
        if old is None or old.shape != new.shape or np.abs(old - new).max() > 0.25:     # a different book: jump
            self.store[key] = new
        else:
            self.store[key] = old + (new - old) * self.rate
        return self.store[key]

    def forget(self, key: str):
        self.store.pop(key, None)


def _px(poly, size) -> np.ndarray:
    return (np.asarray(poly, np.float32) * np.array(size, np.float32)).astype(np.int32)


def _blend(v: np.ndarray, layer: np.ndarray, alpha: float) -> np.ndarray:
    return cv2.addWeighted(layer, alpha, v, 1.0 - alpha, 0)


def _brackets(v, x0, y0, x1, y1, colour, size, thick=2):
    a = max(10, int(min(x1 - x0, y1 - y0) * size))
    for (cx, cy, dx, dy) in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x1, y1, -1, -1), (x0, y1, 1, -1)):
        cv2.line(v, (cx, cy), (cx + dx * a, cy), colour, thick, cv2.LINE_AA)
        cv2.line(v, (cx, cy), (cx, cy + dy * a), colour, thick, cv2.LINE_AA)


def _text(v, text, org, colour=INK, scale=0.45):
    cv2.putText(v, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (20, 20, 20), 3, cv2.LINE_AA)
    cv2.putText(v, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, colour, 1, cv2.LINE_AA)


def draw(v: np.ndarray, data: dict, cfg: dict, smooth: Smooth) -> np.ndarray:
    """Draws the enabled layers of `data` on the preview picture `v` and returns it."""
    H, W = v.shape[:2]
    size = (W, H)
    style = cfg.get("style", "calm")
    if style not in STYLES:
        style = "calm"
    book = np.asarray(smooth("book", data["book"]) if cfg.get("book") and data.get("book") else [], np.float32)
    if not (cfg.get("book") and data.get("book")):
        smooth.forget("book")
    bpx = _px(book, size) if len(book) else None

    if bpx is not None:
        if style == "calm":
            layer = v.copy()
            cv2.fillPoly(layer, [bpx], ACCENT)
            v = _blend(v, layer, 0.10)
            cv2.polylines(v, [bpx], True, INK, 2, cv2.LINE_AA)
        elif style == "hud":
            x0, y0 = bpx.min(axis=0)
            x1, y1 = bpx.max(axis=0)
            cv2.polylines(v, [bpx], True, ACCENT, 1, cv2.LINE_AA)
            _brackets(v, int(x0) - 6, int(y0) - 6, int(x1) + 6, int(y1) + 6, INK, 0.12)
            (_, _), (rw, rh), ang = cv2.minAreaRect(bpx)
            ang = (ang + 45) % 90 - 45
            share = cv2.contourArea(bpx) / float(W * H) * 100
            _text(v, f"{share:.0f}%   {ang:+.1f} deg", (int(x0) + 4, max(16, int(y0) - 12)))
        else:
            cv2.polylines(v, [bpx], True, INK, 1, cv2.LINE_AA)

    if cfg.get("spine") and data.get("spine"):
        x0, y0, x1, y1 = data["spine"]
        a = np.array(smooth("spine", [[x0, y0], [x1, y1]]))
        p0, p1 = (int(a[0][0] * W), int(a[0][1] * H)), (int(a[1][0] * W), int(a[1][1] * H))
        if style == "calm":
            glow = v.copy()
            cv2.line(glow, p0, p1, ACCENT, 9, cv2.LINE_AA)
            v = _blend(v, glow, 0.22)
            cv2.line(v, p0, p1, ACCENT, 1, cv2.LINE_AA)
        elif style == "hud":
            cv2.line(v, p0, p1, ACCENT, 1, cv2.LINE_AA)
            mid = ((p0[0] + p1[0]) // 2, (p0[1] + p1[1]) // 2)
            cv2.circle(v, mid, 9, INK, 1, cv2.LINE_AA)
            cv2.line(v, (mid[0] - 16, mid[1]), (mid[0] + 16, mid[1]), INK, 1, cv2.LINE_AA)
            for p in (p0, p1):
                cv2.line(v, (p[0] - 8, p[1]), (p[0] + 8, p[1]), INK, 1, cv2.LINE_AA)
        else:
            cv2.line(v, p0, p1, INK, 1, cv2.LINE_AA)
    else:
        smooth.forget("spine")

    if cfg.get("objects") and data.get("objects"):
        polys = [_px(p, size) for p in data["objects"]]
        if style == "calm":
            layer = v.copy()
            for pts in polys:
                cv2.fillPoly(layer, [pts], AMBER)
            v = _blend(v, layer, 0.28)
        for pts in polys:
            if style == "hud":
                x, y, w, h = cv2.boundingRect(pts)
                _brackets(v, x - 4, y - 4, x + w + 4, y + h + 4, AMBER, 0.3)
                cv2.polylines(v, [pts], True, AMBER, 1, cv2.LINE_AA)
            else:
                cv2.polylines(v, [pts], True, AMBER, 2 if style == "calm" else 1, cv2.LINE_AA)
    return v
