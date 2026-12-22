# Development

## Layout
```
jbs, jbs.cmd     the command (macOS/Linux, Windows)
bookscan/        the program
  scripts/       double-click starters
  core/          settings, project data, platform differences; repair.py (check and repair), estimate.py (time of a job),
                 storage.py (where the space goes), trash.py (the bin for books)
  capture/       camera, live rating, scan engine, terminal preview
  imaging/       raw capture to finished page (pipeline, geometry, light, objects, reflections, layout)
  text/          text recognition, table of contents
  output/        PDFs, search, checks
  app/           command line, web server, running servers, system check
  web/           browser interface; web/lang/ holds the translations
tests/           test programs and fixtures
wiki/            documentation (published as the GitHub wiki)
internal/        private notes (working branch only, left out of the public branch) and sample scans (never tracked)
```

## Tests
```sh
.venv/bin/python -m tests.test_api     # also: engine, figures, gloss, gutter, objects, fragments, toc, text, i18n, audio,
                                       #       repair (check and repair, groups of the export), queue, storage, bin, cli_parity
.venv/bin/python -m tests.synth <name> <captures> [--weights] [--fingers]     # synthetic book
JBS_FAKE_CAMERA=path/to/jpgs ./jbs start --no-browser                    # UI without a scanner
ruff check .                                                                   # style and errors (pip extra: dev)
node tests/ui_smoke.mjs <port> <project>                                      # browser check (needs Chrome)
```

## Wiki
The documentation lives in `wiki/` and is published as the GitHub wiki. `scripts/publish_wiki.sh` builds the wiki pages from `wiki/`
(`scripts/build_wiki.py`: page names, links, sidebar), compares them with the live wiki and pushes only when something
changed. `--dry-run` shows what would change. Edit the pages in `wiki/`, never in the wiki. GitHub creates the wiki
repository with its first page: create one page by hand once, then the script takes over. Links to files outside `wiki/`
point to the branch in `WIKI_SOURCE_BRANCH` (default `folio`).

## Translations
One JSON file per language in `bookscan/web/lang/`; see the [guide there](../bookscan/web/lang/README.md).

## Conventions
Code, comments, messages, the command line and the documentation are English. other languages exist only as UI translations
(`web/lang/`), as OCR data (contents headings, correction rules) and in test texts.

## Versions and releases

Versions look like `v2026.1.0` (year, counter, patch). The number lives in `bookscan/__init__.py` and `pyproject.toml` (a test checks that they agree). To release: raise both, commit, tag `v2026.x.x`, and publish a GitHub release; the update check in the program compares the release tag with the installed version.

## Measuring a change

To find out whether a change to the geometry or the image processing helped, export a project, run `./jbs benchmark <project> --label before`, make the change, export again (`--force` recomputes the pictures) and run `./jbs benchmark <project> --label after`. The figures are the mean confidence of the recognised words, the share of words that also occur confidently elsewhere in the book (vocabulary hits) and the number of weak pages; the second run prints the difference to the first. No ground truth is needed. The report also names how straight the text lines are after dewarping (median and 95 % of the pages, in pixels).

## Big books (up to about 2000 pages)

Measured, not guessed: raw pictures and caches take about 6 MB a page, the three PDFs about 3 MB more (blocks kept for faster re-exports as much again until they are cleaned up); a 2000 page book therefore needs about 20 GB of free disk, 13 GB of it during the export. The program checks this before you scan (`jbs preflight`) and before an export. Joining 2000 PDF pages (2 GB) takes seconds and about 2 GB of memory; each worker process needs about 1 GB. The number of worker processes follows the memory that is free right now and, while it runs, drops to one task at a time when free memory falls below 1.2 GB. Every phase (straightening, rendering, text recognition, PDF blocks) keeps its results per page, so an export that was stopped - or a second attempt days later - continues where it stood. Use `jbs clean` (or the menu: Free up space) to give disk back when a book is done.

