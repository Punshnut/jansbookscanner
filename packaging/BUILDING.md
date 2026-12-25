# Building jansbookscanner yourself

You can compile jbs into a program of your own: an app (macOS), a folder and installer (Windows) or an AppImage and `.deb` (Linux). Nothing here needs a certificate, an account or a key. Packages made this way are **self-built**: the web page shows a small badge "Self-built" in the top right, so that nobody mistakes the package for an official release. Official releases are made and signed by the maintainer; they are not reproduced by these scripts.

## Quick way

```sh
python3 -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
python3 -m pip install -e . pyinstaller
python3 packaging/build.py                            # writes the package for this system into dist/
```

Options: `python3 packaging/build.py 2027.1.0 out` (version name, output folder). The script picks the right build for the system it runs on; a package cannot be built for another system.

## What each system needs

| System | Besides Python | Result in `dist/` |
|---|---|---|
| **macOS** (Apple Silicon) | `brew install tesseract tesseract-lang` (copied into the app) | `jansbookscanner-<version>-macos-arm64.dmg`, signed ad hoc, not notarised: the first start asks once (right-click > Open > Open) |
| **Windows** | Tesseract with the languages deu, eng, spa, gle, osd (for example UB-Mannheim), and [Inno Setup](https://jrsoftware.org/isinfo.php) for the installer (the ZIP needs neither) | `...-windows-x64.zip` and `...-setup.exe`, not signed: Windows asks once ("More info" > "Run anyway") |
| **Linux** | `tesseract-ocr` with the languages, [appimagetool](https://github.com/AppImage/appimagetool) for the AppImage, `dpkg-deb` for the `.deb` | `.AppImage`, `.deb` and `.tar.gz` |

Details of each step are in the header of `packaging/macos/make_app.py`, `packaging/windows/build.py` and `packaging/linux/build.py`.

## The badge

While a package is frozen, the build writes a small file `bookscan/_build.json` (channel, date, system) into it and removes it from your source tree afterwards. The program reads it and shows the badge when the channel is `self-built`. A copy started from the source folder (`./jbs`) has no such file and shows no badge, because it is not a package.

## Licence and responsibility

The packages contain the free software listed in [THIRD_PARTY.md](../THIRD_PARTY.md) and are covered by the AGPL like the program. If you pass your build on to others, the AGPL asks you to pass on the source of what you built as well, and a build of yours should not be presented as the official release. jbs comes without any warranty ([Legal notes](../wiki/legal-notes.md)).
