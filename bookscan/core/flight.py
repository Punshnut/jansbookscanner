"""FLIGHT RECORDER - temporary, for the first whole books. Remove together with every line marked FLIGHT.

While it is on, the web UI writes what happens to ~/Scans/_flight/: every request with its duration and errors, what was
clicked and what went wrong in the browser, a sample of the scan engine every few seconds, swallowed exceptions and the
pictures the engine refused. Everything stays on this computer. JBS_FLIGHT=0 switches it off.
It is read by the maintainers' own analysis scripts.
"""
from __future__ import annotations

import json
import logging
import logging.handlers
import os
import sys
import threading
import time
import traceback
from pathlib import Path

from . import config
from .log import log, swallowed
from .system import free_gb
from .utils import available_gb

LIMIT_MB = 500           # total size of the folder; beyond it only the text log goes on
_lock = threading.Lock()
_dir: Path | None = None
_used = 0


KEEP_DAYS = 14           # days of the daily logs and pictures that are kept


def _prune(folder: Path) -> None:
    """Remove what is older than KEEP_DAYS (the folder grew without end over weeks of scanning)."""
    old = time.time() - KEEP_DAYS * 86400
    for f in list(folder.glob("*.jsonl")) + list((folder / "frames").glob("*.jpg")):
        try:
            if f.stat().st_mtime < old:
                f.unlink()
        except OSError:
            pass


def start() -> None:
    """Open the folder, catch crashes of threads and copy the debug log into it. Does nothing if switched off."""
    global _dir, _used
    if os.environ.get("JBS_FLIGHT") == "0" or _dir is not None:
        return
    _dir = config.SCANS_ROOT.expanduser() / "_flight"
    (_dir / "frames").mkdir(parents=True, exist_ok=True)
    _prune(_dir)
    _used = sum(f.stat().st_size for f in _dir.rglob("*") if f.is_file())
    handler = logging.handlers.RotatingFileHandler(_dir / "debug.log", maxBytes=5_000_000, backupCount=2, encoding="utf-8")      # a long run must not fill the disk
    handler.setFormatter(logging.Formatter("%(asctime)s %(threadName)s %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.DEBUG)
    hook = threading.excepthook

    def crashed(args):
        note("thread_crash", thread=getattr(args.thread, "name", "?"),
             trace="".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))
        hook(args)

    threading.excepthook = crashed
    note("start", argv=sys.argv, python=sys.version.split()[0], platform=sys.platform, free_gb=round(free_gb(_dir), 1))


def stacks(reason: str) -> None:
    """Where every thread is right now (for a job that does not move), written to today's log."""
    try:
        names = {t.ident: t.name for t in threading.enumerate()}
        out = {names.get(i, str(i)): "".join(traceback.format_stack(fr)[-12:]) for i, fr in sys._current_frames().items()}
        note("stacks", reason=reason, threads=out)
        log.warning("stacks (%s): %s", reason, "\n".join(f"--- {k}\n{v}" for k, v in out.items()))
    except Exception:  # noqa: BLE001
        swallowed("flight.stacks")


def note(kind: str, **data) -> None:
    """Append one line to today's log. Never raises: the recorder must not disturb a scan."""
    if _dir is None:
        return
    try:
        line = json.dumps({"t": round(time.time(), 2), "kind": kind, **data}, ensure_ascii=False, default=str)
        with _lock, open(_dir / f"{time.strftime('%Y-%m-%d')}.jsonl", "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except Exception:  # noqa: BLE001
        swallowed("flight.note")


def frame(img, why: str) -> None:
    """Keep a reduced copy of a picture the engine did not take, so that the refusal can be judged afterwards."""
    global _used
    if _dir is None or img is None or _used > LIMIT_MB * 1_000_000:
        return
    try:
        import cv2
        h, w = img.shape[:2]
        ok, buf = cv2.imencode(".jpg", cv2.resize(img, (1280, int(h * 1280 / w))), [cv2.IMWRITE_JPEG_QUALITY, 75])
        if ok:
            name = f"{time.strftime('%m%d_%H%M%S')}_{int(time.time() * 1000) % 1000:03d}.jpg"
            (_dir / "frames" / name).write_bytes(buf.tobytes())
            _used += len(buf)
            note("frame", file=name, why=why)
    except Exception:  # noqa: BLE001
        swallowed("flight.frame")


def watch(engine_of, background) -> None:
    """Sample the running engine every 5 s (and the idle program every minute) on a daemon thread."""
    if _dir is None:
        return

    def loop():
        idle = 0
        while True:
            time.sleep(5)
            try:
                eng = engine_of()
                running = eng is not None and eng.running
                idle = 0 if running else idle + 1
                if not running and idle % 12 != 1:
                    continue
                s = eng.snapshot() if running else {}
                cam = eng.hub.cam if running else None
                note("sample", scanning=running, free_gb=round(free_gb(_dir), 1), ram_gb=available_gb(),
                     load=round(os.getloadavg()[0], 1) if hasattr(os, "getloadavg") else None,
                     fps=round(cam.fps, 1) if cam else None, background=background(),
                     **{k: s.get(k) for k in ("state", "status", "motion", "pages", "mode", "paused", "light")})
            except Exception:  # noqa: BLE001
                swallowed("flight.watch")

    threading.Thread(target=loop, name="flight", daemon=True).start()
