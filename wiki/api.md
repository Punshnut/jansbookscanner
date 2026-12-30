# Web API

The server listens on **127.0.0.1** only and checks `Host`/`Origin`. Bodies are JSON objects up to 1 MB; errors are
`{"error": "…"}` with 4xx/5xx. `{p}` is a project folder name.

| Method and path | Purpose |
|---|---|
| `GET /api/projects/{name}/scans` | the separate scans of the book this project belongs to (name, label, pages, last) |
| `POST /api/projects/{name}/scans` | `{"action": "add", "label", "source": "scan"\|"import"}` starts another scan of the book (a project of its own with the same details and setup); `{"action": "detach"}` makes this project a book of its own again |
| `GET /api/projects/{name}/outline` | the headings of the book of the last export: level, text, printed page, place in the book, `dropped`, `original` depth |
| `GET/POST /api/projects/{name}/headings` | the corrections to the headings; POST `{"action": "level"\|"drop"\|"restore"\|"original"\|"add"\|"unadd"\|"reset", "text", "level"}` (`add`: this line of the text becomes a heading of that depth) |
| `GET/POST /api/projects/{name}/reading` | bookmarks and marked words of the reader; POST `{"action": "add", "kind": "page", "key"}`, `{"action": "add", "key", "from", "to", "color"}` (numbers of the words) or `{"action": "add", "key", "text"}`, `{"action": "set", "id", "color", "note"}`, `{"action": "remove"\|"restore", "id"}`; answers `{marks, id}` |
| `GET /api/projects/{name}/precision` | the equal-precision table of the last export (per chapter) |
| `GET /api/health` | tools, OCR languages, free space |
| `GET /api/projects` · `POST /api/projects` `{name, layout, title, folder, …}` | list · create (`folder`: one of `/api/places` or a connected drive; without it the folder for new books) |
| `GET /api/projects/{p}` · `PATCH` `{settings, metadata}` | details (`goal_pages`: pages wanted, with `scan_range` only that part) · change (validated as a whole) |
| `GET /api/projects/{p}/pages` | page list |
| `POST /api/projects/{p}/pages/{pos}/label\|type\|mode` `{label\|type\|mode}` | edit a page |
| `POST /api/projects/{p}/pages/{pos}/move` `{after}` · `/delete` `{whole_capture}` | reorder · trash |
| `POST /api/projects/{p}/pages/{pos}/stitch` `{positions}` or `{clear:true}` | combine captures |
| `POST /api/projects/{p}/restore` `{scan}` · `GET …/trash` | restore · trash |
| `GET /api/projects/{p}/issues` · `GET …/toc` | findings · table of contents |
| `POST /api/projects/{p}/jobs` `{kind: process\|check\|export\|repair, force, ocr, variants}` | background job (`repair` applies the sure repairs of `jbs repair`) |
| `GET /api/remote` · `POST /api/remote {on}` | the jbs Companion on the phone (beta): state, addresses and code; switch it, see [companion.md](companion.md) |
| `GET /api/jobs[/{id}]` | job progress |
| `GET /api/news` · `POST /api/news` `{seen, drop}` | the messages behind the bell, newest first · mark as seen or take away (lists of ids) |
| `GET/POST /api/shutdown` | POST closes the program like Ctrl+C, GET says how far that is |
| `GET/PATCH /api/settings` | settings for all books; `{settings: {...}, reset: [keys] or "all"}` (a project takes the same `reset`) |
| `GET /api/volumes` | the disks of all folders that were set (books, finished files, backups) with free and total space, connected or not; `?project=` marks the disk of that book |
| `GET/POST /api/places` | folders the books are stored in; POST `{action: add\|use\|remove\|default\|finished, path}` (`finished`: the folder for finished files, empty = with the book) |
| `GET /api/places/found` | connected drives that could take books, with their folder `Scans` |
| `GET/POST /api/places/plan` | the disks with their hardware and the choice as it stands; POST `{action: measure, paths}` measures them and proposes `best: {books, work, finished}`, `{action: apply, move}` sets it (`move`: the books that are there too) |
| `GET/POST /api/backup` | all backup folders, how old the backup of each book is, books that exist only there; POST `{action: all}`, `{action: verify, place, book}`, `{action: restore, place, book, state, back?}` (`back`: in the place of the present book). One book: `GET /api/projects/{p}/backup`, and a job of the kind `backup` |
| `POST /api/projects/{p}/jobs` `{kind: "move", to, finished}` | moves the book, its finished files, or both |
| `POST /api/projects/{p}/jobs` `{kind: "copy", to}` | copies the finished files into `<to>/<book>` without a new export; with `{kind: "export", copy_to}` an export does it when it is done, this once |
| `POST /api/projects/{p}/reveal` `{what: "book"\|"files", file}` | shows the folder of the book, or its finished files (`file`: this one marked), in the file manager of the computer jbs runs on; with `open: true` the PDF `file` opens in the PDF program of that computer |
| `POST /api/projects/{name}/jobs` `{kind: "export", check: true}` | the check of the whole book first, then the files, as one job; a job that starts by itself carries `waits_for` (scan, quiet, switch) and `starts_at` |
| `POST /api/jobs/{id}/cancel` | stop a queued or running job (finished parts are kept) |
| `GET /api/components`, `POST /api/components/{id}/install` | what is installed; install or update a listed Python package (header `X-JBS: 1`), see [Install](install.md) |
| `GET /api/projects/{name}/bibliography` | title, people, publisher, year, ISBN ... as read off the book (or sender, date, number of a document: `document: true`), with the scan each comes from. Several names in one field are separated by `;`; `GET /api/projects/{name}` lists them under `people` |
| `POST /api/jobs/{id}/pause`, `/resume`; `GET /api/projects/{name}/perf` | see [Processing](processing.md#small-steps-pause-continue-redo-measure) |
| `GET /api/projects/{name}/science` | tables and formulas of the last export; `/science/table/{n}.csv`, see [Science](science.md) |
| `POST /api/projects/{name}/formulas/edit` | LaTeX typed by hand for a formula: `{page, share, latex}`; kept in `formula_edits.json` and put on the formula at that place at every export (an empty text forgets it) |
| `GET/POST /api/projects/{name}/gaps` | missing pages; POST `{capture, after}` or `{capture, numbers}` sorts a capture in |
| `GET/POST /api/projects/{name}/trash` | captures in the bin of the book; POST `{take: capture}` takes one out (into its gap, or in exchange for the capture that shows the same page) |
| `POST /api/projects/{name}/gaps/wanted` | `{pages: "84-85, 156"}`: pages known to be missing |
| `GET /api/projects/{p}/images/{thumb\|raw\|page\|render\|analysis}/{id}?w=` · `/files/{name}` | images · downloads (files also in parts, with `Range`) |
| `GET /api/projects/{p}/renew` | what the files lack (`stale`, `stale_by`), the pages concerned, about how long renewing takes (`est_s`), whether blacking out removed the files (`cleared`) and what the last look into the new files found (`redact_check`) |
| `POST /api/projects/{p}/same` | looks for the same thing in the whole book: `{key, rect}` (an area of the straightened page, as shares) or `{text}` (several, one per line); `pictures: true` also looks for the picture. `GET .../same/{id}` tells progress and places (`hits`: page, areas, `score`, `sure`), `.../same/{id}/picture?n=` shows one, `POST .../look` looks for the picture afterwards, `.../apply {n: [...]}` blacks the chosen places out (`as: "erase"` erases them on the finished pages instead; `space: "render"` in the first call says that `rect` was marked on the finished page), `.../undo` takes them back |
| `GET /api/projects/{p}/repair` | check and repair: the plan (findings with `id`, `certain`, `text`, `why`), the mode, what is out of date (`stale_by`) |
| `POST /api/projects/{p}/repair/apply` `{ids: [...] \| "sure"}` · `/undo` · `/auto` | apply chosen findings (the journal keeps the last 20 runs) · take the last run back · what is sure unless the mode is `ask` |
| `POST /api/projects/{p}/jobs` also takes `only: ["pdf"\|"text"]`, `redo_ocr` | renew only one group of the export |
| `POST /api/jobs/batch` `{kind, projects: [...], force, ocr, variants, only, redo_ocr}` · `GET /api/jobs/candidates` | several books into the queue · every book with what its files lack and an estimate |
| `POST /api/jobs/{id}/move` `{to: first\|up\|down}` · `POST /api/jobs/resume\|dismiss` | change the place of a waiting job · start or drop what was unfinished at the last end |
| `GET /api/storage` · `GET /api/projects/{p}/storage` · `POST /api/projects/{p}/cleanup` `{level}`, `{parts: [...]}` or `{aside: ["duplicates"]}` | space per book · the folders and files of one book · clear work files |
| `GET /api/cleanup/plan` · `POST /api/projects/{p}/cleanup` `{kinds: [...]}` or `{keep: true}` · `POST /api/cleanup/leftovers` · `POST /api/cleanup/logs` | what could go per book, kind and disk, with megabytes and extra seconds of the next export · remove kinds from a book, or keep it out of every clean-up · remains of moves · old logs |
| `GET /api/projects/{p}/rawgone` · `POST` `{token, confirmed: [looked, copies, final, liability]}` | the finished book before its raw pictures are deleted for good, with a token · delete them |
| `GET /api/projects/{p}/places` · `GET /api/places/suggest?q=` | where the book, its work files and its finished files lie · folders to choose from; `POST /api/places` also takes `{action: "work", path}`, the job `move` also `work` |
| `GET /api/bin` · `POST /api/projects/{p}/bin` · `POST /api/bin/{name}/restore\|purge` · `POST /api/bin/empty` `{confirm, names}` | the bin for books: list (with `days` and `purge_at`) · put a book in · take out or delete for good · empty (only the books named, none that is busy) |
| `GET /api/search?q=&limit=` | full-text search |
| `POST /api/scan/start` `{project, mode, after, replace, layout}` · `GET /api/scan` | start · state |
| `POST /api/scan/pause\|resume\|trigger\|undo\|stop\|skip_shift` · `/mode` · `/kind` `{kind: page\|glossy\|cover}` | control |
| `GET /api/camera/stream` · `/snapshot.jpg` · `GET\|POST /api/camera/overlay` | preview (`stream?plain=1`: without the drawn overlay and with fewer pictures while nothing moves; the outlines come as `outline` in the event stream) |
| `GET /api/events` | server-sent events: `state`, `scan`, `jobs` |

While extra shots are wanted the scan state holds `shift_pending`; events: `shift_needed`, `shift_done`,
`shift_skipped`.

```sh
curl -X POST localhost:8765/api/scan/start -H 'Content-Type: application/json' -d '{"project":"My_Book"}'
```
