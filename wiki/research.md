# Using it for research

The scanner is meant to serve scientific work as well: a scan you can cite, search and keep. This page says what works
today and how to get the best result. (Features that are still being built are not listed here.)

## What you get for citing
- **Printed page numbers.** The number printed on the page is read, repaired from the whole sequence (unnumbered pages count,
  misreads are corrected) and written as the page label of the PDF. Page 143 in your reader is page 143 in the book. Check the
  report for findings such as skipped pages (`page_missing`) or pages in the wrong order (`pages_swapped`).
- **Bookmarks and a clickable table of contents**, also for contents lists without page numbers (linked through the titles).
- **Full text and EPUB** in paragraphs, hyphenation resolved, joined across pages. The text layer of the PDF is searchable
  and copyable. `jbs search "<text>"` searches all your books.
- **Metadata** (title, people with their roles, edition, year, publisher, ISBN and more) in all PDFs; an ISBN found in the text is suggested.

## How to scan for research
- Scan at the highest quality the camera offers (`out_dpi` 400 and `bw_dpi` 600 are the defaults; keep the original resolution).
- Keep the **raw images**. They are not changed (except by **Black out for good**), every step can be repeated, and they are your provenance.
- Check the **Check** view before the final export: skipped or doubled pages, text at the gutter, covered page numbers.
- Pages with illustrations, tables or maps: the program does not repaint pictures. Look at them once in the Pages view.
- Library books often carry stamps, notes and shelf labels. They stay on the page (the program only removes objects that
  lie on the book, such as fingers or weights).
- Work in sessions and note where you stopped; the program tells you where the book stands when you continue.

## What to check by hand
- Two columns, footnotes, tables and formulas: the text recognition reads what it can; look at such pages in the full text
  before you rely on them.
- Names, numbers and foreign-language passages: the OCR language is `deu+eng` by default (setting `ocr_langs`).

## Respect the law
Only scan what you may. Quote with the printed page number, and keep your scans for your own research.

## Two-column pages

The full text, Markdown and EPUB read two-column pages in the right order: the left column first, then the right one. Full-width lines such as titles, running heads and footers separate the blocks. Single-column pages are unchanged.

## Citing the book and documenting the copy

Every export writes two citation files next to the PDFs: `<project>.bib` (BibTeX) and `<project>.csl.json` (CSL-JSON, for Zotero and similar). They are built from the book's metadata (title, author, year, publisher, ISBN, language), so fill those in first (`jbs meta` or the project settings). Several authors can be separated by `;` or `and`.

The quality report ends its overview with a section "How this copy was made": the number of captures and dates, the scanner or the fact that pictures were imported, the software version, resolution, OCR languages, and a ready citation line. It is meant as the basis for a methods paragraph. The report also states how even the copy is (paper brightness, colour cast and sharpness spread over all captures).

**A quotation with its source:** select a passage in Book > Read and choose *Copy with source* from the menu (right click). *Copy with source and link* adds a link to that page of the finished PDF: in a word processor the source itself is the link, in plain text the address stands below. The link points to the file on this computer and stops working when the file is moved. Not every PDF viewer jumps to the page; browsers do.

## Finding a word in the book

Pages > "Find in this book" searches the recognised text of the last export (a word or a phrase). The result lists the pages with the number of hits; a click opens the page with the found words marked in the output picture, and the arrows step through the pages that were opened. Finding across all your books is still under Library.

## Notes on pages

Open a page and write a note (with a quote from the page if you like) under **Notes**. They are kept in the project (`notes.json`) and belong to the page, so moving pages does not lose them. **Mark an area** lets you drag a rectangle over the output picture; the marking can carry a note or stand alone. Notes are also found by the Library search and are written into the PDFs as annotations (highlights and sticky notes) - switch off *Notes and markings in the PDFs* in the settings before you pass a PDF on if they are private. Every export writes them out: `<p>_notes.md` (Markdown with the printed page number and a citation for each note, for Obsidian and similar programs) and `<p>_cards.tsv` (one card per note, tab separated, for the Anki import: quote on the front, note and source on the back).

