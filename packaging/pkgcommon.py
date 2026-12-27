"""Helpers shared by packaging/<platform>/build.py (named pkgcommon, not a package: "packaging" would shadow the PyPI one): running commands, icons from the one logo, checksums, the bundled-tools folder."""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOGO = ROOT / "bookscan" / "web" / "icon-512.png"      # the one logo; every platform icon is made from it
LANGS = ("deu", "eng", "spa", "gle", "fra", "ita", "nld", "por", "pol", "ces", "swe", "dan", "fin", "hun", "ron", "tur", "rus", "ukr", "ell", "bul", "osd")      # Tesseract language data that ships inside the packages (about 26 MB for the 8 of waves 1 and 2)
ON_DEMAND: tuple[str, ...] = ()                   # packs of interface languages that are NOT bundled (a later decision: loaded on a click); tests/test_languages.py makes every pack one or the other


def apt_packages(langs=LANGS) -> str:
    """The Debian package names for the language data: tesseract-ocr-deu and so on (osd has its own)."""
    return " ".join(f"tesseract-ocr-{c}" for c in langs)
NAME = "jansbookscanner"
FULL = "--full-offline" in sys.argv or os.environ.get("JBS_FULL_OFFLINE") == "1"      # the "fulloffline" variant: every language pack of the Tesseract folder is inside (a second download beside the normal one)
if "--full-offline" in sys.argv:
    sys.argv.remove("--full-offline")
SUFFIX = "-fulloffline" if FULL else ""                                                  # added to the names of the files made


BUILD_INFO = ROOT / "bookscan" / "_build.json"       # read by the program (bookscan/core/buildinfo.py); written only while a package is frozen


def channel() -> str:
    """"official" for the maintainer's builds (the checkout has his private folder maintainer/ with the signing part), "self-built" for everybody else."""
    return "official" if (ROOT / "maintainer").is_dir() else "self-built"


def write_build_info() -> dict:
    """Marks the package that is about to be frozen: who made it. The file lies in the source tree only while PyInstaller runs."""
    import datetime
    import json
    info = {"channel": channel(), "built": datetime.date.today().isoformat(), "platform": sys.platform}
    BUILD_INFO.write_text(json.dumps(info), encoding="utf-8")
    return info


def run(*cmd, **kw) -> subprocess.CompletedProcess:
    """Run a command, echo it, stop the build at the first failure."""
    print(">", " ".join(map(str, cmd)))
    return subprocess.run(list(map(str, cmd)), check=True, **kw)


def pyinstaller(work: Path, *extra: str, windowed: bool = False, icon: Path | None = None) -> Path:
    """Freeze the launcher with PyInstaller (onedir) into work/dist and return the program folder (or .app)."""
    shutil.rmtree(work, ignore_errors=True)
    sep = ";" if sys.platform == "win32" else ":"
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--name", NAME,
           "--distpath", work / "dist", "--workpath", work / "work", "--specpath", work,
           "--add-data", f"{ROOT / 'bookscan' / 'web'}{sep}bookscan/web", "--collect-submodules", "bookscan", "--collect-data", "cv2", "--collect-data", "bookscan"]
    if windowed:
        cmd.append("--windowed")
    if icon and icon.exists():
        cmd += ["--icon", icon]
    cmd += list(extra) + [ROOT / "packaging" / "entry.py"]
    write_build_info()
    try:
        run(*cmd)
    finally:
        BUILD_INFO.unlink(missing_ok=True)
    return work / "dist" / (NAME + ".app" if windowed and sys.platform == "darwin" else NAME)


def icon_ico(target: Path) -> Path:
    """Windows icon with all sizes, from the logo."""
    from PIL import Image
    Image.open(LOGO).convert("RGBA").save(target, sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    return target


def icon_icns(target: Path) -> Path:
    """macOS icon (needs iconutil, so only on a Mac)."""
    from PIL import Image
    iset = target.with_suffix(".iconset")
    shutil.rmtree(iset, ignore_errors=True)
    iset.mkdir(parents=True)
    img = Image.open(LOGO).convert("RGBA")
    for s in (16, 32, 128, 256, 512):
        img.resize((s, s), Image.LANCZOS).save(iset / f"icon_{s}x{s}.png")
        img.resize((s * 2, s * 2), Image.LANCZOS).save(iset / f"icon_{s}x{s}@2x.png")
    run("iconutil", "-c", "icns", iset, "-o", target)
    shutil.rmtree(iset)
    return target


def stage_tools(tesseract_src: Path, into: Path, langs=LANGS) -> Path:
    """Copy a Tesseract folder (program + tessdata with only our languages) to into/tesseract, where core/system.py finds it."""
    dst = into / "tesseract"
    shutil.rmtree(dst, ignore_errors=True)
    dst.mkdir(parents=True)
    copy_langdata(tesseract_src / "tessdata", dst / "tessdata", langs)
    return dst


def copy_langdata(src: Path, dst: Path, langs=LANGS) -> None:
    """The language data into the package: the listed packs, or with --full-offline every pack of the folder (and its script/ packs)."""
    dst.mkdir(parents=True, exist_ok=True)
    if FULL:
        for f in src.glob("*.traineddata"):
            shutil.copy(f, dst)
        if (src / "script").is_dir():
            shutil.copytree(src / "script", dst / "script", dirs_exist_ok=True)
        return
    for lang in langs:
        f = src / f"{lang}.traineddata"
        if f.exists():
            shutil.copy(f, dst)
        else:
            print(f"warning: language data {lang} missing in {src}")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def readme_text(how_en: str, how_de: str) -> str:
    """The short README.txt that sits inside every package (English first, German below)."""
    return f"jansbookscanner\n\n{how_en}\n\nDeutsch\n\n{how_de}\n\nhttps://github.com/Punshnut/jansbookscanner\n"
