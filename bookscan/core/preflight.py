"""Pre-flight check (jbs preflight): is everything in place before you start a whole book? Each line says ok, check or problem,
and what to do. The rules are pure functions of plain facts, so they can be tested; run() collects the facts from the computer."""
from __future__ import annotations

import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import places, system

# metadata language -> Tesseract language (the common ones; anything else is passed through as written)
MIN_DPI = 250          # below this the letters of small print lose their shape
LANG_MAP = {"de": "deu", "en": "eng", "fr": "fra", "es": "spa", "it": "ita", "nl": "nld", "pt": "por", "la": "lat", "pl": "pol", "cs": "ces",
            "sv": "swe", "da": "dan", "no": "nor", "fi": "fin", "ru": "rus", "el": "ell", "tr": "tur", "hu": "hun", "ga": "gle"}


def evaluate(settings: dict, meta: dict, tess_langs: list[str], cameras: list[str], forecast: dict, lamp: bool, pages: int, have_tesseract: bool = True,
             scripts=None, dpi: float | None = None) -> list[dict]:
    """[{key, level (ok|warn|bad), text, fix}] in the order a person would work through them.

    Pure function from facts (tools, settings, disk, scripts) to a checklist, which keeps it easy to test.
    """
    out = []

    def add(key, level, text, fix=""):
        out.append({"key": key, "level": level, "text": text, "fix": fix})
    if not have_tesseract:
        add("ocr", "bad", "Text recognition (Tesseract) was not found", "Install it, see `jbs doctor`")
    else:
        wanted = [x for x in str(settings.get("ocr_langs") or "").split("+") if x]
        gone = [x for x in wanted if x not in tess_langs]
        book = LANG_MAP.get((meta.get("language") or "").lower()[:2], "")
        if gone:
            add("ocr", "bad", f"OCR language not installed: {', '.join(gone)}", "Install the Tesseract language data, or change `ocr_langs`")
        elif book and book not in wanted and settings.get("ocr"):
            add("ocr", "warn", f"The book's language ({meta.get('language')}) is not among the OCR languages ({'+'.join(wanted)})", f"jbs set <p> ocr_langs '\"{book}+{wanted[0] if wanted else 'eng'}\"'")
        else:
            add("ocr", "ok", "Text recognition ready (" + "+".join(wanted) + ")" if settings.get("ocr") else "Text recognition is off for this project")
    if scripts and have_tesseract and settings.get("ocr", True):                  # what the first pages look like: Latin, Fraktur, Greek ...
        from ..text import orient
        advice = orient.recommend(scripts, str(settings.get("ocr_langs") or ""), tess_langs)
        top = scripts.most_common(1)[0][0]
        if advice and not all("fits" in a for a in advice):
            for line in advice:
                if "fits" not in line:
                    add("script", "warn", line, "Settings: OCR languages (or the profile oldprint for Fraktur)")
        else:
            add("script", "ok", f"The pages look like {top}: the OCR languages fit")
    cam = settings.get("camera_name")
    if not cameras:
        add("camera", "warn", "The computer lists no cameras (the list may just be unavailable)", "Plug the scanner in; `jbs cameras`")
    elif cam and not any(cam.lower() in c.lower() for c in cameras):
        add("camera", "bad", f"The camera '{cam}' is not among the connected ones", "Plug it in, or pick another in Settings")
    else:
        add("camera", "ok", f"Camera found: {cam}")
    exp = int(settings.get("expected_pages") or 0)
    if not exp:
        add("length", "warn", "The length of the book is not set", "Set `expected_pages`: progress, time left and completeness use it")
    else:
        need, free = forecast.get("need_gb"), forecast.get("free_gb", 0)
        if need is not None and not forecast.get("enough", True):
            add("disk", "bad", f"Not enough disk space: {free} GB free, about {need} GB needed and {forecast.get('peak_gb', 0)} GB more during the export",
                "Free some space or move the Scans folder")
        else:
            add("disk", "ok", f"Disk space fine: {free} GB free" + (f", about {need} GB needed for the rest" if need is not None else ""))
    if dpi:
        if dpi >= MIN_DPI:
            add("resolution", "ok", f"Resolution on the page: about {dpi:.0f} dpi")
        else:
            add("resolution", "warn", f"Resolution on the page is only about {dpi:.0f} dpi: small print gets hard to read", "Lower the camera or use one with more pixels")
    if not (meta.get("title") and meta.get("language")):
        add("meta", "warn", "Title or language of the book is missing", "Fill them in under Projects/Export: PDFs, citation and OCR use them")
    else:
        add("meta", "ok", f"Metadata: {meta.get('title')}")
    if pages == 0 and not lamp:
        add("lamp", "warn", "No lamp profile yet: shadows and hot spots of the lamp are only estimated from the pages", "Optional: `jbs calibrate <p>` with a white sheet")
    elif lamp:
        add("lamp", "ok", "Lamp profile recorded")
    if not settings.get("sound") and not settings.get("speech"):
        add("sound", "warn", "Sound and speech are off: you get no sound when a page was taken", "Settings: sound on")
    return out


