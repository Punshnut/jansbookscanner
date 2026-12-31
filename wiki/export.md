# Export

`jbs export <p>`: process what changed → check before PDF → OCR (Tesseract, `deu+eng`, second attempt for uncertain
pages) → page numbers → PDFs → full text → report.

## Renewing only part of it

If you like, this happens by itself: with the setting *Renew the finished files by themselves* (`auto_renew_files`, off at first) jbs renews what is out of date once nothing was edited for five minutes, never while you scan.

The files fall into two groups: the **PDFs** (with what is made from the page pictures) and the **text files** (full text, contents, EPUB, tables, lists, extras). Each group notes how the book stood when it was last written, so the web interface can say what is behind and offer *Renew the PDFs only* or *Renew full text, contents and EPUB only*; on the command line `jbs export <p> --only pdf|text|stale`. The finished PDF blocks are kept between exports; the job says how many it made again. The report also names the files that were left as they were. Several books one after another: the *Queue* tab or `jbs export-all`.

| File in `pdf/` | Contents |
|---|---|
| `<p>_color.pdf`, `_gray.pdf`, `_bw.pdf` | searchable PDFs with identical metadata, bookmarks and page labels |
| `<p>_compact.pdf` | (on request: `--variants compact` or the profile `small`) the text of every plain text page as a sharp 1-bit mask (CCITT) over a small paper picture, about a tenth of the size of the grey PDF; pages with pictures keep their colour image |
| `<p>_fulltext.md` / `.txt` | (beta) text in paragraphs, hyphenation resolved, joined across pages; in the Markdown (and the EPUB) footnotes whose number stands in the text become `[^id]` with a definition (Pandoc, Obsidian), italic and bold words are written as `*italic*` and `**bold**`, read from the shape of the print (leaning letters, thicker strokes than the rest of the page; setting `fulltext_emphasis`) |
| `<p>_chunks.jsonl` | the text in chunks for search, notes and language models: one JSON line per paragraph with book, chapter, section, printed page, text and, to jump back to the picture, the page key and position (setting `fulltext_chunks`) |
| `<p>.html` | the whole book as one HTML file with contents, page anchors and tables, readable in any browser (setting `fulltext_html`, off by default) |
| `<p>_chapters_md/` | one Markdown file per chapter, `01_Title.md` ... (setting `fulltext_chapters`, off by default) |
| `<p>.epub` | (beta) EPUB from the OCR text: a file per chapter, the scanned cover as cover image, the printed page numbers as page list, right-to-left if the setting `reading_direction` is `rtl` |
| `<p>_vitrine/` | (on request: `--vitrine`, or the tick box in the Export view) a folder to hand on: open `index.html` in any browser, no server and no internet needed. Turn the pages (or two at a time), search the whole text with the hits marked on the page, copy a citation of the page. Pictures are reduced to screen size |
| `<p>.cbz` | (on request: `--variants cbz`, or the profile `comic`) the page pictures in book order and `ComicInfo.xml` (title, author, year, language, reading direction) for Kavita, Komga and reader apps |
| `<p>_proof.zip` | (on request: `--variants proof`) the correction package: `images/0001.jpg` next to `text/0001.txt` per page, and `book.txt` with the page separators; for Distributed Proofreaders, Wikisource, Transkribus |
| `<p>_hocr.zip` · `<p>_pages.txt` | hOCR of every page in book order (for Transkribus, Kraken, OCR4all, archives) · the text page by page after a `-----File: 0001.png-----` line (for proofreading projects such as Distributed Proofreaders) |
| `<p>_toc.md` | table of contents with book positions |
| `<p>_report.md` | quality report, findings, ISBN suggestion |

**Long books.** Finished work is kept between exports: dewarped pages, text, renders and the PDF blocks (`pdf_chunk`
pages each). A second export, or one after another scanning session, only builds what changed; an interrupted export
continues where it stopped. `jbs export <p> --trial` (or the button "Trial: 10 pages") makes PDFs of ten pages from the body of the book to judge the look in a minute. `jbs export <p> --pages 1-100` (or the field in the Export view) makes PDFs of a page range
only (`<p>_p1-100_color.pdf`, no full text, EPUB or report). The export checks the free disk space first. In the web
interface most of the work is already done while scanning, see [scanning](scanning.md).

