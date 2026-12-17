"""The look at the set-up when a scan starts, from plain figures."""
import sys
from pathlib import Path
from types import SimpleNamespace as R

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bookscan.capture import setup_check as S  # noqa: E402

bad = 0


def check(name, got, want):
    global bad
    keys = [x["key"] for x in got]
    bad += keys != want
    print("OK  " if keys == want else "FAIL", name, "" if keys == want else keys)


good = R(coverage=0.4, light="ok", sharpness=9000.0, brightness=200.0, touches=[])
before = {"sharpness": 10000.0, "brightness": 198.0}
check("all well", S.evaluate(good, {"L": 0.0}, before), ["fine"])
check("no book says only that", S.evaluate(R(**{**vars(good), "coverage": 0.01, "light": "on"}), {}, before), ["no_book"])
check("glare and too bright", S.evaluate(R(**{**vars(good), "light": "glare"}), {"R": 0.02}, {}), ["too_bright", "glare"])
check("softer than before", S.evaluate(R(**{**vars(good), "sharpness": 3000.0}), {}, before), ["softer"])
check("other light than before", S.evaluate(R(**{**vars(good), "brightness": 150.0}), {}, before), ["other_light"])
check("a new book has nothing to compare with", S.evaluate(R(**{**vars(good), "sharpness": 10.0}), {}, {}), ["fine"])
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
