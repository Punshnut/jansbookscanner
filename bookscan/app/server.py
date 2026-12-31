"""Local web UI + JSON API (standard library only, 127.0.0.1 only).

Start:  jbs        -> http://127.0.0.1:8765
Everything the UI does goes through the API (see api.md); it can also be used with curl/scripts.
"""
from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import os
import re
import secrets
import shutil
import signal
import subprocess
import sqlite3
import sys
import tempfile
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

import cv2
import numpy as np

from ..science import analyse as SCI, formulas as FORMULAS
from ..science.blocks import Block, table_csv
from ..imaging import redact
from ..core.utils import stable_hash
from ..core import components as COMP, redo as REDO
from ..core import persons as PE
from ..core import quick as QUICK
from ..output import bibinfo as BIB
from .. import __version__
from ..capture import importer
from ..capture import quality as Q
from ..capture import fill as FILL
from ..output import acceptance as ACC
from ..output import labels as LAB
from ..core import codeversion as CV
from ..text import toc as T
from ..text import toc_edit as TE
from ..output.export import book_order
from ..output.cite import bibtex, citation
from ..core import archive as ARCH
from ..core import copies as COPIES
from ..core import goal as GOAL
from ..core import backup as BK
from ..core import diskplan as DP
from ..core import termlog as TL
from ..core import drive as DRIVE
from ..core import flight as FL
from ..core import journal
from ..core import governor as GV
from ..core import timeline as TLN
from ..core import refused as REF
from ..capture.camera import list_video_devices
from ..core import clean as CL
from ..core import flight as FR
from ..core import burn as BURN
from ..core import repair as REPAIR
from ..core import scans as BOOKSCANS
from ..core import storage as STORAGE
from .pocket import Shelf
from .remote import Remote
from ..core import trash as BIN
from ..core import estimate as ESTIMATE
from ..output.export import BLOCKS as EXPORT_BLOCKS
from ..core import coach as COACH
from ..core import shots as SHOTS
from ..core import fsck as FS
from ..core import places as PL
from ..core import prefs as PREFS
from ..core import preflight as PF
from ..core import profiles as PR
from ..core import report as RP
from ..core import sample as SM
from ..core import update as UP
from ..core.system import end_left_running, end_orphaned_workers, exit_cleanly_on_signals, free_gb
from ..imaging import pipeline
from ..output import chapters as CH
from ..output import covers as COVERS
from ..output import health as HL
from ..output import bibonline as BIBO
from ..output import notes as NT
from ..output import cleared as CLEARED, stale as STALE
from ..output import todos as TODO
from ..output import verify as V
from ..output.export import RUNNING, export, read_for_check as read_text_for_check
from ..output.library import cite_hits, hit_picture, one_per_book, search
from ..text import corrections as CO
from ..text import ocr as O
from ..text import reading as READING
from ..text import samespot as SAMESPOT
from ..text import second as SC
from ..core import progress as PG
from ..imaging.geometry import ANALYSIS_W, capture_spine_candidates, paper_mask
from .instances import register, stop_when_orphaned, unregister
from .background import Background
from .news import News, Watch
from ..core.term import paint
from .shutdown import Shutdown
from ..capture.overlay_draw import STYLES, Smooth, draw as draw_overlay
from ..core.config import DEFAULTS, META_KEYS, MOTTO, PEOPLE, SCANS_ROOT, VARIANTS, validate_setting
from ..core.system import have, tool
from ..capture.engine import DISK_STOP_GB, CameraHub, ScanEngine
from ..core.project import Project, slugify
from ..core import buildinfo as BUILD
from ..core.log import swallowed
from ..capture.shrink import preview_size, shrink
from ..core import finished as FIN
from ..core import workplace as WORK
from ..core import rawgone as RAW
from ..core import freeing as FREE

WEB = Path(__file__).resolve().parent.parent / "web"
_STAMP = [0.0, ""]


def web_stamp() -> str:
    """A short mark of the files of the web interface (names, sizes, times): a page that was loaded from older files than the server has now can tell."""
    if time.time() - _STAMP[0] > 3:
        h = hashlib.md5()
        for f in sorted(WEB.glob("*")):
            if f.suffix in (".js", ".css", ".html"):
                st = f.stat()
                h.update(f"{f.name}{st.st_size}{st.st_mtime_ns}".encode())
        _STAMP[:] = [time.time(), h.hexdigest()[:10]]
    return _STAMP[1]
FONTS = Path(__file__).resolve().parent.parent / "fonts"
PORT = 8765
PAPER_LOCK = threading.Lock()
HUB = CameraHub()
ENGINE: ScanEngine | None = None
ENGINE_LOCK = threading.Lock()
REMOTE = Remote(lambda: ENGINE, PORT, Shelf())               # the jbs Companion on the phone (beta): off until it is switched on


# ---------------------------------------------------------------- jobs (process / check / export)

def _copy_place(to) -> str:
    """The folder for a copy of the finished files, said at once when it is wrong; a drive that was found gets its folder "Scans" now."""
    if not str(to or "").strip():
        raise ValueError("Say where to copy the finished files")
    f = Path(str(to)).expanduser()
    if not f.is_dir() and str(f) in {x["path"] for x in PL.found()}:
        f = PL.adopt(str(f))
    if not f.is_absolute() or not f.is_dir():
        raise ValueError("This folder does not exist")
    return str(f)


def copy_exports(files: dict, folder: Path, name: str, root: Path) -> Path:
    """Finished files into <folder>/<name>."""
    return COPIES.put([Path(v) for v in files.values() if Path(str(v)).is_file()], folder, name, root, lambda i, n: PG.report("Copying", i, n))


TOC_SEEN: dict[str, tuple] = {}       # project folder -> (what the answer depends on, the list)


HOCR_PARSED: dict[str, tuple] = {}     # file -> (modified, size, parsed): a list is looked at far more often than a page is read again


def _parsed_hocr(f: Path):
    """The parsed text of a page for reading only; read again when the file changed."""
    try:
        st = f.stat()
    except OSError:
        return None
    seen = HOCR_PARSED.get(str(f))
    if seen and seen[:2] == (st.st_mtime_ns, st.st_size):
        return seen[2]
    h = O.parse_hocr(f)
    if len(HOCR_PARSED) > 3000:
        HOCR_PARSED.clear()
    HOCR_PARSED[str(f)] = (st.st_mtime_ns, st.st_size, h)
    return h


TOC_CODE = CV.version(Path(T.__file__), ["refresh"])      # another reading of contents lists: worked out again


