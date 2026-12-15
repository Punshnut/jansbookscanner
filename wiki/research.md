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
- **Metadata** (author, title, year, publisher, ISBN) in all PDFs; an ISBN found in the text is suggested.

## How to scan for research
- Scan at the highest quality the camera offers (`out_dpi` 400 and `bw_dpi` 600 are the defaults; keep the original resolution).
- Keep the **raw images**. They are never changed, every step can be repeated, and they are your provenance.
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
