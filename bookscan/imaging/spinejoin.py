"""One spine from every shot of it: the upper end from one picture, the lower end from another, as they come.

Lies beside spine.py, which straightens single shots, so that better joining does not straighten the pages of any book again."""
from __future__ import annotations

import cv2
import numpy as np

from .spine import _join, _place, _veil, ends_visible, flatten_spine, spine_quad

WIDTH = 200              # two strips are compared at this width
LONGER = 1.03            # a shot that adds less than this to the length adds none


def _strip(img: np.ndarray, width: int) -> np.ndarray:
    return cv2.resize(img, (width, max(1, round(img.shape[0] * width / img.shape[1]))), interpolation=cv2.INTER_AREA)


def fits(a: np.ndarray, b: np.ndarray) -> bool:
    """Whether two straightened spines show the same one, also where each shows another part of it."""
    a, b = (_strip(x if x.ndim == 3 else cv2.cvtColor(x, cv2.COLOR_GRAY2BGR), WIDTH) for x in (a, b))
    return min(len(a), len(b)) > 2 * WIDTH and _place(a, b) is not None and _place(b, a) is not None


def stitch(images: list[np.ndarray]) -> np.ndarray:
    """All shots of one spine as one upright strip. The clearest leads; then always the shot that helps most: one that shows more of the length,
    or one that clears a reflection. A light label at the end that is new does not count as a reflection."""
    found = [(q, img) for img in images if (q := spine_quad(img)) is not None]
    if not found:
        return images[0]
    flat = [(flatten_spine(img, q), ends_visible(img, q)) for q, img in found]
    width = int(np.median([s.shape[1] for s, _ in flat]))
    strips = [(cv2.resize(s, (width, round(s.shape[0] * width / s.shape[1])), interpolation=cv2.INTER_CUBIC), e) for s, e in flat]
    out, first = strips.pop(int(np.argmin([_veil(s) for s, _ in strips])))
    while strips:
        blown, options = _veil(out), []
        for i, (strip, ends) in enumerate(strips):
            place = _place(out, strip)
            picture = _join(out, strip, width, first[0] and not ends[0]) if place else None
            if picture is None:
                continue
            at = max(0, -place[1])
            left, more = _veil(picture[at:at + len(out)]), len(picture) / len(out)
            if left < 0.9 * blown or more > LONGER and left <= blown + 0.01:
                options.append((left - 0.5 * (more - 1), i, picture))
        if not options:
            break
        _, i, out = min(options, key=lambda o: o[0])
        strips.pop(i)
    return out
