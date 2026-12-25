# Third-party software and fonts

jansbookscanner is free software under the [GNU AGPL 3.0 or later](LICENSE), © 2026 Jan Feuerbacher. It stands on the work of the projects below. Each keeps its own licence; none of them restricts what you may do with jbs beyond what the AGPL already says. Versions are those the program was tested with; the licence of the version you install is the one that counts.

## Python packages (installed by pip, uv or Homebrew; part of the packaged apps)

| Package | Used for | Licence |
|---|---|---|
| OpenCV (`opencv-python`) | image processing, camera | Apache-2.0 (the wheels also carry FFmpeg under LGPL-2.1) |
| NumPy | arrays | BSD-3-Clause (and compatible parts) |
| SciPy | geometry, fitting | BSD-3-Clause |
| Pillow | image files | MIT-CMU (HPND) |
| img2pdf | lossless PDF from images | LGPL-3.0 |
| pikepdf (with qpdf) | editing PDFs | MPL-2.0 (qpdf: Apache-2.0) |
| rich | terminal output | MIT |
| fpdf2 (optional, reflowed PDF) | typesetting | LGPL-3.0 |
| Pyphen (optional) | hyphenation | GPL-2.0+ or LGPL-2.1+ or MPL-1.1 (we use it under the LGPL/MPL option) |
| pynput (optional) | foot pedal in the terminal | LGPL-3.0 |
| pillow-heif (optional) | iPhone pictures (HEIC) | BSD-3-Clause (libheif: LGPL-3.0) |
| rapid_latex_ocr (optional) | formulas as LaTeX | Apache-2.0 |

The libraries are used unmodified and as separate packages, so the LGPL and MPL conditions are met by their own licence texts, which travel inside the packages (`*.dist-info/`) and the packaged apps.

## Programs

| Program | Used for | Licence |
|---|---|---|
| Tesseract OCR | text recognition | Apache-2.0 |
| Tesseract language data (`tessdata_fast`: deu, eng, spa, gle, osd) | the languages shipped in the packages | Apache-2.0 |
| Python | runtime | PSF License |
| PyInstaller | builds the packaged apps (build time only) | GPL-2.0+ with an exception that allows any program to be bundled; the bootloader in the packages carries that exception |
| FFmpeg, Ghostscript (optional, **not** shipped) | camera names, flip-through video, PDF/A | LGPL/GPL, AGPL (Ghostscript); installed by you from your package manager and only called as programs |

## Fonts

All fonts that jbs ships are free under the **SIL Open Font License 1.1** (the licence texts are next to the files). They are unmodified copies of the official releases.

| Font | Used for | Where | Authors |
|---|---|---|---|
| Libertinus Serif and Sans | wordmark, headings, reflowed PDF | `bookscan/fonts/` | The Libertinus Project Authors |
| Inter (optional) | interface font on request | `bookscan/fonts/ui/` | The Inter Project Authors |
| Source Sans 3 (optional) | interface font on request | `bookscan/fonts/ui/` | Adobe (Reserved Font Name "Source") |

The interface otherwise uses the fonts of your computer, which jbs does not distribute. No fonts from Google Fonts and no fonts without a free licence are used. Where each file comes from (address and SHA-256) is in `bookscan/fonts/SOURCES.txt` and `bookscan/fonts/ui/SOURCES.txt`.

## Data and text

- The recognition rules, profiles, region data (`bookscan/profiles/`), compound list and heading words are written for this project and covered by its licence.
- The web interface loads nothing from the internet: no external fonts, scripts, images or trackers.
- Test pictures in `tests/fixtures` are sample captures used only to run the tests.

## Corresponding source (AGPL)

The source of every release, exactly as built, is attached to the release as `jansbookscanner-<version>-source.tar.gz` and lives in the public repository. If you run a modified version for others over a network, the AGPL asks you to offer them your source as well.
