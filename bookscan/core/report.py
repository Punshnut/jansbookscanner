"""Diagnostic package for a bug report (jbs report): version, system, tools, cameras, settings and the last engine events.
It never contains the book itself: no pictures, no text, no title, author or ISBN."""
from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import time
import zipfile
from pathlib import Path

from .. import __version__
from . import system
from .config import SCANS_ROOT
from .project import Project

PRIVATE_SETTINGS = {"title", "author", "isbn", "publisher", "year", "language"}


def _version(cmd: list[str]) -> str | None:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        return ((r.stdout or r.stderr).strip().splitlines() or [None])[0]
    except Exception:  # noqa: BLE001
        return None


def system_info() -> dict:
    return {"version": __version__, "python": sys.version.split()[0], "platform": platform.platform(), "machine": platform.machine(),
            "frozen": bool(system.bundle_dir()), "memory_gb": round(system.memory_gb(), 1), "free_gb": round(system.free_gb(SCANS_ROOT.expanduser()), 1),
            "tesseract": _version([system.tool("tesseract"), "--version"]), "ffmpeg": system.have("ffmpeg"),
            "cameras": system.list_cameras()}


def project_info(p: Project) -> dict:
    """Anonymised project facts for the report: counts, non-private settings, last engine events and damage state."""
    s = {k: v for k, v in p.settings().items() if k not in PRIVATE_SETTINGS}
    rows = p.db.execute("SELECT status, COUNT(*) n FROM captures GROUP BY status").fetchall()
    ev = []
    f = p.root / "events.jsonl"
    if f.is_file():
        ev = f.read_text(errors="replace").splitlines()[-80:]
    return {"captures": {r["status"]: r["n"] for r in rows}, "pages": len(p.pages()), "settings": s, "last_events": ev, "damaged": p.damaged()}


def build(project: Project | None = None, out_dir: Path | None = None) -> Path:
    """Writes jbs-report-<time>.zip with report.json and a short note on what is (not) inside; returns its path."""
    env = os.environ.get("JBS_REPORT_DIR")
    out_dir = Path(out_dir).expanduser() if out_dir else Path(env) if env else SCANS_ROOT.expanduser() / "reports"      # inside the Scans folder: nothing is written where the program was not given access
    out_dir.mkdir(parents=True, exist_ok=True)
    info = {"created": time.strftime("%Y-%m-%d %H:%M:%S"), "system": system_info()}
    if project is not None:
        info["project"] = project_info(project)
    log = SCANS_ROOT.expanduser() / "launcher.log"
    path = out_dir / f"jbs-report-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("report.json", json.dumps(info, indent=1, ensure_ascii=False))
        if log.is_file():
            z.writestr("launcher.log", "\n".join(log.read_text(errors="replace").splitlines()[-200:]))
        z.writestr("README.txt", "Diagnostic package of jansbookscanner.\nIt holds the version, the system, the tools, the camera names, the settings "
                   "and the last engine events of the project. It holds no pictures, no text and no title, author or ISBN of the book.\n"
                   "Attach it to a GitHub issue: https://github.com/Punshnut/jansbookscanner/issues\n")
    return path
