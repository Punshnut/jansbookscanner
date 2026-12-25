"""The settled page numbers for a check without an export: read from cache/labels_raw.json."""
import json
import tempfile
from pathlib import Path

from bookscan.output import verify as V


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
    print("ok")


if __name__ == "__main__":
    main()
