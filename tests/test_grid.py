"""The lines of all pages onto one baseline grid, in steps of less than half a line."""
import sys
from types import SimpleNamespace as NS

from bookscan.imaging import layout as L

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


pitch = 50.0
pages, feats, place = [], {}, {}
offsets = [0, 7, -9, 12, 3, -4, 10, -11, 5, 0, 8, -6]                        # px by which each page stands off its neighbours
for i, off in enumerate(offsets):
    key = f"s{i + 1:06d}_R"
    pages.append(NS(key=key))
    feats[key] = {"measure": {"ptype": "text", "mode": "normal", "pitch": pitch, "phase": 20.0}}
    place[key] = {"scale": 1.0, "dx": 0.0, "dy": 100.0 + off}
before = [place[p.key]["dy"] for p in pages]
moved = L.baseline_grid(pages, feats, place)
after = [place[p.key]["dy"] % pitch for p in pages]
check("pages were moved", moved >= 8, moved)
spread = max(after) - min(after)
check("their lines now stand on one grid", spread < 2.0 or spread > pitch - 2.0, after)
check("by less than half a line", all(abs(place[p.key]["dy"] - b) < pitch / 2 for p, b in zip(pages, before)))
feats2 = {k: {"measure": {**v["measure"], "pitch": pitch * (1.2 if i % 2 else 1.0)}} for i, (k, v) in enumerate(feats.items())}
place2 = {k: {"scale": 1.0, "dx": 0.0, "dy": 100.0 + i} for i, k in enumerate(feats)}
check("pages of another size are left to their own grid", L.baseline_grid(pages, feats2, place2) < len(pages))
check("too few pages: nothing", L.baseline_grid(pages[:3], feats, {k: dict(place[k]) for k in list(place)[:3]}) == 0)
sys.exit(0 if ok else 1)
