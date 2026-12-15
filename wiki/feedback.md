# Compatibility and feedback

I tested jansbookscanner with one scanner, a CZUR ET13S on a MacBook (Apple Silicon), and with photos from that setup. Beyond that I **believe** it is compatible with many other scanners, cameras and scanner apps, because it only relies on what they commonly do:

- a camera that shows up as a webcam (live scanning), or
- files with one picture per page or per double page - JPEG, PNG, TIFF, BMP, WebP, HEIC (with an extra package) or a PDF from a scanner app (see [Import](scanning.md)).

"I believe" is the honest word here: it is not tested on your device. If it works for you, I would like to know. If it does not, I would like to know even more.

## Please tell me

Positive and negative feedback are both welcome:

- **It worked** - which scanner, camera or app, which computer, roughly how many pages. Even one line helps, because it tells others what is known to work.
- **It did not work, or looked wrong** - what you did, what you expected, what happened. A screenshot or one of the pictures that went wrong is the most useful thing you can send (only if the book is yours to share).
- **Ideas and annoyances** - things that are awkward, missing or confusing.

I will keep improving it and publish fixes as they come in.

## How to reach me

- **GitHub issues** (preferred, public, searchable): <https://github.com/Punshnut/jansbookscanner/issues>
- **Website** with a contact form and a GPG key for encrypted messages: <https://feuerbacher.me> (look for the contact page).

The quickest way: click **Report a problem** in the footer of the web UI, or run `./jbs report [project]`. It writes a small zip (version, system, tools, camera names, settings, the last engine events) with **no pictures, no text and no title, author or ISBN**; attach it to your issue. `./jbs fsck <project>` checks a project (database, raw pictures, PDFs); `--seal` records checksums of the raw pictures so later runs notice any change.

`./jbs camera-card [project]` prints a short **camera card** (camera names, picture size, measured resolution, your system) to paste into an issue or to add your scanner to the list of what is known to work - no book content in it.

For a bug report it also helps to include: the output of `./jbs doctor`, the operating system, the camera or scanner name, and the line from `~/Scans/<project>/events.jsonl` around the problem if you are comfortable sharing it. Do not post private or copyrighted pages publicly; send them by the encrypted route instead, or describe the problem.

## Known to work, known not to

| Setup | Status |
|---|---|
| CZUR ET13S, macOS (Apple Silicon) | tested by me |
| Other webcams and book scanners | expected to work, not tested |
| Phone photos and scanner-app files (import) | expected to work, tested with generated files of the same formats |
| Linux, Windows | experimental |

This table grows with your reports.
