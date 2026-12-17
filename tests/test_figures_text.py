"""A picture in a book: numbered, named where it stands, its clear words framed, the running text going on around it."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import xml.dom.minidom
import zipfile
from pathlib import Path

os.environ["JBS_HOME"] = tempfile.mkdtemp()

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import pikepdf  # noqa: E402

from bookscan.core.project import Project  # noqa: E402
from bookscan.output.export import export  # noqa: E402
from bookscan.text import figures_text as F  # noqa: E402


def page():
    img = np.full((2000, 2600, 3), 40, np.uint8)
    cv2.rectangle(img, (600, 100), (2000, 1900), (232, 236, 238), -1)

    def line(text, y, x=720, scale=1.8, colour=(25, 25, 25)):
        cv2.putText(img, text, (x, y), cv2.FONT_HERSHEY_COMPLEX, scale, colour, 4, cv2.LINE_AA)

    for i, text in enumerate(("Before the picture the story began", "with a long and quiet morning.", "The harbour was still asleep,",
                              "and then the old keeper said that")):
        line(text, 250 + 100 * i)
    img[700:1300, 800:1800] = 120                                    # a printed picture: toned ground, shapes, a label
    cv2.circle(img, (1150, 850), 110, (70, 70, 70), -1)
    cv2.line(img, (850, 1250), (1750, 760), (60, 60, 60), 14)
    cv2.rectangle(img, (1000, 900), (1600, 1060), (245, 245, 245), -1)
    line("LIGHTHOUSE", 1010, x=1060, scale=2.4)
    line("Fig. 1: The tower at night", 1380, scale=1.4)
    for i, text in enumerate(("the light would guide them home", "whatever weather came at last.", "Nobody doubted him after that.",
                              "It was an ordinary evening again.")):
        line(text, 1500 + 100 * i)
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tobytes()


def main():
    ok = True

    def check(name, cond, info=""):
        nonlocal ok
        ok &= bool(cond)
        print("OK  " if cond else "FAIL", name, info)

    p = Project.create("Plate", Path(os.environ["JBS_HOME"]), layout="single")
    p.set_meta("language", "en")
    p.add_capture(page(), None, "auto", "single", {})
    export(p, variants=("gray", "alto", "protocol", "timelapse"), flipbook=False)
    md = (p.root / "pdf" / "Plate_fulltext.md").read_text()
    check("the picture has its number in the text", "> **Figure 1**" in md, md)
    check("its caption is named there", "Figure 1** - Fig. 1: The tower at night" in md)
    check("the word inside it is framed, not in the running text", "Text in the figure:" in md and "LIGHTHOUSE" in md.split("Text in the figure:")[1].split("\n")[0]
          and md.count("LIGHTHOUSE") == 1, md)
    check("the sentence goes on around the picture", "keeper said that the light would guide" in md, md)
    listed = (p.root / "pdf" / "Plate_figures.md").read_text()
    check("same number in the list of pictures", listed.count("- 1, page") == 1 and (p.root / "pdf" / "Plate_figures" / "figure001.jpg").is_file(), listed)
    fig = F.Figure(0, "k", (0, 0, 10, 10), (0, 0, 1, 1), "", part="Back", words="Blurb")
    check("a cover is named, not numbered", F.block(fig, "en") == "> **Back cover**  \n> Text on it: Blurb" and F.title_of(fig, "de") == "Umschlag hinten")
    with pikepdf.open(next((p.root / "pdf").glob("*_gray.pdf"))) as z:
        check("language and title for screen readers", str(z.Root.Lang) == "en" and bool(z.Root.ViewerPreferences.DisplayDocTitle))
        kids = z.Root.StructTreeRoot.K[0].K
        check("tagged: a paragraph per page and the picture as a figure with a description", bool(z.Root.MarkInfo.Marked)
              and [str(k.S) for k in kids] == ["/P", "/Figure"] and str(kids[1].Alt).startswith("Figure 1. Fig. 1"), [str(k.S) for k in kids])
        check("the page picture is marked as decoration", b"/Artifact BMC" in z.pages[0].obj.Contents.read_bytes())
    with zipfile.ZipFile(p.root / "pdf" / "Plate_alto.zip") as z:
        page_xml = xml.dom.minidom.parseString(z.read("alto/00001.xml"))
        xml.dom.minidom.parseString(z.read("mets.xml"))
    check("ALTO with words and a METS list", any(e.getAttribute("CONTENT") == "harbour" for e in page_xml.getElementsByTagName("String")))
    record = json.loads((p.root / "pdf" / "Plate_protocol.json").read_text())
    check("the record names the raw picture and its checksum", len(record["pages"]) == 1 and len(record["pages"][0]["raw_sha256"]) == 64)
    check("the time-lapse is written where ffmpeg is there", not shutil.which("ffmpeg") or (p.root / "pdf" / "Plate_timelapse.mp4").stat().st_size > 1000)
    out = Path(tempfile.mkdtemp()) / "t.txt"
    subprocess.run(["gs", "-q", "-dNOPAUSE", "-dBATCH", "-sDEVICE=txtwrite", f"-sOutputFile={out}", str(next((p.root / "pdf").glob("*_gray.pdf")))], check=True)
    pdf_text = out.read_text(errors="replace")
    check("the PDF text layer names it and keeps its words", "Figure" in pdf_text and "LIGHTHOUSE" in pdf_text, pdf_text)
    print("Result:", "all ok" if ok else "FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
