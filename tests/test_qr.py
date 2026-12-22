"""The QR writer: what it writes, OpenCV's reader reads back (an address as the remote gives it)."""
import sys

import cv2
import numpy as np

from bookscan.core import qr

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


def reads(text):
    m = qr.matrix(text)
    n, sc = len(m), 8
    img = np.full(((n + 8) * sc, (n + 8) * sc), 255, np.uint8)
    for y, row in enumerate(m):
        for x, dark in enumerate(row):
            if dark:
                img[(y + 4) * sc:(y + 5) * sc, (x + 4) * sc:(x + 5) * sc] = 0
    return cv2.QRCodeDetector().detectAndDecode(img)[0]


for t in ("http://192.168.178.23:8766/", "http://10.0.0.5:8766/", "http://my-laptop.local:8766/", "http://" + "".join(chr(97 + i * 7 % 26) for i in range(100)) + "/"):
    check(f"reads back: {t[:34]}", reads(t) == t)
check("an svg", qr.svg("http://10.0.0.5:8766/").startswith("<svg") and "<path" in qr.svg("x"))
try:
    qr.matrix("x" * 400)
    check("too long is refused", False)
except ValueError:
    check("too long is refused", True)
sys.exit(0 if ok else 1)
