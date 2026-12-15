# Export

`jbs export <p>`: process what changed → check before PDF → OCR (Tesseract, `deu+eng`, second attempt for uncertain
pages) → page numbers → PDFs → full text → report.

| File in `pdf/` | Contents |
|---|---|
| `<p>_color.pdf`, `_gray.pdf`, `_bw.pdf` | searchable PDFs with identical metadata, bookmarks and page labels |
| `<p>_fulltext.md` / `.txt` | text in paragraphs, hyphenation resolved, joined across pages |
| `<p>.epub` | EPUB from the OCR text |
| `<p>_toc.md` | table of contents with book positions |
| `<p>_report.md` | quality report, findings, ISBN suggestion |

**Long books.** Finished work is kept between exports: dewarped pages, text, renders and the PDF blocks (`pdf_chunk`
pages each). A second export, or one after another scanning session, only builds what changed; an interrupted export
continues where it stopped. `jbs export <p> --pages 1-100` (or the field in the Export view) makes PDFs of a page range
only (`<p>_p1-100_color.pdf`, no full text, EPUB or report). The export checks the free disk space first. In the web
interface most of the work is already done while scanning, see [scanning](scanning.md).

**Page numbers** follow from the whole sequence: unnumbered pages count, hidden digits and misreads are repaired,
uncounted plates are recognised. `label` overrides.

**OCR corrections** fix typical confusions using the vocabulary of the book itself; the invisible text layer is built
from the corrected text.

## Table of contents
Contents pages (up to 16) are detected by right-aligned, rising page numbers; the number column is read again row by
row; entries get levels from indentation and numbering; targets come from page numbers, then from titles. All PDFs get
nested bookmarks and clickable entries. Entries whose page is not scanned stay without link. If a page was missed,
set its type to `toc`.

**Contents without page numbers:** a page with the heading (Inhalt, Contents ...) and short title lines but no number column
is recognised as well. Each title is searched on the pages after the previous entry (its first appearance is the chapter
opener, small OCR slips are tolerated); the link is marked as found by title. Limits: multi-column lists are not handled
separately; a title that never appears on a page stays without link.

## Chapters as separate PDFs

Once the book has a table of contents (export with OCR), Export > Chapters lists the chapters with their page numbers (position in the book and printed number). "Cut out" writes one chapter, "Cut out all chapters" writes all of them, as gray, color or b/w, into `pdf/chapters/` (`01_<title>_gray.pdf`). The pages are cut from the finished book PDF, so nothing is recomputed and the text layer stays. A chapter runs from its entry to the page before the next entry of the same level. On the command line: `jbs chapters PROJECT` lists, `--all` writes all, `--pages 40-62` cuts a page range, `--level 1` uses the sub-chapters.
