# Command line

`jbs <command> [options]` (long form: `jansbookscanner`). Without a command the web UI opens. `-h` explains every
command. Projects are addressed by folder name in `~/Scans`, or by path.

| Command | Purpose |
|---|---|
| `start [--port N] [--no-browser] [--keep]` | open the web UI; the server ends with its terminal unless `--keep` |
| `stop` · `status` | stop or list running servers |
| `menu` | interactive terminal menu |
| `doctor [--no-camera]` · `cameras` | system check · list cameras |
| `profile <p> <name>` · `profile --list` · `profile <p> --save <name>` | apply a profile (material: book, magazine, notebook, sheet, album, comic; quality: reading, research, archive, small) |
| `targets [list\|add\|remove] ...` · `send <p> <target>` | where finished books go (folder, Paperless-ngx, Calibre); `export --send <target>` delivers right after the export |
| `provenance <p> [--sign KEY]` · `verify-copy <p>` | seal that ties the exported files to the raw pictures; check it later |
| `export <p> --then "<command>"` | after the export run your own command (environment: `JBS_PROJECT`, `JBS_PDF`, `JBS_OUTPUTS`); executable files `~/Scans/hooks/after_export*` run too |
| `reread <p> [--workers N] [--top N]` | second opinion for the whole book: every page read again, the pages where the readings differ most listed |
| `orient <p> [--workers N]` | find pages that stand on their head or on their side, and recommend language data for the script (Fraktur, Greek ...) |
| `sample [name]` | create a sample book (public domain text) to try the program without a scanner |
| `clean [p] [--level light\|medium\|all] [--dry-run]` | free disk space: caches and diagnostics (never raw pictures, database, corrections or finished files); without a project: an overview |
| `clean [p] --what KINDS [--keep BOOKS] [--dry-run] [--yes]` | remove chosen kinds from one book or all books on all disks: small, temp, pdfparts, reads, render, ocr, processed, pdf_color, pdf_gray, pdf_bw, files_rest, aside; shows the room it gives first |
| `apply <p> <pos> [--scope following\|every_other\|same_side\|all\|selection] [--fields mode,type,areas,turn,tone]` | take the mode, type, erase/picture/crop areas, hand turn and/or tone (lighter or darker, contrast, black point) of one page over to others |
| `pdfa <p> [--convert]` | check the PDFs for PDF/A-2b; `--convert` writes archive copies with Ghostscript |
| `benchmark <p> [--label text]` | how well the text is recognised, compared with the run before (after an export) |
| `camera-card [project]` | camera names, picture size and measured resolution as text for an issue or the compatibility list |
| `lang [check\|tidy]` | check the interface translations against English (missing texts, texts translated differently in two sections, file order); `tidy` writes the language files in their canonical order |
| `log <p> [--last N] [--kind K]` | the scan protocol (`events.jsonl`): what the engine decided and why: saved, refused, identity matches, bursts |
| `headings <p> [--json] [--drop TEXT] [--level TEXT=N] [--add TEXT=N] [--reset]` | the headings of the book found by the last export, indented by depth, with the printed page; `--drop` turns a wrong one back into text, `--level` sets its depth, `--add` makes a line of the text (all of it, as the full text has it) a heading of depth N (kept in `heading_edits.json`, used by every export) |
| `summary <p>` | one page about the book after its export: state (check, text recognition, evenness, completeness), what is still to do while the book is at hand (positions), the files with sizes; written to `pdf/<name>_summary.md` and made by every export |
| `scans <p> [--add] [--label L] [--source scan\|import] [--detach]` | the separate scans of one book: list them, start another (a project of its own with the same details and setup), make this one a book of its own again |
| `preflight <p>` | before a whole book: camera, OCR languages, disk space, length, metadata |
| `report [project] [--out dir]` | diagnostic package for a bug report (no book content) |
| `fsck <p> [--deep] [--seal]` | check a project; `--seal` records checksums of the raw pictures |
| `mat [--size a3\|a4\|letter]` | printable calibration mat (10 mm grid, scale bar, step wedge) |
| `probe-pedal [--seconds N]` | show which key a foot pedal sends (needs `pynput`) |
| `new <name> [--layout double\|single] [--base DIR] [--title --author --editor --year --publisher --isbn --language ...]` | create a project |
| `list` · `info <p>` · `pages <p>` | projects · summary · page list |
| `scan <p> [--mode auto\|manual] [--after N] [--replace N] [--kind page\|glossy\|cover] [--no-preview]` | scan |
| `process <p> [--force]` | process pages without creating PDFs |
| `check <p> [--force] [--no-ask]` | self-check, offers to rescan |
| `export <p> --paper-clean off\|light\|normal\|strong` | the paper clean-up for this and the next exports (setting `paper_clean`, default `light`, called *Gentle* in the web interface; see [paper-cleanup.md](paper-cleanup.md)) |
| `export <p> --reflow-preview N` | set only the first N pages anew as `<p>_reflow_preview.pdf` to judge the look (keeps settings and other files) |
| `export <p> --reflow off\|pages\|long\|both` | also set the text anew as a reflowed PDF and keep that setting (see [export.md](export.md)) |
| `export <p> [--variants color,gray] [--no-ocr] [--redo-ocr] [--vitrine] [--iiif-base URL] [--force] [--no-ask]` | PDFs, text, report; `--redo-ocr` reads the text of every page again (pictures stay), e.g. after changing the OCR languages; `--vitrine` also writes the folder to hand on |
| `export-all [p ...]` | export several projects one after another |
| `search "<text>" [--limit N]` | full-text search across all exported books |
| `meta <p> --title … --author "A B; C D"` (all fields: `jbs meta --help`) · `set <p> <key> <value>` | metadata · [settings](settings.md) |
| `label <p> <pos> <number>` | set a printed page number (`auto` to reset) |
| `type <p> <pos> text\|image\|blank\|chapter\|mixed\|toc\|auto` | force the page type |
| `mode <p> <pos> auto\|normal\|fullbleed\|spread\|glossy\|cover` | [page mode](page-modes.md) |
| `stitch <p> <pos> <pos> … [--off]` | combine several captures into one image |
| `move <p> <pos> <after>` · `delete <p> <pos> [--capture]` · `restore <p> <scan>` | reorder, trash, restore |
| `toc <p> [--json]` | show the detected table of contents |
| `calibrate <p> [--level N]` | lamp profile from a white sheet |

