<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/wordmark-dark.svg">
  <img src="assets/wordmark-light.svg" alt="jansbookscanner" height="64">
</picture>

### Your books, searchable. On your machine.

**Turn any webcam scanner into a book scanner.** Put the book under it and turn the pages. The program straightens and
cleans each page, reads the text (OCR) and gives you searchable PDFs, plus an EPUB and the full text (both beta). Everything stays on your computer:
no cloud, no account, no subscription.

![Status](https://img.shields.io/badge/status-in%20development-orange)
![macOS](https://img.shields.io/badge/macOS-tested-success?logo=apple)
![Linux](https://img.shields.io/badge/Linux-experimental-yellow?logo=linux&logoColor=white)
![Windows](https://img.shields.io/badge/Windows-experimental-yellow)
![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![License](https://img.shields.io/badge/license-AGPL--3.0-lightgrey)

[Get started](#get-started-in-3-minutes) · [Examples](#how-people-use-it) · [Features](wiki/features.md) ·
[Commands](#commands) · [Tips](wiki/tips.md) · [Limits](#current-limits) · [Docs](wiki/README.md)

</div>

---

> **Be gentle with books.** jbs never needs you to press, clamp, bend or cut a book. Support it in a cradle, open it only as far as it opens by itself, and stop if it resists. Rare, old or fragile books belong in the hands of a library or a conservator. Please read [Handling books with care](wiki/care-of-books.md) before your first book.

## Get started in 3 minutes

You need **[uv](https://docs.astral.sh/uv/)** (it fetches Python and every package), **Tesseract** (text recognition) and a
web browser. I recommend **[Firefox](https://www.mozilla.org/firefox/)** or **[Zen](https://zen-browser.app/)**.

<details open>
<summary><b>macOS</b></summary>

```sh
brew install uv tesseract tesseract-lang ffmpeg
cd jansbookscanner
./jbs
```
Or double-click `bookscan/scripts/start-macos.command`.
</details>

<details>
<summary><b>Linux</b> (experimental)</summary>

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh
sudo apt install tesseract-ocr tesseract-ocr-deu tesseract-ocr-eng ffmpeg
cd jansbookscanner
./jbs
```
</details>

<details>
<summary><b>Windows</b> (experimental)</summary>

```powershell
winget install astral-sh.uv UB-Mannheim.TesseractOCR Gyan.FFmpeg
cd jansbookscanner
.\jbs.cmd
```
In the Tesseract installer, tick **German** and **English**, and add `C:\Program Files\Tesseract-OCR` to your `PATH`.
Or double-click `bookscan/scripts/start-windows.bat`.
</details>

Your browser opens at **http://127.0.0.1:8765**. To quit: the menu at the top right, or in the terminal `q` and Enter, or Ctrl+C. Run `./jbs doctor` to check your setup.

**Run it from anywhere:** `uv tool install .` adds the commands `jansbookscanner` and, for short, `jbs`.

## One book, or a whole shelf

For the **one-off**: one book or one huge document, with nothing to set up beyond the camera. And for the **long run**: many books over days, or large stacks of receipts and bookkeeping papers, with projects, background processing, pedal and keys, a command line and delivery to your archive. What works today and what is still planned: [One-off or long-running](wiki/workflows.md).

## Documents too

The same program takes loose sheets: letters, files, forms, archive material. Any camera that shows up as a webcam
works, and existing photos, TIFF files and scanned PDFs can be imported.

**Works today:** one sheet per capture (profile `sheet`), straightened and cleaned, searchable PDF with OCR, full text (beta),
several shifted captures stitched into one large page (maps, posters), checksums and a provenance seal, delivery to a
folder or Paperless-ngx, paper format detection (A4, A5, A6, Letter; the sheet is straightened by its four corners),
several documents in one go. The raw pictures are not changed (only **Black out for good** does that, on request). It is
built and tried on books; how exact it is on A4 sheets has not been measured yet.

**Planned:** a measured error for straightness and size, front and back sides, very long originals (receipts, scrolls).

## Made for long documents

The name says book scanner because a book is the demanding case: hundreds of pages, several sittings, and every page has
to be there. The same is true of a court file, a dissertation with its appendices, a parish register or years of minutes.
Page 517 matters as much as page 1, often more, since it may be the one somebody cites.

| Over a long job | What the program does |
|---|---|
| Stop and continue another day | It tells you where you were. |
| A page taken twice or skipped | Pages are recognised by their content, the printed numbers are watched for gaps. |
| Something goes wrong while scanning | It says so while the page is still in front of you. |
| Disk, database, originals | Space is forecast, the database is copied along the way, raw pictures are not changed. |
| Showing what a copy was made from | Checksums tie the finished files to the raw pictures. |

So far it has been tried on four real books of about 280 to 1,300 pages, all of them in German, and in synthetic runs.

## How people use it

### "The paper is due tomorrow and the book goes back today"
```sh
./jbs                       # press the start button and turn the pages at your own pace
```
Scan the book (where the law of your country allows a copy for private or study use), return it to the library, click **Export**. Later, read the PDF in your usual reader: highlight,
annotate, search and copy quotes.

### "Where was that sentence about the Twelve Articles?"
```sh
./jbs search "Zwölf Artikel"      # searches every book you have scanned
```

### "Just one chapter for the seminar"
```sh
./jbs new "Seminar Reader" --layout double
./jbs scan Seminar_Reader
./jbs export Seminar_Reader
```

### "I want the cover too"
Switch to **Book cover** while scanning. If the cover reflects the lamp, the program asks you to move the book
again, until every part has been captured without glare.

### "I want to hand the book on"
```sh
./jbs export Seminar_Reader --vitrine
```
This also writes a folder you can pass on (your own work, public-domain books, or what you have permission to share): open `index.html` in any browser, with no server and no internet connection.
Readers turn the pages, search the whole text and copy a citation.

Step by step: [Quickstart](wiki/quickstart.md)

## Features

**[All features and where to read more](wiki/features.md)** - including a checklist for your first book.

| | |
|---|---|
| **Scanning** | page turns detected, best of three shots · manual trigger by key · light indicator · insert, replace or continue over several days |
| **Pages** | gutter detection, dewarping, a calm layout · fingers and things at the edge removed |
| **Special cases** | covers and spines, jacket flaps, fold-out maps, glossy pages, posters, maps, double-page spreads |
| **Output** | searchable PDFs (colour, grey, black and white, without paper structure, or compact) · full text (beta) · EPUB (beta) · CBZ · bookmarks and clickable contents |
| **Text** | page numbers read from context · second opinion on doubtful words · corrections by hand that survive a new export |
| **Checks** | a health card and a list of problems (crooked, covered, missing and duplicate pages) with one-click rescan |
| **Long books** | sessions over days, processing while you scan, retake hints with a thumbnail, nothing lost on a crash |
| **Editing** | a built-in image editor for book pages: erase, recolour, crop, black out, layers · every edit is kept beside the photograph and logged |
| **Trust** | no AI in the pictures: nothing is generated or redrawn · on wish an [unaltered photo scan](wiki/export.md#unaltered-photo-scan) without clean-up and edits · the raw pictures are not changed (except by **Black out for good**); an optional seal ties every file to them (checksums, GPG signature) |
| **Profiles** | book, magazine, notebook, loose sheets, album, comic, and for the output: reading, research, archive, small |
| **Sharing** | a folder to hand on, send to Paperless-ngx, Calibre or any folder, citations (BibTeX, CSL-JSON) |

**Before your first book:** read the [practical tips](wiki/tips.md) (surface, light, handling the book gently) and the [feature overview](wiki/features.md).

## Scanners and computers

- **Tested:** the CZUR ET13S on a MacBook (Apple Silicon).
- **Any camera that shows up as a webcam** (experimental): run `./jbs cameras`, then
  `./jbs set <project> camera_name "<name>"`, and set `width` and `height` to `0` for full resolution.
- **Other scanners, phones and scanner apps** (JPEG, PNG, TIFF, HEIC, PDF via [Import](wiki/scanning.md)): I believe the program works with many of them, because it relies only on what such devices commonly do. It is **not tested** beyond the CZUR, though. Whether it works for you or not, please [tell me](wiki/feedback.md).
- **Mid-range laptops:** the number of worker processes follows your cores and memory. 8 GB should be enough, but I have not measured it yet.

## Commands

| Command | Purpose |
|---|---|
| `jbs` | open the web interface |
| `jbs status` · `jbs stop` | is it running? · stop everything |
| `jbs menu` | do it all in the terminal |
| `jbs doctor` · `jbs cameras` · `jbs preflight <p>` | check the system · list cameras · check before a whole book |
| `jbs new "<title>"` | create a project |
| `jbs scan <p>` | scan (`--after 120`, `--replace 57`, `--kind cover/glossy`) |
| `jbs export <p>` · `jbs check <p>` | create the PDFs and more · check the pages |
| `jbs search "<text>"` | search all your books |
| `jbs mat` · `jbs report` | print a calibration sheet · write a diagnostic package for a bug report |

All commands: [wiki/command-line.md](wiki/command-line.md).

## How it works

```mermaid
flowchart LR
    A[Capture] --> B[Find gutter] --> C[Dewarp] --> D[Light & objects]
    D --> E[Layout] --> F[OCR & page numbers] --> G[PDF · EPUB · Text]
```

## Why this exists

Books are being cut up and thrown away to feed AI training. I watch this with real concern. A book is more than its text: the paper, the binding, the typography, a stranger's notes in the margin. Someone made it, and others kept it.

jansbookscanner gives students and everyone else a modern, open-source tool for digitising their own or borrowed
books for personal use. **The book stays whole**, and its content becomes searchable, quotable and pleasant to read on
any device. Nothing is uploaded anywhere.

> Art begins where someone cares enough to make something that did not exist before. Every page you scan was once a
> blank one that a person dared to fill. That is worth protecting: read it, keep it, and then make something of your own.

## How it is built

No machine-learning model is trained or bundled: the page processing is classical image processing (OpenCV, NumPy, SciPy) and the text recognition is [Tesseract](https://github.com/tesseract-ocr/tesseract). Everything was developed and tuned on real books scanned by hand. Drawn pages appear only in unit tests and in the small sample book, and no scan of yours is ever used for anything but your own copy.

---

## Current limits

- Linux and Windows are experimental. Please try them and report what happens; issues and pull requests are welcome.
- Objects lying on the text hide it for good.
- The edges of maps and fold-outs are not perfect yet.
- Gutter detection has been tried on three books, cover and spine detection on very few.

## Planned: plugins

A small plugin system is planned for later: extra OCR engines, export formats and places to send finished books (a folder, a document archive, a reference manager). The plan is to keep the plugin interface small, freeze it early and version it separately from the program, so that a plugin written today keeps working. Until then the program stays a single package that installs nothing extra and runs no foreign code.

## Translations

The interface speaks **English** and **German**, and in beta **Spanish, Irish, French, Italian, Dutch, Portuguese (Portugal and Brazil), Spanish (Mexico), Polish, Czech, Swedish, Danish, Finnish, Hungarian, Romanian, Turkish, Russian, Ukrainian, Greek** and **Bulgarian** (a native speaker has not read them yet; missing texts fall back to English). Adding a language takes one JSON file; see
[how to contribute a translation](bookscan/web/lang/README.md). Pull requests are welcome.

## Development

See [wiki/development.md](wiki/development.md).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). If you use AI to contribute, please read [AI_POLICY.md](AI_POLICY.md) first.

## Feedback

I believe jansbookscanner works with many more scanners and cameras than the one I own, but I will only know for sure once you tell me. Positive and negative feedback are equally welcome, and I will keep fixing and improving. Open a [GitHub issue](https://github.com/Punshnut/jansbookscanner/issues), or find the contact page (with a GPG key) on my [website](https://feuerbacher.me). Details: [Compatibility and feedback](wiki/feedback.md).

## Support

[Website](https://feuerbacher.me) - [GitHub](https://github.com/Punshnut) - [Donate (Ko-fi)](https://ko-fi.com/janfeuerbacher)

## Licence and fair use

[GNU AGPL 3.0 or later](LICENSE) · © 2026 Jan Feuerbacher · [Third-party software and fonts](THIRD_PARTY.md)

Only scan what you are allowed to scan. A private copy is not a licence to share. jbs comes without any warranty; what you do with your books and files is your own responsibility, and results (text, numbers, tables) should be checked against the book. More: [Legal notes and disclaimer](wiki/legal-notes.md) and [Handling books with care](wiki/care-of-books.md).
