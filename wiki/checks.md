# Checks

`jbs check <p>`, the **Check** view, and every export. Results: `cache/issues.json` and the report.

| Code | Meaning |
|---|---|
| `no_page` | no page found |
| `gutter_wrong`, `gutter_tight`, `gutter_corrected` | the cut at the fold is doubtful or was corrected |
| `crooked` | the text margin is slanted |
| `object_on_text` | a removed object covered text |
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

What to do: look at the analysis image, fix the mode or number, or rescan (`--replace`), then export again. Each
finding has a stable `code` and `params`; the UI translates by code.

In long books the report groups the findings by chapter, and the Check view can filter by severity and search.

## Health card

The Check view and the report (`<name>_report.md`) start with a short health card of the copy: six ratings - **complete** (no pages missing), **in order** (page numbers follow), **sharp** (no capture much softer than its neighbours, text recognised well), **even** (light and paper brightness steady), **readable** (mean text recognition confidence, after an export) and **clean** (no objects on the text, little glare). Each is ok, check or problem; the card is as bad as its worst rating. A rating that cannot be measured yet (for example readable before the first export) is shown as not measured and does not count.

## Orientation and script

`./jbs orient <project>` asks Tesseract about orientation and script of the text pages. It lists pages that seem turned (the text recognition would read nothing on them) and recommends language data when the book is not in Latin letters: Fraktur (`frk`, `deu_latf`), Greek, Cyrillic, Hebrew, Arabic ... The advice says whether the data is installed and how to add it to `ocr_langs`.

