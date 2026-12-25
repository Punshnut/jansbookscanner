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

Both take Tesseract and its languages along or ask for them. Update with `brew upgrade`. Your scans in `~/Scans` are never touched by an update or an uninstall.

## Needed (when you run from the source folder)

| Program | macOS | Windows (experimental) | Linux (experimental) |
|---|---|---|---|
| uv (fetches Python and all packages) | `brew install uv` | `winget install astral-sh.uv` | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| Tesseract with German and English | `brew install tesseract tesseract-lang` | `winget install UB-Mannheim.TesseractOCR` (tick German and English) | `sudo apt install tesseract-ocr tesseract-ocr-deu tesseract-ocr-eng` |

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
