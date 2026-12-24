"""Regions: what jbs needs to know to read a document from a place - the language, the currency, how numbers and dates are written, which words
name a kind of document, a total, a net amount or VAT, and which VAT rates are usual there.

They are plain data (JSON), like the profiles: the built-in ones in bookscan/profiles/regions/, your own in ~/Scans/regions/ (same format; the same
id replaces the built-in one, a new id adds a region). Nothing else has to change to teach jbs a new country: copy a file, translate the words.
The setting `doc_regions` says which regions a project reads (empty: all of them, the best fit is chosen per document).
"""
from __future__ import annotations

import json
import subprocess
from functools import lru_cache
from pathlib import Path

from .config import SCANS_ROOT

BUILTIN = Path(__file__).resolve().parent.parent / "profiles" / "regions"
REQUIRED = ("languages", "currency", "types", "total_keys")


def _load(folder: Path) -> dict[str, dict]:
    out = {}
    for f in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            if all(k in d for k in REQUIRED):
                out[f.stem] = d
        except (OSError, ValueError):
            continue
    return out


def all_regions() -> dict[str, dict]:
    return {**_load(BUILTIN), **_load(SCANS_ROOT.expanduser() / "regions")}


def active(ids: list[str] | None) -> dict[str, dict]:
    """The regions a project reads: the ones listed (unknown ids are ignored), all of them when the list is empty."""
    every = all_regions()
    chosen = {i: every[i] for i in (ids or []) if i in every}
    return chosen or every


def describe(lang: str = "en") -> list[dict]:
    """[{id, title, languages, currency, types}] for the settings and the masks."""
    out = []
    for rid, d in all_regions().items():
        title = (d.get("title") or {}).get(lang) or (d.get("title") or {}).get("en") or rid
        out.append({"id": rid, "title": title, "languages": d["languages"], "currency": d["currency"], "types": [t["label"] for t in d["types"].values()][:8]})
    return out


def ocr_langs(ids: list[str] | None, base: str = "deu+eng") -> str:
    """The Tesseract languages that the chosen regions need (and English, which almost every document has some of); `base` if none are chosen."""
    if not ids:
        return base
    langs: list[str] = []
    for d in active(ids).values():
        for lang in d["languages"]:
            if lang not in langs:
                langs.append(lang)
    if "eng" not in langs:
        langs.append("eng")
    return "+".join(langs)


@lru_cache(maxsize=1)
def installed_langs() -> tuple[str, ...]:
    """What Tesseract has on this computer (empty when it cannot be asked)."""
    try:
        from .system import tool
        out = subprocess.run([tool("tesseract"), "--list-langs"], capture_output=True, text=True, timeout=15).stdout.split()[1:]
        return tuple(out)
    except Exception:  # noqa: BLE001
        return ()


def missing_langs(ids: list[str] | None) -> list[str]:
    have = set(installed_langs())
    return [x for x in ocr_langs(ids).split("+") if have and x not in have]
