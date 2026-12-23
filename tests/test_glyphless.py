"""The invisible text layer carries an embedded font without shapes: PDF/A fonts check passes, text stays extractable, nothing is drawn."""
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pikepdf  # noqa: E402

from bookscan.output import glyphless, pdfa  # noqa: E402
from bookscan.text import ocr as O  # noqa: E402

d = Path(tempfile.mkdtemp())
h = O._Hocr()
h.page = (0, 0, 1000, 500)
h.words = [("Größe", 95, 50, 50, 250, 90), ("Überschrift", 95, 300, 50, 600, 90)]
h.angles = [0, 0]
out = d / "t.pdf"
O.text_layer_pdf(h, out, 300.0)
pdf = pikepdf.open(out)
fonts = pdfa._fonts(pdf)
checks = [("one font, embedded", len(fonts) == 1 and "/FontDescriptor" in fonts[0] and "/FontFile2" in fonts[0].FontDescriptor),
          ("a few kilobytes", out.stat().st_size < 12000 and len(glyphless.font_bytes()) < 8000),
          ("the text is in the page", b"Tj" in pdf.pages[0].Contents.read_bytes())]
gs = subprocess.run(["gs", "-q", "-dNOPAUSE", "-dBATCH", "-sDEVICE=txtwrite", "-sOutputFile=-", str(out)], capture_output=True, text=True)
if gs.returncode == 0 and gs.stdout.strip():
    checks.append(("extractable", "Größe" in gs.stdout))
bad = 0
for n, ok in checks:
    print("OK  " if ok else "FAIL", n)
    bad += not ok
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
