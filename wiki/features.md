# Features

**Your books, searchable. On your machine.** Put a book under a webcam scanner, turn the pages, get searchable PDFs and an EPUB.
Everything runs on your computer: no cloud, no account, no subscription.

> **New here?** Read [Your first book](#your-first-book) first. Ten minutes of preparation save most rescans.

## One book or a whole shelf

jansbookscanner is meant for both: someone who scans **one book or one huge document once**, and someone who digitises **many books, days in a row, or large stacks of receipts and bookkeeping papers**. See [One-off or long-running](workflows.md).

## At a glance

| | What you get | Read more |
|---|---|---|
| **Scan at your own pace** | Page turns are detected, the best of several frames is kept, a page already taken is recognised, and it waits while a hand covers text. Or capture by key, a USB pedal or a knock on the table. | [Scanning](scanning.md) |
| **It knows which page it is** | Every capture is recognised by its content, wherever it lies in the book: so paging back and forth is meant not to create duplicates, a better shot replaces an older one, covers and pictures without text count too. | [Scanning](scanning.md#which-page-is-this) |
| **Corrections while you scan** | Every capture is dewarped and read in the background. A bar says "please retake page 12" with a thumbnail while the book still lies open at that spot. | [Scanning](scanning.md#work-while-scanning) |
| **Pages that look printed** | Gutter found, curved pages flattened, shadows and lamp spots removed, a calm layout where nothing jumps when you flip through. | [Processing](processing.md) |
| **Clean edges** | Fingers and other things at the page edge are removed from the picture and the paper structure is rebuilt. This is a convenience, not a reason to put anything on a book: see [Handling books with care](care-of-books.md). The program is built to leave letters alone; check the pages that matter. | [Processing](processing.md) |
| **Real page numbers** | Numbers follow from the whole sequence: unnumbered plates count, misreads are repaired, a skipped page is reported at once. | [Export](export.md) |
| **Special pages** | Book cover and spine, text on jacket flaps, fold-out maps over several pages (joined from several shots, numbered as figures), glossy pages (second shot against reflections), posters, pictures across the fold. | [Page modes](page-modes.md) |
| **Knows the book** | Title, subtitle, all authors and other people with their role, publisher, year, edition and ISBN (barcode or imprint, check digit verified) are offered with one click, each with the scan it was read from. Letters and contracts have fields of their own. | [Export](export.md#details-of-the-book) |
| **Scientific books** | Sideways tables and charts are turned upright; tables with rules become rows and columns (Markdown, CSV, EPUB); formulas are pictured, or LaTeX with an engine of your choice. | [Science](science.md) |
| **Three searchable PDFs** | Colour, gray and black/white with a text layer, identical metadata, page labels and bookmarks. | [Export](export.md) |
| **Clickable contents** | The table of contents is found and linked, with or without page numbers. | [Export](export.md#table-of-contents) |
| **Full text and EPUB** (beta) | Paragraphs instead of lines, hyphenation resolved, joined across pages. Search all your books with one command. | [Command line](command-line.md) |
| **Page editor** | Highlight, note, black out, erase, picture and crop areas, brightness, contrast, tilt and corners per page; correct words, set words into the picture in the look of the book, recolour text, pictures or one colour over the whole book; drawn as they will look, with a one-page preview and approve-and-next. Hold the right mouse button and the tools stand around the pointer. | [Web UI](web-ui.md#the-page-editor) |
| **Menus where you are** | A right click (or a long press) on almost everything offers what fits: run an export again differently, copy finished files to another disk, change several pages at once. | [Web UI](web-ui.md#menus-on-the-right-mouse-button) |
| **Nothing thrown away** | Pictures the automatic mode did not take are kept and looked at again on every export. | [Scanning](scanning.md#which-page-is-this) |
| **Self-check** | Findings for crooked, covered, missing, duplicate, swapped and badly lit pages, each with a suggestion and a one-click rescan. | [Checks](checks.md) |
| **Built for long books** | Scan in sessions over days. The computer stays awake, the disk is watched, the database is backed up, finished work is kept between exports. | [Practical tips](tips.md#long-books-and-several-sessions) |
| **Private by design** | Your books stay on your computer unless you send them. The raw images are not changed (except by **Black out for good**), so every step can be repeated. | [Overview](overview.md) |

## Loose sheets and documents

A book is the demanding case: long, scanned over several sittings, with every page present. A case file, a thesis with
appendices or a bundle of minutes needs the same: continuing later, recognising pages by their content, watching for
gaps, keeping the originals and checksums.

Choose the profile `sheet` (`./jbs new <name> --profile sheet`, or **Loose sheets** in the web UI): every capture is one
page, there is no gutter. Each sheet is straightened, cleaned and read (OCR); the export gives the same searchable PDFs
and full text as for a book. For a sheet larger than the camera's view, take several overlapping captures and stitch them
(see [Page modes](page-modes.md)).

| For exact work today | |
|---|---|
| **Originals stay** | Raw pictures stay as taken (except by **Black out for good**); every result can be made again. |
| **Traceable** | `jbs provenance` writes checksums of the raw pictures and the exported files. |
| **True size** | The page size follows from the field of view of the camera (`field_width_mm`); what lies around the book plays no part. |

Not yet there: a measured straightness and size error, front/back ordering and very long originals. The accuracy on A4
sheets has not been measured yet.

## Your first book

1. **Check the set-up** (5 minutes): `./jbs doctor`, a dark matte surface, two lamps, a cradle or soft wedges (no clamps, no pressing: [Handling books with care](care-of-books.md)).
   See [Practical tips](tips.md).
2. **Scan four pages as a test**: light indicator green? Gutter in the middle? Open **Check**, then scan the rest.
   See the [Quickstart](quickstart.md).
3. **Watch the retake bar** while you scan and fix problems right away, while the book is still open.
4. **Check before you export**: the [self-check](checks.md) lists what is worth a second look.
5. **Export**: PDFs, full text, EPUB and a quality report. See [Export](export.md).
6. **Something odd?** The table "When something looks wrong" in [Practical tips](tips.md#when-something-looks-wrong) names
   the usual causes.

## What it does, in detail

### Scanning
- **Auto mode**: turn the page, hold still for a second, done. The program waits for a calm picture and says so when a
  hand is in view. **Manual mode**: space bar, button or USB pedal.
- **Light assistant**: a lamp sign (all right, look at it, act) with advice, a warning when the light changes between captures.
- **Voice and sound**: page numbers or short instructions aloud, only serious findings announced, one switch silences
  everything. A full-screen **Monitor** shows a big counter you can read from a distance.
- **Insert, replace, continue**: add pages after any position, retake one page, pick up a book days later. The start of
  every session tells you where the book stands.
- **Early hints**: the book creeps across the table, something covers a page number, the light changed. You hear it before
  you have turned ten more pages.
- **Hands are welcome**: a hand that holds the book at its edge or lies on the mat does not stop the capture; only a hand that covers text does. For covers and spines a holding hand is always fine.
- **Live overlay in three styles** (coloured, HUD, minimal): book outline, gutter line and detected objects, switchable above the live view. The outline follows the curved edges and rounded corners of the pages; a hand or a sleeve over the edge is bridged and does not pull it along.
- **Session timeline**: the Check view lists what the scan did, including every refusal with its reason.
- **Camera choice**: any scanner or camera that shows up as a webcam. See [Settings](settings.md).

### Pages and picture quality
- Gutter detection from the outline of the book, dewarping of curved pages, shadow and lamp-spot correction.
- Output at 400 dpi (colour, gray) and 600 dpi (black/white) with denoising and sharpening, at the size of the page.
- Book-wide stable layout: the text box stays where it is from page to page.

### Special cases
- **Covers and spine**, **glossy pages** with a second shot against reflections, **maps and posters** from several shots,
  **double-page pictures**. See [Page modes](page-modes.md).

### Text and structure
- OCR with Tesseract (German and English unless you set another language), a second attempt for uncertain pages, corrections from the vocabulary of the book.
- Page labels in the PDF, bookmarks for chapters, clickable table of contents, ISBN suggestion, EPUB.

### Checks and control
- **Check and repair** (a button in the page overview and the export view, `jbs repair`): doubles, page numbers that are no numbers or count on from a wrong one, stitches to pages that are gone, covers and spines judged by an old rule, and a wrong order are listed with what would change. What is sure is ticked; the rest waits for you; with the setting `repair_mode` = `ask` nothing happens without a tick. Every run can be taken back.
- The printed page number sits as a **badge** on each picture of the page overview (blue = read, blue ring = by hand, yellow = counted from the neighbours, yellow with ? = a guess, grey = none); the place in the book stays in the bar below. Pages where a hand at the edge was removed say so. The overview comes in three sizes (S, M, L).
- The scan counter shows the captures big and the pages found and read quietly beside it.
- **jbs Companion:** the phone is the remote control while you scan (hold the last picture to see its straightened pages; a second look with large buttons), and beside it a library to read in: swipe to turn, zoom, search, text in your size. The books stay on the computer ([how](companion.md#reading-on-the-phone)).
- **Bookmarks and marks:** a ribbon for a page, four colours and a note for words, set and found again on the computer and on the phone alike ([how](web-ui.md#bookmarks-and-marks)).
- **Before the book goes back:** the day, the part of the book you need, and a list of what is still open with a button for each line.
- Findings with suggestions, grouped by chapter in long books, with a filter and search in the web interface.
- Page grid with drag and drop, compare raw image and result, change page types and modes, edit page numbers.

### Power, speed and storage
- An export is **two groups that can be renewed on their own**: the PDFs and the text files (full text, contents, EPUB, tables ...). After a picture setting only the PDFs are behind; `jbs export --only pdf|text|stale` and buttons in the web interface renew just that. The job says how many PDF blocks it made again and how many it kept.
- The bar of a whole export is divided into the kinds of work (straightening, drawing, reading, tables and numbers, PDFs, extras), each with room of its own; the time left comes from
  what the steps really have to do in this book, at the pace of this computer, also when a step runs a second time for some pages.
- The **Queue** tab and `jbs export-all`: several books one after another, with options, estimates per book and the time left for all of them added up; waiting tasks can be moved, paused, changed and cancelled, a finished one can run again with one thing changed, and what was unfinished at the last end is offered again (*Continue*).
- Times left are shown the same in the browser and the terminal (step k of n, how far, time left, time of day it should be done).
- **Several disks**: books, work files and finished files can lie on different disks, for all books or for each one, a book or its files move to another disk with one click, checked file by file (`jbs places`). **Optimise performance** measures the disks and shares books, work files and finished files out among them ([how](settings.md#optimise-performance)).
- **Copies**: finished files can be copied to any folder or disk, after an export or later, without a new export.
- **Backups**: to a stick, another disk or any folder, for all books or for each one. When the drive is connected again the backup is brought up to date by itself; as many states as you like stay to go back to ([Backups](settings.md#backups)).
- **Free up space**: choose what goes and out of which books, across all disks, and see the room it gives and the time it costs before anything is deleted (`jbs clean --what`). Raw pictures of finished books can be deleted too, after two questions of their own.
- **Storage** (tab under *Settings*, `jbs storage`): space per book split into kept / can be made again / rest, openable down to folders and files, work files can be cleared piece by piece. Sizes show on the book cards.
- **Bin** for books (tab under *Start*, `jbs bin`): a book put there drops out of all lists, its folder stays where it is; take it out again, delete it for good (after a question), empty the whole bin (the question lists every book with what it frees), or let it empty itself after a number of days (setting `bin_days`, off by default).
- Work during scanning, so the export at the end only has to put things together. A **power saving mode** uses fewer
  worker processes on slow computers.
- Export a page range (`jbs export <project> --pages 1-100`), finished PDF blocks are kept between exports.
- About 10 MB per page for the whole project; a warning below 8 GB free, a clean stop below 1 GB.

## Works with

| | |
|---|---|
| **Scanners** | Tested with the CZUR ET13S; any camera that shows up as a webcam (experimental); other scanners and scanner apps via import - see [feedback](feedback.md) |
| **Systems** | macOS (tested), Linux and Windows (experimental, reports welcome) |
| **Languages** | Interface in 20 languages (all but English and German in beta); text recognition in every language Tesseract has data for: [Languages](languages.md) |
| **Browsers** | Firefox or Zen recommended; others should work |

## Where to go next

| I want to ... | Go to |
|---|---|
| tell me what works or not | [Compatibility and feedback](feedback.md) |
| use it for research | [Using it for research](research.md) |
| start right now | [Quickstart](quickstart.md) |
| avoid rescans | [Practical tips](tips.md) |
| understand the workflow | [Overview](overview.md) |
| know every command | [Command line](command-line.md) |
| learn the buttons | [Web interface](web-ui.md) |
| tune a setting | [Settings](settings.md) |
| understand a warning | [Checks](checks.md) |
| script it | [API](api.md) |
| help with code or translations | [Development](development.md) |
| **The project as one file** | `jbs pack` / Export > ⋯ > Save project as one file: raw pictures, corrections and notes with checksums; `jbs unpack` restores without overwriting. | [Export](export.md) |
| **The pictures of the book** | Every export also writes the pictures as files of their own, with their captions (`<name>_figures.md`). | [Export](export.md) |
| **Read and cite** | Book > Read: the pages as they are, text can be selected and copied with its source and page number, on request with a link that opens the finished PDF at this page. | [Web UI](web-ui.md) |
| **Black out** | Areas are overwritten in the page itself, before text recognition: nothing of them is in any export. Raw pictures stay with you. | [Export](export.md) |
| **Skipped pages at once** | While scanning, the page numbers are read from the camera picture; a jump is announced with a tone. | [Scanning](scanning.md) |
| **Nothing lost by a refusal** | Pictures the automatic mode did not take are kept and can be taken over at their place. | [Scanning](scanning.md) |
| **Risky pages only** | Pages > Check risky pages: raw picture beside the result, fine or retake with one key. | [Web UI](web-ui.md) |
| **Shelf labels** | Library > Print shelf labels: a QR code per book, opening it in the reader on this computer. | [Web UI](web-ui.md) |
| **Marked passages** | Export > Marked passages: highlighter strokes and coloured underlines as quotes with page numbers. Pencil is not found. | [Export](export.md) |
| **What matters first** | Check shows findings that may have cost something of the book first; other kinds can be folded away or hidden. Retakes run one after another. | [Checks](checks.md) |
| **Several documents at once** | Press **New document** while scanning, tick it on a page, or lay a printed separator sheet (`jbs separator`) between them: one PDF per document. | [Command line](command-line.md) |
| **True to the original** | Settings: stamps, notes and stickers stay; the program removes and fills in nothing. Edits by hand still apply. | [Settings](settings.md) |
| **Unaltered photo scan** | Export > Paper: only straightened, cropped, light, contrast and sharpness; no clean-up, no edits by hand. The files say so. | [Export](export.md#unaltered-photo-scan) |
| **Image editor** | Erase, spots, recolour, crop, words set anew, tone, corners, layers; the photograph stays untouched and every edit is logged. | [Web UI](web-ui.md#the-page-editor) |
| **No AI in the pictures** | Pages are calculated with fixed rules; nothing is generated or guessed into them. | [Processing](processing.md#no-ai-in-the-pictures) |
