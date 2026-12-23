#!/usr/bin/env python3
"""Fetch the free fonts that jbs sets the reflowed PDF in, together with their licence texts, into bookscan/fonts/.

    python3 scripts/fetch_fonts.py            download, check, copy
    python3 scripts/fetch_fonts.py --check    only say what is there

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


def have() -> list[str]:
    return sorted(p.name for p in OUT.glob("*.ttf"))


def main() -> int:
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
