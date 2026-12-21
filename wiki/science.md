# Scientific books

What `export` does for tables, formulas, chemistry and sideways pages. Each part can be switched off in the settings (Text).

## Sideways pages

A wide table, a chart or a plate printed sideways is found on the straightened page and turned: the PDF page is landscape and the text is read upright. A page is only turned when it clearly reads better that way. By hand: the turn button in the [page editor](web-ui.md#the-page-editor), or `POST /api/projects/{name}/pages/{position}/turn` with `{"value": 0 | 90 | 180 | 270 | "auto"}`.

## Tables

Tables with horizontal rules (the usual three-line tables of scientific books) and grids are read once more without their rules and laid into rows and columns:

- in the full text (Markdown) as a table, in the EPUB as a real table
- `pdf/<name>_tables.md` and one CSV per table in `pdf/<name>_tables/`
- searchable in the PDFs like the rest of the page

**Not recognised:** tables without any rule (only spacing or a shaded ground), tables running over two pages are two tables, cells with several lines may become several rows. Check numbers you rely on against the page.

## Formulas

Displayed formulas (on a line of their own) are found and put into `pdf/<name>_formulas.md`, with their picture and the number the book gives them; in the full text they stand at their place. **The text recognition cannot read formulas.** For LaTeX you need an engine; none is part of the program. The first one set up is used:

| Engine | Set up |
|---|---|
| your own command | environment variable `JBS_FORMULA_CMD`; it gets the picture file as last argument and prints LaTeX |
| an HTTP service | `JBS_FORMULA_URL`; the PNG is POSTed, the answer is LaTeX or `{"latex": "..."}` |
| [rapid_latex_ocr](https://github.com/RapidAI/RapidLaTeXOCR) | menu > Components, or `./jbs components --install formulas` ([Install](install.md)) (runs on your computer; it downloads its model on first use) |

The first two are read from the environment only, never from a project or the web page. With `JBS_FORMULA_URL` pictures of your formulas are sent to that address; with a service that is not on your computer they leave it.

With LaTeX, the formula is written as `$$ ... $$` and added to the hidden text of the PDF. Formulas inside running text are not recognised. Engines make mistakes: compare with the picture.

## Chemistry

Common compounds that the text recognition misreads (`H20`, `H2S04`, `Ca(0H)2`) are set right, so that a search finds them. The list is `bookscan/science/compounds.json`. Structural drawings stay pictures; reaction equations on their own line are treated like formulas.

## For programs

| Call | Gives |
|---|---|
| `GET /api/projects/{name}/science` | every table and formula with page, place, cells, text, LaTeX; `?engine=1` also names the formula engine |
| `GET /api/projects/{name}/science/table/{n}.csv` | one table |
| `jbs science <project> [--json]` | the same on the command line |

## A new kind of content

`bookscan/science/` holds one module per kind; each returns blocks (`blocks.py`) that `analyse.py` numbers, saves and places in the text. This is internal on purpose, not a plugin interface yet.
