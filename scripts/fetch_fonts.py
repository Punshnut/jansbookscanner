#!/usr/bin/env python3
"""Fetch the free fonts that jbs sets the reflowed PDF in, together with their licence texts, into bookscan/fonts/.

    python3 scripts/fetch_fonts.py            download, check, copy
    python3 scripts/fetch_fonts.py --check    only say what is there
    python3 scripts/fetch_fonts.py --ui       the optional interface fonts Inter and Source Sans 3 into bookscan/fonts/ui/
    python3 scripts/fetch_fonts.py --ui --check

Libertinus (Serif and Sans) by the Libertinus Project Authors, SIL Open Font License 1.1 (a free licence that may be bundled with AGPL
software; the fonts stay under the OFL, the program under the AGPL). No Google fonts. The licence file and the font log are copied from the
release next to the fonts, and the SHA-256 of the download is written to bookscan/fonts/SOURCES.txt. Run it once; the files are kept in git."""
from __future__ import annotations

import hashlib
import io
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

VERSION = "7.051"
URL = f"https://github.com/alerque/libertinus/releases/download/v{VERSION}/Libertinus-{VERSION}.zip"
OUT = Path(__file__).resolve().parent.parent / "bookscan" / "fonts"
WANT = ["LibertinusSerif-Regular", "LibertinusSerif-Italic", "LibertinusSerif-Bold", "LibertinusSerif-BoldItalic",
        "LibertinusSans-Regular", "LibertinusSans-Italic", "LibertinusSans-Bold"]
DOCS = ("OFL.txt", "FONTLOG.txt", "AUTHORS.txt", "CONTRIBUTORS.txt")


# The optional fonts of the web interface (menu > Font): the same look on every computer for people who work on several. Both SIL OFL 1.1.
UI_OUT = OUT / "ui"
UI = {
    "inter": {"name": "Inter", "url": "https://github.com/rsms/inter/releases/download/v4.0/Inter-4.0.zip", "version": "4.0",
              "files": {"InterVariable.ttf": "InterVariable.ttf", "InterVariable-Italic.ttf": "InterVariable-Italic.ttf"},
              "docs": ("LICENSE.txt", "OFL.txt")},
    "source": {"name": "Source Sans 3", "url": "https://github.com/adobe-fonts/source-sans/releases/download/3.052R/VF-source-sans-3.052R.zip", "version": "3.052R",
               "files": {"SourceSans3VF-Upright.ttf": "SourceSans3VF-Upright.ttf", "SourceSans3VF-Italic.ttf": "SourceSans3VF-Italic.ttf"},
               "docs": ("LICENSE.md", "OFL.txt"), "notice": "Copyright 2010-2020 Adobe (http://www.adobe.com/), with Reserved Font Name 'Source'. All Rights Reserved. Source is a trademark of Adobe in the United States and/or other countries.\n(Source Sans 3: https://github.com/adobe-fonts/source-sans)"},
}


def pick(names: list[str], wanted: str) -> str | None:
    """The member of an archive with this file name, wherever it lies (a folder inside the zip does not matter)."""
    hits = [n for n in names if n.rsplit("/", 1)[-1] == wanted and "__MACOSX" not in n]
    return min(hits, key=len) if hits else None


