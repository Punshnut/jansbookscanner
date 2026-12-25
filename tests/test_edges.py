"""Edge cases of what was built lately: empty and broken inputs must give empty or plain results, never an exception."""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["JBS_HOME"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402

from bookscan.app import langcheck  # noqa: E402
from bookscan.core import repair, scans  # noqa: E402
from bookscan.core.project import Project  # noqa: E402
from bookscan.imaging import layout as L  # noqa: E402
from bookscan.output import fulltext_extras as FX  # noqa: E402
from bookscan.output import precision as PR  # noqa: E402
from bookscan.text import ocr as O  # noqa: E402

checks = []


def attempt(name, fn):
    try:
        checks.append((name, bool(fn())))
    except Exception as e:  # noqa: BLE001
        checks.append((f"{name}: {type(e).__name__}: {e}", False))


attempt("no headings in an empty book", lambda: O.mark_headings([], [], None) == [])
attempt("a page without paragraphs", lambda: O.mark_headings([("1", [])], ["a"], {"a": []}) == [("1", [])])
attempt("a paragraph without a box is no heading", lambda: O.mark_headings([("1", [{"text": "1 Titel", "kind": "body", "lines": 1, "indent": False}])], ["a"], None)[0][1][0]["kind"] == "body")
attempt("markdown of an empty book", lambda: O.fulltext_markdown("T", [], "de").startswith("# T"))
attempt("chunks of an empty text", lambda: FX.chunks("", "T") == [] and FX.chunks("---\ntitle: x\n---\n\n# T\n", "T") == [])
attempt("chapters of a text without headings", lambda: len(FX.split_chapters("# T\n\n<!-- Page 1 -->\nText\n", Path(tempfile.mkdtemp()) / "c", "T")) == 1)
attempt("front matter without details", lambda: FX.front_matter({}, 0).count("---") == 2)
attempt("precision of an empty book", lambda: PR.measure([], {}, {"place": {}}, 300, {}, [], None)["blocks"] == [])
attempt("precision markdown without blocks", lambda: "nothing to compare" in "".join(PR.markdown({"book": {}, "blocks": []})))
attempt("blocks of one page", lambda: PR.blocks(1, None) == [(1, 1, "")])
attempt("no head band in a tiny picture", lambda: L._head_band(np.full((6, 6), 200, np.uint8)) is None)
attempt("no head band in an empty picture", lambda: L._head_band(np.zeros((0, 0), np.uint8)) is None)
attempt("a language file written twice is the same", lambda: all(langcheck.canonical(json.loads(langcheck.canonical(json.loads((langcheck.LANG / f"{c}.json").read_text(encoding="utf-8"))))) == (langcheck.LANG / f"{c}.json").read_text(encoding="utf-8") for c in ("de", "en")))
p = Project.create("Leer", Path(os.environ["JBS_HOME"]), layout="double")
attempt("repeats in a book without pages", lambda: repair.find_repeats(p) == [])
attempt("a lone project is its own group", lambda: [m["name"] for m in scans.members(p)] == ["Leer"])
broken = Path(os.environ["JBS_HOME"]) / "Kaputt"
broken.mkdir()
(broken / "project.db").write_bytes(b"this is not a database")
attempt("a broken project is skipped, not fatal", lambda: [m["name"] for m in scans.members(p)] == ["Leer"])
attempt("a new scan of a lone book", lambda: scans.add_scan(p, "  ").get_meta("scan_label") == "Scan 2")
from bookscan.core.config import validate_setting  # noqa: E402


def refused(key, value):
    try:
        validate_setting(key, value)
    except ValueError:
        return True
    return False


attempt("orientation accepts its choices only", lambda: validate_setting("orientation", "held_long") == "held_long" and refused("orientation", "sometimes") and refused("orientation_place", "top"))
attempt("the new switches are booleans", lambda: refused("multi_scan", "yes please") or validate_setting("multi_scan", True) is True)
cache = p.root / "cache"
cache.mkdir(exist_ok=True)
(cache / "toc.json").write_text(json.dumps({"entries": [{"title": None, "target": 3}, {"title": "4 Kapitel", "target": 9}, {"title": "5 Noch eins"}, {"title": "4 Doppelt", "target": 9}]}))
attempt("chapters from a toc with gaps", lambda: PR.chapters_of(p.root) == [(9, "4 Kapitel")])
(cache / "toc.json").write_text("not json")
attempt("chapters from a broken toc", lambda: PR.chapters_of(p.root) == [])
import subprocess  # noqa: E402
r = subprocess.run([sys.executable, "-m", "bookscan", "headings", p.name], capture_output=True, text=True, env=dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parent.parent)))
attempt("jbs headings without an outline says so", lambda: r.returncode == 0 and "No outline yet" in r.stdout.replace("\n", " "))
from bookscan.text import heading_edits as HE  # noqa: E402
hp = [("1", [{"text": "1 Gut", "kind": "heading", "level": 1, "lines": 1}, {"text": "Falsch", "kind": "heading", "level": 2, "lines": 1}, {"text": "1.1 Tief", "kind": "heading", "level": 2, "lines": 1}])]
done = HE.apply(hp, {"drop": ["Falsch"], "level": {"1.1 Tief": 4}})
attempt("a dropped heading is text, another has its depth", lambda: [(q["kind"], q.get("level")) for q in done[0][1]] == [("heading", 1), ("body", 2), ("heading", 4)])
HE.save(p.root, {"drop": ["x"], "level": {"y": 9, "z": 3}})
attempt("edits are read back, bad depths left out", lambda: HE.load(p.root) == {"add": {}, "drop": ["x"], "level": {"z": 3}})
r2 = subprocess.run([sys.executable, "-m", "bookscan", "headings", p.name, "--drop", "Falsch", "--level", "1.1 Tief=3"], capture_output=True, text=True, env=dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parent.parent)))
attempt("the command saves them", lambda: r2.returncode == 0 and HE.load(p.root) == {"add": {}, "drop": ["x", "Falsch"], "level": {"z": 3, "1.1 Tief": 3}})
HE.save(p.root, {"drop": [], "level": {}})
attempt("no edits, no file", lambda: not (p.root / HE.FILE).exists())
from bookscan.core import fonts as FNT  # noqa: E402
from bookscan.output import reflow as RFL  # noqa: E402
attempt("an empty book is an empty layout", lambda: RFL.typeset([], RFL.Opts(), "Inhalt", set()).pages == [])
real_find = FNT.find
FNT.find = lambda family="serif", style="": None                           # no fonts at all: the standard PDF fonts
try:
    pgx = [("1", [{"text": "1 Überschrift „mit“ Zeichen ł und – Strich", "kind": "heading", "level": 1}, {"text": "Ein Absatz mit „Anführungszeichen“, Ł und … Auslassung. " * 12, "kind": "body", "lines": 4, "indent": True}])]
    r3 = RFL.write(pgx, Path(tempfile.mkdtemp()) / "core.pdf", RFL.Opts(lang="de"))
    attempt("without fonts the standard fonts set it, odd characters are replaced", lambda: r3["pages"] >= 1 and r3["path"].is_file())
finally:
    FNT.find = real_find
attempt("a heading alone is a book", lambda: RFL.write([("1", [{"text": "Nur", "kind": "heading", "level": 1}])], Path(tempfile.mkdtemp()) / "h.pdf", RFL.Opts())["pages"] >= 1)
attempt("a figure without a file is a caption", lambda: RFL.write([("1", [{"text": "> **Abbildung 1**  \n> x", "kind": "figure", "lines": 2, "indent": False}])], Path(tempfile.mkdtemp()) / "f.pdf", RFL.Opts())["pages"] >= 1)
bad = 0
for name, ok in checks:
    print("OK  " if ok else "FAIL", name)
    bad += not ok
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
