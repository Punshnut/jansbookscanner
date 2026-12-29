"""Free up space across all books and disks: what could go (by kind, book and disk), how much room that really gives, and how much longer the next export
takes for it. The raw pictures, the pages, the database with all corrections and notes and the saved archives are no kind here: they cannot be chosen.
A book can be marked as kept (a file in its folder): then nothing here and no automatic clean-up touches its work files."""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

from . import clean, config, finished, places, storage, workplace

MARK = ".keep-work"
WORK = {"temp": ("debug", "second", "pdfchunks", "preview", "thumbs"), "pdfparts": ("pdfparts",), "reads": ("reads",), "render": ("render",),
        "ocr": ("ocr",), "processed": ("processed",)}                                   # work files: made again when needed (names as in clean.PARTS)
FILES = ("pdf_color", "pdf_gray", "pdf_bw", "files_rest")                              # finished files: written again by the next export
KINDS = ("small", *WORK, *FILES, "aside")                                                    # aside: doubles and second shots, gone for good


def kept(root: Path) -> bool:
    return (Path(root) / MARK).is_file()


def keep(root: Path, on: bool) -> None:
    f = Path(root) / MARK
    f.write_text("The work files of this book are not cleaned up.\n", encoding="utf-8") if on else f.unlink(missing_ok=True)


BACKUPS = 2                                                                            # the newest copies of the database that always stay
LOG_DAYS = 2                                                                           # logs younger than this are never offered: they may be in use


def small(root: Path) -> list[Path]:
    """The many small things nobody needs: older copies of the database (the newest two stay), page marks of an earlier method that have been made anew,
    pieces of the reflowed PDF, half written files, and what file managers leave behind."""
    copies = sorted((root / "backup").glob("project_*.db"), key=lambda f: f.stat().st_mtime, reverse=True)
    found = [*copies[BACKUPS:], root / "cache" / "reflow", *(f for f in (root / "cache" / "fp").glob("s*.npz") if (root / "cache" / "fp2" / f.name).exists())]
    for d, _dirs, names in os.walk(root):
        cache = "cache" in Path(d).relative_to(root).parts[:1]
        if d != str(root / "cache" / "reflow"):
            found += [Path(d) / n for n in names if n in (".DS_Store", "Thumbs.db", "desktop.ini") or n.startswith("._") or (cache and (n.endswith((".tmp", ".part")) or (n.startswith("tmp") and n.endswith(".npz"))))]
    return found


def logs() -> list[Path]:
    """The program's own logs of earlier days, with the small pictures that belong to them."""
    home, old = config.SCANS_ROOT.expanduser(), time.time() - LOG_DAYS * 86400
    flight = home / "_flight"
    found = [*flight.glob("*.jsonl"), *flight.glob("*.log.*"), *(flight / "frames").glob("*.jpg"), *(home / "_log").glob("*.log*"), home / "launcher.log", home / "ui-error.log"]
    return [f for f in found if f.is_file() and f.stat().st_mtime < old]


def free_logs() -> float:
    found = logs()
    mb = room(found)
    for f in found:
        f.unlink(missing_ok=True)
    return round(mb - room([f for f in found if f.exists()]), 2)


def paths(root: Path, kind: str) -> list[Path]:
    """The files and folders of one kind that exist."""
    root = Path(root)
    if kind in WORK:
        found = [root / d for key, _level, dirs, _note in clean.PARTS if key in WORK[kind] for d in dirs]
        found += [root / "cache" / "emphasis"] if kind == "ocr" else []                 # bold and italic words: worthless without the text they belong to
    elif kind == "small":
        found = small(root)
    elif kind == "aside":
        found = [root / d for d in sorted(storage.ASIDE)]
    elif kind in FILES:
        name, found = root.name, []
        for f in (finished.folder(root).iterdir() if finished.folder(root).is_dir() else ()):
            if not (f.name.startswith((f"{name}.", f"{name}_")) or f.name == "chapters") or f.suffix == ".jbs":
                continue
            of = next((v for v in ("color", "gray", "bw") if f.suffix == ".pdf" and f.name[len(name):].startswith(f"_{v}")), None)
            if kind == (f"pdf_{of}" if of else "files_rest"):
                found.append(f)
    else:
        raise ValueError(f"Unknown part: {kind}")
    return [f for f in found if f.exists()]


def room(found: list[Path]) -> float:
    """The megabytes the disk gets back when these go: blocks as they lie on the disk, and a file with a second name elsewhere gives nothing."""
    seen: dict[tuple, list] = {}
    for top in found:
        for f in ([top] if not top.is_dir() else (Path(d) / n for d, _s, names in os.walk(top) for n in names)):
            try:
                st = f.lstat()
            except OSError:
                continue
            seen.setdefault((st.st_dev, st.st_ino), [st.st_nlink, 0, st.st_blocks * 512 if hasattr(st, "st_blocks") else st.st_size])[1] += 1
    return sum(size for links, names, size in seen.values() if names >= links) / 2**20


