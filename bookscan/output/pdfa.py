"""PDF/A check and best-effort conversion. PDF/A is the archive flavour of PDF (fonts embedded, colours defined, no scripts).
`check` looks for what keeps a PDF from being PDF/A-2b and says it plainly; it is no validator (veraPDF is, and is used if it is installed).
`convert` asks Ghostscript to write a PDF/A-2b copy: embedded fonts, an sRGB output intent, the metadata flagged."""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

import pikepdf

from ..core.system import tool


def _fonts(pdf) -> list:
    """All fonts used by the pages, also those inside form XObjects (the invisible text layer is one)."""
    seen_res, seen_fonts, out = set(), set(), []

    def walk(res, depth=0):
        """Collect fonts recursively, including those inside form XObjects; shared resources are visited once."""
        if res is None or depth > 3:
            return
        og = getattr(res, "objgen", None)
        if og and og != (0, 0):
            if og in seen_res:
                return
            seen_res.add(og)
        fonts = res.get("/Font")
        if fonts is not None:
            for _name, f in fonts.items():
                fog = getattr(f, "objgen", None)
                key = fog if fog and fog != (0, 0) else id(f)
                if key not in seen_fonts:
                    seen_fonts.add(key)
                    out.append(f)
        xo = res.get("/XObject")
        if xo is not None:
            for _n, x in xo.items():
                if x.get("/Subtype") == "/Form":
                    walk(x.get("/Resources"), depth + 1)
    for page in pdf.pages:
        walk(page.obj.get("/Resources"))
    return out


def _embedded(font) -> bool:
    def has(fd):
        return fd is not None and any(k in fd for k in ("/FontFile", "/FontFile2", "/FontFile3"))
    if font.get("/Subtype") == "/Type0":
        for d in font.get("/DescendantFonts", []):
            if has(d.get("/FontDescriptor")):
                return True
        return False
    return has(font.get("/FontDescriptor"))


def check(path: Path) -> dict:
    """{"ok": bool, "problems": [...], "validator": None | "veraPDF says ..."}; ok means: nothing known stops it from being PDF/A-2b."""
    problems: list[str] = []
    with pikepdf.open(path) as pdf:
        if pdf.is_encrypted:
            problems.append("the file is encrypted")
        root = pdf.Root
        try:
            with pdf.open_metadata() as xmp:
                if "pdfaid:part" not in xmp:
                    problems.append("no PDF/A identification in the metadata (pdfaid:part)")
        except Exception:  # noqa: BLE001
            problems.append("no XMP metadata")
        oi = root.get("/OutputIntents")
        if not oi or not any("/DestOutputProfile" in x for x in oi):
            problems.append("no output intent with a colour profile (device colours are not defined)")
        bad = [f for f in _fonts(pdf) if not _embedded(f)]
        if bad:
            names = sorted({str(f.get("/BaseFont", "?")).lstrip("/") for f in bad})
            problems.append(f"{len(bad)} font(s) not embedded: {', '.join(names)[:80]}")
        names = root.get("/Names")
        if names is not None and ("/JavaScript" in names or "/EmbeddedFiles" in names):
            problems.append("JavaScript or embedded files")
        loose = sum(1 for page in pdf.pages for a in page.obj.get("/Annots", []) if not int(a.get("/F", 0)) & 4)
        if loose:
            problems.append(f"{loose} link(s) without the print flag")
        if "/AA" in root or "/OpenAction" in root and "/JS" in str(root.get("/OpenAction")):
            problems.append("actions that run script")
    ok = not problems
    v = None
    vp = shutil.which("verapdf")
    if vp and ok:                                     # what is known to be wrong needs no validator to say so again (it takes long on a thick book)
        try:
            r = subprocess.run([vp, "--flavour", "2b", "--format", "text", str(path)], capture_output=True, text=True, timeout=600)
            v = (r.stdout.strip().splitlines() or [""])[0][:160]
        except (OSError, subprocess.SubprocessError):
            v = None
    return {"ok": ok, "problems": problems, "validator": v}


def convert(src: Path, dst: Path) -> Path:
    """Writes a PDF/A-2b copy with Ghostscript (needed: `gs`). The text layer stays, fonts are embedded, sRGB is the output intent."""
    gs = shutil.which("gs") or tool("gs")
    if not gs or not Path(gs).exists() and not shutil.which("gs"):
        raise RuntimeError("Ghostscript (gs) not found")
    with tempfile.TemporaryDirectory() as tmp:
        icc = None
        for cand in Path(gs).resolve().parents:
            hits = list(cand.glob("share/ghostscript/*/iccprofiles/default_rgb.icc")) + list(cand.glob("share/ghostscript/iccprofiles/default_rgb.icc"))
            if hits:
                icc = hits[0]
                break
        if icc is None:
            raise RuntimeError("Ghostscript has no sRGB profile (default_rgb.icc) on this computer")
        pdfa_def = Path(tmp) / "PDFA_def.ps"
        pdfa_def.write_text(f"""%!
/ICCProfile ({icc}) def
[/_objdef {{icc_PDFA}} /type /stream /OBJ pdfmark
[{{icc_PDFA}} <</N 3>> /PUT pdfmark
[{{icc_PDFA}} ICCProfile (r) file /PUT pdfmark
[/_objdef {{OutputIntent_PDFA}} /type /dict /OBJ pdfmark
[{{OutputIntent_PDFA}} <</Type /OutputIntent /S /GTS_PDFA1 /DestOutputProfile {{icc_PDFA}} /OutputConditionIdentifier (sRGB) /Info (sRGB)>> /PUT pdfmark
[{{Catalog}} <</OutputIntents [ {{OutputIntent_PDFA}} ]>> /PUT pdfmark
""")
        cmd = [gs, "-q", "-dNOPAUSE", "-dBATCH", "-dNOSAFER", "-sDEVICE=pdfwrite", "-dPDFA=2", "-dPDFACompatibilityPolicy=1", "-sColorConversionStrategy=RGB",
               "-dEmbedAllFonts=true", "-dSubsetFonts=true", "-dPreserveAnnots=true", "-dPrinted=false", "-dAutoRotatePages=/None", f"-sOutputFile={dst}", str(pdfa_def), str(src)]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
        if r.returncode or not Path(dst).exists():
            raise RuntimeError((r.stderr or r.stdout).strip()[-300:] or "Ghostscript failed")
    return dst


def summary(res: dict) -> str:
    if res["ok"]:
        return "no known blocker for PDF/A-2b" + (f" ({res['validator']})" if res["validator"] else " (not validated: veraPDF is not installed)")
    return "not PDF/A: " + "; ".join(res["problems"][:3])
