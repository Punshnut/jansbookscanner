# Scanning

## Camera
Any device that shows up as a webcam. Tested: CZUR ET13S (4608×3456), found by its name. For another camera run
`jbs cameras`, set `camera_name`, and set `width`/`height` to `0` to use its maximum (experimental).
The ET13S foot pedal sends nothing to a Mac; use auto mode, the space bar, or another USB pedal (`probe-pedal`).

## Auto and manual
- **Auto:** detect the page turn, wait for calm (`settle_s`), take `auto_shots` pictures and keep the sharpest. An
  unchanged page is not stored twice.
- **Manual:** capture only on space/enter or the button. One press is one picture: jbs asks for a second shot only if you chose a cover, spine or similar yourself.

## Light
Brightness, clipping, colour cast and glare are rated live and shown by the lamp sign next to the page count (circle: all right, triangle: look at it, square: act), with advice. Calibrating the
lamp once with a white sheet (`calibrate`) removes its two hot spots from all pages.

## Placement
The book may lie freely (shifted, rotated up to ±15°); how to support it safely is in [Handling books with care](care-of-books.md). Fingers and other things at the edge are removed
later, and what lies around the book does not matter.

For an exact page size (optional), set `field_width_mm` to the width the camera sees on the table: lay a ruler across the picture and read it off, once per height
of the scanner. The size of the pages follows from that alone; nothing that lies beside the book is used for it. `./jbs mat` writes a printable calibration mat (A3 by default, `--size a4` or `letter`): a 10 mm grid with darker lines every 50 mm,
a 100 mm scale bar, a grey step wedge and two tilted squares for measuring sharpness. Print it at 100 % (actual size, not "fit to page"),
and check the bar with a ruler: one picture of it shows the field width, and whether the camera is sharp and level.

## A page that was pushed out
A capture that was replaced or deleted stays in the bin of its book. In the scan view the card about missing pages shows at once when a missing page lies there
(**Take out** puts it into its gap, no new scan is needed), and **In the bin** lists every such capture. One that shows the same page as a capture in the book changes places with it.
A retake that shows another page than the one it was meant for never pushes that page out: both stay.

## Which page is this?
Each capture gets a fingerprint of its content. A new capture is compared with all earlier ones, not only the last. A page
that is already in the book is not added again. The automatic mode looks before it takes a picture: if the pages are there, it takes none,
says so and waits for the next page. The message names the number printed on the page, not its place in the book. Only a flawed page (marked for a retake, a hand over the print, poor quality) is taken again. With **Take known pages again** (the options of the Scan view) every page is taken again and the better shot stays. Pages you scan afterwards simply go to the end: the next check or export reads their page numbers and moves them into the gap they fill. A capture taken by hand (key, button, pedal) is always kept and replaces nothing - use **Retake** to replace a page. The automatic mode leaves a shot out or replaces one only when the two are clearly the same page: a duplicate is easy to delete, a lost page is not.

If the book reaches the edge of the picture on three sides, jbs says so and waits for you to move it. Leave it as it is, and after four seconds the page is taken as it lies: a page close to the edge is better than none, and the check tells you if something is cut off.

Pictures the automatic mode did not take are kept in full in the project folder `duplicates/`. Every export looks at them again: one that shows a page the book does not have is taken over. A page that is in the book twice is counted once in the page numbers; where only one of the two shots has a hand over the print, that one goes to the bin (it can be restored).
A second shot for reflections is only accepted if it shows the same page. A standing book spine is only suggested (a card
asks "as spine?"), never switched to silently; flat covers are not taken for spines. Every decision with its reason is
written to `events.jsonl` in the project and shown in the session timeline of the Check view.

