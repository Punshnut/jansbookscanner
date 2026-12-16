"""Orientation and script of the pages (jbs orient): Tesseract's orientation and script detection on the text pages.
Finds a page that stands on its head or on its side (the text recognition would read nothing), and the script of the book
(Latin, Fraktur, Greek, Cyrillic ...) so that the matching language data can be recommended."""
from __future__ import annotations

import json
import re
import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..core.system import tool

# script reported by Tesseract -> language data that reads it (first choice first)
SCRIPT_LANGS = {"Fraktur": ["frk", "deu_latf", "script/Fraktur"], "Greek": ["ell", "grc"], "Cyrillic": ["rus", "ukr", "bul"], "Hebrew": ["heb"],
                "Arabic": ["ara"], "Han": ["chi_sim", "chi_tra"], "Hangul": ["kor"], "Japanese": ["jpn"], "Devanagari": ["hin"]}


def parse_osd(text: str) -> dict | None:
    """Output of `tesseract --psm 0` -> {rotate, conf, script, script_conf}; None if it did not manage."""
    g = lambda k: (re.search(k + r":\s*([^\n]+)", text) or [None, None])[1]  # noqa: E731
    try:
        return {"rotate": int(g("Rotate")), "conf": float(g("Orientation confidence")), "script": (g("Script") or "").strip(),
                "script_conf": float(g("Script confidence"))}
    except (TypeError, ValueError):
        return None


def detect(image: Path, dpi: float = 300) -> dict | None:
    try:
        r = subprocess.run([tool("tesseract"), str(image), "stdout", "--psm", "0", "-l", "osd", "--dpi", str(int(dpi))], capture_output=True, text=True, timeout=45)
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_osd(r.stdout + r.stderr)


def recommend(scripts: Counter, ocr_langs: str, installed: list[str]) -> list[str]:
    """Advice lines: which language data fits the script found, and whether it is installed / used."""
    out = []
    used = set(ocr_langs.split("+"))
    for script, n in scripts.most_common():
        if script in ("Latin", "", "NULL") or n < 3:
            continue
        cands = SCRIPT_LANGS.get(script, [])
        have = [c for c in cands if c in installed]
        if not cands:
            out.append(f"{n} pages look like {script}: no recommendation known")
        elif used & set(cands):
            out.append(f"{n} pages look like {script}: the language data in use ({', '.join(sorted(used & set(cands)))}) fits")
        elif have:
            out.append(f"{n} pages look like {script}: set ocr_langs to include {have[0]} (installed), e.g. jbs set <p> ocr_langs '\"{have[0]}+{ocr_langs.split('+')[0]}\"'")
        else:
            out.append(f"{n} pages look like {script}: install the Tesseract language data {cands[0]} and add it to ocr_langs")
    return out


def run_book(project, workers: int = 3, min_conf: float = 8.0) -> dict:
    """{"turned": [(position, rotate, conf)], "scripts": Counter, "checked": n} over the text pages that have a rendered picture.

    Detection is a Tesseract subprocess per page, so a small thread pool is enough.
    """
    root = Path(project.root)
    pos = {p.key: i for i, p in enumerate(project.pages(), 1)}
    jobs = []
    for d in sorted((root / "cache" / "geometry").glob("s*.json")):
        try:
            for x in json.loads(d.read_text())["pages"]:
                if x.get("ok") and x.get("measure", {}).get("ptype") == "text" and x["key"] in pos:
                    img = root / "cache" / "render" / f"{x['key']}_gray.jpg"
                    if img.is_file():
                        jobs.append((x["key"], img))
        except (OSError, ValueError, KeyError):
            continue
    dpi = float(project.setting("out_dpi") or 300)
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        res = list(ex.map(lambda j: (j[0], detect(j[1], dpi)), jobs))
    turned = [(pos[k], r["rotate"], r["conf"]) for k, r in res if r and r["rotate"] and r["conf"] >= min_conf]
    scripts = Counter(r["script"] for _, r in res if r and r["script_conf"] >= 2.0)
    return {"turned": sorted(turned), "scripts": scripts, "checked": sum(1 for _, r in res if r)}
