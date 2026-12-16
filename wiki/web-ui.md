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

**Second opinion:** in the Text view the button *Second opinion* reads the page's black-and-white picture once more with Tesseract and marks, in purple, the words the two readings do not agree on (hover shows both). It is a good way to find real mistakes quickly; clicking such a word offers the other reading with one click. It needs the page to have been exported once, and takes a few seconds per page. `./jbs reread <project>` does it for the whole book and lists the pages with the most disagreements, so you know where to look first.

## Keyboard in the page grid and the page window

In the Pages view the **arrow keys** move through the pages, **Home**/**End** jump to the first and last, **Enter** opens the marked page. In the page window the letters choose the picture: **E** the dewarped page, **R** the raw picture, **C** compare, **T** text, **A** analysis; **P**, **X**, **U** sort, **N** and **D** go through the findings, the arrows turn the page, **Esc** closes. **?** lists all keys, **Ctrl/Cmd + K** opens the command palette.

**Ctrl/Cmd + Z** takes back the last move or delete (the message with *Undo* does the same; up to twenty steps).

**Calm view:** press **L** (outside text fields) to hide the bars at the top and bottom while you judge pages; press it again to bring them back. The interface names its landmarks, dialogs and messages for screen readers (navigation with the current page marked, dialogs, status messages); it has not yet been tested with a screen reader.

The Export view starts with a short **Before you start** card: how many pages become which files, about how much room they take, how much disk is free and how many findings are still open.

## Taking a setting over to other pages

Set the mode and type of one page right (the first double page, a run of pictures), then choose under **Take mode and type over to** whether the same goes to *this and all following pages*, *every other page from here*, *the same side from here on* or *all pages*, and press **Apply to these**. Pages can still be changed one by one afterwards. In the terminal: `./jbs apply <project> <position> --scope following|every_other|same_side|all|selection --fields mode,type`. Cut and brightness are book-wide anyway (`crop_to`, the evening-out settings), so they need no copying.

