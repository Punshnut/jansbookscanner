# Checks

`jbs check <p>`, the **Check** view, and every export. Results: `cache/issues.json` and the report.

| Code | Meaning |
|---|---|
| `no_page` | no page found |
| `gutter_wrong`, `gutter_tight`, `gutter_corrected` | the cut at the fold is doubtful or was corrected |
| `crooked` | the text margin is slanted |
| `object_on_text` | a removed object covered text |
| `words_removed` | words that were read are gone from the finished page, or eaten into |
| `finger_left` | a finger is still in the picture, beside the text |
| `large_removal` | a large area looked like an object and was left as photographed |
| `strongly_rotated` | book rotated |
| `cropped` | the page itself is cut by the picture border (clamps or a hand touching the border do not count) |
| `pages_swapped` | a block of pages was scanned out of order (reported once, not as gap plus step back) |
| `few_lines`, `wavy_lines` | dewarping estimated or lines not straight |
| `size_deviates` | page size differs from the others |
| `fragments_removed`, `fragments_left` | stray dark fragments |
| `spread_possible`, `spread_auto`, `fullbleed_auto` | special-page decisions |
| `uneven_light`, `glare`, `ocr_uncertain` | image quality |
| `stitched`, `stitch_failed` | combined captures |
| `double_capture` | same text twice |
| `page_missing`, `folio_duplicate`, `folio_jump`, `folio_backwards` | page number sequence |

**No print is lost unnoticed.** Every word that was read is looked for on the finished page, stroke by stroke where the print is pale. A page that lost
some is drawn once more by itself: without the cleaning of its margins, with its running head left alone, or as a page with pale print (a blurred
shot, grey letters), where nothing that faint is taken for the other side of the sheet. Only what stays away after that becomes a finding.

What the program can judge by measuring is not shown as a finding, only counted in the report: letters at the fold that turn out as wide as the others,
or something taken away outside the type area.

What to do: look at the analysis image, fix the mode or number, or rescan (`--replace`), then export again. Each
finding has a stable `code` and `params`; the UI translates by code.

In long books the report groups the findings by chapter, and the Check view can filter by severity and search.

## Check and repair

Some findings the program can put right itself. **Check and repair** (button in the page overview and the export view, `jbs repair`) lists them with what would change:

| Finding | What happens | Sure? |
|---|---|---|
| a page captured twice (same numbers, same picture) | the better picture stays, the other goes to the trash | yes |
| a page number that is no number ("x", "i", a year) between two that agree | it gets the number in between | yes, with both neighbours |
| a stretch of numbers that counts on from one misread number | the stretch is moved onto the sure number before it | asks (many numbers at once) |
| a page stitched to a page that is no longer there | the broken link is taken out | yes |
| covers and spine judged by an older rule | they are judged again; a spine taken for a cover goes to the end, the better of two shots of one side stays | yes |
| captures out of the order of their numbers | they move to where their numbers say | asks |

With the setting `repair_mode` = `auto` the sure ones are done by themselves (also by the check job); with `ask` nothing happens without a tick. Every run is written to a journal and can be taken back (*Take back*, `jbs repair --undo`). Afterwards the export view says what is out of date and offers to renew only that.

## Health card

The Check view and the report (`<name>_report.md`) start with a short health card of the copy: six ratings - **complete** (no pages missing), **in order** (page numbers follow), **sharp** (no capture much softer than its neighbours, text recognised well), **even** (light and paper brightness steady), **readable** (mean text recognition confidence, after an export) and **clean** (no objects on the text, little glare). Each is ok, check or problem; the card is as bad as its worst rating. A rating that cannot be measured yet (for example readable before the first export) is shown as not measured and does not count.

## Orientation and script

`./jbs orient <project>` asks Tesseract about orientation and script of the text pages. It lists pages that seem turned (the text recognition would read nothing on them) and recommends language data when the book is not in Latin letters: Fraktur (`frk`, `deu_latf`), Greek, Cyrillic, Hebrew, Arabic ... The advice says whether the data is installed and how to add it to `ocr_langs`.

