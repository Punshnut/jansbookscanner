"""The languages jbs knows: for the interface (web/lang/<code>.json), for text recognition (Tesseract packs) and their script and direction.

The files of web/lang/ are the truth for which interface languages exist; this table adds what a file does not say: the Tesseract packs, the
script, the direction. A language file may name a `base` in its `_meta`: it then holds only what differs, and everything else comes from the
base (and then from English). Plan and order of the languages: see the wiki page Languages."""
from __future__ import annotations

import json
from pathlib import Path

LANG_DIR = Path(__file__).resolve().parent.parent / "web" / "lang"
SECTIONS = ("ui", "server", "patterns", "words", "issues", "reasons", "parts")

# code: (Tesseract packs, script, right to left). "" = no pack in Tesseract (interface only).
KNOWN: dict[str, tuple[str, str, bool]] = {
    "en": ("eng", "Latin", False), "de": ("deu", "Latin", False), "es": ("spa", "Latin", False), "ga": ("gle", "Latin", False),
    "fr": ("fra", "Latin", False), "it": ("ita", "Latin", False), "nl": ("nld", "Latin", False), "pt-PT": ("por", "Latin", False), "pt-BR": ("por", "Latin", False),
    "es-MX": ("spa", "Latin", False),
    "pl": ("pol", "Latin", False), "cs": ("ces", "Latin", False), "sv": ("swe", "Latin", False), "da": ("dan", "Latin", False),
    "fi": ("fin", "Latin", False), "hu": ("hun", "Latin", False), "ro": ("ron", "Latin", False), "tr": ("tur", "Latin", False),
    "ru": ("rus", "Cyrillic", False), "uk": ("ukr", "Cyrillic", False), "el": ("ell", "Greek", False), "bg": ("bul", "Cyrillic", False),
    "ca": ("cat", "Latin", False), "hr": ("hrv", "Latin", False), "sk": ("slk", "Latin", False), "sl": ("slv", "Latin", False),
    "nb": ("nor", "Latin", False), "nn": ("nor", "Latin", False), "is": ("isl", "Latin", False), "lt": ("lit", "Latin", False), "lv": ("lav", "Latin", False),
    "et": ("est", "Latin", False), "sr": ("srp+srp_latn", "Cyrillic", False), "mk": ("mkd", "Cyrillic", False), "sq": ("sqi", "Latin", False),
    "be": ("bel", "Cyrillic", False), "cy": ("cym", "Latin", False), "gl": ("glg", "Latin", False), "eu": ("eus", "Latin", False),
    "mt": ("mlt", "Latin", False), "lb": ("ltz", "Latin", False), "oc": ("oci", "Latin", False), "br": ("bre", "Latin", False),
    "he": ("heb", "Hebrew", True), "ar": ("ara", "Arabic", True), "fa": ("fas", "Arabic", True), "ur": ("urd", "Arabic", True),
    "ka": ("kat", "Georgian", False), "hy": ("hye", "Armenian", False), "az": ("aze", "Latin", False), "kk": ("kaz", "Cyrillic", False),
    "uz": ("uzb", "Latin", False), "ps": ("pus", "Arabic", True), "ku": ("kmr", "Latin", False), "mn": ("mon", "Cyrillic", False),
    "ja": ("jpn", "Japanese", False), "ko": ("kor", "Hangul", False), "zh-Hans": ("chi_sim", "Han", False), "zh-Hant": ("chi_tra", "Han", False),
    "hi": ("hin", "Devanagari", False), "bn": ("ben", "Bengali", False), "ta": ("tam", "Tamil", False), "te": ("tel", "Telugu", False),
    "mr": ("mar", "Devanagari", False), "gu": ("guj", "Gujarati", False), "kn": ("kan", "Kannada", False), "ml": ("mal", "Malayalam", False),
    "pa": ("pan", "Gurmukhi", False), "ne": ("nep", "Devanagari", False), "si": ("sin", "Sinhala", False), "bo": ("bod", "Tibetan", False),
    "th": ("tha", "Thai", False), "vi": ("vie", "Latin", False), "id": ("ind", "Latin", False), "ms": ("msa", "Latin", False),
    "fil": ("fil", "Latin", False), "km": ("khm", "Khmer", False), "lo": ("lao", "Lao", False), "my": ("mya", "Myanmar", False),
    "sw": ("swa", "Latin", False), "af": ("afr", "Latin", False), "am": ("amh", "Ethiopic", False), "yo": ("yor", "Latin", False),
    "ha": ("", "Latin", False), "zu": ("", "Latin", False), "xh": ("", "Latin", False), "so": ("", "Latin", False),
    "rw": ("", "Latin", False), "ig": ("", "Latin", False), "mg": ("", "Latin", False),
    # recognition only (no interface): old languages, old print
    "la": ("lat", "Latin", False), "grc": ("grc", "Greek", False), "frk": ("frk", "Fraktur", False), "yi": ("yid", "Hebrew", True),
    "enm": ("enm", "Latin", False), "frm": ("frm", "Latin", False), "eo": ("epo", "Latin", False), "san": ("san", "Devanagari", False),
}


def tess_for(code: str) -> str:
    """The Tesseract pack(s) for a language code ('' = none): the exact code first, then the language part (pt-BR -> por)."""
    row = KNOWN.get(code) or KNOWN.get(code.split("-")[0]) or next((v for k, v in KNOWN.items() if k.split("-")[0] == code.split("-")[0]), None)
    return row[0] if row else ""


def read(code: str, folder: Path | None = None) -> dict:
    return json.loads(((folder or LANG_DIR) / f"{code}.json").read_text(encoding="utf-8"))


def chain(code: str, folder: Path | None = None) -> list[str]:
    """[code, its base, the base of that ...]: where a text is looked for, before English."""
    out, seen = [], set()
    while code and code not in seen:
        seen.add(code)
        out.append(code)
        try:
            code = (read(code, folder).get("_meta") or {}).get("base") or ""
        except (OSError, ValueError):
            break
    return out


def merged(code: str, folder: Path | None = None) -> dict:
    """The whole table of a language: the texts of its base (and the base's base) with its own on top."""
    out: dict = {}
    for c in reversed(chain(code, folder)):
        d = read(c, folder)
        for sec in SECTIONS:
            out.setdefault(sec, {}).update(d.get(sec, {}))
        out["_meta"] = d.get("_meta", {})
    return out


def listing(folder: Path | None = None) -> list[dict]:
    """The interface languages for the picker: every file is one. A broken contribution is left out, it must not take the interface down."""
    out = []
    for f in sorted((folder or LANG_DIR).glob("*.json")):
        try:
            meta = json.loads(f.read_text(encoding="utf-8"))["_meta"]
        except (ValueError, KeyError, OSError):
            continue
        tess, script, rtl = KNOWN.get(f.stem, ("", "", False))
        out.append({"code": f.stem, "name": meta["name"], "beta": bool(meta.get("beta")), "base": meta.get("base") or "",
                    "dir": meta.get("dir") or ("rtl" if rtl else "ltr"), "script": script, "tess": tess})
    return out
