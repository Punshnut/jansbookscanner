# Page modes

| Mode | For | Behaviour |
|---|---|---|
| `auto` | default | the program decides |
| `normal` | text pages | full pipeline |
| `fullbleed` | full-page picture, map, poster | no light/object correction, mat cropped, own page size |
| `spread` | picture across the gutter | one wide PDF page |
| `glossy` | shiny pages | like `fullbleed` |
| `cover` | closed book | straightened to its outline (single captures only) |
| `spine` | standing book | straightened strip, joined from several shots |
| `flap` | text on the flap of a jacket | cut out along its four sides, own size, colours kept, text read like a page |
| `foldout` | map, plan or picture that folds out over two, three pages | cut out and laid flat, own size, joined from as many shots as it needs, numbered as a figure |

Strongly coloured pages become `fullbleed` automatically; if colour runs to the fold on both halves, `spread`.
Change it with `jbs mode <p> <pos> <mode>` or in the page detail view.

## Flaps and fold-outs
Both have a size of their own and no page number, so they never disturb the numbering of the pages around them.

- **While scanning:** choose *Flap with text* or *Fold-out* under **Kind** (`jbs scan <p> --kind foldout`) and take the
  picture with the book lying open and the sheet folded out. If the sheet reaches out of the picture, or a hand or a reflection
  hides part of it, jbs asks for another picture; let the pictures overlap by about a third. They all belong to this one sheet.
  It stops by itself when the sheet is complete, or press *Finish now*. Then the kind switches back to normal pages.
- **Already scanned as a double page:** set the mode of that half (left or right) to `flap` or `foldout`. The other half
  stays an ordinary page.
- **Already scanned in several captures:** set the first one to `foldout`, then stitch them (below). The camera pictures are
  joined anew: every place comes from the picture that shows it best, without glare and hands.
- **Their place:** the front flap follows the front cover, the back flap comes before the spine and back cover. A front flap folds
  out to the left, a back flap to the right; if that is judged wrongly, set it in the page detail view. A fold-out stays behind
  the page it was scanned after, also when the book is sorted by page numbers.
- **In the export:** the text of a flap is part of the full text. A fold-out is a numbered figure with its place
  ("Fold-out after page 48"), a bookmark in the PDF and a file in the pictures folder. PDF readers show the names *Flap front*,
  *Foldout 1* where other pages show their number.

A sheet that runs across the fold of the book over the whole opening is taken with the kind *Fold-out*, not as a double page.

## Stitching
`jbs stitch <p> 1 3` joins the pages at these positions (one per capture, about 30 % overlap); the first keeps the
result. `--off` undoes it. If stitching fails, the first capture is used and a warning is shown.

Known limits: creases of fold-outs stay visible; print that lies under a clamp or a finger in every picture stays hidden; edges of stitched maps can be slightly off.
