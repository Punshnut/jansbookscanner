"""Builds the Linux packages from one frozen program: an AppImage (any distribution, one file, Tesseract inside) and a .deb
(Debian, Ubuntu, Mint ...; Tesseract comes from apt). Build on the OLDEST distribution you want to support (glibc): the GitHub
runner ubuntu-22.04 does that.

UNTESTED - run on Linux:

    sudo apt install tesseract-ocr $(python3 -c "import sys; sys.path.insert(0, 'packaging'); import pkgcommon; print(pkgcommon.apt_packages())")
    .venv/bin/pip install pyinstaller
    # for the AppImage, once: download appimagetool-x86_64.AppImage from github.com/AppImage/appimagetool/releases, chmod +x,
    # and put it on the PATH as `appimagetool` (or set APPIMAGETOOL=/path). Without it only the .tar.gz and the .deb are made.
    .venv/bin/python packaging/linux/build.py 2027.1.0 dist
"""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # packaging/ itself (a folder named packaging at the root would shadow the PyPI package)
from pkgcommon import FULL, LANGS, NAME, SUFFIX, ROOT, LOGO, apt_packages, pyinstaller, readme_text, run, stage_tools  # noqa: E402

ARCH = {"x86_64": "x86_64", "aarch64": "aarch64"}.get(platform.machine(), platform.machine())
DEB_ARCH = {"x86_64": "amd64", "aarch64": "arm64"}.get(platform.machine(), platform.machine())
SYSTEM_LIBS = ("linux-vdso", "ld-linux", "libc.so", "libm.so", "libdl.so", "libpthread.so", "librt.so", "libgcc_s", "libstdc++")
DESKTOP = f"""[Desktop Entry]
Type=Application
Name=jansbookscanner
GenericName=Book scanner
Comment=Scan books with a webcam: straight pages, searchable PDF and EPUB
Exec={{exec}}
Icon={NAME}
Terminal=false
Categories=Graphics;Scanning;OCR;
"""


def bundle_tesseract(dst: Path) -> None:
    """Copy tesseract with the libraries it needs and a wrapper script that points the loader at them."""
    exe = shutil.which("tesseract") or sys.exit("tesseract not found - sudo apt install tesseract-ocr ...")
    data = next((Path(p) for p in ("/usr/share/tesseract-ocr/5/tessdata", "/usr/share/tesseract-ocr/4.00/tessdata", "/usr/share/tessdata") if Path(p).exists()), None)
    if not data:
        sys.exit("tessdata not found - install tesseract-ocr-deu and friends")
    stage_tools(data.parent, dst.parent)                         # makes dst/tessdata with our languages (reads <data.parent>/tessdata)
    lib = dst / "lib"
    lib.mkdir(exist_ok=True)
    shutil.copy(exe, dst / "tesseract.bin")
    out = subprocess.run(["ldd", exe], capture_output=True, text=True, check=True).stdout
    for line in out.splitlines():
        parts = line.split("=>")
        if len(parts) == 2 and not parts[0].strip().startswith(SYSTEM_LIBS):
            src = parts[1].split("(")[0].strip()
            if src.startswith("/") and Path(src).exists():
                shutil.copy(src, lib / Path(src).name)
    wrapper = dst / "tesseract"
    wrapper.write_text('#!/bin/sh\nD="$(cd "$(dirname "$0")" && pwd)"\nLD_LIBRARY_PATH="$D/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" exec "$D/tesseract.bin" "$@"\n')
    wrapper.chmod(0o755)


def appimage(app: Path, out: Path, version: str, work: Path) -> Path | None:
    tool = os.environ.get("APPIMAGETOOL") or shutil.which("appimagetool")
    if not tool:
        print("note: appimagetool not found - AppImage skipped (see the top of this file)")
        return None
    adir = work / "AppDir"
    shutil.rmtree(adir, ignore_errors=True)
    shutil.copytree(app, adir / "usr" / NAME, symlinks=True)
    bundle_tesseract(adir / "usr" / NAME / "_internal" / "tools" / "tesseract")
    (adir / "AppRun").write_text(f'#!/bin/sh\nHERE="$(dirname "$(readlink -f "$0")")"\nexec "$HERE/usr/{NAME}/{NAME}" "$@"\n')
    (adir / "AppRun").chmod(0o755)
    (adir / f"{NAME}.desktop").write_text(DESKTOP.format(exec=NAME))
    shutil.copy(LOGO, adir / f"{NAME}.png")
    target = out / f"{NAME}-{version}-linux-{ARCH}{SUFFIX}.AppImage"
    run(tool, *(["--appimage-extract-and-run"] if tool.endswith(".AppImage") else []), adir, target, env={**os.environ, "ARCH": ARCH})
    target.chmod(0o755)
    return target