def longer(project) -> dict[str, int]:
    """Seconds the next export takes longer when a kind of work files is gone. What it makes anew anyway (the program or the settings have changed) costs nothing."""
    from . import estimate
    from . import progress as PG
    units, past = estimate.units_for(project, "export", {}), PG.history()
    n, shots = len(project.pages()), project.capture_count()
    cost = lambda stage, whole: round(max(0, whole - units.get(stage, 0)) * float(past.get(stage) or PG.SECONDS[stage]))      # noqa: E731
    return {"processed": cost("Dewarping pages", shots), "render": cost("Rendering pages (3 variants)", n), "ocr": cost("OCR", n) if project.setting("ocr") else 0,
            "reads": cost("Tables and formulas", n), "pdfparts": sum(cost(f"PDF {v}", n) for v in ("color", "gray", "bw"))}


def leftovers() -> list[Path]:
    """What a move or a restore that was cut off left behind: half copies, and originals whose copy is in place. Only to be asked while nothing is being moved."""
    def over(d: Path) -> bool:
        return d.name.endswith(".moving") or d.name.startswith(".restore-") or (d.name.endswith(".moved") and places.find(d.name[1:-6]) is not None)
    return workplace.orphans() + [d for r in places.roots() for d in (*r.glob(".*"), *(r / finished.SHELF).glob(".*")) if d.is_dir() and over(d)]


def book(root: Path) -> dict:
    """One line of the plan: {name, title, disk, place, kept, cells: {kind: {mb, disk, s}}}. Empty kinds are left out."""
    from .project import Project
    root = Path(root)
    here, there, bench = places.disk_name(root), places.disk_name(finished.folder(root)), places.disk_name(workplace.folder(root))
    p = Project(root)
    try:
        title = p.get_meta("title") or root.name.replace("_", " ")
        try:
            more = longer(p)
        except Exception:  # noqa: BLE001 - the time is a help, the sizes are the point
            more = {}
    finally:
        p.db.close()
    from . import rawgone
    day = rawgone.gone(root)
    cells = {}
    for kind in KINDS:
        if day and kind in FILES:                                                      # no export can write them again: they are all there is
            continue
        mb = room(paths(root, kind))
        if mb >= 0.001:                                                                # small things add up over many books
            cells[kind] = {"mb": round(mb, 3), "disk": there if kind in FILES else bench if kind in WORK else here, "s": more.get(kind, 0)}
    return {"name": root.name, "title": title, "disk": here, "place": str(root.parent), "kept": kept(root), "cells": cells,
            "raw": {"mb": round(rawgone.room(root), 1), "gone": day, "why_not": rawgone.why_not(root)}}


def plan(moving: bool = False) -> dict:
    """What could go from every book on every connected disk. Looks only."""
    left = {}
    for d in ([] if moving else leftovers()):
        left[places.disk_name(d)] = left.get(places.disk_name(d), 0) + room([d])
    return {"kinds": list(KINDS), "books": [book(r) for r in sorted(places.projects(), key=lambda r: r.name.lower())],
            "disks": [{"name": v["name"], "free_gb": v["free_gb"], "total_gb": v["total_gb"]} for v in places.volumes() if v["ok"]],
            "leftovers": [{"disk": k, "mb": round(v, 1)} for k, v in left.items() if v >= 0.05],
            "logs": {"disk": places.disk_name(config.SCANS_ROOT.expanduser()), "mb": round(room(logs()), 3), "days": LOG_DAYS}}


def free(root: Path, kinds: list[str]) -> float:
    """Removes these kinds from one book; returns the megabytes the disk got back."""
    root = Path(root)
    bad = [k for k in kinds if k not in KINDS]
    if bad or not kinds:
        raise ValueError(f"Unknown part: {', '.join(map(str, bad)) or '-'}")
    if kept(root):
        raise ValueError("The work files of this book are kept on purpose")
    if any(k in WORK for k in kinds):
        workplace.need(root)
    if any(k in FILES for k in kinds):
        from . import rawgone
        if rawgone.gone(root):
            raise ValueError("The raw pictures of this book are deleted: its finished files are all there is")
        finished.need(root)
    if "processed" in kinds:
        clean.note_sizes(root)
    gone = 0.0
    for kind in kinds:
        found = paths(root, kind)
        before = room(found)
        if kind == "aside":
            for which in storage.ASIDE:
                storage.empty_aside(root, which)
        else:
            for f in found:
                shutil.rmtree(f, ignore_errors=True) if f.is_dir() and not f.is_symlink() else f.unlink(missing_ok=True)
        gone += before - room(found)
    for d in ("cache/geometry", "cache/processed", "cache/ocr", "cache/render", "cache/thumbs"):
        (root / d).mkdir(parents=True, exist_ok=True)                                   # the pipeline expects the folders to exist
    storage.forget(root)
    return round(gone, 3)


def free_leftovers() -> float:
    found = leftovers()
    mb = room(found)
    for d in found:
        shutil.rmtree(d, ignore_errors=True)
    return round(mb - room([d for d in found if d.exists()]), 1)
