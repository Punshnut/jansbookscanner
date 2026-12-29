"""FLIGHT RECORDER - temporary, for the first whole books. Remove together with every line marked FLIGHT.

While it is on, the web UI writes what happens to ~/Scans/_flight/: every request with its duration and errors, what was
clicked and what went wrong in the browser, a sample of the scan engine every few seconds, swallowed exceptions and the
pictures the engine refused. An export writes its stages with their times, its result and one row per page (words, how sure,
where the print stands), so that two exports can be compared page by page; workers.log has what went wrong in the workers,
terminal.log what the terminal showed. Everything stays on this computer. JBS_FLIGHT=0 switches it off.
It is read by the maintainers' own analysis scripts.
"""
from __future__ import annotations

import json
import logging
import logging.handlers
import os
import re
import sys
import threading
import time
import traceback
from pathlib import Path

from . import config
from .log import log, swallowed
from .system import free_gb
from .utils import available_gb

HANDED = "JBS_FLIGHT_DIR"                              # tells the workers where to write
COLOUR = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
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
    os.environ[HANDED] = str(_dir)                       # the worker processes write into the same folder
    from .termlog import RING
    shown = logging.handlers.RotatingFileHandler(_dir / "terminal.log", maxBytes=3_000_000, backupCount=1, encoding="utf-8")
    shown.terminator = ""
    RING.sink = lambda text: None if "\r" in text else shown.emit(logging.LogRecord("jbs", logging.INFO, "", 0, "%s", (COLOUR.sub("", text),), None))
    note("start", code=_commit(), argv=sys.argv, python=sys.version.split()[0], platform=sys.platform, free_gb=round(free_gb(_dir), 1))


def _commit() -> str | None:
    """The state of the program (short commit), read without starting git; None for an installed copy."""
    try:
        git = Path(__file__).resolve().parents[2] / ".git"
        head = (git / "HEAD").read_text().strip()
        return ((git / head[5:]).read_text().strip() if head.startswith("ref: ") else head)[:9]
    except OSError:
        return None


def worker() -> None:
    """In a worker process of a recorded program: its swallowed exceptions go to workers.log, which was silent before."""
    global _dir
    folder = os.environ.get(HANDED)
    if not folder or _dir is not None or os.environ.get("JBS_FLIGHT") == "0" or not Path(folder).is_dir():
        return
    _dir = Path(folder)
    try:
        f = _dir / "workers.log"
        if f.exists() and f.stat().st_size > 5_000_000:
            f.replace(_dir / "workers.log.1")
        handler = logging.FileHandler(f, encoding="utf-8", delay=True)
        handler.setFormatter(logging.Formatter("%(asctime)s %(process)d %(message)s"))
        log.addHandler(handler)
        log.setLevel(logging.DEBUG)
    except OSError:
        pass


def pages(project, kept: list, hocrs: dict, labels: list) -> None:
    """One row per page of an export: key, printed number, words, mean confidence, and the box of the words in thousandths of the page.
    A page that lost print between two exports shows as fewer words or a narrower box."""
    if _dir is None:
        return
    try:
        rows = []
        for i, p in enumerate(kept):
            h = hocrs.get(p.key)
            words = [w for w in h.words if str(w[0]).strip()] if h else []
            row = [p.key, labels[i][0] if i < len(labels) else None, len(words)]
            if words:
                w, ht = max(1, h.page[2]), max(1, h.page[3])
                row += [round(sum(float(x[1]) for x in words) / len(words)),
                        [round(1000 * min(x[2] for x in words) / w), round(1000 * min(x[3] for x in words) / ht),
                         round(1000 * max(x[4] for x in words) / w), round(1000 * max(x[5] for x in words) / ht)]]
            rows.append(row)
        note("export_pages", project=project.name, pages=rows)
    except Exception:  # noqa: BLE001
        swallowed("flight.pages")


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
