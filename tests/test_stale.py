"""A finished export counts as up to date until something of the book changes: a setting that came with a later version, or the details of the book
filled in while the export was running, do not make its files out of date."""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["JBS_HOME"] = tempfile.mkdtemp()

from bookscan.core.project import Project  # noqa: E402
from bookscan.core.utils import stable_hash  # noqa: E402
from bookscan.output import handwork, stale  # noqa: E402

ok = True
# the output settings the first version noted. A setting that is new in stale.OUTPUT belongs in stale.NEW (with its usual value), never in here
FIRST = ("out_dpi", "bw_dpi", "jpeg_out", "denoise", "sharpen", "bw_method", "keep_paper_tone", "keep_original", "paper_clean", "crop_to", "own_page_sizes",
         "paper_texture", "ocr", "ocr_langs", "notes_in_pdf", "reading_direction", "pdfa", "volume_pages")


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, "" if cond else info)


p = Project.create("Stale", Path(os.environ["JBS_HOME"]), layout="single")
(p.root / "pdf").mkdir(exist_ok=True)
(p.root / "pdf" / "Stale_color.pdf").write_bytes(b"%PDF-1.4")
state = p.root / "cache" / stale.FILE
kinds = lambda: [c["kind"] for c in stale.changes(p)]  # noqa: E731


def noted(keys):
    stale.record(p)
    d = json.loads(state.read_text())
    d["groups"]["pdf"]["settings"] = stable_hash({k: p.setting(k) for k in keys})
    state.write_text(json.dumps(d))


check("every later setting is named with its usual value", set(stale.OUTPUT) - set(FIRST) == set(stale.NEW), set(stale.OUTPUT) ^ set(FIRST))
noted(FIRST)
check("exported before the setting existed: up to date", kinds() == [], kinds())
noted(stale.OUTPUT)
check("noted with the new setting at its usual value: up to date", kinds() == [], kinds())
p.set_setting("unaltered", True)
check("the new setting switched on: behind", kinds() == ["settings"], kinds())
p.set_setting("unaltered", False)
stood = stale.standing(p)
p.set_meta("year", "2020")
stale.record(p, stood=stale.with_meta(p, stood))
check("details filled in before the files were written are in them", kinds() == [], kinds())
p.set_meta("year", "2021")
check("details changed later: behind", kinds() == ["meta"], kinds())
check("runs of pages are written short", handwork.spans([3, 7, 8, 9, 12]) == "3, 7-9, 12", handwork.spans([3, 7, 8, 9, 12]))
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
