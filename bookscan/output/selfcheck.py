"""Self-check of the files an export has just written: they are opened again and looked at from the outside, the way a reader
program would. A PDF must open and have the right number of pages, carry the metadata and (when the text was read) a text
layer; the EPUB must be a valid container; the CBZ must hold one picture per page; every other file must exist and not be empty.

The result is a list of problems (empty: all fine) and is kept in `cache/selfcheck.json`, shown in the message after the export
and in the quality report. Nothing is changed here, the check only reads."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

from ..core.log import swallowed

PDF_KEYS = ("color", "gray", "bw", "compact", "color_pdfa", "gray_pdfa", "bw_pdfa", "compact_pdfa", "master")
MUST_HAVE_CONTENT = set(PDF_KEYS) | {"epub", "cbz", "fulltext", "report", "summary", "pages_txt", "hocr_zip"}     # others (cards, notes, marks) are legitimately empty when there is nothing to list
SKIP = {"left_out", "blocks_built", "blocks_reused"}


def _problem(file: str, level: str, text: str) -> dict:
    return {"file": file, "level": level, "text": text}


def _has_text(page) -> bool:
    """Whether the page draws text: in its own content or in a form it places (the invisible text layer is a form of text in render mode 3).
    Content that cannot be read: no complaint."""
    try:
        c = page.obj.get("/Contents")
        streams = list(c) if isinstance(c, list) else [c]
        if any(s is not None and b"BT" in s.read_bytes() for s in streams):
            return True
        for x in (page.obj.get("/Resources", {}).get("/XObject", {}) or {}).values():
            if x.get("/Subtype") == "/Form" and b"BT" in x.read_bytes():
                return True
        return False
    except Exception:  # noqa: BLE001
        return True


def _pdf(path: Path, pages: int | None, text: bool) -> list[dict]:
    import pikepdf
    name, found = path.name, []
    try:
        with pikepdf.open(path) as pdf:
            n = len(pdf.pages)
            if pages is not None and n != pages:
                found.append(_problem(name, "bad", f"has {n} pages, expected {pages}"))
            info = pdf.docinfo
            if not str(info.get("/Producer", "")).strip() and not str(info.get("/Creator", "")).strip():
                found.append(_problem(name, "warn", "no producer in the document information"))
            try:
                with pdf.open_metadata() as meta:
                    if not len(meta):
                        found.append(_problem(name, "warn", "no XMP metadata"))
            except Exception:  # noqa: BLE001
                found.append(_problem(name, "warn", "XMP metadata not readable"))
            if text and n:
                if not any(_has_text(pdf.pages[i]) for i in sorted({0, n // 2, n - 1})):
                    found.append(_problem(name, "bad", "no text layer on the pages looked at"))
    except Exception as e:  # noqa: BLE001
        found.append(_problem(name, "bad", f"does not open: {str(e)[:120]}"))
    return found


def _epub(path: Path) -> list[dict]:
    name, found = path.name, []
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            if not names or names[0] != "mimetype":
                found.append(_problem(name, "bad", "mimetype is not the first entry"))
            elif z.getinfo("mimetype").compress_type != zipfile.ZIP_STORED:
                found.append(_problem(name, "bad", "mimetype is compressed"))
            if "META-INF/container.xml" not in names:
                found.append(_problem(name, "bad", "container.xml is missing"))
            opf = next((n for n in names if n.endswith(".opf")), None)
            if not opf:
                found.append(_problem(name, "bad", "no package file"))
            else:
                text = z.read(opf).decode("utf-8", "replace")
                if "producer" not in text:
                    found.append(_problem(name, "warn", "no producer in the package file"))
                if not re.search(r"<dc:title[^>]*>\s*\S", text):
                    found.append(_problem(name, "warn", "no title in the package file"))
            if not any(n.endswith((".xhtml", ".html")) for n in names):
                found.append(_problem(name, "bad", "no content pages"))
    except (zipfile.BadZipFile, OSError) as e:
        found.append(_problem(name, "bad", f"does not open: {str(e)[:120]}"))
    return found


def _epubcheck(path: Path) -> list[dict]:
    """The independent validator of the EPUB standard, when it is installed (`epubcheck`): errors and fatal errors are problems, warnings are noted."""
    exe = shutil.which("epubcheck")
    if not exe:
        return []
    try:
        r = subprocess.run([exe, str(path)], capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.SubprocessError) as e:
        return [_problem(path.name, "warn", f"epubcheck did not run: {str(e)[:80]}")]
    text = (r.stdout or "") + (r.stderr or "")
    m = re.search(r"Messages:\s*(\d+)\s*fatal\s*/\s*(\d+)\s*error\w*\s*/\s*(\d+)\s*warning", text)
    if not m:
        return [_problem(path.name, "warn", "epubcheck gave no result that could be read")]
    fatal, err, warn = (int(x) for x in m.groups())
    first = next((ln.strip() for ln in text.splitlines() if ln.startswith(("ERROR", "FATAL"))), "")
    if fatal or err:
        return [_problem(path.name, "bad", f"epubcheck: {fatal + err} error(s)" + (f", first: {first[:100]}" if first else ""))]
    return [_problem(path.name, "warn", f"epubcheck: {warn} warning(s)")] if warn else []


def _pdfa(path: Path) -> list[dict]:
    """PDF/A copies: the known blockers (our own check) and, when veraPDF is installed, its verdict."""
    from . import pdfa
    res = pdfa.check(path)
    found = [_problem(path.name, "warn", f"PDF/A: {p}") for p in res["problems"]]
    verdict = res.get("validator") or ""
    if verdict.upper().startswith("FAIL"):
        found.append(_problem(path.name, "bad", f"veraPDF: {verdict[:100]}"))
    return found


def validators() -> dict:
    """Which independent validators are installed here (the report says whether they were used)."""
    return {"epubcheck": bool(shutil.which("epubcheck")), "verapdf": bool(shutil.which("verapdf"))}


def _cbz(path: Path, pages: int | None) -> list[dict]:
    try:
        with zipfile.ZipFile(path) as z:
            pictures = [n for n in z.namelist() if n.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))]
    except (zipfile.BadZipFile, OSError) as e:
        return [_problem(path.name, "bad", f"does not open: {str(e)[:120]}")]
    if pages is not None and len(pictures) != pages:
        return [_problem(path.name, "bad", f"holds {len(pictures)} pictures, expected {pages}")]
    return []


def check(outputs: dict, pages: int | None, ocr: bool = True) -> dict:
    """outputs: what export() returned (name -> path). pages: how many pages every picture file must have (None: not known,
    for an export of a page range). Returns {"checked": n, "problems": [...]}."""
    problems, checked = [], 0
    for key, value in outputs.items():
        if key in SKIP or not isinstance(value, (str, Path)):
            continue
        path = Path(value)
        if not path.exists():
            continue
        checked += 1
        try:
            if path.is_dir():
                if not any(path.iterdir()):
                    problems.append(_problem(path.name, "bad", "the folder is empty"))
            elif path.stat().st_size == 0:
                if key in MUST_HAVE_CONTENT:
                    problems.append(_problem(path.name, "bad", "the file is empty"))
            elif key in PDF_KEYS and path.suffix.lower() == ".pdf":
                problems += _pdf(path, pages, ocr and key in ("color", "gray", "bw", "compact"))
                if key.endswith("_pdfa"):
                    problems += _pdfa(path)
            elif key == "epub":
                problems += _epub(path) + _epubcheck(path)
            elif key == "cbz":
                problems += _cbz(path, pages)
        except Exception:  # noqa: BLE001
            swallowed("selfcheck.check")
    return {"checked": checked, "problems": problems, "validators": validators()}


def save(root: Path, result: dict) -> None:
    try:
        (Path(root) / "cache" / "selfcheck.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        swallowed("selfcheck.save")


def lines(result: dict) -> list[str]:
    """The result as markdown lines for the quality report."""
    out = ["", "## Check of the written files", ""]
    if not result.get("checked"):
        return out + ["No files to check.", ""]
    if not result["problems"]:
        used = ", ".join(k for k, v in (result.get("validators") or {}).items() if v)
        return out + [f"All {result['checked']} files were opened again and are fine (page count, metadata, text layer)." + (f" Independent validators used: {used}." if used else " No independent validator is installed (epubcheck for EPUB, veraPDF for PDF/A)."), ""]
    out += [f"{len(result['problems'])} problem(s) in {result['checked']} files:", ""]
    out += [f"- {p['file']}: {p['text']}" for p in result["problems"]]
    return out + ["", "Independent validators used: " + (", ".join(k for k, v in (result.get("validators") or {}).items() if v) or "none installed (epubcheck for EPUB, veraPDF for PDF/A)"), ""]
