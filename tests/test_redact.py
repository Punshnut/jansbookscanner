"""Blacking out: the hidden word is in no file of the export, neither as picture nor as text."""
import os
import sys
import tempfile
import zipfile
from pathlib import Path

os.environ["JBS_HOME"] = tempfile.mkdtemp()

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import pikepdf  # noqa: E402

from bookscan.core.project import Project  # noqa: E402
from bookscan.output import notes as NT  # noqa: E402
from bookscan.output.export import export  # noqa: E402

ok = True
SECRET = "ZEBRAFISH"


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("OK  " if cond else "FAIL", name, info)


def page():
    img = np.full((2000, 2600, 3), 40, np.uint8)                       # dark table
    cv2.rectangle(img, (600, 150), (2000, 1850), (232, 236, 238), -1)  # one sheet
    lines = ["The morning was quiet and the", "harbour lay still under fog.", "Nobody spoke for a long time,",
             "then somebody said " + SECRET, "and the boats went out again.", "It was an ordinary day after all,",
             "with ordinary weather and work.", "In the evening they came home."]
    for i, line in enumerate(lines):
        cv2.putText(img, line, (720, 450 + 130 * i), cv2.FONT_HERSHEY_COMPLEX, 2.1, (25, 25, 25), 4, cv2.LINE_AA)
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tobytes()


def text_of(f: Path) -> str:
    """Everything readable in an output file: plain text, the members of archives, the streams of PDFs."""
    if f.suffix == ".pdf":
        out = []
        with pikepdf.open(f) as pdf:
            for obj in pdf.objects:
                if isinstance(obj, pikepdf.Stream):
                    try:
                        out.append(obj.read_bytes().decode("latin1"))
                    except pikepdf.PdfError:
                        pass
        return "\n".join(out)
    if f.suffix in (".zip", ".epub", ".cbz"):
        with zipfile.ZipFile(f) as z:
            return "\n".join(z.read(n).decode("latin1") for n in z.namelist())
    return f.read_bytes().decode("latin1")


def found(root: Path) -> list[str]:
    hits = []
    for f in sorted((root / "pdf").rglob("*")):
        if f.is_file():
            t = text_of(f)
            # in a PDF text layer the letters may be written one by one or as codes: compare what a reader extracts
            if SECRET.lower() in t.lower() or SECRET.encode("utf-16-be").hex() in t.lower():
                hits.append(f.name)
    return hits


def extracted(pdf: Path) -> str:
    import subprocess
    out = Path(tempfile.mkdtemp()) / "t.txt"
    subprocess.run(["gs", "-q", "-dNOPAUSE", "-dBATCH", "-sDEVICE=txtwrite", f"-sOutputFile={out}", str(pdf)], check=True)
    return out.read_text(errors="replace")


def main():
    p = Project.create("Secret", Path(os.environ["JBS_HOME"]), layout="single")
    p.add_capture(page(), None, "auto", "single", {})
    export(p, variants=("color", "gray", "bw"), flipbook=False)
    root = p.root
    pdf = next((root / "pdf").glob("*_color.pdf"))
    before = extracted(pdf)
    check("first the word is really there (otherwise the test proves nothing)", SECRET in before.upper().replace(" ", ""), before[:200])

    pg = p.pages()[0]
    flat = cv2.imread(str(root / "cache" / "processed" / f"{pg.key}_flat.jpg"), 0)
    h, w = flat.shape
    # where the fourth line stands on the dewarped page: the row with the word
    rows = np.nonzero((flat < 120).sum(axis=1) > 0.02 * w)[0]
    blocks = np.split(rows, np.nonzero(np.diff(rows) > 5)[0] + 1)
    line = blocks[3]
    p.update_page(pg.id, overrides={"redact": [[0.0, (line[0] - 15) / h, 1.0, (line[-1] + 15) / h]]})
    NT.add(p, pg.key, "look here", quote="somebody said " + SECRET)
    (root / "pdf" / "Secret_old_copy.txt").write_text("somebody said " + SECRET)
    export(p, variants=("color", "gray", "bw"), flipbook=False)

    out = cv2.imread(str(root / "cache" / "processed" / f"{pg.key}_flat.jpg"), 0)
    check("the pixels of the area are black", out[line[0]:line[-1], :].max() < 25, int(out[line[0]:line[-1], :].max()))
    for f in sorted((root / "pdf").glob("*.pdf")):
        t = extracted(f).upper().replace(" ", "")
        check(f"no hidden or visible text of it in {f.name}", SECRET not in t and "SOMEBODY" not in t)
        check(f"the rest of the text stays in {f.name}", "HARBOUR" in t, t[:80])
    check("no export file contains the word (old ones are gone too)", not found(root), found(root))
    with pikepdf.open(next((root / "pdf").glob("*_gray.pdf"))) as z:
        im = pikepdf.PdfImage(next(iter(z.pages[0].get_images().values()))).as_pil_image()
        a = np.array(im.convert("L"))
        check("and black pixels where the line was", (a < 25).mean() > 0.02, round(float((a < 25).mean()), 3))
    print("Result:", "all ok" if ok else "FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
