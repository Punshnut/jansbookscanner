"""The direct reading of Tesseract's text files gives exactly what the general HTML reader gives. With a folder as argument every .hocr file below it is compared."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.text import ocr as O  # noqa: E402

HEAD = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN"
    "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en" lang="en">
 <head>
  <title></title>
  <meta http-equiv="Content-Type" content="text/html;charset=utf-8"/>
  <meta name='ocr-system' content='tesseract 5.5.6' />
 </head>
 <body>
"""
BODY = """  <div class='ocr_page' id='page_1' title='image "/x/It&#39;s &amp; &lt;b&gt;.png"; bbox 0 0 3049 4265; ppageno 0'>
   <div class='ocr_carea' id='block_1_1' title="bbox 1729 154 2545 212">
    <p class='ocr_par' id='par_1_1' lang='deu' title="bbox 1729 154 2545 212">
     <span class='ocr_line' id='line_1_1' title="bbox 1729 154 2545 212; textangle 90; x_size 55">
      <span class='ocrx_word' id='word_1_1' title='bbox 1729 160 1812 199; x_wconf 85'>&lt;a&gt;&amp;&#39;s</span>
      <span class='ocrx_word' id='word_1_2' title='bbox 1866 150 2220 216; x_wconf 7' lang='eng'><strong><em>So</em>cial</strong></span>
      <span class='ocrx_word' id='word_1_3' title='bbox 1 2 3 4; x_wconf 95'> </span>
      <span class='ocrx_word' id='word_1_4' title='bbox 5 6 7 8'>x&nbsp;</span>
     </span>
     <span class='ocr_header' id='line_1_2' title="bbox 1 1 9 9"><span class='ocrx_word' title='bbox 1 1 9 9; x_wconf 50'>ß &quot;q&quot;</span></span>
    </p>
   </div>
   <div class='ocr_separator' id='block_1_2' title="bbox 288 207 2560 261"></div>
  </div>
 </body>
</html>
"""


def general(text):
    p = O._Hocr()
    p.feed(text)
    return p


def alike(a, b):
    return all(getattr(a, k) == getattr(b, k) for k in ("words", "angles", "page", "lines", "pars"))


bad = 0
with tempfile.TemporaryDirectory() as tmp:
    f = Path(tmp) / "a.hocr"
    for name, text in (("a page with marks, bold and turned lines", HEAD + BODY), ("cut off in the middle", (HEAD + BODY)[:1700]), ("nothing in it", ""),
                       ("another program", (HEAD + BODY).replace("tesseract", "other")), ("with a comment", HEAD + "<!-- <span> -->" + BODY)):
        f.write_text(text, encoding="utf-8")
        ok = alike(O.parse_hocr(f), general(text))
        bad += not ok
        print("OK  " if ok else "FAIL", name)
    ok = [w[0] for w in O.parse_hocr(f).words] == ["<a>&'s", "Social", "x", 'ß "q"']
    bad += not ok
    print("OK  " if ok else "FAIL", "the words are read as they are meant")
for root in sys.argv[1:]:
    files = [f for f in Path(root).rglob("*.hocr")]
    wrong = [f.name for f in files if not alike(O.parse_hocr(f), general(f.read_text(errors="ignore")))]
    bad += len(wrong)
    print("OK  " if not wrong else "FAIL", f"{len(files)} files of {Path(root).name}", wrong[:5])
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
