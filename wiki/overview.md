# Overview

```
camera → raw/        untouched JPEGs, kept as taken               (scan)
       → cache/      geometry → light → objects → layout → render (process, cached by hash)
       → pdf/        colour, gray, b/w PDFs + text + report       (export)
```
Every stage can be repeated: the raw images stay, everything else can be recomputed (`export --force`). The one exception is **Black out for good**, which paints into the raw pictures on request ([privacy](privacy.md#blacking-out-for-good)).

The terminal and the web UI work on the same project data and can be mixed. A project is locked while scanning.

## Long documents
A long file needs what a thick book needs: nothing may get lost over several sittings, a mistake has to show up while the
page is still there, and afterwards it should be clear what each result was made from. Hence the order above: the raw
pictures are not touched (only **Black out for good** does, on request), everything else is made from them and can be made again.

## Project folder `~/Scans/<project>`
| Path | Contents |
|---|---|
| `raw/sNN/` | captures plus `.json` with capture data; `_glareN.jpg` are extra shots against reflections |
| `pages/` | hard links in book order, e.g. `0120_S98_s000123_L.jpg` (position, printed number, capture) |
| `project.db`, `project.json` | pages, captures, settings, overrides (SQLite and a readable mirror) |
| `cache/` | intermediate results |
| `calibration/` | lamp profiles |
| `pdf/` | results |
| `debug/` | analysis overlays, flip book |

## Terms
- **Capture (sNNNNNN):** one photo; with layout `double` it gives two pages (L, R).
- **Position:** running number of a page in the book (1-based, changes when you insert or move).
- **Page number (label):** the printed number, derived from the whole sequence, so unnumbered pages count too.
- **Page mode:** see [page-modes.md](page-modes.md).
