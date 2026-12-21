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

## Like an app

On a desktop window the scan view is exactly one screen: the camera stays where it is, and only **More** and the messages scroll. A capture flashes on the camera, the page count steps up and, with the length of the book set, a line shows how far you are. While a scan runs the screen is kept on, and the tab title (and the icon of an installed app) carry the page count. **F** switches to full screen.

jbs can be installed with its own window and icon: in Chrome or Edge with **Install** in the address bar, in Safari with **File > Add to Dock**. The program still has to be started with `jbs start`.

## Going through the findings while the book is here

When a scan stands and something was noticed, the scan view offers **Go through them**: one flagged capture after another, large, with **G** it is fine, **X** retake, **right arrow** later. The last printed page number beside the count can be clicked to correct it, and a page window has **Insert pages after this**.

## In the page editor

Click an area to select it: the arrow keys move it (with Shift further), **Del** removes it. **Ctrl/Cmd + wheel** zooms around the pointer, **space** and dragging moves the zoomed page. The erase, picture and crop areas of a page can be taken over to the following pages, the same side, every other page or all of them; **Ctrl/Cmd + Z** takes that back too.

## Cozy or clean

The menu at the top right offers two styles. **Cozy** (the default) looks like paper. **Clean** drops all paper texture; in light it is plain white without the warm tint, dark keeps its colours. Light, dark or automatic is chosen apart.

The three looks of the lines over the live picture (**Calm**, **HUD**, **Minimal**) are chosen on the picture, top right.

## Pedal or remote

Page-turner pedals and presenter remotes are keyboards to the computer. In the scan view **PgDn** or **Enter** captures and **PgUp** (or **R**) takes the last page again, so a pedal in that mode works without any setting up; other keys can be taught under the menu at the top right > **Pedal and remote**. In the page editor **Ctrl/Cmd + Z** takes back the last change to an area or note.

## Working through the findings

The Check view is an inbox. It counts the open findings, **Next problem** (or the key **N**, **Shift+N** for the one before) opens the page of the next one, and **D** in the page window ticks off everything found on that page and moves on. Done findings are hidden (tick "show done" to see them) and no longer counted in the badge; nothing is deleted, and a new check does not bring them back unless the finding is new. The ticks are kept in the browser, per project.

## Sorting through the pages

Open a page in the Pages view and sort like photos in a photo library: **P** keeps it, **X** marks it for retaking, **U** clears the mark - and the next page opens by itself. The filter **Retake** shows only the marked pages, and the grid names the mark on each card. A mark only sorts: it changes no picture and does not make the page be processed again. Retaking a page (Rescan) replaces it; the mark stays with the old capture.

## The page editor

**Edit page** (key **M** in the page window) opens one page with its tools: **H** highlight, **N** note, **S** black out (done on the straightened page, gone from picture and text in every export), **R** erase, **B** picture area, **C** keep only an area. Every area is drawn at once as it will look. Drag an area to move it, drag its corner to resize it, remove it in the list beside the page. **−** and **+** make a single page darker or lighter, **Z** zooms in. **G** renders this one page as it will be exported (the book must have been processed once), **Enter** approves it and opens the next. The raw pictures are never changed.

## Sorting by page numbers

**Sort by page numbers** in the Pages view puts captures that were taken out of order where their printed numbers belong. Only the order changes, nothing is computed again; it needs numbers on enough of the captures, and covers stay where they are.

## Correcting the text by hand

Open a page and choose **Text**: the page picture with a box around every recognised word. Doubtful words are outlined, words you corrected are green. Click a word, type the right one, press Enter; tick "a name" to make the automatic correction leave that word alone from now on. Corrections are kept in the project (`corrections.json`, not in the cache) and used by the next export: the searchable layer of the PDFs, the full text, the EPUB and the folder to hand on all follow. A correction applies only while the word at that place is still the one you corrected, so a new recognition run cannot put a fix on the wrong word.

**Second opinion:** in the Text view the button *Second opinion* reads the page's black-and-white picture once more with Tesseract and marks, in purple, the words the two readings do not agree on (hover shows both). It is a good way to find real mistakes quickly; clicking such a word offers the other reading with one click. It needs the page to have been exported once, and takes a few seconds per page. `./jbs reread <project>` does it for the whole book and lists the pages with the most disagreements, so you know where to look first.

## Keyboard in the page grid and the page window

In the Pages view the **arrow keys** move through the pages, **Home**/**End** jump to the first and last, **Enter** opens the marked page. In the page window the letters choose the picture: **E** the dewarped page, **R** the raw picture, **C** compare, **T** text, **A** analysis; **P**, **X**, **U** sort, **N** and **D** go through the findings, the arrows turn the page, **Esc** closes. **?** (or the menu at the top right > Keyboard shortcuts) lists all keys by place, **Ctrl/Cmd + K** opens the command palette.

**Ctrl/Cmd + Z** takes back the last move or delete (the message with *Undo* does the same; up to twenty steps).

**Calm view:** press **L** (outside text fields) to hide the bars at the top and bottom while you judge pages; press it again to bring them back. The interface names its landmarks, dialogs and messages for screen readers (navigation with the current page marked, dialogs, status messages); it has not yet been tested with a screen reader.

The Export view starts with a short **Before you start** card: how many pages become which files, about how much room they take, how much disk is free and how many findings are still open.

## Taking a setting over to other pages

Set the mode and type of one page right (the first double page, a run of pictures), then choose under **Take mode and type over to** whether the same goes to *this and all following pages*, *every other page from here*, *the same side from here on* or *all pages*, and press **Apply to these**. Pages can still be changed one by one afterwards. In the terminal: `./jbs apply <project> <position> --scope following|every_other|same_side|all|selection --fields mode,type`. Cut and brightness are book-wide anyway (`crop_to`, the evening-out settings), so they need no copying.

