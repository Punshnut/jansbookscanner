# Practical tips

What helps in practice, from the surface under the book to long books in several sessions. Everything here is
optional; the program works with less. But a good set-up saves rescans.

## Keep both pages level
The most common way to lose text: at the start or end of a book one side is much thinner and dives into the fold. The camera then sees the last letters of each line almost edge-on, and nothing can bring them back afterwards. Put a flat support under the thinner side until both pages lie at about the same height. The program warns after reading a page if the line ends at the fold cannot be read.

## Large books
If a big book does not fit into the picture (the edges are cut off, a closed cover fills the whole frame), raise the scanner: stand it on a small, stable book or a flat block. The camera is then further away, sees a wider field and the whole book fits with a little of the table around it. Do it before the first capture and keep that height for the whole book (see below), also for the covers. The lower resolution per page costs little; a page that is cut off cannot be brought back.

## The surface
- Use a **dark, matte, flat** surface. The program finds the book by contrast, and a dark background gives the cleanest
  outline and the sharpest cut at the page edge.
- Nothing special is needed: a plain desk, cloth or card will do. What lies around the book (a pattern, a cutting mat, tools) is ignored.
  The size of the pages follows from the setting `field_width_mm` (or a fixed `dpi`).
- Avoid shiny surfaces (glass, varnished wood, laminate): they reflect the lamps into the picture.
- Avoid surfaces with bold printing or bright colours next to the book; the program may take them for part of the book.
- Keep a cloth flat; folds look like page edges.
- The surface should be larger than the open book, with a margin on all sides, so that the whole outline is visible.

## Light
Aim for **soft, even light that comes from the side**: a big, matte light source makes soft shadows and weak reflections, a small bright one (a bare bulb, a spot) makes hard shadows and bright spots on the page. Three ways that work:

- **Built-in light.** Scanners of this kind (e.g. CZUR ET13S) have their own lamps; that is what the program was built for. Nothing to set up.
- **Two soft sources, one on each side.** Matte soft boxes or LED panels with a diffuser, about the same height and distance, a little higher than the book and angled down at it (roughly 45 degrees), so that the light falls on the page from both sides and the shadows of the two cancel. Keep both at the same brightness. They are not in the camera's view and not straight above the book.
- **Bounce light.** One bright lamp, aimed **not at the book** but at a **near white wall**, a ceiling or a white board of your own (white foam board, a white sheet on a stand) beside the book. The wall or board becomes one large soft source. This is the cheapest way to get soft light, and it keeps the lamp's own hot spot out of the picture. The bounce surface should be close to the book and clearly bigger than the lamp; a coloured wall tints the pages, so take a white one.

For any set-up: stay away from the glare angle. On shiny pages a light that sits opposite the camera shows up as a bright patch, so put the sources to the sides, not behind the book.

- Work **without daylight changes**: close the curtain or scan in the evening, so that the light stays the same from the
  first page to the last. The check reports when the light changes between captures (`light_changed`).
- The **lamp sign** on the scan view should show its circle. Triangle or square: raise the lamp, lower it, or switch it on; the line below says which.
- With glossy paper keep the lamp low or tilt the book slightly. Reflections that remain are removed by a second shot
  (see below).
- **Calibrate the light once** with a plain white sheet (`jbs calibrate <project>`): the bright spots of the lamps
  are then removed from all pages. With soft or bounced light there is little to remove, and the calibration still evens out the field.
- Do not change the lamp setting or the height of the scanner halfway through a book.

## Holding the book open
**First read [Handling books with care](care-of-books.md).** The gentlest ways first; nothing here requires pressing, clamping or bending a book.
- **Best: a book cradle or two foam wedges** that carry the covers, so the book opens at a comfortable angle (about 90 to 120
  degrees) and the spine is not bent flat. A folded towel under each cover does the same.
- **Your hand at the outer edge** of the page. Fingers at the outer edge are removed from the picture. Hold the page by its
  edge, never on the text, and let go before the capture.
- **Simple weights** at the outer edge: small bean bags, a narrow cloth-covered snake weight or a strip of felt. Soft and light
  is enough; they press nothing flat, they only keep the page from rising.
- **Clamps are better left out.** They are not needed, and they can dent the page edge and strain the spine; on old, brittle, library or valuable books such marks do not go away.
- Keep anything that holds the book **away from page numbers and the first and last text line**. What lies on the text is lost
  (the program cannot know what is underneath); it reports this as "object on text" and "object on the page number".
