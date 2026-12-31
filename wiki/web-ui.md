# Web UI

The progress bars, the colours of the work and the gauges of the scan view are explained in [Progress bars, colours and gauges](progress-and-colours.md).

`jbs` opens **http://127.0.0.1:8765** (local only). The interface speaks 20 languages ([list](languages.md)); the button with the language code at the top right (EN, DE, FR ...) opens a searchable list of all languages.

**Navigation.** The top bar has five groups, the second row shows their views: **Start** (overview, projects, library, bin: the books as objects), **Scan** (scan, import), **Book** (pages, read, editor, check, still open, export: work on the open book), **Queue** (line, batch, done, open in all books: the work that runs and waits across all books) and **Settings** (settings, storage). A **right click** opens a menu almost everywhere ([Menus on the right mouse button](#menus-on-the-right-mouse-button)). The logo leads home; the badges count findings in *Book*, what is still open in this book on *Still open*, and the tasks that run or wait on *Queue*.

**Tabs and more books next to each other.** Under the navigation every open book has a tab (title and view). Each tab keeps its own view and place, so book 1 can stay in the page editor while book 2 is read: a tab remembers the page, the scroll position, the reader's page and search hits, and survives a reload. *+* (or **Alt+T**) opens a search list of all books. **Right click** on a book (project list, library, start page), on a page card, or on a tab: open here, in a new tab, *to the right*, in a new window; page cards also open that very page and copy its link; tabs can be duplicated, closed, and put into **groups** (a coloured chip with a name in front of the tabs; click the chip to rename, recolour, ungroup or close the group; Shift while dragging a tab onto a grouped tab adds it). **To the right** puts another book next to this one in the same window, up to three, each with its own navigation, view and place, so books (or two views of one) can be compared; a bar above each moves it into a tab or closes it, the divider resizes them. The chain button makes all readers **turn pages together**, by the printed page number (a page that does not exist in the other book goes to the nearest page before it; without numbers by count). **Alt+Left/Right** and **Alt+1** to **Alt+9** change tabs; tabs can be dragged into another order. The path *jbs > book > view* (settings *orientation* and *orientation_place*) shows where you are in every pane while **Ctrl** or **Option** is held; it can also be shown always. Tabs and the other books belong to the window: a second window starts with its own. On narrow screens "to the right" opens a window.

- **Start:** a quiet landing page: the name, the motto, a search field, *Continue with …* and *New project*. Scrolling shows the three books used last as larger cards, all other books below as one line each (cover, title, author, export state, pages; the buttons for scan, pages, read and export appear on hover), with links to *Projects* and *Library* in the heading. At the end: what is new in this version. *Library* keeps the shelf (series, tags, reading status) and the full-text search.
- **Top right:** only what you need there: the language, the free space, the bell with the messages and the menu. The free space is that of the disk your open book lies on, elsewhere that of the disk that takes new books; it turns yellow below 8 GB and red below 5 GB. Point at it (or tap it) to see every disk of your settings: folders for books, finished files and backups, also those that are not connected. A click opens *Storage*. While something runs, a chip in front of them says what (and how many pages a running scan has, from any view). A red chip appears when a tool is missing.
- **Terminal:** the menu entry *Terminal* (or Ctrl+`) opens a panel at the bottom that mirrors the terminal where jbs runs: the same text with colours and progress bars, read-only, scrollable, with *Follow*, *Copy*, *Clear* and a line filter. The server keeps the latest 400 kB in memory only. Hints that only make sense in the terminal (how to quit) are not mirrored. Tasks write one friendly line each when they start, change step and end (time, kind, book).
- **Projects:** create and choose projects. The same bar as in the library finds, filters, sorts and groups them; *Scan* on a card goes on with that book.
- **Scan:** live preview with overlay: a line around the book, the gutter, whole hands and other things on the book. What lies on print turns yellow and says so. With the autoscan running the outline
  shows what the scan does: it fades while a page is turned, fills while the book rests and is full when the picture is taken; yellow means a hand is in the way.
  While nothing moves, the preview shows about two pictures a second to spare the computer. Large status field, light
  indicator, auto/manual, page /  glossy /  cover, append / insert after / replace, latest captures, monitor mode.
  In auto mode the page already lying under the camera is captured at the start. Keys while scanning:
  **space** capture, **p** pause, **m** auto/manual, **u** undo.
- **Pages:** grid with page number, side and warnings. Detail view: raw image, page, analysis, before/after
  comparison; edit number, type and mode; move, delete, rescan. Drag and drop reorders. *Select* stitches several
  captures into one image.
- **Check:** findings with explanation, suggestion and links. The check also reads the text and the printed page numbers (when text recognition is on), the same reading as the export, so number gaps, repeated pages and covered numbers show up before the export; an export afterwards finds the text in the cache and reads nothing twice.
- **Export:** the bar on top starts the export, a trial or a renewal; *⋯* holds what is seldom needed (process only, shots, the project as one file). Background job with progress, downloads, metadata, detected table of contents. The options are one panel: presets on top (*Archive*, *Reading on screen*, *Phone*, *Text only*), groups below (files, quality and text recognition, text files, reflowed PDF, more files) each with a one-line summary; clicking into the search opens the list of all options with their groups, typing narrows it. *Reading on screen* and *Phone* only set the reflowed PDF; which PDFs are written stays as you chose them (*Archive* sets all three, *Text only* the black-and-white one).
- **Library:** every book as a card or as a row of a table. The bar above filters by storage place, state and reading status, sorts (last used, title, author, pages, size, storage place, state; the arrow turns the order round) and groups; in the table a click on a column sorts by it. The slider beside it sets the size of the covers without steps (a double click brings back the usual size); like the filters it is remembered. The small disk on every book says where it is stored. The buttons on a book: read, pages, export, reading status, show in the file manager, and *⋯* for everything else (the menu of the right mouse button). The check mark in the bar (or a click with Ctrl / Cmd, with Shift for a range) marks several books, to export, move or tag them together. The bookmark keeps a set of filters under a name. Books on a disk that is not connected stay in the list, pale, with the place they lie at. A cover that was made anew, or for which a better page was found, appears by itself in every open window. The magnifier beside the search field (or Enter) searches the text of all exported books. A click on a hit opens the book in the reader at that page, with the word marked.
- **Before the book goes back** (button under *Book > Export*, or right click on a book): one list of what can only be done while you still have the book. Every open line has a button that leads straight there (scan the missing pages, take a page out of the bin, scan the cover, export). *Goes back on* sets the day: the start page then says how many days are left, and books due within two weeks come first. *Only these pages* (for example `1-180, 200`) makes a part of the book the goal: pages outside are never reported as missing. *Copy the list* puts what is still open on the clipboard as plain lines.
- **Find in this book** (page overview): finds words in the page text and also in the cells of recognised tables and in the LaTeX of formulas; the hit list says which kind it is.
- **Check and repair** (buttons in the page overview and in the export view): shows doubles, wrong page numbers and a wrong order as a list. Sure findings are ticked, the others wait for you; nothing moves without a tick when the setting *Check and repair* is `ask`. Afterwards it says which parts of the export are out of date, offers *Export again* and *Take back*.
- **Bin** (tab under *Start*; the button *Bin* on every book in the project overview and the library, after a small question): a book in the bin only drops out of all lists, its folder stays where it is on the disk and can be taken out again (*Take out*, or *Undo* right after). *Delete for good …* asks once more and then removes the folder; it only works for books that are in the bin. *Empty the bin …* deletes all of them: the question lists every book with its size and what the whole bin frees. The menu *Empty by itself after* (never, 7, 14, 30, 90 days; the setting `bin_days`, off by default) lets the bin delete what has been in it that long; the list says on which day each book goes. A book that is busy (scanning, a job waiting or running) can neither be put in the bin nor deleted from it.
- **Page overview**: the size of the pictures can be switched (S, M, L); the printed page number is a badge on each picture (colour = how sure), the place in the book stays in the bar below.
- **The bar at the bottom left** (what is running): on the desktop it can be dragged anywhere by its top line and made larger or smaller at every edge and corner; made narrow, it shows one ring per task (the number is the whole task, the arc the step that runs now). The small arrow folds it to a pill that docks at any edge of the window; a click unfolds it. Place and size are remembered.
- **Storage** (menu *Storage*, or under *Settings*): how much space every book takes, split into what is kept (raw pictures, database, finished files, backups), what can be made again (work files and diagnostics) and the rest. A book opens up into its folders and files; the work files can be cleared one by one (*Clear*) or all at once (*Clear temporary files*). The card *Free up space* does this for many books and disks at once and shows beforehand how much room it gives and what each kind of file is for (see [settings.md](settings.md#free-up-space)). Names of the raw pictures in the folder `pages/` are hard links and count as no space. A small size shows on the book cards and in the export view.
- **Books and files on other disks** (*Storage*, card *Where books are stored*): two choices for all books, where new books go and where finished files go. Connected drives are offered by themselves; a drive that has a folder `Scans` (or `scans`) comes first and that folder is used, on any other drive it is made when you choose the drive. Backup drives are left out. The finished files of a book lie in `Scans/_exports/<book>`; files that are already there move along with the next export of their book. Work files can have a place of their own too; all three are also settings, for all books and for each one (see [settings.md](settings.md#where-things-lie)). The folder button of a book (*Move...*) moves its photos and work files, its finished files, or both, each to its own disk: everything is copied, compared by checksum, and only then deleted at the old place. When a disk is not connected, jbs says so and writes nowhere else.
- **Backups** (*Settings > Backups*): the folder, how many states stay and for how long. Below it, for this book its states with *Bring back...* and *Check now*, for all books how old each backup is and the books that exist only there (see [settings.md](settings.md#backups)).
- **Queue** (top tab) has four views:
  - **Line:** what runs and what waits, in which order, with the time left for all of them added up and the time of day it should be done. Waiting tasks move to the front, up or down; every task can be paused or cancelled, or all at once (*Pause all*). Below, the last finished tasks. One task runs at a time, with a few seconds between two exports; the line is remembered over a restart (see below). A right click on a task, or its button **⋯**, offers more: see [Run a task again, differently](#run-a-task-again-differently). The number on the tab counts what runs or waits.
  - **Batch:** several books one after another. On the left the books to put in (never exported first, then those whose files are behind; every book shows how long it will take about), on the right what to do with them: create PDFs, process only or check, *only what is out of date*, *recompute everything*, *read the text again*, OCR on or off, which PDFs. The presets of the export view (*Archive*, *Reading on screen*, *Phone*, *Text only*, your own) are on top: the chosen one is written into every ticked book when the batch is put into the line; *as set in each book* leaves the books alone. *Put into the queue* shows the line afterwards.
  - **Done:** everything that ran since jbs started, newest first, with the time it took and what it made (pages, files, size, problems found when the files were opened again) or why it failed. *Run again* starts the same task once more, *Run next* puts it first in the line, *Show* opens the book, **⋯** has the rest.
  - **Open in all books:** what is still open in every book (pages to scan, findings, files that are behind), with *Export all books that are behind*. The same list for the open book alone is **Still open** under *Book*.
- **Unfinished work:** what was waiting or running when jbs ended (an export, a check) is remembered. At the next start the bar says *Unfinished from last time*; *Continue* starts it again in the old order, *Forget* drops it. Nothing starts by itself.
- **Settings:** for this book or for all books. Type in the search box to find a setting by name, explanation or key; the topics on the left jump to a group and show how many settings match. A blue bar marks a setting that was changed, a small word says whether it counts for this book or for all books, and the arrow takes it back. The first topic, *Profile* (one book), lists every profile with what it does. The last topic, *Appearance*, holds the look of this browser (colour mode, style, progress rings).

Sound and speech come from the browser (`sound`, `speech`). Everything is also available through the [API](api.md).

## Keyboard and command palette

Press **Ctrl/Cmd + K** anywhere to open the command palette: type a few letters of a view, a project, a command (check the pages, export, report a problem, switch language) or a page number and press Enter. The commands you used last come first. **?** shows the keyboard shortcuts. The address in the browser always names the project, the view and the open page, so you can bookmark it or follow a link to one page.

Moving or trashing a page asks no question: a message with **Undo** appears for a few seconds. **Report a problem** in the footer writes a diagnostic package without the book and opens a prefilled GitHub issue.

## Keyboard everywhere, reports on paper

Everything that can be clicked can be reached with Tab and opened with Enter or Space: the buttons, the book cards, the covers in the library and the pages in the page grid. In the page grid only one page is a Tab stop (a book may have hundreds); the arrow keys, Home and End move between the pages. A window takes the focus when it opens, keeps Tab inside and gives the focus back where it came from when it closes. *Skip to the content* is the first Tab stop of every page. On a narrow screen tables with a header row read as cards, one per row, each value with the name of its column.

Under the file list of the Export view, *Print the quality report* and *Print the summary* open the written report as a sheet laid out for paper (A4, tables that do not break across pages) and start the print dialog; the card *Check of the written files* has its own print button.

## Like an app

**Continuing a book.** Opening the scan view of a book that already has pages shows the card *Continue scanning* until the first capture of the visit: the last two captures as pictures, "Lay the book open after printed page N", when the book was scanned last and how many captures that session took, missing page numbers, open findings, and the reminder to keep the set-up of the last session (scanner height, lamp, mat). The button **Where was I?** brings the card back at any time. The strip of captures also shows the last captures of earlier sessions, paler, behind the new ones.

On a desktop window the scan view is exactly one screen: the camera stays where it is, and only the messages scroll. A capture flashes on the camera, the page count steps up and, with the length of the book set, a line shows how far you are. While a scan runs the screen is kept on, and the tab title (and the icon of an installed app) carry the page count. **F** switches to full screen.

jbs can be installed with its own window and icon: in Chrome or Edge with **Install** in the address bar, in Safari with **File > Add to Dock**. The program still has to be started with `jbs start`.

## Going through the findings while the book is here

When a scan stands and something was noticed, the scan view offers **Go through them**: one flagged capture after another, large, with **G** it is fine, **X** retake, **right arrow** later. The last printed page number beside the count can be clicked to correct it, and a page window has **Insert pages after this**.

## In the page editor

Click an area to select it: the arrow keys move it (with Shift further), **Del** removes it. Hold the right mouse button for [the ring of tools](#the-ring-of-tools). **Ctrl/Cmd + wheel** zooms around the pointer, **space** and dragging moves the zoomed page. The erase, picture and crop areas of a page can be taken over to the following pages, the same side, every other page or all of them; **Ctrl/Cmd + Z** takes that back too.

## Cozy or clean

The menu at the top right offers two styles. **Cozy** (the default) looks like paper. **Clean** drops all paper texture; in light it is plain white without the warm tint, dark keeps its colours. Light, dark or automatic is chosen apart.

**The three looks over the live picture** are chosen on the picture, top right:

- **Coloured** tints the book and what lies on it, and names only what covers print.
- **HUD** names everything it found: both pages with their size and about how many lines of print it sees, the tilt of the gutter, every hand and object with its size and whether it is at the edge, on the page or over print. The line at the foot gives the resolution, brightness, movement and number of objects. Sizes and dpi need a mat with a centimetre grid that can be seen beside the book.
- **Minimal** draws thin lines only.

**The moment of the capture:** the picture stands still for a third to half a second with its outlines, in the colour of "saved", and a quiet light runs along its rim; then the live picture returns.

**The pages beside the camera** appear at once as the photo, turn soft while they are straightened, and become the finished page. Reading the text happens beside it: a page that takes long to read does not hold up the pictures of the next ones.

**A closed book** is recognised by itself between open pages: the outline follows its four sides, whatever its colour, and there is no gutter. The HUD then names the cover with its approximate size (it lies higher than the mat, so it measures about a tenth too large), how far it is turned, and what is at it: hands, clamps and other things, and reflections of the lamp that hide print. If the cover or the spine reaches out of the picture, all looks except *Minimal* say so. Two cases need the kind *Book cover* chosen first: a cover as black as the mat, and books scanned as single sheets, where a coloured sheet and a cover look alike.

**The four small menus under the picture** hold what is set now and then; each shows its state, and one that differs from the plain case is marked blue:

| Menu | What is in it |
| --- | --- |
| **Kind** | page, glossy page, book cover, book spine, flap with text, fold-out; burst mode; new document |
| **Place** | append at the end, insert after a position, replace a page; the last capture |
| **Display** | what is drawn on the picture, camera picture on or off, monitor, read along |
| **Set-up** | light, test picture, sound, computing in the background |

They open upwards over the picture, so Autoscan and Capture are never covered; Escape or a click beside them closes them. The line to their right says the most pressing thing (disk space, light, how the book lies).

## Pedal or remote

Page-turner pedals and presenter remotes are keyboards to the computer. In the scan view **PgDn** or **Enter** captures and **PgUp** (or **R**) takes the last page again, so a pedal in that mode works without any setting up; other keys can be taught under the menu at the top right > **Companion and pedal …** (tab *Pedal and keys*; the tab *Phone* sets up the phone remote, see [companion.md](companion.md)). In the page editor **Ctrl/Cmd + Z** takes back the last change to an area or note.

## Working through the findings

The Check view is an inbox. It counts the open findings, **Next problem** (or the key **N**, **Shift+N** for the one before) opens the page of the next one, and **D** in the page window ticks off everything found on that page and moves on. Done findings are hidden (tick "show done" to see them) and no longer counted in the badge; nothing is deleted, and a new check does not bring them back unless the finding is new. The ticks are kept in the browser, per project.

## Sorting through the pages

Open a page in the Pages view and sort like photos in a photo library: **P** keeps it, **X** marks it for retaking, **U** clears the mark - and the next page opens by itself. The filter **Retake** shows only the marked pages, and the grid names the mark on each card. A mark only sorts: it changes no picture and does not make the page be processed again. Retaking a page (Rescan) replaces it; the mark stays with the old capture. "Make this page again" in the page dialog forgets what was made of that page (straightening, rendering, text) and makes it anew from the raw picture, without a new shot (the same as `jbs redo <book> --pages N --from geometry`).

## The page editor

jbs has a complete image editor for book pages built in: erase, paint over spots, crop, recolour, set words anew in the letters of the book, black out, straighten corners, tilt, brightness, contrast, black point, and a list of everything done, like layers. It works without touching the photograph: an edit is kept as data beside the raw picture (what, where, which value) and applied each time the page is made, so it can be changed or taken back at any time, also months later. The one exception is [Black out for good](privacy.md#blacking-out-for-good), which is meant to be final. For what lies outside a book page, such as free painting or photo montage, use a picture program.

Every edit leaves a trace:

- **Edit log:** `edits.jsonl` in the project folder gets one line per change, with date and time, page, kind of edit, the value before and after. It starts with the first edit made since this version.
- **PDF metadata:** the PDFs name the pages whose content was edited by hand (`EditedByHand`) and those where the program filled in an area behind a finger or a clamp (`Retouched`).
- **Quality report and processing record:** the report lists the same pages; the record (Export > More files, `protocol`) holds the values of every page and the edit log.

If you want pages without any of this, export an [unaltered photo scan](export.md#unaltered-photo-scan).

**Edit page** (key **M** in the page window) opens one page with its tools: **H** highlight, **N** note, **S** black out (done on the straightened page, gone from picture and text in every export), **R** erase, **B** picture area, **C** keep only an area. Every area is drawn at once as it will look. Drag an area to move it, drag its corner to resize it, remove it in the list beside the page. **−** and **+** make a single page darker or lighter, **Z** zooms in. **G** renders this one page as it will be exported (the book must have been processed once), **Enter** approves it and opens the next. The raw pictures are never changed.

### The Editor view

**Book > Editor** is a view of its own next to Pages and Read: a strip of the pages along the left edge (small pictures in book order, a dot where findings wait; click one to open it), the page in the middle, the tools on the right. Everything fits one screen. *Edit page* in the page window opens the page here; the address `#view=edit&page=12` goes straight to a page. Leaving the view makes blacking out final, as closing the old window did.

### The ring of tools

Hold the **right mouse button** on the page and the tools stand in a circle around the pointer. Move onto one and let go: that tool is in your hand. The direction is enough, so after a while a quick flick does it without looking. Letting go in the middle changes nothing.

| Circle | What it holds |
|---|---|
| **Outer** | the ten tools of the toolbox |
| **Inner** | what a **short right click** does from now on: open the menu (as delivered), the tool used before, undo, delete what lies there, preview on and off, zoom in and out, pick a colour, next highlight colour |

The line under the toolbox names the present choice; a click on it opens the ring too. The choice is kept in the browser.

Other ways to the ring: hold **Alt** (Option) for a moment, press **W** (the ring then stays: arrow keys, Enter, Esc or the letter of a tool), or rest a finger on the page; on a touch screen the inner circle acts at once. Shift is left to selecting several areas. The **middle mouse button** moves the zoomed page.

The menu of the editor offers what fits the place: for an area its colour, note, order, *Show or hide* and *Delete*; for a word *Edit this word*, the line or the paragraph; and always preview, undo, the tools, the page and its pictures.

### Changes on this page

The panel at the lower right lists everything that was done to the open page, like the layers of a picture program: highlights and notes, blacked-out, erased, picture and recoloured areas, spots, corners, corrected words, brightness, tilt and the like. What lies on top stands on top; each row shows a small cut-out of the place.

- **Click** a row: it is selected, and marked on the page with its tool in hand, ready to be moved or resized. **Shift** takes all rows between, **Ctrl/Cmd** one more, **Ctrl/Cmd+A** all.
- **Right click** (or a long press): edit, duplicate, colour, to the front or back, show or hide, select all of this kind, delete. The buttons below the list do the same for what is selected.
- **Double click** or **Enter** edits a note, a corrected word or a colour in the row. **D** duplicates, **Del** deletes; one *Undo* brings back everything that was deleted together.
- **Drag** a row to change the order among areas of the same kind.
- The **eye** hides an area while you work; the finished files are not touched by it.

### More in the page editor

The tools are a small toolbox of two rows (the name and key are in the tooltip, the key is also printed on the icon). First row, write and clean: highlight **H**, note **N**, text **T**, black out **S**, erase **R**, spot **P**, crop **C**. Second row, colour and page: recolour **F**, picture area **B**, corners **E**. Below it are the options of the tool, sliders for brightness, tilt, contrast and black point (double click: back to 0) and the list of areas. Turning and zoom are above the page.

- **Text (T):** every recognised word is a box. Click one to correct it (Enter stores the correction, Tab jumps to the next doubtful word, Esc cancels). **Ctrl+Enter** sets the new word into the picture instead: either with letters cut from other words of the same page (the look of the book) or in the closest shipped font; it sits on the baseline of its line, with the size and ink of the line. Pages with such words are named in the report and in the PDF metadata, the raw picture is untouched. **Shift+click** opens the whole line as one field (same number of words). *Replace in the whole book* searches and replaces words over all pages; it shows how many words it finds first.
- **Black out (S), the same in the whole book:** after an area is blacked out jbs looks for the same words in the rest of the book (a name, an address, a sentence that comes back; line breaks, hyphens and a misread letter do not matter). *Find the picture too* looks for a stamp, a sticker or a sign, also when it stands askew, sideways or a little larger or fainter (up to a minute for a large book). Or type names and addresses, one per line. *Compare* opens a window with the original on top and every place found below it: what is the same is ticked, what is only similar is not, single lines of an address are listed on their own. Only what is ticked is blacked out, and **Undo** takes exactly these places back. With the **eraser** in hand the same search erases instead, for example a stamp or a scribbled name on every page; pages that were never finished are left alone, and the message says how many.
- **Recolour (F):** drag an area. *Aa* gives text and lines the colour (the soft edges stay soft), the picture button turns pictures to the hue, the arrows swap one colour for another (pick it with Alt+click on the page or the dropper). The swap can be done on every page of the book at once, for example all red headings.
- **Image:** sliders for tilt (degrees), contrast and black point (double-click resets). **Spot** paints over a stain with the paper around it. **Corners** lets you drag the four corners onto the real corners of the page.
- **Handling:** Ctrl/Cmd + wheel or two fingers zoom, two fingers also move the page; **Shift+click** adds areas to a selection that moves and deletes together; the eye in the list shows or hides an area while you work.
- **Paragraph (Alt+click in the Text tool):** the whole paragraph becomes one text. Words can be changed, taken out and added; the text flows through the lines of the page, so the paragraph can get shorter or longer. Ctrl+Enter saves. The picture stays as it is; the text layer, the full text and the search follow at the next export.
- **Layer order:** where several areas of one kind lie on each other (recolour, erase, picture area, spots), the arrows in the list bring one forward or send it back; the later one lies on top.
- **Live colours:** recolour areas show their result at once on the page - text colour, hue of pictures and colour swaps.
- **Before / after:** after *Make preview* the button *Before / after* lays the page as it was rendered before your changes over the preview; drag the line to compare.
- **Keys:** the **?** button in the head (or the key **?**) shows every key of the editor on one small sheet; the list of all shortcuts shows the same keys. Recolour areas that give text a colour show the colour at once, before the next preview.

## Sorting by page numbers

**Sort by page numbers** in the Pages view puts captures that were taken out of order where their printed numbers belong. Only the order changes, nothing is computed again; it needs numbers on enough of the captures, and covers stay where they are.

## Correcting the text by hand

Open a page and choose **Text**: the page on the left, what jbs read on the right as it flows into the files (headings, footnotes and head lines look different, words divided at the end of a line are in one piece). Pointing at a word on one side marks it on the other. The bar on top shows one word enlarged with its line and starts with the first word the recognition was unsure of:

- **Enter** saves what is in the field and goes to the next unsure word, **Tab** says *Right as it is* and goes on, **Shift + Tab** goes back. Any other word is corrected by clicking it, on either side.
- Tick *a name* to make the automatic correction leave that word alone from now on.
- Doubtful words are orange, corrected ones green. The bar counts both. *Right as it is* is remembered for as long as the page is open.
- *Copy the text* puts the text of the page on the clipboard.
- The arrows at the top left open the next page in the same view, so a chapter can be proof-read in one go.

Corrections are kept in the project (`corrections.json`, not in the cache) and used by the next export: the searchable layer of the PDFs, the full text, the EPUB and the folder to hand on all follow. A correction stays with its word: when a page is read again, or a word before it was blacked out, jbs finds it by the word and its neighbours. Where the word is gone the correction waits and changes nothing else.

**Second opinion:** this button reads the page's black-and-white picture once more with Tesseract and marks, in purple, the words the two readings do not agree on; they join the unsure words, and the other reading is offered beside the field. It is a good way to find real mistakes quickly. It needs the page to have been exported once, and takes a few seconds per page. `./jbs reread <project>` does it for the whole book and lists the pages with the most disagreements, so you know where to look first.

**Compare** shows the camera picture beside the finished page. Under *Paper clean-up* the same page is shown with and without it: choose the strength, drag the line. These pictures are made when you ask for them, which takes some seconds, longer while an export runs.

## Keyboard in the page grid and the page window

In the Pages view the **arrow keys** move through the pages, **Home**/**End** jump to the first and last, **Enter** opens the marked page. In the page window the letters choose the picture: **E** the dewarped page, **R** the raw picture, **C** compare, **T** text, **A** analysis; **P**, **X**, **U** sort, **N** and **D** go through the findings, the arrows turn the page, **Esc** closes. **?** (or the menu at the top right > Keyboard shortcuts) lists all keys by place, **Ctrl/Cmd + K** opens the command palette.

**Ctrl/Cmd + Z** takes back the last move or delete (the message with *Undo* does the same; up to twenty steps).

**Calm view:** press **L** (outside text fields) to hide the bars at the top and bottom while you judge pages; press it again to bring them back. The interface names its landmarks, dialogs and messages for screen readers (navigation with the current page marked, dialogs, status messages); it has not yet been tested with a screen reader.

The Export view starts with a short **Before you start** card: how many pages become which files, about how much room they take, how much disk is free and how many findings are still open.

## Taking a setting over to other pages

Set the mode and type of one page right (the first double page, a run of pictures), then choose under **Take mode and type over to** whether the same goes to *this and all following pages*, *every other page from here*, *the same side from here on* or *all pages*, and press **Apply to these**. Pages can still be changed one by one afterwards. In the terminal: `./jbs apply <project> <position> --scope following|every_other|same_side|all|selection --fields mode,type`. Cut and brightness are book-wide anyway (`crop_to`, the evening-out settings), so they need no copying.



## Menus on the right mouse button

Almost everything has a menu of its own: books, tabs, pages, captures beside the camera, pictures, findings, tasks, finished files, settings, messages, the free space, the sheet in the reader, and the empty space of every view. It opens with

- a **right click**,
- a **long press** on a touch screen,
- **Shift+F10** or the menu key for whatever has the focus,
- the button **⋯** where there is one.

In the menu the arrow keys move, a letter jumps to an entry, Enter chooses, Esc closes. An entry with **›** opens a further list. What is not possible now is grey, and its tooltip says why where that is not plain. The menu never holds the only way to something: everything important also has its button. **Shift + right click** shows the menu of the browser; text fields always keep it.

Some of what is there:

| On | Among other things |
|---|---|
| a **book** | open elsewhere, create PDFs, *Export differently*, *Finished files*, check, back up, reading status, series and tags, move, bin |
| a **page** | edit, read, retake, insert after it, number, type, mode, turn, move, make again, copy its text or a link |
| **several pages** (*Select* first) | sort, mode, type, make again for all of them, stitch, delete |
| a **finished file** | open, download, copy to another folder or disk, show in the file manager |
| a **finding** | show it, retake, tick off, tick off all of its kind, do not show this kind again |
| a **setting** | copy its value, take it back, the same for all books, copy it for the command line |

*Show in the file manager* opens the folder in the Finder, the Explorer or the file manager of Linux, on the computer jbs runs on.

### Run a task again, differently

A finished, failed or waiting export offers *Run again differently* (a waiting one: *Change this task*, it keeps its place if it was next). Each entry is one change against what was set, and starts at once:

- *Only the PDFs*, *Only the text files*, *Other PDFs* (tick colour, gray, black and white ...), *Trial: 10 pages*;
- *With check*, *Read the text again*, *Recompute everything*;
- ***Export and copy to***: the folders jbs knows with their free space, connected drives, or any folder you choose. The finished files are written as always and then copied into `<folder>/<book>`, this one time. The setting for a second copy of every export stays as it is.

A click on a finished PDF opens it in the PDF program of your computer. The PDF viewers built into browsers unpack several whole pages at once and can stand still over a book at full resolution; *Open in the browser* in the menu of the file (or a click with Ctrl or ⌘ held down) still shows it in a tab.

To copy finished files without a new export: *Finished files > Copy to*. jbs remembers in the book where it put copies, because blacking out removes them too ([Privacy](privacy.md#blacking-out)).

## Turning pages in the reader

The pages next to the open one are kept ready, so both pages of a spread appear together. How a turn looks follows the style (Settings > Style):

- **Cozy:** the leaf bends over the spine like paper, with light and shade. Its outer edge lifts a little under the mouse.
- **Clean:** the pages slide straight to the side.

Turn with the arrow keys, the buttons, a click on the outer edge of the page, or by **pulling the outer edge** with the mouse: let go early and the page falls back. On a touch screen swipe anywhere on the page. The text stays free to be selected. Holding an arrow key leafs through at once, and with "reduce motion" in the system settings the pages change without a movement.

## Bookmarks and marks

- **Bookmark:** the ribbon at the top of a page (or the key **B**).
- **Mark words:** select them on the page and pick one of four colours in the small bar; it also takes a note. A click on marked words opens the bar again.
- **Marks** in the Read bar lists them all in the order of the book; a click turns to the page. Whatever you take away can be brought back with *Undo*.

The [jbs Companion](companion.md#bookmarks-and-marks) on the phone sets and shows the same ones. They are kept with the book (`reading.json`), follow their words when a page is straightened or read again, and are not put into the finished files. To write something into the PDF, use highlights and notes in [the page editor](#the-page-editor).

## Pictures in the reader

In the Read view every picture that the export found (photos, drawings, diagrams), and every table and formula, is a button over the page: a click enlarges it in a full-screen view. Wheel or pinch zooms, dragging moves, a double click goes to full size and back, **Fit** and **1:1** do the same, the arrow keys (or the buttons) go to the previous and next picture of the book, **Go to the page** returns to it, Esc closes. The caption and the book's own number ("Abb. 3") stand above and below. The pictures are the files of `<book>_figures/`, so the finished export is needed once.

**All pictures** in the Read bar (under **⋯**) opens a grid of every picture, table and formula of the book, with a filter by kind; a click enlarges one.

**Contents** in the Read bar lists the headings of the book (found by the last export) with their printed page; a click turns to that page. At the right of each line: *higher / lower level* and *this is no heading* (shown struck through, with a way back); *Back to what was found* forgets all corrections. The corrections are kept in the book (`heading_edits.json`) and the next export writes the full text, the EPUB and the PDF bookmarks that way. `jbs headings` prints the same list and takes the same corrections.

**Find** in the Read bar searches the whole book (page text, table cells, LaTeX of formulas), marks the hits on the pages and jumps from hit to hit with the arrows (Enter again goes on, Shift+Enter goes back).

**Magnifier** in the Read bar (or the key **L**) puts a round glass over the page that follows the mouse and shows the page in a larger size; on a touch screen press and hold. In the enlarged view of a table **CSV** downloads it, of a formula **Copy LaTeX** copies the LaTeX (when an engine has read it, see [science.md](science.md)).

In the enlarged view of a table **Correct the table** opens its cells as a grid (add or delete rows, add columns). The correction is kept with the book (`table_edits.json`), shown in the CSV at once and put on the table at that place at every later export; the files are renewed with the next export.

In the language list all languages but English and German carry the note **beta**: no native speaker has read them through yet. Corrections are welcome (a language file is `bookscan/web/lang/<code>.json`; `"beta": true` in its `_meta` shows the note and is taken out once it was read through).

## Typography

jbs treats the typeface of the interface as a personal preference with a sensible default.

| Choice | Typeface | For whom |
|---|---|---|
| **System** (default) | The interface font of your computer: San Francisco on macOS, Segoe UI on Windows, Liberation Sans or DejaVu Sans on Linux | Everyone who works on one computer. It needs no setting, looks native, loads instantly and follows the system's own text rendering. |
| **Inter** | Inter 4 (variable font) | People who work on several systems and want one identical interface everywhere. Neutral, very legible at small sizes. |
| **Source Sans** | Source Sans 3 (variable font) | The same, with a more humanist, slightly narrower design; a good choice for long sessions with dense lists. |

Choose it in the menu (top right) under **Font**. The choice is stored per browser, so it can differ between your computers: pick the same font once on each of them and the interface looks the same. Nothing else changes: layout, sizes and colours stay as they are.

What does not depend on the choice: the wordmark and the headings are always set in **Libertinus Serif**, so the brand looks the same for everybody, and the monospaced terminal view uses the system's monospaced font.

All bundled fonts are free software under the SIL Open Font License 1.1, which allows them to be shipped with an AGPL program; their licence texts are in `bookscan/fonts/`. The two optional interface fonts are not part of a plain checkout of the repository. Fetch them once with:

```sh
python3 scripts/fetch_fonts.py --ui          # Inter and Source Sans 3 into bookscan/fonts/ui/, with their licences
python3 scripts/fetch_fonts.py --ui --check  # say what is there
```

Until they are fetched the two buttons are disabled and say how to get the fonts; the system font keeps working. Details and the licence policy are in [Development](development.md#fonts-and-licences).