def deb(app: Path, out: Path, version: str, work: Path) -> Path | None:
    if not shutil.which("dpkg-deb"):
        print("note: dpkg-deb not found - .deb skipped (it only exists on Debian-like systems)")
        return None
    root = work / "deb"
    shutil.rmtree(root, ignore_errors=True)
    shutil.copytree(app, root / "opt" / NAME, symlinks=True)
    (root / "usr" / "bin").mkdir(parents=True)
    (root / "usr" / "bin" / NAME).symlink_to(f"/opt/{NAME}/{NAME}")
    (root / "usr" / "share" / "applications").mkdir(parents=True)
    (root / "usr" / "share" / "applications" / f"{NAME}.desktop").write_text(DESKTOP.format(exec=NAME))
    icons = root / "usr" / "share" / "icons" / "hicolor" / "512x512" / "apps"
    icons.mkdir(parents=True)
    shutil.copy(LOGO, icons / f"{NAME}.png")
    (root / "DEBIAN").mkdir()
    (root / "DEBIAN" / "control").write_text(
        f"Package: {NAME}\nVersion: {version}\nSection: graphics\nPriority: optional\nArchitecture: {DEB_ARCH}\n"
        "Maintainer: Jan Feuerbacher <noreply@users.noreply.github.com>\n"
        "Depends: tesseract-ocr, tesseract-ocr-eng, libgl1, libglib2.0-0\n"
        f"Recommends: {', '.join('tesseract-ocr-' + c for c in LANGS if c not in ('eng', 'osd'))}, ffmpeg\n"
        "Homepage: https://github.com/Punshnut/jansbookscanner\n"
        "Description: Book scanner for any webcam\n Straightens and cleans the pages, reads the text (OCR) and makes searchable PDFs\n and an EPUB. Everything stays on your computer.\n")
    target = out / f"{NAME}_{version}_{DEB_ARCH}.deb"
    run("dpkg-deb", "--build", "--root-owner-group", root, target)
    return target


def main() -> int:
    """Freeze once, then make the .tar.gz, the AppImage and the .deb from that one frozen program."""
    if not sys.platform.startswith("linux"):
        sys.exit("This builds the Linux packages and must run on Linux.")
    version = sys.argv[1] if len(sys.argv) > 1 else "0.0.0"
    out = Path(sys.argv[2] if len(sys.argv) > 2 else ROOT / "dist").resolve()
    out.mkdir(parents=True, exist_ok=True)
    work = ROOT / "build" / "linux"
    app = pyinstaller(work / "pyi")
    (app / "README.txt").write_text(readme_text(
        f"Run ./{NAME} (double-click in the file manager; if nothing happens, right-click > Properties > Allow executing).\n"
        "The browser opens by itself. Close the terminal window, or press Ctrl+C, to quit.\n"
        "Needs Tesseract: sudo apt install tesseract-ocr tesseract-ocr-deu tesseract-ocr-eng (more languages: tesseract-ocr-fra and so on)",
        f"./{NAME} starten (Doppelklick im Dateimanager; tut sich nichts: Rechtsklick > Eigenschaften > Ausführen erlauben).\n"
        "Der Browser öffnet sich von selbst. Zum Beenden das Terminalfenster schließen oder Strg+C.\n"
        "Braucht Tesseract: sudo apt install tesseract-ocr tesseract-ocr-deu tesseract-ocr-eng (weitere Sprachen: tesseract-ocr-fra usw.)"), encoding="utf-8")
    made = [appimage(app, out, version, work)] + ([] if FULL else [deb(app, out, version, work)])      # the .deb uses the language packages of apt: no fulloffline variant
    tgz = out / f"{NAME}-{version}-linux-{ARCH}{SUFFIX}.tar.gz"
    with tarfile.open(tgz, "w:gz") as t:
        t.add(app, arcname=NAME)
    made.append(tgz)
    print("built:", ", ".join(p.name for p in made if p))
    return 0


if __name__ == "__main__":
    sys.exit(main())
