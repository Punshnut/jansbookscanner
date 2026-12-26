"""Builds the macOS package: jansbookscanner.app inside a .dmg (drag to Applications). Apple Silicon.

    python3 -m pip install pyinstaller            # once, in the environment where jbs is installed (pip install -e .)
    brew install tesseract tesseract-lang          # once; copied into the app, so that the app needs nothing else
    python3 packaging/macos/make_app.py 2027.1.0 dist

Tesseract is copied with every library it needs (rewritten to @loader_path). The app is signed **ad hoc** (arm64 needs some signature) and not
notarised, so macOS asks once when it is opened the first time (right-click > Open > Open); the .dmg carries a note about it. The package is marked
as "self-built" (a badge in the web page says so), so that nobody takes it for an official release. There are no certificates or accounts in this script.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # packaging/ itself; not the repo root, a folder named packaging would shadow the PyPI package PyInstaller needs
from pkgcommon import NAME, ROOT, SUFFIX, icon_icns, pyinstaller, readme_text, run, stage_tools  # noqa: E402


def dylibs(binary: Path) -> list[str]:
    out = subprocess.run(["otool", "-L", str(binary)], capture_output=True, text=True, check=True).stdout.splitlines()[1:]
    return [m.group(1) for line in out if (m := re.match(r"\s+(\S+)", line)) and not m.group(1).startswith(("/usr/lib", "/System"))]


def bundle_tesseract(tess_bin: Path, dst: Path) -> None:
    """Copy tesseract and every non-system dylib it needs next to it and point the references at the copies."""
    lib = dst / "lib"
    lib.mkdir(parents=True)
    shutil.copy(tess_bin, dst / "tesseract")
    todo, seen = [dst / "tesseract"], {}
    while todo:
        cur = todo.pop()
        for dep in dylibs(cur):
            real = Path(dep.replace("@rpath/", str(tess_bin.resolve().parents[1] / "lib") + "/")).resolve()
            if not real.exists():
                continue
            if real.name not in seen:
                seen[real.name] = lib / real.name
                shutil.copy(real, seen[real.name])
                os.chmod(seen[real.name], 0o755)
                todo.append(seen[real.name])
            prefix = "@loader_path/lib/" if cur.parent == dst else "@loader_path/"
            run("install_name_tool", "-change", dep, prefix + real.name, cur)
    for f in list(lib.iterdir()):
        run("install_name_tool", "-id", "@loader_path/" + f.name, f)
    for f in [dst / "tesseract", *lib.iterdir()]:
        run("codesign", "--force", "--sign", "-", f)            # install_name_tool invalidates the signature; arm64 refuses unsigned code


def sign_adhoc(app: Path) -> None:
    """An ad hoc signature on every Mach-O file inside the app, then on the app (no identity, no certificate)."""
    for f in sorted((p for p in app.rglob("*") if p.is_file() and not p.is_symlink()), key=lambda p: -len(p.parts)):
        kind = subprocess.run(["file", "-b", str(f)], capture_output=True, text=True).stdout
        if "Mach-O" in kind:
            run("codesign", "--force", "--sign", "-", f)
    run("codesign", "--force", "--sign", "-", app)
    run("codesign", "--verify", "--strict", "--verbose=1", app)


def maintainer_part():
    """The signing module of the maintainer (maintainer/macos_sign.py) when this checkout has it; None for everybody else."""
    f = ROOT / "maintainer" / "macos_sign.py"
    if not f.is_file():
        return None
    import importlib.util
    spec = importlib.util.spec_from_file_location("jbs_macos_sign", f)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main() -> int:
    """Freeze the launcher into an .app, bundle Tesseract, sign and pack a .dmg."""
    if sys.platform != "darwin":
        sys.exit("This builds the macOS package and must run on a Mac.")
    version = sys.argv[1] if len(sys.argv) > 1 else "0.0.0"
    out = Path(sys.argv[2] if len(sys.argv) > 2 else ROOT / "dist").resolve()
    out.mkdir(parents=True, exist_ok=True)
    work = ROOT / "build" / "macos"
    tess = shutil.which("tesseract")
    if not tess:
        sys.exit("Tesseract not found - brew install tesseract tesseract-lang")
    tess_bin = Path(tess).resolve()
    data = next((p for p in (Path(tess).parents[1] / "share" / "tessdata", tess_bin.parents[1] / "share" / "tessdata") if (p / "deu.traineddata").exists()), None)   # the brew prefix has the languages, the Cellar only eng
    if not data:
        sys.exit("tessdata with the languages not found - brew install tesseract-lang")

    tools = work / "tools"
    shutil.rmtree(tools, ignore_errors=True)
    tools.mkdir(parents=True)
    stage = stage_tools(data.parent, tools)                      # tessdata with our languages (looks in data.parent/tessdata)
    bundle_tesseract(tess_bin, stage)
    work.mkdir(parents=True, exist_ok=True)
    icns = icon_icns(work / "jbs.icns")

    app = pyinstaller(work / "pyi", "--add-data", f"{tools}:tools", "--osx-bundle-identifier", "io.github.punshnut.jansbookscanner",
                      windowed=True, icon=icns)
    plist = app / "Contents" / "Info.plist"
    txt = plist.read_text()
    txt = txt.replace("</dict>", f"<key>CFBundleShortVersionString</key><string>{version}</string>"
                      "<key>NSCameraUsageDescription</key><string>jansbookscanner scans books with your camera.</string>"
                      "<key>NSHighResolutionCapable</key><true/></dict>", 1)
    plist.write_text(txt)
    official = maintainer_part()
    ident = official.identity() if official else None
    if official:
        print("signing with the maintainer's signing module")
        official.sign(app, ident, work)
    else:
        print("signing ad hoc (a self-built package)")
        sign_adhoc(app)

    disk = work / "dmg"
    shutil.rmtree(disk, ignore_errors=True)
    disk.mkdir(parents=True)
    shutil.copytree(app, disk / app.name, symlinks=True)
    (disk / "Applications").symlink_to("/Applications")
    if not ident:                                           # a signed and notarised app opens with a double-click; only the unsigned one needs the hint
        (disk / "READ ME FIRST.txt").write_text(readme_text(
            "Drag jansbookscanner into Applications. The first time: right-click (or Control-click) the app > Open > Open.\n"
            "macOS asks once because this copy is not signed. After that it opens normally.\n"
            "To quit, right-click its icon in the Dock > Quit.",
            "jansbookscanner in den Ordner Programme ziehen. Beim ersten Mal: Rechtsklick (oder Ctrl-Klick) auf das Programm > Öffnen > Öffnen.\n"
            "macOS fragt einmal nach, weil diese Kopie nicht signiert ist. Danach öffnet es ganz normal.\n"
            "Beenden: Rechtsklick auf das Symbol im Dock > Beenden."), encoding="utf-8")
    dmg = out / f"{NAME}-{version}-macos-arm64{SUFFIX}.dmg"
    dmg.unlink(missing_ok=True)
    run("hdiutil", "create", "-volname", f"jansbookscanner {version}", "-srcfolder", disk, "-ov", "-format", "UDZO", dmg)
    done = False
    if official:
        official.sign_dmg(dmg, ident)
        done = official.notarize(dmg, ident)
    print("DMG:", dmg, "(signed and notarised)" if done else "(not notarised)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
