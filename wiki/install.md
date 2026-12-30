# Installing and updating

What the program needs, what it can use in addition, and the commands. To see what is on your computer:

```sh
./jbs components      # everything, with version and command
./jbs doctor          # a full check, also camera and light
```

In the browser: menu (top right) > **Components**. The optional Python packages can be installed and updated there with a click; programs of the system are installed with the command shown, in a terminal.

## With Homebrew (after the first release)

```sh
brew install --cask Punshnut/jansbookscanner/jansbookscanner   # the macOS app (Apple Silicon), same as the .dmg
brew install Punshnut/jansbookscanner/jansbookscanner          # command line and browser interface (macOS and Linux); `jbs` starts it
```

The cask brings its own Tesseract with it (the languages below are inside the app); the command line formula uses the Tesseract of your Homebrew (`brew install tesseract-lang` for more languages). Update with `brew upgrade`. Your scans in `~/Scans` are never touched by an update or an uninstall.

## Needed (when you run from the source folder)

| Program | macOS | Windows (experimental) | Linux (experimental) |
|---|---|---|---|
| uv (fetches Python and all packages) | `brew install uv` | `winget install astral-sh.uv` | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| Tesseract with German and English | `brew install tesseract tesseract-lang` | `winget install UB-Mannheim.TesseractOCR` (tick German and English) | `sudo apt install tesseract-ocr tesseract-ocr-deu tesseract-ocr-eng` |

## Text recognition languages

- **The packages (.dmg, Windows, AppImage, .deb)** carry the Tesseract data for German, English, Spanish, Irish, French, Italian, Dutch, Portuguese, Polish, Czech, Swedish, Danish, Finnish, Hungarian, Romanian, Turkish, Russian, Ukrainian, Greek and Bulgarian, plus the script detection. Nothing has to be installed. Another language can be loaded on a click: **Components > Text recognition languages** (or `jbs langdata get <pack>`) fetches that one file from the project's GitHub page into `~/Scans/langdata/`. The packages named *fulloffline* (a second download beside the normal one, several hundred MB larger) carry every language and need no network at all.
- **Source folder and Homebrew:** the data of your own Tesseract is used (`brew install tesseract-lang` brings all of them; on Windows tick the languages in the installer; on Linux `sudo apt install tesseract-ocr-fra` and so on). `jbs preflight` and `jbs orient` say which language data a book needs.

## Optional

| For | macOS | Windows | Linux |
|---|---|---|---|
| Camera names, flip-through video, knock trigger | `brew install ffmpeg` | `winget install Gyan.FFmpeg` | `sudo apt install ffmpeg` |
| Archive copies (PDF/A) | `brew install ghostscript` | `winget install ArtifexSoftware.GhostScript` | `sudo apt install ghostscript` |

Python packages, on every system, from the program's folder (or with `./jbs components --install ID`):

| For | ID | Command |
|---|---|---|
| Formulas as LaTeX, see [Science](science.md) | `formulas` | `uv pip install --python .venv/bin/python rapid_latex_ocr` |
| iPhone photos (HEIC) | `heic` | `uv pip install --python .venv/bin/python pillow-heif` |
| Foot pedal in the terminal preview | `pedal` | `uv pip install --python .venv/bin/python pynput` |

On Windows the environment's Python is `.venv\Scripts\python.exe`.

## Updating

| What | Command |
|---|---|
| The program | `git pull` in its folder |
| System programs, macOS | `brew upgrade uv tesseract tesseract-lang ffmpeg ghostscript` |
| System programs, Windows | `winget upgrade --id UB-Mannheim.TesseractOCR` (and so on) |
| System programs, Linux | `sudo apt update && sudo apt upgrade` |
| Optional Python packages | the **Update** button under Components, or `./jbs components --install ID` again |

If `uv sync` rebuilt the environment, optional packages may be gone: install them again under Components.
