"""Making a camera picture small, fast.

OpenCV averages well (INTER_AREA) but slowly when the factor is not a whole number: 4608 -> 160 pixels takes 67 ms, which
the live scan did for every frame. Averaging first by a whole factor of 2 or 4 and only then to the wanted size gives
the same picture within a fraction of a grey level, about ten times as fast."""
from __future__ import annotations

import cv2
import numpy as np


def shrink(img: np.ndarray, width: int, height: int | None = None) -> np.ndarray:
    """`img` averaged down to width x height (height follows the shape of the picture when not given)."""
    h, w = img.shape[:2]
    height = height or int(h * width / w)
    k = 4 if w >= 6 * width else 2 if w >= 3 * width else 1
    if k > 1:
        img = cv2.resize(img[: h - h % k, : w - w % k], None, fx=1 / k, fy=1 / k, interpolation=cv2.INTER_AREA)
    return cv2.resize(img, (width, height), interpolation=cv2.INTER_AREA)