## Work while scanning
In the web interface every new capture is dewarped and read (text, page numbers) in the background while you turn the
page, so the export at the end finds nearly everything ready. Findings that call for a retake appear above the status
field with a thumbnail (click it to see the pages large, with the straightened page, what was filled in and the raw shot): **Retake** (the next capture replaces that page), **Show in the book** (jumps to the page in the Pages view; a button at the bottom left brings you back to the scan) or **It is fine**. A message about a page never says only "capture 150": it carries a small picture and the jump. When nothing is being scanned, the findings of earlier captures show as one quiet line instead of cards. A finding leaves the scan view by itself once it is settled: the page number was read after all, the missing page is there, or the check of the whole book looked again and found nothing. A capture that was not sharp stays in the list until you take it again or call it fine. If you call the same kind of note fine again and again in a book (five times, with hardly a new shot because of it), it no longer asks during the scan of this book; the Check view still lists it. Errors and missing pages are never silenced. Only serious findings (page not
found, gutter wrong, a skipped page) are announced aloud; everything else stays in the bar. Page numbers are estimated
from the text read so far, gaps and repeated pages show up while the book is still open at that spot.
The strip of the last captures at the side slides the newest one in, stays where you are if you look through the older ones, and shows the printed page number read on each page (blue: read from the print, yellow with a tilde: counted from the neighbours, ring with a question mark: a guess). If a page with a hand over the print was taken and the page is shown again, the clean new shot replaces it by itself. The work pauses while the camera takes a burst, and it keeps small while you scan: at most two workers (one when memory is short), the
capture just taken first. Straightening and reading run side by side, so the page number of a new capture usually follows a few pages later, also when you turn quickly. What does not help the page in front of you waits until nothing was captured for two minutes or the scan has ended: older captures that have to be read again
(after an update of jbs, for example) and the finished page pictures. Settings: `background` (`check` or `off`), `power_save` (one worker, for
slow computers and batteries), `workers`, and **Sound** in the menu **Set-up** of the scan view (`mute`) silences all sound and speech.

**What happens after the scan.** As soon as the scan has ended, a card beside the camera picture says it in three lines: **Scan** (pages, gaps), **Check** (when it starts by itself, how far it is, or what it found) and **Files** (what is not in them yet, and about how long it takes). One button, **Check and make the files**, does all that is left as one task; **Only check** leaves the files for later. An export takes a check that is still waiting along, so the book is never checked twice in a row. In the queue, a check that starts by itself names the time and has the button **Start now**.

**The scan always comes first.** The check of the whole book, which jbs starts by itself, waits until nothing was scanned for five minutes: a short break does not start it. If you go on scanning while it runs, it steps back within moments, keeps what it has finished and continues after the scan. The switch **Compute in the background** (menu **Set-up**) stops everything jbs does by itself, this check too. The line of the background work in the queue and in the floating bar has the same switch as a pause button, stays visible while it is held, and says when the check of the book follows. Should the work in the background ever stop by accident, jbs starts it again by itself and catches up. What you started yourself (an export, for example) goes on next to the scan with a sixth of the processor cores.

**A page turned during the break** is captured as soon as you start again; if the last page still lies there, jbs says so and waits for you to turn it.

**No sound?** The browser may keep a page silent until you have clicked on it once. jbs tells you when that is the case.

See also the [practical tips](tips.md).

## Before a whole book

`./jbs preflight <project>` (and the card **Ready to scan?** at the top of the Scan view, shown while something needs attention) goes through what to settle first: the camera is connected, the text languages for the book's language are installed, the disk has room for the rest of the book, the length (`expected_pages`) and the metadata are set, the script of the first pages fits the OCR languages (Latin, Fraktur, Greek, Cyrillic ...; looked at on a few pages once they are straightened), a lamp profile exists (optional). Each line says ok, check or problem and what to do.

## The scan coach

**Two leaves turned at once?** jbs reads the printed page numbers from each picture and says so right away, also when you go on with a book on another day. Turn back and capture the page: the notice goes away by itself. A far jump is only believed when the next page agrees. Numbers in the head and in the foot both count; where one of them is the number of the chapter, the one that continues the pages before is taken. Numbers printed in white on a dark band are read a little later, in the background.

