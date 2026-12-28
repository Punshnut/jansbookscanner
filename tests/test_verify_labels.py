"""The settled page numbers for a check without an export: read from cache/labels_raw.json."""
import json
import tempfile
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bookscan.output import verify as V  # noqa: E402


class Fake:
    def __init__(self, root):
        self.root = root


def main():
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        (root / "cache").mkdir()
        p = Fake(root)
        assert V.settled_labels(p, None) is None                      # no export yet
        rows = [{"pos": 2, "label": "5", "conf_out": 0.9}, {"pos": 4, "label": None, "conf_out": 0.0}]
        (root / "cache" / "labels_raw.json").write_text(json.dumps(rows))
        got = V.settled_labels(p, None)
        assert got == [(None, 0.0), ("5", 0.9), (None, 0.0), (None, 0.0)], got
        given = [("1", 1.0)]
        assert V.settled_labels(p, given) is given                    # an export hands over its own
    lay = {"canvas": [1000, 1500], "place": {"a": {"scale": 1.0, "dx": 100, "dy": 100}, "b": {"scale": 1.0, "dx": 300, "dy": 100}}}
    fits = {"measure": {"text_box": [0, 0, 700, 900], "ptype": "text"}}
    assert V._print_outside(fits, lay, "a") is None                                # 100..800 of 1000
    wide = V._print_outside(fits, lay, "b")                                        # 300..1000 is just inside; widen it
    assert wide is None
    fits["measure"]["text_box"] = [0, 0, 800, 900]
    got = V._print_outside(fits, lay, "b")                                         # 300..1100: 10 % beyond the edge
    assert got and abs(got["pct"] - 10.0) < 0.1, got
    fits["measure"]["mode"] = "fullbleed"
    assert V._print_outside(fits, lay, "b") is None                                # a plate has its own place
    print("ok")


if __name__ == "__main__":
    main()
