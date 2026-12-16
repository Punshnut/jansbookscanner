"""Hooks: your own commands around a scan and after an export.

Every executable file in ~/Scans/hooks/ runs when its name starts with
  before_capture  before the pictures of a page are taken (e.g. switch a lamp); the scan waits at most 5 s for it
  after_capture   after a new capture is stored; it runs in the background and never slows down scanning
  after_export    after `jbs export`, together with the one command given by --then
They get the facts in environment variables: JBS_PROJECT (name) and JBS_PROJECT_DIR always; after_capture also
JBS_CAPTURE (number), JBS_PICTURE (raw picture) and JBS_PAGES (pages so far); after_export also JBS_OUTPUTS
(JSON: kind -> file) and JBS_PDF (the best PDF, or empty).
The commands are yours and run with your rights; nothing runs unless you ask for it or put a file there."""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from pathlib import Path

from .config import SCANS_ROOT

BEST = ("color", "gray", "compact", "bw")
BEFORE_WAIT = 5.0          # seconds the scan waits for a before_capture hook
AFTER_LIMIT = 600          # seconds after which a background hook is ended


def folder() -> Path:
    return SCANS_ROOT.expanduser() / "hooks"


def scripts(prefix: str) -> list[Path]:
    """The executable files of the hooks folder whose name starts with `prefix`."""
    d = folder()
    return [f for f in sorted(d.glob(f"{prefix}*")) if f.is_file() and os.access(f, os.X_OK)] if d.is_dir() else []


def _base_env(project) -> dict:
    return {**os.environ, "JBS_PROJECT": project.name, "JBS_PROJECT_DIR": str(project.root)}


def _reap(proc: subprocess.Popen) -> None:
    try:
        proc.wait(timeout=AFTER_LIMIT)
    except subprocess.TimeoutExpired:
        proc.kill()


def run_capture_hooks(prefix: str, project, extra: dict | None = None, wait: float = 0.0) -> list[str]:
    """Start the capture hooks of `prefix`; returns one line per hook that failed or could not start.

    With `wait` the caller blocks up to that many seconds in total for them; whatever still runs then, and every
    hook without `wait`, carries on in the background and is ended after AFTER_LIMIT seconds.
    """
    found = scripts(prefix)
    if not found:
        return []
    env = {**_base_env(project), **{k: str(v) for k, v in (extra or {}).items()}}
    lines, running = [], []
    for f in found:
        try:
            running.append((f.name, subprocess.Popen([str(f)], env=env, cwd=str(project.root), stdin=subprocess.DEVNULL,
                                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)))
        except OSError as e:
            lines.append(f"{f.name}: could not start ({e})")
    end = time.monotonic() + wait
    for name, proc in running:
        if wait:
            try:
                if proc.wait(timeout=max(0.0, end - time.monotonic())):
                    lines.append(f"{name}: failed ({proc.returncode})")
                continue
            except subprocess.TimeoutExpired:
                lines.append(f"{name}: still running after {wait:.0f} s, scanning goes on")
        threading.Thread(target=_reap, args=(proc,), daemon=True).start()
    return lines


def env_for(project, outputs: dict) -> dict:
    out = {k: str(v) for k, v in outputs.items()}
    pdf = next((out[k] for k in BEST if k in out), "")
    return {**_base_env(project), "JBS_OUTPUTS": json.dumps(out), "JBS_PDF": pdf}


def run_after_export(project, outputs: dict, command: str | None = None, timeout: int = 600) -> list[str]:
    """Runs --then and the files of the hooks folder; returns one line per command (what ran, how it ended).

    A failing or hanging hook is reported as a line and never fails the export.
    """
    env = env_for(project, outputs)
    jobs: list[tuple[str, list[str] | str, bool]] = []
    if command:
        jobs.append((command, command, True))
    jobs += [(f.name, [str(f)], False) for f in scripts("after_export")]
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
