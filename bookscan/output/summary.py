"""One page about a book after its export (`<name>_summary.md`): what it is, how complete and how well read, what is still to do, which files there are.
It reads only what the export left in the project (issues, text confidence, precision figures, the files), so it can be made again at any time
(`jbs summary BOOK`) and never computes anything."""
from __future__ import annotations

import json
import time
from collections import Counter
from pathlib import Path
from ..core import finished as FIN
from ..core import persons as PE

TO_DO = ("page_missing", "page_gap", "number_gap", "text_lost_at_fold", "object_on_text", "cropped", "lines_tilted", "wavy_lines", "few_lines", "ocr_uncertain",
         "text_compressed", "gutter_tight", "glare", "double_capture")


def _load(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _size(n: int) -> str:
    return f"{n / 1e3:.0f} KB" if n < 1e6 else f"{n / 1e6:.1f} MB" if n < 1e9 else f"{n / 1e9:.2f} GB"


def markdown(project) -> str:
    root = Path(project.root)
    meta = project.metadata()
    title = meta.get("title") or project.name
    issues = _load(root / "cache" / "issues.json", [])
    conf = (_load(root / "cache" / "ocr_conf.json", {}) or {}).get("mean")
    prec = _load(root / "cache" / "precision.json", {}).get("book", {})
    pdf = FIN.folder(root)
    files = sorted((f for f in pdf.iterdir() if f.is_file() and not f.name.startswith(".") and not f.name.endswith(("_report.md", "_scan_report.md", "_summary.md"))), key=lambda f: f.name) if pdf.is_dir() else []
    n_pages = len(project.pages())
    count = Counter(i["code"] for i in issues if i.get("severity") != "info")
    todo = [(c, n) for c, n in count.most_common() if c in TO_DO]
    lines = [f"# {title}", ""]
    by = " · ".join(x for x in (PE.line(meta), meta.get("publisher"), meta.get("year"), f"ISBN {meta['isbn']}" if meta.get("isbn") else "") if x)
    if by:
        lines += [by, ""]
    lines += [f"Made {time.strftime('%Y-%m-%d %H:%M')} by jbs from {n_pages} pages.", "", "## State", ""]
    errors = sum(1 for i in issues if i.get("severity") == "error")
    warns = sum(1 for i in issues if i.get("severity") == "warn")
    lines.append(f"- Check: {errors} errors, {warns} warnings" + (" - nothing to do" if not errors and not warns else ""))
    if conf is not None:
        lines.append(f"- Text recognition: {100 * conf:.0f} % mean confidence")
    if prec:
        lines.append(f"- Evenness: {prec.get('issues_per_page', 0):.2f} findings a page, lines straight to {prec.get('rms', 0):.2f} px")
    missing = [i for i in issues if i["code"] == "page_missing"]
    lines.append("- Complete: " + ("yes" if not missing else "no, " + "; ".join(i["message"] for i in missing)))
    lines += ["", "## To do while the book is at hand", ""]
    if todo:
        for code, n in todo[:8]:
            pos = sorted(i["pos"] for i in issues if i["code"] == code)[:12]
            lines.append(f"- {n} x {code.replace('_', ' ')}: positions {', '.join(map(str, pos))}{' ...' if n > 12 else ''}")
    else:
        lines.append("- nothing")
    lines += ["", "## Files", ""]
    lines += [f"- `{f.name}` ({_size(f.stat().st_size)})" for f in files] or ["- none yet"]
    return "\n".join(lines) + "\n"


def write(project) -> Path:
    path = FIN.need(project.root) / f"{project.name}_summary.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(markdown(project), encoding="utf-8")
    return path