**Page numbers** follow from the whole sequence: unnumbered pages count, hidden digits and misreads are repaired,
uncounted plates are recognised. `label` overrides.

**OCR corrections** fix typical confusions using the vocabulary of the book itself; the invisible text layer is built
from the corrected text.

## The size of the spine

A spine is held up to the camera and so comes out larger than the book on the table. In the PDFs it gets the height of the cover; its picture keeps every pixel. A picture that shows only part of a spine is not stretched.

## Empty pages

Pages with nothing on them are left out of the finished PDFs and the CBZ. A page goes only when it was measured as blank, its finished picture shows no print and no word was read on it: a half title, a dedication, a stamp, a note of yours or a blacked-out area keeps it. The book in jbs keeps every page, the printed page numbers do not shift, and links or bookmarks to an empty page lead to the next one. The report names the pages. The preset *Archive* keeps the empty pages too, as do unaltered photographs and documents; *Leave out completely empty pages* in the export options switches it for a book.

## Table of contents
Contents pages (up to 16) are detected by right-aligned, rising page numbers; the number column is read again row by
row; entries get levels from indentation and numbering; targets come from page numbers, then from titles. All PDFs get
nested bookmarks and clickable entries. Entries whose page is not scanned stay without link. If a page was missed,
set its type to `toc`.

**Numbered sections** (3.8.2) follow one another, and that is used to check the reading: "6.43" between 6.4.2 and 6.5 becomes 6.4.3, two lines that ran
into one entry are told apart, and where a page number is unreadable or breaks the rising order, the section is looked for by its own heading, between
the entries before and after it. If the heading stands on another page than the contents say, the link goes to the heading. An index far from the
contents pages is not taken for a table of contents.

**Contents without page numbers:** a page with the heading (Inhalt, Contents ...) and short title lines but no number column
is recognised as well. Each title is searched on the pages after the previous entry (its first appearance is the chapter
opener, small OCR slips are tolerated); the link is marked as found by title. Limits: multi-column lists are not handled
separately; a title that never appears on a page stays without link.

## Chapters as separate PDFs

Once the book has a table of contents (export with OCR), Export > Chapters lists the chapters with their page numbers (position in the book and printed number). "Cut out" writes one chapter, "Cut out all chapters" writes all of them, as gray, color or b/w, into `pdf/chapters/` (`01_<title>_gray.pdf`). The pages are cut from the finished book PDF, so nothing is recomputed and the text layer stays. A chapter runs from its entry to the page before the next entry of the same level. On the command line: `jbs chapters PROJECT` lists, `--all` writes all, `--pages 40-62` cuts a page range, `--level 1` uses the sub-chapters.

## Metadata for reference managers

Every PDF carries title, authors (each one by name), the other people as contributors, year, publisher, language, keywords and the **ISBN as `urn:isbn:` identifier** in its XMP data, so that Zotero and similar programs find the book from the file. BibTeX and CSL-JSON also hold subtitle, edition, place, editor, translator, series, volume, DOI, original title and shelf mark; the EPUB names every person with the role (author, editor, translator ...). The metadata field **rights** (for example "public domain", "private copy", a licence) goes into the PDF as well (`dc:rights`). Fill it before you share a copy: the programs only record what you tell them, they do not know the legal status of a book.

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

## Unaltered photo scan

**Export > Paper > Unaltered photo scan** (setting `unaltered`) makes page pictures that are photographs of the pages and nothing else.

| Done | Not done |
|---|---|
| straightened, cropped, set on the page of the book | no stains, specks, shadows, stamps, notes, fingers or clamps removed or filled in |
| the light of the lamp evened out, as a smooth surface that does not follow stains | no paper clean-up, no fading of what shows through from the other side |
| exposure, white balance, contrast and sharpness, one rule for the whole page | no colour added, no denoising, no watermark |
| brightness, contrast, black point, tilt and corners set by hand | no erasing, painting, cropping, recolouring or words set anew by hand; those edits stay in the project and are only left out here |

The PDFs (`ImageProcessing` in the metadata), the quality report and the processing record state this in one sentence, and name the pages for which it does not fully hold: **blacked-out areas stay black**, a fold-out, spine or map may be joined from several photographs, and so on. The variants *compact* and *paper structure removed* rebuild the paper behind the letters, so the colour PDF is written in their place. Black and white has only two tones by nature; it uses one threshold rule and removes no specks.

