# Quickstart

> **Turn the page. Done. Searchable.**

## 1. Requirements
- A scanner or camera that shows up as a webcam (tested: **CZUR ET13S**), the book on a dark, matte mat (ideally a cutting mat with a 1 cm grid, see [tips](tips.md)).
- **uv** and **Tesseract** (German + English); install commands are in the [README](../README.md).
  Linux and Windows are still experimental.
- Browser: we recommend **Firefox** or **Zen**.
- On first start the system asks for **camera** access - allow it.

```sh
./jbs doctor      # everything ready?   (Windows: .\jbs.cmd)
./jbs             # open http://127.0.0.1:8765
```
You can also double-click `bookscan/scripts/start-macos.command` (macOS) or `.bat` (Windows). **EN/DE** at the top right
switches the language of the interface.

## 2. Create a project
**Projects** → title, layout **double page** (each capture gives two pages) → **Create**. Add author, year etc. later
under *Export → Metadata*.

## 3. Scan
1. Put the book under the scanner. The light indicator should be green.
2. **▶ Start scan**.
3. **Auto:** turn the page and hold still. **Manual:** space bar or button.
4. Clamps and fingers at the edge may be in the picture; they are removed later.
5. **Book cover:** switch to . **Shiny page:** switch to . If there are reflections, move the book when asked,
   until the scanner says it has enough.
6. **Map or poster:** when asked, shift the book by about a third and capture again, or press *Skip*.
7. **■ Stop**. A check runs automatically.

Keys: **space** capture · **P** pause · **M** auto/manual · **U** undo. **Monitor** shows a full-screen counter.
You can continue a project days later, **insert** pages or **replace** one.

## 4. Check and correct
**Check** lists findings with a suggestion and a *Rescan* button. **Pages** lets you correct page numbers, types and
modes, move or delete pages, and compare raw image and result.

## 5. Export
**Export** → *Create PDFs*. You get colour, grayscale and black/white PDFs with a text layer, plus full text, EPUB,
a quality report and, if found, a clickable table of contents, all in `~/Scans/<project>/pdf/`.

## Tips
More in [practical tips](tips.md): which surface, light, holding the book gently, long books.
- Place the book straight and inside the picture. Hold the page at its outer edge or use a soft weight there; clamps only for robust paperbacks.
- Look at **Check** before exporting.

## Trouble
- *Camera not reachable:* plug in, close other programs using it, run `./jbs doctor`.
- *Project locked:* another scan is still running (stale locks are cleared automatically).
- *Export takes long:* the first run computes everything, later runs only what changed.

## Start screen

The web interface opens on a start screen: a button to continue with the last project, the most recent projects with a thumbnail, and a short "What's new" list. The full project list is under "Projects".