Keys in the preview window: **space/enter** capture · **m** auto/manual · **g** glossy · **c** cover ·
**n** skip second shot · **p** pause · **u** undo · **r** redo · **q** quit.

```sh
jbs new "My Book" && jbs scan My_Book && jbs export My_Book
jbs scan My_Book --replace 57
jbs scan My_Book --after 120
```

## jbs repair

`jbs repair <project>` shows what **check and repair** would change and changes nothing. Doubles (same page numbers, same picture), page numbers that are no numbers ("x", "i", a year) between numbers that run on evenly, and captures out of the order of their numbers.

| Option | Meaning |
|---|---|
| `--apply sure` | do what is sure (a double with the same picture, a number between two that agree) |
| `--apply ID,ID` | do these findings (the ids are in the plan) |
| `--undo` | take the last run back |
| `--json` | the plan or the result as data |

Also found: a page stitched to a page that is no longer there (the broken link is taken out) and covers or a spine that an older version judged wrongly (a thick spine taken for a cover): they are judged again, the sides told by the straightened pictures. Moving captures into the order of their numbers is never done unasked. The setting `repair_mode` decides what the check job does by itself: `auto` repairs what is sure, `ask` changes nothing without a question. After a run the command says what is out of date; the next export only rebuilds the PDF blocks that changed.

## Renewing only part of an export

`jbs export <project> --only pdf` renews the PDFs (and what is made from the page pictures), `--only text` the text files (full text, table of contents, EPUB, tables, lists, extras), `--only stale` whatever the files lack right now. The other files stay as they are. Changing a picture setting (resolution, denoising, JPEG quality) leaves only the PDFs behind; book data, page numbers and corrected words touch both. The web UI offers the same as buttons on the card "A new export is needed", and after a repair. A run keeps the PDF blocks that did not change, and the job says how many it made again.

## What the terminal shows
Long jobs (`jbs export`, `jbs process`, `jbs export-all`) say up front how long they will take about, print a line when each step begins ("Step 3 of 10: Rendering pages") and at most one every 20 seconds within it, with how far the whole job is, how long it still takes and the time of day it should be done. The estimate is the same one the browser shows and gets better as the job runs. After an export: how long it took and how many PDF blocks were made again or kept.

| Command | Shows |
|---|---|
| `jbs list` | every book with its size and whether its files are up to date, behind (PDF, text) or never exported |
| `jbs storage [BOOK]` | where the space goes: kept, can be made again, the rest; with a book its folders. `--clear light\|all\|render,pdfparts` removes work files; `--clear duplicates` or `--clear alternates` deletes the doubles or second shots set aside (asks first) |
| `jbs places` | the folders and disks for books and finished files. `add FOLDER`, `remove FOLDER`, `new FOLDER` (new books go there), `finished FOLDER` and `work FOLDER` (or `book`: with the book), `move BOOK --to FOLDER --finished FOLDER --work FOLDER`, `optimise` (measures the disks and proposes what lies where; `--disks A,B`, `--apply`, `--books`) |
| `jbs backup` | how old the backup of every book is. `run [BOOK]` backs up now, `states BOOK` lists what you can go back to, `verify BOOK` reads the backup and compares it, `restore BOOK [--state DATE]` brings a state back as a further book, with `--back` in the place of the present one (that goes into the bin; asks first, `--yes` skips that). The folder: `jbs set all backup_dir FOLDER` |
| `jbs bin list\|put\|restore\|purge BOOK` | the bin for books; `purge` asks you to type the name, `--yes` skips that |
| `jbs bin empty` | deletes everything in the bin for good: shows every book with its size and the total first, asks for `yes` (`--yes` skips that) |
| `jbs bin auto` | deletes what has been in the bin longer than the setting `bin_days` allows (the web interface does this by itself every few hours) |
| `jbs queue` | the queue of the running web UI with the time left for all of it; `--resume` / `--forget` for what was left unfinished |
| `jbs export-all [BOOKS] --dry-run` | the line with the time for each book and for all; `--only stale`, `--force`, `--redo-ocr` as for `jbs export` |
| `jbs check` | also what was repaired by itself and how many findings wait for `jbs repair` |


While `jbs export`, `jbs process` and other long jobs run in a terminal, **p** (or the space bar) pauses the job at the next small step and goes on with the same key; Ctrl+C still ends it. Nothing is read when the input is not a terminal.

`jbs start --companion` also switches on the jbs Companion on the phone (beta) and prints its address and code, see [companion.md](companion.md).

`jbs links BOOK` lists the QR codes of the last export with their pages; `--check` asks each web address once (after a question) and shows the answer and the page title.

`jbs watch BOOK` shows the progress of an export or `jbs process` that runs in another window (step, stage, how far, time left); **p** there pauses the job and lets it go on, **q** leaves without stopping it. `--once` shows the state once.

`jbs new NAME --like BOOK` creates the next book of a series with the settings of an earlier one (light, layout, languages, output; plus language and rights note). Title, author, year and the page count are not handed on. The new-book card of the web page has the same as **Settings like**.
