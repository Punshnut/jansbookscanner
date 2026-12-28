"""An export never leaves the text out by accident: a request that says nothing about it follows the book, and files made without text are named as out of date."""
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

TMP = tempfile.TemporaryDirectory()
os.environ["JBS_HOME"] = TMP.name
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import img2pdf  # noqa: E402
import cv2  # noqa: E402
import numpy as np  # noqa: E402
from bookscan.app import server as S  # noqa: E402
from bookscan.core.project import Project  # noqa: E402
from bookscan.output import stale  # noqa: E402

fails = 0


def check(name, ok, detail=""):
    global fails
    print("OK  " if ok else "FAIL", name, "" if ok else f"-> {detail}")
    fails += not ok


book = SimpleNamespace(setting=lambda k: True)
check("nothing said, or null: as the book is set", S.reads_text(book, {}) and S.reads_text(book, {"ocr": None}))
check("said no: no", not S.reads_text(book, {"ocr": False}))
S.JOBS._run = S.JOBS._estimate = lambda job: None
job = S.JOBS.create("X", "export", {k: None for k in S.JOB_PARAMS} | {"only": ["pdf"]})
check("a task holds only what was said", job["params"] == {"only": ["pdf"]}, job["params"])

p = Project.create("Text")
(p.root / "pdf").mkdir(exist_ok=True)
ok, png = cv2.imencode(".png", np.full((60, 40), 255, np.uint8))
(p.root / "pdf" / "Text_bw.pdf").write_bytes(img2pdf.convert([png.tobytes()] * 3))
kinds = lambda: {g: [c["kind"] for c in items] for g, items in stale.by_group(p).items()}      # noqa: E731
stale.record(p, read=False)
check("files written without the text are out of date", kinds() == {"pdf": ["ocr"], "text": ["ocr"]}, kinds())
stale.record(p, ("pdf",), read=True)
check("the PDFs were made again with it: only the text files are left", kinds() == {"pdf": [], "text": ["ocr"]}, kinds())
f = p.root / "cache" / stale.FILE
f.write_text(f.read_text().replace(', "read": true', "").replace(', "read": false', ""))
check("exported before this was noted: the finished PDF tells", kinds() == {"pdf": ["ocr"], "text": ["ocr"]}, kinds())
p.set_setting("ocr", False)
stale.record(p, read=False)
check("a book that is not to be read lacks nothing", kinds() == {"pdf": [], "text": []}, kinds())
p.db.close()
print("Result:", f"{fails} failures" if fails else "all ok")
sys.exit(1 if fails else 0)
