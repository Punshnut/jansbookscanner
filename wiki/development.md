# Development

## Layout
```
jbs, jbs.cmd     the command (macOS/Linux, Windows)
bookscan/        the program
  scripts/       double-click starters
  core/          settings, project data, platform differences; repair.py (check and repair), estimate.py (time of a job),
                 storage.py (where the space goes), trash.py (the bin for books), copies.py (further copies of the finished files)
  capture/       camera, live rating, scan engine, terminal preview
  imaging/       raw capture to finished page (pipeline, geometry, light, objects, reflections, layout)
  text/          text recognition, table of contents
  output/        PDFs, search, checks
  app/           command line, web server, running servers, system check
  web/           browser interface; web/lang/ holds the translations; menu.js (the context menu), menus.js (what each one offers),
                 ring.js (the ring of tools in the editor)
tests/           test programs and fixtures
wiki/            documentation (published as the GitHub wiki)
```

## Tests
```sh
.venv/bin/python -m tests.test_api     # also: engine, figures, gloss, gutter, objects, fragments, toc, text, i18n, audio,
                                       #       repair (check and repair, groups of the export), queue, storage, bin, cli_parity, copies, goal, samespot, phone_library
.venv/bin/python -m tests.synth <name> <captures> [--weights] [--fingers]     # synthetic book
JBS_FAKE_CAMERA=path/to/jpgs ./jbs start --no-browser                    # UI without a scanner
ruff check .                                                                   # style and errors (pip extra: dev)
node tests/ui_smoke.mjs <port> <project>                                      # browser check (needs Chrome)
node tests/ui_menus.mjs <port> <project> <pictures> en <folder>               # the context menus and the ring
node tests/ui_goal.mjs <port> <project> <pictures> en                         # the day a book goes back, erasing the same thing everywhere
node tests/ui_phone.mjs <port> <project> <pictures> en                        # the phone page: remote, library, reader with touch
```

## Wiki
The documentation lives in `wiki/`. Edit the pages there; the maintainer publishes them as the GitHub wiki.

## Building a package yourself
`python3 packaging/build.py` makes the package for your system (app, installer or AppImage) without any signing or accounts; what each system needs is in [packaging/BUILDING.md](../packaging/BUILDING.md). A package built this way is marked **self-built** and shows a badge "Self-built" in the top right of the web page, so that it cannot be taken for an official release (official releases are made and signed by the maintainer). A copy that you start from the source folder (`./jbs`) is not a package and shows no badge.

## Fonts and licences

- **Wordmark and headings** ("jbs", "jansbookscanner", the big titles) are set in **Libertinus Serif**, which ships in `bookscan/fonts/` under the SIL Open Font License 1.1 (free to bundle and embed, compatible with the AGPL; the licence text travels with the files). The browser loads the four styles from `/fonts/` of the program itself, nothing from the internet.
- **Everything else in the web interface** uses the fonts of the computer by default (San Francisco on macOS, Segoe UI on Windows, Liberation or DejaVu on Linux). Nothing of them is distributed with jbs, so they raise no licence question, and the page looks native. Users who work on several systems can choose **Inter** or **Source Sans 3** in the menu (both OFL, in `bookscan/fonts/ui/`, fetched with `scripts/fetch_fonts.py --ui`, served at `/fonts/ui/`); the choice is stored per browser (`data-font` on the page, `FONT` in `theme.js`). The system font stays the default, so nobody has to set anything.
- **Logo as outlines:** `python3 scripts/make_wordmark.py` draws the wordmarks as SVG paths (`bookscan/web/wordmark.svg`, `wordmark-jbs.svg`), so a logo never depends on an installed font.
- **Reflowed PDFs** are set in the same Libertinus fonts (see `bookscan/fonts/README.md`).
- No fonts from Google and no fonts without a free licence are bundled. A new font is only added together with its licence text and an entry in `bookscan/fonts/SOURCES.txt`.

