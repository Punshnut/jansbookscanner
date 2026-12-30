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
    with zipfile.ZipFile(d / "b.epub", "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml", "<container/>")
        z.writestr("book.opf", "<package/>")
        z.writestr("good.xhtml", "<html><p><b>a</b></p></html>")
        z.writestr("bad.xhtml", "<html><p><b>a<i>b</b>c</i></p></html>")
    found = [x["text"] for x in SC._epub(d / "b.epub") if x["level"] == "bad"]
    check("a chapter that no reader can open is found", len(found) == 1 and "bad.xhtml" in found[0])
    from bookscan.output.library import nested
    check("runs that overlap are put one inside the other", nested("<b>x<i>y</b>z</i> <a href='#k'>w</a></i>") == "<b>x<i>y</i></b><i>z</i> <a href='#k'>w</a>")
    check("what is in order stays", nested("<b><i>x</i></b> a<br/>b") == "<b><i>x</i></b> a<br/>b")
    (d / "e.md").write_text("")
    check("an empty file is found", SC.check({"fulltext": d / "e.md"}, 3)["problems"][0]["text"] == "the file is empty")
    with zipfile.ZipFile(d / "b.epub", "w") as z:
        z.writestr("other.txt", "x")
    check("a broken EPUB is found", len(SC.check({"epub": d / "b.epub"}, 3)["problems"]) >= 3)
    (d / "c.pdf").write_bytes(b"not a pdf")
    check("a PDF that does not open is found", "does not open" in SC.check({"color": d / "c.pdf"}, 3)["problems"][0]["text"])
    # bookmarks: counted, a dead one is found, a PDF without them next to one with them is named
    pdf = pikepdf.open(d / "a.pdf")
    with pdf.open_outline() as ol:
        ol.root.append(pikepdf.OutlineItem("One", 0)); ol.root.append(pikepdf.OutlineItem("Two", 2))
    pdf.docinfo["/Producer"] = "jansbookscanner"
    pdf.save(d / "m.pdf")
    r = SC.check({"color": d / "m.pdf"}, 3, ocr=False)
    check("bookmarks are counted", r["bookmarks"] == {"m.pdf": 2} and r["problems"] == [])
    r = SC.check({"color": d / "m.pdf", "gray": d / "a.pdf"}, 3, ocr=False)
    check("a PDF without bookmarks beside one with them is named", any("no bookmarks" in p["text"] for p in r["problems"]))
    pdf = pikepdf.open(d / "m.pdf")
    with pdf.open_outline() as ol:
        ol.root[0].destination = None
        ol.root[0].action = pikepdf.Dictionary(S=pikepdf.Name("/GoTo"), D=pikepdf.Array([pikepdf.Dictionary(), pikepdf.Name("/Fit")]))
    pdf.docinfo["/Producer"] = "jansbookscanner"
    pdf.save(d / "n.pdf")
    check("a bookmark that leads nowhere is found", any("lead nowhere" in p["text"] for p in SC.check({"color": d / "n.pdf"}, 3, ocr=False)["problems"]))
    rep = d / "rep.md"; rep.write_text("# Report\n\n## Other\n\nx\n")
    r = SC.check({"color": d / "m.pdf"}, 3, ocr=False)
    SC.add_to_report({"report": rep}, r); SC.add_to_report({"report": rep}, r)
    t = rep.read_text()
    check("the check is added to the report once", t.count("## Check of the written files") == 1 and "Bookmarks: m.pdf 2" in t and "## Other" in t)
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
    refs = d / "b_reflow_refs.md"
    refs.write_text("| Was | Now | Kind | State |\n| --- | --- | --- | --- |\n| 47 | 52 | page | done (found) |\n| 99 | - | page | open (no such page) |\n", encoding="utf-8")
    r = SC.check({"reflow_refs": refs}, None)
    check("a page reference that was not found is a note, no problem", not r["problems"] and len(r["notes"]) == 1 and "1 page references" in r["notes"][0]["text"])
    refs.write_text("| Was | Now | Kind | State |\n| --- | --- | --- | --- |\n| 47 | 52 | page | done (found) |\n", encoding="utf-8")
    check("all followed: nothing to say", SC.check({"reflow_refs": refs}, None)["problems"] == [])
print("Result:", "all ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