def script_sample(project, max_pages: int = 5):
    """Script of a few text pages (Tesseract orientation and script detection), kept in cache/script.json and made again when the book has grown by half (at least by twenty pages).
    None while no page has been straightened yet.

    Cached script detection; a few pages are enough to choose the OCR language data.
    """
    import json
    from collections import Counter
    from pathlib import Path
    from ..text import orient
    root = Path(project.root)
    f = root / "cache" / "script.json"
    n = len(project.pages())
    try:
        old = json.loads(f.read_text())
        if n - old["n"] < max(20, old["n"] // 2) and old["scripts"]:
            return Counter(old["scripts"])
    except (OSError, ValueError, KeyError):
        pass
    imgs = []
    grey = {f.name[:-9] for f in (root / "cache" / "render").glob("*_gray.jpg")}
    for d in sorted((root / "cache" / "geometry").glob("s*.json")):
        try:
            for x in json.loads(d.read_text())["pages"]:
                if x.get("ok") and x.get("measure", {}).get("ptype") == "text":
                    if x["key"] in grey:
                        imgs.append(root / "cache" / "render" / f"{x['key']}_gray.jpg")
        except (OSError, ValueError, KeyError):
            continue
    if not imgs:
        return None
    step = max(1, len(imgs) // max_pages)
    dpi = float(project.setting("out_dpi") or 300)
    with ThreadPoolExecutor(max_pages) as ex:                  # (Tesseract is a program of its own: the pages are looked at side by side)
        res = list(ex.map(lambda i: orient.detect(i, dpi), imgs[::step][:max_pages]))
    scripts = Counter(r["script"] for r in res if r and r["script_conf"] >= 2.0)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"n": n, "scripts": dict(scripts)}))
    return scripts or None


def page_dpi(project, settings: dict) -> float | None:
    """Resolution the camera really gives on the page: as measured for this project (mat grid), else from the field width."""
    try:
        measured = float(json.loads((Path(project.root) / "cache" / "layout.json").read_text())["dpi"])
        if measured > 0:
            return measured
    except (OSError, ValueError, KeyError, TypeError):
        pass
    width, field = settings.get("width"), settings.get("field_width_mm")
    return width / field * 25.4 if width and field else None


def run(project, deep: bool = True) -> list[dict]:
    s, meta = project.settings(), project.metadata()
    tess = []
    have = system.have("tesseract")
    if have:
        try:
            r = subprocess.run([system.tool("tesseract"), "--list-langs"], capture_output=True, text=True, timeout=15)
            tess = [x.strip() for x in r.stdout.splitlines()[1:] if x.strip()]
        except (OSError, subprocess.SubprocessError):
            have = False
    lamp = any((project.root / "calibration").glob("lamp_*.npz")) if (project.root / "calibration").is_dir() else False
    scripts = script_sample(project) if (deep and have and s.get("ocr", True)) else None
    items = evaluate(s, meta, tess, system.list_cameras(), project.forecast(), lamp, len(project.pages()), have, scripts, page_dpi(project, s))
    kind = places.filesystem(project.root)
    if kind in places.NETWORK:
        items.append({"key": "place", "level": "warn", "text": "The book is on a network drive: a lost connection can damage its database", "fix": "Scan onto a local disk and move the book afterwards"})
    elif kind in places.SMALL_FILES:
        items.append({"key": "place", "level": "warn", "text": "The book is on a FAT disk: files over 4 GB do not fit", "fix": "Use exFAT, APFS or another disk"})
    return items


def worst(items: list[dict]) -> str:
    return "bad" if any(i["level"] == "bad" for i in items) else "warn" if any(i["level"] == "warn" for i in items) else "ok"
