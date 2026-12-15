# Web UI

`jbs` opens **http://127.0.0.1:8765** (local only). The interface is available in English, German, Spanish and Irish; the  button opens a searchable language list.

- **Projects:** create and choose projects.
- **Scan:** live preview with overlay (book green, objects magenta, gutter orange), large status field, light
  indicator, auto/manual, page /  glossy /  cover, append / insert after / replace, latest captures, monitor mode.
  In auto mode the page already lying under the camera is captured at the start. Keys while scanning:
  **space** capture, **p** pause, **m** auto/manual, **u** undo.
- **Pages:** grid with page number, side and warnings. Detail view: raw image, page, analysis, before/after
  comparison; edit number, type and mode; move, delete, rescan. Drag and drop reorders. *Select* stitches several
  captures into one image.
- **Check:** findings with explanation, suggestion and links.
- **Export:** background job with progress, downloads, metadata, detected table of contents.
- **Library:** search across all exported books.
- **Settings:** per project.

Sound and speech come from the browser (`sound`, `speech`). Everything is also available through the [API](api.md).

## Keyboard and command palette

Press **Ctrl/Cmd + K** anywhere to open the command palette: type a few letters of a view, a project, a command (check the pages, export, report a problem, switch language) or a page number and press Enter. The commands you used last come first. **?** shows the keyboard shortcuts. The address in the browser always names the project, the view and the open page, so you can bookmark it or follow a link to one page.

Moving or trashing a page asks no question: a message with **Undo** appears for a few seconds. **Report a problem** in the footer writes a diagnostic package without the book and opens a prefilled GitHub issue.

## Working through the findings

The Check view is an inbox. It counts the open findings, **Next problem** (or the key **N**, **Shift+N** for the one before) opens the page of the next one, and **D** in the page window ticks off everything found on that page and moves on. Done findings are hidden (tick "show done" to see them) and no longer counted in the badge; nothing is deleted, and a new check does not bring them back unless the finding is new. The ticks are kept in the browser, per project.

## Sorting through the pages

Open a page in the Pages view and sort like photos in a photo library: **P** keeps it, **X** marks it for retaking, **U** clears the mark - and the next page opens by itself. The filter **Retake** shows only the marked pages, and the grid names the mark on each card. A mark only sorts: it changes no picture and does not make the page be processed again. Retaking a page (Rescan) replaces it; the mark stays with the old capture.

## Correcting the text by hand

Open a page and choose **Text**: the page picture with a box around every recognised word. Doubtful words are outlined, words you corrected are green. Click a word, type the right one, press Enter; tick "a name" to make the automatic correction leave that word alone from now on. Corrections are kept in the project (`corrections.json`, not in the cache) and used by the next export: the searchable layer of the PDFs, the full text, the EPUB and the folder to hand on all follow. A correction applies only while the word at that place is still the one you corrected, so a new recognition run cannot put a fix on the wrong word.

