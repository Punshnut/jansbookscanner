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
| Diagnostic package | `jbs report` writes a zip into the `reports` folder inside your Scans folder; it holds version, system, camera names, settings and engine events, but no pictures, text, title, author or ISBN; you decide whether to attach it to an issue | no, unless you send it |
| Text recognition | Tesseract runs on your computer | no |
| Language data for the text recognition | only when you press **Download** for one language in Components (or run `jbs langdata get <pack>`); the file comes from the project's GitHub page (`github.com/Punshnut/jansbookscanner`, release `langdata-1`), is checked against a size and SHA-256 that ship with the program and is stored in `~/Scans/langdata/` | yes, only the request for that file, only then |
| ISBN look-up | only when you press **Look up ISBN online** (or run `jbs bib <p> --online`); asks the German National Library | yes, only the ISBN, only then |

If you share a book (the folder to hand on, a PDF), check what you are allowed to pass on; see [Export](export.md#handing-a-book-on) and [Legal notes](legal-notes.md).

## The web page on your computer

The server listens on `127.0.0.1` only: nothing outside your computer can reach it, and its traffic never goes over a network. That is why it uses plain HTTP; a self-made certificate for HTTPS would add browser warnings without protecting anything. It answers only its own page: other websites in the same browser, and other local servers, are refused, and it cannot be shown inside a foreign frame.

## Blacking out

An area that is blacked out leaves the files at once: the straightened page is painted over, and renderings, recognised text, previews, earlier exports are removed, together with the copies jbs itself put into other folders. A copy on a disk that is not connected is remembered and removed after the first export once the disk is back. Before new files are written, the program checks that no recognised word lies under a black area. The raw pictures stay in your project; so do `.jbs` archives and backups, which contain them, and any file you copied or sent elsewhere yourself. Delete those yourself if the content must be gone for good.

The page editor can look for the same words, stamps or stickers in the rest of the book and offers them beside the original (see [the web interface](web-ui.md)). What is looked for is kept in the memory of the program only, for an hour at most, and never written to a file. A search finds what the text recognition has read and what looks alike; handwriting and badly read places can be missed, so look through the pages before you pass a book on.

A page can be straightened again later: with another setting, by a newer version, or because a better shot takes its place. The black areas are then looked for by the print around them and move with it. If a place cannot be found again for sure, jbs makes no files and names the scan, so that you can mark it anew.

## Blacking out for good

The ordinary blacking out keeps the raw picture, so it can be taken back. **Black out for good** (in the page editor and the page window) cannot: the area is painted black in the camera pictures themselves. Everything made from them, earlier export files, database backups, saved `.jbs` archives of the book, notes that quote the page and discarded pictures that show it are destroyed.

It takes two steps. First the camera pictures are shown with what will be painted; drag over a picture to black out more. Then tick that every picture was checked and type the confirmation word. Look closely: the place on the camera picture is found by matching the letters around it.

What the program cannot reach: Time Machine and other backups, disk snapshots, synced folders, files you passed on. On an SSD old blocks can stay behind.
The backups of jbs itself ([Backups](settings.md#backups)) lose their older states with the next backup; a drive that is not connected keeps them until then.



## QR codes in a book

The export reads QR codes on the pages but never opens an address. Only `jbs links BOOK --check` asks the web addresses of the codes, once each and after you have said yes; it sends an ordinary request without any data of the book.

## Language data

The packages carry the Tesseract language data of the interface languages; other languages are loaded one at a time, only when you click for that language (Components > Text recognition languages, or `jbs langdata get <pack>`). A file that does not match its checksum is refused and removed. The *fulloffline* packages carry all languages and need no download at all. Components also installs optional Python packages only when you click, and says so.

## Where jbs writes

jbs writes only inside the Scans folder you gave it (also when that folder is on an external drive), and to folders you name yourself (a copy target, a backup folder, `--out`). It does not change other files. Short-lived work files of the text recognition and the PDF tools live in the system's temporary folder and are removed again. If the drive of the Scans folder is not plugged in, jbs says so and creates nothing at its place. The third-party library for formulas (onnxruntime) may touch a marker file of its own in the user's library folder; it is not part of jbs.

Two logs are kept in the Scans folder, and neither leaves your computer. `_log/jbs.log` is small and plain: start and end of the program, every job with its duration, warnings and errors (with the names of your books, not their text). `_flight/` is the detailed record of the test phase: what was clicked, how long everything took, a few reduced camera pictures that were refused, and how many words each page has; it is thinned out after 14 days, and `JBS_FLIGHT=0` before the start switches it off.
