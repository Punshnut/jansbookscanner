"""The edge of a strongly curved page: its flat height lies far inside the outline in the picture. It must not be taken for a failed fit (the page then ran on over
the mat's ruler); an edge that really lies elsewhere still is one."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.imaging import geometry as G  # noqa: E402

m = G.PageModel(part="L", cx=1152.0, cy=864.0, x_spine=1080.0, x_outer=60.0, yscale=864.0, coef=[0.19, 0.24, 0.26, 0.22, 0.22, 0.12, 0.0] + [0.0] * 7)
x0 = np.linspace(150, 1050, 40)
FLAT, SLACK = 301.0, 55.0
k = m.k(x0, FLAT)
seen = np.c_[m.cx + k * (x0 - m.cx), m.cy + k * (FLAT - m.cy)]          # where that edge runs in the picture
xs = np.linspace(100, 1000, 40)
edge = np.c_[xs, 1500 + 20 * np.sin(xs / 400)]
sleeve = edge.copy()
sleeve[:7, 1] += np.linspace(160, 20, 7)                                # the outer corner lies on a light sleeve: the outline runs on down the arm
cut = G._until_it_breaks(sleeve, 60.0)
dive = edge.copy()
dive[-5:, 1] -= np.linspace(15, 120, 5)                                 # at the fold a page dives
bad = 0
for name, ok in (("the edge stands high above its flat height in the picture", FLAT - np.median(seen[:, 1]) > 2 * SLACK),
                 ("a curved edge that fits is kept", G._edge_fits(m, seen, FLAT, 0.0, SLACK)),
                 ("an edge fitted far inside the page is not", not G._edge_fits(m, seen, FLAT + 150, 0.0, SLACK)),
                 ("an edge ends where it runs on down a sleeve", len(cut) < 36 and cut[0, 0] > sleeve[5, 0] and np.abs(cut[:, 1] - 1500).max() < 45),
                 ("a gently curved edge stays whole", len(G._until_it_breaks(edge, 60.0)) == 40),
                 ("a page that dives into the fold stays whole", len(G._until_it_breaks(dive, 60.0)) == 40)):
    print("OK  " if ok else "FAIL", name)
    bad += not ok
sys.exit(1 if bad else 0)