- Fingers on the text hide it for good. In auto mode the program waits for a calm picture and says so when a hand is still
  in view.
- Do not force the spine flat. For library and rare books let the page curve: the program flattens the curve in the picture
  (dewarping). Open the book only as far as it opens easily.

## What you wear
Your forearms are in the picture whenever you turn a page or hold the book, so sleeves matter more than one would think.

- **Avoid white, cream and other bright sleeves.** The program finds the paper because it is bright and has little colour; a bright sleeve looks just the same. Where it touches the page it can be taken for part of the book: the outline bulges out, the page edge is measured in the wrong place, and the scan may wait although nothing is in the way.
- **Good:** sleeves pushed up to the elbow, or plain, dark, matte and close-fitting ones. Bare hands and arms are recognised as such and do no harm at the edge of the page.
- **Wide cuffs** drag over the page, turn corners and throw shadows. Roll them up.
- **Watches, rings and bracelets** reflect the lamp and can scratch paper and covers. Take them off, above all for old bindings and glossy pages.
- **Strong colours** (a red or orange jumper) tint the paper next to them a little, because the light bounces off them.

To check: switch the live picture to *HUD* and lay your hand at the edge as you would while scanning. The outline of the book must stay where it is, and the hand must get its own label.

## Be gentle with the book
- **Do not press, pull or break the spine.** If the pages will not stay open, let them curve; a slightly curved page costs
  nothing, a cracked spine cannot be undone.
- **Turn pages by lifting at the outer corner**, not by pulling at the middle of the page. Clean, dry hands; no gloves on
  brittle paper (they slip), no cream.
- **No tape, sticky notes, paper clips or rubber bands.** Mark your place with a loose strip of paper.
- **Photograph the spine and the cover with your hand under the book.** Hold the book upright yourself, supporting it from
  below, rather than forcing it to stand by itself. Keep the grip at the sides so the spine stays free.
- **Keep the lamps' heat and daylight away from old bindings**; scan quickly and close the book between sessions.
- **No drinks near the table.** Keep the mat clean and dry; dust and crumbs show up as specks in the picture.
- If a page tears or a binding gives way, stop. A damaged book is not worth a faster scan.

## Placing the book
- Lay the book **inside the picture with a margin** on all sides and roughly straight (up to about 15 degrees is
  corrected).
- Keep the gutter (the fold) **in the middle of the picture** and visible. A hand or anything else on the fold confuses the cut.
- The book creeps while you turn pages. The program tells you early ("move the book slightly to the ..."); follow the hint
  before the book touches the picture border.
- Do not move the scanner or the camera between captures. A different height changes the focus and the size.

## Turning pages
- **Auto mode:** turn the page, let go, hold still for about a second. The capture happens by itself; the number or
  the voice confirms it. Do not turn the next page until it has.
- **Manual mode** (space bar, button or pedal) is better for thick books, shaky tables or when you want to straighten
  the page each time.
- Smooth the page from the middle outwards once, then let go. A page that still moves gives a blurred capture.
- If the program says "same page", turn the page; it will not capture the same double page twice.

## Special pages
- **Pictures on glossy paper:** the scanner asks to move the book a few centimetres up or down for a second shot, up to twice. The
  lamps stay where they are, so the reflections can be computed away. Move the book clearly, a few millimetres are
  not enough.
- **Maps, posters and fold-outs:** unfold flat, capture, shift the book by about a third and capture again; both are
  joined. Press *Skip* if one capture is enough.
- **Covers:** switch to *Book cover* and lay the closed book flat; the cover is straightened to its outline. The spine
  has its own mode (stand the book up when asked).
- **Double-page pictures** across the fold are recognised; if not, set the page mode `spread`.

## While scanning (web interface)
- Watch the bar above the status field. It shows **"Please retake"** cards a few seconds after a capture, with a
  thumbnail. **Retake** while the book still lies open at that spot is far cheaper than finding the page later.
- Serious findings are announced aloud; **Sound** in the menu *Set-up* of the scan view silences everything (for a quiet library).
- Set the **book length** (settings, `expected_pages`) to see progress and time left.
- **Monitor** (scan view, menu *Display*) shows a large page counter you can read from a distance.
- Leave the laptop on **mains power**. The program keeps the computer awake while it scans and exports, but a
  battery that runs out in the middle of a book costs time.
