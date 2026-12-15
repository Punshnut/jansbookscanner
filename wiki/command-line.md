# Command line

`jbs <command> [options]` (long form: `jansbookscanner`). Without a command the web UI opens. `-h` explains every
command. Projects are addressed by folder name in `~/Scans`, or by path.

| Command | Purpose |
|---|---|
| `start [--port N] [--no-browser] [--keep]` | open the web UI; the server ends with its terminal unless `--keep` |
| `stop` · `status` | stop or list running servers |
| `menu` | interactive terminal menu |
| `doctor [--no-camera]` · `cameras` | system check · list cameras |
| `probe-pedal [--seconds N]` | show which key a foot pedal sends (needs `pynput`) |
| `new <name> [--layout double\|single] [--base DIR] [--title --author --year --publisher --isbn --language --keywords]` | create a project |
| `list` · `info <p>` · `pages <p>` | projects · summary · page list |
| `scan <p> [--mode auto\|manual] [--after N] [--replace N] [--kind page\|glossy\|cover] [--no-preview]` | scan |
| `process <p> [--force]` | process pages without creating PDFs |
| `check <p> [--force] [--no-ask]` | self-check, offers to rescan |
| `export <p> [--variants color,gray] [--no-ocr] [--force] [--no-ask]` | PDFs, text, report |
| `export-all [p ...]` | export several projects one after another |
| `search "<text>" [--limit N]` | full-text search across all exported books |
| `meta <p> --title …` · `set <p> <key> <value>` | metadata · [settings](settings.md) |
| `label <p> <pos> <number>` | set a printed page number (`auto` to reset) |
| `type <p> <pos> text\|image\|blank\|chapter\|mixed\|toc\|auto` | force the page type |
| `mode <p> <pos> auto\|normal\|fullbleed\|spread\|glossy\|cover` | [page mode](page-modes.md) |
| `stitch <p> <pos> <pos> … [--off]` | combine several captures into one image |
| `move <p> <pos> <after>` · `delete <p> <pos> [--capture]` · `restore <p> <scan>` | reorder, trash, restore |
| `toc <p> [--json]` | show the detected table of contents |
| `calibrate <p> [--level N]` | lamp profile from a white sheet |

Keys in the preview window: **space/enter** capture · **m** auto/manual · **g** glossy · **c** cover ·
**n** skip second shot · **p** pause · **u** undo · **r** redo · **q** quit.

```sh
jbs new "My Book" && jbs scan My_Book && jbs export My_Book
jbs scan My_Book --replace 57
jbs scan My_Book --after 120
```
