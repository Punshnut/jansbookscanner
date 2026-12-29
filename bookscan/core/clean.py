"""Cleaning up: what a project keeps only to be fast (caches, diagnostic pictures) can go and will be made again when needed.
Never touched: the raw pictures, the project database and its backups, corrections, notes, the finished files in pdf/.
Three levels: light (diagnostics and temporary files, nothing slow to remake), medium (also the page renderings: the next export
renders again), all (also straightened pages, geometry and text recognition: the next export starts almost from scratch)."""
from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path

from . import places
from .config import SCANS_ROOT
from .system import free_gb

LEVELS = ("light", "medium", "all")
# (key, level it first belongs to, folders relative to the project, what it costs to remake)
PARTS = [
    ("debug", "light", ["debug"], "nothing: diagnostic pictures"),
    ("thumbs", "light", ["cache/thumbs"], "seconds"),
    ("second", "light", ["cache/ocr2"], "seconds per page, only when you ask for a second opinion"),
    ("pdfchunks", "light", ["cache/pdfchunks"], "nothing: temporary"),
    ("pdfparts", "light", ["cache/pdfparts"], "the next export builds the PDF blocks again"),
    ("preview", "light", ["cache/preview"], "seconds, when you ask for a preview again"),
    ("reads", "medium", ["cache/reads"], "tables, pictures and formulas are read again"),
    ("render", "medium", ["cache/render"], "the next export renders every page again"),
    ("processed", "all", ["cache/processed", "cache/geometry"], "straightening every page again (long for big books)"),
    ("ocr", "all", ["cache/ocr"], "reading the text of every page again (long for big books)"),
]


def _size(path: Path) -> int:
    """Total size of a folder tree in bytes; files that vanish or cannot be read are skipped."""
    total = 0
    for dp, _dn, fn in os.walk(path):
        for f in fn:
            try:
                total += os.path.getsize(os.path.join(dp, f))
            except OSError:
                pass
    return total


def plan(root: Path) -> list[dict]:
    """[{key, level, mb, note}] for what exists in the project folder."""
    out = []
    for key, level, dirs, note in PARTS:
        mb = sum(_size(Path(root) / d) for d in dirs if (Path(root) / d).is_dir()) / 2**20
        if mb > 0.01:
            out.append({"key": key, "level": level, "mb": round(mb, 1), "note": note, "dirs": dirs})
    return out


def by_level(items: list[dict], level: str) -> list[dict]:
    keep = LEVELS[: LEVELS.index(level) + 1]
    return [i for i in items if i["level"] in keep]


def summary(root: Path) -> dict:
    items = plan(root)
    return {lv: round(sum(i["mb"] for i in by_level(items, lv)), 1) for lv in LEVELS} | {"items": items}


def spared(root: Path) -> None:
    """A book without raw pictures: what else is made again is all that is left of its pages here. Taking off the mark (the lock) allows it."""
    if (Path(root) / "raw_gone.json").exists() and (Path(root) / ".keep-work").exists():
        raise ValueError("The work files of this book are kept on purpose")


SIZES = "flat_sizes.json"


def note_sizes(root: Path) -> None:
    """Before the straightened pages go: how large each one was. The finished pages stay, and hits in the reader or something to erase
    can only be placed on them when that is known."""
    from PIL import Image
    cache = Path(root) / "cache"
    sizes = flat_sizes(root)
    for f in (cache / "processed").glob("*_flat.jpg"):
        try:
            with Image.open(f) as im:                                 # (reads the head of the file only)
                sizes[f.name[:-9]] = list(im.size)
        except OSError:
            continue
    if sizes:
        (cache / SIZES).write_text(json.dumps(sizes), encoding="utf-8")


def flat_sizes(root: Path) -> dict[str, list[int]]:
    """{page: [width, height]} of straightened pages that were cleaned up."""
    try:
        return json.loads((Path(root) / "cache" / SIZES).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def run(root: Path, level: str = "light") -> float:
    """Removes what belongs to `level` (and the levels below); returns the megabytes freed."""
    if level not in LEVELS:
        raise ValueError(f"level must be one of {', '.join(LEVELS)}")
    spared(root)
    freed = 0.0
    if level == "all":
        note_sizes(root)
    for i in by_level(plan(root), level):
        for d in i["dirs"]:
            p = Path(root) / d
            if p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
        freed += i["mb"]
    for d in ("cache/geometry", "cache/processed", "cache/ocr", "cache/render", "cache/thumbs"):
        (Path(root) / d).mkdir(parents=True, exist_ok=True)          # the pipeline expects the folders to exist
    return round(freed, 1)


def all_projects(base: Path | None = None) -> list[dict]:
    """Regenerable size of every project: [{name, path, light, medium, all, raw_mb, last}]"""
    bases = [Path(base).expanduser()] if base else places.roots()
    out = []
    for d in sorted(p for b in bases if b.is_dir() for p in b.iterdir() if not p.name.startswith(".") and (p / "project.db").is_file() and not (p / ".trashed").exists()):
        s = summary(d)
        last = max((f.stat().st_mtime for f in (d / "project.db",) if f.exists()), default=0)
        out.append({"name": d.name, "path": str(d), "light": s["light"], "medium": s["medium"], "all": s["all"], "last": last,
                    "raw_mb": round(_size(d / "raw") / 2**20, 1)})
    return out


# ---------------------------------------------------------------- automatic
SWEEP_FILE = ".last-sweep"


def auto_after_export(root: Path, parts_gb_limit: float = 2.0, low_disk_gb: float = 15.0) -> float:
    """After an export: always the diagnostic and temporary files; the PDF blocks too if the disk is getting full or they are big
    (they only make the next export faster)."""
    freed = 0.0
    for key in ("debug", "pdfchunks", "second"):
        for i in plan(root):
            if i["key"] == key:
                for d in i["dirs"]:
                    shutil.rmtree(Path(root) / d, ignore_errors=True)
                freed += i["mb"]
    parts = next((i for i in plan(root) if i["key"] == "pdfparts"), None)
    if parts and not (Path(root) / ".keep-work").exists() and (free_gb(Path(root) / "cache") < low_disk_gb or parts["mb"] > parts_gb_limit * 1024):
        for d in parts["dirs"]:
            shutil.rmtree(Path(root) / d, ignore_errors=True)
        freed += parts["mb"]
    return round(freed, 1)


def monthly_sweep(base: Path | None = None, days: int = 30, idle_days: int = 14) -> float:
    """Once a month: projects that have been left alone for two weeks lose their PDF blocks and diagnostics. Returns megabytes freed."""
    base = Path(base or SCANS_ROOT).expanduser()
    marker = base / SWEEP_FILE
    now = time.time()
    if (base / ".no-auto-clean").exists() or not base.is_dir():
        return 0.0
    if marker.exists() and now - marker.stat().st_mtime < days * 86400:
        return 0.0
    freed = 0.0
    for p in all_projects(None if base == SCANS_ROOT.expanduser() else base):
        if now - p["last"] > idle_days * 86400 and not (Path(p["path"]) / ".keep-work").exists():
            freed += run(Path(p["path"]), "light")
    marker.write_text(time.strftime("%Y-%m-%d"))
    return round(freed, 1)
