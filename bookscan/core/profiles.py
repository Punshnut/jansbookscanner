"""Profiles: a named set of settings (resolution, colour, compression, which PDFs) for a purpose - reading, research, archive, small.
They are plain data (JSON): the built-in ones in bookscan/profiles/, your own in ~/Scans/profiles/ (same format, same name replaces)."""
from __future__ import annotations

import json
from pathlib import Path

from .config import SCANS_ROOT, validate_setting

BUILTIN = Path(__file__).resolve().parent.parent / "profiles"


def _load(folder: Path) -> dict[str, dict]:
    """Read the profile JSON files of a folder, keyed by file name; broken files are ignored."""
    out = {}
    for f in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            if isinstance(d.get("settings"), dict):
                out[f.stem] = d
        except (OSError, ValueError):
            continue
    return out


def all_profiles() -> dict[str, dict]:
    return {**_load(BUILTIN), **_load(SCANS_ROOT.expanduser() / "profiles")}


ORDER = ("book", "oldprint", "magazine", "notebook", "sheet", "album", "comic", "reading", "research", "archive", "small")
LOCKED_AFTER_SCAN = ("layout",)                  # a book that is already scanned keeps its page layout


def describe(lang: str = "en") -> list[dict]:
    """[{name, title, description, settings}] with the texts in `lang` (English if missing)."""
    out = []
    items = sorted(all_profiles().items(), key=lambda kv: (ORDER.index(kv[0]) if kv[0] in ORDER else len(ORDER), kv[0]))
    for name, d in items:
        pick = lambda k, d=d, name=name: (d.get(k) or {}).get(lang) or (d.get(k) or {}).get("en") or name   # noqa: E731
        out.append({"name": name, "group": d.get("group", "quality"), "title": pick("title"), "description": pick("description"), "settings": d["settings"]})
    return out


def apply(project, name: str) -> dict:
    """Sets the settings of the profile on the project (all checked first, nothing is saved if one is wrong); returns what changed."""
    prof = all_profiles().get(name)
    if prof is None:
        raise KeyError(f"Unknown profile: {name} (known: {', '.join(all_profiles())})")
    checked = {k: validate_setting(k, v) for k, v in prof["settings"].items()}
    skipped = [k for k in checked if k in LOCKED_AFTER_SCAN and project.capture_count() > 0 and project.setting(k) != checked[k]]
    checked = {k: v for k, v in checked.items() if k not in skipped}
    changed = {k: (project.setting(k), v) for k, v in checked.items() if project.setting(k) != v}
    for k, v in checked.items():
        project.set_setting(k, v)
    out = {k: {"from": a, "to": b} for k, (a, b) in changed.items()}
    if skipped:
        out["_skipped"] = skipped                   # what was left alone because the book is already scanned
    return out


SAVE_KEYS = ("sheet_format", "layout", "auto_spine", "glare_second_shot", "shift_second_shot", "page_identity", "keep_paper_tone", "unaltered", "match_pages", "out_dpi", "bw_dpi",
             "bw_method", "jpeg_out", "denoise", "sharpen", "paper_clean", "paper_texture", "ocr", "ocr_langs", "reading_direction", "variants", "focal_factor",
             "field_width_mm", "dpi", "expected_pages")


def save_from_project(project, name: str, group: str = "quality") -> Path:
    """Writes the settings of a finished book as your own profile (~/Scans/profiles/<name>.json), e.g. as the start for the next volume of a series."""
    if not name or any(c in name for c in "/\\ ") or name.startswith("."):
        raise ValueError("a profile name is one word without slashes")
    d = SCANS_ROOT.expanduser() / "profiles"
    d.mkdir(parents=True, exist_ok=True)
    st = project.settings()
    settings = {k: st[k] for k in SAVE_KEYS if k in st and st[k] is not None and k != "expected_pages"}
    path = d / f"{name}.json"
    path.write_text(json.dumps({"group": group, "title": {"en": name}, "description": {"en": f"Saved from the project {project.name}"},
                                "settings": settings}, indent=1, ensure_ascii=False), encoding="utf-8")
    return path
