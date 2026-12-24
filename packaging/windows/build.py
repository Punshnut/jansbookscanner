"""Builds the Windows package: a folder with jansbookscanner.exe (double-click) and a ZIP, plus a Setup.exe if Inno Setup is installed.

UNTESTED so far - written on a Mac. Run it on Windows (or in the GitHub Actions windows runner):

    py -m pip install -e . pyinstaller
    py packaging/windows/build.py 2027.1.0 dist

Needs once: Tesseract for Windows (winget install UB-Mannheim.TesseractOCR, tick German, English, Spanish, Irish) - its folder is
copied into the package, so users install nothing. Set JBS_TESSERACT_DIR if it is not in C:\\Program Files\\Tesseract-OCR.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # packaging/ itself
from pkgcommon import ROOT, icon_ico  # noqa: E402
LANGS = ("deu", "eng", "spa", "gle", "osd")


def run(*cmd, **kw):
    print(">", " ".join(map(str, cmd)))
    subprocess.run(list(map(str, cmd)), check=True, **kw)


def main() -> int:
    """Build the Windows package.

    PyInstaller freezes the launcher, Tesseract and its language data are copied next to it, and the folder is
    zipped (plus an installer if Inno Setup is present).
    """
    if sys.platform != "win32":
        sys.exit("This builds the Windows package and must run on Windows.")
    version = sys.argv[1] if len(sys.argv) > 1 else "0.0.0"
    out = Path(sys.argv[2] if len(sys.argv) > 2 else ROOT / "dist").resolve()
    work = ROOT / "build" / "windows"
    shutil.rmtree(work, ignore_errors=True)
    out.mkdir(parents=True, exist_ok=True)
    web = ROOT / "bookscan" / "web"
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--name", "jansbookscanner",
           "--distpath", str(work / "dist"), "--workpath", str(work / "work"), "--specpath", str(work),
           "--add-data", f"{web};bookscan/web", "--collect-submodules", "bookscan", "--collect-data", "cv2", "--collect-data", "bookscan"]
    work.mkdir(parents=True, exist_ok=True)
    cmd += ["--icon", str(icon_ico(work / "jbs.ico"))]          # made from the one logo
    cmd.append(str(ROOT / "packaging" / "entry.py"))
    run(*cmd)
    app = work / "dist" / "jansbookscanner"

    tess = Path(os.environ.get("JBS_TESSERACT_DIR", r"C:\Program Files\Tesseract-OCR"))
    if not (tess / "tesseract.exe").exists():
        sys.exit(f"Tesseract not found in {tess} - install it or set JBS_TESSERACT_DIR")
    target = (app / "_internal" if (app / "_internal").is_dir() else app) / "tools" / "tesseract"     # bundle_dir() is _internal with PyInstaller 6
    shutil.copytree(tess, target, ignore=shutil.ignore_patterns("doc", "tessdata", "*.html"))
    (target / "tessdata").mkdir(exist_ok=True)
    for lang in LANGS:
        f = tess / "tessdata" / f"{lang}.traineddata"
        if f.exists():
            shutil.copy(f, target / "tessdata")
        else:
            print(f"warning: language data {lang} missing in {tess / 'tessdata'}")
    for name in ("LICENSE", "README.md"):
        shutil.copy(ROOT / name, app / name)
    # English first, German below. utf-8-sig: the BOM lets older Windows editors show the umlauts.
    (app / "README.txt").write_text(
        "jansbookscanner\r\n\r\n"
        "Double-click jansbookscanner.exe. A window stays open while it runs; the browser opens by itself.\r\n"
        "If Windows says it protected your PC: 'More info' > 'Run anyway' (the program is not signed).\r\n\r\n"
        "Deutsch\r\n\r\n"
        "Doppelklick auf jansbookscanner.exe. Ein Fenster bleibt offen, solange das Programm läuft; der Browser öffnet sich von selbst.\r\n"
        "Wenn Windows meldet, der Computer wurde geschützt: 'Weitere Informationen' > 'Trotzdem ausführen' (das Programm ist nicht signiert).\r\n",
        encoding="utf-8-sig", newline="")

    zip_base = out / f"jansbookscanner-{version}-windows-x64"
    shutil.make_archive(str(zip_base), "zip", work / "dist", "jansbookscanner")
    print("ZIP:", zip_base.with_suffix(".zip"))

    iscc = shutil.which("iscc") or next((str(p) for p in (Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),) if p.exists()), None)
    if iscc:
        run(iscc, f"/DAppVersion={version}", f"/DSourceDir={app}", f"/DOutDir={out}", ROOT / "packaging" / "windows" / "installer.iss")
    else:
        print("note: Inno Setup not installed - only the ZIP was built (winget install JRSoftware.InnoSetup)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
