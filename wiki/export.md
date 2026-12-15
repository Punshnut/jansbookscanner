# Export

`jbs export <p>`: process what changed → check before PDF → OCR (Tesseract, `deu+eng`, second attempt for uncertain
pages) → page numbers → PDFs → full text → report.

| File in `pdf/` | Contents |
|---|---|
| `<p>_color.pdf`, `_gray.pdf`, `_bw.pdf` | searchable PDFs with identical metadata, bookmarks and page labels |
| `<p>_compact.pdf` | (on request: `--variants compact` or the profile `small`) the text of every plain text page as a sharp 1-bit mask (CCITT) over a small paper picture, about a tenth of the size of the grey PDF; pages with pictures keep their colour image |
| `<p>_fulltext.md` / `.txt` | text in paragraphs, hyphenation resolved, joined across pages |
| `<p>.epub` | EPUB from the OCR text |
| `<p>_vitrine/` | (on request: `--vitrine`, or the tick box in the Export view) a folder to hand on: open `index.html` in any browser, no server and no internet needed. Turn the pages (or two at a time), search the whole text with the hits marked on the page, copy a citation of the page. Pictures are reduced to screen size |
| `<p>.cbz` | (on request: `--variants cbz`, or the profile `comic`) the page pictures in book order and `ComicInfo.xml` (title, author, year, language, reading direction) for Kavita, Komga and reader apps |
| `<p>_proof.zip` | (on request: `--variants proof`) the correction package: `images/0001.jpg` next to `text/0001.txt` per page, and `book.txt` with the page separators; for Distributed Proofreaders, Wikisource, Transkribus |
| `<p>_hocr.zip` · `<p>_pages.txt` | hOCR of every page in book order (for Transkribus, Kraken, OCR4all, archives) · the text page by page after a `-----File: 0001.png-----` line (for proofreading projects such as Distributed Proofreaders) |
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

## Metadata for reference managers

Every PDF carries title, author, year, publisher, language, keywords and the **ISBN as `urn:isbn:` identifier** in its XMP data, so that Zotero and similar programs find the book from the file. The metadata field **rights** (for example "public domain", "private copy", a licence) goes into the PDF as well (`dc:rights`). Fill it before you share a copy: the programs only record what you tell them, they do not know the legal status of a book.

## Handing a book on

The folder `<p>_vitrine/` works from a stick, a share or a web space. Before you give it to anyone: **only pass on what you are allowed to.** A private copy is not a licence to share. Fill the metadata field `rights` (`./jbs meta <p> --rights "public domain"`); the folder shows it at the bottom of every page, and says "not stated" if it is empty.

## Sending the book to where you keep your books

`./jbs targets add <name> --kind folder|paperless|calibre ...` records a place; `./jbs send <project> <name>` or `./jbs export <p> --send <name>` delivers the exported book there. Nothing is sent unless you run one of them.

| Kind | What it does | Needs |
|---|---|---|
| `folder` | copies the PDF (the best one: colour, else grey, compact, black and white), and with `--what pdf,epub,text,bib,hocr_zip,pages_txt` more, under the title of the book | `--path DIR`; also fits the intake folder of Paperless-ngx, Kavita and Komga and a Zotero storage folder |
| `paperless` | uploads the PDF to the web interface of Paperless-ngx (`/api/documents/post_document/`) with the title of the book | `--url`, `--token`; optional `--tags 3,5` (tag ids) |
| `calibre` | adds the EPUB or PDF with title, author and ISBN through `calibredb` | `--library DIR`, and Calibre's `calibredb` on the path |

The targets are listed in `~/Scans/targets.json`. It can hold an access token, so it is readable for you only; do not share that file.

The setting `reading_direction` (`rtl` for manga, Arabic or Hebrew books) is written into the CBZ (`Manga: YesAndRightToLeft`) and turns the page order of the folder to hand on around.

## IIIF manifest

For viewers of libraries and archives (Mirador, Universal Viewer): `./jbs export <p> --iiif-base https://example.org/books/<p>/` also writes `manifest.json` (IIIF Presentation 3.0) into the folder to hand on, with one canvas per page, the printed page numbers as labels, and title, author, year, publisher, ISBN, language and rights. IIIF needs absolute addresses, so give the web address where you will publish the folder. Put the `rights` field to a rights-statement address (for example `https://creativecommons.org/publicdomain/mark/1.0/`) to have it recorded as the manifest's `rights`.

## Provenance seal

`./jbs provenance <p>` (or `export --seal`) writes `<p>_provenance.json`: the checksum of every raw picture and of every file the export wrote, the program version, the date and the settings (no title, author or ISBN). `./jbs verify-copy <p>` checks later that the PDFs still belong to these pictures and that nothing changed. With `--sign <gpg key>` the seal is signed with your key (needs GnuPG); `verify-copy` then checks the signature as well. The raw pictures are never changed by the program, which is what makes the seal meaningful.

## Your own commands after an export

`./jbs export <p> --then "<command>"` runs a command of yours when the export is done, for example to copy the PDF somewhere or to start another program. It receives `JBS_PROJECT`, `JBS_PROJECT_DIR`, `JBS_PDF` (the best PDF) and `JBS_OUTPUTS` (JSON: kind to file). Executable files named `after_export*` in `~/Scans/hooks/` run after every export in the same way. Nothing runs unless you ask or put a file there; the commands run with your own rights, so only use ones you wrote or trust.

