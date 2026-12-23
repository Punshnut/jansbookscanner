"""Findings for QR addresses that the last hand-made link check found dead; nothing is asked from the network."""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["JBS_HOME"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.core import sample  # noqa: E402
from bookscan.output import verify  # noqa: E402


def main() -> int:
    p = sample.create("Dl")
    keys = [x.key for x in p.pages()]
    (p.root / "cache").mkdir(exist_ok=True)
    (p.root / "cache" / "qr.json").write_text(json.dumps([{"page": 2, "key": keys[1], "text": "https://a.example/x"}, {"page": 3, "key": keys[2], "text": "https://b.example/y"},
                                                          {"page": 4, "key": keys[3], "text": "https://c.example/z"}, {"page": 4, "key": keys[3], "text": "WIFI:T:WPA;"}]))
    none = verify.dead_links(p.root, keys)
    (p.root / "cache" / "qr_check.json").write_text(json.dumps({"https://a.example/x": {"status": "404"}, "https://b.example/y": {"status": "200"},
                                                                "https://c.example/z": {"status": "refused"}}))
    got = verify.dead_links(p.root, keys)
    desc = verify.describe("qr_dead", got[0][1]) if got else None
    checks = [("without a check nothing is said", none == []), ("only the dead address", [g[0] for g in got] == [2] and got[0][1]["status"] == "404"),
              ("the text names it", bool(desc) and "a.example" in desc[0])]
    bad = 0
    for name, ok in checks:
        print("OK  " if ok else "FAIL", name)
        bad += not ok
    print("Result:", "all ok" if not bad else f"{bad} failures")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
