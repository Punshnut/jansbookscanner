"""A table printed sideways on an upright page: the second pass turns the page, adds those lines with their angle, and the
text layer writes them rotated. Needs tesseract (skipped without)."""
import shutil
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.text import ocr as O  # noqa: E402

UP = ["Befehlsvorrat des Mikrocontrollers", "Tabelle der Definitionen und Beispiele"]
SIDE = ["Inkrementiere Akkumulator", "Dekrementiere Register", "Verknuepfe Akkumulator logisch", "Addiere direktes Byte",
        "Vertausche Akkumulator mit Register", "Lade direktes Byte in Register", "Springe relativ wenn Null"] * 2


def page() -> np.ndarray:
    img = np.full((2000, 1500, 3), 255, np.uint8)
    for i, t in enumerate(UP):
        cv2.putText(img, t, (120, 140 + 80 * i), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (0, 0, 0), 3, cv2.LINE_AA)
    block = np.full((1100, 1200, 3), 255, np.uint8)
    for i, t in enumerate(SIDE):
        cv2.putText(block, t, (20, 70 + 75 * i), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (0, 0, 0), 3, cv2.LINE_AA)
    side = cv2.rotate(block, cv2.ROTATE_90_COUNTERCLOCKWISE)             # reads upwards
    img[400:400 + side.shape[0], 150:150 + side.shape[1]] = side[:1600, :1200]
    return img


def main() -> int:
    if not shutil.which("tesseract"):
        print("SKIP  tesseract not installed")
        return 0
    tmp = Path(tempfile.mkdtemp())
    src = tmp / "p.png"
    cv2.imwrite(str(src), page())
    O._tess(src, tmp / "plain", "eng", 300)
    before = len(O._good_words(O.parse_hocr(tmp / "plain.hocr")))
    base = tmp / "p"
    O._tess(src, base, "eng", 300)
    changed = O._sideways_pass(src, base, "eng", 300)
    h = O.parse_hocr(base.with_suffix(".hocr"))
    after = len(O._good_words(h))
    text = " ".join(w[0] for w in h.words).lower()
    pdf = tmp / "t.pdf"
    O.text_layer_pdf(h, pdf, 300)
    raw = pdf.read_bytes()
    from pikepdf import Pdf
    with Pdf.open(pdf) as doc:
        content = doc.pages[0].Contents.read_bytes().decode("latin-1")
    checks = [("the turned pass changed the reading", changed), (f"more good words ({before} -> {after})", after > before + 5),
              ("sideways words kept their angle", 90 in h.angles and 0 in h.angles), ("the upright heading is still there", "befehlsvorrat" in text),
              ("a sideways word is read", "akkumulator" in text), ("the text layer writes rotated text", " 0 1 -1 0 " in content and raw[:4] == b"%PDF")]
    bad = 0
    for name, ok in checks:
        print("OK  " if ok else "FAIL", name)
        bad += not ok
    print("Result:", "all ok" if not bad else f"{bad} failures")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