While you scan, one quiet line under the status says something only when it has something to say: your **pace** in pages an hour when it differs clearly (a quarter or more) from your usual pace in earlier runs, a **break** after 45 minutes of scanning without a pause (ten minutes without a capture count as a pause), the **lamp** when the paper has become clearly darker or brighter than in the captures before, a **skipped page** when the printed numbers of the last pages jump by more than a page pair (for example 46 to 49), and the **halfway marks** of the book (25, 50, 75 %, if you set the length). It never shows more than one line and nothing blocks you.

## Long books
Scan in as many sessions as you like: every start says where the book stands (pages, last printed page number, earlier
sessions). The computer is kept awake while scanning and exporting. Scanning warns below 8 GB of free disk space and
stops cleanly below 1 GB; nothing already scanned is lost. A copy of the project database is kept in `backup/` after every
session (newest five). Rule of thumb for disk space: about 10 MB per double page while scanning, about 10 MB per page
for the finished PDFs.

## Insert, replace, continue
Projects can be continued any time. `--after N` inserts, `--replace N` replaces (the old capture stays in the
archive, `restore` brings it back). Nothing is ever renamed.

## Flaps and fold-outs
**Kind > Flap with text** and **Kind > Fold-out** take a jacket flap or a sheet that folds out, from one or several overlapping
pictures, without touching the page numbers: [Page modes](page-modes.md#flaps-and-fold-outs).

## Maps and posters
If a strongly coloured page does not fit the picture or has reflections, the UI asks for a second capture shifted by
about a third and stitches the two (`shift_second_shot`). A complete, clear picture needs no second capture.

## Glossy picture pages
When a page carries a sizeable picture, the scanner asks to move the book a few centimetres up or down (the two lamps sit side by side) and takes a second
shot.
The lamps stay put while the page moves, so their reflections can be computed away. If the book was hardly moved, or a
reflection is still there, it asks once more. Turning the page instead loses nothing. Setting: `glare_second_shot`.

## Book spine
Stand the book under the camera; it is recognised by itself (`auto_spine`) or chosen with **Book spine** / `--kind
spine` / key `s`. The camera is given time to refocus. The program then says what is missing: move the book down until
the upper end is visible, up until the lower end is visible, turn or tilt it if reflections remain. It checks what the
shots it already has give together and stops asking as soon as that is enough. In the PDF the order is front cover,
front flap, pages, back flap, spine, back cover.

## Book covers and reflections
Take as many pictures of the covers and the spine as you like, in any order: every shot of one side becomes one picture (the clearest gives the colours, the one that shows all of the
book the outline), a spine is joined from its parts, and the shots that are used up go to the bin, from where they can be taken back.

- **Cover:** closed book, straightened to its outline, colours kept. The mode switches back after one capture. The live
  picture shows the outline beforehand, with reflections that hide print and a note when the book reaches out of the picture.
- **Glossy:** no light or object correction.
- **Reflections:** only when a noticeable part is blown out, the scanner asks for another shot with the book moved or
  turned. After each one it computes the combined picture and stops when that is good enough, when moving no longer
  helps, or after a few shots. Extra shots create no pages. Press *Finish now* any time. Setting: `glare_second_shot`.
## Import: photos, scans and PDFs you already have

Under Scan > Import (or `jbs import PROJECT files-or-folders`) existing pictures become captures, as if they had been scanned. Everything after that is the same: dewarping, cleaning, OCR, checks, export. Live scanning and import share one decision logic: a page is recognised by content, a better shot of a known page replaces the old one, a worse one is left out.

1. Choose pictures or a folder (or type a folder on this computer).
2. Pick the layout (automatic: pictures wider than tall are open double pages), the order (file name with natural numbers, or date) and where to insert them.
3. "Look at the files" shows what will happen: ready, already imported, same file twice, not readable, too small.
4. Import. Importing the same folder twice adds nothing.

### What can be read

| Source | Typical output | Notes |
|---|---|---|
| Webcams, CZUR and similar book scanners | JPEG, PNG, BMP | used as they are |
| Phone photos | JPEG with rotation tag, HEIC, MPO, WebP | the rotation tag is applied; HEIC needs `pip install pillow-heif` |
| Scanner apps (CamScanner, Adobe Scan, Office Lens, Genius Scan ...) | JPEG, PNG, or a PDF with one picture per page | pages are already cropped and flat; PDF pages are taken as pictures, the app's own text layer is not used |
| Flatbed and document scanners | TIFF (also several pages in one file, 16 bit, gray, CMYK), PDF, PNG, JPEG | 300 dpi or more is plenty; gray and 16 bit are converted to colour 8 bit |

A plain JPEG is stored byte for byte; everything else is converted to JPEG once (quality 98). Transparent areas become white paper. Pictures larger than 12000 pixels are scaled down on reading.

In short: the scanner or app only has to deliver one picture per page or per double page, in files whose names sort in reading order. Anything that behaves like that should work - I believe so, but I have not tested every device. Please [tell me](feedback.md) how it goes.

### Automatic import (watch a folder)

Many scanners and camera apps save into a folder. `jbs import PROJECT ~/Scans/incoming --watch` keeps running and takes in each new picture as soon as it is finished writing (the file size stopped changing), in the order the files appeared. Pictures that were already in the folder at the start are left alone. The same page-identity logic applies, so a re-scanned page does not create a duplicate. Stop with Ctrl+C.

On the command line: `--dry-run` shows the plan, `--after 12` inserts after page 12, `--kind cover` imports a closed book, `--keep-same` keeps pictures of pages that are already there.

## Disk space and the next page

If you set the expected number of pages, the Scan screen shows whether the disk has room for the rest (about 6 MB per page for pictures, caches and PDFs) and turns red when it gets tight. Between sessions it also names the next printed page number to expect.

## Burst mode

For quicker page turning, switch on **Burst mode** (scan view, menu **Kind**, or Settings). The calm time before a capture drops to 0.4 s, several pictures are taken as fast as the camera delivers them (7 by default, fewer on a computer with little memory), pictures in motion are left out, and the best one counts. A picture with a soft part, such as one page still moving, loses even if the rest is sharp. The second and third best are kept in `alternates/` in the project folder and can be taken instead in the page window; the others are never written to disk. It is off by default. How much faster it is with a real camera has not been measured.

## Sharp everywhere?

Every new page is checked for sharpness, in parts: a moved book or camera softens all of it, a page that lies too steep or is still turning only one part. Then, in this order:

1. another picture of the same capture that is sharp takes its place;
2. in auto mode the program tries once more by itself ("Not sharp - hold still");
3. if it is still soft, it is kept (a page is never lost), and a message that stays asks you to **Retake** it, naming the part. It also appears in the findings and in the check.

Right after the start the camera itself may still be focusing. Once per session the program waits for it by itself, up to 12 seconds ("Focusing …"), and does not ask you to do anything. Only what a hand at the book can change at once (a soft picture, a hand over the text) is said aloud; everything else waits in the check.

A capture taken by hand is kept and reported the same way. Switch the check off under Settings (**Blurred check**). Tried with artificial movement on scans of three books: from 9 pixels on every case was noticed, at 5 pixels for the whole picture 19 of 20, for one half only rarely; none of 440 real captures was called soft. It has not been tried at the camera yet.

## When the drive goes away

A loose cable or a hub without power can take an external disk away for some seconds or minutes. jbs waits for it:

- **While scanning** the scan stops and says so. The last picture is kept on the disk of the computer meanwhile, and goes into the book when the drive is back. Then the scan goes on by itself.
- **An export or a check** goes back into the queue ("waits for the drive ..."). Books on other disks go on meanwhile. When the drive has been back for some seconds the task runs again, and what it had finished is not made a second time. This also happens when the drive was away only for a moment.

Moving, importing and restoring a book do not wait: they stop with a message, and you start them again.
