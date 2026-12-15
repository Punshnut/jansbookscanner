# Development

## Layout
```
jbs, jbs.cmd     the command (macOS/Linux, Windows)
bookscan/        the program
  scripts/       double-click starters
  core/          settings, project data, platform differences
  capture/       camera, live rating, scan engine, terminal preview
  imaging/       raw capture to finished page (pipeline, geometry, light, objects, reflections, layout)
  text/          text recognition, table of contents
  output/        PDFs, search, checks
  app/           command line, web server, running servers, system check
  web/           browser interface; web/lang/ holds the translations
tests/           test programs and fixtures
wiki/            documentation (published as the GitHub wiki)
internal/        local notes and samples, ignored by git
```

## Tests
```sh
.venv/bin/python -m tests.test_api     # also: engine, figures, gloss, gutter, objects, fragments, toc, text, i18n, audio
.venv/bin/python -m tests.synth <name> <captures> [--weights] [--fingers]     # synthetic book
JBS_FAKE_CAMERA=path/to/jpgs ./jbs start --no-browser                    # UI without a scanner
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