def ui_fonts(check_only: bool) -> int:
    """Download Inter and Source Sans 3 (variable fonts, one file per upright and italic) with their licence texts into bookscan/fonts/ui/."""
    UI_OUT.mkdir(parents=True, exist_ok=True)
    ok = True
    for key, f in UI.items():
        have_all = all((UI_OUT / n).is_file() for n in f["files"].values()) and any((UI_OUT / f"{key}-{d}").is_file() for d in f["docs"])
        if check_only or have_all:
            print(f"{f['name']}: {'present' if have_all else 'MISSING'}")
            ok &= have_all
            continue
        print(f"Downloading {f['url']} ...")
        with urllib.request.urlopen(f["url"], timeout=180) as r:                 # noqa: S310 - a fixed https address
            data = r.read()
        digest = hashlib.sha256(data).hexdigest()
        zf = zipfile.ZipFile(io.BytesIO(data))
        names = zf.namelist()
        got, lost = [], []
        for src, dst in f["files"].items():
            hit = pick(names, src)
            if hit:
                (UI_OUT / dst).write_bytes(zf.read(hit))
                got.append(dst)
            else:
                lost.append(src)
        for doc in f["docs"]:
            hit = pick(names, doc)
            if hit:
                (UI_OUT / f"{key}-{doc}").write_bytes(zf.read(hit))
        if not any((UI_OUT / f"{key}-{d}").is_file() for d in f["docs"]) and f.get("notice"):       # the archive carries no licence file: the standard OFL text with the notice of the authors
            body = (OUT / "OFL.txt").read_text(encoding="utf-8")
            (UI_OUT / f"{key}-OFL.txt").write_text(f["notice"] + "\n\nThis Font Software is licensed under the SIL Open Font License, Version 1.1.\nThis license is copied below, and is also available with a FAQ at:\nhttp://scripts.sil.org/OFL\n\n\n" + body[body.index("-" * 20):], encoding="utf-8")
        with (UI_OUT / "SOURCES.txt").open("a", encoding="utf-8") as fh:
            fh.write(f"{f['name']} {f['version']}\n{f['url']}\nsha256 {digest}\nfiles: {', '.join(got)}\n\n")
        print(f"{f['name']}: copied {', '.join(got) or 'nothing'}" + (f"; NOT FOUND in the archive: {', '.join(lost)}" if lost else ""))
        if lost:
            print("  files in the archive:", ", ".join(n for n in names if n.endswith('.ttf'))[:500])
        ok &= not lost
    print("OK" if ok else "INCOMPLETE: check the list above")
    return 0 if ok else 1


def have() -> list[str]:
    return sorted(p.name for p in OUT.glob("*.ttf"))


def main() -> int:
    if "--ui" in sys.argv:
        return ui_fonts("--check" in sys.argv)
    if "--check" in sys.argv:
        got = have()
        print(f"{len(got)} font files in {OUT}:", ", ".join(got) or "none")
        print("licence:", "OFL.txt present" if (OUT / "OFL.txt").is_file() else "OFL.txt MISSING")
        return 0 if len(got) >= 4 and (OUT / "OFL.txt").is_file() else 1
    print(f"Downloading {URL} ...")
    with urllib.request.urlopen(URL, timeout=120) as r:                     # noqa: S310 - a fixed https address
        data = r.read()
    digest = hashlib.sha256(data).hexdigest()
    print(f"{len(data) / 1e6:.1f} MB, sha256 {digest}")
    OUT.mkdir(parents=True, exist_ok=True)
    zf = zipfile.ZipFile(io.BytesIO(data))
    names = zf.namelist()
    copied, missing = [], []
    for stem in WANT:
        hits = [n for n in names if n.endswith(f"/{stem}.ttf") or n == f"{stem}.ttf"]
        hits.sort(key=lambda n: ("static" not in n.lower(), len(n)))           # a static TTF, not the variable one
        if not hits:
            missing.append(stem)
            continue
        (OUT / f"{stem}.ttf").write_bytes(zf.read(hits[0]))
        copied.append(stem)
    for doc in DOCS:
        hit = next((n for n in names if n.endswith("/" + doc) or n == doc), None)
        if hit:
            (OUT / doc).write_bytes(zf.read(hit))
    (OUT / "SOURCES.txt").write_text(f"Libertinus {VERSION}\n{URL}\nsha256 {digest}\nfiles: {', '.join(copied)}\n", encoding="utf-8")
    print("copied:", ", ".join(copied) or "nothing")
    if missing:
        print("not in the release as static TTF:", ", ".join(missing))
        print("TTF files in the archive:", ", ".join(n for n in names if n.endswith(".ttf"))[:600] or "none (only OTF/variable?)")
        shutil.rmtree(OUT / "__none__", ignore_errors=True)
    ok = (OUT / "OFL.txt").is_file() and len(copied) >= 4
    print("OK" if ok else "INCOMPLETE: check the list above")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
