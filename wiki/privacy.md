# Privacy: what stays on your computer

Short version: everything. The program has no account, no cloud and no analytics.

| What | Where it lives | Leaves your computer? |
|---|---|---|
| Camera pictures, pages, PDFs, text | `~/Scans/<project>/` | no |
| Settings, corrections, targets | the project folder and `~/Scans/targets.json` | no |
| The web interface | served by your own computer on `127.0.0.1` only, and refuses requests from other addresses | no |
| Fonts, scripts and images of the interface | shipped with the program, nothing is loaded from the internet | no |
| Update check | once a day the program asks GitHub for the newest release number (a plain request to `api.github.com`, no information about you or your books) | yes, only this request; switch it off with `JBS_NO_UPDATE_CHECK=1` or by creating the file `~/Scans/.no-update-check` |
| Sending a book on | only when you run `jbs send`, `jbs export --send` or add a target yourself; goes to the place you named | only then, only there |
| Diagnostic package | `jbs report` writes a zip on your computer; it holds version, system, camera names, settings and engine events, but no pictures, text, title, author or ISBN; you decide whether to attach it to an issue | no, unless you send it |
| Text recognition | Tesseract runs on your computer | no |

If you share a book (the folder to hand on, a PDF), check what you are allowed to pass on; see [Export](export.md#handing-a-book-on).
