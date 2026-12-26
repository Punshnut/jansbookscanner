"""The development export tracker: the long record of every export of a book, kept from run to run (the timeline of `timeline.py` is overwritten by the next job).
It exists for development: to judge a change of the program on the same book, before and after.

One row per finished export or processing run in `cache/export_history.jsonl` of the project: when, how long, per stage seconds and
how busy the machine was during it, the pages, the version of the program, how many findings the book had afterwards. Read back with
`jbs devtracker` (alias `jbs tracker`), which puts the runs of one book (or of all books) side by side, so that a change of the program can be judged by
the same book before and after: time per stage, core use, and a guess how much an overlap of stages could still save.
The rows say nothing about the content of the book.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

from .. import __version__
from .log import swallowed

NAME = "export_history.jsonl"


def path_of(root: Path) -> Path:
    return Path(root) / "cache" / NAME


def _commit() -> str:
    """Short git commit of the program, if it runs from a checkout (empty otherwise)."""
    try:
        here = Path(__file__).resolve().parent
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=here, capture_output=True, text=True, timeout=3)
        return out.stdout.strip() if out.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def summarise(rows: list[dict], analysis: dict) -> dict:
    """One row for the history from the rows of a timeline and their analysis: stages with seconds and core use, and the estimate for an overlap."""
    head = rows[0] if rows else {}
    cpus = int(head.get("cpus") or os.cpu_count() or 1)
    wall = float(analysis.get("seconds") or 0)
    samples = [r for r in rows if r.get("ev") == "s" and r.get("load") is not None and not r.get("scan")]
    stages = []
    for st in analysis.get("stages", []):
        a, b = st["start"], st["start"] + (st.get("seconds") or 0)
        loads = [r["load"] for r in samples if a <= r["t"] < b]
        use = (sum(loads) / len(loads) / cpus) if loads else None
        stages.append({"stage": st["stage"], "seconds": st.get("seconds"), "units": st.get("units"), "core_use": round(use, 2) if use is not None else None,
                       "s_per_unit": round(st["seconds"] / st["units"], 3) if st.get("units") and st.get("seconds") else None})
    # a guess: seconds the stages spent below full use, bounded by half of the run; a real overlap can use part of it
    idle = sum((s_["seconds"] or 0) * (1 - min(1.0, s_["core_use"])) for s_ in stages if s_["core_use"] is not None)
    # how the time of one unit spreads inside a stage (gaps between two reports): the median says the pace, the high ones say stalls
    for st in stages:
        marks = [r["t"] for r in rows if r.get("ev") == "cb" and r.get("stage") == st["stage"]]
        gaps = sorted(b - a_ for a_, b in zip(marks, marks[1:]))
        if len(gaps) >= 4:
            st["gap_p50"], st["gap_p90"], st["gap_max"] = (round(gaps[len(gaps) // 2], 2), round(gaps[int(len(gaps) * 0.9)], 2), round(gaps[-1], 2))
    units, left = head.get("units") or {}, head.get("units_left") or {}
    for st in stages:                                     # what the stage really had to do against the whole: the rest came from the cache
        u, l_ = units.get(st["stage"]), left.get(st["stage"])
        if u and l_ is not None:
            st["cached_share"] = round(1 - min(1.0, l_ / u), 2)
    loads_all = sorted(r["load"] for r in samples)
    free = [r["free_gb"] for r in rows if r.get("ev") == "s" and r.get("free_gb") is not None]
    busy_share = round(sum(1 for r in loads_all if r < 0.5 * cpus) / len(loads_all), 2) if loads_all else None
    return {"at": head.get("at"), "kind": head.get("kind"), "state": analysis.get("state"), "seconds": round(wall, 1), "cpus": cpus,
            "units": sum(int(v or 0) for v in (head.get("units") or {}).values()), "pages": (head.get("units") or {}).get("OCR"),
            "scan_s": analysis.get("seconds_scanning"), "paused_s": analysis.get("seconds_paused"),
            "load_mean": analysis.get("load_mean"), "load_max": analysis.get("load_max"), "stages": stages,
            "overlap_guess_s": round(min(idle, wall / 2)), "version": __version__, "commit": _commit(),
            "load_p50": loads_all[len(loads_all) // 2] if loads_all else None, "load_p90": loads_all[int(len(loads_all) * 0.9)] if loads_all else None,
            "time_below_half_cores": busy_share, "free_gb_min": min(free) if free else None, "plan_s": sum((head.get("plan") or {}).values()) if isinstance(head.get("plan"), dict) else None}


def machine() -> dict:
    """What the run ran on: cores, memory, system, Python, mains or battery. No name, no address."""
    import platform
    out = {"os": platform.system() + " " + platform.release(), "machine": platform.machine(), "python": platform.python_version(), "cpus": os.cpu_count()}
    try:
        from . import system as SY
        out["ram_gb"] = round(SY.memory_gb(), 1)
        out["battery"] = bool(SY.on_battery())
    except Exception:  # noqa: BLE001
        swallowed("tracker.machine")
    return out


def book_facts(root: Path) -> dict:
    """The book as it was at the end: pages, size of the PDFs, key figures of the equal-precision check, mean text confidence, the settings that shape the work."""
    root = Path(root)
    out: dict = {}
    try:
        pdfs = [f for f in (root / "pdf").glob("*.pdf")] if (root / "pdf").is_dir() else []
        out["pdf_files"], out["pdf_mb"] = len(pdfs), round(sum(f.stat().st_size for f in pdfs) / 2**20, 1)
    except OSError:
        pass
    try:
        b = json.loads((root / "cache" / "precision.json").read_text(encoding="utf-8")).get("book") or {}
        out["precision"] = {k: round(v, 3) for k, v in b.items() if isinstance(v, (int, float))}
    except (OSError, ValueError):
        pass
    try:
        out["ocr_conf"] = json.loads((root / "cache" / "ocr_conf.json").read_text(encoding="utf-8")).get("mean")
    except (OSError, ValueError):
        pass
    try:
        from .project import Project
        st = Project(root).settings()
        out["settings"] = {k: st.get(k) for k in ("variants", "ocr", "ocr_langs", "dpi", "workers", "paper_texture", "keep_paper_tone", "layout") if k in st}
        pr = Project(root)
        out["pages_in_book"] = len(pr.pages())
        out["captures"] = pr.db.execute("SELECT COUNT(*) FROM captures").fetchone()[0]
    except Exception:  # noqa: BLE001
        swallowed("tracker.facts")
    return out


def record(root: Path, rows: list[dict], analysis: dict, issues: dict | None = None) -> None:
    """Appends the row of a finished job. Never raises."""
    try:
        if not rows or not analysis:
            return
        row = summarise(rows, analysis)
        if issues:
            row["issues"] = issues
        row["machine"], row["book"] = machine(), book_facts(root)
        f = path_of(root)
        f.parent.mkdir(parents=True, exist_ok=True)
        with open(f, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
    except Exception:  # noqa: BLE001
        swallowed("tracker.record")


def history(root: Path) -> list[dict]:
    try:
        return [json.loads(x) for x in path_of(root).read_text(encoding="utf-8").splitlines() if x.strip()]
    except (OSError, ValueError):
        return []


def issue_counts(root: Path) -> dict:
    """Findings of the book now: {error, warn} counted from cache/issues.json; empty when there is none."""
    try:
        data = json.loads((Path(root) / "cache" / "issues.json").read_text(encoding="utf-8"))
        items = data if isinstance(data, list) else data.get("issues", [])
        out: dict = {}
        for x in items:
            sev = x.get("severity") or x.get("sev") or "info"
            out[sev] = out.get(sev, 0) + 1
        return out
    except (OSError, ValueError, AttributeError):
        return {}


def watch(root: Path, seconds: float, pages: int, issues: dict | None = None) -> list[dict]:
    """The development export tracker compares the run that has just ended with the last one of the same book and says what got worse: a clearly
    longer time per page (only against a run that did the same work, not one that took most from the cache) or clearly more findings.
    Notes are small records the message window words in the language of the user; nothing when there is nothing to compare."""
    notes: list[dict] = []
    try:
        old = history(root)
        prev = next((r for r in reversed(old) if r.get("state") == "done" and r.get("kind") == "export" and r.get("pages")), None)
        if not prev or not pages or not seconds:
            return notes
        cached = max([float(s_.get("cached_share") or 0) for s_ in prev.get("stages", []) if str(s_.get("stage", "")).startswith("Rendering")] or [0])
        was, now = float(prev["seconds"]) / prev["pages"], seconds / pages
        if cached < 0.3 and float(prev["seconds"]) >= 60 and now > 1.3 * was:
            notes.append({"kind": "slower", "now": round(now, 1), "was": round(was, 1)})
        old_warn, new_warn = int((prev.get("issues") or {}).get("warn") or 0), int((issues or {}).get("warn") or 0)
        if new_warn - old_warn >= 3 and new_warn > 1.25 * old_warn:
            notes.append({"kind": "findings", "now": new_warn, "was": old_warn})
    except Exception:  # noqa: BLE001
        swallowed("tracker.watch")
    return notes
