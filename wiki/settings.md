# Settings

Two levels: for **all books** (`<Scans>/settings.json`) and for **one book**. A book's own value goes before the one for all books, that goes before the default in `bookscan/core/config.py`. In the **Settings** view each setting shows where its value comes from and has a reset arrow. On the command line: `jbs set <p> <key> <value>`, `--all` for all books, `--reset` to take a value back. Invalid values
are rejected.

| Key | Default | Effect |
|---|---|---|
| `camera_name` | ET13S | camera by name |
| `width`, `height` | 4608, 3456 | capture size (`0` = maximum) |
| `jpeg_quality` | 95 | raw image quality |
| `page_identity` | on | recognise pages by content: no duplicates, a better shot replaces an older one |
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
| `dpi`, `field_width_mm`, `focal_factor` | auto, 460, 0.85 | scale and dewarping |
| `volume_pages` | 0 | also write each PDF in parts of this many pages (`_t1`, `_t2` ...) beside the whole book |
| `auto_turn` | on | a capture lying upside down (single sheets: also sideways) is turned the right way up before processing |
| `pdfa` | off | also write PDF/A-2b copies of the exported PDFs (Ghostscript; the copies are not tagged) |
| `backup_dir` | empty | after every scan the project is also saved as `<name>.jbs` into this folder (a second disk, a network drive) |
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

Environment: `JBS_HOME` (project folder instead of `~/Scans`), `JBS_FAKE_CAMERA` (image or folder).

## Update check

The web interface shows the version in the footer. Once a day it asks GitHub (a plain request for the public "latest release" page of the repository, nothing about you or your books) whether a newer release exists. If so, a button "Update available" appears at the top and leads to the releases page. "Check for updates" in the footer asks right away; `jbs version --check` does the same in the terminal.

To switch it off completely, set the environment variable `JBS_NO_UPDATE_CHECK=1` or create an empty file `~/Scans/.no-update-check`. Nothing is ever installed automatically.

## Profiles

A profile is a named set of settings for a purpose. Pick one in **Settings > Profile** or run `./jbs profile <project> <name>` (`./jbs profile --list` shows them). Two groups, and you can combine one of each:

**Material** - what is on the table

| Profile | For | What it sets |
|---|---|---|
| `book` | an ordinary book |
| `oldprint` | Fraktur and early printed books | Fraktur text recognition (`frk+deu`), natural paper tone, gentle processing; needs the Tesseract data `frk` | double pages, automatic gutter, reflections handled, text recognised |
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

Caches and diagnostic pictures make the program fast, but they take room. **Menu (top right) > Storage** (or the tab *Storage* under *Settings*, or `jbs storage`) lists every project with what can be cleaned away and offers *Clear temporary files* (quick, nothing slow to remake) and *Clear everything* (also the straightened pages and the text: the next export starts nearly from scratch). In the terminal: `./jbs clean` shows the sizes, `./jbs clean <project> --level light|medium|all` cleans one project.

Never touched: the raw pictures, the project database and its backups, your corrections and notes, and the finished files in `pdf/`.

It also happens by itself: after an export the diagnostic and temporary files are removed (the PDF blocks too if the disk is getting full or they are big), and once a month projects left alone for two weeks lose their PDF blocks. Switch the first off with the setting `auto_clean`, the second by creating the file `~/Scans/.no-auto-clean`.

