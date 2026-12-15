"""Hooks: your own commands after an export. `jbs export <p> --then "<command>"` runs one command; every executable file in
~/Scans/hooks/ named after_export* runs as well. They get the facts in environment variables:
JBS_PROJECT (name), JBS_PROJECT_DIR, JBS_OUTPUTS (JSON: kind -> file), JBS_PDF (the best PDF, or empty).
The commands are yours and run with your rights; nothing runs unless you ask for it or put a file there."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from .config import SCANS_ROOT

BEST = ("color", "gray", "compact", "bw")


def folder() -> Path:
    return SCANS_ROOT.expanduser() / "hooks"


def env_for(project, outputs: dict) -> dict:
    out = {k: str(v) for k, v in outputs.items()}
    pdf = next((out[k] for k in BEST if k in out), "")
    return {**os.environ, "JBS_PROJECT": project.name, "JBS_PROJECT_DIR": str(project.root), "JBS_OUTPUTS": json.dumps(out), "JBS_PDF": pdf}


def run_after_export(project, outputs: dict, command: str | None = None, timeout: int = 600) -> list[str]:
    """Runs --then and the files of the hooks folder; returns one line per command (what ran, how it ended)."""
    env = env_for(project, outputs)
    jobs: list[tuple[str, list[str] | str, bool]] = []
    if command:
        jobs.append((command, command, True))
    d = folder()
    for f in sorted(d.glob("after_export*")) if d.is_dir() else []:
        if f.is_file() and os.access(f, os.X_OK):
            jobs.append((f.name, [str(f)], False))
    lines = []
    for label, cmd, shell in jobs:
        try:
            r = subprocess.run(cmd, shell=shell, env=env, cwd=str(project.root), capture_output=True, text=True, timeout=timeout)
            tail = (r.stdout.strip().splitlines() or [""])[-1][:120]
            lines.append(f"{label}: " + ("done" + (f" - {tail}" if tail else "") if r.returncode == 0 else f"failed ({r.returncode}): {(r.stderr.strip().splitlines() or [''])[-1][:120]}"))
        except subprocess.TimeoutExpired:
            lines.append(f"{label}: stopped after {timeout} s")
        except OSError as e:
            lines.append(f"{label}: could not start ({e})")
    return lines