Such pages look less tidy: the edge of the book, the mat and your thumb can be seen. The recognised text, the EPUB and the reflowed PDF are texts, not photographs; the sentence is about the page pictures.

The sentence says what jbs did. It is not a legal proof and does not show what happened to a file afterwards; for that there are the [provenance seal](#provenance-seal) and the [master copy](#master-copy-and-sign-off) with the untouched captures.

## Provenance seal

`./jbs provenance <p>` (or `export --seal`) writes `<p>_provenance.json`: the checksum of every raw picture and of every file the export wrote, the program version, the date and the settings (no title, author or ISBN). `./jbs verify-copy <p>` checks later that the PDFs still belong to these pictures and that nothing changed. With `--sign <gpg key>` the seal is signed with your key (needs GnuPG); `verify-copy` then checks the signature as well. The raw pictures are never changed by the program, which is what makes the seal meaningful.

## A copy in another folder or on another disk

Three ways, from always to once:

- **Every export:** the setting for a second copy of the finished exports names a folder, for all books or for one.
- **This export:** right click on a book or a task, *Export and copy to*.
- **What is there already:** right click on a book, *Finished files > Copy to*; nothing is computed again, and it also works when the raw pictures were deleted.

The files go into `<folder>/<book>`. If the project folder of a book with that name lies there, jbs takes `<book>_files` beside it. When the disk is not connected or has too little room, it says so and writes nothing. The copies are listed in the book (`copies.json`), so that blacking out can remove them as well.

To keep the finished files themselves on another disk instead of a copy, see [Where things lie](settings.md#where-things-lie).

## Your own commands after an export

`./jbs export <p> --then "<command>"` runs a command of yours when the export is done, for example to copy the PDF somewhere or to start another program. It receives `JBS_PROJECT`, `JBS_PROJECT_DIR`, `JBS_PDF` (the best PDF) and `JBS_OUTPUTS` (JSON: kind to file). Executable files named `after_export*` in `~/Scans/hooks/` run after every export in the same way. Nothing runs unless you ask or put a file there; the commands run with your own rights, so only use ones you wrote or trust.

Scanning has two hooks of its own, again executable files in `~/Scans/hooks/`:

| Name starts with | Runs | Also gets |
|---|---|---|
| `before_capture` | before the pictures of a page are taken (for example to switch a lamp); the scan waits at most 5 seconds | |
| `after_capture` | after a new capture is stored, in the background | `JBS_CAPTURE`, `JBS_PICTURE` (raw picture), `JBS_PAGES` |

`before_capture` can run without a following capture, when the picture is then refused (movement, a hand on the text). A hook that fails or cannot start appears as a message in the scan view.

## Indexes, bibliography and other lists

Besides the table of contents the export makes the other lists of a non-fiction book usable. A heading starts a list (*Register*, *Index*, *Personenregister*, *Literaturverzeichnis*, *Quellenverzeichnis*, *Bibliography*, *Abbildungsverzeichnis*, *Abkürzungsverzeichnis*, *Zeittafel*, *Glossar* and similar):

| List | What becomes interactive |
|---|---|
| Index, registers, word lists with page references | **every single page number** in a line is its own link to that page (ranges such as `45-47` and `12 f.` / `12 ff.` link to the first page); a bookmark for the register |
| List of figures, tables | the page numbers at the end of each line link to the page |
| Bibliography, sources | a bookmark; short references in the text such as *Meier 2011* link to the entry; the entry links back to the first page that cites it; `<p>_sources.md` lists every entry with the pages that cite it |
| Timeline | a bookmark; `<p>_timeline.csv` (date, event, page); a year in the table leads to the one page of the text that names the same year, if it is clear |
| Abbreviations, glossary | a bookmark |

The links are invisible rectangles over the page numbers; nothing on the page picture changes. The folder to hand on (`--vitrine`) has the same clickable page numbers. A page number is only linked if the page exists in the book; the printed numbers are used, so scan the pages the index points to. Switch it off with the setting `interactive_lists`. The EPUB has them too: the register pages with every page number as a link, short references leading to the bibliography entry, and a navigation that lists the chapters and these lists. The headings are recognised in German, English, French, Spanish, Italian, Dutch, Portuguese, Latin, Swedish, Danish, Polish and Czech (`bookscan/text/headings.json`; the lists for languages other than German and English are not yet checked on real books).

## PDF/A (archive PDF)

The PDFs are normal searchable PDFs, not PDF/A: the invisible text layer uses a standard font that is not embedded, and the colours have no output intent. The report says so in one line, and `./jbs pdfa <project>` checks every PDF and names what stops it from being PDF/A-2b (identification in the metadata, a colour profile, embedded fonts, scripts, links without the print flag). **`./jbs pdfa <project> --convert`** writes archive copies (`<name>_<variant>_pdfa.pdf`) with Ghostscript: fonts embedded, an sRGB output intent, the metadata flagged; the text layer, page labels, bookmarks and the clickable links stay. The check is no validator: it finds known blockers; if [veraPDF](https://verapdf.org) is installed it is asked as well. Converting a big book takes time, so it is a separate step.


## After an edit: renew the files

Change something on a page and a small bar tells you what the files do not hold yet, with about how long it takes. **Renew the files** makes only
that anew: pages that did not change keep their pictures, their text and their PDF blocks, and an edit that only changes the look (brightness,
contrast, colours, spots) leaves the text files alone. The bar then shows the progress and says when all files are up to date. An edit made while
an export runs is not lost: the bar comes back for it. On the command line: `jbs export BOOK --only stale`.

After blacking something out, the finished files are removed at once, because they still showed it. The bar turns red until they are made again.
The export then opens every new PDF and looks at each area: black, and no text below. The result is shown in the bar.

## Blacking out

Pages > page window > **Black out**: drag over the dewarped page. The pixels are overwritten before text recognition and
before any file is made, so there is nothing under the black: no picture, no hidden text, no searchable word. Notes of such
a page are left out of the export, and the next export first removes this book's earlier export files in the project's `pdf/` folder.

Copies that jbs made in other folders go too; on a disk that is not connected they are removed after the first export once it is back.

What this does **not** cover: files you saved or sent elsewhere yourself, the raw pictures, and the
project archive (`.jbs`), which all still show everything. Never pass the project folder on; pass on the exported files.

## Pictures in the text

Every printed picture gets a number, the same one in the Markdown, the EPUB, the list of pictures and the text layer of the
PDF. In the text a framed block stands where the picture is, with its caption and the words that can clearly be read inside
it; the sentence around it goes on. Front cover, spine and back cover are named, not numbered. What is read inside pictures
is only what was read surely; small or decorative lettering is left out.

## Master copy and sign-off

The variant `master` writes `<name>_master.pdf`: every capture whole, as the camera took it, beside the finished copies (not
for books with blacked-out pages). In the Pages view, ticking pages off with **P** and then **Sign off** writes a short record
into `pdf/`: who checked, when, which pages are still open, and a checksum of the raw pictures.

## Further forms

Variants `alto` (ALTO per page with a METS file, for libraries and archives), `protocol` (every processing step of every
page with its values, as JSON), `timelapse` (the captures as a short video, needs ffmpeg) - checkboxes in the Export view.

## Details of the book

The card **Metadata** in the Export view shows a few fields that nearly every book has: title, subtitle, people, publisher, year, edition, ISBN, language. Everything else appears only where it is filled, found in the book, or chosen under **Add a field**: place of publication, series, volume, original title, DOI, shelf mark, keywords, rights, a note and more.

**People** stand one per row, each with a role: author, editor of the book, translator, illustrator, foreword, publisher's editor, contributor. A handbook with a dozen authors is a dozen rows; lists and covers show the first name and "et al.". On the command line and in files from other programs several names are separated by `;` (`--author "Eva Meier; Hans Schulz"`). Older projects with commas between the names are read correctly.

Where the book itself says something, a button appears under the field: title, subtitle and people from the title page; publisher, year, edition, place, ISBN, DOI, original title, translator and publisher's editor from the imprint; the ISBN also from the barcode on the back cover. Where a book lists several numbers, the one of the printed edition is offered, and never that of the original a book was translated from. A name that one page reads differently is written the way most pages have it. One click takes the value over, **Fill empty fields** takes all of them; the project notes from which scan each came. Nothing is filled in unasked, and nothing is looked up on the internet. There is one suggestion per field, a second one only where two places in the book differ. A title is offered only with a second witness (people, publisher or edition on the same page, the same words on another page, or the name of the project), and year and publisher come from the imprint alone, never from a bibliography or an advertisement.

**Letters, contracts and other documents** have a set of their own (the switch **Book / Document** at the top of the card; projects made with the material "Document" or "Many documents" start with it): title, sender, date, kind, number, language, keywords; recipient, shelf mark and the rest under **Add a field**. Sender, date, kind and number are read off the first page. In a project with many documents each document keeps its own name and fields in the list of documents.

**Look up ISBN online** asks the German National Library for the record of the ISBN in the field: title, subtitle, people with their roles, edition, publisher, place, year, series, subjects. It never happens on its own, only the ISBN is sent, and the answers are offered like the findings from the book.

An ISBN is only offered, and only accepted when typed, if its check digit is right; it is stored with its hyphens as printed in the book (or as you typed them), without spaces. Title and names are cleaned of stray signs, but the text recognition can still misread a letter: look before you click. The findings need the text of those pages, which is there after an export (or from the work during scanning).

On the command line: `jbs bib <project>` shows the findings, `--take` fills the empty fields. For programs: `GET /api/projects/{name}/bibliography`.



## QR codes in the book

Books carry QR codes more and more (a video, a download, an online appendix). With the setting **Read QR codes (links)** (on by default) the export reads them on the straightened pages and keeps them:

- in the PDFs, an address (web, mail, phone) becomes a clickable area over the code;
- in the full text, the EPUB and the plain text, a line `QR code: <address>` stands where the code was on the page; a code that holds other text gives `QR code: the text`;
- the address is part of the searchable text layer, so a search finds it;
- `<book>_links.md` lists every code with its page.

The program only reads the codes. It never opens an address by itself. In the Export view the list **QR codes in the book** shows them; a click asks first ("Go to this address?", with the web site named) and then offers **Open in a new tab**, and, only on a further click, **Info about the page**: jbs asks that one page once and shows whether it is there and what it is called. Addresses in your own network are never asked, not even through a redirect. `jbs links <book>` shows the list of the last export; `jbs links <book> --check` asks each web address once (after you say yes) and shows the answer code and the title of the page, which tells a dead link from a living one. Only an ordinary request goes out, nothing of the book.


## Watermark

A small grey mark at the foot of the page recommends the program: "jbs" with a tiny "jansbookscanner" below it. It is entirely voluntary. The Export and Batch views always show the choice, and one click counts for all books from then on:

| Choice | Where |
|---|---|
| off | nowhere |
| Standard (as delivered) | books: the page with the copyright line or ISBN (without one: the second page) and the last page; documents: nowhere |
| on every page | those two pages carry the mark, all others only the word "jansbookscanner" |

**Standard is built so that it does not get in the way.** In an ordinary book scan you only notice it when you look for it: two pages out of hundreds, pale grey, on empty paper, beside the imprint and at the very end. Where it would disturb, there is none, and you need not set anything:

| Work | Standard |
|---|---|
| bound work of 80 pages or more | on two pages |
| 24 to 79 pages; loose sheets or a work with blacked-out places, however long | only if it is clearly a printed book: ISBN, publisher, or a captured cover or spine |
| without text recognition (notebooks, albums) | only with an ISBN or a publisher |
| fewer than 24 pages, letters and receipts | none |

In doubt there is none. An excerpt or a trial is judged by the whole work.

- It goes into the PDFs, also the reflowed one, and only where the paper is empty. A page without a free place gets none.
- Covers, spine, flaps, fold-outs, the master copy, and letters and receipts (books split into documents) never get one.
- It is drawn onto the finished PDF: the page pictures and the recognised text stay as they are.
- Files already written keep what they have until you create them again.
- The folder to hand on names the program in its footer unless the watermark is off. The file properties of the exports always name the program that made them.

On the command line: `jbs set all watermark off` (`standard`, `every`).

## Pictures in the PDFs and in the reader

The PDFs get a bookmark group **Figures** (German: Abbildungen) with every picture of the book, named by its own number and caption, each leading to its page (setting "Bookmarks for the pictures in the PDFs"). The pictures also come as files in `<book>_figures/` with `<book>_figures.md`. Rests of the underlay and hands that the cleaning left are not taken for pictures. In the Read view a click on a picture, table or formula enlarges it, see [web-ui.md](web-ui.md).


## The full text as a document

`<p>_fulltext.md` is a document, not a dump of lines:

- **Headings.** Chapter and section titles are Markdown headings (`##` chapter, `###` section, `####` subsection). They are found by the table of contents (a paragraph on the target page that reads like the entry) and, where the book has no usable one, by numbered short lines that are set larger than the running text. The depth follows the number: `8` is a chapter, `8.2` a section, `8.2.1` a subsection. Noise in front of a heading (a bit of the head band) is cut away; a line that only looks like a heading but is noise (misread digits) is left alone.
- **A clickable contents at the start** (*Contents*, in the language of the book): chapters with their sections nested below, each a link to the heading (`<a id=...>` anchors, so it works in any viewer), with the printed page in brackets.
- **Front matter.** The file starts with a YAML block (title, author, year, publisher, ISBN, language, pages, source, date) that Obsidian, Pandoc and most editors understand (setting `fulltext_frontmatter`, on). The plain text `.txt` leaves it out.
- **Page markers** stay as comments (`<!-- Page 114 -->`), so a quotation can still be given with its page.
- **EPUB:** the headings become heading elements (`h2`, `h3` ...) with their anchors.
- **PDF bookmarks** are the same headings, nested by depth (a chapter holds its sections), with the printed table of contents as a bookmark in front and its entries still clickable on the contents pages. Without at least three headings the bookmarks stay as before (the entries of the table of contents, or the chapter pages).

## Fonts of the reflowed PDF

The reflowed PDF ([beta](#the-reflowed-pdf-beta)) is set in **Libertinus** (Serif for the text, Sans for small print), SIL Open Font License 1.1.
The OFL lets fonts be bundled and embedded with software; the program stays under the AGPL, the font files keep their own free licence (`bookscan/fonts/OFL.txt`).
No fonts from Google are used. `python3 scripts/fetch_fonts.py` fetches the release and its licence texts once (`--check` says what is there); your own
`fonts/` folder inside the Scans folder, with the same file names, is used first. Without any font the typesetting falls back to the standard PDF fonts
(Latin only, not embedded). Details: `bookscan/fonts/README.md`.

## The reflowed PDF (beta)

Setting `reflow` (`off`, `pages`, `long`, `both`; command line `jbs export <p> --reflow pages`): the text of the book is set anew from the recognised text.

- **`<p>_reflow.pdf`** - pages of a format of your choice (`reflow_format`: a4, a5, a6, b5, b6, letter, pocket, screen), margin (`reflow_margin`), type size
  (`reflow_size`), justified text with hyphenation (pyphen), paragraphs with indent, no single lines at the top or foot of a page, headings kept with their text,
  chapters on a new page. **`<p>_long.pdf`** - one long page per chapter (no page break in a sentence), for the screen and the phone.
- **New page numbers everywhere:** the book is laid out, the places of the old printed pages, headings and figures are noted, and the contents (with dotted leaders and
  links), the bookmarks (nested headings) and the references in the text ("see page 47", "Figure 3.2", "Chapter 4") point to the new places; the book is laid out again
  until the numbers no longer move. A reference to another work ("Meier 2011, p. 45") is left alone. `<p>_reflow_refs.md` lists every reference with what became of it
  (`done`, `ask` for the nearly sure ones, `skip`); the check of the written files in the quality report says how many were not followed. The page numbers in the
  **index** (register) are set to the new pages too: a range stays a range, numbers that now land on one page become one, years and numbers of pages that were not read stay.
- **A look before the whole book:** `jbs export <p> --reflow-preview 8` sets only the first 8 pages anew (as `<p>_reflow_preview.pdf`, keeps your settings and the other
  files), to judge format, size and look first.
- **Old pages:** a small mark in the margin (`[S. 114]`) where the printed page began (`reflow_marks`); the front and back cover stay the scans.
- **Pictures, tables, formulas** are cut from the scan and set in; replacing them by newly set ones comes later.
- Needs `pip install "jansbookscanner[reflow]"` (fpdf2, pyphen) and the fonts (`python3 scripts/fetch_fonts.py`); without the fonts the standard PDF fonts are used.

**Why does it say 74/96 when the book has 1280 pages?** Straightening and rendering count only the pages that still have to be made. The ones that are there already stand behind it: `74/96 (1184 already done)`. All of them go into the files.
