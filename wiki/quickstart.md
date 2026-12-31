# Quickstart

> **Your books, searchable. On your machine.**

## 1. Requirements
- A scanner or camera that shows up as a webcam (tested: **CZUR ET13S**), the book on a dark, matte surface (see [tips](tips.md)).
- **uv** and **Tesseract** (German + English); install commands are in the [README](../README.md).
  Linux and Windows are still experimental.
- Browser: we recommend **Firefox** or **Zen**.
- On first start the system asks for **camera** access - allow it.

```sh
./jbs doctor      # everything ready?   (Windows: .\jbs.cmd)
./jbs             # open http://127.0.0.1:8765
```
You can also double-click `bookscan/scripts/start-macos.command` (macOS) or `.bat` (Windows). The button with the
language code (EN, DE ...) at the top right switches the language of the interface.

## Closing and starting again

Close jbs with **Q** (or the menu, or Ctrl+C in the terminal): a screen shows how it closes (the scan is ended first, running tasks are stopped, nothing that was captured is lost). On that screen the **?** at the top right says how to start jbs again, and links to this documentation:

- in the terminal, in the folder of the program: `./jbs` (Windows: `jbs.cmd`), or
- double-click the app you downloaded for your platform (the macOS app, the Windows program or the Linux AppImage),

then open http://127.0.0.1:8765. When a jbs answers at that address again, the closing screen offers **Back to jbs**.

## 2. Create a project
**Projects** → title, layout **double page** (each capture gives two pages) → **Create**. **Where it is stored** picks the
folder or disk for this one project. Add author, year etc. later
under *Export → Metadata*.

## 3. Scan
1. Put the book under the scanner. The lamp sign next to the page count should be calm (a circle).
2. **▶ Start scan**.
3. **Auto:** turn the page and hold still. **Manual:** space bar or button.
4. Handle the book gently, see [Handling books with care](care-of-books.md). A finger at the outer edge may be in the picture; it is removed later.
5. **Book cover:** choose *Book cover* in the menu **Kind** under the picture. **Shiny page:** choose *Glossy page* there. If there are reflections, move the book when asked,
   until the scanner says it has enough.
6. **Map or poster:** when asked, shift the book by about a third and capture again, or press *Skip*.
7. **■ Stop**. A check runs automatically.

Keys: **space** capture · **P** pause · **M** auto/manual · **U** undo. **Monitor** shows a full-screen counter.
You can continue a project days later, **insert** pages or **replace** one.

## 4. Check and correct
**Check** lists findings with a suggestion and a *Rescan* button. **Pages** lets you correct page numbers, types and
modes, move or delete pages, and compare raw image and result.

## 5. Export
**Export** → *Create PDFs*. You get colour, grayscale and black/white PDFs with a text layer, plus full text and EPUB (both beta),
a quality report and, if found, a clickable table of contents, all in `~/Scans/<project>/pdf/`.

## Tips
More in [practical tips](tips.md): which surface, light, holding the book gently, long books.
- Place the book straight and inside the picture, resting in a cradle or on soft wedges. Never press, clamp or force the spine flat: [Handling books with care](care-of-books.md).
- Look at **Check** before exporting.

## Trouble
- *Camera not reachable:* plug in, close other programs using it, run `./jbs doctor`.
- *Project locked:* another scan is still running (stale locks are cleared automatically).
- *Export takes long:* the first run computes everything, later runs only what changed.

## Start screen

The web interface opens on a start screen: a button to continue with the last project, the most recent projects with a thumbnail, and a short "What's new" list. The full project list is under "Projects".

## Try it without a scanner

On the start screen, **Try it with a sample book** (or `./jbs sample`) creates a small project from the opening of *Alice's Adventures in Wonderland* (public domain), drawn as photos of an open book. It goes through the real steps - straightening, text recognition, export - so you can see what comes out before you scan anything: open **Export**, press the button and look at the PDFs, the report and the folder to hand on (`--vitrine`).

## A whole book, step by step

1. `./jbs new <name> --profile book` (other materials: `magazine`, `notebook`, `sheet`, `album`, `comic`), then title, author and language under **Projects**.
2. Set the printed length of the book (`expected_pages`) - the card **Ready to scan?** at the top of the Scan view offers a field for it and checks the camera, the OCR languages and the disk space. `./jbs preflight <name>` does the same in the terminal.
3. Optionally record the lamp once with a white sheet (`./jbs calibrate <name>`).
4. Scan. The program tells you about problems while the book is still on the table; retake those pages right away.
5. Work through the **Check** view: **N** jumps to the next problem, **D** ticks it off. Sort pages with **P** (keep), **X** (retake), **U** (clear). Correct doubtful words under **Text**.
6. `./jbs export <name> --vitrine --seal` writes the PDFs, text, EPUB, report, a folder to hand on and a provenance seal. `./jbs benchmark <name>` says how well the text was read, `./jbs verify-copy <name>` checks the copy against its seal later.

