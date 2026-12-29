# Progress bars, colours and the gauges of the scan

What the bars and gauges of the web UI show, and why they look the way they do. They are in the queue tab, in the floating bar at the bottom left, in the export view, in the scan view and on the closing screen.

## The two bars of an export

An export has ten stages (straightening, weak pages, rendering, text recognition, tables and formulas, page numbers, three PDFs, full text and extras). Two bars show it:

- **The upper, thin bar** is the stage that runs now (how many of its pages are done). It starts again at every stage.
- **The lower, thick bar** is the whole export. Fine lines mark the borders between its stages, and a light field on the track shows the stage that runs now, so you see how much of it is still to come.

A tooltip on the lower bar says "step 4 of 10" and the real percentage. Pausing makes both bars warm and still. A finished export stays for a few seconds with both bars full, and the light then comes from the lower one.

**The whole bar is drawn on a changed scale on purpose.** The first half of the work is drawn shorter (half of the work is about a quarter of the bar), the middle a little shorter, and the last steps are drawn out (the last quarter of the work takes half the bar). It looks better, and it fits the time better, because the last steps tend to hang a little. The tooltip gives the real value. The upper bar stays linear.

## The colours of the work

Each stage has colours of its own, in the order of the work, so you can see at a glance what is going on and what has been done:

| Work | Colours |
|---|---|
| Straightening pages | blue, sky blue, mint |
| Weak pages, rendering | mint, green, cyan |
| Reading the text | cyan, blue, violet |
| Tables, page numbers | violet, rose |
| PDFs | rose, amber |
| Full text and extras | rose |

The beginning is lively (blue, green, cyan), the end is warm. The colours melt into each other without grey in between (they are mixed in a perceptual colour space), and they stay where they are while the bar grows. The upper bar starts with the last colour of the stage before and flows into the colours of its own stage. The lower bar needs no memory: its colours follow from the shares of the stages, so it looks the same after you reload the page.

Bars that know no stages (the work in the background, the folded bar, the progress of pages in the scan view) show the colours of what they did in the parts where it happened.

The palettes exist for all four looks (light or dark, cozy or clean).

## The glow

Only the glow moves, never anything on the bar. The upper bar has a soft spot of its own colours that glows around the bar and travels slowly along the fill: it fades in at the start of its way, runs, and fades out at the end, always inside the fill. It carries exactly the colour of the bar at the same place. The lower bar has a faint glow of its own that stands still. A paused bar has none. If your system asks for less motion, the spot is off.

The bars are flat and square on purpose.

## The status field of the scan

The field at the top of the scan view says what the book recognition does: *Turn the page*, *Hold still*, *Saved*, *Problem*, *Ready*. Each state tints the field a little and has a strip at its foot whose two colours flow into each other (blue and cyan, violet and rose, teal and cyan, coral and amber). While the picture settles, a ring fills up over the calm time.

## The calm of the book

Under the live picture, a gauge shows how still the book lies. Its zones come from the settings *Calm below* and *Moving above*: cyan is calm, violet is the in-between, rose is moving. A small diamond shows the movement now (the scale bends, so that small movements show), and a thin line under it fills while the book has been calm. When it is full, the picture may be taken after the calm time of the settings, and the gauge glows. In automatic mode the calm is judged by the movement averaged over half a second, so a single flickering frame does not start the waiting again.

## The lamp

The lamp next to the page count says whether everything is right with the light and the book: it looks at the light, at the rotation of the book (from 3 degrees on) and at its movement. The colours are teal (all right), orchid (look at it) and coral (act); the form says it as well (circle, triangle, square). There is no traffic light on purpose.

## The strip of the last captures

At the right of the scan view the last captures of the session show as the **pages that were made of them** (straightened and evened), not as the raw pictures. Each capture is there at once, with its raw picture faded behind it, and the pages come in as soon as they are computed. A small label says which page was found (L or R). The strip scrolls sideways. A click opens the capture large: *Page*, *Filled in* (tinted: what was replaced, so that a clamp or a hand that was too close to the print shows) and *Raw*; there is also a button to retake it.

## What the bell holds

The list behind the bell keeps what happened, also while no browser was open: a finished or failed export, a finished check, a scan that ended, a disk that runs full, work in the background that keeps failing. There is one line per book and subject, a newer one takes the place of the older, and *Show* leads to the place it is about. A line counts as unread until you have looked at the list. Remove a message with its cross, or all of them at once. Small words of confirmation ("Saved") only float past and are not kept.

## Messages that follow what is going on

A message like "Still to scan while the book is here: pages 240-241" belongs to a condition. It appears once, changes its text by itself, and disappears when the condition is over (also while you scan, as soon as the page numbers of the new captures have been read). It does not pop up again and again: if it returns within five minutes it comes back quietly into the notice column and the bell.

## For developers

The principles (flat, nothing on the bar, glow only around it, colours by work, the drawn scale) are kept in the maintainers' design notes. The look is checked by pictures of all states in all four looks (and of a whole run of the animation) and by measuring the glow with numbers (colour equal to the bar, fade in and out, no edges, nothing on the bar, the scale).
