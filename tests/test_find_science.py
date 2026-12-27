"""The page search also finds words in tables and LaTeX of formulas (cache/science.json), with a temporary JBS_HOME."""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["JBS_HOME"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.app.server import Handler  # noqa: E402
from bookscan.core import sample  # noqa: E402


def main() -> int:
    p = sample.create("Fs")
    key = p.pages()[0].key
    (p.root / "cache").mkdir(exist_ok=True)
    (p.root / "cache" / "science.json").write_text(json.dumps({"version": 1, "blocks": [
        {"kind": "table", "page": key, "rows": [["Alpha", "Rubidium"], ["x", "y"]], "box": [100, 200, 600, 500], "size": [1000, 1000]},
        {"kind": "formula", "page": key, "latex": "\\sum_{k} Rubidium_k", "text": ""}]}), encoding="utf-8")
    got = Handler._find_in_science(p, "rubidium")
    bad = 0
    for name, ok in (("table and formula found, case ignored", got == {key: (1, 1)}), ("the table is marked on the page", Handler._science_boxes(p, key, "rubidium") == [[0.1, 0.2, 0.6, 0.5]]), ("no hit, no entry", Handler._find_in_science(p, "zzzz") == {})):
        print("OK  " if ok else "FAIL", name)
        bad += not ok
    print("Result:", "all ok" if not bad else f"{bad} failures")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