def current_toc(p: Project, cached: dict) -> dict:
    """The stored contents list with today's page order (cached: reading the text of a whole book takes a moment)."""
    pages = p.pages()
    sign = (json.dumps(cached, sort_keys=True), tuple((pg.key, pg.label) for pg in pages))
    seen = TOC_SEEN.get(str(p.root))
    if seen and seen[0] == sign:
        return dict(seen[1])
    ordered, _ = book_order(pages)
    kept, key = p.root / "cache" / "toc_now.json", None          # the same after a restart: worked out again only when a text, a number or the order changed
    try:
        state = []
        for pg in ordered:
            f = p.root / "cache" / "ocr" / f"{pg.key}.hocr"
            st = f.stat() if f.exists() else None
            state.append((pg.key, pg.label, st and st.st_mtime_ns, st and st.st_size))
        key = hashlib.sha1(json.dumps([TOC_CODE, sign[0], [pg.key for pg in pages], state]).encode()).hexdigest()
        old = json.loads(kept.read_text(encoding="utf-8"))
        if old["key"] == key:
            TOC_SEEN[str(p.root)] = (sign, old["found"])
            return dict(old["found"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    hocrs = []
    for pg in ordered:
        if (pg.overrides or {}).get("mode") in ("cover", "spine"):      # a back cover often lists the chapters as well
            hocrs.append(None)
            continue
        f = p.root / "cache" / "ocr" / f"{pg.key}.hocr"
        try:
            hocrs.append(_parsed_hocr(f))
        except Exception:  # noqa: BLE001
            hocrs.append(None)
    found = T.refresh(cached, hocrs, [pg.label for pg in ordered])
    place = {pg.id: i for i, pg in enumerate(pages)}          # the web UI counts positions in the order of the pages list
    for e in found["entries"]:
        if e.get("target") is not None and 0 <= e["target"] < len(ordered):
            e["target"] = place[ordered[e["target"]].id]
    TOC_SEEN[str(p.root)] = (sign, found)
    if key:
        try:
            part = kept.with_suffix(".tmp")
            part.write_text(json.dumps({"key": key, "found": found}), encoding="utf-8")
            os.replace(part, kept)
        except (OSError, TypeError):
            pass
    return dict(found)


PREVIEW_REST_S = 0.45                 # seconds between two pictures of the preview while nothing moves
PREVIEW_STILL = 0.6                   # mean grey difference to the picture sent last below which nothing moved (the noise of the camera stays under it)
VIEWERS: dict[str, float] = {}        # preview streams on screen -> last sign of life
VIEWER_GONE_S = 8.0


CLOSE = Shutdown()


def shutdown_steps() -> list[tuple]:
    """What has to end before the server may: [(name, start, still busy)]."""
    def stop_scan():
        eng = ENGINE
        if eng and eng.running:
            eng.on_finished = None                      # no new check or backup while closing
            eng.stop()

    def cancel_jobs():
        for job in list(JOBS.items.values()):
            if job["state"] in ("queued", "running"):
                job["cancel"] = True
                job["closing"] = True                       # stopped because jbs closes: remembered for the next start

    def jobs_busy():
        return any(j["state"] == "running" for j in list(JOBS.items.values()))

    return [("scan", stop_scan, lambda: bool(ENGINE and ENGINE.running)), ("jobs", cancel_jobs, jobs_busy),
            ("background", BG.stop, lambda: BG.busy), ("camera", HUB.close, lambda: HUB.active)]


FINISHED_SHOWN = 180        # seconds a finished job stays in the list the browser gets: a tab that slept or a browser that held back events still learns of it


class Jobs:
    """Minimal in-memory job queue for long-running work (process, check, export, import).

    Each job has its own thread, while run_lock lets only one compute-heavy job (or background batch) run at a
    time. The job dicts are streamed to the browser as they change.
    """
    def __init__(self):
        self.items: dict[str, dict] = {}
        self.lock = threading.Lock()
        self.run_lock = threading.Lock()          # only one compute-heavy job at a time
        self.counter = 0
        self.rest_until = 0.0                     # between two tasks the queue takes a breath: the machine cools down, the full bar is seen
        self.look = "cozy"                        # the style of the page opened last: the clean one waits less
        self.by_itself: set[tuple[str, str]] = set()      # automatic work that was left when jbs closed

    def take_up(self):
        """After the start: the automatic work of last time goes back into the line, once per book, and waits like after a scan."""
        GV.rest_from_now()
        for project, kind in sorted(self.by_itself):
            if kind == "check" and PL.find(project):
                self.create(project, kind, {"auto": True})
        self.by_itself.clear()

    # ---------- the remembered queue: what was not finished when jbs ended is offered again at the next start ----------
    KEEP_S = 7 * 86400                             # finished jobs stay in the history for a week
    NO_RESUME = ("move", "restore", "verify")                          # moving a book is never started again by itself

    @staticmethod
    def _queue_file() -> Path:
        return SCANS_ROOT / "queue.json"

    def _persist(self):
        """Writes the jobs that are waiting or running (and those that were stopped only because jbs closed) to disk."""
        keep = [{"project": j["project"], "kind": j["kind"], "params": j["params"], "ts": j["started"]} for j in sorted(self.items.values(), key=lambda x: (x.get("order", 0), x["started"]))
                if j["kind"] not in self.NO_RESUME and (j["state"] in ("queued", "running") or (j["state"] == "cancelled" and j.get("closing")) or j["state"] == "interrupted")]
        try:
            f = self._queue_file()
            if keep:
                tmp = f.with_suffix(".tmp")
                tmp.write_text(json.dumps(keep, ensure_ascii=False), encoding="utf-8")
                os.replace(tmp, f)
            else:
                f.unlink(missing_ok=True)
        except OSError:
            pass                                   # remembering is a convenience: it never stops the work

    def load(self):
        """At start: the remembered jobs come back as "interrupted" - nothing runs until the user says so."""
        try:
            rows = json.loads(self._queue_file().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        with self.lock:
            for r in rows:
                if isinstance(r, dict) and (r.get("params") or {}).get("auto") and r.get("project"):      # nobody asked for it, so nobody is asked: it comes again in a quiet moment
                    self.by_itself.add((str(r["project"]), str(r.get("kind"))))
                    continue
                if not isinstance(r, dict) or r.get("kind") not in ("process", "check", "export", "import", "repair") or not r.get("project"):
                    continue
                self.counter += 1
                jid = f"j{self.counter:04d}"
                self.items[jid] = {"id": jid, "project": str(r["project"]), "kind": r["kind"], "params": r.get("params") or {}, "state": "interrupted", "stage": "interrupted",
                                   "done": 0, "total": 0, "started": float(r.get("ts") or time.time()), "ended": None, "result": None, "error": None, "order": float(self.counter)}      # the file lists the line in order

    def resume(self, ids=None) -> list[dict]:
        """Starts the interrupted jobs again, in the order they were first given (all of them, or the ones with these ids)."""
        with self.lock:
            old = sorted((j for j in self.items.values() if j["state"] == "interrupted" and (not ids or j["id"] in ids)), key=lambda j: (j.get("order", 0), j["started"]))
            for j in old:
                self.items.pop(j["id"], None)
        return [self.create(j["project"], j["kind"], j["params"]) for j in old]

    def move(self, jid: str, to: str) -> list[dict]:
        """Changes the place of a waiting job in the line: "first", "up" or "down". Only jobs that have not begun can move."""
        with self.lock:
            line = sorted((j for j in self.items.values() if j["state"] == "queued"), key=lambda j: (j.get("order", 0), j["id"]))
            ids = [j["id"] for j in line]
            if jid not in ids:
                raise ValueError("Only a job that is waiting can move")
            i = ids.index(jid)
            j = {"first": 0, "up": max(0, i - 1), "down": min(len(ids) - 1, i + 1)}.get(to)
            if j is None:
                raise ValueError("to: first, up or down")
            if to != "down" and (self.items[jid].get("params") or {}).get("auto"):      # brought forward by hand: it does not wait for a quiet moment any more
                self.items[jid]["params"] = {**self.items[jid]["params"], "auto": False}
            ids.insert(j, ids.pop(i))
            for n, x in enumerate(ids):
                self.items[x]["order"] = float(n)
            moved = [self.items[x] for x in ids]
        self._persist()                                # the new order survives a restart
        return moved

    def defer(self, jid: str) -> dict:
        """A running or waiting job steps back: it is stopped (what it finished stays in the caches) and comes again as a new job right behind the next one in the line,
        so that something else can have the machine first and this one goes on from where it stopped."""
        job = self.items.get(jid)
        if not job or job["state"] not in ("queued", "running"):
            raise ValueError("Only a job that is waiting or running can step back")
        with self.lock:
            others = sorted((x.get("order", 0) for x in self.items.values() if x["state"] == "queued" and x["id"] != jid))
            job["cancel"] = True
            if job["state"] == "queued":
                job.update(state="cancelled", ended=time.time())
        new = self.create(job["project"], job["kind"], dict(job["params"] or {}))
        if others and not new.get("already"):
            with self.lock:
                new["order"] = others[0] + 0.5                          # behind the next one, before the rest
        self._persist()
        return new

    def dismiss(self, ids=None):
        with self.lock:
            for j in [j for j in self.items.values() if j["state"] == "interrupted" and (not ids or j["id"] in ids)]:
                self.items.pop(j["id"], None)
        self._persist()

    def create(self, project: str, kind: str, params: dict) -> dict:
        if CLOSE.closing:
            raise ValueError("jbs is closing")
        params = {k: v for k, v in (params or {}).items() if v is not None}          # what was not said is not there: a null must never be taken for "no"
        with self.lock:
            for other in self.items.values():       # a second click must not start the same work twice
                if other["project"] == project and other["kind"] == kind and other["state"] in ("queued", "running") and not other.get("cancel"):
                    if (other.get("params") or {}).get("auto") and not (params or {}).get("auto"):
                        other["params"] = {**other["params"], "auto": False}             # asked for by hand now: no waiting for a quiet moment
                    return {**other, "already": True}
            if kind == "export" and not params.get("pages") and not params.get("trial"):      # the check that still waits for this book comes first, as part of the export: one task instead of two
                for j in [j for j in self.items.values() if j["project"] == project and j["kind"] == "check" and j["state"] == "queued" and (j.get("params") or {}).get("auto")]:
                    j["cancel"] = True
                    self.items.pop(j["id"], None)
                    params = {**params, "check": True}
            for j in [j for j in self.items.values() if j["project"] == project and j["state"] == "interrupted" and self._covers(kind, params, j)]:
                self.items.pop(j["id"], None)              # left from last time, and part of what is asked for now: not offered a second time
            for j in [j for j in self.items.values() if j["ended"] and time.time() - j["ended"] > self.KEEP_S]:      # a program that runs for weeks
                self.items.pop(j["id"], None)
            self.counter += 1
            jid = f"j{self.counter:04d}"
            job = {"id": jid, "project": project, "kind": kind, "params": params, "state": "queued", "stage": "queued",
                   "done": 0, "total": 0, "started": time.time(), "ended": None, "result": None, "error": None, "order": float(self.counter), "home": str(PL.find(project) or "")}
            self.items[jid] = job
        self._persist()
        threading.Thread(target=self._estimate, args=(job,), daemon=True).start()
        threading.Thread(target=self._run, args=(job,), daemon=True).start()
        return job

    @staticmethod
    def _covers(kind: str, params: dict, old: dict) -> bool:
        """Whether a new job does everything an unfinished one of the same book was to do: an export straightens, reads and checks on its way, a check straightens."""
        if params.get("auto") or params.get("pages") or params.get("trial"):
            return False
        if kind == old["kind"]:
            was = old.get("params") or {}
            wider = not params.get("only") or (was.get("only") and set(was["only"]) <= set(params["only"]))
            return bool(wider) and all(params.get(k) == v for k, v in was.items() if k not in ("only", "auto", "check") and v)
        return old["kind"] in {"export": ("process", "check"), "check": ("process",)}.get(kind, ()) and not (old.get("params") or {}).get("force")

    REST_S = {"clean": 5, "cozy": 10}              # seconds between a finished task and the next one of the line
    REST_AFTER_S = 20                              # (a task shorter than this needs no breath after it)
    AUTO_QUIET_S = 300                             # seconds without a scan before an automatic job starts: a short break is not the end of the scan

    GOES_ON = ("export", "process", "check", "copy")   # work that can simply be run again: what it had finished it finds again

    def _away(self, job: dict, back: list) -> bool:
        """Whether the drive of the book of this job is not there. The job waits for it in the line while others go on, and starts once the drive has stayed for some seconds."""
        home = job.get("home")
        if not home or job["kind"] not in self.GOES_ON:
            return False
        if not back:
            mount = PL.mount_point(Path(home))
            if not job.get("away") and (mount is None or mount.is_dir()):
                return False
            back.append(DRIVE.Return(home))
        if not back[0].steady():
            if not job.get("away"):
                TL.say("warn", job["kind"], job["project"], f"waits for the drive {DRIVE.name(home)}")
            job.update(away=True, waits_for="drive", drive=DRIVE.name(home))
            return True
        back.pop().stop()
        TL.say("info", job["kind"], job["project"], f"the drive {DRIVE.name(home)} is back")
        job.update(away=False, waits_for=None)
        return False

    @classmethod
    def _ready(cls, job: dict) -> bool:
        if job.get("away"):
            return False
        return not (job.get("params") or {}).get("auto") or (GV.quiet_for() >= cls.AUTO_QUIET_S and (not BG.user_paused or job.get("kind") == "backup"))      # (a backup computes nothing)

    @classmethod
    def _say_when(cls, job: dict):
        """What an automatic job waits for, so that the queue can say it: the end of the scan, the switch, or a quiet moment (with the time of day it is over)."""
        why = "scan" if GV.scanning() else "switch" if BG.user_paused and job["kind"] != "backup" else "quiet"
        job.update(waits_for=why, starts_at=round(time.time() + cls.AUTO_QUIET_S - GV.quiet_for()) if why == "quiet" else None)

    @staticmethod
    def _gives_way(job: dict) -> bool:
        """Work nobody asked for never runs next to a scan, and never against the switch "Compute in the background": it ends at the next small step, keeps what it
        finished and goes back into the line. Once seen it stays so, a scan that is over again after a moment changes nothing."""
        copying = job["kind"] == "backup"            # it steps aside for every task somebody asked for as well: what it has copied stays copied
        if not job.get("yields") and (job.get("params") or {}).get("auto") and (GV.scanning() or (JOBS.asked_for() if copying else BG.user_paused)):
            job["yields"] = True
        return bool(job.get("yields"))

    @staticmethod
    def _worked(job: dict) -> float:
        """Seconds a task has really been at work: without its place in the line, and over all its turns when it gave way to a scan."""
        return float(job.get("worked") or 0) + (time.time() - job["turn_at"] if job.get("turn_at") else 0.0)

    def asked_for(self) -> bool:
        return any(j["state"] == "queued" and not j.get("cancel") and not (j.get("params") or {}).get("auto") for j in list(self.items.values()))

    @staticmethod
    def _estimate(job: dict):
        """The queue adds up the times: every waiting job gets an estimate of its own (est_s) while it waits."""
        try:
            job["est_s"] = job_estimate(job["project"], job["kind"], job["params"] or {})
        except Exception:  # noqa: BLE001
            job["est_s"] = None

    def _run(self, job: dict):
        """The thread of one job: runs it, and again when it had given way to a scan."""
        while self._turn(job):
            pass

    def _turn(self, job: dict) -> bool:
        """Waits for the turn of the job and executes it. True: it gave way to a scan and has to run again.

        Opens a private Project handle, routes progress reports into the job dict and always ends in "done" or "error",
        so the UI never waits on a dead job.
        """
        back: list = []
        while not job.get("cancel"):                  # first come, first served: the oldest waiting job takes the turn
            if self._away(job, back):
                time.sleep(1)
                continue
            with self.lock:
                first = min((j for j in self.items.values() if j["state"] == "queued" and self._ready(j)), key=lambda j: (j["kind"] == "backup" and bool((j.get("params") or {}).get("auto")), j.get("order", 0), j["id"]), default=job)["id"]
            if not self._ready(job):                  # an automatic check waits until the camera has been still for a while (a pause and a go on must not start a check each time)
                self._say_when(job)
                time.sleep(2)
                continue
            if first == job["id"] and time.time() >= self.rest_until:
                break
            time.sleep(0.3)
        with self.run_lock:
            if job.get("cancel"):
                job.update(state="cancelled", ended=time.time())
                self._persist()
                return False
            if not self._ready(job) or time.time() < self.rest_until:      # a scan began while it stood at the door, or the one before it has just finished
                return True
            job["state"], job["stage"] = "running", "Sorting the shots" if job["kind"] in ("check", "export") else "starting …"
            job.update(waits_for=None, starts_at=None, turn_at=time.time())
            TL.say("job", job["kind"], job["project"], "started")
            FL.note("job", what="start", id=job["id"], job=job["kind"], project=job["project"], params=job.get("params"), free_gb=round(free_gb(SCANS_ROOT), 1))      # FLIGHT
            seen_stage = [None]

            def watch():                              # a job that stops reporting for two minutes: say where it is (the log has the stacks)
                warned = False
                while job["state"] == "running":
                    time.sleep(10)
                    still_sorting()
                    quiet = time.time() - job.get("beat", time.time())
                    if quiet > 120 and not warned and not job.get("paused"):
                        warned = True
                        FL.stacks(f"{job['kind']} {job['project']}: no progress for {quiet:.0f} s at '{job.get('stage')}'")
                        TL.say("warn", job["kind"], job["project"], f"no progress for {quiet / 60:.0f} min at '{job.get('stage')}' (stacks in the flight log)")
                    elif quiet < 60:
                        warned = False

            def cb(stage, done, total):
                job["beat"] = time.time()
                if tline:
                    tline[0].report(stage, done, total)
                if job.get("cancel") or self._gives_way(job) or lost():
                    raise PG.Cancelled()
                if stage != seen_stage[0]:
                    seen_stage[0] = stage
                    FL.note("job", what="stage", id=job["id"], stage=stage, total=total, s=round(self._worked(job), 1), free_gb=round(free_gb(SCANS_ROOT), 1))      # FLIGHT
                    TL.say("info", "", f"  {stage}", f"{total}" if total else "")
                if job["kind"] in ("move", "restore") or stage == "Copying":             # one bar, in megabytes
                    job.update(stage=stage, done=done, total=total)
                if not plan_box:
                    return
                job.update(stage=stage, done=done, total=total)
                if not PG.phase_of(stage):
                    return
                track = plan_box[0]
                if not job.get("phase") and sorting[0] and time.time() - began > 3:
                    PG.meter.note(PG.SORTING, caps_box[0], time.time() - began)
                if stage in ("Dewarping pages", "Rendering pages (3 variants)") and book_pages:      # these count only what is still to do: the rest of the book is there already
                    job["ready"] = max(0, book_pages[0] - total)
                else:
                    job["ready"] = 0
                pct, left = track.see(stage, done, total)
                number = track.number(stage)
                job.update(phase=PG.phase_of(track.order[number - 1]), nth=number, phases=PG.PHASES_TOTAL, weights=weights, stages=order)
                now = time.time()
                left = PG.smooth_left(job.get("_left"), now, left)
                job["_left"] = (left, now)
                job.update(overall=pct, left_s=round(left), step=track.step(stage, total), unit_s=round(PG.meter.rate(stage, past), 3), at=now)

            past, weights, order, plan_box, tline, book_pages, caps_box, sorting = PG.history(), [], [], [], [], [], [0], [0.0]
            began = time.time()
            self.rest_until = 0.0
            held = []

            def lost() -> bool:                       # the drive went away since the job began, even if it is back: what was skipped meanwhile nobody knows
                return bool(held) and held[0].lost()

            def still_sorting():                      # before the first stage: the clock runs down by itself
                if plan_box and not job.get("phase"):
                    job["left_s"] = round(max(0.0, sorting[0] - (time.time() - began)) + plan_box[0].planned())
            PG.meter.reset()
            job["beat"] = time.time()
            threading.Thread(target=watch, daemon=True, name="job-watch").start()
            PG.callback, PG.stopped, PG.paused = cb, lambda: bool(job.get("cancel")) or self._gives_way(job) or lost(), lambda: bool(job.get("paused"))
            try:
                if job["kind"] == "move":                # the database must be closed while its folder moves
                    job["result"] = move_book(job["project"], job["params"].get("to"), job["params"].get("finished"), job["params"].get("work"))
                    job["state"] = "done"
                    return False
                if job["kind"] in ("restore", "verify"):      # they work on the backup, the book may not even be here
                    home = Path(job["params"]["home"])
                    job["result"] = BK.verify(home) if job["kind"] == "verify" else {"folder": str(BK.restore(home, job["params"]["state"], bool(job["params"].get("back"))))}
                    job["state"] = "done"
                    return False
                if job["kind"] == "export":              # the choice "work files of all books" takes hold here, before anything works in them
                    try:
                        WORK.ready(PL.find(job["project"]))
                    except (ValueError, OSError) as e:   # they only stay where they are: no reason not to export
                        TL.say("warn", "", f"Work files stay with the book: {e}")
                if job["kind"] in self.GOES_ON and job.get("home"):
                    held.append(DRIVE.Hold(job["home"]))
                p = Project.open(job["project"])
                root = p.root
                if job["kind"] not in ("backup", "copy"):
                    RAW.need(root)                      # (a job left over from before they were deleted)
                try:
                    kind, prm = job["kind"], job["params"]
                    n, caps = len(p.pages()), p.capture_count()         # how much each stage will have to do, at most
                    book_pages.append(n)
                    if kind in ("export", "process", "check"):
                        units = ESTIMATE.units_for(p, kind, prm)             # what this job will really have to do
                        whole = kind == "export" and prm.get("pages") is None and not prm.get("trial")
                        track = PG.Track(units, past, read_first=reads_first(p, prm) if whole else False, same_drawing=ESTIMATE.same_drawing(p, prm))
                        weights.extend(round(track.share[name], 2) for name in PG.PHASES)
                        order.extend(PG.phase_of(name) for name in track.order)
                        caps_box[0] = caps
                        sorting[0] = shots_to_sort(p, caps, past) if kind == "check" or whole else 0.0
                        tline.append(TLN.Timeline(root, job, {"pages": n, "units": units, "plan": track.cost, "fp": ESTIMATE.fingerprint(), "order": order, "sorting": sorting[0],
                                                             "cpus": os.cpu_count(), "pace": PG.pace(past)}))             # the record of this job replaces that of the last
                        plan_box.append(track)
                        still_sorting()
                    if prm.get("redo"):
                        r = prm["redo"]
                        REDO.forget(p, REDO.positions(p, str(r.get("pages") or ""), int(r.get("chapter") or 0)), str(r.get("from") or "render"))
                    if kind == "process":
                        res = pipeline.run(p, only_new=not prm.get("force"), progress=False)
                        job["result"] = {"pages": len(res.renders), "canvas": res.layout.get("canvas")}
                    elif kind == "check":
                        job["result"] = check_book(p, bool(prm.get("force")))
                        files_too = bool(prm.get("auto")) and TODO.files_due(p)
                    elif kind == "repair":                    # what is sure is repaired (the same as `jbs repair BOOK --apply sure`); the rest waits for a question
                        from ..core import repair as RP
                        r = RP.apply(p, "sure")
                        job["result"] = {"applied": len(r["applied"]), "failed": len(r["failed"]), "stale": [x["kind"] for x in r["stale"]]}
                    elif kind == "export":
                        if prm.get("force"):
                            for sub in ("cache/geometry", "cache/render"):
                                shutil.rmtree(p.root / sub, ignore_errors=True)
                                (p.root / sub).mkdir(parents=True, exist_ok=True)
                        if prm.get("redo_ocr"):
                            shutil.rmtree(p.root / "cache" / "ocr", ignore_errors=True)
                        rng = prm.get("pages")
                        if prm.get("check") and rng is None and not prm.get("trial"):      # what it straightens and reads is kept, so the export goes on from there
                            check_book(p, export_follows=True)
                        if rng is None and prm.get("trial"):
                            from ..core import trial
                            a_, b_ = trial.trial_range(p)
                            rng = f"{a_}-{b_}"
                        if rng is not None:
                            a, _, b = str(rng).partition("-")
                            rng = (int(a), int(b or a))
                        EXPORT_BLOCKS.update(built=0, reused=0)
                        out = export(p, variants=prm.get("variants") or p.setting("variants") or VARIANTS, ocr=reads_text(p, prm), page_range=rng, vitrine=bool(prm.get("vitrine")), only=prm.get("only") or None)
                        job["result"] = {k: str(v) for k, v in out.items()}
                        job["result"]["blocks_built"], job["result"]["blocks_reused"] = EXPORT_BLOCKS["built"], EXPORT_BLOCKS["reused"]
                        job["result"]["redact_check"] = getattr(p, "redact_check", None)
                        try:                           # the facts for the message at the end: what was made, how big, how long
                            from ..output import selfcheck
                            from ..core import tracker as TRACKER
                            left = len([x for x in str(out.get("left_out") or "").split(",") if x.strip()])
                            npages = (rng[1] - rng[0] + 1) if rng else len(p.pages())
                            seen = selfcheck.check(out, None if rng else int(out.get("page_count") or npages - left), reads_text(p, prm))
                            selfcheck.save(p.root, seen)
                            selfcheck.add_to_report(out, seen)
                            job["result"]["checked"], job["result"]["problems"] = seen["checked"], seen["problems"][:20]
                            sizes = [Path(v).stat().st_size for v in out.values() if isinstance(v, (str, Path)) and Path(v).is_file()]
                            job["result"]["summary"] = {"files": len(sizes), "mb": round(sum(sizes) / 1e6), "seconds": round(self._worked(job)),
                                                        "pages": npages - left, "checked": seen["checked"], "problems": len(seen["problems"]),
                                                        "watch": (TRACKER.watch(p.root, self._worked(job), npages - left, TRACKER.issue_counts(p.root)) if not rng else [])}
                        except Exception:  # noqa: BLE001
                            swallowed("server._run.summary")
                        target = str(p.setting("export_dir") or "").strip()
                        job.update(stage="Copying and tidying", beat=time.time())
                        places = [x for x in dict.fromkeys((str(prm.get("copy_to") or "").strip(), target)) if x]      # this once, and always (setting)
                        for place in places:
                            try:
                                job["result"]["copied_to"] = str(copy_exports(out, Path(place).expanduser(), p.name, p.root))
                            except OSError as e:           # the export itself is fine and stays in the project
                                job["result"]["copy_failed"] = f"{place}: {e}"
                        COPIES.tidy(p.root, p.name)
                        if p.setting("auto_clean"):                       # temporary files go; PDF blocks only when the disk is getting full
                            try:
                                job["result"]["cleaned_mb"] = str(CL.auto_after_export(p.root))
                            except Exception:  # noqa: BLE001
                                swallowed("server._run")
                    elif kind == "import":
                        pl = importer.plan(p, prm["paths"], prm.get("layout") or "auto", prm.get("order") or "name")
                        res = importer.run(p, pl["items"], prm.get("layout") or "auto", prm.get("skip_same", True) is not False,
                                           after=prm.get("after"), progress=cb, kind=prm.get("capture_kind") or "page",
                                           first_cover=bool(prm.get("first_cover")))
                        shutil.rmtree(p.root / "cache" / "import_tmp", ignore_errors=True)
                        if p.setting("bulk_documents") and res["captures"]:          # separator sheets in the files end a document; each document is named
                            from ..capture import bulk
                            res["documents"] = bulk.after_import(p, res["captures"], progress=cb)
                        job["result"] = {"imported": res["imported"], "documents": res.get("documents"), "same_page": len(res["same_page"]), "failed": len(res["failed"]),
                                         "left_out": res["same_page"], "errors": res["failed"]}
                    elif kind == "copy":                      # the finished files as they are, once more somewhere else
                        files = COPIES.finished(FIN.need(p.root), p.name)
                        if not files:
                            raise ValueError("There are no finished files yet")
                        job["result"] = {"copied_to": str(COPIES.put(files, Path(prm["to"]), p.name, p.root, lambda i, n: PG.report("Copying", i, n))), "files": len(files)}
                    elif kind == "backup":
                        try:
                            job["result"] = BK.run(p, by_hand=not prm.get("auto"))
                        except BK.Away:
                            if not prm.get("auto"):
                                raise
                            job["result"] = {"away": True}           # pulled out before its turn: it goes on when the drive is back
                        except (ValueError, OSError) as e:
                            BK.failed(root, str(e))
                            raise
                    else:
                        raise ValueError("Unknown task")
                finally:
                    p.db.close()
                    PG.keep(root, ESTIMATE.fingerprint())                    # also of a cancelled run: what was measured is measured
                job["state"] = "done"
                if kind == "check" and files_too:
                    self.create(job["project"], "export", {"auto": True})         # like the check: in a quiet moment, and it gives way to a scan
            except PG.Cancelled:
                job["state"] = "cancelled"
            except Exception as e:  # noqa: BLE001
                job["state"], job["error"] = "error", f"{e}"
                if not lost():                         # (else no fault of the job: it goes on when the drive is back)
                    traceback.print_exc()
                    journal.error(f"{job['kind']} {job['project']}", e)
                FL.note("job", what="trace", id=job["id"], trace=traceback.format_exc())                            # FLIGHT
            finally:
                PG.callback, PG.stopped, PG.paused = PG_IDLE                    # the stop of this job is for this job alone: left standing it ended the work in the background for good
                if tline:
                    tline[0].stop(job["state"])
                took = self._worked(job)
                job.update(worked=round(took, 1), turn_at=None)
                again = job["state"] == "cancelled" and bool(job.pop("yields", False)) and not job.get("cancel") and not CLOSE.closing
                job.pop("yields", None)
                gone = lost() and not job.get("cancel") and not CLOSE.closing
                if held:
                    held[0].close()
                if gone:
                    again = True
                    job.update(away=True, waits_for="drive", drive=DRIVE.name(job["home"]), error=None, result=None)
                if again:
                    for k in ("phase", "phases", "weights", "overall", "left_s", "step", "unit_s", "at", "nth", "stages", "_left"):
                        job.pop(k, None)
                    job.update(state="queued", stage="queued", done=0, total=0)
                    TL.say("warn" if gone else "info", job["kind"], job["project"], f"the drive {job['drive']} is gone, goes on when it is back" if gone else "gives way to the scan, goes on later")
                else:
                    job["ended"] = time.time()
                    if job["state"] == "done" and job["ended"] - began >= self.REST_AFTER_S:
                        self.rest_until = job["ended"] + self.REST_S.get(self.look, 10)
                    try:
                        NEWS.job(job)
                    except Exception:  # noqa: BLE001
                        swallowed("server._run.news")
                span = f"{took:.0f} s" if took < 90 else f"{took / 60:.1f} min"
                said = {"done": f"done in {span}", "error": f"failed: {job.get('error')}", "cancelled": "cancelled"}
                if not again:
                    TL.say({"done": "ok", "error": "bad"}.get(job["state"], "warn"), job["kind"], job["project"], said.get(job["state"], job["state"]))
                FL.note("job", what="again" if again else job["state"], id=job["id"], job=job["kind"], project=job["project"], s=round(took, 1), error=job.get("error"),
                        result=job.get("result"), free_gb=round(free_gb(SCANS_ROOT), 1))                             # FLIGHT
                try:                                       # only this book has changed; a book that was moved or is gone: all are looked at again
                    STORAGE.forget(PL.find(job["project"]) if job["kind"] != "move" else None)
                except Exception:  # noqa: BLE001
                    STORAGE.forget()
                self._persist()
        return again


class Away:
    """The books of a folder as they were seen last: when its disk is not connected, the library still knows what lies on it."""
    KEYS = ("name", "title", "subtitle", "author", "by", "year", "series", "keywords", "status", "pages", "size_mb", "folder")

    def __init__(self):
        self.told: dict[str, list] = {}

    @staticmethod
    def file(folder: str) -> Path:
        return PL.main() / "_quick" / f"shelf_{stable_hash(folder)}.json"

    def keep(self, rows: list[dict]) -> None:
        for folder in map(str, PL.roots()):
            if PL.mount_point(Path(folder)) is None and Path(folder) == PL.main():
                continue                                   # the folder of the program itself never goes away alone
            books = [{k: r.get(k) for k in self.KEYS} for r in rows if r["folder"] == folder]
            if self.told.get(folder) != books:
                self.told[folder] = books
                QUICK.write(self.file(folder), {"books": books})

    def books(self) -> list[dict]:
        out, here = [], {p.name for p in PL.projects()}
        for f in PL.folders():
            if f.is_dir():
                continue
            try:
                out += [b for b in json.loads(self.file(str(f)).read_text(encoding="utf-8"))["books"] if b["name"] not in here]
            except (OSError, ValueError, KeyError, TypeError):
                continue                                   # never seen yet
        return out


AWAY = Away()


class Backups:
    """Looks every now and then whether a book has changed since its last backup and whether the drive for it is there, and puts the backup into the line.
    When a drive that had been away is up to date, a message says that it can go again."""
    EVERY_S = 30

    def __init__(self):
        self.there: dict[str, bool] = {}                 # chosen folder -> was within reach last time
        self.came: dict[str, int] = {}                   # drives that came back and have books to bring up to date

    def look(self) -> None:
        if CLOSE.closing or GV.scanning():
            return
        spots, waiting = {}, {}
        for root in PL.projects():
            try:
                cfg = BK.settings_of(root)
                folder = str(cfg["backup_dir"] or "").strip()
                if not folder or not cfg["backup_auto"]:
                    continue
                t = spots.get(folder) or spots.setdefault(folder, BK.locate(folder))
                runs = any(j["project"] == root.name and j["kind"] == "backup" and j["state"] in ("queued", "running") for j in list(JOBS.items.values()))
                due = runs or BK.due(root, cfg, t)
            except (OSError, sqlite3.Error):               # the disk of this book sleeps or was just pulled: the next look in half a minute, the other books now
                continue
            if due:
                waiting[folder] = waiting.get(folder, 0) + 1
                if not runs:
                    JOBS.create(root.name, "backup", {"auto": True})
        for folder, t in spots.items():
            if t["ok"] and self.there.get(folder) is False:
                self.came[folder] = 0
            self.there[folder] = t["ok"]
            if not t["ok"]:
                self.came.pop(folder, None)
            elif folder in self.came:
                self.came[folder] = max(self.came[folder], waiting.get(folder, 0))
                if not waiting.get(folder):
                    if self.came.pop(folder):
                        NEWS.add("backup.fresh", None, "ok", disk=t["name"] or t["folder"])

    def run(self) -> None:
        while not CLOSE.closing:
            time.sleep(self.EVERY_S)
            try:
                self.look()
            except Exception:  # noqa: BLE001 - a book that is just being moved, a drive that is just being pulled
                swallowed("server.Backups")


class Renewals:
    """Files that lag behind a book are renewed by themselves once nobody has changed anything for a while (setting `auto_renew_files`). Only the books that were
    open since the start are looked at, only what is out of date is made, and what did not work is not tried again before something else is changed."""
    EVERY_S, QUIET_S = 20, 300

    def __init__(self):
        self.books: set[str] = set()
        self.since: dict[str, tuple[str, float]] = {}    # book -> (how it stands, since when)
        self.tried: dict[str, str] = {}

    def look(self, now: float | None = None) -> None:
        if CLOSE.closing or GV.scanning():
            return
        now = time.time() if now is None else now
        if BG.name:
            self.books.add(BG.name)
        for name in list(self.books):
            try:
                p = open_project(name)
            except KeyError:                             # renamed or put into the bin
                self.books.discard(name)
                continue
            try:
                on = p.setting("auto_renew_files") and not FIN.away(p.root)
                by = STALE.by_group(p) if on else {}
                stands = stable_hash(STALE.standing(p)) if any(by.values()) else ""
            finally:
                p.db.close()
            if not stands:
                self.since.pop(name, None)
                continue
            if self.since.get(name, ("",))[0] != stands:
                self.since[name] = (stands, now)
            if now - self.since[name][1] < self.QUIET_S or self.tried.get(name) == stands:
                continue
            if any(j["project"] == name and j["state"] in ("queued", "running", "interrupted") for j in list(JOBS.items.values())):
                continue
            self.tried[name] = stands
            JOBS.create(name, "export", {"auto": True, "only": [g for g, items in by.items() if items]})

    def run(self) -> None:
        while not CLOSE.closing:
            time.sleep(self.EVERY_S)
            try:
                self.look()
            except Exception:  # noqa: BLE001
                swallowed("server.Renewals")


NEWS = News(lambda: SCANS_ROOT / "news.json")          # the messages behind the bell
PG_IDLE = (PG.callback, PG.stopped, PG.paused)          # what counts while no job runs
JOBS = Jobs()


def reads_first(p: Project, prm: dict) -> bool:
    """Whether an export reads the text before it draws the pages: it checks the book first, or pages caught up later look for their place."""
    from ..capture import recall
    try:
        return reads_text(p, prm) and (bool(prm.get("check")) or recall.maybe_late(p))
    except Exception:  # noqa: BLE001 - only the order of the bar hangs on it
        swallowed("server.reads_first")
        return False


def shots_to_sort(p: Project, caps: int, past: dict) -> float:
    """Seconds the sorting of the shots will take, 0 when they are as they were."""
    from ..output import export as EX
    try:
        return caps * float(past.get(PG.SORTING) or PG.SECONDS[PG.SORTING]) if EX._shots_state(p) != EX._shots_seen(p) else 0.0
    except Exception:  # noqa: BLE001
        swallowed("server.shots_to_sort")
        return 0.0


def reads_text(p: Project, prm: dict) -> bool:
    """Whether an export reads the text: what the request says, and where it says nothing (null as well) the setting of the book. A button that sent
    no value made PDFs without a text layer and left the old text files standing (a book of 1282 pages, 2026-12-28)."""
    return bool(p.setting("ocr") if prm.get("ocr") is None else prm["ocr"])


def job_busy(name: str) -> bool:
    """Does a job of this book run or is it about to? (An automatic check that waits for a quiet moment has not begun and does not count.)"""
    return any(j["project"] == name and (j["state"] == "running" or (j["state"] == "queued" and JOBS._ready(j))) for j in list(JOBS.items.values()))
JOBS.load()
RAWS: dict[str, tuple] = {}                      # raw pictures that were looked at and wait for the second yes: token -> (project, state of the finished files, when)
BURNS: dict[str, tuple] = {}                     # final blacking out that was shown and waits for the second yes: token -> (project, plan, when)
JOB_PARAMS = ("force", "variants", "ocr", "pages", "paths", "layout", "order", "skip_same", "after", "capture_kind", "first_cover", "redo_ocr", "vitrine", "to", "finished", "work", "redo", "only", "trial", "check", "copy_to")
IMPORT_FILES: dict[str, set[str]] = {}          # files of the last import plan per project (thumbnails are served for these only)


def _engine_info():
    e = ENGINE
    return (e.p.name, e.state, bool(e.running)) if e else (None, None, False)


BG = Background(JOBS.run_lock, _engine_info)
BG.job_waits = lambda: any(j["state"] == "queued" and not j.get("cancel") and JOBS._ready(j) for j in list(JOBS.items.values()))
GV.watch_scan(lambda: bool(ENGINE and ENGINE.running))        # an export or the background work gives way while the camera scans


# ---------------------------------------------------------------- helpers

def finished_elsewhere(root: Path) -> dict | None:
    """Where the finished files lie when they are not with the book, and how big they are."""
    f = FIN.folder(root)
    if f == root / "pdf":
        return None
    gone = FIN.away(root)
    return {"path": str(f), "place": str(f.parent.parent), "disk": PL.disk_name(f), "away": gone, "mb": 0.0 if gone else round(STORAGE.size_mb(f), 1)}


def work_elsewhere(root: Path) -> dict | None:
    """The same for the work files."""
    f = WORK.folder(root)
    if f == root / "cache":
        return None
    gone = WORK.away(root)
    return {"path": str(f), "place": WORK.place(root), "disk": PL.disk_name(f), "away": gone, "mb": 0.0 if gone else round(STORAGE.size_mb(f), 1)}


def move_book(name: str, to: str | None, finished: str | None, work: str | None = None) -> dict:
    """The task "move": the book to the folder `to`, its finished files to `finished` and its work files to `work` ("" = with the book). What is not said stays where it is."""
    out = {}
    if work is not None:
        out["work"] = str(WORK.move(PL.find(name), work, stay=bool(to)))      # (a task holds the machine: the background work rests)
    if finished is not None:                                   # first: the book is smaller then
        out["finished"] = str(FIN.move(PL.find(name), finished))
    if to:
        out["folder"] = str(PL.move(name, to))
    return out


def open_project(name: str) -> Project:
    """Open a project by folder name inside SCANS_ROOT only (no paths, no leading dots)."""
    if not re.fullmatch(r"[\w\-][\w\-. ]{0,119}", name):
        raise KeyError("Invalid project name")
    root = PL.find(name)
    if root is None:
        raise KeyError(f"No project found: {name}")
    return Project(root)


def camera_test() -> dict:
    """One test picture before the first page: is a book there, is the light right, what resolution does the camera give,
    and a piece of the picture at full size to judge the focus by eye."""
    cam = HUB.acquire()
    try:
        _, seq, _ = cam.latest()
        frame, _, _ = cam.wait_new(seq)
        if frame is None:
            raise RuntimeError("The camera delivered no picture")
        rep = Q.analyze(frame)
        h, w = frame.shape[:2]
        crop = frame[h // 2 - 150: h // 2 + 150, w // 2 - 450: w // 2 + 450]
        ok, buf = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 90])
        return {"book": rep.coverage >= 0.08, "light": Q.LIGHT_TEXT[rep.light], "light_ok": rep.light == "ok", "hints": rep.hints,
                "width": w, "height": h, "dpi": round(w / float(PREFS.load().get("field_width_mm") or DEFAULTS["field_width_mm"]) * 25.4),        # (what the camera sees across; what lies under the book does not count)
                "detail": "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode()}
    finally:
        HUB.release()


def project_info(p: Project) -> dict:
    """Project summary for the web UI: metadata, settings, exported files, lock state, last scan and forecast."""
    s = p.summary()
    s["folder"] = str(p.root.parent)
    s["metadata"] = p.metadata()
    s["people"] = {role: PE.split(s["metadata"].get(role)) for role in PE.ROLES}
    s["settings"] = p.settings()
    s["defaults"] = DEFAULTS
    s["scans"] = BOOKSCANS.members(p)                       # the scans of this book (one entry for a book with a single scan)
    s["own"] = p.own_settings()
    s["global"] = PREFS.load()
    pdfs = {}
    d = FIN.folder(p.root)
    if d.exists():
        for f in sorted(d.iterdir()):
            if f.suffix in (".pdf", ".md", ".txt", ".bib", ".json", ".epub", ".zip", ".cbz", ".tsv", ".jbs", ".mp4"):
                pdfs[f.name] = {"size": f.stat().st_size, "mtime": f.stat().st_mtime}
    s["files"] = pdfs
    s["finished"] = {"path": str(d), "disk": PL.disk_name(d), "away": FIN.away(p.root), "own": d != p.root / "pdf"}
    s["stale"] = STALE.changes(p)
    s["stale_by"] = STALE.by_group(p)
    s["size_mb"] = STORAGE.total_soon(p.root)
    s["raw_gone"] = RAW.gone(p.root)
    s["todo"] = TODO.of_project(p)
    s["locked"] = (p.root / ".lock").exists()
    busy = job_busy(p.name)
    s["export_interrupted"] = not busy and (p.root / "cache" / RUNNING).is_file()
    last = p.last_capture()
    s["last_scan"] = last["id"] if last else None
    pg = p.pages()
    s["last_label"] = next((x.label for x in reversed(pg) if x.label), None)
    rows = p.db.execute("SELECT id, ts, session_id FROM captures WHERE status='ok' ORDER BY id DESC LIMIT 16").fetchall()
    s["recent"] = [{"id": r["id"], "ts": r["ts"]} for r in rows]              # where the book was last scanned (for the strip and the screen to continue)
    if rows:
        ses = p.db.execute("SELECT * FROM sessions WHERE id=?", (rows[0]["session_id"],)).fetchone() if rows[0]["session_id"] else None
        n = p.db.execute("SELECT COUNT(*) FROM captures WHERE status='ok' AND session_id=?", (rows[0]["session_id"],)).fetchone()[0] if ses else 0
        s["last_session"] = {"started": ses["started"], "ended": ses["ended"], "mode": ses["mode"], "captures": n} if ses else None
    s["session_count"] = len(p.sessions())
    s["forecast"] = p.forecast()
    s["goal_pages"] = GOAL.length(p)                         # how many pages the book is meant to get (0 = unknown)
    return s


def side_thumb(p: Project, scan: int, part: str, width: int = 360) -> bytes:
    """The half of a double-page capture that belongs to one page (split at the fold), so that left and right differ."""
    f = p.root / "cache" / "thumbs" / f"s{scan:06d}_{part}_{width}.jpg"
    if not f.exists():
        make_thumbs(p, scan, width, halves=True)
    return f.read_bytes()


def languages() -> list[dict]:
    """Every web/lang/<code>.json is a UI language; dropping a file there is all it takes to add one."""
    from ..core import languages as LG
    return LG.listing()


def evenness_rows(p: Project) -> list[dict]:
    rows = []
    for r in p.db.execute("SELECT id, info FROM captures WHERE status='ok' ORDER BY ts"):
        rep = (json.loads(r["info"] or "{}").get("report") or {})
        rows.append({"id": r["id"], "brightness": rep.get("brightness"), "cast": rep.get("cast"), "sharpness": rep.get("sharpness")})
    return rows


_HAND_SEEN: dict[str, tuple[int, dict]] = {}


def hand_edge(p: Project) -> dict[str, float]:
    """Per page: the share of the page that is skin of a hand at the edge (filled away; clamps do not count) (noted when the page was
    straightened; pages made before that was noted have none)."""
    out: dict[str, float] = {}
    try:
        files = list((p.root / "cache" / "geometry").glob("s*.json"))
    except OSError:
        return out
    for f in files:
        try:
            ns = f.stat().st_mtime_ns
            seen = _HAND_SEEN.get(str(f))
            if not seen or seen[0] != ns:
                got = {x["key"]: (x.get("light") or {}).get("hand_edge") for x in json.loads(f.read_text()).get("pages", []) if isinstance(x, dict) and "key" in x}
                seen = _HAND_SEEN[str(f)] = (ns, {k: v for k, v in got.items() if v is not None})
            out.update(seen[1])
        except (OSError, ValueError):
            continue
    return out


def bin_days() -> int:
    """After how many days the bin empties itself (the setting for all books; 0 = never)."""
    try:
        return int(PREFS.load().get("bin_days", DEFAULTS["bin_days"]) or 0)
    except (TypeError, ValueError):
        return 0


def sweep_bin():
    """Deletes what has been in the bin longer than the setting allows (never a book that is busy)."""
    days = bin_days()
    if not days:
        return []
    gone = BIN.sweep(days, busy=lambda name: bool(ENGINE is not None and ENGINE.running and ENGINE.p.name == name)
                     or job_busy(name))
    if gone:
        STORAGE.forget()
    return gone


def job_estimate(name: str, kind: str, params: dict) -> float | None:
    """About how many seconds a job will take (see core/estimate.py); None for what cannot be told (an import)."""
    if kind not in ("process", "check", "export"):
        return None
    p = open_project(name)
    try:
        return ESTIMATE.seconds(ESTIMATE.units_for(p, kind, params))
    finally:
        p.db.close()


def _candidate(path) -> dict | None:
    p = Project(path)
    try:
        n = len(p.pages())
        if not n or RAW.gone(p.root):
            return None
        exported = FIN.exported(p.root)
        behind = [g for g, items in (STALE.by_group(p) if exported else {}).items() if items]
        est = _EST_KNOWN.get(p.name)
        if est is None or not any(j["project"] == p.name and j["state"] == "running" for j in list(JOBS.items.values())):      # at work: its folders change every second, each look would start over
            try:
                est = _EST_KNOWN[p.name] = tuple(ESTIMATE.seconds(ESTIMATE.units_for(p, "export", x)) for x in ({}, {"redo_ocr": True}))
            except Exception:  # noqa: BLE001 - an estimate never stops the list
                est = (None, None)
        return {"name": p.name, "title": p.get_meta("title") or p.name.replace("_", " "), "pages": n,
                "state": "never" if not exported else "behind" if behind else "current", "behind": behind, "est_s": est[0], "est_full_s": est[1]}
    finally:
        p.db.close()


_EST_KNOWN: dict[str, tuple] = {}                 # book -> seconds of an export as last worked out


def export_candidates() -> list[dict]:
    """Every book with what its files lack: "never" exported, "behind" (with the groups), or "current" - to fill the line of exports."""
    out = [x for x in QUICK.side_by_side(_candidate, list(Project.list_all())) if x]
    return sorted(out, key=lambda x: ({"never": 0, "behind": 1, "current": 2}[x["state"]], x["name"].lower()))


TODOS_ONCE, CANDIDATES_ONCE = QUICK.Shared(TODO.everything), QUICK.Shared(export_candidates)      # two browsers ask for the same at the same moment


def quick_labels(p: Project, keys: list[str]) -> dict:
    """{key: [number, certainty]} for the pages whose text is read already: the number as the page itself shows it (no look at the neighbours). What is typed by
    hand or stored counts first. Cheap: only files that exist are read."""
    from ..text import ocr as O
    by = {pg.key: pg for pg in p.pages() if pg.key in keys}
    out = {}
    for k, pg in by.items():
        man = (pg.overrides or {}).get("label")
        if man:
            out[k] = [str(man), 1.0]
        elif pg.label:
            out[k] = [str(pg.label), float(pg.label_conf or 0.5)]
        else:
            f = p.root / "cache" / "ocr" / f"{k}.hocr"
            try:
                lab, c = O.page_label_candidate(O.parse_hocr(f)) if f.exists() else (None, 0.0)
            except Exception:  # noqa: BLE001
                lab, c = None, 0.0
            if lab:
                out[k] = [str(lab), float(c)]
    return out


def pages_json(p: Project) -> list[dict]:
    out = []
    hands = hand_edge(p)
    try:                                              # which pages are straightened, and when: a picture that is not made yet need not be asked for
        made = {f.name[:-9]: f.stat().st_mtime_ns // 1_000_000 for f in os.scandir(p.root / "cache" / "processed") if f.name.endswith("_flat.jpg")}
    except OSError:
        made = {}
    for i, pg in enumerate(p.pages(), 1):
        ov = pg.overrides or {}
        outer = "spine" if ov.get("mode") == "spine" else ov.get("cover_side", "front") if ov.get("mode") == "cover" else "flap_" + ov.get("cover_side", "front") if ov.get("mode") == "flap" else "foldout" if ov.get("mode") == "foldout" else None
        out.append({"pos": i, "outer": outer, "key": pg.key, "scan": pg.capture_id, "part": pg.part, "label": pg.label,
                    "label_conf": pg.label_conf, "type": pg.ptype, "overrides": pg.overrides,
                    "mode": (pg.overrides or {}).get("mode", "auto"), "hand": hands.get(pg.key), "made": made.get(pg.key, 0)})
    return out


TIMELINE_KINDS = {"started", "saved", "undone", "error", "stopped", "suggest_kind", "suggest_accepted", "suggest_declined",
                  "shift_needed", "shift_done", "shift_timeout", "shift_skipped", "second_shot_rejected", "replace", "pause", "mode", "kind", "decision"}
TIMELINE_STATUS = ("Take your hands off the page", "Same page - please turn the page", "No book detected", "Motion - waiting for calm")


def session_timeline(p: Project, limit: int = 300) -> list[dict]:
    """What the scan engine did, from events.jsonl: captures, second-shot procedures, refusals with their reason. Repeats of
    the same refusal are merged, so a missing capture can be explained afterwards."""
    f = p.root / "events.jsonl"
    if not f.exists():
        return []
    rows, last = [], None
    t0 = None
    for line in f.read_text().splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        t0 = t0 or e["t"]
        kind = e.get("kind")
        if kind == "status" and e.get("status") in TIMELINE_STATUS:
            key, text = ("refused", e["status"]), e["status"]
        elif kind == "decision":
            vals = ", ".join(f"{k}={v}" for k, v in e.items() if k not in ("t", "session", "kind", "id", "what", "reason"))
            key, text = ("decision", e.get("what"), e.get("reason")), f"{e.get('what')}: {e.get('reason')}" + (f"  ({vals})" if vals else "")
        elif kind in TIMELINE_KINDS:
            text = {k: v for k, v in e.items() if k not in ("t", "session", "kind", "id")}
            key, text = (kind, json.dumps(text, sort_keys=True)), json.dumps(text, ensure_ascii=False) if text else ""
        else:
            continue
        if last and last["key"] == key:
            last["n"] += 1
            last["until"] = round(e["t"] - t0, 1)
            continue
        last = {"key": key, "t": round(e["t"] - t0, 1), "until": round(e["t"] - t0, 1), "kind": "refused" if key[0] == "refused" else kind,
                "text": text, "n": 1}
        rows.append(last)
    for r in rows:
        r.pop("key", None)
    return rows[-limit:]


def check_book(p: Project, force: bool = False, export_follows: bool = False) -> dict:
    """The check of the whole book: shots of the same page settled, every page straightened, doubles and covers put in order, sure faults repaired, text and page
    numbers read, findings collected (cache/issues.json)."""
    from ..capture import recall as RECALL
    from ..capture import survey as SURVEY
    if export_follows:                  # settled the way the export does it, and noted: it does not do it again
        from ..output import export as EX
        if EX._shots_state(p) != EX._shots_seen(p):
            EX._sort_shots(p)
            EX._note_shots(p)
    else:
        SURVEY.run(p)                   # first the shots of the same page are settled
        RECALL.run(p)                   # and what the book lacks comes out of the bin
    res = pipeline.run(p, only_new=not force, progress=False, upto="layout")      # the finished pictures are the business of the export: a check reads and judges the straightened pages
    doubles = FILL.settle_doubles(p)
    moved = COVERS.arrange(p)
    if doubles or moved["changed"] or moved["superseded"] or RECALL.fold_outs(p, res):
        res = pipeline.run(p, only_new=True, progress=False, upto="layout")
    fixed = REPAIR.auto_apply(p)                 # what is sure is repaired by itself ("auto" mode); the rest waits for a question
    hocrs, labels = read_text_for_check(p, res)    # the text and the page numbers as the export reads them (kept for it): number gaps and repeats are found now
    late = RECALL.late(p) if hocrs else []       # pages caught up later and appended: into their gap, now that their numbers are read
    if hocrs and (RECALL.run(p) or late):        # the numbers are read only now: a gap they show may lie in the bin
        res = pipeline.run(p, only_new=True, progress=False, upto="layout")
        hocrs, labels = read_text_for_check(p, res)
    issues = V.collect(p, res, hocrs, labels) if hocrs else V.collect(p, res)
    return {"issues": len(issues), "findings": sum(i.severity in ("error", "warn") for i in issues), "doubles": len(doubles), "repaired": len(fixed["applied"])}


def check_state(p: Project) -> dict:
    """Whether the book was looked at as a whole since the last capture, and what was found: {done, findings}."""
    last = p.db.execute("SELECT MAX(ts) FROM captures").fetchone()[0] or 0.0
    try:
        done = (p.root / "cache" / "issues.json").stat().st_mtime > last
    except OSError:
        done = False
    from ..core import tracker as TRACKER
    found = TRACKER.issue_counts(p.root) if done else {}
    return {"done": done, "findings": found.get("error", 0) + found.get("warn", 0)}


def load_issues(p: Project) -> list[dict]:
    f = p.root / "cache" / "issues.json"
    return json.loads(f.read_text()) if f.exists() else []


THUMB_LOCKS = [threading.Lock() for _ in range(4)]          # one capture is worked on once, and not more than four at a time


LIVE_WIDTHS = (360, 1200)               # what the scan view shows of a new capture


def make_thumbs(p: Project, scan: int, width: int, halves: bool):
    """The small pictures of one capture: the whole one and, if asked for, its left and right half. The photo (12 megapixels and more) is read once for all
    of them, and a picture appears under its name only when it is complete."""
    d = p.root / "cache" / "thumbs"
    whole = d / f"s{scan:06d}_{width}.jpg"
    sides = {part: d / f"s{scan:06d}_{part}_{width}.jpg" for part in ("L", "R")} if halves else {}
    with THUMB_LOCKS[scan % len(THUMB_LOCKS)]:
        if all(f.exists() for f in (whole, *sides.values())):         # another request made them meanwhile
            return
        row = p.db.execute("SELECT file FROM captures WHERE id=?", (scan,)).fetchone()
        if not row:
            raise KeyError("Scan not found")
        raw = str(p.root / row["file"])
        img = cv2.imread(raw, cv2.IMREAD_REDUCED_COLOR_2)              # half the size is read in a third of the time
        if img is not None and img.shape[1] < 1.2 * width:
            img = cv2.imread(raw)
        if img is None:
            raise KeyError("Raw image not readable")
        d.mkdir(parents=True, exist_ok=True)
        newest = p.db.execute("SELECT MAX(id) FROM captures").fetchone()[0] == scan
        if newest and halves:                                          # the shot that was just taken: the scan view asks for its halves small and large right after each other
            wanted = {(part, w): d / f"s{scan:06d}_{part}_{w}.jpg" for part in ("L", "R") for w in {width, *LIVE_WIDTHS}}
        else:
            wanted = {(part, width): f for part, f in sides.items()}

        def put(f: Path, part, w: int):
            small = cv2.resize(part, (w, max(1, int(part.shape[0] * w / part.shape[1]))), interpolation=cv2.INTER_AREA)
            tmp = f.with_suffix(".tmp")
            tmp.write_bytes(cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 78])[1].tobytes())
            os.replace(tmp, f)
        if not whole.exists():
            put(whole, img, width)
        if sides:
            a, b = capture_spine_candidates(img)[0][:2]          # analysis coordinates
            k = img.shape[1] / ANALYSIS_W
            x = int((a * img.shape[0] / k / 2 + b) * k)           # fold at half height
            for (part, w), f in wanted.items():
                if not f.exists():
                    put(f, img[:, :x] if part == "L" else img[:, x:], max(1, int(w / 2)))


def thumb_for(p: Project, scan: int, width: int = 360) -> bytes:
    f = p.root / "cache" / "thumbs" / f"s{scan:06d}_{width}.jpg"
    if not f.exists():
        make_thumbs(p, scan, width, halves=False)
    return f.read_bytes()


def scan_news(began: float):
    """The message at the end of a scan: how much was captured, or why it stopped by itself."""
    return lambda eng: NEWS.scan(eng.p.name, len(eng.captured), (time.time() - began) / 60, eng.error)


def after_scan(name: str):
    """What follows a scan by itself: covers to their places, then the check. (The backup comes by itself, see `Backups`.)"""
    p = open_project(name)
    try:
        COVERS.arrange(p)
        check = p.setting("auto_check_after_scan")
    finally:
        p.db.close()
    if check and not any(j.get("project") == name and j.get("kind") == "check" and j.get("state") == "queued" for j in list(JOBS.items.values())):
        JOBS.create(name, "check", {"auto": True})          # (one waiting check is enough, it looks at everything when it starts: a series of single captures made a check for each)


def resized_jpeg(path: Path, width: int | None) -> bytes:
    img = cv2.imread(str(path)) if Path(path).exists() else None      # not made yet: the page asks again, quietly
    if img is None:
        raise KeyError("Image not found")
    if width and img.shape[1] > width:
        img = shrink(img, width)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return buf.tobytes()


def system_check() -> dict:
    tools = {}
    for t in ("tesseract", "gs", "qpdf", "unpaper", "pngquant", "ffmpeg"):
        tools[t] = have(t)
    langs = []
    if tools["tesseract"]:
        try:
            langs = subprocess.run([tool("tesseract"), "--list-langs"], capture_output=True, text=True, timeout=10).stdout.split()[1:]
        except Exception:  # noqa: BLE001
            swallowed("server.system_check")
    free = shutil.disk_usage(SCANS_ROOT if SCANS_ROOT.exists() else Path.home()).free / 1e9
    return {"version": __version__, "motto": MOTTO, "tools": tools, "ocr_langs": [l for l in langs if l in ("deu", "eng", "osd")],
            "free_gb": round(free, 1), "scans_root": str(SCANS_ROOT), "build": BUILD.info(), "camera_active": HUB.active,
            "camera_error": HUB.error}


# ---------------------------------------------------------------- HTTP

# the page loads nothing from elsewhere and may not be put into a frame of another one
SAFETY_HEADERS = (("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "SAMEORIGIN"), ("Referrer-Policy", "no-referrer"),
                  ("Content-Security-Policy", "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
                                              "script-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'self'; base-uri 'self'; form-action 'self'"),
                  ("Cross-Origin-Resource-Policy", "same-origin"))

def byte_range(header: str | None, size: int) -> tuple | None:
    """The one part of a file that is asked for, as (first, last) byte: None = the whole file, () = there is no such part."""
    m = re.fullmatch(r"bytes=(\d*)-(\d*)", (header or "").strip())
    if not m or m[1] == m[2] == "" or (m[1] and m[2] and int(m[1]) > int(m[2])):
        return None
    if not m[1]:
        return (max(0, size - int(m[2])), size - 1) if int(m[2]) and size else ()
    return (int(m[1]), min(int(m[2] or size - 1), size - 1)) if int(m[1]) < size else ()


class Handler(BaseHTTPRequestHandler):
    """HTTP front end of the local web UI: static files, JSON API, MJPEG camera preview and server-sent events.

    Built on the standard library only. _dispatch() guards access and maps exceptions to status codes; _api(),
    _project_api() and _scan_api() form the routing tree.
    """
    server_version = "jansbookscanner"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # quiet
        pass

    # ---- responses
    def _send(self, code: int, body: bytes, ctype: str = "application/json", extra: dict | None = None):
        self.status = code
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in SAFETY_HEADERS:
            self.send_header(k, v)
        if "Cache-Control" not in (extra or {}):
            self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path, ctype: str):
        """Stream a (possibly very large) file in chunks instead of loading it into memory; a viewer may ask for a part of it (Range)."""
        with open(path, "rb") as fh:
            st = os.fstat(fh.fileno())
            size, tag = st.st_size, f'"{st.st_size:x}-{st.st_mtime_ns:x}"'
            want = self.headers.get("Range") if self.headers.get("If-Range") in (None, tag) else None
            part = byte_range(want, size)
            if part == ():
                return self._send(416, b"", ctype, {"Content-Range": f"bytes */{size}"})
            start, end = part or (0, size - 1)
            self.status = 206 if part else 200
            self.send_response(self.status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("ETag", tag)
            if part:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Content-Disposition", f"inline; filename*=UTF-8''{quote(path.name)}")      # (a header holds Latin letters only)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            fh.seek(start)
            left = end - start + 1
            while left > 0 and (chunk := fh.read(min(left, 1 << 20))):
                self.wfile.write(chunk)
                left -= len(chunk)
            if left:                                             # (the file got shorter meanwhile: what was announced cannot come any more)
                self.close_connection = True

    def _page_picture(self, f: Path, width: int):
        """A page picture: the browser asks every time, but gets it again only when the file changed (turning back costs nothing then)."""
        if not f.is_file():
            raise KeyError("Image not found")
        st = f.stat()
        cache = {"ETag": f'"{st.st_size:x}-{st.st_mtime_ns:x}-{width}"', "Cache-Control": "private, no-cache"}
        if self.headers.get("If-None-Match") == cache["ETag"]:
            return self._send(304, b"", "image/jpeg", cache)
        return self._send(200, resized_jpeg(f, width), "image/jpeg", cache)

    def _json(self, obj, code: int = 200):
        self._send(code, json.dumps(obj, ensure_ascii=False, default=str).encode())

    def _err(self, code: int, msg: str):
        self._json({"error": msg}, code)

    MAX_BODY = 1_000_000

    def _body(self) -> dict:
        self._body_read = True
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise ValueError("Invalid Content-Length") from None
        if n > self.MAX_BODY:
            raise ValueError("Request body too large")
        if not n:
            return {}
        try:
            data = json.loads(self.rfile.read(n) or b"{}")
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise ValueError("Invalid JSON") from None
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")
        return data

    def _drain_body(self) -> None:
        """A handler that never looked at the body (a cancel with "{}") must not leave it in the connection: on keep-alive it
        would be read as the start of the next request ("Unsupported method ('{}GET')")."""
        if getattr(self, "_body_read", True):
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > self.MAX_BODY:
                self.close_connection = True
                return
            while n > 0:
                chunk = self.rfile.read(min(n, 65536))
                if not chunk:
                    break
                n -= len(chunk)
        except (ValueError, OSError):
            self.close_connection = True

    def _local_ok(self) -> bool:
        """Only this computer, and only this program's own page: a site in another tab, or another local server, may not
        read or change anything through the browser."""
        here = ("127.0.0.1", "localhost")
        host = (self.headers.get("Host") or "").split(":")[0]
        if host not in here:
            return False
        if (self.headers.get("Sec-Fetch-Site") or "") == "cross-site" and urlparse(self.path).path.startswith("/api/"):
            return False
        origin = self.headers.get("Origin")
        if self.command != "GET" and origin:
            u = urlparse(origin)
            if u.hostname not in here or (u.port or 80) != self.server.server_address[1]:
                return False
        return True

    # ---- routing
    def do_GET(self):
        self._dispatch()

    def do_POST(self):
        self._dispatch()

    def do_PATCH(self):
        self._dispatch()

    def do_DELETE(self):
        self._dispatch()

    def _dispatch(self):
        """Common entry for all methods.

        Rejects non-local requests and translates exceptions: KeyError and FileNotFoundError to 404, ValueError and
        IndexError to 400, anything else to 500 with the traceback appended to the log file.
        """
        if not self._local_ok():
            return self._err(403, "local access only")
        u = urlparse(self.path)
        path, q = u.path, parse_qs(u.query)
        started = time.time()
        self._body_read = False
        try:
            self._route(path, q)
        finally:                                                                        # FLIGHT
            self._drain_body()
            if path.startswith("/api/") and path not in ("/api/events", "/api/camera/stream", "/api/flight"):
                FR.note("request", method=self.command, path=path, query=u.query[:200], status=getattr(self, "status", None),
                        ms=round((time.time() - started) * 1000, 1))

    def _route(self, path: str, q: dict):
        """Answer the request and turn exceptions into status codes."""
        try:
            if path.startswith("/api/"):
                return self._api(self.command, path[5:].strip("/").split("/"), q)
            return self._static(path)
        except (BrokenPipeError, ConnectionResetError):
            return
        except KeyError as e:
            return self._err(404, str(e).strip("'\""))
        except FileNotFoundError as e:
            return self._err(404, str(e))
        except (ValueError, IndexError) as e:
            return self._err(400, str(e))
        except Exception as e:  # noqa: BLE001
            tb = traceback.format_exc()
            traceback.print_exc()
            journal.error(self.path.partition("?")[0], e)
            FR.note("server_error", path=self.path, trace=tb)                              # FLIGHT
            try:
                SCANS_ROOT.mkdir(parents=True, exist_ok=True)
                with open(SCANS_ROOT / "ui-error.log", "a") as fh:
                    fh.write(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] {self.command} {self.path}\n{tb}")
            except Exception:  # noqa: BLE001
                swallowed("server._dispatch")
            return self._err(500, f"{type(e).__name__}: {e}")

    def _static(self, path: str):
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        f = (WEB / rel).resolve()
        if path.startswith("/fonts/"):                         # the free (OFL) serif of the wordmark and headings; only these files
            name = path[len("/fonts/"):]
            f = (FONTS / name).resolve()
            if not re.fullmatch(r"(LibertinusSerif-(Regular|Italic|Bold|BoldItalic)|ui/(InterVariable|InterVariable-Italic|SourceSans3VF-Upright|SourceSans3VF-Italic))\.ttf", name) or not f.is_file():
                return self._err(404, "not found")
            return self._send(200, f.read_bytes(), "font/ttf", {"Cache-Control": "public, max-age=86400"})
        if WEB.resolve() not in f.parents and f != WEB.resolve():
            return self._err(404, "not found")
        if not f.is_file():
            return self._err(404, "not found")
        ctype = "application/manifest+json" if f.suffix == ".webmanifest" else mimetypes.guess_type(str(f))[0] or "application/octet-stream"
        st = f.stat()
        tag = f'"{st.st_size:x}-{st.st_mtime_ns:x}"'            # the browser asks, and fetches a file again only when it changed
        if rel == "index.html":                                  # the page carries the mark of the files it was made from
            tag = f'"{web_stamp()}"'
            cache0 = {"ETag": tag, "Cache-Control": "no-cache"}
            if self.headers.get("If-None-Match") == tag:
                return self._send(304, b"", ctype, cache0)
            html = re.sub(r'(<script src="[\w-]+\.js|<link rel="stylesheet" href="[\w-]+\.css)"', rf'\1?v={web_stamp()}"', f.read_bytes().decode("utf-8"))
            html = html.replace("</head>", f'<meta name="jbs-web" content="{web_stamp()}"></head>', 1)
            return self._send(200, html.encode("utf-8"), "text/html; charset=utf-8", cache0)
        marked = parse_qs(urlparse(self.path).query).get("v") == [web_stamp()]        # asked for with the mark of these files: it stays good until the mark changes
        cache = {"ETag": tag, "Cache-Control": "private, max-age=31536000, immutable" if marked else "no-cache"}
        if self.headers.get("If-None-Match") == tag:
            return self._send(304, b"", ctype, cache)
        self._send(200, f.read_bytes(), ctype + ("; charset=utf-8" if ctype.startswith("text/") or ctype.endswith("javascript") else ""), cache)

    # ---- API
    G_ROUTES = {"news": "_g_news", "fonts": "_g_fonts", "bin": "_g_bin", "storage": "_g_storage", "flight": "_g_flight", "languages": "_g_languages", "update": "_g_update", "cleanup": "_g_cleanup", "sample": "_g_sample", "report": "_g_report",
                "places": "_g_places", "backup": "_g_backup", "volumes": "_g_volumes",
                "components": "_g_components", "langdata": "_g_langdata", "shutdown": "_g_shutdown", "settings": "_g_settings", "todos": "_g_todos", "profiles": "_g_profiles", "regions": "_g_regions", "health": "_g_health", "labels": "_g_labels",
                "projects": "_g_projects", "away": "_g_away", "search": "_g_search", "scan": "_g_scan", "remote": "_g_remote",
                "cameras": "_g_cameras", "background": "_g_background", "camera": "_g_camera", "jobs": "_g_jobs", "events":         "_g_events", "terminal": "_g_terminal"}

    def _api(self, method: str, seg: list[str], q: dict):
        """Top level of the /api routing: global endpoints and project list/create; per-project and scan routes are delegated."""
        global ENGINE
        head = seg[0]
        handler = self.G_ROUTES.get(head)
        if handler is None:
            raise KeyError("Unknown endpoint")
        return getattr(self, handler)(method, seg, q)

    def _g_fonts(self, method: str, seg: list[str], q: dict):
        """Which of the optional interface fonts (Inter, Source Sans 3) are installed: {inter: bool, source: bool}."""
        have = lambda *n: all((FONTS / "ui" / x).is_file() for x in n)      # noqa: E731
        return self._json({"inter": have("InterVariable.ttf"), "source": have("SourceSans3VF-Upright.ttf")})

    def _g_flight(self, method: str, seg: list[str], q: dict):       # FLIGHT
        if method == "POST":
            b = self._body()
            FR.note("ui", **{str(k)[:20]: v if isinstance(v, (int, float)) else str(v)[:2000] for k, v in b.items() if k not in ("t", "kind")})
        return self._json({"ok": True})

    def _g_news(self, method: str, seg: list[str], q: dict):
        """The messages behind the bell. POST {seen: id} reads everything up to that one, POST {drop: [ids]} removes some for good."""
        if method == "POST":
            b = self._body()
            if b.get("seen") is not None:
                NEWS.seen(int(b["seen"]))
            if b.get("drop"):
                NEWS.drop([int(n) for n in b["drop"]])
        return self._json(NEWS.rows())

    def _g_languages(self, method: str, seg: list[str], q: dict):
        if method == "GET":
            return self._json(languages())
        raise KeyError("Unknown endpoint")

    def _g_update(self, method: str, seg: list[str], q: dict):
        if method in ("GET", "POST"):
            UP.refresh(force=method == "POST")
            return self._json(UP.status())
        raise KeyError("Unknown endpoint")

    def _g_cleanup(self, method: str, seg: list[str], q: dict):
        # what can be cleaned away, per project (the menu "Free up space")
        moving = any(j["kind"] == "move" and j["state"] in ("queued", "running") for j in list(JOBS.items.values()))
        if method == "GET" and seg[1:] == ["plan"]:                 # by kind, book and disk: what could go, what it gives, what it costs (core/freeing.py)
            out = FREE.plan(moving)
            for b in out["books"]:
                b["busy"] = self._busy_name(b["name"])
            return self._json(out)
        if method == "POST" and seg[1:] == ["leftovers"]:
            if moving:
                raise ValueError("The project is busy (scanning or a job is running) - clean up when it is finished")
            return self._json({"freed_mb": FREE.free_leftovers()})
        if method == "POST" and seg[1:] == ["logs"]:                # the program's own logs of earlier days
            return self._json({"freed_mb": FREE.free_logs()})
        if method == "GET":
            return self._json({"free_gb": round(free_gb(SCANS_ROOT.expanduser()), 1), "projects": CL.all_projects()})
        raise KeyError("Unknown endpoint")

    @staticmethod
    def _busy_name(name: str) -> bool:
        return bool(ENGINE is not None and ENGINE.running and ENGINE.p.name == name) \
            or job_busy(name)

    def _g_bin(self, method: str, seg: list[str], q: dict):
        """The bin for books: GET the list; POST bin/<name>/restore; POST bin/<name>/purge {confirm: true} deletes the folder for good."""
        if method == "GET" and len(seg) == 1:
            days = bin_days()
            out = []
            for path in BIN.listing():
                p = Project(path)
                try:
                    out.append({"name": path.name, "title": p.get_meta("title") or path.name.replace("_", " "), "pages": len(p.pages()),
                                "size_mb": STORAGE.total_mb(path), "at": BIN.when(path), "folder": str(path.parent), "purge_at": BIN.purge_at(path, days)})
                finally:
                    p.db.close()
            return self._json({"items": out, "days": days, "total_mb": round(sum(x["size_mb"] for x in out), 1)})
        if method == "POST" and len(seg) == 2 and seg[1] == "empty":
            # all of them at once: only the books the person was shown (a book put in meanwhile stays), and none that is busy
            b = self._body()
            if b.get("confirm") is not True:
                raise ValueError("Say yes to empty the bin")
            shown = {str(n) for n in (b.get("names") or [])}
            gone, kept, freed = [], [], 0.0
            for path in BIN.listing():
                if path.name not in shown:
                    continue
                if self._busy_name(path.name):
                    kept.append(path.name)
                    continue
                size = STORAGE.total_mb(path, ttl=0)
                try:
                    BIN.purge(path)
                    gone.append(path.name)
                    freed += size
                except (OSError, ValueError):
                    kept.append(path.name)
            STORAGE.forget()
            return self._json({"deleted": gone, "kept": kept, "freed_mb": round(freed, 1)})
        if method == "POST" and len(seg) == 3 and seg[2] in ("restore", "purge"):
            path = BIN.find(seg[1])
            if path is None:
                raise KeyError("That book is not in the bin")
            if seg[2] == "restore":
                BIN.restore(path)
                STORAGE.forget(path)
                return self._json({"ok": True, "name": path.name})
            if self._body().get("confirm") is not True:
                raise ValueError("Say yes to delete it for good")
            if self._busy_name(path.name):
                raise ValueError("The book is busy (a job is running) - try again when it is finished")
            BIN.purge(path)
            STORAGE.forget(path)
            return self._json({"ok": True, "name": path.name})
        raise KeyError("Unknown endpoint")

    def _p_bin(self, p: Project, method: str, seg: list[str], q: dict):
        """Moves a book into the bin (it stays where it is, marked, and drops out of the lists)."""
        if method == "POST":
            if self._busy_name(p.name):
                raise ValueError("The book is busy (scanning or a job is running) - put it into the bin when that is finished")
            BIN.move_to_bin(p.root)
            for j in list(JOBS.items.values()):                       # what was only waiting for this book is dropped
                if j["project"] == p.name and j["state"] == "interrupted":
                    JOBS.items.pop(j["id"], None)
            JOBS._persist()
            return self._json({"ok": True, "name": p.name})
        raise KeyError("Unknown endpoint")

    def _g_storage(self, method: str, seg: list[str], q: dict):
        """Where the space goes: the disk, and per book what must stay, what can be made again and the rest (the numbers of the storage view)."""
        if method != "GET":
            raise KeyError("Unknown endpoint")
        STORAGE.forget()
        rows = []
        for path in Project.list_all():
            t = STORAGE.tree(path)
            rows.append({"name": path.name, "path": str(path), "folder": str(path.parent), "disk": PL.disk_name(path),
                         "raw_gone": RAW.gone(path), "finished": finished_elsewhere(path), "work": work_elsewhere(path),
                         "bench": next(([sum(c["mb"] for c in x.get("children", []) if c["kind"] == "rebuild"), x["mb"]] for x in t["parts"] if x["name"] == "cache"), [0, 0]),
                         **{k: v for k, v in t.items() if k != "parts"},
                         "last": (path / "project.db").stat().st_mtime if (path / "project.db").exists() else 0})
        disk = shutil.disk_usage(SCANS_ROOT if SCANS_ROOT.exists() else Path.home())
        disks = []
        for v in PL.volumes():                                       # one bar for every disk that holds something of jbs
            mine = [r for r in rows if r["folder"] in v["folders"]]
            files = [r["finished"]["mb"] for r in rows if r["finished"] and r["finished"]["place"] in v["folders"]]
            off = [r["bench"] for r in mine if r["work"]]                       # work files elsewhere count for the disk they lie on
            there = [r["bench"] for r in rows if r["work"] and r["work"]["place"] in v["folders"]]
            disks.append({"name": v["name"], "ok": v["ok"], "free_gb": v["free_gb"], "total_gb": v["total_gb"], "books": len(mine), "kept_mb": round(sum(r["kept_mb"] for r in mine) + sum(files), 1),
                          "rebuild_mb": round(max(0.0, sum(r["rebuild_mb"] for r in mine) - sum(b[0] for b in off) + sum(b[0] for b in there)), 1),
                          "other_mb": round(max(0.0, sum(r["other_mb"] for r in mine) - sum(b[1] - b[0] for b in off) + sum(b[1] - b[0] for b in there)), 1)})
        return self._json({"disks": disks, "free_gb": round(disk.free / 1e9, 1), "disk_gb": round(disk.total / 1e9, 1), "used_mb": round(sum(r["total_mb"] for r in rows), 1),
                           "rebuild_mb": round(sum(r["rebuild_mb"] for r in rows), 1), "projects": sorted(rows, key=lambda r: -r["total_mb"])})

    def _g_todos(self, method: str, seg: list[str], q: dict):
        return self._json(TODOS_ONCE())

    def _g_settings(self, method: str, seg: list[str], q: dict):
        """Settings for all books. PATCH {settings: {...}, reset: [keys] | "all"}."""
        if method == "PATCH":
            b = self._body()
            reset = b.get("reset") or []
            if not isinstance(b.get("settings") or {}, dict) or not (reset == "all" or isinstance(reset, list)):
                raise ValueError("settings and metadata must be objects")
            if (b.get("settings") or {}).get("backup_dir"):
                BK.check_folder(str(b["settings"]["backup_dir"]))
            PREFS.change(b.get("settings") or {}, reset)
        return self._json({"defaults": DEFAULTS, "global": PREFS.load()})

    def _g_shutdown(self, method: str, seg: list[str], q: dict):
        """POST closes the program (like Ctrl+C), GET says how far that is."""
        if method == "POST":
            REMOTE.closing = True                                        # the phone says "jbs is closing" instead of waiting
            return self._json(CLOSE.begin(shutdown_steps(), self.server.shutdown), 202)
        running = any(j["state"] == "running" for j in list(JOBS.items.values()))
        return self._json({**CLOSE.state, "scan": bool(ENGINE and ENGINE.running), "job": running})

    def _g_places(self, method: str, seg: list[str], q: dict):
        if len(seg) > 1 and seg[1] == "plan":
            return self._disk_plan(method)
        if method == "POST":
            b = self._body()
            action, path = b.get("action"), str(b.get("path", "")).strip()
            if action not in ("add", "use", "remove", "default", "finished", "work"):
                raise ValueError("action: add | use | remove | default | finished | work")
            if action in ("use", "default", "finished", "work") and path:
                path = str(PL.adopt(path))
            {"add": PL.add, "use": PL.adopt, "remove": PL.remove, "default": PL.set_default, "finished": PL.set_finished, "work": PL.set_work}[action](path)
        elif len(seg) > 1 and seg[1] == "found":                  # connected drives that could take books
            return self._json(PL.found())
        elif len(seg) > 1 and seg[1] == "suggest":                # the list behind the field that chooses a folder
            now = PREFS.load()
            if (q.get("use") or [""])[0] == "backup":              # whole drives and folders used before; books themselves lie elsewhere
                typed = (q.get("q") or [""])[0]
                rows = BK.drives() + [f for f in PL.suggest(typed, [now[k] for k in ("backup_dir", "export_dir") if now.get(k)]) if f["why"] in ("used", "folder")]
                return self._json([f for i, f in enumerate(rows) if f["path"] not in {r["path"] for r in rows[:i]}])
            return self._json(PL.suggest((q.get("q") or [""])[0], [now[k] for k in ("export_dir", "backup_dir") if now.get(k)]))
        return self._json(PL.table())

    PLAN: dict = {}                                 # the last measurement of the disks
    PLAN_AT = ""                                    # the disk that is being measured, "" = none

    def _disk_plan(self, method: str):
        """Which disk for what (core/diskplan.py). GET: the disks and the choice as it stands; POST {action: "measure", paths}: measures them and proposes;
        {action: "apply", move: bool}: sets what was proposed for all books, and with `move` the work files and finished files of the books that are there go too."""
        if method == "GET":
            return self._json({"disks": DP.disks(), "now": DP.now(), "at": Handler.PLAN_AT})
        if self.headers.get("X-JBS") != "1":
            return self._err(403, "not from the program's own page")
        b = self._body()
        if b.get("action") == "measure":
            if Handler.PLAN_AT or (ENGINE is not None and ENGINE.running) or any(j["state"] == "running" for j in list(JOBS.items.values())):
                raise ValueError("The disks can be measured when no scan and no task is running")
            try:
                Handler.PLAN_AT = "-"
                out = DP.run([str(x) for x in b.get("paths") or []], lambda name: setattr(Handler, "PLAN_AT", name))
            finally:
                Handler.PLAN_AT = ""
            Handler.PLAN = out
            return self._json(out)
        if b.get("action") != "apply" or not Handler.PLAN:
            raise ValueError("action: measure | apply (after a measurement)")
        if ENGINE is not None and ENGINE.running:
            raise ValueError("The project is busy (scanning or a job is running) - clean up when it is finished")
        plan, Handler.PLAN = Handler.PLAN, {}
        DP.apply(plan["best"])
        jobs = [JOBS.create(m["name"], "move", {k: m.get(k) for k in ("work", "finished")}) for m in (plan["moves"] if b.get("move") else [])]
        return self._json({"now": DP.now(), "jobs": jobs}, 202 if jobs else 200)

    def _g_backup(self, method: str, seg: list[str], q: dict):
        """The backups of all books. GET: every book, every place, books that are only there. POST {action: "all"}: bring them up to date now;
        {action: "restore", place, book, state, back?}: bring a state back, beside the present book or in its place; {action: "verify", place, book}."""
        if method == "GET":
            return self._json(BK.overview())
        if self.headers.get("X-JBS") != "1":
            return self._err(403, "not from the program's own page")
        b = self._body()
        if b.get("action") == "all":
            ov = BK.overview()
            return self._json([JOBS.create(x["name"], "backup", {}) for x in ov["books"] if x["ok"]], 202)
        t = BK.locate(str(b.get("place") or ""))
        home = Path(t["shelf"]) / Path(str(b.get("book") or "?")).name
        if not t["ok"] or not home.is_dir():
            raise ValueError(f"The backup folder is not connected: {b.get('place')}")
        if b.get("action") == "verify":
            return self._json(JOBS.create(home.name, "verify", {"home": str(home)}), 202)
        if b.get("action") != "restore" or not any(s["id"] == b.get("state") for s in BK.states(home)):
            raise ValueError("This state is not in the backup any more")
        if ENGINE is not None and ENGINE.running:
            raise ValueError("The project is busy (scanning or a job is running) - clean up when it is finished")
        return self._json(JOBS.create(home.name, "restore", {"home": str(home), "state": b["state"], "back": bool(b.get("back"))}), 202)

    def _p_backup(self, p: Project, method: str, seg: list[str], q: dict):
        """The states of this book in its backup (from the drive, or as remembered while that is away)."""
        folder = str(p.setting("backup_dir") or "").strip()
        t, home = BK.locate(folder) if folder else None, BK.home_of(p)
        note = BK._notes().get("books", {}).get(str(p.root), {})
        return self._json({"place": t, "book": home.name if home else "", "states": BK.states(home) if home else note.get("states") or [] if note.get("place") == folder else [],
                           "checked": note.get("checked") if note.get("place") == folder else None, "failed": (note.get("failed") or {}).get("why", ""),
                           "same_disk": bool(t and t["ok"]) and BK._same_disk(p.root, Path(t["shelf"]))})

    def _g_volumes(self, method: str, seg: list[str], q: dict):
        """The disks of all folders that were set, with their free space; ?project=<name> marks the disk that book lies on."""
        if method != "GET":
            raise KeyError("Unknown endpoint")
        name = (q.get("project") or [""])[0]
        if name:
            p = open_project(name)
            try:
                book, setting = p.root, p.settings()
            finally:
                p.db.close()
        else:
            book, setting = None, PREFS.base()
        return self._json(PL.volumes(book, {k: str(setting.get(k + "_dir") or "").strip() for k in ("export", "backup")}))

    def _g_sample(self, method: str, seg: list[str], q: dict):
        if method == "POST":
            p = SM.create()
            info = project_info(p)
            p.db.close()
            return self._json(info, 201)
        raise KeyError("Unknown endpoint")

    def _g_remote(self, method: str, seg: list[str], q: dict):
        """The phone as a remote control (beta). GET: whether it is on, the address, the code and the phones that are connected. POST {on: true|false}: switch it (off also
        logs every phone out); {action: "disconnect", device?}: log one phone (or all) out; {action: "new_code"}: a new code, all phones are logged out."""
        if method == "GET":
            return self._json(REMOTE.status())
        if method == "POST":
            if self.headers.get("X-JBS") != "1":
                return self._err(403, "This request has to come from the program's own page")
            b = self._body()
            action = b.get("action")
            if action == "disconnect":                                   # one phone by its id, or all of them
                REMOTE.disconnect(str(b["device"]) if b.get("device") else None)
                return self._json(REMOTE.status())
            if action == "new_code":
                return self._json(REMOTE.new_code())
            if action == "sync":                                         # the page of this computer: what it shows, and the requests of the phone
                return self._json(REMOTE.sync(b.get("context") if isinstance(b.get("context"), dict) else None, int(b.get("after") or 0)))
            on = bool(b.get("on"))
            try:
                return self._json(REMOTE.start() if on else REMOTE.stop())
            except OSError as e:
                raise ValueError(f"The Companion could not start (port {REMOTE.port}): {e}") from None
        raise KeyError("Unknown endpoint")

    def _g_report(self, method: str, seg: list[str], q: dict):
        if method == "POST":
            name = (q.get("project") or [""])[0]
            return self._json({"path": str(RP.build(Project.open(name) if name else None))})
        raise KeyError("Unknown endpoint")

    def _g_regions(self, method: str, seg: list[str], q: dict):
        """The places whose documents can be read (core/regions.py), with the language data they need and whether Tesseract has it."""
        from ..core import regions as RG
        have = set(RG.installed_langs())
        out = []
        for r in RG.describe((q.get("lang") or ["en"])[0]):
            r["missing"] = [x for x in r["languages"] if have and x not in have]
            out.append(r)
        return self._json(out)

    def _g_profiles(self, method: str, seg: list[str], q: dict):
        if method == "GET":
            return self._json(PR.describe((q.get("lang") or ["en"])[0]))
        raise KeyError("Unknown endpoint")

    def _g_health(self, method: str, seg: list[str], q: dict):
        if method == "GET":
            return self._json(system_check())
        raise KeyError("Unknown endpoint")

    def _g_components(self, method: str, seg: list[str], q: dict):
        """What the program can use and what is there. POST /components/<id>/install: a Python package of the fixed list."""
        if method == "GET":
            return self._json(COMP.status())
        if method == "POST" and len(seg) == 3 and seg[2] == "install":
            if self.headers.get("X-JBS") != "1":          # a form on a foreign site cannot set this header
                return self._err(403, "not from the program's own page")
            return self._json(COMP.install(seg[1]), 202)
        raise KeyError("Unknown endpoint")

    def _g_langdata(self, method: str, seg: list[str], q: dict):
        """Language data of the text recognition. GET: the list; POST /langdata/<pack>/get: load one pack from the project's GitHub page (only on this click)."""
        from ..core import langdata as LD
        if method == "GET":
            return self._json(LD.status())
        if method == "POST" and len(seg) == 3 and seg[2] == "get":
            if self.headers.get("X-JBS") != "1":
                return self._err(403, "not from the program's own page")
            try:
                return self._json(LD.get(seg[1]), 202)
            except ValueError as e:
                return self._err(400, str(e))
        raise KeyError("Unknown endpoint")

    def _g_labels(self, method: str, seg: list[str], q: dict):
        """The sheet of shelf labels for all books."""
        books = []
        for path in Project.list_all():
            p = Project(path)
            try:
                books.append({"name": p.name, **{k: p.get_meta(k) for k in ("title", "author", "editor", "year", "isbn")}})
            finally:
                p.db.close()
        with tempfile.TemporaryDirectory() as tmp:
            data = LAB.sheet(books, Path(tmp) / "labels.pdf").read_bytes()
        return self._send(200, data, "application/pdf")

    def _g_away(self, method: str, seg: list[str], q: dict):
        return self._json(AWAY.books())

    def _g_projects(self, method: str, seg: list[str], q: dict):
        if len(seg) == 1:
            if method == "GET":
                def row(path) -> dict:
                    p = Project(path)
                    try:
                        return {**p.summary(), "folder": str(p.root.parent), "size_mb": STORAGE.total_soon(p.root)}
                    finally:
                        p.db.close()
                rows = QUICK.side_by_side(row, list(Project.list_all()))
                AWAY.keep(rows)
                return self._json(rows)
            if method == "POST":
                b = self._body()
                name = (b.get("name") or "").strip()
                if not name:
                    raise ValueError("Name missing")
                layout = b.get("layout") if b.get("layout") in ("double", "single") else "double"
                base = None                                        # without a wish: the folder for new books
                if b.get("folder") and not PL.find(slugify(name)):
                    base = PL.adopt(str(b["folder"]))              # only a folder of the list, and only one that is connected
                p = Project.create(name, base, layout=layout)
                if b.get("like"):                                                    # the next book like an earlier one
                    try:
                        model = open_project(str(b["like"]))
                    except KeyError:
                        p.db.close()
                        raise ValueError("The book to take the settings from does not exist") from None
                    try:
                        p.copy_setup_from(model)
                    finally:
                        model.db.close()
                elif b.get("profile"):
                    try:
                        PR.apply(p, str(b["profile"]))
                    except KeyError as e:
                        p.db.close()
                        raise ValueError(str(e).strip("'\"")) from None
                if isinstance(b.get("regions"), list) and b["regions"]:        # the places whose documents this project reads: the languages follow
                    from ..core import regions as RG
                    ids = [str(x) for x in b["regions"] if str(x) in RG.all_regions()]
                    if ids:
                        p.set_setting("doc_regions", ids)
                        p.set_setting("ocr_langs", RG.ocr_langs(ids))
                if b.get("profile") in ("bulk", "document") and not b.get("like"):
                    p.set_meta("details", "document")
                for k in META_KEYS:
                    if b.get(k):
                        p.set_meta(k, BIB.checked(k, str(b[k])[:500]))
                p.write_json_mirror()
                info = project_info(p)
                p.db.close()
                return self._json(info, 201)
        else:
            p = open_project(unquote(seg[1]))
            try:
                return self._project_api(p, method, seg[2:], q)
            finally:
                try:
                    p.db.close()
                except Exception:  # noqa: BLE001
                    swallowed("server._api")
        raise KeyError("Unknown endpoint")

    def _g_search(self, method: str, seg: list[str], q: dict):
        if method == "GET":
            return self._json(cite_hits(one_per_book(search((q.get("q") or [""])[0], limit=int((q.get("limit") or ["100"])[0])))))
        raise KeyError("Unknown endpoint")

    def _g_scan(self, method: str, seg: list[str], q: dict):
        return self._scan_api(method, seg[1:])

    def _g_cameras(self, method: str, seg: list[str], q: dict):
        if method == "GET":
            return self._json([n for n in list_video_devices() if not n.startswith("Capture screen")])
        raise KeyError("Unknown endpoint")

    def _g_background(self, method: str, seg: list[str], q: dict):
        if method == "POST":
            BG.pause(bool(self._body().get("paused")))
        return self._json(BG.status())

    def _g_camera(self, method: str, seg: list[str], q: dict):
        if seg[1] == "snapshot.jpg":
            cam = HUB.acquire()
            try:
                f, _, _ = cam.latest()
                ok, buf = cv2.imencode(".jpg", cv2.resize(f, (1280, int(f.shape[0] * 1280 / f.shape[1]))), [cv2.IMWRITE_JPEG_QUALITY, 80])
                return self._send(200, buf.tobytes(), "image/jpeg")
            finally:
                HUB.release()
        if seg[1] == "test" and method == "POST":
            return self._json(camera_test())
        if seg[1] == "stream":
            return self._mjpeg((q.get("v") or [""])[0], plain=bool(q.get("plain")))
        if seg[1] == "status":
            return self._json({"active": HUB.active, "error": HUB.error})
        if seg[1] == "overlay":
            viewer = (q.get("v") or [""])[0]
            if viewer in VIEWERS:
                VIEWERS[viewer] = time.time()
        if seg[1] == "rest" and method == "POST":       # the page no longer shows the preview
            VIEWERS.pop(str(self._body().get("v", "")), None)
            return self._json({"active": HUB.active})
        if seg[1] == "overlay":
            if method == "POST":
                b = self._body()
                for k in ("book", "objects", "spine"):
                    if k in b:
                        HUB.overlay.cfg[k] = bool(b[k])
                if b.get("lies") in ("double", "single", "cover", "spine"):
                    HUB.overlay.cfg["lies"] = b["lies"]
                if b.get("style") in STYLES:
                    HUB.overlay.cfg["style"] = b["style"]
            ov = HUB.overlay.data
            fresh = time.time() - ov.get("t", 0) < 10
            return self._json({"config": HUB.overlay.cfg, "light": ov.get("light") if fresh else None, "objects": len(ov.get("objects") or []),
                               "object_frac": ov.get("object_frac"), "compute_ms": HUB.overlay.busy_ms,
                               "motion": round(HUB.overlay.motion_avg, 2) if fresh else None})
        raise KeyError("Unknown endpoint")

    def _g_jobs(self, method: str, seg: list[str], q: dict):
        if method == "GET" and len(seg) == 2 and seg[1] == "candidates":              # every book with what its files lack, for the line
            return self._json(CANDIDATES_ONCE())
        if method == "GET" and len(seg) == 2 and seg[1] == "live":                     # the same list the event stream carries, for a browser that missed an event
            return self._json([j for j in list(JOBS.items.values()) if j["state"] in ("queued", "running", "interrupted") or (j["ended"] and time.time() - j["ended"] < FINISHED_SHOWN)])
        if method == "GET" and len(seg) == 2 and seg[1] == "history":                  # what ran since jbs started, newest first (the finished view of the queue)
            rows = [j for j in list(JOBS.items.values()) if j["state"] in ("done", "error", "cancelled")]
            rows.sort(key=lambda j: j.get("ended") or 0, reverse=True)
            keep = ("id", "project", "kind", "params", "state", "started", "ended", "worked", "error")
            out = []
            for j in rows[:80]:
                r = {k: j.get(k) for k in keep}
                summary = (j.get("result") or {}).get("summary") if isinstance(j.get("result"), dict) else None
                r["summary"] = summary if isinstance(summary, dict) else None
                r["left_out"] = j["result"].get("left_out") if isinstance(j.get("result"), dict) else None
                out.append(r)
            return self._json(out)
        if method == "POST" and len(seg) == 2 and seg[1] == "batch":                  # several books one after another
            b = self._body()
            kind = b.get("kind") or "export"
            if kind not in ("process", "check", "export", "repair"):
                raise ValueError("kind: process | check | export | repair")
            names = [str(n) for n in (b.get("projects") or [])]
            if not names:
                raise ValueError("Choose at least one book")
            out = []
            for name in names:
                p = open_project(name)                                                 # unknown names stop before anything is queued
                p.db.close()
                RAW.need(p.root)
            for name in names:
                out.append(JOBS.create(name, kind, {k: b.get(k) for k in JOB_PARAMS if k in ("only", "variants", "ocr", "force", "redo_ocr", "vitrine")}))
            return self._json(out, 202)
        if method == "POST" and len(seg) == 3 and seg[2] == "move":
            return self._json(JOBS.move(seg[1], str(self._body().get("to"))))
        if method == "POST" and len(seg) == 3 and seg[2] == "defer":                     # stop this one and put it behind the next in the line: what is finished is kept, it goes on from there
            return self._json(JOBS.defer(seg[1]))
        if method == "POST" and len(seg) == 2 and seg[1] in ("resume", "dismiss"):      # the work that was left unfinished at the last end
            ids = self._body().get("ids")
            if seg[1] == "resume":
                return self._json(JOBS.resume(ids))
            JOBS.dismiss(ids)
            return self._json({"ok": True})
        if method == "POST" and len(seg) == 3 and seg[2] == "cancel":
            job = JOBS.items[seg[1]]
            if job["state"] in ("queued", "running"):
                job["cancel"] = True
                if job["state"] == "running":
                    def stuck(j=job):                         # the stop is checked at every report; if none comes, the log shows where the job sits
                        if j["state"] == "running":
                            FL.stacks(f"cancel not honoured after 15 s: {j['kind']} {j['project']} at '{j.get('stage')}'")
                            TL.say("warn", j["kind"], j["project"], "still stopping after 15 s: waiting for the current step to end")
                            j["stop_slow"] = True
                    threading.Timer(15, stuck).start()
                if job["state"] == "queued":                # it has not begun: nothing to wait for
                    job.update(state="cancelled", ended=time.time())
                    JOBS._persist()
            return self._json(job)
        if method == "POST" and len(seg) == 3 and seg[2] in ("pause", "resume"):
            job = JOBS.items[seg[1]]
            if job["state"] in ("queued", "running"):
                job["paused"] = seg[2] == "pause"
            return self._json(job)
        if len(seg) == 1:
            return self._json(sorted(list(JOBS.items.values()), key=lambda j: j["started"], reverse=True)[:30])
        return self._json(JOBS.items[seg[1]])

    def _g_terminal(self, method: str, seg: list[str], q: dict):
        """What the terminal of jbs shows, after the number the page saw last (the page mirrors it, read-only)."""
        if method == "GET":
            return self._json(TL.RING.since(int((q.get("since") or ["0"])[0] or 0)))
        raise KeyError("Unknown endpoint")

    def _g_events(self, method: str, seg: list[str], q: dict):
        if method == "GET":
            JOBS.look = (q.get("look") or [JOBS.look])[0]
            return self._sse()
        raise KeyError("Unknown endpoint")

    P_ROUTES = {"bin": "_p_bin", "storage": "_p_storage", "places": "_p_places", "backup": "_p_backup", "rawgone": "_p_rawgone", "repair": "_p_repair", "survey": "_p_survey", "documents": "_p_documents", "pages": "_p_pages",
           "restore": "_p_restore", "trash": "_p_trash", "timeline": "_p_timeline", "issues": "_p_issues", "advice": "_p_advice", "handover": "_p_handover", "renew": "_p_renew",
           "acceptance": "_p_acceptance",
                "refused": "_p_refused",
                "read": "_p_read", "reading": "_p_reading", "pack": "_p_pack", "gaps": "_p_gaps", "same": "_p_same", "toc": "_p_toc", "import":         "_p_import", "jobs": "_p_jobs", "images": "_p_images",
                "profile": "_p_profile",
                "text": "_p_text", "notes": "_p_notes", "cleanup": "_p_cleanup", "coach": "_p_coach", "science": "_p_science", "perf": "_p_perf", "links": "_p_links", "figures": "_p_figures", "tables": "_p_tables", "formulas": "_p_formulas",
                "bibliography": "_p_bibliography",
                "preflight": "_p_preflight", "fsck": "_p_fsck",
                "evenness": "_p_evenness",
                "scans": "_p_scans",
                "outline": "_p_outline", "headings": "_p_headings",
                "health": "_p_health", "precision": "_p_precision", "selfcheck": "_p_selfcheck", "find": "_p_find", "hits": "_p_find", "chapters": "_p_chapters", "files": "_p_files", "reveal": "_p_reveal", "hit": "_p_hit", "marks": "_p_marks"}

    def _p_hit(self, p: Project, method: str, seg: list[str], q: dict):
        """GET hit?n=<page of the export, from 0>&q=<words>: a picture of the place."""
        pages, n = p.pages(), int((q.get("n") or ["0"])[0])
        data = hit_picture(p.root, pages[n].key, (q.get("q") or [""])[0]) if method == "GET" and 0 <= n < len(pages) else None
        if data is None:
            raise KeyError("no picture")
        return self._send(200, data, "image/jpeg")

    def _p_marks(self, p: Project, method: str, seg: list[str], q: dict):
        f = FIN.folder(p.root) / f"{p.name}_marks.json"
        return self._json(json.loads(f.read_text(encoding="utf-8")) if f.is_file() else [])

    def _project_api(self, p: Project, method: str, seg: list[str], q: dict):
        """Routes below /api/projects/<name>: project settings, page actions, trash/restore, findings, advice and more.

        The handle `p` is opened and closed by the caller. Input is validated completely before anything is written.
        """
        if method != "GET":
            TOUCHED[p.name] = time.time()
        if not seg:
            if method == "GET":
                return self._json(project_info(p))
            if method == "PATCH":
                b = self._body()
                settings, meta = b.get("settings") or {}, b.get("metadata") or {}
                if isinstance(settings, dict) and settings.get("backup_dir"):
                    BK.check_folder(str(settings["backup_dir"]))
                reset = b.get("reset") or []
                if reset != "all" and not (isinstance(reset, list) and all(isinstance(k, str) for k in reset)):
                    raise ValueError("reset: a list of settings, or all")
                if not isinstance(settings, dict) or not isinstance(meta, dict):
                    raise ValueError("settings and metadata must be objects")
                checked = {k: validate_setting(k, v) for k, v in settings.items()}      # validate everything before saving anything
                p.reset_settings(reset)
                for k, v in checked.items():
                    p.set_setting(k, v)
                label = meta.pop("scan_label", None)                                   # the name of this scan: its own, not shared
                if label is not None:
                    BOOKSCANS.rename_scan(p, str(label))
                if any(k not in META_KEYS for k in meta):
                    raise ValueError(f"Unknown metadata field: {next(k for k in meta if k not in META_KEYS)}")
                meta = {k: BIB.checked(k, str(v)[:2000 if k in PEOPLE or k == "note" else 500]) for k, v in meta.items()}       # all checked before any is stored
                for k, v in meta.items():
                    p.set_meta(k, v)
                BOOKSCANS.share_details(p, meta)                                              # title, author ... are the book's: its other scans get them too
                came = b.get("from") if isinstance(b.get("from"), dict) else {}
                if meta:
                    BIB.note_sources(p, {k: {"value": meta[k], "scan": int(h.get("scan", 0)), "page": int(h.get("page", 0)), "how": str(h.get("how", ""))[:40]}
                                         for k, h in came.items() if k in meta and isinstance(h, dict)})
                p.write_json_mirror()
                return self._json(project_info(p))
            if method == "DELETE":
                raise ValueError("Projects are not deleted via the API (remove the folder manually)")
        what = seg[0]
        if method != "GET" and what not in ("jobs", "bin"):        # nothing is changed, and above all nothing blacked out, while a part of the book is out of reach
            WORK.need(p.root)
            if what not in ("cleanup", "rawgone", "notes"):
                RAW.need(p.root)
        handler = self.P_ROUTES.get(what)
        if handler is None:
            raise KeyError("Unknown endpoint")
        return getattr(self, handler)(p, method, seg, q)

    def _burn(self, p: Project, pos: int, b: dict):
        busy = (ENGINE is not None and ENGINE.running and ENGINE.p.name == p.name) \
            or job_busy(p.name)
        if busy:
            raise ValueError("The project is busy (scanning or a job is running) - black out when it is finished")
        if b.get("step") == "look":
            plan = BURN.plan(p, pos)
            token = secrets.token_hex(16)
            BURNS.clear()
            BURNS[token] = (p.name, plan, time.time())
            return self._json({"token": token, "burn": plan["burn"], "destroy": plan["destroy"]})
        held = BURNS.get(str(b.get("token")))
        if b.get("step") != "apply" or b.get("confirm") is not True or not held or held[0] != p.name or time.time() - held[2] > 900:
            raise ValueError("Look at what will be blacked out first, then confirm it")
        with BG.step_aside("The project is busy (scanning or a job is running) - black out when it is finished"):           # the background worker must not make anything from the old pictures meanwhile
            done = BURN.apply(p, pos, held[1], b.get("extra") or {})
        BURNS.clear()
        return self._json(done)

    def _p_same(self, p: Project, method: str, seg: list[str], q: dict):
        """The same thing elsewhere in the book: POST {key, rect} or {text} starts a look, GET same/<id> tells what was found, same/<id>/picture?n= shows a
        place (without n: what was marked), POST same/<id>/look also looks for the picture, same/<id>/apply {n: [...]} blacks out
        ({as: "erase"}: rubs out on the finished pages), same/<id>/undo takes it back."""
        if len(seg) == 1 and method == "POST":
            b = self._body()
            rect, key, text = b.get("rect"), str(b.get("key") or ""), str(b.get("text") or "")[:4000]
            if rect is not None:
                rect = [min(1.0, max(0.0, float(v))) for v in rect]
                if len(rect) != 4 or rect[2] <= rect[0] or rect[3] <= rect[1] or not any(pg.key == key for pg in p.pages()):
                    raise ValueError("Not an area")
                if b.get("space") == "render":                  # marked on the finished page: the search works on the straightened one
                    sx, sy, ox, oy = self._render_map(p, [key]).get(key) or (1, 1, 0, 0)
                    rect = [min(1.0, max(0.0, v)) for v in ((rect[0] - ox) / sx, (rect[1] - oy) / sy, (rect[2] - ox) / sx, (rect[3] - oy) / sy)]
                    if rect[2] <= rect[0] or rect[3] <= rect[1]:
                        raise ValueError("Not an area")
            return self._json(SAMESPOT.begin(p, key=key, rect=rect, text=text, pictures=bool(b.get("pictures"))).report())
        if len(seg) == 1 and method == "DELETE":
            SAMESPOT.forget(p)
            return self._json({"ok": True})
        if len(seg) < 2:
            raise KeyError("Unknown endpoint")
        s, act = SAMESPOT.get(p, seg[1]), seg[2] if len(seg) > 2 else ""
        if method == "GET":
            if act == "picture":
                n = (q.get("n") or [""])[0]
                return self._send(200, s.picture(int(n) if n else None), "image/jpeg")
            return self._json(s.report())
        if act == "look":
            s.look_for_picture()
            return self._json(s.report())
        if act not in ("apply", "undo"):
            raise KeyError("Unknown endpoint")
        body = self._body()
        numbers = [int(n) for n in body.get("n") or []] if act == "apply" else []
        with BG.step_aside("The project is busy (scanning or a job is running) - black out when it is finished"):
            if act == "undo":
                return self._json(s.take_back(p))
            if body.get("as") == "erase":
                return self._json(s.rub_out(p, numbers, self._render_map(p, [h["key"] for h in s.hits])))
            out = str(p.setting("export_dir") or "")
            return self._json(s.black_out(p, numbers, lambda pg, areas: CLEARED.purge(p.root, p.name, pg.key, areas, pg.file, out)))

    def _p_repair(self, p: Project, method: str, seg: list[str], q: dict):
        """Check and repair: GET plan (changes nothing), POST apply {ids | "sure"}, POST undo, POST auto (what is sure, unless "ask")."""
        act = seg[1] if len(seg) > 1 else "plan"
        if method == "GET":
            return self._json({**REPAIR.plan(p), "last": REPAIR.last_run(p), "stale": STALE.changes(p), "stale_by": STALE.by_group(p)})
        if act not in ("apply", "undo", "auto"):
            raise KeyError("Unknown endpoint")
        with BG.step_aside("The project is busy (scanning or a job is running) - repair when it is finished"):               # nothing is changed while an export or the background work reads the book
            if act == "undo":
                return self._json(REPAIR.undo_last(p))
            if act == "auto":
                return self._json(REPAIR.auto_apply(p))
            ids = self._body().get("ids")
            if ids != "sure" and not (isinstance(ids, list) and all(isinstance(x, str) for x in ids)):
                raise ValueError("Say which findings: a list of ids, or \"sure\"")
            return self._json(REPAIR.apply(p, ids))

    def _p_documents(self, p: Project, method: str, seg: list[str], q: dict):
        """Many documents in one project (capture/bulk.py): GET the list; POST finish (closes the document in hand, pauses the scan for the name),
        POST suggest {index}, POST name {index, name, resume}."""
        from ..capture import bulk
        act = seg[1] if len(seg) > 1 else ""
        if method == "GET" and not act:
            docs = bulk.documents(p, full=q.get("full", ["0"])[0] == "1")
            try:                                                   # what the last export read from each document (total, date, check of the sums)
                read = {r["document"]: r for r in json.loads((p.root / "cache" / "documents_fields.json").read_text(encoding="utf-8"))}
                for d in docs:
                    d["read"] = {k: v for k, v in (read.get(d["index"]) or {}).items() if k in ("date", "type", "sender", "total", "currency", "check")}
            except (OSError, ValueError):
                pass
            return self._json({"documents": docs, "template": str(p.setting("doc_name_template")),
                               "bulk": bool(p.setting("bulk_documents")), "next_new": bool(p.get_meta("doc_next"))})
        if method != "POST":
            raise KeyError("Unknown endpoint")
        eng = ENGINE if ENGINE is not None and ENGINE.running and ENGINE.p.name == p.name else None
        if act == "finish":
            docs = bulk.documents(p)
            if not docs:
                raise ValueError("Nothing is scanned yet")
            last = docs[-1]
            if p.get_meta("doc_next"):                          # the document in hand was already closed: nothing new has been scanned since
                raise ValueError("The last document is already finished - scan its first page first")
            if eng is not None:
                eng.new_document(True)
                if not eng.paused:
                    eng.pause(True)
                    eng.paused_for_name = True
            else:
                p.set_meta("doc_next", "1")
            taken = {d["name"] for d in docs}
            return self._json({"document": last, "default": bulk.default_name(last["index"], taken), "paused": eng is not None})
        b = self._body()
        index = int(b.get("index") or 0)
        if act in ("shift", "merge", "split"):
            with BG.step_aside("The project is busy (a job is running) - try again when it is finished"):
                if act == "shift":
                    bulk.shift(p, index, str(b.get("edge") or ""))
                elif act == "merge":
                    bulk.merge_previous(p, index)
                else:
                    bulk.split_at(p, int(b.get("position") or 0))
            return self._json({"documents": bulk.documents(p, full=True)})
        if act == "suggest":
            return self._json(bulk.reading(p, index, str(b.get("region") or "") or None, str(b.get("kind") or "") or None))
        if act == "name":
            d = bulk.set_name(p, index, str(b.get("name") or "")) if (b.get("name") or b.get("clear")) else next((x for x in bulk.documents(p) if x["index"] == index), {})
            if "kind" in b:
                bulk.set_type(p, index, str(b.get("kind") or ""))
            if b.get("name"):
                bulk.learn(p, index, d.get("name") or "")          # the next document of this sender is named the same way at once
            if b.get("resume") and eng is not None and getattr(eng, "paused_for_name", False):
                eng.paused_for_name = False
                eng.pause(False)
            return self._json({"document": d})
        raise KeyError("Unknown endpoint")

    def _p_survey(self, p: Project, method: str, seg: list[str], q: dict):
        """The survey of the shots (capture/survey.py): GET the map of the last run, POST looks again and settles, POST undo {key} takes one group back."""
        from ..capture import survey as SV
        if method == "GET":
            data = SV._load(p)
            at = {}
            for i, pg in enumerate(p.pages(), 1):
                at.setdefault(pg.capture_id, i)
            for g in data.get("groups", []):
                g["position"] = at.get(g.get("keep"))
            from ..core import autofix as AF
            data["notes"] = AF.summary(p.root)             # what was settled without a question
            return self._json(data)
        if method != "POST" or (len(seg) > 1 and seg[1] != "undo"):
            raise KeyError("Unknown endpoint")
        with BG.step_aside("The project is busy (scanning or a job is running) - try again when it is finished"):
            if len(seg) > 1:
                return self._json(SV.undo(p, str(self._body().get("key") or "")))
            return self._json(SV.run(p))

    def _p_pages(self, p: Project, method: str, seg: list[str], q: dict):
        if len(seg) == 1 and method == "GET":
            return self._json(pages_json(p))
        if seg[1] == "labels" and method == "GET":      # the printed numbers read so far on some pages (from their text), for the strip of the last captures
            return self._json(quick_labels(p, [k for k in (q.get("keys") or [""])[0].split(",") if re.fullmatch(r"s\d{6}_[A-Z]", k)][:40]))
        if seg[1] == "sort" and method == "POST":      # by printed page numbers; {apply: false} only says how many would move
            return self._json(p.sort_by_numbers(bool(self._body().get("apply"))))
        pos = int(seg[1])
        act = seg[2] if len(seg) > 2 else ""
        pages = p.pages()
        if not 1 <= pos <= len(pages):
            raise IndexError(f"Position {pos} does not exist (1..{len(pages)})")
        pg = pages[pos - 1]
        b = self._body() if method == "POST" else {}
        if act == "label":
            ov = dict(pg.overrides)
            v = str(b.get("label", "")).strip()
            if v in ("", "auto", "-"):
                ov.pop("label", None)
            else:
                ov["label"] = v
            p.update_page(pg.id, overrides=ov)
        elif act == "type":
            ov = dict(pg.overrides)
            t = b.get("type", "auto")
            if t not in ("text", "image", "blank", "chapter", "mixed", "toc", "auto"):
                raise ValueError("Invalid type")
            ov.pop("ptype", None) if t == "auto" else ov.__setitem__("ptype", t)
            p.update_page(pg.id, overrides=ov)
        elif act == "order":                         # the reading order of the paragraphs, set in the Regions view
            ov = dict(pg.overrides)
            order = [int(x) for x in (b.get("order") or [])][:500]
            ov.pop("order", None) if not order else ov.__setitem__("order", order)
            p.update_page(pg.id, overrides=ov)
        elif act == "mark":                          # sorting through the pages: keep / retake / none (does not touch the processing)
            v = str(b.get("value", "none"))
            if v not in ("keep", "retake", "none"):
                raise ValueError("Invalid mark")
            ov = dict(pg.overrides)
            ov.pop("mark", None) if v == "none" else ov.__setitem__("mark", v)
            p.update_page(pg.id, overrides=ov)
        elif act == "retype":                        # a word or words set into the picture: {index, text, mode: glyphs|font, font?}; {remove: i} takes one back
            ov = dict(pg.overrides)
            zones = list(ov.get("retype") or [])
            if "remove" in b:
                zones = [z for i, z in enumerate(zones) if i != int(b["remove"])]
            else:
                text = str(b.get("text", "")).strip()
                mode = str(b.get("mode", "glyphs"))
                if not text or len(text) > 120 or mode not in ("glyphs", "font"):
                    raise ValueError("Invalid mark")
                f = p.root / "cache" / "ocr" / f"{pg.key}.hocr"
                if not f.is_file():
                    raise ValueError("The text of this page has not been read yet - export the book first.")
                h = O.parse_hocr(f)
                i = int(b["index"])
                if not 0 <= i < len(h.words):
                    raise ValueError("Not an area")
                _, _, pw, ph = h.page
                geo = self._render_map(p, [pg.key]).get(pg.key)
                if not geo:
                    raise ValueError("This page has no picture yet: process or export the book first.")
                w = h.words[i]
                rect = [geo[2] + w[2] / pw * geo[0], geo[3] + w[3] / ph * geo[1], geo[2] + w[4] / pw * geo[0], geo[3] + w[5] / ph * geo[1]]
                if pg.overrides.get("corners") or pg.overrides.get("tilt"):            # the print moved with the corners and the tilt: the box with it
                    try:
                        from ..imaging.pipeline import HAND_KEYS, retype_words
                        lay = json.loads((p.root / "cache" / "layout.json").read_text(encoding="utf-8"))
                        pl = dict(lay["place"][pg.key], **{k: pg.overrides[k] for k in HAND_KEYS if pg.overrides.get(k)})
                        moved = retype_words(p.root, pg.key, str(p.root / "cache" / "processed" / f"{pg.key}_flat.jpg"), pl, pl.get("canvas") or lay["canvas"])
                        rect = moved[i][1:5]
                    except (OSError, ValueError, KeyError, IndexError):
                        swallowed("server.retype.moved")
                z = {"rect": [round(v, 5) for v in rect], "text": text, "mode": mode, "index": i, "was": w[0]}
                if b.get("font"):
                    z["font"] = str(b["font"])
                zones = [x for x in zones if x.get("index") != i] + [z]             # one change per word: a second one replaces the first
                if " " not in text and len(text) <= 80:                              # the text layer follows the picture
                    CO.set_word(p, pg.key, i, w[0], text, words=[x[0] for x in h.words])
            ov.pop("retype", None) if not zones else ov.__setitem__("retype", zones)
            p.update_page(pg.id, overrides=ov)
        elif act == "layer":                         # the order of the areas of one kind: {kind, i, to}; the later one lies on top, the renderer works in this order
            kind = str(b.get("kind", ""))
            if kind not in ("erase", "picture", "recolor", "spots", "retype", "redact"):
                raise ValueError("Not an area")
            ov = dict(pg.overrides)
            zones = list(ov.get(kind) or [])
            i, to = int(b["i"]), int(b["to"])
            if not (0 <= i < len(zones) and 0 <= to < len(zones)):
                raise ValueError("Not an area")
            zones.insert(to, zones.pop(i))
            ov[kind] = zones
            p.update_page(pg.id, overrides=ov)
        elif act == "recolor":                       # an area in another colour: {rect, mode: ink|hue, color: "#rrggbb"}; {remove: i} takes one back
            ov = dict(pg.overrides)
            zones = list(ov.get("recolor") or [])
            if "remove" in b:
                zones = [z for i, z in enumerate(zones) if i != int(b["remove"])]
            elif b.get("rect") is None:
                zones = []
            else:
                rect = [min(1.0, max(0.0, float(v))) for v in b["rect"]]
                mode, colour = str(b.get("mode", "ink")), str(b.get("color", ""))
                if len(rect) != 4 or rect[2] <= rect[0] or rect[3] <= rect[1]:
                    raise ValueError("Not an area")
                if mode not in ("ink", "hue", "swap") or not re.fullmatch(r"#[0-9a-fA-F]{6}", colour):
                    raise ValueError("Invalid mark")
                z = {"rect": rect, "mode": mode, "color": colour.lower()}
                if mode == "swap":
                    src = str(b.get("from", ""))
                    if not re.fullmatch(r"#[0-9a-fA-F]{6}", src):
                        raise ValueError("Invalid mark")
                    z["from"] = src.lower()
                    z["tol"] = min(160, max(20, int(b.get("tol", 70))))
                zones.append(z)
            ov.pop("recolor", None) if not zones else ov.__setitem__("recolor", zones)
            p.update_page(pg.id, overrides=ov)
        elif act in ("erase", "picture", "crop", "redact"):    # zones set by hand (redact: on the dewarped page); no rect takes them back
            ov = dict(pg.overrides)
            if "remove" in b and act != "crop":       # one area of several
                left = [r for i, r in enumerate(ov.get(act) or []) if i != int(b["remove"])]
                ov.pop(act, None) if not left else ov.__setitem__(act, left)
            elif b.get("rect") is None:
                ov.pop(act, None)
            else:
                rect = [min(1.0, max(0.0, float(v))) for v in b["rect"]]
                if len(rect) != 4 or rect[2] <= rect[0] or rect[3] <= rect[1]:
                    raise ValueError("Not an area")
                ov[act] = rect if act == "crop" else (ov.get(act) or []) + [rect]
            if act == "redact" and any(r not in (ov.get("redact") or []) for r in pg.overrides.get("burned") or []):
                raise ValueError("This area is blacked out for good: it cannot be removed")
            p.update_page(pg.id, overrides=ov)
            if act == "redact" and ov.get("redact"):  # at once: nothing made before may go on showing it
                CLEARED.purge(p.root, p.name, pg.key, ov["redact"], pg.file, str(p.setting("export_dir") or ""))
        elif act == "burn":                          # black out for good, in two steps: {step: "look"}, then {step: "apply", token, confirm: true, extra}
            return self._burn(p, pos, b)
        elif act == "shots":                         # the other pictures of a burst: GET lists them (?name= shows one), POST {name} takes one
            if method == "POST":
                SHOTS.use(p, pg.capture_id, str(b.get("name", "")))
                return self._json({"ok": True})
            found, name = SHOTS.of(p.root, pg.capture_id), (q.get("name") or [""])[0]
            if not name:
                return self._json([f.name for f in found])
            f = next((f for f in found if f.name == name), None)
            if f is None:
                raise KeyError("Picture not found")
            return self._send(200, resized_jpeg(f, int((q.get("w") or ["700"])[0])), "image/jpeg")
        elif act == "bright":                        # this page lighter (1, 2) or darker (-1, -2); 0 takes it back
            v = max(-2, min(2, int(b.get("value") or 0)))
            ov = dict(pg.overrides)
            ov.__setitem__("bright", v) if v else ov.pop("bright", None)
            p.update_page(pg.id, overrides=ov)
        elif act in ("tilt", "contrast", "blackpt"):  # numbers set by hand: turned by a few degrees, the contrast, the black point; 0 takes it back
            lim = {"tilt": (-6.0, 6.0), "contrast": (-2, 2), "blackpt": (0, 60)}[act]
            v = max(lim[0], min(lim[1], float(b.get("value") or 0)))
            v = round(v, 2) if act == "tilt" else int(v)
            ov = dict(pg.overrides)
            ov.__setitem__(act, v) if v else ov.pop(act, None)
            p.update_page(pg.id, overrides=ov)
        elif act == "spots":                         # a spot painted over with the paper around it: {pts: [[x, y], ...], r} as shares of the page; {remove: i}
            ov = dict(pg.overrides)
            sp = list(ov.get("spots") or [])
            if "remove" in b:
                sp = [x for i, x in enumerate(sp) if i != int(b["remove"])]
            else:
                pts = [[min(1.0, max(0.0, float(x))), min(1.0, max(0.0, float(y)))] for x, y in (b.get("pts") or [])[:400]]
                if not pts:
                    raise ValueError("Not an area")
                sp.append({"pts": pts, "r": min(0.05, max(0.002, float(b.get("r", 0.006))))})
            ov.pop("spots", None) if not sp else ov.__setitem__("spots", sp)
            p.update_page(pg.id, overrides=ov)
        elif act == "corners":                       # the four corners of the page by hand (top left, top right, bottom right, bottom left, shares of the straightened page); null takes it back
            ov = dict(pg.overrides)
            c = b.get("points")
            if c is None:
                ov.pop("corners", None)
            else:
                c = [[min(1.0, max(0.0, float(x))), min(1.0, max(0.0, float(y)))] for x, y in c]
                if len(c) != 4:
                    raise ValueError("Not an area")
                ov["corners"] = c
            p.update_page(pg.id, overrides=ov)
        elif act == "turn":                          # this page turned by hand: 0 keeps it as it lies, "auto" decides again
            v = b.get("value")
            if v not in ("auto", 0, 90, 180, 270):
                raise ValueError("turn: auto, 0, 90, 180 or 270")
            ov = dict(pg.overrides)
            ov.pop("turn", None) if v == "auto" else ov.__setitem__("turn", v)
            p.update_page(pg.id, overrides=ov)
        elif act == "preview":                       # this one page as it will be exported, made now
            pipeline.preview_page(p, pg.key)
        elif act == "side":                          # front or back cover, said by hand: it stays
            v = str(b.get("value", ""))
            if v not in ("front", "back"):
                raise ValueError("Invalid type")
            p.update_page(pg.id, overrides={**pg.overrides, "cover_side": v, "cover_side_by": "hand"})
            COVERS.arrange(p)
            return self._json({"ok": True, "pages": pages_json(p)})
        elif act == "docstart":                      # a new document begins with this page (one PDF each on export)
            ov = dict(pg.overrides)
            ov.__setitem__("doc_start", True) if b.get("value") else ov.pop("doc_start", None)
            p.update_page(pg.id, overrides=ov)
        elif act == "mode":
            p.set_page_mode(pos, str(b.get("mode", "auto")))
            COVERS.arrange(p)
        elif act == "apply":                         # "apply to ...": take this page's mode and/or type over to others
            changed = p.apply_overrides(pos, str(b.get("scope", "following")), list(b.get("fields") or ["mode", "type"]), [int(x) for x in b.get("positions", [])])
            p.rebuild_pages_dir()
            return self._json({"ok": True, "changed": changed, "pages": pages_json(p)})
        elif act == "stitch":
            if b.get("clear"):
                p.set_stitch(None, clear_at=pos)
            else:
                p.set_stitch([pos] + [int(x) for x in b.get("positions", [])])
        elif act == "move":
            p.move_position(pos, int(b["after"]))
            p.rebuild_pages_dir()
        elif act == "delete":
            p.trash_capture(pg.capture_id) if b.get("whole_capture") else p.trash_position(pos)
            p.rebuild_pages_dir()
        else:
            raise KeyError("Unknown page action")
        if act != "preview":                         # what was done by hand, and when: kept with the project
            with open(p.root / "events.jsonl", "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"t": time.time(), "kind": "edit", "action": act, "page": pg.key}) + "\n")
        return self._json({"ok": True, "pages": pages_json(p)})

    def _p_restore(self, p: Project, method: str, seg: list[str], q: dict):
        if method == "POST":
            b = self._body()
            p.restore_page(int(b["scan"]), str(b["part"])) if b.get("part") else p.restore_capture(int(b["scan"]))
            p.rebuild_pages_dir()
            return self._json({"ok": True})
        raise KeyError("Unknown endpoint")

    def _p_trash(self, p: Project, method: str, seg: list[str], q: dict):
        if method == "GET":
            rows = p.db.execute("SELECT id, status, ts FROM captures WHERE status IN ('trash','replaced') ORDER BY ts DESC").fetchall()
            return self._json([dict(r) for r in rows])
        if method == "POST":                                 # {take: capture}: out of the bin, into its gap if it shows missing pages
            FILL.take_out(p, int(self._body()["take"]))
            return self._json(FILL.settle(p))
        raise KeyError("Unknown endpoint")

    def _p_timeline(self, p: Project, method: str, seg: list[str], q: dict):
        return self._json(session_timeline(p))

    def _p_issues(self, p: Project, method: str, seg: list[str], q: dict):
        return self._json(load_issues(p))

    def _p_gaps(self, p: Project, method: str, seg: list[str], q: dict):
        """Missing pages and the captures taken for them. POST {capture, after: page id of the gap, or null = leave at the end}."""
        body = self._body() if method == "POST" else {}
        if method == "POST" and len(seg) > 1 and seg[1] == "wanted":
            FILL.set_wanted(p, str(body.get("pages", "")))
        elif method == "POST" and body.get("numbers") is not None:
            b = body
            FILL.place_by_number(p, int(b["capture"]), str(b["numbers"]))
        elif method == "POST":
            b = body
            after = b.get("after")
            gap = None
            if after is not None:
                gap = next((g for g in FILL.gaps(p) if g["after"] == int(after)), None)
                if gap is None:
                    raise ValueError("This gap is already closed")
            FILL.place(p, int(b["capture"]), gap)
        data = FILL.settle(p)
        data["gaps"] = GOAL.only(p, data["gaps"], data["wanted"])
        if any(c["state"] == "reading" for c in data["captures"]):
            BG.watch(p.name)                               # the text of the new captures is still to be read
        if method == "POST" and not (len(seg) > 1 and seg[1] == "wanted") and p.setting("auto_check_after_scan"):
            if not any(j.get("project") == p.name and j.get("kind") == "check" and j.get("state") in ("queued", "running") for j in list(JOBS.items.values())):
                JOBS.create(p.name, "check", {"auto": True})   # a gap was filled: the findings about it must go away by themselves
        return self._json(data)

    def _p_pack(self, p: Project, method: str, seg: list[str], q: dict):
        if method != "POST":
            raise KeyError("Unknown endpoint")
        if ENGINE is not None and ENGINE.running and ENGINE.p.name == p.name:
            raise ValueError("The project is busy (scanning or a job is running) - clean up when it is finished")
        out = ARCH.pack(p)
        return self._json({"file": out.name})

    def _render_map(self, p: Project, keys: list[str]) -> dict[str, list[float]]:
        """Where a page of the finished rendering shows what the recognised text and the pictures say in shares of the straightened
        page: [sx, sy, ox, oy] with render share = o + share * s. (The text is read on the straightened page, the reader shows the
        rendering, which has the page set into the canvas of the book.) Without a layout the two are taken as the same."""
        try:
            lay = json.loads((p.root / "cache" / "layout.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        from PIL import Image
        cw, ch = lay.get("canvas") or (0, 0)
        out, cleaned = {}, CL.flat_sizes(p.root)
        for k in keys:
            pl = (lay.get("place") or {}).get(k)
            f = p.root / "cache" / "processed" / f"{k}_flat.jpg"
            if not pl:
                continue
            try:
                with Image.open(f) as im:
                    fw, fh = im.size
            except OSError:
                if k not in cleaned:
                    continue
                fw, fh = cleaned[k]
            w, h = pl.get("canvas") or (cw, ch)
            if not w or not h:
                continue
            sc = pl.get("scale", 1.0)
            out[k] = [round(fw * sc / w, 5), round(fh * pl.get("scale_y", sc) / h, 5), round(pl.get("dx", 0.0) / w, 5), round(pl.get("dy", 0.0) / h, 5)]
        return out

    @classmethod
    def _not_in_pdf(cls, p: Project, ordered: list) -> list[str]:
        """Keys of the empty pages that this PDF leaves out."""
        from ..output import emptypages
        name = unquote((cls._whole_pdf(p) or "").rsplit("/", 1)[-1])
        gone, pages = set(emptypages.missing(p, name)), p.pages()
        keys = {pages[i].key for i in gone}
        return [x.key for x in ordered if x.key in keys]

    @staticmethod
    def _whole_pdf(p: Project) -> str | None:
        """The address of the finished PDF of the whole book on this computer, for a link to one of its pages (they are in the order of the reader)."""
        folder = FIN.folder(p.root)
        return next((f.as_uri() for f in (folder / f"{p.name}_{v}.pdf" for v in ("color", "gray", "bw", "compact", "clean")) if f.is_file()), None)

    def _p_read(self, p: Project, method: str, seg: list[str], q: dict):
        """The book in reading order for the reader view, and the citation with {p} standing for the page number."""
        pages = p.pages()
        pos = {pg.id: i for i, pg in enumerate(pages, 1)}
        ordered, _ = book_order(pages)
        geo = self._render_map(p, [pg.key for pg in ordered])
        return self._json({"pages": [{"pos": pos[pg.id], "key": pg.key, "label": pg.label, "geo": geo.get(pg.key)} for pg in ordered], "marks": READING.listed(p, ordered), "pdf": self._whole_pdf(p), "pdf_without": self._not_in_pdf(p, ordered),
                           "cite": citation(p.metadata(), "{p}"), "bibtex": bibtex(p.metadata(), p.name), "lang": {"de": "de-DE", "es": "es-ES", "fr": "fr-FR", "ga": "ga-IE"}.get(
                               str(p.metadata().get("language") or "de")[:2].lower(), "en-US")})

    def _p_reading(self, p: Project, method: str, seg: list[str], q: dict):
        """The bookmarks and marked passages of the reader. GET: the list; POST {action: add | set | remove | restore, ...} (see text/reading.py): the changed one and the list."""
        done = READING.change(p, self._body()) if method == "POST" else {}
        return self._json({**done, "marks": READING.listed(p, book_order(p.pages())[0])})

    def _p_acceptance(self, p: Project, method: str, seg: list[str], q: dict):
        if method != "POST":
            raise KeyError("Unknown endpoint")
        b = self._body()
        return self._json({"file": ACC.write(p, str(b.get("name", "")), str(b.get("note", ""))).name})

    def _p_refused(self, p: Project, method: str, seg: list[str], q: dict):
        """GET: the refused pictures; GET <file>: the picture; POST {file, action: take | drop}."""
        if method == "GET" and len(seg) >= 2:
            return self._send(200, resized_jpeg(REF.path(p.root, seg[1]), int((q.get("w") or ["1400"])[0])), "image/jpeg")
        if method == "POST":
            b = self._body()
            if b.get("action") == "take":
                REF.take(p, str(b.get("file", "")))
                BG.watch(p.name)
            else:
                REF.drop(p.root, str(b.get("file", "")))
        return self._json(REF.listed(p.root))

    def _p_renew(self, p: Project, method: str, seg: list[str], q: dict):
        """What the finished files lack, about how long it takes to renew them, and the proof of the last blacking out."""
        by = STALE.by_group(p)
        behind = [g for g, items in by.items() if items]
        return self._json({"stale": STALE.changes(p), "stale_by": by, "pages": len({n for items in by.values() for c in items for n in c["positions"]}),
                           "est_s": job_estimate(p.name, "export", {"only": behind}) if behind else None,
                           "check": check_state(p), "cleared": bool(CLEARED.waiting(p.root)), "redact_check": CLEARED.record(p.root)})

    def _p_handover(self, p: Project, method: str, seg: list[str], q: dict):
        return self._json(TODO.handover(p))

    def _p_advice(self, p: Project, method: str, seg: list[str], q: dict):
        if method == "POST" and len(seg) >= 3 and seg[2] == "dismiss" and seg[1] != "scan":
            BG.dismiss(p, advice_id=int(seg[1]))
        elif method == "POST" and len(seg) >= 3 and seg[1] == "scan" and seg[2] == "dismiss":
            BG.dismiss(p, scan=int(self._body()["scan"]))
        return self._json(BG.advice(p))

    def _p_toc(self, p: Project, method: str, seg: list[str], q: dict):
        f = p.root / "cache" / "toc.json"
        found = current_toc(p, json.loads(f.read_text())) if f.exists() else {"pages": [], "entries": [], "heading": ""}
        if method == "POST":                        # {"text": lines} keeps a list made by hand, {"text": null} drops it
            text = self._body().get("text")
            TE.save(p.root, None if text is None else TE.parse(str(text)))
        if method in ("GET", "POST"):
            edits = TE.load(p.root)
            if edits is not None:                   # targets are settled again at the next export
                known = {e["title"]: e.get("target") for e in found["entries"]}
                found["entries"] = [dict(e, target=known.get(e["title"])) for e in edits]
            return self._json(dict(found, edited=edits is not None))
        raise KeyError("Unknown endpoint")

    def _p_import(self, p: Project, method: str, seg: list[str], q: dict):
        if method == "GET" and len(seg) >= 2 and seg[1] == "thumb":
            f = unquote(q.get("file", [""])[0])
            if f not in IMPORT_FILES.get(p.name, set()):
                raise KeyError("File not in the last plan")
            return self._send(200, importer.thumbnail(Path(f), 120), "image/jpeg")
        if method == "POST" and len(seg) >= 2:
            if seg[1] == "upload":                               # one picture per request, kept until the import ran
                name = Path(unquote(q.get("name", ["file"])[0])).name
                if Path(name).suffix.lower() not in importer.EXT:
                    raise ValueError("Not a picture file")
                n = int(self.headers.get("Content-Length") or 0)
                if n > 200 * 1024 * 1024:
                    raise ValueError("File too large")
                d = p.root / "cache" / "import_tmp" / (q.get("batch", ["b"])[0].replace("/", "")[:40] or "b")
                d.mkdir(parents=True, exist_ok=True)
                target = d / name
                k = 1
                while target.exists():                           # same file name from different folders
                    target = d / f"{Path(name).stem}-{k}{Path(name).suffix}"
                    k += 1
                self._body_read = True
                target.write_bytes(self.rfile.read(n))
                if q.get("mtime"):
                    os.utime(target, (float(q["mtime"][0]) / 1000, float(q["mtime"][0]) / 1000))
                return self._json({"path": str(d)})
            if seg[1] == "plan":
                b = self._body()
                if not b.get("paths"):
                    raise ValueError("Give at least one file or folder")
                pl = importer.plan(p, b["paths"], b.get("layout") or "auto", b.get("order") or "name")
                IMPORT_FILES.setdefault(p.name, set()).update(i["file"] for i in pl["items"])        # only these may be shown as thumbnails
                return self._json(pl)
        raise KeyError("Unknown endpoint")

    def _p_jobs(self, p: Project, method: str, seg: list[str], q: dict):
        if method == "POST":
            b = self._body()
            kind = b.get("kind")
            if kind == "move" and ENGINE is not None and ENGINE.running and ENGINE.p.name == p.name:
                raise ValueError("The project is busy (scanning or a job is running) - clean up when it is finished")
            if BIN.is_trashed(p.root):
                raise ValueError("The book is in the bin - take it out first")
            if kind not in ("process", "check", "export", "import", "move", "repair", "backup", "copy"):
                raise ValueError("kind: process | check | export | import | repair | backup | copy")
            if kind == "move":                                   # a wrong folder is said at once; a drive that was found gets its folder "Scans" now
                b = {**b, **{k: str(PL.adopt(str(b[k]))) for k in ("to", "finished", "work") if b.get(k)}}
                if not b.get("to") and b.get("finished") is None and b.get("work") is None:
                    raise ValueError("Say where to move the book or its finished files")
            elif kind == "copy":
                FIN.need(p.root)
                b = {**b, "to": _copy_place(b.get("to"))}
            elif kind != "backup":
                WORK.need(p.root)
                RAW.need(p.root)
            if kind == "export" and b.get("copy_to"):
                b = {**b, "copy_to": _copy_place(b["copy_to"])}
            return self._json(JOBS.create(p.name, kind, {k: b.get(k) for k in JOB_PARAMS}), 202)
        raise KeyError("Unknown endpoint")

    def _p_images(self, p: Project, method: str, seg: list[str], q: dict):
        kind, key = seg[1], seg[2]
        w = int(q.get("w", ["0"])[0]) or None
        if kind == "thumb":
            scan, _, part = key.lstrip("s").partition("_")
            big = 1200 if w and w > 360 else 360            # (two sizes only: the photo is read anew for each)
            data = side_thumb(p, int(scan), part, big) if part in ("L", "R") else thumb_for(p, int(scan), big)
            # the picture of a capture never changes (a retake gets a new number): the pages view need not fetch it again
            return self._send(200, data, "image/jpeg", {"Cache-Control": "private, max-age=3600"})
        if kind == "raw":
            row = p.db.execute("SELECT file FROM captures WHERE id=?", (int(key.lstrip("s").split("_")[0]),)).fetchone()
            if not row:
                raise KeyError("Scan not found")
            return self._send(200, resized_jpeg(p.root / row["file"], w or 1600), "image/jpeg")
        if kind == "changes":                        # the page with everything that was filled in tinted
            flat = cv2.imread(str(p.root / "cache" / "processed" / f"{key}_flat.jpg")) if (p.root / "cache" / "processed" / f"{key}_omask.png").exists() else None
            mask = cv2.imread(str(p.root / "cache" / "processed" / f"{key}_omask.png"), cv2.IMREAD_GRAYSCALE) if flat is not None else None
            if mask is None:
                raise KeyError("Image not found")
            mask = cv2.resize(mask, (flat.shape[1], flat.shape[0]), interpolation=cv2.INTER_NEAREST) > 0
            flat[mask] = (flat[mask] * 0.45 + np.array((200, 60, 230)) * 0.55).astype(np.uint8)
            if w and flat.shape[1] > w:
                flat = cv2.resize(flat, (w, int(flat.shape[0] * w / flat.shape[1])), interpolation=cv2.INTER_AREA)
            return self._send(200, cv2.imencode(".jpg", flat, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes(), "image/jpeg")
        if kind == "page":
            return self._page_picture(p.root / "cache" / "processed" / f"{key}_flat.jpg", w or 1000)
        if kind == "crop":                           # a part of the straightened page at full size (a table, a formula, a picture)
            f = p.root / "cache" / "processed" / f"{key}_flat.jpg"
            img = cv2.imread(str(f)) if re.fullmatch(r"[\w\-]+", key) else None
            try:
                x0, y0, x1, y1 = (min(1.0, max(0.0, float(v))) for v in (q.get("b", [""])[0]).split(","))
            except ValueError:
                raise ValueError("b: four shares x0,y0,x1,y1") from None
            if img is None or x1 <= x0 or y1 <= y0:
                raise KeyError("Image not found")
            h_, w_ = img.shape[:2]
            pad = int(0.006 * w_)
            part = img[max(0, int(y0 * h_) - pad): int(y1 * h_) + pad, max(0, int(x0 * w_) - pad): int(x1 * w_) + pad]
            if w and part.shape[1] > w:
                part = cv2.resize(part, (w, int(part.shape[0] * w / part.shape[1])), interpolation=cv2.INTER_AREA)
            return self._send(200, cv2.imencode(".jpg", part, [cv2.IMWRITE_JPEG_QUALITY, 92])[1].tobytes(), "image/jpeg")
        if kind == "render":
            return self._page_picture(p.root / "cache" / "render" / f"{key}_color.jpg", w or 1000)
        if kind == "preview":
            return self._send(200, resized_jpeg(p.root / "cache" / "preview" / f"{key}_color.jpg", w or 1400), "image/jpeg")
        if kind == "paper":                          # this page at one paper clean-up level, made when asked (to compare the levels)
            level = (q.get("level", [""])[0])
            if level not in ("off", "light", "normal", "strong") or not re.fullmatch(r"s\d{6}_[A-Z]", key):
                raise ValueError("level: off, light, normal or strong")
            f = pipeline.paper_preview_file(p, key, level)
            with PAPER_LOCK:                                         # one at a time: two askers for the same page would take the file from each other, and four at once take four times as long
                newest = max((x.stat().st_mtime for x in (p.root / "cache" / "layout.json", p.root / "cache" / "processed" / f"{key}_flat.jpg") if x.exists()), default=0)
                if not f.is_file() or f.stat().st_mtime < newest:
                    pipeline.preview_page(p, key, level)
            return self._send(200, resized_jpeg(f, w or 1400), "image/jpeg")
        if kind == "analysis":
            row = p.db.execute("SELECT file FROM captures WHERE id=?", (int(key.lstrip("s").split("_")[0]),)).fetchone()
            stem = Path(row["file"]).stem if row else ""
            f = p.root / "debug" / f"{stem}_geo.jpg"
            return self._send(200, resized_jpeg(f, w or 1400), "image/jpeg")
        raise KeyError("Unknown image kind")

    def _p_profile(self, p: Project, method: str, seg: list[str], q: dict):
        if method == "POST":
            try:
                return self._json({"changed": PR.apply(p, str(self._body().get("name", "")))})
            except KeyError as e:
                raise ValueError(str(e).strip("'\"")) from None
        raise KeyError("Unknown endpoint")

    def _p_text(self, p: Project, method: str, seg: list[str], q: dict):
        # words of one page with their boxes, to correct by hand
        if method == "GET" and len(seg) >= 3 and seg[2] == "words":
            pos = int(seg[1])
            pg = p.pages()[pos - 1]
            f = p.root / "cache" / "ocr" / f"{pg.key}.hocr"
            if not f.is_file():
                return self._json({"page": [1, 1], "words": [], "ready": False, "fixed": [[int(i), *w[:2]] for i, w in CO.load(p)["pages"].get(pg.key, {}).items()]})      # corrected before; the text is read again
            h = O.parse_hocr(f)
            raw = [w[0] for w in h.words]
            fixes = CO.placed(CO.load(p)["pages"].get(pg.key, {}), raw)
            _, _, pw, ph = h.page
            words = []
            for i, w in enumerate(h.words):
                fx = fixes.get(i)
                ok = fx is not None
                words.append([i, fx[1] if ok else w[0], 100 if ok else w[1], round(w[2] / pw, 4), round(w[3] / ph, 4), round(w[4] / pw, 4), round(w[5] / ph, 4), bool(ok), raw[i]])
            pars: dict[int, list] = {}                                  # paragraphs: the words (by index) of their lines, in reading order
            for ln in h.lines:
                a0 = ln.get("at", 0)
                pars.setdefault(ln.get("par", 0), []).extend(range(a0, a0 + len(ln["words"])))
            groups, boxes = [v for v in pars.values() if v], [(x["kind"], x["box"]) for x in O.page_paragraphs(h) if x.get("box")]

            def kind(ws: list) -> str:                                  # head line, heading, footnote or text: what the export takes this paragraph for
                x, y = (h.words[ws[0]][2] + h.words[ws[0]][4]) / 2, (h.words[ws[0]][3] + h.words[ws[0]][5]) / 2
                return next((k for k, b in boxes if b[0] <= x <= b[2] and b[1] <= y <= b[3]), "body")
            return self._json({"page": [pw, ph], "words": words, "ready": True, "pars": groups, "kinds": [kind(v) for v in groups]})
        if method == "GET" and len(seg) >= 3 and seg[2] == "regions":
            pg = p.pages()[int(seg[1]) - 1]
            f = p.root / "cache" / "ocr" / f"{pg.key}.hocr"
            if not f.is_file():
                return self._json({"ready": False, "regions": []})
            h = O.parse_hocr(f)
            _, _, pw, ph = h.page
            regions, body = [], 0
            for para in O.page_paragraphs(h):
                box = para["box"]
                regions.append({"kind": para["kind"], "n": body if para["kind"] == "body" else None, "text": para["text"][:160],
                                "box": [box[0] / pw, box[1] / ph, box[2] / pw, box[3] / ph]})
                body += para["kind"] == "body"
            return self._json({"ready": True, "regions": regions, "order": (pg.overrides or {}).get("order") or []})
        if method == "GET" and len(seg) >= 3 and seg[2] == "second":
            d = SC.diff_for_page(p, p.pages()[int(seg[1]) - 1])
            return self._json({"ready": d is not None, "diff": d or []})
        if method == "POST" and len(seg) >= 3 and seg[2] == "words":          # several words of one page (a line corrected as a whole): {fixes: [{index, text}]}
            b = self._body()
            pg = p.pages()[int(seg[1]) - 1]
            f = p.root / "cache" / "ocr" / f"{pg.key}.hocr"
            if not f.is_file():
                raise ValueError("The text of this page has not been read yet - export the book first.")
            h = O.parse_hocr(f)
            items = []
            for fx in (b.get("fixes") or [])[:400]:
                text = " ".join(str(fx.get("text", "")).split()) if b.get("multi") else str(fx.get("text", "")).strip()
                i = int(fx["index"])
                if b.get("multi"):                          # a paragraph edited as a whole: a word may be taken out (empty) or carry added words (spaces)
                    if len(text) > 240 or not 0 <= i < len(h.words):
                        raise ValueError("A word: no spaces, at most 80 characters")
                elif not text or len(text) > 80 or any(c.isspace() for c in text) or not 0 <= i < len(h.words):
                    raise ValueError("A word: no spaces, at most 80 characters")
                items.append((i, h.words[i][0], text))
            CO.set_many(p, pg.key, items, [w[0] for w in h.words])
            return self._json({"ok": True, "corrections": CO.count(p)})
        if method == "POST" and len(seg) >= 2 and seg[1] == "replace":        # search and replace over the words of the whole book: {find, replace, whole, apply}
            b = self._body()
            find, rep = str(b.get("find", "")), str(b.get("replace", ""))
            if not find or len(find) > 80 or len(rep) > 80 or any(c.isspace() for c in find + rep):
                raise ValueError("A word: no spaces, at most 80 characters")
            fixes_all = CO.load(p)["pages"]

            def pages_words():
                for pos, pg in enumerate(p.pages(), 1):
                    f = p.root / "cache" / "ocr" / f"{pg.key}.hocr"
                    if not f.is_file():
                        continue
                    read = [w[0] for w in O.parse_hocr(f).words]
                    fixes = CO.placed(fixes_all.get(pg.key, {}), read)
                    yield pos, pg.key, [(i, w, fixes[i][1] if i in fixes else w) for i, w in enumerate(read)]
            return self._json(CO.replace_in_book(p, find, rep, bool(b.get("whole", True)), bool(b.get("apply")), pages_words()))
        if method == "POST" and len(seg) >= 3 and seg[2] == "word":
            b = self._body()
            pos = int(seg[1])
            pg = p.pages()[pos - 1]
            text = str(b.get("text", "")).strip()
            if not text or len(text) > 80 or any(c.isspace() for c in text):
                raise ValueError("A word: no spaces, at most 80 characters")
            f = p.root / "cache" / "ocr" / f"{pg.key}.hocr"
            read = [w[0] for w in O.parse_hocr(f).words] if f.is_file() else None
            CO.set_word(p, pg.key, int(b["index"]), str(b.get("original", "")), text, bool(b.get("name")), read)
            return self._json({"ok": True, "corrections": CO.count(p)})
        raise KeyError("Unknown endpoint")

    def _p_notes(self, p: Project, method: str, seg: list[str], q: dict):
        if method == "GET":
            return self._json(NT.load(p))
        if method == "POST":
            b = self._body()
            keys = {x.key for x in p.pages()}
            if str(b.get("key")) not in keys:
                raise ValueError("Unknown page")
            return self._json(NT.add(p, str(b["key"]), str(b.get("text", "")), str(b.get("quote", "")), b.get("rect"), str(b.get("color", ""))), 201)
        if method == "DELETE" and len(seg) >= 2:
            return self._json({"ok": NT.delete(p, seg[1])})
        raise KeyError("Unknown endpoint")

    def _p_rawgone(self, p: Project, method: str, seg: list[str], q: dict):
        """Deleting the raw pictures for good (core/rawgone.py). GET shows the finished book and gives a token; POST {token, confirmed: [...]} deletes."""
        if method == "GET":
            token = secrets.token_hex(16)
            for k in [k for k, v in RAWS.items() if time.time() - v[2] > 3600]:
                RAWS.pop(k, None)
            RAWS[token] = (p.name, RAW.state(p.root), time.time())
            return self._json({**RAW.look(p), "token": token})
        if method != "POST":
            raise KeyError("Unknown endpoint")
        if self._busy_name(p.name):
            raise ValueError("The project is busy (scanning or a job is running) - clean up when it is finished")
        b = self._body()
        held = RAWS.pop(str(b.get("token")), None)
        if not held or held[0] != p.name or time.time() - held[2] > 3600:
            raise ValueError("Look at the finished book first, then confirm")
        with BG.step_aside("The project is busy (scanning or a job is running) - clean up when it is finished"):
            freed = RAW.delete(p, held[1], [str(x) for x in b.get("confirmed") or []])
        TL.say("warn", "", p.name, "raw pictures deleted for good")
        return self._json({"freed_mb": freed})

    def _p_places(self, p: Project, method: str, seg: list[str], q: dict):
        """Where the parts of one book lie: {book, work, finished: {place ("" = with the book), path, away, mb}}."""
        if method != "GET":
            raise KeyError("Unknown endpoint")
        fin, work, whole = finished_elsewhere(p.root), work_elsewhere(p.root), STORAGE.size_mb(p.root)
        inside = {k: round(STORAGE.size_mb(p.root / d), 1) for k, d in (("finished", "pdf"), ("work", "cache"))}
        part = lambda k, x, d: {"place": x["place"], "path": x["path"], "away": x["away"], "mb": x["mb"]} if x else {"place": "", "path": str(p.root / d), "away": False, "mb": inside[k]}      # noqa: E731
        return self._json({"book": {"place": str((PL.find(p.name) or p.root).parent), "path": str(p.root), "away": False, "mb": round(max(0.0, whole - (0 if work else inside["work"]) - (0 if fin else inside["finished"])), 1)},
                           "work": part("work", work, "cache"), "finished": part("finished", fin, "pdf")})

    def _p_storage(self, p: Project, method: str, seg: list[str], q: dict):
        """The folders and files of one book with their sizes, sorted into kept / can be made again / rest."""
        if method == "GET":
            return self._json({**STORAGE.tree(p.root), "folder": str((PL.find(p.name) or p.root).parent), "finished": finished_elsewhere(p.root), "work": work_elsewhere(p.root)})
        raise KeyError("Unknown endpoint")

    def _p_cleanup(self, p: Project, method: str, seg: list[str], q: dict):
        if method == "POST":
            busy = (ENGINE is not None and ENGINE.running and ENGINE.p.name == p.name) \
                or job_busy(p.name)
            if busy:
                raise ValueError("The project is busy (scanning or a job is running) - clean up when it is finished")
            b = self._body()
            if "keep" in b:                                     # the mark "nothing of this book is cleaned up"
                FREE.keep(p.root, bool(b["keep"]))
                return self._json({"kept": FREE.kept(p.root)})
            if b.get("kinds"):                                  # chosen kinds of the tool "Free up space"
                with BG.step_aside("The project is busy (scanning or a job is running) - clean up when it is finished"):
                    return self._json({"freed_mb": FREE.free(p.root, [str(x) for x in b["kinds"]])})
            if b.get("aside"):                                  # doubles / second shots, after the question in the browser
                return self._json({"freed_mb": sum(STORAGE.empty_aside(p.root, str(w)) for w in b["aside"])})
            if b.get("parts"):                                  # chosen parts of the storage view (names as in core/clean.py)
                parts = [str(x) for x in b["parts"]]
                return self._json({"freed_mb": STORAGE.remove_parts(p.root, parts), "after": CL.summary(p.root)})
            lv = str(b.get("level", "light"))
            STORAGE.forget(p.root)
            return self._json({"freed_mb": CL.run(p.root, lv), "after": CL.summary(p.root)})
        raise KeyError("Unknown endpoint")

    def _p_bibliography(self, p: Project, method: str, seg: list[str], q: dict):
        """ISBN, title and so on as read off the book itself; only suggestions. POST /online {isbn}: ask the national library - only on request."""
        if method == "POST" and seg[1:] == ["online"]:
            if self.headers.get("X-JBS") != "1":
                return self._err(403, "This request has to come from the program's own page")
            return self._json({"source": BIBO.NAME, "found": BIBO.lookup(str(self._body().get("isbn", "")))})
        return self._json({"found": BIB.detect(p), "taken": BIB.sources(p), "document": BIB.is_document(p)})

    def _p_perf(self, p: Project, method: str, seg: list[str], q: dict):
        """Time per stage of the last runs of this book, and this computer's averages."""
        return self._json({"runs": PG.runs(p.root), "average_seconds_per_unit": PG.history()})

    def _p_figures(self, p: Project, method: str, seg: list[str], q: dict):
        """The pictures, tables and formulas of the last export with their place on the page (shares of the straightened page), for the
        reader (a click enlarges them). "src" is where the enlarged picture comes from (below /api/projects/<name>/)."""
        from ..output import figures_out
        items = [{"kind": "figure", "number": f["number"], "page": f["page"], "share": f["share"], "caption": f["caption"], "own": f["own"],
                  "src": "files/" + "/".join(quote(x) for x in f["file"].split("/"))} for f in figures_out.saved(p.root) if not f.get("part")]
        for b in SCI.saved(p.root):
            size = b.get("size")
            if b.get("kind") not in ("table", "formula") or not size or not size[0] or not size[1]:
                continue
            x0, y0, x1, y1 = b["box"]
            share = [round(max(0.0, x0 / size[0]), 4), round(max(0.0, y0 / size[1]), 4), round(min(1.0, x1 / size[0]), 4), round(min(1.0, y1 / size[1]), 4)]
            items.append({"kind": b["kind"], "number": b["number"], "page": b["page"], "share": share, "caption": b.get("tag") or "", "own": "", "latex": b.get("latex") or "",
                          "rows": b.get("rows") if b["kind"] == "table" else None,
                          "src": f"images/crop/{b['page']}?b={','.join(str(v) for v in share)}"})
        return self._json({"figures": items})

    def _p_tables(self, p: Project, method: str, seg: list[str], q: dict):
        """POST /tables/edit {page, share, rows}: a table corrected by hand. It is kept (table_edits.json) and put on the table at that
        place at every export; the last export's list (and so the CSV) shows it at once."""
        from ..science import table_edits
        if method != "POST" or seg[1:] != ["edit"]:
            raise KeyError("Unknown endpoint")
        if self.headers.get("X-JBS") != "1":
            return self._err(403, "This request has to come from the program's own page")
        b = self._body()
        page = str(b.get("page", ""))
        if not re.fullmatch(r"s\d{6}_[A-Z]", page):
            raise ValueError("Unknown page")
        rows = table_edits.save(p.root, page, b.get("share") or [], b.get("rows"))
        f = p.root / "cache" / "science.json"
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            for blk in data.get("blocks", []):
                size = blk.get("size")
                if blk.get("kind") == "table" and blk.get("page") == page and size and size[0] and size[1]:
                    x0, y0, x1, y1 = blk["box"]
                    if table_edits.overlap([x0 / size[0], y0 / size[1], x1 / size[0], y1 / size[1]], [float(v) for v in b["share"]]) > 0.5:
                        blk["rows"] = rows
            f.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        except (OSError, ValueError):
            pass
        return self._json({"ok": True, "rows": rows})

    def _p_formulas(self, p: Project, method: str, seg: list[str], q: dict):
        """POST /formulas/edit {page, share, latex}: LaTeX typed for a formula. Kept (formula_edits.json) and put on the formula at that place
        at every export; the last export's list shows it at once. An empty text forgets the correction."""
        from ..science import formula_edits, table_edits
        if method != "POST" or seg[1:] != ["edit"]:
            raise KeyError("Unknown endpoint")
        if self.headers.get("X-JBS") != "1":
            return self._err(403, "This request has to come from the program's own page")
        b = self._body()
        page = str(b.get("page", ""))
        if not re.fullmatch(r"s\d{6}_[A-Z]", page):
            raise ValueError("Unknown page")
        latex = formula_edits.save(p.root, page, b.get("share") or [], b.get("latex"))
        f = p.root / "cache" / "science.json"
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            for blk in data.get("blocks", []):
                size = blk.get("size")
                if blk.get("kind") == "formula" and blk.get("page") == page and size and size[0] and size[1]:
                    x0, y0, x1, y1 = blk["box"]
                    if table_edits.overlap([x0 / size[0], y0 / size[1], x1 / size[0], y1 / size[1]], [float(v) for v in b["share"]]) > 0.5:
                        blk["latex"] = latex
            f.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        except (OSError, ValueError):
            pass
        return self._json({"ok": True, "latex": latex})

    def _p_links(self, p: Project, method: str, seg: list[str], q: dict):
        """The QR codes of the last export with what is known about their addresses. POST /links/check {address} asks that one web
        address once, on the reader's click (only an address that a code of this book holds; one in the own network is never asked)."""
        from ..text import qrcodes
        rows = qrcodes.saved(p.root)
        if method == "POST" and seg[1:] == ["check"]:
            if self.headers.get("X-JBS") != "1":
                return self._err(403, "This request has to come from the program's own page")
            address = str(self._body().get("address", "")).strip()
            if address not in {r["text"].strip() for r in rows} or not qrcodes.is_web(address):
                raise ValueError("Not an address of a QR code in this book")
            qrcodes.check_all(p.root, [address])
        known = qrcodes.checked(p.root)
        return self._json({"links": [{**r, "web": qrcodes.is_web(r["text"]), "check": known.get(r["text"].strip())} for r in rows]})

    def _p_science(self, p: Project, method: str, seg: list[str], q: dict):
        """Tables and formulas the last export found; /science/table/<n>.csv is one table."""
        found = SCI.saved(p.root)
        if len(seg) == 3 and seg[1] == "table" and seg[2].endswith(".csv"):
            block = next((b for b in found if b["kind"] == "table" and str(b["number"]) == seg[2][:-4]), None)
            if block is None:
                raise KeyError("Table not found")
            return self._send(200, table_csv(Block(**{k: v for k, v in block.items() if k in Block.__dataclass_fields__})).encode("utf-8"), "text/csv; charset=utf-8")
        engine = FORMULAS.engine() if q.get("engine") else None
        return self._json({"blocks": found, **({"formula_engine": engine[0] if engine else None} if q.get("engine") else {})})

    def _p_coach(self, p: Project, method: str, seg: list[str], q: dict):
        if method == "GET":
            return self._json(COACH.for_project(p, time.time()) or {})
        raise KeyError("Unknown endpoint")

    def _p_preflight(self, p: Project, method: str, seg: list[str], q: dict):
        if method == "GET":
            items = PF.run(p)
            return self._json({"overall": PF.worst(items), "items": items})
        raise KeyError("Unknown endpoint")

    def _p_fsck(self, p: Project, method: str, seg: list[str], q: dict):
        if method == "GET":
            return self._json(FS.summary(p, deep=(q.get("deep") or ["0"])[0] == "1"))
        raise KeyError("Unknown endpoint")

    def _p_evenness(self, p: Project, method: str, seg: list[str], q: dict):
        if method == "GET":
            rows = evenness_rows(p)
            return self._json({"summary": V.evenness([x for x in rows]), "captures": rows})
        raise KeyError("Unknown endpoint")

    def _p_scans(self, p: Project, method: str, seg: list[str], q: dict):
        """Several separate scans of one book: GET lists them, POST {"action": "add", "label", "source": "scan"|"import"} starts another one
        (a project of its own, same details and setup), {"action": "detach"} makes this project a book of its own again."""
        if method == "GET":
            if seg[1:2] == ["pairs"]:                                  # the same page in the other scans of the book
                from ..text import cross
                key = unquote(q.get("key", [""])[0])
                return self._json(cross.pairs_of(p.root, key) if re.fullmatch(r"[\w\-.]+", key) else [])
            return self._json(BOOKSCANS.members(p))
        b = self._body()
        action = b.get("action", "add")
        if action == "add":
            new = BOOKSCANS.add_scan(p, b.get("label"), b.get("source", "scan"))
            try:
                return self._json(project_info(new), 201)
            finally:
                new.db.close()
        if action == "detach":
            BOOKSCANS.detach(p)
            return self._json(project_info(p))
        raise ValueError("Unknown action")

    def _p_outline(self, p: Project, method: str, seg: list[str], q: dict):
        """The headings of the book of the last export, with the corrections made by hand: [{level, text, label (printed page), pos (place in
        the book), dropped, original (the depth that was found)}]."""
        from ..text import heading_edits as HE
        from ..text import outline as OL
        ed = HE.load(p.root)
        return self._json([{**r, "original": r["level"], "level": ed["level"].get(r["text"], r["level"]), "dropped": r["text"] in ed["drop"]} for r in OL.load(p.root)])

    def _p_headings(self, p: Project, method: str, seg: list[str], q: dict):
        """Corrections to the headings: GET the edits, POST {"action": "level"|"drop"|"restore"|"original"|"add"|"unadd"|"reset", "text", "level"}.
        Kept in heading_edits.json; the next export writes the text and the PDF bookmarks that way."""
        from ..text import heading_edits as HE
        ed = HE.load(p.root)
        if method == "GET":
            return self._json(ed)
        b = self._body()
        action, text = b.get("action"), str(b.get("text", ""))[:200]
        if action == "reset":
            ed = {"add": {}, "drop": [], "level": {}}
        elif not text:
            raise ValueError("Say which heading")
        elif action == "level":
            n = b.get("level")
            if not isinstance(n, int) or not 1 <= n <= 5:
                raise ValueError("level: 1 (chapter) to 5")
            ed["level"][text] = n
        elif action == "drop":
            if text not in ed["drop"]:
                ed["drop"].append(text)
        elif action == "restore":
            ed["drop"] = [x for x in ed["drop"] if x != text]
        elif action == "original":
            ed["level"].pop(text, None)
        elif action == "add":
            n = b.get("level")
            if not isinstance(n, int) or not 1 <= n <= 5:
                raise ValueError("level: 1 (chapter) to 5")
            ed["add"][" ".join(text.split())] = n
        elif action == "unadd":
            ed["add"].pop(" ".join(text.split()), None)
        else:
            raise ValueError("Unknown action")
        HE.save(p.root, ed)
        return self._json(ed)

    def _p_selfcheck(self, p: Project, method: str, seg: list[str], q: dict):
        """What the self-check found when it opened the files of the last export again (cache/selfcheck.json)."""
        try:
            return self._json(json.loads((p.root / "cache" / "selfcheck.json").read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return self._json({"checked": 0, "problems": [], "validators": {}})

    def _p_precision(self, p: Project, method: str, seg: list[str], q: dict):
        """The equal-precision table of the last export (cache/precision.json): per chapter reading, placement, straightening, findings."""
        f = p.root / "cache" / "precision.json"
        try:
            return self._json(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return self._json({"book": {}, "blocks": []})

    def _p_health(self, p: Project, method: str, seg: list[str], q: dict):
        if method == "GET":
            f = p.root / "cache" / "ocr_conf.json"
            conf = json.loads(f.read_text()).get("mean") if f.exists() else None
            return self._json(HL.rate(load_issues(p), V.evenness(evenness_rows(p)), conf, len(p.pages()), GOAL.length(p)))
        raise KeyError("Unknown endpoint")

    def _p_find(self, p: Project, method: str, seg: list[str], q: dict):
        if method == "GET":
            query = (q.get("q", [""])[0]).strip()
            if len(query) < 2:
                raise ValueError("query too short (minimum 2 characters)")
            odir = p.root / "cache" / "ocr"
            if seg[0] == "hits":                                   # boxes of one page
                h = odir / f"{unquote(q.get('key', [''])[0])}.hocr"
                if not re.fullmatch(r"[\w\-.]+", h.stem) or not h.exists():
                    return self._json({"boxes": []})
                return self._json({"boxes": O.find_boxes(O.parse_hocr(h), query) + self._science_boxes(p, h.stem, query)})
            rows = []
            extra = self._find_in_science(p, query)             # tables and formulas: their cells and LaTeX are not in the page text
            for pos, pg in enumerate(p.pages(), 1):
                h = odir / f"{pg.key}.hocr"
                n = len(O.find_boxes(O.parse_hocr(h), query)) if h.exists() else 0
                tb, fm = extra.get(pg.key, (0, 0))
                if n or tb or fm:
                    rows.append({"pos": pos, "key": pg.key, "label": pg.label, "count": n, "tables": tb, "formulas": fm})
            return self._json(rows)
        raise KeyError("Unknown endpoint")

    @staticmethod
    def _science_boxes(p: Project, page: str, query: str) -> list[list[float]]:
        """Boxes (shares of the page) of the tables and formulas on one page whose cells, text or LaTeX contain the query: their words
        are not in the page text, so the whole block is marked."""
        f = p.root / "cache" / "science.json"
        try:
            blocks = json.loads(f.read_text(encoding="utf-8")).get("blocks", [])
        except (OSError, ValueError):
            return []
        q, out = query.casefold(), []
        for b in blocks:
            size = b.get("size")
            if b.get("page") != page or not size or not size[0] or not size[1]:
                continue
            hay = " ".join(" ".join(map(str, r)) for r in b.get("rows") or []) if b.get("kind") == "table" else f"{b.get('latex', '')} {b.get('text', '')}"
            if q in hay.casefold():
                x0, y0, x1, y1 = b["box"]
                out.append([round(max(0.0, x0 / size[0]), 4), round(max(0.0, y0 / size[1]), 4), round(min(1.0, x1 / size[0]), 4), round(min(1.0, y1 / size[1]), 4)])
        return out

    @staticmethod
    def _find_in_science(p: Project, query: str) -> dict[str, tuple[int, int]]:
        """{page key: (tables, formulas)} whose cells, text or LaTeX contain the query (case ignored). Nothing when the book has none."""
        f = p.root / "cache" / "science.json"
        if not f.is_file():
            return {}
        try:
            blocks = json.loads(f.read_text(encoding="utf-8")).get("blocks", [])
        except (OSError, ValueError):
            return {}
        q = query.casefold()
        out: dict[str, list[int]] = {}
        for b in blocks:
            hay = " ".join(" ".join(map(str, r)) for r in b.get("rows") or []) if b.get("kind") == "table" else f"{b.get('latex', '')} {b.get('text', '')}"
            if q in hay.casefold():
                out.setdefault(b.get("page", ""), [0, 0])[0 if b.get("kind") == "table" else 1] += 1
        return {k: (v[0], v[1]) for k, v in out.items()}

    def _p_chapters(self, p: Project, method: str, seg: list[str], q: dict):
        if method == "GET":
            items = CH.of_project(p, int(q["level"][0]) if q.get("level") else None)
            have = {f.name for f in (FIN.folder(p.root) / "chapters").glob("*.pdf")} if (FIN.folder(p.root) / "chapters").exists() else set()
            return self._json([{**c, "n": i, "files": sorted(h for h in have if h.startswith(f"{i:02d}_"))} for i, c in enumerate(items, 1)])
        b = self._body()
        variant = b.get("variant") if b.get("variant") in VARIANTS else "gray"
        todo = [(c["from"], c["to"], c["title"], i) for i, c in enumerate(CH.of_project(p), 1)] if b.get("all") else \
               [(int(b["from"]), int(b["to"]), b.get("title"), None)]
        made = [CH.extract(p, a, z, variant, t, n).name for a, z, t, n in todo]
        return self._json({"files": [f"chapters/{m}" for m in made]})

    def _p_reveal(self, p: Project, method: str, seg: list[str], q: dict):
        """The folder of the book, or one of its finished files, in the file manager of this computer; `open`: the PDF in its PDF program."""
        if method != "POST":
            raise KeyError("Unknown endpoint")
        b = self._body()
        base = FIN.need(p.root) if b.get("what") == "files" else p.root
        f = (base / str(b.get("file") or "")).resolve()
        if f != base.resolve() and base.resolve() not in f.parents:
            raise KeyError("File not found")
        try:
            (COPIES.open_pdf if b.get("open") else COPIES.show)(f)
        except (OSError, subprocess.SubprocessError) as e:
            raise ValueError(str(e)) from None
        return self._json({"ok": True})

    def _p_files(self, p: Project, method: str, seg: list[str], q: dict):
        name = unquote("/".join(seg[1:]))
        f = (FIN.folder(p.root) / name).resolve()
        if FIN.folder(p.root).resolve() not in f.parents or not f.is_file():
            raise KeyError("File not found")
        ctype = mimetypes.guess_type(str(f))[0] or "application/octet-stream"
        return self._send_file(f, ctype)

    def _scan_api(self, method: str, seg: list[str]):
        """Control of the live scan engine (start, stop, pause, mode, trigger, undo ...).

        Runs under ENGINE_LOCK, so there is never more than one engine and start/stop cannot race.
        """
        global ENGINE
        with ENGINE_LOCK:
            eng = ENGINE
            if not seg and method == "GET":
                return self._json(eng.snapshot() if eng else {"running": False})
            act = seg[0]
            if act == "start" and method == "POST":
                if CLOSE.closing:
                    raise ValueError("jbs is closing")
                if eng and eng.running:
                    if eng._stop.is_set() or (eng.once and not eng.shift_pending):      # currently stopping, or a single picture that ends by itself -> wait briefly
                        for _ in range(60):
                            if not eng.running:
                                break
                            time.sleep(0.1)
                    if eng.running:
                        raise ValueError("A scan is already running (project: %s). Stop it first." % eng.p.name)
                b = self._body()
                p = open_project(b.get("project", ""))
                try:
                    p.check_lock()
                except Exception as e:  # noqa: BLE001
                    p.db.close()
                    raise ValueError(str(e)) from None
                if b.get("layout") in ("double", "single"):
                    p.set_setting("layout", b["layout"])
                after = int(b["after"]) if b.get("after") not in (None, "") else None
                repl = int(b["replace"]) if b.get("replace") not in (None, "") else None
                n_pages = len(p.pages())
                if after is not None and not 0 <= after <= n_pages:
                    p.db.close()
                    raise ValueError(f"Cannot insert after page {after} - the project has {n_pages} pages (0 = at the very front).")
                if repl is not None and not 1 <= repl <= n_pages:
                    p.db.close()
                    raise ValueError(f"Page {repl} does not exist - the project has {n_pages} pages.")
                ENGINE = ScanEngine(HUB, p, mode=b.get("mode"), after=after, replace=repl, fill=bool(b.get("fill")), once=bool(b.get("once")))
                if b.get("kind") in ("glossy", "cover", "spine", "flap", "foldout"):
                    ENGINE.kind, ENGINE.refocus = b["kind"], True
                BG.watch(p.name)
                ENGINE.on_finished = None if ENGINE.once else after_scan      # one picture: no check, no backup run after it
                ENGINE.on_end = None if ENGINE.once else scan_news(time.time())
                ENGINE.start()
                TL.say("job", "scan", p.name, "started" + (" (one picture)" if ENGINE.once else ""))
                return self._json(ENGINE.snapshot(), 202)
            if not eng or not eng.running:
                if act == "stop":
                    return self._json({"running": False})
                raise ValueError("No scan active")
            actions = {
                "stop": eng.stop,
                "pause": lambda: eng.pause(True),
                "resume": lambda: eng.pause(False),
                "mode": lambda: eng.set_mode(self._body().get("mode", "auto")),
                "trigger": eng.trigger,
                "kind": lambda: eng.set_kind(str(self._body().get("kind", "page"))),
                "skip_shift": eng.skip_shift,
                "undo": eng.undo,
                "retake": eng.retake,
                "newdoc": eng.new_document,
                "suggest": lambda: eng.answer_suggestion(bool(self._body().get("accept"))),
                "replace": lambda: eng.set_replace(int(self._body()["position"])),
            }
            if act not in actions:
                raise KeyError("Unknown scan action")
            actions[act]()
            if act == "stop":
                TL.say("warn", "scan", eng.p.name, "stopped")
            return self._json(eng.snapshot())

    # ---- streams
    def _mjpeg(self, viewer: str = "", plain: bool = False):
        """Live preview as a multipart MJPEG stream (about 1500 px wide). While nothing moves only a few pictures a second are sent: they
        all look the same, and making them costs the laptop more than the scan itself. The first picture that moves goes out at once.

        plain: without the overlay, for a page that draws it itself (the outlines come with the event stream)."""
        try:
            cam = HUB.acquire()
        except Exception as e:  # noqa: BLE001
            return self._err(503, f"Camera not available: {e}")
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        last_seq, sent, sent_at = -1, None, 0.0
        smooth = Smooth()
        if viewer:
            VIEWERS[viewer] = time.time()
        try:
            while True:
                # a browser does not always close a picture stream it no longer shows: without a sign of life it ends here
                if CLOSE.closing or (viewer and time.time() - VIEWERS.get(viewer, 0) > VIEWER_GONE_S):
                    break
                f, seq, _ = cam.wait_new(last_seq, timeout=2.0)
                if HUB.gone:                  # end the stream: the page then says that the camera is not reachable
                    break
                HUB.touch()
                if f is None or seq == last_seq:
                    continue
                last_seq = seq
                HUB.overlay.want()
                small = HUB.small(f)
                if plain and sent is not None and time.time() - sent_at < PREVIEW_REST_S and Q.motion(small, sent) < PREVIEW_STILL:
                    continue
                sent, sent_at = small, time.time()
                v = preview_size(f)
                if not plain:
                    v = draw_overlay(v, HUB.overlay.data, HUB.overlay.cfg, smooth)
                ok, buf = cv2.imencode(".jpg", v, [cv2.IMWRITE_JPEG_QUALITY, 80])
                data = buf.tobytes()
                self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(data)).encode() + b"\r\n\r\n" + data + b"\r\n")
                time.sleep(0.08)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            VIEWERS.pop(viewer, None)
            HUB.release()

    def _sse(self):
        """Server-sent event stream: engine state twice a second, new scan events, background status and active jobs."""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        sent = (ENGINE, ENGINE.ev_id if ENGINE else 0)
        covers: dict[str, list] = {}
        seen: dict[str, dict] = {}         # per project: file time of every processed / rendered page picture
        tick, outline, told = 0, None, None
        try:
            while True:
                tick += 1
                eng = ENGINE
                if time.time() - HUB.overlay.demand < 3.0:                # somebody looks at the preview: the outlines, when there are new ones
                    now = (HUB.overlay.version, tuple(sorted(HUB.overlay.cfg.items())))
                    if now != outline:
                        outline, ov = now, HUB.overlay.data
                        self.wfile.write(b"event: outline\ndata: " + json.dumps({**{k: ov.get(k) for k in ("book", "spine", "tilt", "dpi", "things", "pages", "lines", "closed", "cut")}, "cfg": HUB.overlay.cfg}).encode() + b"\n\n")
                else:
                    outline = None
                snap = eng.snapshot() if eng else {"running": False}
                self.wfile.write(b"event: state\ndata: " + json.dumps({**snap, "closing": bool(CLOSE.state.get("closing"))}, ensure_ascii=False).encode() + b"\n\n")
                new, sent = fresh_events(eng, sent)
                for ev in new:
                    self.wfile.write(b"event: scan\ndata: " + json.dumps(ev, ensure_ascii=False).encode() + b"\n\n")
                self.wfile.write(b"event: bg\ndata: " + json.dumps(BG.status()).encode() + b"\n\n")
                if NEWS.rev != told:                                     # the messages behind the bell: at the start and whenever they change
                    told = NEWS.rev
                    self.wfile.write(b"event: news\ndata: " + json.dumps(NEWS.rows(), ensure_ascii=False).encode() + b"\n\n")
                if tick % 20 == 1:                                       # every 10 s: the mark of the interface files (a page made from older files offers a reload)
                    self.wfile.write(b"event: web\ndata: " + web_stamp().encode() + b"\n\n")
                jobs = [j for j in list(JOBS.items.values()) if j["state"] in ("queued", "running", "interrupted") or (j["ended"] and time.time() - j["ended"] < FINISHED_SHOWN)]
                if True:                    # an empty list too: a browser that missed the last report must not keep showing a finished job as running
                    self.wfile.write(b"event: jobs\ndata: " + json.dumps(jobs, ensure_ascii=False, default=str).encode() + b"\n\n")
                if tick % 4 == 0:           # every 2 s, and only for the books something happens to
                    lively = lively_books()
                    told_covers = new_covers(lively, covers)
                    if told_covers:
                        self.wfile.write(b"event: covers\ndata: " + json.dumps(told_covers).encode() + b"\n\n")
                    for name in lively:
                        changed = self._changed_pages(name, seen)
                        if changed:
                            self.wfile.write(b"event: pages\ndata: " + json.dumps({"project": name, "changed": changed}).encode() + b"\n\n")
                self.wfile.flush()
                time.sleep(0.5)
        except (BrokenPipeError, ConnectionResetError, OSError):
            return

    @staticmethod
    def _changed_pages(name: str, seen: dict) -> dict:
        """Pages whose processed or rendered picture was rewritten since the last look (the first look only notes the times)."""
        root = PL.find(name)
        if root is None:
            return {}
        now: dict[str, int] = {}
        for sub, tail in (("processed", "_flat.jpg"), ("render", "_color.jpg")):
            try:
                for f in os.scandir(root / "cache" / sub):
                    if f.name.endswith(tail):
                        now[f.name[:-len(tail)]] = max(now.get(f.name[:-len(tail)], 0), f.stat().st_mtime_ns // 1_000_000)
            except OSError:
                pass
        before = seen.get(name)
        seen[name] = now
        return {} if before is None else {k: v for k, v in now.items() if before.get(k) != v}


TOUCHED: dict[str, float] = {}     # when a book was changed by hand (any window, any browser)


def lively_books(within: float = 15.0) -> set[str]:
    """The books whose pictures can change right now: a task or the background works on them, they are scanned, or somebody just edited them.
    Only these are looked at again and again; the disks of the others may sleep."""
    now, bg = time.time(), BG.status()
    names = {j["project"] for j in list(JOBS.items.values()) if j["state"] in ("queued", "running") or (j["ended"] and now - j["ended"] < within)}
    names |= {n for n, at in list(TOUCHED.items()) if now - at < within}
    if bg.get("project") and (bg.get("running") or bg.get("waiting")):
        names.add(bg["project"])
    if ENGINE is not None and ENGINE.running:
        names.add(ENGINE.p.name)
    return {n for n in names if n}


def new_covers(names, seen: dict) -> dict[str, list]:
    """The covers of these books that are not the ones told last: {name: [key, time of the picture]}."""
    out = {}
    for name in names:
        root = PL.find(name)
        if root is None:
            continue
        try:
            p = Project(root)
            try:
                now = list(p.cover())
            finally:
                p.db.close()
        except (OSError, sqlite3.Error):               # the disk is away for a moment: the next look
            continue
        if seen.get(name) != now:
            seen[name] = out[name] = now
    return out


def fresh_events(eng, seen: tuple) -> tuple[list, tuple]:
    """The events of the scan engine this stream has not sent yet, and the new mark (engine, last number). Every start of a scan is a new
    engine that counts from 1 again: compared with the numbers of the one before, its captures stayed unsent (no sound, no picture in the strip)."""
    if eng is None:
        return [], seen
    last = seen[1] if seen[0] is eng else 0
    new = [ev for ev in list(eng.events) if ev["id"] > last]
    return new, (eng, new[-1]["id"] if new else last)


class Server(ThreadingHTTPServer):
    request_queue_size = 128       # the default backlog of 5 resets connections when the UI fires many requests at once
    daemon_threads = True

    def handle_error(self, request, client_address):
        """A browser that closes a tab mid-request is not an error worth a page of text."""
        if not isinstance(sys.exc_info()[1], (ConnectionResetError, BrokenPipeError, ConnectionAbortedError)):
            super().handle_error(request, client_address)


def serve(port: int = PORT, open_browser: bool = True, keep: bool = False, remote: bool = False):
    """Start the web UI on localhost and block until it is stopped.

    Registers the instance, starts the background processor and a delayed clean-up sweep; on exit it stops a
    running scan before the server closes.
    """
    TL.install()                                       # the browser mirrors what this terminal shows
    srv = Server(("127.0.0.1", port), Handler)
    srv.daemon_threads = True
    if not keep:
        stop_when_orphaned(srv.shutdown)
    exit_cleanly_on_signals()
    left = end_orphaned_workers()
    if left:
        print(f"ended {left} worker processes that an earlier run had left behind")
    register(port)
    if remote:                                                                      # on purpose, with the flag: the phone as a remote control
        try:
            info = REMOTE.start()
            print(f"jbs Companion (beta) on: open this on the phone: {info['urls'][0] if info['urls'] else 'http://<this computer>:%d/' % info['port']}  code {info['pin']}")
        except OSError as e:
            print(f"The jbs Companion could not start: {e}")
    journal.start(__version__)
    FR.start()                                                                      # FLIGHT
    BG.start()
    JOBS.take_up()
    threading.Thread(target=Watch(NEWS, lambda: free_gb(SCANS_ROOT if SCANS_ROOT.exists() else Path.home()), DISK_STOP_GB, BG.status).run, daemon=True, name="news").start()
    threading.Thread(target=Backups().run, daemon=True, name="backups").start()
    threading.Thread(target=Renewals().run, daemon=True, name="renewals").start()
    FR.watch(lambda: ENGINE, BG.status)                                              # FLIGHT

    def sweep():                                       # once a month: idle projects lose diagnostics and PDF blocks (never raw pictures)
        try:
            CL.monthly_sweep()
        except Exception:  # noqa: BLE001
            swallowed("server.sweep")
    later = threading.Timer(45, sweep)
    later.daemon = True                                # must not keep a closing program alive
    later.start()

    def bin_round():                                   # the bin empties itself after the chosen number of days: at the start and then every few hours
        try:
            sweep_bin()
        except Exception:  # noqa: BLE001
            swallowed("server.bin")
        again = threading.Timer(6 * 3600, bin_round)
        again.daemon = True
        again.start()
    first = threading.Timer(90, bin_round)
    first.daemon = True
    first.start()
    url = f"http://127.0.0.1:{port}"

    def interrupted(signum, frame):
        """Ctrl+C (or a closed terminal): the same step by step closing as from the menu; a second one ends at once."""
        if CLOSE.closing:
            os._exit(130)
        print(paint("\nClosing", "1;33") + " - press Ctrl+C again to end at once")
        CLOSE.begin(shutdown_steps(), srv.shutdown)
    if threading.current_thread() is threading.main_thread():
        for name in ("SIGINT", "SIGTERM", "SIGHUP"):
            number = getattr(signal, name, None)
            if number is not None and signal.getsignal(number) != signal.SIG_IGN:
                signal.signal(number, interrupted)
    typed = bool(sys.stdin and sys.stdin.isatty())
    print(paint("jbs", "1;36") + " " + paint("is running", "1") + "  " + paint(url, "4;36") + paint("   (your books stay on this machine)", "2"))
    TL.print_local(paint("To quit:", "2") + " " + ("type " + paint("q", "1") + " and press Enter, or " if typed else "") + "press " + paint("Ctrl+C", "1") + ", or use the menu at the top right in the browser")
    if typed:
        def listen():
            for line in sys.stdin:                    # ends with the terminal
                if line.strip().lower() == "q" and not CLOSE.closing:
                    print(paint("Closing ...", "1;33"))
                    CLOSE.begin(shutdown_steps(), srv.shutdown)
                    return
        threading.Thread(target=listen, daemon=True).start()
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if CLOSE.thread:
            CLOSE.thread.join(timeout=10)
        REMOTE.stop()
        BG.stop()
        if ENGINE and ENGINE.running:
            ENGINE.stop()
            time.sleep(1.5)
        unregister()
        srv.server_close()
        left = end_left_running(str(SCANS_ROOT))
        journal.write("end", "jbs is closed", f"({left} leftover processes ended)" if left else "")
        print(paint(f"{left} process(es) of jbs were still there and were ended" if left else "Nothing of jbs is left running", "2"))
