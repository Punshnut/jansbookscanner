"""IIIF manifest of the folder to hand on."""
import json
import shutil
import tempfile
from pathlib import Path

import cv2
import numpy as np

from bookscan.output import iiif

bad = 0


def check(n, ok, detail=""):
    global bad
    print(("OK  " if ok else "FAIL"), n, detail if not ok else "")
    bad += not ok


tmp = Path(tempfile.mkdtemp())
try:
    (tmp / "p").mkdir()
    for i in (1, 2):
        cv2.imwrite(str(tmp / "p" / f"{i:04d}.jpg"), np.full((200, 120, 3), 200, np.uint8))
    out = iiif.write(tmp, "https://example.org/b/x/", {"title": "Bauernkrieg", "author": "H. Meier", "rights": "https://creativecommons.org/publicdomain/mark/1.0/", "language": "de"}, [("12", 1.0), (None, 0.0)])
    m = json.loads(out.read_text())
    check("manifest id and type", m["id"] == "https://example.org/b/x/manifest.json" and m["type"] == "Manifest" and m["@context"].endswith("presentation/3/context.json"))
    check("one canvas per page with size and image address", len(m["items"]) == 2 and m["items"][0]["width"] == 120 and m["items"][0]["height"] == 200
          and m["items"][0]["items"][0]["items"][0]["body"]["id"] == "https://example.org/b/x/p/0001.jpg")
    check("printed number as canvas label, counting as fallback", m["items"][0]["label"] == {"none": ["12"]} and m["items"][1]["label"] == {"none": ["2"]})
    check("title, metadata and rights", m["label"] == {"de": ["Bauernkrieg"]} and m["metadata"][0]["value"] == {"none": ["H. Meier"]} and m["rights"].startswith("https://creativecommons"))
    check("a base address without a slash works", iiif.manifest("https://a.org/x", {}, [], [])["id"] == "https://a.org/x/manifest.json")
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(bool(bad))
