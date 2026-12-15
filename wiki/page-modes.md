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

Strongly coloured pages become `fullbleed` automatically; if colour runs to the fold on both halves, `spread`.
Change it with `jbs mode <p> <pos> <mode>` or in the page detail view.

## Stitching
`jbs stitch <p> 1 3` joins the pages at these positions (one per capture, about 30 % overlap); the first keeps the
result. `--off` undoes it. If stitching fails, the first capture is used and a warning is shown.

Known limits: creases of fold-outs stay visible; edges of stitched maps can be slightly off.