- On a slow or small computer switch on **power saving mode** in the settings (fewer worker processes).

## Quicker with the right mouse button
- A task in the **Queue** went wrong or needs another PDF: right click, *Run again differently*.
- The finished files are wanted on a stick or another disk: right click on the book, *Finished files > Copy to*.
- In the **page editor** hold the right button and flick towards a tool. If you black out a lot, set the short right click to *Delete what lies there* or *Undo* (inner circle).
- Several pages with the same fault: *Select* in the Pages view, tick them, right click.

All of it: [Menus on the right mouse button](web-ui.md#menus-on-the-right-mouse-button).

## Long books and several sessions
- Do a **test of four pages first**: check light, dewarping and the cut at the gutter, then scan the rest.
- Scan in sessions of 50 to 100 pages. At the start of a session the program says where the book stands (pages, last
  printed page number). **Turn to the next page before you start**; the page lying open is captured at once in auto mode.
- Between sessions keep the **same set-up**: scanner height, lamp setting, mat, position. Mark the page in the book
  with a slip of paper, not a pen.
- Plan the disk space: about 10 MB per page for the whole project (raw images, kept work and the three PDFs; a 300-page book needs about 3 GB). The
  scan warns below 8 GB free and stops cleanly below 1 GB.
- A copy of the project database is kept after every session (`backup/` in the project folder). The raw images are the
  real data; they are not changed (except by **Black out for good**).
- That copy lies on the same disk as the book. Against a broken disk choose a folder on another one under *Settings > Backups*.
- Export when you are done, or in parts (`jbs export <project> --pages 1-100`). Finished work is kept, so a later export
  only does what changed.
- Look at **Check** before the final export. The report groups the findings by chapter.

## When something looks wrong
| What you see | Likely cause | What helps |
|---|---|---|
| Bright patches on pictures | glossy paper and lamp | page type *Glossy*, move the book when asked, lower the lamp |
| Text cut at the fold | gutter found in the wrong place (hand, object, blank page) | lay the book straight and centred, keep the fold free, retake |
| Lines run uphill or look wavy | page not flat, few text lines | let the page curve naturally, retake; blank and picture pages are estimated from neighbours |
| Missing letters under a hand or object | something lay on the text | keep the text free, retake gently (see [Handling books with care](care-of-books.md)) |
| Page numbers wrong or jumping | object over the number, misread digit | the sequence repairs single misreads; set a label by hand in *Pages* if needed |
| Two identical pages | the same double page was captured twice | delete one in *Pages* (the check names them as double captures) |
| A page looks grey or yellow | the light changed | calibrate again, keep the light constant, retake the stretch |
| Blurred capture | page still moving or camera out of focus | wait for calm, do not touch the scanner, check the focus |

## Software that goes well with jbs
None of this is needed. jbs keeps the computer awake by itself while it scans, processes or exports (macOS, Windows, Linux). A helper only matters for the times in between.
- **Keeping the computer awake for longer**, for example during a long break at the book, or with the lid closed on a laptop that runs the server for days:
  [Amphetamine](https://apps.apple.com/app/amphetamine/id937984704) (macOS, free), [KeepingYouAwake](https://keepingyouawake.app) (macOS, open source), Awake in [PowerToys](https://github.com/microsoft/PowerToys) (Windows), `systemd-inhibit` (Linux).
- **Checking the files jbs writes:** [epubcheck](https://www.w3.org/publishing/epubcheck/) for the EPUB and [veraPDF](https://verapdf.org) for PDF/A. Both are free.
- **Reading and managing the results:** [Calibre](https://calibre-ebook.com) for e-books and [Paperless-ngx](https://docs.paperless-ngx.com) for a searchable archive of documents and receipts.
- **References for research:** [Zotero](https://www.zotero.org) takes the PDF and its metadata; see [research.md](research.md).
- **Camera settings the browser does not offer** (fixed focus, exposure, white balance): the app of the camera maker, or `v4l2-ctl` and `guvcview` on Linux. Set them once, before the first page, and leave them.

## Respect the book and the law
Set the day a borrowed book goes back (*Before the book goes back*), and jbs counts the days and lists what is still missing.
Only scan what you are allowed to. A private copy is not a licence to share. Treat old and library books gently:
never press a brittle spine flat for the sake of a better scan.
