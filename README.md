<div align="center">

# jansbookscanner

### Turn the page. Done. Searchable.

**Turn any webcam scanner into a book scanner.** Put the book under it and turn the pages: the pages are
straightened and cleaned, the text is recognised (OCR), and you get searchable PDFs and an EPUB.
Everything stays on your laptop - no cloud, no account, no subscription.

![Status](https://img.shields.io/badge/status-in%20development-orange)
![macOS](https://img.shields.io/badge/macOS-tested-success?logo=apple)
![Linux](https://img.shields.io/badge/Linux-experimental-yellow?logo=linux&logoColor=white)
![Windows](https://img.shields.io/badge/Windows-experimental-yellow)
![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![Lizenz](https://img.shields.io/badge/license-AGPL--3.0-lightgrey)

[Get started](#get-started-in-3-minutes) · [Examples](#how-people-use-it) · [Features](wiki/features.md) ·
[Commands](#commands) · [Tips](wiki/tips.md) · [Limits](#current-limits) · [Docs](wiki/README.md)

</div>

---

## Get started in 3 minutes

You need **[uv](https://docs.astral.sh/uv/)** (fetches Python and all packages), **Tesseract** (text recognition) and a
browser - I recommend **[Firefox](https://www.mozilla.org/firefox/)** or **[Zen](https://zen-browser.app/)**.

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
Tick **German** and **English** in the Tesseract installer and add `C:\Program Files\Tesseract-OCR` to `PATH`.
Or double-click `bookscan/scripts/start-windows.bat`.
</details>

Your browser opens at **http://127.0.0.1:8765**. Check your setup with `./jbs doctor`.

**Run it from anywhere:** `uv tool install .` adds the commands `jansbookscanner` and, for short, `jbs`.

## How people use it

### “The paper is due tomorrow and the book goes back today”
```sh
./jbs                       # press ▶ and turn the pages at your own pace
```
Scan, return the book to the library, click **Export**. Read the PDF later in your reader: highlight, annotate,
search, copy quotes.

### “Where was that sentence about the Twelve Articles?”
```sh
./jbs search "Zwölf Artikel"      # searches every book you have scanned
```

### “Just one chapter for the seminar”
```sh
./jbs new "Seminar Reader" --layout double
./jbs scan Seminar_Reader
./jbs export Seminar_Reader
```

### “I want the cover too”
Switch to ** Book cover** while scanning. If it reflects the lamp, the program asks you to move it again - until
everything has been seen without glare.

 Step by step: [Quickstart](wiki/quickstart.md)

## Features

**[All features and where to read more](wiki/features.md)** - including a checklist for your first book.

| | |
|---|---|
| **Scanning** | page turns detected, best of three · manual by key · light indicator · insert, replace, continue for days |
| **Pages** | gutter detection, dewarping, calm layout · clamps and fingers at the edge removed |
| **Special cases** | book covers and spine, glossy pages, posters, maps, double pages |
| **Output** | three searchable PDFs (colour, gray, b/w) · full text · EPUB · bookmarks and clickable contents |
| **Page numbers** | from context: unnumbered pages count, misreads are corrected |
| **Checks** | reports crooked, covered, missing and duplicate pages, with one-click rescan |
| **Long books** | sessions over days, work while you scan, retake hints with a thumbnail, finished work kept |

**Before your first book:** read the [practical tips](wiki/tips.md) (surface, light, handling the book gently) and the [feature overview](wiki/features.md).

## Scanners and computers

- **Tested:** CZUR ET13S on a MacBook (Apple Silicon).
- **Any camera that shows up as a webcam** (experimental): `./jbs cameras`, then
  `./jbs set <project> camera_name "<name>"` and `width`/`height` `0` for full resolution.
- **Other scanners, phones and scanner apps** (JPEG, PNG, TIFF, HEIC, PDF via [Import](wiki/scanning.md)): I believe it is compatible with many of them, because it only relies on what such devices commonly do - but it is **not tested** beyond the CZUR. If it works for you, or does not, please [tell me](wiki/feedback.md).
- **Mid-range laptops:** the number of worker processes follows cores and memory; 8 GB should do (not measured yet).

## Commands

| Command | Purpose |
|---|---|
| `jbs` | open the web UI |
| `jbs status` · `jbs stop` | is it running? · stop everything |
| `jbs menu` | do it all in the terminal |
| `jbs doctor` · `jbs cameras` | system check · list cameras |
| `jbs new "<title>"` | create a project |
| `jbs scan <p>` | scan (`--after 120`, `--replace 57`, `--kind cover/glossy`) |
| `jbs export <p>` · `jbs check <p>` | create PDFs · check pages |
| `jbs search "<text>"` | search all books |

All commands: [wiki/command-line.md](wiki/command-line.md).

## How it works

```mermaid
flowchart LR
    A[ Capture] --> B[Find gutter] --> C[Dewarp] --> D[Light & objects]
    D --> E[Layout] --> F[OCR & page numbers] --> G[ PDF · EPUB · Text]
```

## Why this exists

Books are being cut apart and thrown away to feed AI training. This project watches that with great concern. A book
is more than its text: paper, binding, typography, the margin notes of a stranger - someone made it, and others kept
it.

jansbookscanner gives students and everyone else a state-of-the-art, open-source tool to digitise their own or
borrowed books for their own use: **the book stays whole**, and its content becomes searchable, quotable and
comfortable to read on modern devices. Nothing is uploaded anywhere.

> Art begins where someone cares enough to make something that did not exist before. Every page you scan was once a
> blank one that a person dared to fill. That is worth protecting - so read it, keep it, and then make your own.

---

## Current limits

- Linux and Windows are experimental - try it and report what happens, issues and pull requests welcome
- Objects lying on the text hide it for good
- Edges of maps and fold-outs are not perfect
- Gutter and cover detection have been tried with one book so far

## Planned: plugins

A small plugin system is planned for later: extra OCR engines, export formats and places to send finished books to (a folder, a document archive, a reference manager). The idea is to keep the plugin interface small, freeze it early and version it separately from the program, so that a plugin written today keeps working. Until then the program stays one package; nothing to install and nothing that runs foreign code.

## Translations

The interface speaks **English, Deutsch, Español** and **Irish**. Adding a language is one JSON file - see
[how to contribute a translation](bookscan/web/lang/README.md). Pull requests welcome.

## Development

See [wiki/development.md](wiki/development.md).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Using AI to contribute? Read [AI_POLICY.md](AI_POLICY.md) first.

## Feedback

I think jansbookscanner works with many more scanners and cameras than the one I own, but I only know that for sure once you tell me. Positive and negative feedback are both very welcome, and I will keep fixing and improving. Open a [GitHub issue](https://github.com/Punshnut/jansbookscanner/issues), or find the contact page (with a GPG key) on my [website](https://feuerbacher.me). Details: [Compatibility and feedback](wiki/feedback.md).

## Support

[Website](https://feuerbacher.me) - [GitHub](https://github.com/Punshnut) - [Donate (Ko-fi)](https://ko-fi.com/janfeuerbacher)

## Licence & fair use

[GNU AGPL 3.0 or later](LICENSE) · © 2026 Jan Feuerbacher

Only scan what you are allowed to - a private copy is not a licence to share.
