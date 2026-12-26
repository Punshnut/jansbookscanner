"""Self-check of written files: a sound PDF passes, a wrong page count, an empty file and a broken EPUB are found."""
import sys, tempfile, zipfile
from pathlib import Path
import pikepdf
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.output import selfcheck as SC

ok = True
def check(name, cond):
    global ok
    print(("OK   " if cond else "FAIL ") + name)
    ok = ok and cond

with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    pdf = pikepdf.new()
    for _ in range(3):
        pdf.add_blank_page(page_size=(100, 100))
    pdf.docinfo["/Producer"] = "jansbookscanner"
    with pdf.open_metadata() as m:
        m["pdf:Producer"] = "jansbookscanner"
    pdf.save(d / "a.pdf")
    r = SC.check({"color": d / "a.pdf"}, 3, ocr=False)
    check("a sound PDF has no problems", r["problems"] == [] and r["checked"] == 1)
    r = SC.check({"color": d / "a.pdf"}, 4, ocr=False)
    check("a wrong page count is found", any("expected 4" in p["text"] for p in r["problems"]))
    r = SC.check({"color": d / "a.pdf"}, 3, ocr=True)
    check("a missing text layer is found", any("text layer" in p["text"] for p in r["problems"]))
    (d / "e.md").write_text("")
    check("an empty file is found", SC.check({"fulltext": d / "e.md"}, 3)["problems"][0]["text"] == "the file is empty")
    with zipfile.ZipFile(d / "b.epub", "w") as z:
        z.writestr("other.txt", "x")
    check("a broken EPUB is found", len(SC.check({"epub": d / "b.epub"}, 3)["problems"]) >= 3)
    (d / "c.pdf").write_bytes(b"not a pdf")
    check("a PDF that does not open is found", "does not open" in SC.check({"color": d / "c.pdf"}, 3)["problems"][0]["text"])
    import os, stat
    fake = d / "bin"; fake.mkdir()
    (fake / "epubcheck").write_text("#!/bin/sh\necho 'ERROR(RSC-005): File x.xhtml: bad'\necho 'Messages: 0 fatal / 1 error / 0 warnings / 0 infos'\nexit 1\n")
    (fake / "epubcheck").chmod((fake / "epubcheck").stat().st_mode | stat.S_IEXEC)
    good = d / "g.epub"
    with zipfile.ZipFile(good, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", "<c/>")
        z.writestr("content.opf", "<package><dc:title>T</dc:title><meta property='schema:producer'>x</meta></package>")
        z.writestr("a.xhtml", "<html/>")
    check("a sound EPUB passes", [p for p in SC.check({"epub": good}, 3)["problems"] if "epubcheck" not in p["text"]] == [])
    old_path = os.environ["PATH"]; os.environ["PATH"] = f"{fake}:{old_path}"
    try:
        r = SC.check({"epub": good}, 3)
        check("epubcheck errors are problems when the validator is installed", any("epubcheck: 1 error" in p["text"] for p in r["problems"]))
        check("the result says which validators exist", r["validators"]["epubcheck"] is True)
    finally:
        os.environ["PATH"] = old_path
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
