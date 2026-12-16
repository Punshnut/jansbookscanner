"""Reflections and book covers (synthetic pictures; real glossy pages are still to be tried).
Run: python -m tests.test_gloss
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import cv2
import numpy as np

os.environ.setdefault("JBS_HOME", tempfile.mkdtemp(prefix="jbs-gloss-"))

from bookscan.imaging import gloss as G                    # noqa: E402
from bookscan.core.config import DEFAULTS               # noqa: E402
from bookscan.imaging.pipeline import process_capture      # noqa: E402
from bookscan.core.project import Project               # noqa: E402

BAD: list[str] = []


def check(name: str, ok: bool):
    print(("OK   " if ok else "FAIL ") + name)
    if not ok:
        BAD.append(name)


def picture() -> np.ndarray:
    """Synthetic textured page on a dark mat, without reflections."""
    rng = np.random.default_rng(1)
    img = np.full((1200, 1600, 3), 25, np.uint8)
    img[150:1050, 250:1350] = (150, 190, 200)
    for _ in range(500):                             # texture for the alignment
        x, y = int(rng.integers(280, 1300)), int(rng.integers(180, 1000))
        cv2.putText(img, chr(65 + int(rng.integers(26))), (x, y), 0, 1.0, [int(v) for v in rng.integers(0, 160, 3)], 2)
    return img


def soft_spot(img: np.ndarray, centre: tuple[int, int]) -> np.ndarray:
    """A lamp reflection: blown-out core with a soft bright fringe."""
    m = np.zeros(img.shape[:2], np.float32)
    cv2.circle(m, centre, 80, 1.0, -1)
    w = np.minimum(1.0, cv2.GaussianBlur(m, (0, 0), 14) * 1.25)[..., None]
    return (img * (1 - w) + 255 * w).astype(np.uint8)


def main() -> int:
    """Check reflection removal and cover detection on synthetic pictures."""
    clean = picture()
    shiny = clean.copy()
    shiny = soft_spot(shiny, (600, 500))
    moved = cv2.warpAffine(clean, np.float32([[1, 0, 25], [0, 1, -18]]), (1600, 1200))
    moved = soft_spot(moved, (900, 500))
    check("glare seen on the shiny page", max(G.glare_share(shiny).values()) > G.GLARE_SHARE)
    check("no glare on the matte page", max(G.glare_share(clean).values()) < G.GLARE_SHARE)
    label = clean.copy()
    cv2.rectangle(label, (700, 300), (1000, 420), (255, 255, 255), -1)
    check("a white label is not a reflection", max(G.glare_share(label).values()) < G.GLARE_SHARE)
    merged, share = G.merge_glare(shiny, moved)
    spot = np.s_[470:530, 570:630]
    err = float(np.abs(merged[spot].astype(int) - clean[spot].astype(int)).mean())
    check(f"reflection replaced from the second shot (share {share:.2f}, error {err:.1f})", share > 0.9 and err < 20)
    cover = G.flatten_cover(clean)
    check(f"cover straightened and cut out ({cover.shape[1]}x{cover.shape[0]})", abs(cover.shape[1] - 1100) < 60 and abs(cover.shape[0] - 900) < 60)

    p = Project.create("Gloss", Path(os.environ["JBS_HOME"]), layout="double")
    jpg = cv2.imencode(".jpg", clean)[1].tobytes()
    cid, _ = p.add_capture(jpg, None, "manual", "single")
    p.set_page_mode(1, "cover")
    pages = p.pages()
    out = Path(p.root) / "cache" / "processed"
    out.mkdir(parents=True, exist_ok=True)
    res = process_capture(str(p.root / pages[0].file), str(out), [pages[0].key], "single", dict(DEFAULTS), None, None,
                          {pages[0].key: pages[0].overrides})
    check("cover processed as one page", len(res) == 1 and res[0]["ok"] and res[0]["measure"]["mode"] == "fullbleed")
    (p.root / pages[0].file).with_name(Path(pages[0].file).stem + "_glare.jpg").write_bytes(jpg)
    check("second shot is not registered as a capture", p.check_consistency() == [] and len(p.pages()) == 1)
    print("Result:", "all ok" if not BAD else f"{len(BAD)} failures")
    return 1 if BAD else 0


if __name__ == "__main__":
    raise SystemExit(main())
