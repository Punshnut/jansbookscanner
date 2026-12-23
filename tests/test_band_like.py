"""A printed head band is no object: its page gets a note instead of a warning (the shape rule)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.output.verify import band_like  # noqa: E402


def main() -> int:
    W, H = 1761, 2588
    checks = [("the band of the real page", band_like([8, 0, 1650, 102], W, H)), ("a narrow thing at the edge is not a band", not band_like([0, 0, 300, 100], W, H)),
              ("a tall object is not a band", not band_like([8, 0, 1650, 700], W, H)), ("a bar in the middle is not a band", not band_like([8, 1200, 1650, 1300], W, H))]
    bad = 0
    for name, ok in checks:
        print("OK  " if ok else "FAIL", name)
        bad += not ok
    print("Result:", "all ok" if not bad else f"{bad} failures")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
