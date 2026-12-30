# Settings

Two levels: for **all books** (`<Scans>/settings.json`) and for **one book**. A book's own value goes before the one for all books, that goes before the default in `bookscan/core/config.py`. In the **Settings** view each setting that differs from the default shows where its value comes from and has a reset arrow. On the command line: `jbs set <p> <key> <value>`, `--all` for all books, `--reset` to take a value back. Invalid values
are rejected.

| Key | Default | Effect |
|---|---|---|
| `camera_name` | ET13S | camera by name |
| `width`, `height` | 4608, 3456 | capture size (`0` = maximum) |
| `jpeg_quality` | 95 | raw image quality |
| `page_identity` | on | recognise pages by content: no duplicates, a better shot replaces an older one |
| `repeat_shots` | off | the automatic mode also photographs pages that are already in the book, and the better shot stays; off: it waits for a new page |
| `fulltext_page_marks` | off | also write the printed page visibly in the full text (`*[S. 114]*`), not only as a comment |
| `fulltext_emphasis` | on | italic and bold words (read from the shape of the print: leaning letters, thicker strokes than the rest of the page) are written as `*italic*` and `**bold**` in the full text |
| `fulltext_frontmatter`, `fulltext_chunks`, `fulltext_chapters`, `fulltext_html`, `fulltext_cite_keys` | on, on, off, off, off | the full-text Markdown starts with a YAML front matter; also write `<p>_chunks.jsonl` (one JSON line per paragraph); also one Markdown file per chapter; also one HTML file of the whole book; the visible page marks carry the BibTeX key of the book (`*[@Pantle2024, S. 114]*`, with `fulltext_page_marks`; Pandoc and Obsidian resolve them with the `.bib` file) |
| `multi_scan` | off | this book may have several separate scans (shown under one tab and one library entry; see [several-scans.md](several-scans.md)) |
| `drop_duplicates` | on | at export, pages photographed twice are made once: the sharper shot stays, the other goes to the bin (restorable with `jbs repair --undo`) |
| `orientation` | held | the path "jbs > book > view" for orientation: `short`, `long` (whole folder and group, page), `held` / `held_long` (only while Ctrl or Option is held), `off`; for all books or one book |
| `orientation_place` | tabbar | where the path is shown: `tabbar` (right in the tab bar) or `corner` (bottom left of each pane, also in a second book) |
| `repair_mode` | auto | check and repair: `auto` = what is sure is done by itself, `ask` = nothing without a question |
| `temp_in_scans` | off | short-lived work files of the text recognition and the PDF tools go into `.tmp` inside the Scans folder instead of the system temp folder (for all books; slower on a slow drive) |
| `bin_days` | 0 | the bin for books empties itself after this many days (0 = never; for all books) |
| `background`, `power_save`, `mute` | check, off, off | work while scanning (`off` = only at export), fewer workers, silence everything |
| `expected_pages` | 0 | printed length of the book (0 = unknown): the scan screen shows progress and time left |
| `scan_range` | empty | only this part of the book is the goal, in printed page numbers (`1-180, 200`): pages outside are never reported as missing (per book) |
| `return_by` | empty | the day the book goes back (`2027-01-31`): the start page counts the days (per book) |
| `layout` | double | `double` / `single` |
| `mode` | auto | `auto` / `manual` |
| `auto_shots`, `auto_shot_gap_s` | 3, 0.35 | best-of-N |
| `motion_on`, `motion_off`, `settle_s` | 6.0, 1.8, 0.8 | page-turn detection |
| `duplicate_thresh` | 3.0 | below this it is the same page |
| `shift_second_shot` | on | second capture for maps and posters |
| `glare_second_shot` | on | further captures against reflections |
| `auto_spine` | on | recognise a standing book as its spine |
| `knock_trigger`, `knock_ratio` | off, 6.0 | capture on a knock (needs ffmpeg) |
| `pedal_keys` | page_down, … | keys treated as pedal |
| `sound`, `speech` | on, off | feedback |
| `auto_check_after_scan` | on | check when a scan ends |
| `auto_export_after_scan` | off | after that check also create the files, once no page is missing, waits for its place or is marked for a retake |
| `auto_renew_files` | off | renew finished files by themselves once nothing was edited for five minutes: only the pages and the kind of files that are out of date, never while scanning; a book without finished files is left alone |
| `dpi`, `field_width_mm`, `focal_factor` | auto, 460, 0.85 | scale and dewarping |
| `skip_empty_pages` | on | completely empty pages are left out of the finished PDFs and the CBZ; a stamp, a dedication or a half title keeps a page. The book in jbs and the printed page numbers stay as they are. The preset *Archive* switches it off, unaltered photographs and documents keep every page |
| `volume_pages` | 0 | also write each PDF in parts of this many pages (`_t1`, `_t2` ...) beside the whole book |
| `auto_turn` | on | a capture lying upside down (single sheets: also sideways) is turned the right way up before processing |
| `pdfa` | off | also write PDF/A-2b copies of the exported PDFs (Ghostscript; the copies are not tagged) |
| `backup_dir` | empty (off) | folder for the backups: a stick, another disk or any folder; they lie there in `jbsbackup` (see [Backups](#backups)) |
| `backup_auto` | on | back up by itself when a book has changed and the folder is within reach |
| `backup_step` | `day` | how often a new state begins: `change`, `day` or `week`; what comes in between renews the last one |
| `backup_keep`, `backup_days` | 3, 0 | how many states stay (1 to 20), and for how many days at most (0 = no limit); the newest always stays |
| `backup_finished` | on | back up the finished files too, with the newest state only |
| `sheet_format` | off (auto for the document profile) | single sheets are straightened by their four corners; the PDF page is exactly A4, A5, A6 or Letter |
| `own_page_sizes` | on | fold-outs and maps keep their own size in the PDF; off shrinks them onto the page of the book (also a checkbox in Export) |
| `watermark` | standard | a small jbs mark at the foot of PDF pages: `standard` (books: imprint and last page; documents and short works: none), `every`, `off`; Export and Batch set it for all books ([Export](export.md#watermark)) |
| `keep_paper_tone`, `paper_texture` | off, on | paper appearance (with `keep_paper_tone` the natural tone is evened out over the book, within 10 %) |
| `match_pages` | on | evens out the whole book: a stretch scanned in other light (new day, other lamp) gets its own black point instead of being dragged along by the rest |
| `workers` | 0 | processes; 0 = by cores and memory |
| `out_dpi`, `bw_dpi` | 400, 600 | output resolution |
| `snap_format` | auto | the sheet is set to the common book format it is nearest to (A4, A5, A6, B5, B6, Letter, 17x24, 15.5x23.5, 13.5x21.5 ... within 3 %), at the same pixels per millimetre: margin is added, or taken away only where the print leaves room, nothing is stretched. `off` keeps the measured size, a name (`a5`, `b5` ...) tries only that format. A scan whose sheet fits none stays as measured |
| `crop_to` | text | where a page sits on the sheet: `text` keeps the type area in the same place on every page (calm when you flip through the PDF, the default); `paper` follows the paper edges instead (the gutter edge of a double page's halves on the gutter side, nothing of the paper cut away; the type area moves with the real margins of the print - good for archives that want the page as it is) |
| `bw_method` | adaptive | how the black-and-white PDF (and the compact PDF's text mask) decides what is ink: `adaptive` (local mean, the default), `sauvola` and `wolf` (local mean and spread: faint ink, uneven paper), `otsu` (one threshold, flat even pages) |
| `denoise`, `sharpen`, `jpeg_out` | 3, 0.6, 90 | output quality |
| `ocr_langs`, `pdf_chunk` | deu+eng, 25 | OCR and PDF blocks |
| `unaltered` | false | [unaltered photo scan](export.md#unaltered-photo-scan): only straightened, cropped, light, contrast and sharpness adjusted; goes before paper clean-up, denoising, watermark and edits by hand |
| `paper_clean` | light | paper clean-up: `off`, `light` (called *Gentle*), `normal`, `strong` ([Paper clean-up](paper-cleanup.md)) |
| `reflow`, `reflow_format` | off, a5 | the text set anew as a PDF: `pages`, `long` or `both`, and its page format ([Export](export.md#the-reflowed-pdf-beta)) |
| `reading_direction` | ltr | `rtl` for manga, Arabic or Hebrew books |
| `doc_folders` | none | with several documents in one project: their PDFs in folders by `type`, `year` or `year/type` |
| `overlay_style` | calm | the look of the lines over the live picture: `calm` (called *Coloured*), `hud`, `minimal` |

A right click on a setting copies its value or its command for the terminal, takes it back, or sets the same for all books.

Environment: `JBS_HOME` (project folder instead of `~/Scans`), `JBS_FAKE_CAMERA` (image or folder).

## Update check

The web interface shows the version in the footer. Once a day it asks GitHub (a plain request for the public "latest release" page of the repository, nothing about you or your books) whether a newer release exists. If so, a button "Update available" appears at the top and leads to the releases page. "Check for updates" in the footer asks right away; `jbs version --check` does the same in the terminal.

To switch it off completely, set the environment variable `JBS_NO_UPDATE_CHECK=1` or create an empty file `~/Scans/.no-update-check`. Nothing is ever installed automatically.

## Profiles

A profile is a named set of settings for a purpose. Pick one in **Settings > Profile** or run `./jbs profile <project> <name>` (`./jbs profile --list` shows them). Two groups, and you can combine one of each:

**Material** - what is on the table

| Profile | For | What it sets |
|---|---|---|
| `book` | an ordinary book | double pages, automatic gutter, reflections handled, text recognised |
| `oldprint` | Fraktur and early printed books | Fraktur text recognition (`frk+deu`), natural paper tone, gentle processing; needs the Tesseract data `frk` |
| `magazine` | glossy colour pages | reflections handled, colour kept, no spine search, colour and compact PDF |
| `notebook` | handwriting | no text recognition, natural paper tone, gentle processing |
| `sheet` | letters, forms, folders | one sheet per capture, no gutter |
| `album` | photo albums | no text recognition, colours kept, 600 dpi |
| `comic` | comics and picture books | colour pages, no text recognition, a reader-friendly size |

**Quality** - what the files are for

| Profile | For | What it sets |
|---|---|---|
| `reading` | reading on a screen | 300 dpi, strong compression, small files |
| `research` | research and citing | 400/600 dpi |
| `archive` | keeping the book as it is | 600 dpi, natural paper tone, little processing, no paper clean-up |
| `small` | sending by mail | lower resolution, stronger compression |

The quality profiles leave the choice of PDFs alone (Export options, or the setting `variants`); only the material profiles (album, comic, notebook, ...) set it.

A book that is already scanned keeps its page layout: a profile leaves `layout` alone then and says so. The setting `ocr` switches the text recognition of the export on or off.

Profiles are plain JSON files. The built-in ones live in `bookscan/profiles/`; your own go into `~/Scans/profiles/` (same format, a file with the same name replaces the built-in one). Each file has `group`, `title` and `description` (per language, English is the fallback) and `settings`. The setting `variants` chooses which PDFs an export writes (`color`, `gray`, `bw`, `compact`).

A finished book can become the start of the next volume of a series: `./jbs profile <project> --save series-x` writes its settings (resolution, tone, languages, lamp scale ...) as your own profile, and `./jbs profile <next> series-x` applies them.

## Free up space

Caches and diagnostic pictures make the program fast, but they take room. **Menu (top right) > Storage** has the card **Free up space**. It covers all books on all connected disks and shows what you get back before anything is deleted:

- **What goes** (left): odds and ends (older copies of the database, remains of the program and of the file manager), temporary files, PDF blocks, tables and pictures read, computed page pictures, recognised text, straightened pages, the finished PDFs by colour, other finished files, doubles set aside. Below each stands what it is and what happens without it, for example how much longer the next export takes. Three buttons choose common sets.
- **Out of which books** (right): tick books, or all books of a disk. Open a book to spare or add single things. The lock keeps a book out of every clean-up, the automatic one too.
- At the bottom: every disk with its free space now and afterwards. The button names the amount and asks once more.

Remains of moves that were cut off and the program's own logs older than two days have their own ticks. A busy book is left out, the others go on.

In the terminal: `./jbs clean --what small,temp,render --dry-run` shows the table for all books, without `--dry-run` it asks and deletes; `--keep BOOK,BOOK` spares books. `./jbs clean <project> --level light|medium|all` cleans one project.

Never part of a clean-up: the raw pictures (see below), the pages, the project database and its two newest backups, your corrections and notes, and saved `.jbs` archives. What was set aside (doubles, second shots) is marked: it cannot be made again. If the disk does not give all the room back at once, snapshots of the system (for example Time Machine) can hold deleted files for up to a day.

### Deleting raw pictures for good

The raw pictures are the one thing nothing can make again. When a book is finished, checked and saved elsewhere, they can go: **Free up space > Raw pictures of your scans > Delete…**. Two windows ask:

1. Which books. Each one shows its finished PDFs to look through, what the last check left open, and whether an archive (`.jbs`) with the raw pictures exists. A book without a finished PDF, or whose finished files are on a disk that is not connected, cannot be chosen.
2. Four points to confirm one by one: you have looked through the files, you have a copy elsewhere (or do without one), you know there is no way back, and you do it on your own responsibility.

Copy the finished files to another disk first. There is no hurry, you can come back at any time. Afterwards the book can be read, searched and moved, but no longer scanned into, exported or changed, so the finished files are never overwritten.

## Where things lie

**Settings > Storage** has three places, for all books and for each book:

| Setting | What lies there |
|---|---|
| **Books** | raw pictures, pages, corrections and notes. For all books it counts for new ones |
| **Work files** | straightened pages, recognised text, computed pictures. On a fast disk the export is faster |
| **Finished files** | PDFs, text, EPUB, pictures |

The folder button opens a list with a search: folders jbs uses, connected drives, folders from other settings. Type a path and the folders that begin like it appear (Tab goes on into a folder). *With the book* keeps a part in the folder of the book. The folder for a second copy of the finished exports and the one for the backups are chosen the same way.

A choice for all books is followed by each book with its next export. For one book the files move at once: copied, compared, and only then deleted at the old place. Elsewhere they lie in `<folder>/_work/<book>` and `<folder>/_exports/<book>`. If the disk with the work files is not connected, the book can be looked at but not changed or exported; set *With the book* to start with empty work files. Some disks (FAT) cannot hold a book whose work files lie elsewhere; jbs says so.

In the terminal: `./jbs places work FOLDER`, `./jbs places move BOOK --work FOLDER --finished FOLDER --to FOLDER` (`book` = with the book).

## Optimise performance

An export reads and writes at the same time. A hard disk has to move its head back and forth for that; two disks do not. **Settings > Storage > Optimise performance** measures the disks you tick and shares three things out among them: the books (read), the work files (written and read again) and the finished files (written).

- Ticked are the disks jbs already uses. Others are only touched when you tick them. Each measurement writes up to 400 MB, takes about ten seconds and removes its files again. It is refused while a scan or a task is running.
- Two volumes on one disk are recognised: sharing out between them gains nothing. Network drives and FAT disks are not used, nor disks with less than 20 GB free.
- The proposal shows where each part would go and how long reading and writing takes per 100 pages, before and after. If the gain is below a tenth, things stay as they are. The rest of an export is computing, which this does not change.
- Nothing changes before **Apply**. Then it counts for new books and the next exports. With the switch below it, the work files and finished files of the books that are already there move at once; their photos stay where they are.

In the terminal: `./jbs places optimise [--disks A,B] [--apply [--books]]`.

## Backups

**Settings > Backups** holds everything, for all books and for each one. Choose a folder once: an internal folder, a stick, an external disk or a folder on it. jbs makes a folder `jbsbackup` there (one you named `JBSbackup` yourself is used as it is).

**The drive may come and go.** While it is away jbs works as always. As soon as it is connected again, the books that have changed are backed up, one after the other, behind any work you started yourself. A message says when everything is up to date and the drive can be unplugged. A drive pulled out in the middle harms nothing: a state only counts once all its files are there, and the older ones stay whole. The drive is recognised by a mark in `jbsbackup`, also when the computer gives it another name.

**States.** Each backup is a state you can go back to. By default there is one a day at most and the last three stay. Every picture is stored only once, so a further state takes little room. If a book has lost pictures since, the last fuller state is kept in addition. States from before **Black out for good** are removed with the next backup.

**What is in it:** raw pictures, database, corrections, notes, calibration and, if you like, the finished files. Straightened pages and recognised text are left out; the next export makes them again. This works on every disk format, FAT and exFAT too; single files above 4 GB do not fit on FAT, and jbs says which were left out.

**Going back.** Under *This book*, **Bring back...** beside a state makes a further book of it, or puts it in the place of the present one, which goes into the bin. Under *All books* there are also the books that exist only in the backup, for example on a new computer. Every file is compared by checksum. **Check now** reads a whole backup and reports damaged files; the next backup brings them anew.

A backup on the same disk as the book does not help when that disk fails. jbs marks such books.

In the terminal: `./jbs set all backup_dir FOLDER`, `./jbs backup run`, `./jbs backup states BOOK`, `./jbs backup restore BOOK --state DATE`.

## Automatic clean-up

It also happens by itself: after an export the diagnostic and temporary files are removed (the PDF blocks too if the disk is getting full or they are big), and once a month projects left alone for two weeks lose their PDF blocks. Switch the first off with the setting `auto_clean`, the second by creating the file `~/Scans/.no-auto-clean`.

