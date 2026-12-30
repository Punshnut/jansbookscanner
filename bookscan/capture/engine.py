"""Headless scan engine: runs in the background, controllable via the API (start/pause/mode/trigger/undo/stop)."""
from __future__ import annotations

import hashlib
import json
import threading
import sqlite3
import time
from pathlib import Path
from collections import deque

import cv2
import numpy as np

from . import quality as Q
from . import setup_check
from .folio_watch import FolioWatch, from_book, read_pair
from .identity import SURE, FingerprintStore, SAME as SAME_IDENTITY, fingerprint, half_repeat, judge, match, other_view
from .presence import HAND_ON_PAGE, HAND_ON_TEXT, SAME_PAGE, UNJUDGED, hand_blocks, same_page
import os

from ..imaging import foldout as FO
from ..imaging.spine import ends_visible, flatten_spine, focus_score, spine_quad, standing_spine
from ..imaging.spinejoin import stitch as stitch_spine
from ..imaging.closed import judge as closed_book
from ..imaging.gloss import CONE_WORTH_IT, PICTURE_WORTH_IT, clear_cones, cone_share, picture_share, GLARE_MAX_SHOTS, GLARE_WORTH_IT, flatten_cover, glare_map, glare_share, merge_glare
from .camera import Camera, FakeCamera, encode_jpeg
from ..core import fatigue as FT
from ..core import flight as FR
from ..core import hooks as HK
from ..core import refused
from ..core import drive, places
from ..core.project import EXTRA, OUTSIDE, Project
from ..core.system import KeepAwake, free_gb
from ..core import shots as SHOTS
from ..output import verify as V
from . import blur as BLUR
from ..core.system import memory_gb
from ..core.log import swallowed
from .shrink import shrink


FOLDOUT_SHOTS = 8          # a fold-out is made from at most this many pictures
SHEET_HIDDEN = 0.004       # share of a flap or a fold-out that may stay under a hand or a reflection
PENDING_SECONDS = 45.0     # how long a second-capture procedure may wait for the next shot before the program goes on
FOCUS_PATIENCE = 12.0        # seconds the autofocus gets at the start of a session before a soft picture is kept
SPINE_MAX_COVER = 0.45      # a picture this full of paper is an open book, not another shot of the standing spine
DISK_STOP_GB, DISK_WARN_GB, CAPTURE_MB = 1.0, 8.0, 12.0       # stop / warn thresholds; typical size of a capture with its cache


CALM_MOTION = 1.2          # mean grey difference below which the picture counts as unchanged for the live outline
CALM_REFRESH_S = 6.0
TURNING_MOTION = 6.0       # above this a page is being turned: an outline of that moment is wrong before it is drawn
TURNING_REFRESH_S = 2.0    # so the outline is looked for again when the book rests, at the latest after this many seconds


CAMERA_SILENT_S = 6.0      # no new picture for this long while scanning: the camera is gone


class CameraHub:
    """Share one camera between preview and scan. Released again when idle."""

    def __init__(self, idle_s: float = 4.0):
        self.cam: Camera | None = None
        self.lock = threading.Lock()
        self.users = 0
        self.last_use = 0.0
        self.idle_s = idle_s
        self.error: str | None = None
        self.settings = {"camera_name": "ET13S", "width": 4608, "height": 3456, "warmup_s": 1.5}
        threading.Thread(target=self._reaper, daemon=True).start()
        self.watched: tuple = (0.0, 0.0, 0.0)          # (when, movement, movement smoothed) as the running scan measured it
        self.judged: tuple = (0.0, None)               # (when, quality report) of the latest frame the running scan looked at
        self._small: tuple = (None, None)              # (frame, its small grey picture): scan, overlay and preview ask for the same one
        self.overlay = OverlayWorker(self)

    def small(self, frame):
        """The small grey picture of a frame, made once for everybody who wants to know how much the picture moves."""
        known, small = self._small
        if known is not frame:
            small = Q.small_gray(frame)
            self._small = (frame, small)
        return small

    def acquire(self, settings: dict | None = None) -> Camera:
        """Return the shared camera, opening and warming it up for the first user (reference counted)."""
        with self.lock:
            if settings:
                self.settings.update({k: settings[k] for k in ("camera_name", "width", "height", "warmup_s") if k in settings})
            self.users += 1
            self.last_use = time.time()
            if self.cam is not None and self._silent(self.cam):     # unplugged and plugged in again: open it anew
                try:
                    self.cam.release()
                except Exception:  # noqa: BLE001
                    swallowed("engine.acquire")
                self.cam = None
            if self.cam is None:
                try:
                    fake = os.environ.get("JBS_FAKE_CAMERA")
                    c = FakeCamera(fake) if fake else Camera(self.settings["camera_name"], self.settings["width"], self.settings["height"])
                    c.warmup(self.settings["warmup_s"])
                    self.cam = c
                    self.error = None
                except Exception as e:  # noqa: BLE001
                    self.users -= 1
                    self.error = str(e)
                    raise
            return self.cam

    @staticmethod
    def _silent(cam) -> bool:
        ts = cam.latest()[2]
        return bool(ts) and time.time() - ts > CAMERA_SILENT_S

    @property
    def gone(self) -> bool:
        """The camera is open but sends nothing any more."""
        return self.cam is not None and self._silent(self.cam)

    def release(self):
        with self.lock:
            self.users = max(0, self.users - 1)
            self.last_use = time.time()

    def touch(self):
        self.last_use = time.time()

    def _reaper(self):
        while True:
            time.sleep(3)
            with self.lock:
                if self.cam is not None and self.users == 0 and time.time() - self.last_use > self.idle_s:
                    try:
                        self.cam.release()
                    finally:
                        self.cam = None

    def close(self):
        """Let the camera go now, whoever still holds it (the program is closing)."""
        with self.lock:
            if self.cam is not None:
                try:
                    self.cam.release()
                finally:
                    self.cam, self.users = None, 0

    @property
    def active(self) -> bool:
        return self.cam is not None


class OverlayWorker:
    """Slowly (≈ 1x/s) computes book outline, objects (clamps, fingers, weights) and gutter for the live preview.

    Runs only while someone fetches the preview. All coordinates are relative (0..1)."""

    def __init__(self, hub: "CameraHub"):
        self.hub = hub
        self.cfg = {"book": True, "objects": True, "spine": True, "style": "calm", "lies": "double"}     # lies: what the user is about to scan, "double", "single", "cover" or "spine"
        self.data: dict = {"t": 0.0}
        self.demand = 0.0
        self.busy_ms = 0
        self.version = 0                    # counts the outlines: the page is only sent a new one
        self.motion = self.motion_avg = 0.0
        self._motion_t = time.time()
        threading.Thread(target=self._loop, daemon=True).start()

    def want(self):
        self.demand = time.time()

    def _measure_motion(self, cam, seen) -> None:
        """How much the picture moves, the same measure as the scan uses (two frames a moment apart, averaged over SMOOTH_S): the calm meter and
        the lamp work whenever the camera is on, not only while a scan runs."""
        t, m, avg = self.hub.watched
        if time.time() - t < 1.0:                       # a scan runs and measures every frame: its numbers are the better ones
            self.motion, self.motion_avg, self._motion_t = m, avg, time.time()
            return
        time.sleep(0.15)                                # (the camera needs that long for the next frame)
        f2, _, _ = cam.latest()
        if f2 is None:
            return
        now = time.time()
        m = Q.motion(self.hub.small(f2), seen)
        self.motion = m
        self.motion_avg += (m - self.motion_avg) * min(1.0, (now - self._motion_t) / SMOOTH_S)
        self._motion_t = now

    def _loop(self):
        """Analyse preview frames off the video path: book outline, objects and gutter in relative coordinates.

        It only works while somebody asked for the overlay in the last 3 s, and errors skip that frame.
        """
        from . import look as L
        while True:
            time.sleep(0.3)
            cam = self.hub.cam
            if cam is None or time.time() - self.demand > 3.0:
                self.motion_avg = 0.0
                continue
            f, _, _ = cam.latest()
            if f is None:
                continue
            seen = self.hub.small(f)
            self._measure_motion(cam, seen)
            look = tuple(sorted(self.cfg.items()))
            last = getattr(self, "_looked", None)
            # a book that lies still has the same outline: look again only when something moved (and now and then anyway)
            if last and last[1] == look and time.time() - last[2] < CALM_REFRESH_S and Q.motion(seen, last[0]) < CALM_MOTION:
                self.data = {**self.data, "t": time.time()}
                continue
            if last and last[1] == look and self.motion > TURNING_MOTION and time.time() - last[2] < TURNING_REFRESH_S:
                self.data = {**self.data, "t": time.time()}
                continue
            self._looked = (seen, look, time.time())
            t0 = time.time()
            try:
                W = 960
                sm = shrink(f, W)
                when, r = self.hub.judged                        # the running scan looks at the light once a second anyway
                if r is None or time.time() - when > 1.5:
                    r = Q.analyze(f, full_sharpness=False)       # without one: the lamp can be set right before the scan starts
                out: dict = {"t": time.time(), "light": {"light": r.light, "level": r.light_level, "text": Q.LIGHT_TEXT[r.light],
                                                         "hints": r.hints, "brightness": round(r.brightness)}}
                hud = self.cfg["style"] == "hud"             # only this look names the pages, so only it needs the gutter without drawing it, and the lines
                out.update(L.look(sm, self.cfg["objects"], hud or self.cfg["spine"], details=hud, before=self.data, lies=self.cfg["lies"]))
                if out.get("cell"):
                    out["dpi"] = round(out["cell"] * f.shape[1] * 2.54)
                self.data = out
                self.version += 1
            except Exception:  # noqa: BLE001
                swallowed("engine._loop")
            self.busy_ms = int((time.time() - t0) * 1000)


REPEAT_NOTE = 0.30          # a hand shot that matches this much of a page already in the book is announced (same as repair.REPEAT)


SMOOTH_S = 0.5            # seconds over which the movement is averaged for the decision 'calm'
EDGE_WAIT_S = 4.0         # a book that fills the frame on three sides and stays like that is taken after this time
CALM_MARGIN = 1.15        # the average may be this much over the calm limit before the book counts as moving


class ScanEngine:
    """The live scanning state machine, shared by the web UI and the terminal preview.

    A capture thread watches the camera, detects page turns, takes bursts and stores the best frame. Other threads
    talk to it only through flags, a queue of actions and an event log. It also drives the multi-shot procedures
    (glare, lamp cones, standing spine, fold-out maps).
    """
    def __init__(self, hub: CameraHub, project: Project, mode: str | None = None,
                 after: int | None = None, replace: int | None = None, fill: bool = False, once: bool = False):
        """Set up the state for one scan run. `after` inserts behind that page, `replace` retakes that page,
        `fill` takes missing pages: they wait at the end until their page number puts them in place (capture/fill.py)."""
        self.fill = fill
        self.once = once              # one picture by hand, then stop: no page-turn detection, nothing follows by itself
        self.sid: int | None = None      # events may be logged before the session exists
        self.hub = hub
        self.p = project
        self.s = project.settings()
        self.mode = "manual" if once else mode or self.s["mode"]
        self.layout = self.s["layout"]
        self.after = after
        self.replace = replace
        self.retaken = None           # how the latest retake compares with what it replaced
        self.doc_next = bool(project.get_meta("doc_next"))        # the next capture begins a new document (also kept over a stop: "finish document")
        self.paused = False
        self.paused_for_name = False   # the scan was paused only while a document is named (bulk documents)
        self.running = False
        self.state = "wait_turn"
        self.status = "Starting camera …"
        self.pages_total = len(project.pages())
        self.captured: list[tuple[int, int]] = []     # (scan id, number of pages)
        self.fatigue = FT.Watch()                     # is the scanning slackening? (a notice, never a stop)
        self._tired: tuple[int, dict] = (-1, {})
        self.rejected = 0
        self.report: Q.FrameReport | None = None
        self.motion = 0.0
        self._scores: list[float] = []             # the scores of the captures of this scan, to tell what is usual
        self.motion_avg = 0.0                     # the movement smoothed over about half a second: single frames that jump above the calm limit do not break the calm
        self.events: deque = deque(maxlen=200)
        self.ev_id = 0
        self.t_start = time.time()
        self.times: deque = deque(maxlen=30)
        self.centers: deque = deque(maxlen=12)      # where the book lay in the latest captures
        self.ident = FingerprintStore(project.root)    # which page is which, by content (all earlier captures)
        self.burst_saved = False
        self._widths: list = []                  # edge widths of the sharp captures so far: what this set-up can do
        self._edge_since = None                 # since when the book lies still, but too close to the edge of the picture
        self._blur_retried = False
        self._focus_until: float | None = None      # how long the first soft pictures of a session are blamed on the autofocus (set by the first of them)
        self._initial_after = 0.0
        self.suggest: dict | None = None            # the program thinks this capture is something else (a standing spine): the user decides
        self._actions: deque = deque()              # work for the capture thread, queued by the API (a click on a suggestion)
        self._trigger = threading.Event()
        self._stop = threading.Event()
        self._undo = threading.Event()
        self._thread: threading.Thread | None = None
        self.last_capture_small: np.ndarray | None = None
        self.last_scan_id: int | None = None
        self.last_keys: list[str] = []              # pages of the latest capture and the position of the first one
        self.last_pos: int | None = None
        self.error: str | None = None
        self.setup: list[dict] = []                 # the look at the set-up when the scan started
        self.shift_pending: dict | None = None      # map/poster detected -> a second, shifted capture is expected
        self._sheet_shots: list = []
        self._spine_shots: list = []                # pictures of a running second-shot procedure (given back when it ends)
        self._cone_picture = self._glare_picture = None
        self.kind = "page"                          # "page" | "glossy" | "cover" (closed book) | "spine" (standing) | "flap" | "foldout"
        self.refocus = False
        self.last_capture_img: np.ndarray | None = None
        self.last_coverage = None
        try:
            self.folios = from_book(self.p.pages())
        except Exception:  # noqa: BLE001
            swallowed("engine.from_book")
            self.folios = FolioWatch()
        self._folio_lock = threading.Lock()
        self.initial = False                        # auto mode: capture the page that lies there when the scan starts
        self.on_end = None                          # callback(engine) after every scan, also one that failed: the message behind the bell
        self.on_finished = None                     # callback(project name) after the scan ended with new captures

    # ---------- control (from API threads) ----------
    def start(self):
        self.p.lock()
        self._hold = drive.Hold(self.p.root)
        self.p.db.execute("PRAGMA synchronous=FULL")       # a page that was reported as saved is on the disk, also when it is pulled out a moment later
        self.running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def trigger(self):
        self._trigger.set()

    def undo(self):
        self._undo.set()

    def _separator_check(self, cid: int) -> None:
        """Bulk documents: a separator sheet (the printed QR sheet) ends the document in hand. The sheet belongs to no document; the scan pauses
        for the name of the one that is finished, exactly as with the button "finish document"."""
        from ..output import documents as DOC
        from . import bulk
        file = self.p.db.execute("SELECT file FROM captures WHERE id=?", (cid,)).fetchone()["file"]
        if not DOC.is_separator(self.p.root / file):
            return
        pages = self.p.pages()
        mine = [pg for pg in pages if pg.capture_id == cid]
        before = [pg for pg in pages if pg.capture_id != cid and pg.sort_key < min(x.sort_key for x in mine)]
        again = bool(before) and bool((before[-1].overrides or {}).get("separator"))      # a sheet taken twice in a row ends nothing more
        for pg in mine:
            self.p.update_page(pg.id, overrides={**(pg.overrides or {}), "separator": True})
        docs = bulk.documents(self.p)
        if again or not docs:
            return
        last = docs[-1]
        taken = {d["name"] for d in docs}
        self.event("separator", {"index": last["index"], "pages": last["pages"], "name": last["name"], "default": bulk.default_name(last["index"], taken)})
        if not self.paused:
            self.pause(True)
            self.paused_for_name = True

    def new_document(self, on: bool | None = None):
        """The next new capture is the first page of another document (pressed again: not after all; `on` says it outright)."""
        self.doc_next = (not self.doc_next) if on is None else on
        self.p.set_meta("doc_next", "1" if self.doc_next else "")

    def retake(self):
        """Take the latest capture again, now: the new shot replaces it (the old one stays in the archive)."""
        if self.last_pos is None:
            raise ValueError("There is no capture to take again")
        self.set_replace(self.last_pos)
        self.trigger()

    def pause(self, on: bool | None = None):
        self.paused = (not self.paused) if on is None else on
        self.status = "Paused" if self.paused else "Resumed - turn the page"
        self.event("pause", {"paused": self.paused})

    def set_replace(self, position: int):
        """The next capture replaces the page at this position (retake after an early finding)."""
        n = len(self.p.pages())
        if not 1 <= position <= n:
            raise ValueError(f"Page {position} does not exist - the project has {n} pages.")
        self.replace = position
        self.after = None
        self.shift_pending = None
        self.last_capture_small = None                    # the same book position must not count as "same page"
        self.initial = self.mode == "auto"
        self.state, self.status = "wait_turn", f"Retake page {position}: lay it as before and capture"
        self.event("replace", {"position": position})

    def set_kind(self, kind: str):
        """What the next captures are. Cover, spine, flap and fold-out switch back to normal pages after one capture, glossy stays on."""
        if kind in ("page", "glossy", *OUTSIDE, *EXTRA):
            self.refocus = kind != self.kind                  # another height: wait until the camera is sharp again
            self.kind = kind
            self.event("kind", {"about": kind})

    def set_mode(self, mode: str):
        if mode in ("auto", "manual"):
            self.mode = mode
            self.initial = mode == "auto"          # a page may already lie there; the unchanged-page check prevents duplicates
            self.state = "wait_turn"
            self.status = "Ready - turn the page" if mode == "auto" else "Ready - space bar / key"
            self.event("mode", {"mode": mode})

    def event(self, kind: str, data: dict | None = None):
        """`kind` is what happened; what it is about (glare, spine, the kind of capture) stands in the data as "about"."""
        self.ev_id += 1
        ev = {**(data or {}), "id": self.ev_id, "t": time.time(), "kind": kind}
        self.events.append(ev)
        self._log(ev)

    def _why(self, what: str, reason: str, **values):
        """A decision of the engine with its reason and the numbers behind it (events.jsonl, session timeline)."""
        if what in ("refused", "burst_aborted") and self.hub.cam is not None:           # FLIGHT
            FR.frame(self.hub.cam.latest()[0], reason)
        self.event("decision", {"what": what, "reason": reason, **{k: (round(v, 3) if isinstance(v, float) else v) for k, v in values.items()}})
        self.fatigue.note(what, reason, values, time.time())
        self._last_why = (what, reason)

    def _log(self, entry: dict):
        """Every event and every change of state or status goes to events.jsonl in the project: a session can be
        replayed afterwards (why was there no capture for two minutes?)."""
        try:
            with open(self.p.root / "events.jsonl", "a") as fh:
                fh.write(json.dumps({"t": round(entry.pop("t", time.time()), 2), "session": self.sid, **entry}, ensure_ascii=False, default=str) + "\n")
        except Exception:  # noqa: BLE001
            swallowed("engine._log")

    def __setattr__(self, name, value):
        if name == "shift_pending" and isinstance(value, dict) and "deadline" not in value:
            value["deadline"] = time.time() + PENDING_SECONDS
        if name in ("state", "status") and getattr(self, name, None) != value and getattr(self, "p", None) is not None:
            super().__setattr__(name, value)
            self._log({"t": time.time(), "kind": name, name: value, "motion": round(getattr(self, "motion", 0.0), 2)})
            return
        super().__setattr__(name, value)

    def tired(self) -> dict | None:
        """The verdict of the fatigue watch, once per new capture; None when the notice is off or nothing is wrong."""
        if not self.s.get("fatigue_notice", True):
            return None
        n = len(self.fatigue.rows)
        if self._tired[0] != n:
            self._tired = (n, self.fatigue.verdict())
        v = self._tired[1]
        return v if v.get("tired") else None

    def snapshot(self) -> dict:
        r = self.report
        dur = time.time() - self.t_start
        rate = None
        if len(self.times) >= 2 and self.times[-1] > self.times[0]:
            rate = 60.0 * (len(self.times) - 1) / (self.times[-1] - self.times[0])
        return {
            "running": self.running, "project": self.p.name, "mode": self.mode, "kind": self.kind, "paused": self.paused,
            "state": self.state, "status": self.status, "pages": self.pages_total,
            "captures": len(self.captured), "rejected": self.rejected, "motion": round(self.motion, 2),
            "layout": self.layout, "insert_after": self.after, "replace": self.replace, "retake": self.retaken, "new_document": self.doc_next, "once": self.once, "setup": self.setup,
            "light": ({"level": r.light_level, "code": r.light, "text": Q.LIGHT_TEXT[r.light], "hints": r.hints,
                       "brightness": round(r.brightness), "coverage": round(r.coverage, 2), "angle": round(r.angle, 1)}
                      if r else None),
            "rate_per_min": round(rate, 1) if rate else None, "last_keys": self.last_keys, "settle_s": self.s["settle_s"], "elapsed_s": round(dur), "last_scan": self.last_scan_id,
            "error": self.error, "last_event": self.ev_id, "shift_pending": self.shift_pending, "suggest": self.suggest,
            "tired": self.tired(),
        }

    def _hooks(self, prefix: str, extra: dict | None = None, wait: float = 0.0):
        """Run the user's capture hooks; problems become info messages and never stop the scan."""
        for line in HK.run_capture_hooks(prefix, self.p, extra, wait):
            self.event("info", {"message": f"Hook {line}"})

    def _save(self, img: np.ndarray, rep: Q.FrameReport | None, extra: dict | None = None):
        """Store an accepted frame.

        A pending multi-shot procedure (glare, cone, spine) takes the frame first, unless it clearly shows another page.
        Otherwise it becomes a new capture: added to the project, graded, announced, and checked for whether a second
        shot would improve it. A suspected spine is saved as a normal page first, so nothing is lost.

        ---------- main loop ----------
        """
        if self._drive_gone():
            kept = self._rescue(encode_jpeg(img, self.s["jpeg_quality"]))
            if not self._wait_for_drive():
                raise RuntimeError(f"The drive of the book was gone. The last picture is kept in {kept} - take it in with Import when the drive is back.")
            kept.unlink(missing_ok=True)
        info = {"report": rep.as_dict() if rep else None, **(extra or {})}
        if self.fill and self.kind == "page":
            info["fill"] = "waiting"
        if info.get("trigger") == "manual" and self.kind == "page":         # auto mode refuses such pictures, a key press does not
            info["hand_on_text"] = round(hand_blocks(img)[2], 4)
        if free_gb(self.p.root) < DISK_STOP_GB:                  # stop cleanly while everything so far is safe
            raise RuntimeError(f"Disk almost full ({free_gb(self.p.root):.1f} GB free) - scanning stopped, nothing is lost")
        special = self.kind != "page" or self.shift_pending is not None
        data = encode_jpeg(img, max(self.s["jpeg_quality"], 98) if special else self.s["jpeg_quality"])
        if (self.shift_pending and self.shift_pending.get("kind") == "glare" and self.last_capture_img is not None
                and same_page(self.last_capture_img, img) < SAME_PAGE):
            self.event("second_shot_rejected", {"about": "glare", "reason": "another page than the first shot"})
            self.shift_pending = None                      # the book was turned or flipped: this is a new capture, not a second shot
        if self.shift_pending and self.shift_pending.get("kind") == "glare":
            self.shift_pending["deadline"] = time.time() + PENDING_SECONDS
            self._save_second(data, img)
            return
        if (self.shift_pending and self.shift_pending.get("kind") == "cone" and self.last_capture_img is not None
                and same_page(self.last_capture_img, img) < SAME_PAGE):
            self.shift_pending = None                      # the page was turned: never swallow it as a second shot
        if self.shift_pending and self.shift_pending.get("kind") == "cone":
            self.shift_pending["deadline"] = time.time() + PENDING_SECONDS
            self._cone_shot(data, img)
            return
        if self.shift_pending and self.shift_pending.get("kind") == "spine":
            if rep is not None and rep.coverage > SPINE_MAX_COVER:      # an open book again: the spine is finished
                self.shift_pending = None
                self.event("shift_done", {"about": "spine"})
            else:
                self._spine_shot(data, img)
                return
        if self.shift_pending and self.shift_pending.get("kind") in EXTRA:
            if self._sheet_shot(data, img):
                return
            if info.get("trigger") != "manual" and hand_blocks(img)[0]:          # the page was turned: from here on a hand on the text counts again
                self.state = "wait_turn"
                return
        kind = self.kind
        # a standing spine fills little of the picture; a book that is lifted or held close touches the borders and is no spine
        small_in_frame = rep is None or (rep.coverage < 0.45 and len(rep.touches) < 2)
        suggest_spine = (kind == "page" and self.s.get("auto_spine", True) and self.layout == "double" and small_in_frame
                         and standing_spine(img) is not None)
        layout = "single" if kind in (*OUTSIDE, *EXTRA) else self.layout
        rep_pos = self.replace
        self.replace = None
        before = self.p.pages() if rep_pos else []
        old_file = before[rep_pos - 1].file if rep_pos and rep_pos <= len(before) else None
        beside = self._other_page(img, old_file, before, rep_pos) if old_file and kind == "page" else None
        try:
            cid, pids = self._add(data, layout, info,
                                           after_position=self.after if beside is None else beside, replace_position=rep_pos if beside is None else None)
        except (OSError, sqlite3.Error) as e:
            try:
                kept = self._rescue(data)
            except OSError as full:
                raise RuntimeError(f"The picture could not be saved ({e}), and not beside it either ({full}): "
                                   "free some space, then take this page again") from e
            raise RuntimeError(f"The picture could not be saved into the project ({e}). It is kept in {kept} - "
                               "check the disk, then take it in with Import.") from e
        if self.doc_next and rep_pos is None:
            self.doc_next = False
            self.p.set_meta("doc_next", "")
            first = next(pg for pg in self.p.pages() if pg.capture_id == cid)
            self.p.update_page(first.id, overrides={**first.overrides, "doc_start": True})
        if rep_pos is None and self.p.setting("bulk_documents"):
            self._separator_check(cid)
        row = self.p.db.execute("SELECT file FROM captures WHERE id=?", (cid,)).fetchone()
        self._hooks("after_capture", {"JBS_CAPTURE": cid, "JBS_PICTURE": self.p.root / row["file"], "JBS_PAGES": len(self.p.pages())})
        if beside is not None:
            rep_pos = old_file = None
            self.event("info", {"message": f"This picture shows another page than the one to be replaced: both are kept, the new one stands behind position {beside}"})
        if old_file:
            old = cv2.imread(str(self.p.root / old_file))
            if old is not None:
                self.retaken = {"position": rep_pos, "capture": cid, "verdict": Q.compare(old, img)}
                self.event("retake", self.retaken)
        if self.after is not None:
            self.after += len(pids)
        if rep_pos is None:
            self.pages_total += len(pids)
        self.captured.append((cid, len(pids)))
        self.last_scan_id = cid
        book = self.p.pages()
        mine = [(i, pg.key) for i, pg in enumerate(book, 1) if pg.capture_id == cid]
        self.last_keys, self.last_pos = [k for _, k in mine], mine[0][0] if mine else None
        self.times.append(time.time())
        self.last_capture_small = Q.small_gray(img)
        self.last_capture_img, self.last_coverage = img, rep.coverage if rep else None
        if kind == "page" and self.layout == "double" and rep_pos is None and not self.fill and self.after is None:
            threading.Thread(target=self._watch_folios, args=(img,), daemon=True).start()      # never holds up the capture
        self.state = "wait_turn"
        first = self.pages_total - len(pids) + 1
        score = rep.score if rep else 90.0
        # the sharpness measure follows the content (a page with little print scores lower than a full one): next to the absolute limit the capture
        # is also good when it is as good as the usual ones of this scan (Assembler 2026-12-25: 8 of 14 "fair" with no fault in the pictures)
        usual = sorted(self._scores[-12:])
        near_usual = len(usual) >= 5 and score >= 78 and score >= usual[len(usual) // 2] - 4.5
        self._scores.append(score)
        grade = "good" if score >= 88 or near_usual else "fair" if score >= 75 else "low"
        a, b = (rep_pos, rep_pos + len(pids) - 1) if rep_pos else (first, self.pages_total)
        span = f"positions {a}-{b}" if len(pids) > 1 else f"position {b}"      # place in the book, not the printed number
        self.status = {"good": f"Saved {span} in good quality - please turn the page",
                       "fair": f"Saved {span} - quality is fair, please turn the page",
                       "low": f"Saved {span} - quality is low, please check the light and retake if you can"}[grade]
        if rep_pos and grade != "low":
            self.status = "These pages were already in the book: the new picture replaces the earlier one - please turn the page"
        hints = list(rep.hints) if rep else []
        if rep is not None and rep.center and rep.coverage >= 0.08:
            self.centers.append(rep.center)
            drift = Q.drift_hint(list(self.centers))
            if drift and not any(h.startswith("Move the book") for h in hints):
                hints.append(drift)                          # earlier than the border warning: the book is wandering
        self.event("saved", {"scan": cid, "pages": len(pids), "total": self.pages_total, "hints": hints, "say": self.status, "quality": grade})
        self.suggest = None
        if suggest_spine:                       # saved as a normal page so that nothing is lost; one click turns it into the spine
            self.suggest = {"kind": "spine", "scan": cid}
            self.event("suggest_kind", {"about": "spine", "scan": cid, "reason": "the picture shows a standing spine"})
        try:
            if kind in (*OUTSIDE, *EXTRA):
                self.kind, self.refocus = "page", True
            self._mark(pids, kind)
            if kind == "spine":
                self._spine_start(img, cid)
            elif kind in EXTRA:
                self._sheet_start(img, cid, kind)
            elif suggest_spine:
                pass                                         # wait for the answer: no second-shot questions for a page that may be a spine
            elif self.once and kind == "page":
                pass                                         # one picture by hand is one picture: nothing is asked for, the next key press is the next page
            elif not self._glare_logic(img, cid, kind) and not self._cone_logic(img, cid, kind) and kind != "cover":
                self._shift_logic(img, cid)
        except Exception as e:  # noqa: BLE001
            self.event("info", {"message": f"Second-capture logic: {e}"})

    def _mark(self, pids: list[int], kind: str):
        if kind == "page":
            return
        for q in self.p.pages():
            if q.id in pids:
                self.p.update_page(q.id, overrides={**q.overrides, "mode": kind})

    def _glare_logic(self, img: np.ndarray, cid: int, kind: str) -> bool:
        """Reflections (cover or glossy page): ask for further shots with the book moved until every spot was seen."""
        if not self.s.get("glare_second_shot", True):
            return False
        found = max(glare_share(img, "single" if kind == "cover" else self.layout).values(), default=0.0)
        if found < GLARE_WORTH_IT:
            return False
        self.shift_pending = {"scan": cid, "kind": "glare", "pos": self._page_pos(cid), "reason": "reflections",
                              "shots": 1, "left": round(found, 4)}
        self._glare_picture = self._small_view(img, kind == "cover")
        self._glare_cover, self._glare_stale = kind == "cover", 0
        self.status = "Reflections detected - please move the book slightly and capture again"
        self.event("shift_needed", {"scan": cid, "about": "glare"})
        return True

    # ---------- spine: ask until both ends have been seen (and the reflections are gone) ----------
    def _spine_state(self, img: np.ndarray) -> tuple[bool, bool, float]:
        """(upper end seen, lower end seen, share of glare on the spine) of one shot."""
        q = spine_quad(img)
        if q is None:
            return False, False, 1.0
        upper, lower = ends_visible(img, q)
        return upper, lower, float((glare_map(flatten_spine(img, q)) > 0).mean())

    def _spine_start(self, img: np.ndarray, cid: int):
        upper, lower, glare = self._spine_state(img)
        self.shift_pending = {"scan": cid, "kind": "spine", "pos": self._page_pos(cid), "shots": 1, "upper": upper,
                              "lower": lower, "glare": round(glare, 4), "asked": 0,
                              "stale": False}
        self._spine_shots = [img]
        self._spine_next(self.shift_pending)

    def _spine_next(self, s: dict | None):
        """Pick the next instruction of the spine procedure (upper end, lower end, glare, done), limited to six shots."""
        if s is None or self.shift_pending is not s:         # skipped (a click in the browser) while the shot was being worked on
            return
        if not s["upper"]:
            step, text = "upper", "Spine: move the book down until its upper end is visible"
        elif not s["lower"]:
            step, text = "lower", "Spine: move the book up until its lower end is visible"
        elif s["glare"] > GLARE_WORTH_IT and s["asked"] < 2 and not s["stale"]:
            step, text = "glare", "Spine: reflections - turn or tilt the book a little"
            s["asked"] += 1
        else:
            step, text = "done", "Spine captured - lay the book down again"
        if s["shots"] >= 6:
            step, text = "done", "Spine: stopping here - lay the book down again"
        s["step"] = step
        self.status = text
        if step == "done":
            self.shift_pending = None
            self.event("shift_done", {"about": "spine"})
        else:
            self.event("shift_needed", {"about": "spine", "step": step})

    def _spine_shot(self, data: bytes, img: np.ndarray):
        pend = self.shift_pending
        pend["deadline"] = time.time() + PENDING_SECONDS
        upper, lower, glare = self._spine_state(img)
        if upper or lower:                                  # a shot without any end in sight adds nothing
            self._attach(pend["scan"], data, pend["shots"])
            self._spine_shots.append(img)
            pend.update(shots=pend["shots"] + 1, upper=pend["upper"] or upper, lower=pend["lower"] or lower)
        # judge the picture all shots make together, not the single one: maybe nothing more is needed
        whole = stitch_spine(self._spine_shots)
        left = float((glare_map(whole) > 0).mean())
        pend["stale"] = pend["asked"] > 0 and left > 0.8 * pend["glare"]        # moving did not help: do not insist
        pend["glare"] = round(left, 4)
        self.last_capture_small = Q.small_gray(img)
        self.state = "wait_turn"
        self._spine_next(pend)

    # ---------- flaps and sheets that fold out: as many overlapping pictures as it takes ----------
    def _sheet_start(self, img: np.ndarray, cid: int, kind: str):
        self.shift_pending = {"scan": cid, "kind": kind, "pos": self._page_pos(cid), "shots": 1, "asked": 0, "left": 0.0, "cut": [], "missing": 9.0}
        self._sheet_shots = [shrink(img, FO.MATCH_W)]
        self._sheet_next(self.shift_pending, FO.make(self._sheet_shots, kind)[1])

    def _sheet_next(self, s: dict, info: dict):
        """After each picture: is the whole sheet there, and every place of it without a hand or a reflection? Then nothing more is asked."""
        if self.shift_pending is not s:                      # finished by a click while the picture was being looked at
            return
        missing = len(info["cut"]) + info["hidden"]
        s.update(cut=info["cut"], left=info["hidden"], asked=s["asked"] + 1 if missing >= 0.8 * s["missing"] else 0, missing=missing)
        if not info["cut"] and info["hidden"] < SHEET_HIDDEN:
            self.shift_pending, self.status = None, "The sheet is complete - go on with the next page"
        elif s["shots"] >= FOLDOUT_SHOTS or s["asked"] >= 3:
            self.shift_pending, self.status = None, "Stopping here - the sheet is joined from the pictures there are"
        elif info["cut"]:
            self.status = "The sheet reaches out of the picture - move the book by about a third and capture again"
        else:
            self.status = "A hand or a reflection hides part of the sheet - hold it elsewhere or move it a little, and capture again"
        self.event("shift_needed" if self.shift_pending else "shift_done", {"sheet": s["kind"], "scan": s["scan"], "shots": s["shots"], "cut": info["cut"], "left": info["hidden"]})

    def _sheet_shot(self, data: bytes, img: np.ndarray) -> bool:
        """One more picture of the sheet. False: it shows something else (the page was turned), and is a capture of its own."""
        pend = self.shift_pending
        self.status = "Joining the pictures …"
        shots = [*self._sheet_shots, shrink(img, FO.MATCH_W)]
        info = FO.make(shots, pend["kind"])[1]
        if len(shots) - 1 not in info["used"]:
            self.event("second_shot_rejected", {"sheet": pend["kind"], "reason": "shares nothing with the sheet"})
            self.shift_pending = None
            return False
        self._attach(pend["scan"], data, pend["shots"])
        self._sheet_shots = shots
        pend["shots"] += 1
        pend["deadline"] = time.time() + PENDING_SECONDS
        self.last_capture_small, self.last_capture_img = Q.small_gray(img), img
        self.state = "wait_turn"
        self._sheet_next(pend, info)
        return True

    def _attach(self, cid: int, data: bytes, n: int):
        """Store a further shot of a capture: no new page, referenced by the page it completes."""
        row = self.p.db.execute("SELECT file FROM captures WHERE id=?", (cid,)).fetchone()
        first = self.p.root / row["file"]
        second = first.with_name(f"{first.stem}_glare{n}.jpg")
        second.write_bytes(data)
        for q in self.p.pages():
            if q.capture_id == cid:
                have = q.overrides.get("glare_with") or []
                self.p.update_page(q.id, overrides={**q.overrides, "glare_with": have + [str(second.relative_to(self.p.root))]})

    # ---------- glossy picture pages: a second shot with the book moved, so the two lamps can be computed away ----------
    def _cone_logic(self, img: np.ndarray, cid: int, kind: str) -> bool:
        if kind != "page" or not self.s.get("glare_second_shot", True):
            return False
        cone = cone_share(img)
        if cone < (CONE_WORTH_IT / 2 if picture_share(img) >= PICTURE_WORTH_IT else CONE_WORTH_IT):      # many pictures: a little haze is enough; no haze: no second shot
            return False
        self.shift_pending = {"scan": cid, "kind": "cone", "pos": self._page_pos(cid), "shots": 1}
        self._cone_picture = img
        self.status = "Glossy picture - move the book a few centimetres up or down for a second shot"
        self.event("shift_needed", {"scan": cid, "about": "cone"})
        return True

    def _cone_shot(self, data: bytes, img: np.ndarray):
        """Merge a further shot with the book moved slightly, to clear the lamp reflections.

        The shot is kept only if the page really moved; a second attempt is requested while it still pays off.
        """
        pend = self.shift_pending
        self.status = "Checking reflections …"
        moved: list[float] = []
        before = cone_share(self._cone_picture)
        combined = clear_cones(self._cone_picture, img, moved)
        self.last_capture_small, self.last_capture_img = Q.small_gray(img), img
        self.state = "wait_turn"
        short = not moved or moved[0] < 0.025                        # the lamps still cover the same spots
        left = cone_share(combined)
        if not short:
            self._attach(pend["scan"], data, pend["shots"])
            self._cone_picture, pend["shots"] = combined, pend["shots"] + 1
        pend["asked"] = pend.get("asked", 0) + 1
        if self.shift_pending is not pend:                           # skipped meanwhile: do not ask again
            return
        if pend["asked"] < 2 and (short or (left >= CONE_WORTH_IT and left < 0.8 * before)):
            self.status = ("Hardly moved - move the book a bit further" if short else
                           "Good - move the book once more, in another direction")
            self.event("shift_needed", {"scan": pend["scan"], "about": "cone"})
            return
        self.shift_pending = None
        self.status = "Second capture - the reflection will be removed" if pend["shots"] > 1 else "Stopping here - turn the page"
        self.event("shift_done", {"about": "cone"})

    @staticmethod
    def _small_view(img: np.ndarray, cover: bool) -> np.ndarray:
        """Reduced picture to judge how much glare is left (the export works on full resolution)."""
        small = cv2.resize(img, (1536, int(img.shape[0] * 1536 / img.shape[1])), interpolation=cv2.INTER_AREA)
        return flatten_cover(small, quick=True) if cover else small

    def _save_second(self, data: bytes, img: np.ndarray):
        """Further shots against reflections create no pages: they are stored next to the capture they repair."""
        pend = self.shift_pending
        n = pend["shots"]
        self._attach(pend["scan"], data, n)
        self.last_capture_small = Q.small_gray(img)
        self.status = "Checking reflections …"
        self._glare_picture, _ = merge_glare(self._glare_picture, self._small_view(img, self._glare_cover), on_book=not self._glare_cover)
        left = float((glare_map(self._glare_picture) > 0).mean())
        self._glare_stale = self._glare_stale + 1 if left > 0.8 * pend["left"] else 0
        pend.update(shots=n + 1, left=round(left, 4))
        self.state = "wait_turn"
        if left <= GLARE_WORTH_IT:
            self.status, done = "Enough captures - the reflections are gone", True
        elif n + 1 >= GLARE_MAX_SHOTS or self._glare_stale >= 2:
            self.status, done = "Stopping here - some reflections remain (change the lamp or the angle)", True
        else:
            self.status, done = ("Good - move the book once more" if not self._glare_stale else
                                 "Hardly any change - move or turn the book further"), False
        if done:
            self.shift_pending = None
        self.event("shift_done" if done else "shift_needed", {"about": "glare", "shots": n + 1, "left": pend["left"]})

    def _page_pos(self, cid: int, part: str | None = None) -> int | None:
        for i, q in enumerate(self.p.pages(), 1):
            if q.capture_id == cid and (part is None or q.part == part):
                return i
        return None

    def _shift_logic(self, img: np.ndarray, cid: int):
        """Default for maps/posters/graphics: ask for a second, slightly shifted capture and stitch both."""
        if not self.s.get("shift_second_shot", True):
            return
        parts = Q.special_parts(img, self.layout)
        if self.shift_pending:
            pend = self.shift_pending
            self.shift_pending = None
            part = pend["part"]
            a, b = self._page_pos(pend["scan"], part), self._page_pos(cid, part if part in ("L", "R") else None)
            if a and b and a != b:
                self.p.set_stitch([a, b])
                self.status = f"Second capture - pages {a} + {b} will be stitched"
                self.event("shift_done", {"positions": [a, b]})
            return
        special = {k: v for k, v in parts.items() if v > 0.2}
        if special and not (Q.analyze(img, full_sharpness=False).touches
                            or max(glare_share(img, self.layout).values(), default=0.0) >= GLARE_WORTH_IT):
            return                      # the whole picture is there and clear: one capture is enough
        if special and self.layout == "double" and closed_book(img, False, False)[0]:
            return                      # a closed book, not a map: further shots of it find together on their own
        if special:
            part = max(special, key=special.get)
            self.shift_pending = {"scan": cid, "part": part, "pos": self._page_pos(cid, part), "reason": "coloured page (map/poster/graphic)"}
            self.status = "Map/poster detected - please shift the book slightly and capture again"
            self.event("shift_needed", {"scan": cid, "part": part})

    def answer_suggestion(self, accept: bool):
        """The user answers "as spine?" (the API thread only queues it; the capture thread does the work)."""
        if self.suggest:
            self._actions.append("accept" if accept else "decline")

    def _run_actions(self):
        while self._actions:
            act = self._actions.popleft()
            sg, self.suggest = self.suggest, None
            if act != "accept" or not sg or self.last_capture_img is None or self.shift_pending:
                self.event("suggest_declined", {"about": sg and sg["kind"]})
                continue
            pos = self._page_pos(sg["scan"])
            self.kind, self.replace = "spine", pos            # the same picture again, now as a spine: replaces the page
            self._save(self.last_capture_img, None)
            self.pages_total = len(self.p.pages())
            self.event("suggest_accepted", {"about": "spine", "scan": sg["scan"]})

    def _check_deadline(self):
        """A second-capture procedure (spine, reflections, glossy) never holds the capture back for long: after a while
        the program takes what it has and goes on."""
        sp = self.shift_pending
        if sp is None:                                          # the pictures of a finished procedure (up to seven of full size) are given back; here, in the thread that uses them
            self._spine_shots, self._sheet_shots, self._cone_picture, self._glare_picture = [], [], None, None
        if sp and sp.get("deadline") and time.time() > sp["deadline"]:
            kind = sp.get("kind")
            self.shift_pending = None
            self.status = "Stopping here - turn the page" if kind != "spine" else "Spine: stopping here - lay the book down again"
            self.event("shift_timeout", {"about": kind, "after_s": PENDING_SECONDS})

    def skip_shift(self):
        if self.shift_pending:
            self.shift_pending = None
            self.status = "Second capture skipped"
            self.event("shift_skipped", {})

    def _wait_for_focus(self, cam: Camera, timeout: float = 8.0):
        """The height under the camera changed: wait until the sharpness has stopped changing (autofocus settled)."""
        status, self.status = self.status, "Focusing …"
        t_focus = time.time()
        cam.refocus()
        seen: list[float] = []
        _, seq, _ = cam.latest()
        t = time.time()
        while time.time() - t < timeout and not self._stop.is_set():
            f, seq, _ = cam.wait_new(seq)
            if f is None:
                continue
            seen.append(focus_score(f))
            if len(seen) >= 4 and max(seen[-4:]) - min(seen[-4:]) < 0.04 * max(seen[-4:]) and time.time() - t > 1.5:
                break
            time.sleep(0.3)
        waited = time.time() - t_focus
        self._why("focus", "waited until the autofocus settled" if waited < timeout else "gave up waiting for the autofocus",
                  seconds=waited, readings=[round(x) for x in seen[-6:]], timeout=timeout)
        self.status = status

    def _assess(self, img: np.ndarray) -> dict:
        usual = float(np.median(self._widths)) if len(self._widths) >= 3 else None
        return BLUR.assess(img, usual)

    def _still_focusing(self, blurred: dict) -> bool:
        """Soft all over, and no sharp picture in this session yet: that is the autofocus (the first pages of a book are half empty, there is little for it
        to hold on to), not the hand at the book. Waited for once per session, FOCUS_PATIENCE seconds at most: a camera that is never sharper goes on after that."""
        if self._widths or blurred["where"] != "all":
            return False
        now = time.time()
        if self._focus_until is None:
            self._focus_until = now + FOCUS_PATIENCE
        return now < self._focus_until

    def _judged(self, blurred: dict):
        """After a capture is stored: remember how sharp this set-up is, or say that this one is not."""
        self._blur_retried = False
        if not blurred["soft"]:
            if blurred["width"]:
                self._widths = [*self._widths[-19:], blurred["width"]]
            return
        cid = self.last_scan_id
        if not self._widths:
            blurred = {**blurred, "focusing": True}              # noted for the check, but not said aloud
        code = "blurred_part" if blurred["partial"] else "blurred_shot"
        try:
            row = self.p.db.execute("SELECT info FROM captures WHERE id=?", (cid,)).fetchone()
            self.p.db.execute("UPDATE captures SET info=? WHERE id=?", (json.dumps({**json.loads(row["info"] or "{}"), "blur": blurred}), cid))
            msg, act = V.describe(code, {})
            self.p.db.execute("INSERT OR REPLACE INTO advice(capture_id, kind, part, code, severity, message, action, params, created) VALUES (?,?,?,?,?,?,?,?,?)",
                              (cid, "shot", "", code, "error", msg, act, json.dumps({"focusing": True} if blurred.get("focusing") else {}), time.time()))
        except Exception:  # noqa: BLE001
            swallowed("engine._judged")
        self._why("blurred", "saved, but not sharp", scan=cid, **blurred)
        self.event("blurred", {"scan": cid, "where": blurred["where"]})

    def _burst_frames(self) -> int:
        """How many pictures a burst takes: a full picture is about 50 MB, so a small computer takes fewer."""
        return max(3, min(int(self.s["burst_frames"]), int(memory_gb()) or 8))

    def _calm(self) -> float:
        """The calm time before a capture; with many pictures to choose from it may be shorter."""
        return min(self.s["settle_s"], 0.4) if self.s.get("burst_mode") else self.s["settle_s"]

    def _collect(self, cam: Camera) -> list:
        """The pictures of a burst mode capture: first all of them, as fast as they come, then judged. A picture in motion
        is left out. Returns (score, frame, report), empty if nearly all moved."""
        got, ref, n = [], None, self._burst_frames()
        _, seq, _ = cam.latest()
        for _ in range(n):
            f, seq, _ = cam.wait_new(seq)
            if f is None:
                continue
            sg = Q.small_gray(f)
            if ref is None or Q.motion(sg, ref) <= self.s["motion_on"]:
                got.append(f)
                ref = sg
        if len(got) < max(2, n // 3):
            return []
        out = []
        for f in got:
            rep = Q.analyze(f)
            out.append((rep.score, f, rep))
        return Q.rank_burst(out)

    def _burst(self, cam: Camera, why: str = "calm after movement"):
        """Take a burst and decide whether to keep it.

        Frames are ranked by the quality score and the best one without a hand on the text wins. It is then refused if
        the page was not turned, is nearly identical to the last capture, or the book fills the frame. Every decision is
        logged with its numbers, so a missed page can be explained afterwards.
        """
        if self.refocus or self.kind in (*OUTSIDE, *EXTRA) or (self.shift_pending or {}).get("kind") in ("spine", *EXTRA):
            self._wait_for_focus(cam)
            self.refocus = False
        self.burst_saved = False
        at_edge = bool(self._edge_since) and time.time() - self._edge_since > EDGE_WAIT_S
        if self._in_the_book(cam):
            return
        self._hooks("before_capture", wait=HK.BEFORE_WAIT)
        many = bool(self.s.get("burst_mode")) and self.kind == "page"
        n = self._burst_frames() if many else max(1, int(self.s["auto_shots"]))
        self._why("burst", why, frames=n, motion=self.motion, capture_kind=self.kind, mode=self.mode)
        frames, ref = [], None
        _, seq, _ = cam.latest()
        if many:
            frames = self._collect(cam)
            if not frames:
                self.state, self.status = "moving", "Motion - waiting for calm"
                return
        for i in range(0 if many else n):
            f, seq, _ = cam.wait_new(seq)
            if f is None:
                continue
            sg = Q.small_gray(f)
            if ref is not None and Q.motion(sg, ref) > self.s["motion_on"]:
                self._why("burst_aborted", "the picture moved during the burst", frame=i + 1, motion=Q.motion(sg, ref), limit=self.s["motion_on"])
                self.state, self.status = "moving", "Motion - waiting for calm"
                return
            ref = sg
            rep = Q.analyze(f)
            frames.append((rep.score, f, rep))
            if i < n - 1:
                time.sleep(self.s["auto_shot_gap_s"])
        if not frames:
            self._why("refused", "the camera delivered no frame")
            return
        if not many:
            frames.sort(key=lambda t: t[0], reverse=True)
        measured, clear = [], []
        for t in frames:                      # best frame first; the others are only looked at if it is blocked by a hand
            m = (False, 0.0, 0.0) if self.kind in (*OUTSIDE, *EXTRA) or (self.shift_pending or {}).get("kind") in EXTRA else hand_blocks(t[1])   # a holding hand is fine for a cover or a spine
            measured.append(m)
            if not m[0]:
                clear.append(t)
                break
        if not clear:
            self._keep_refused(frames[-1][1], "a hand covers the text or lies far on the page in every frame")
            self._why("refused", "a hand covers the text or lies far on the page in every frame", on_page=[round(m[1], 4) for m in measured],
                      on_text=[round(m[2], 4) for m in measured], limit_page=HAND_ON_PAGE, limit_text=HAND_ON_TEXT)
            self.state, self.status = "moving", "Please take your hand off the text"
            return
        _, best, rep = clear[0]
        blurred = None
        if self.s.get("blur_check", True) and self.kind == "page":
            blurred = self._assess(best)
            for t in frames:                                   # another picture of the burst may be sharp where this one is not
                if not blurred["soft"]:
                    break
                if t[1] is best or hand_blocks(t[1])[0]:
                    continue
                other = self._assess(t[1])
                if not other["soft"]:
                    best, rep, blurred = t[1], t[2], other
            if blurred["soft"] and self._still_focusing(blurred):  # the camera has just started: it is waited for, nobody is asked to do anything
                cam.refocus()
                self._why("refused", "soft picture: the camera is still focusing", **blurred)
                self.state, self.status = "moving", "Focusing …"
                return
            if blurred["soft"] and not self._blur_retried:      # once more by itself, before anything is kept
                self._blur_retried = True
                self._why("refused", "soft picture: trying once more", **blurred)
                self.state, self.status = "moving", "Not sharp - hold still, trying once more"
                return
        scores = [round(t[0], 1) for t in frames]
        same = UNJUDGED
        if (self.kind == "page" and not self.shift_pending and self.last_capture_img is not None and self.s.get("page_identity", True)):
            same = same_page(self.last_capture_img, best)
            if same > SAME_PAGE and not other_view(self.last_coverage, rep.coverage):
                self._keep_refused(best, "same page as the last capture (nothing was turned)")
                self._why("refused", "same page as the last capture (nothing was turned)", same_page=same, limit=SAME_PAGE)
                self.state, self.status = "wait_turn", "This page is already saved in good quality - please turn the page"
                self.rejected += 1
                self.last_capture_small = Q.small_gray(best)          # where the book lies now
                return
        # two pages of running text differ very little as a whole picture: only ask this where the content cannot tell
        if self.last_capture_small is not None and not self.shift_pending and same == UNJUDGED and not at_edge:
            diff = Q.motion(Q.small_gray(best), self.last_capture_small)
            if diff < self.s["duplicate_thresh"]:
                self._keep_refused(best, "the picture hardly differs from the last capture")
                self._why("refused", "the picture hardly differs from the last capture", difference=diff, limit=self.s["duplicate_thresh"])
                self.state, self.status = "wait_turn", "This page is already saved in good quality - please turn the page"
                self.rejected += 1
                return
        if len(rep.touches) >= 3 and self.kind == "page" and not self.shift_pending and not at_edge:
            self._keep_refused(best, "the book touches three picture borders (lifted or too close)")
            self._why("refused", "the book touches three picture borders (lifted or too close)", touches=rep.touches, coverage=rep.coverage)
            self.state, self.status = "wait_turn", "The book fills the frame on three sides - lay it in the middle or raise the scanner"
            self.last_capture_small = Q.small_gray(best)          # where the book lies now: without it the next look took it for a turned page and shot again and again (nine times in 15 s)
            self._edge_since = self._edge_since or time.time()
            self.rejected += 1
            return
        if not self._identify(best, rep):
            return
        self.report = rep
        self._why("capture", "saved", score=rep.score, burst_scores=scores, sharpness=rep.sharpness, brightness=rep.brightness, light=rep.light,
                  coverage=rep.coverage, touches=rep.touches)
        before = self.last_scan_id
        self._save(best, rep, {"burst": [round(t[0], 2) for t in frames]})
        if blurred and self.last_scan_id != before:
            self._judged(blurred)
        self._remember(best)
        if many and self.last_scan_id != before:                  # a new capture: keep the next best beside it
            self._keep_shots([t[1] for t in frames if t[1] is not best][:int(self.s["burst_keep"])])
        self.burst_saved, self._edge_since = True, None

    def _keep_shots(self, pictures: list):
        try:
            SHOTS.keep(self.p.root, self.last_scan_id, [encode_jpeg(f, self.s["jpeg_quality"]) for f in pictures])
        except Exception:  # noqa: BLE001
            swallowed("engine._keep_shots")

    def _watch_folios(self, img: np.ndarray):
        """Reads the page numbers off the picture just saved and says at once when pages were turned past."""
        try:
            with self._folio_lock:
                waiting = bool(self.folios.open)
                skipped = self.folios.seen(read_pair(img, self.folios.expected))
                caught_up = waiting and not self.folios.open
            if skipped:
                name = f"{skipped[0]}-{skipped[-1]}" if len(skipped) > 1 else str(skipped[0])
                self._why("skipped", "page numbers were passed over", pages=skipped)
                self.event("pages_skipped", {"pages": name})
            elif caught_up:
                self.event("pages_caught_up", {})
        except Exception:  # noqa: BLE001
            swallowed("engine._watch_folios")

    def _keep_refused(self, img: np.ndarray, reason: str):
        """A refused picture can be looked at and taken over after all (core/refused.py)."""
        try:
            refused.keep(self.p.root, encode_jpeg(img, self.s["jpeg_quality"]), reason, self.last_scan_id)
        except Exception:  # noqa: BLE001
            swallowed("engine._keep_refused")

    def _remember(self, img: np.ndarray):
        """Fingerprint of what was just saved (the capture id is the latest one)."""
        if self.last_scan_id is not None and self.kind == "page":
            try:
                self.ident.put(self.last_scan_id, getattr(self, "_fp_now", None) or fingerprint(img))
            except Exception:  # noqa: BLE001
                swallowed("engine._remember")
        self._fp_now = None

    def _coverage_of(self, cid: int):
        row = self.p.db.execute("SELECT info FROM captures WHERE id=?", (cid,)).fetchone()
        try:
            return (json.loads(row["info"] or "{}").get("report") or {}).get("coverage") if row else None
        except (ValueError, TypeError):
            return None

    def _other_page(self, img: np.ndarray, old_file: str, book: list, position: int) -> int | None:
        """A retake that shows another page than the one it was meant for (the book was turned on meanwhile) must not push that page out of the book.
        Returns the position behind which the picture belongs instead, None when it may replace. Pages with too little on them to compare are replaced as asked."""
        try:
            old = cv2.imread(str(self.p.root / old_file))
            a, b = (fingerprint(x) if x is not None else None for x in (old, img))
            if not a or not b or min(len(a["desc"]), len(b["desc"])) < 100:
                return None
            score = match(a, b)
        except Exception:  # noqa: BLE001
            swallowed("engine._other_page")
            return None
        if score >= SURE:
            return None
        cap = book[position - 1].capture_id
        self._why("identity", "a retake that shows another page: nothing is replaced", match=score, limit=SURE, position=position)
        return max(i for i, q in enumerate(book, 1) if q.capture_id == cap)

    def _note_repeat(self, img: np.ndarray, rep) -> None:
        """A picture taken by hand is always kept. But when it shows pages that are already in the book, say so now (the export keeps the
        sharper of the two and puts the other into the bin), and write it down: this is the case that used to pass without a trace."""
        if self.kind != "page" or self.shift_pending or not self.s.get("page_identity", True):
            return
        try:
            fp = fingerprint(img)
            self._fp_now = fp
            cid, score = self.ident.find(fp)
            if cid is None or score < REPEAT_NOTE or other_view(self._coverage_of(cid), getattr(rep, "coverage", None)):
                return
            pos = next((i for i, q in enumerate(self.p.pages(), 1) if q.capture_id == cid), None)
            self._why("identity", "taken by hand: the pages are already in the book (kept; the export keeps the sharper shot)", same_as_scan=cid, position=pos, match=score)
            self.event("info", {"message": f"These pages are already in the book (position {pos}): both are kept, the export uses the sharper one"})
        except Exception:  # noqa: BLE001
            swallowed("engine._note_repeat")

    def _flawed(self, cid: int) -> str:
        """Why the shot in the book is worth taking again: "marked" (retake), "hand" (over the print), "low" (poor picture), or "" when it is fine."""
        if any((q.overrides or {}).get("mark") == "retake" for q in self.p.pages() if q.capture_id == cid):
            return "marked"
        row = self.p.db.execute("SELECT info FROM captures WHERE id=?", (cid,)).fetchone()
        try:
            info = json.loads((row["info"] if row else None) or "{}")
        except ValueError:
            info = {}
        try:
            seen = json.loads((self.p.root / "cache" / "hands.json").read_text()).get(str(cid)) or [None, 0]
        except (OSError, ValueError):
            seen = [None, 0]
        if max(float(info.get("hand_on_text") or 0), float(seen[1] or 0)) >= HAND_ON_TEXT:
            return "hand"
        score = (info.get("report") or {}).get("score")
        return "low" if score is not None and score < 75 else ""

    def _say_known(self, cid: int, position: int) -> str:
        """"Already saved", with the number that is printed on the page. The place in the book must not pass for it: "page 65" while page 44 lies there sounds
        like a mistake, and the picture was then taken by hand all the same (four times in two books)."""
        pages = [x for x in self.p.pages() if x.capture_id == cid]
        try:
            live = json.loads((self.p.root / "cache" / "live_labels.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):                          # nothing read yet
            live = {}
        numbers = [str((x.overrides or {}).get("label") or x.label or live.get(x.key) or "") for x in pages]
        numbers = [n for n in numbers if n.isdigit()]
        if len(numbers) == 2:
            return f"Pages {numbers[0]}-{numbers[1]} are already saved in good quality - please turn to a new page"
        if numbers:
            return f"Page {numbers[0]} is already saved in good quality - please turn to a new page"
        if cid == self.last_scan_id:
            return "This page was just taken and is already saved - please turn the page"
        return f"This page (position {position}) is already saved in good quality - please turn to a new page"

    def _in_the_book(self, cam) -> bool:
        """Asked by the automatic mode before it takes a picture: do these pages stand in the book already? Then nothing is taken and the status says so.
        A page with a flaw is taken again, and all of them are with the setting `repeat_shots`; the button, key or pedal takes a picture in any case."""
        if (self.mode != "auto" or self.fill or self.kind != "page" or self.shift_pending or self.replace is not None or self.after is not None
                or not self.s.get("page_identity", True) or self.p.setting("repeat_shots")):
            return False
        frame = cam.latest()[0]
        if frame is None:
            return False
        try:
            fp = fingerprint(frame)
            cid, score = self.ident.find(fp)
            if cid is None or score < SURE or half_repeat(fp, self.ident.get(cid)) or other_view(self._coverage_of(cid), self.report.coverage if self.report else None):
                return False
            at = next(((i, q) for i, q in enumerate(self.p.pages(), 1) if q.capture_id == cid), None)
            if at is None:                                     # it lies in the bin: the page is missing in the book
                return False
            flaw = self._flawed(cid)
        except Exception:  # noqa: BLE001
            swallowed("engine._in_the_book")
            return False
        if flaw:
            self._why("identity", "the page is already in the book, but that shot has a flaw: taken again", same_as_scan=cid, position=at[0], match=score, flaw=flaw)
            return False
        self._why("waiting", "the page is already in the book: no picture is taken", same_as_scan=cid, position=at[0], match=score)
        self.state, self.status = "wait_turn", self._say_known(cid, at[0])
        self.last_capture_small = Q.small_gray(frame)          # where the book lies now: the next turn is told from here
        return True

    def _identify(self, img: np.ndarray, rep) -> bool:
        """By content: is this page already in the book (anywhere, not only the last capture)? A better shot replaces the old
        one, a worse one is not kept. Returns False if the capture should not be saved."""
        self._fp_now = None                                # never file an earlier picture's fingerprint under this capture
        if self.fill or self.kind != "page" or self.shift_pending or self.replace is not None or self.after is not None or not self.s.get("page_identity", True):
            return True
        try:
            fp = fingerprint(img)
            self._fp_now = fp
            cid, score = self.ident.find(fp)
        except Exception as e:  # noqa: BLE001
            self._why("identity", f"comparison failed: {e}")
            return True
        if cid is None:
            self._why("identity", "a new page (no earlier capture shows it)", best_match=score, limit=SAME_IDENTITY)
            return True
        try:
            j = judge(self.p, self.ident, fp, rep.score, getattr(rep, "coverage", None))
        except Exception as e:  # noqa: BLE001 - whatever goes wrong while comparing: the picture is kept and the scan goes on
            swallowed("engine._identify")
            self._why("identity", f"comparison failed: {e}")
            return True
        if j["verdict"] == "new":
            if j.get("half"):
                self._why("identity", f"the {j['half']} page is already in the book (position {j['position']}), the other one is new: the shot is kept",
                          same_as_scan=cid, position=j["position"], match=score, half=j["half"])
            return True
        pos, old = j["position"], j["old_score"]
        better = j["verdict"] == "replace" or self._flawed(cid) in ("marked", "hand")      # the score does not see a hand; this shot has none
        if better:
            self._why("identity", "the page is already in the book: the new shot replaces it (it is better)",
                      same_as_scan=cid, position=pos, match=score, new_score=rep.score, old_score=old)
            self.replace = pos
            return True
        self._keep_refused(img, "the page is already in the book and the new shot is not better")
        self._why("refused", "the page is already in the book and the new shot is not better", same_as_scan=cid, position=pos, match=score,
                  new_score=rep.score, old_score=old)
        self.state, self.status = "wait_turn", self._say_known(cid, pos)
        self.rejected += 1
        self.last_capture_small = Q.small_gray(img)
        return False

    def _drive_gone(self) -> bool:
        hold = getattr(self, "_hold", None)
        return hold is not None and hold.lost()

    def _wait_for_drive(self) -> bool:
        """The drive of the book went away: wait for it and open the book anew. False: the scan was stopped meanwhile, the book stays closed."""
        root = self.p.root
        self.state, self.status = "wait_drive", "The drive of this book is gone - please wait, the scan goes on by itself when it is back"
        self.event("info", {"message": self.status})
        self.p.db.close()
        back = drive.Return(root)
        try:
            while not back.steady():
                if self._stop.wait(0.25):
                    return False
                self.hub.touch()
        finally:
            back.stop()
        again = Project.open(str(root))
        again.lock()
        again.db.execute("PRAGMA synchronous=FULL")
        self.p, self._hold = again, drive.Hold(root)
        self._trigger.clear()
        self.state, self.status = "wait_turn", "The drive is back - the scan goes on"
        self.event("info", {"message": self.status})
        return True

    def _add(self, data: bytes, layout: str, info: dict, **where) -> tuple[int, list[int]]:
        """Puts a picture into the book. When its drive goes away over it, the picture waits beside the book, on the disk of this computer, until the drive is back."""
        try:
            return self.p.add_capture(data, self.sid, self.mode, layout, info, **where)
        except (OSError, sqlite3.Error):
            if not self._drive_gone():
                raise
            kept = self._rescue(data)
            if not self._wait_for_drive():
                raise
        sha = hashlib.sha256(data).hexdigest()
        row = self.p.db.execute("SELECT id, info FROM captures ORDER BY id DESC LIMIT 1").fetchone()
        if row and json.loads(row["info"] or "{}").get("sha256") == sha:            # it had arrived just before
            got = row["id"], [q.id for q in self.p.pages() if q.capture_id == row["id"]]
        else:
            got = self.p.add_capture(data, self.sid, self.mode, layout, info, **where)
        kept.unlink(missing_ok=True)
        return got

    def _rescue(self, data: bytes) -> Path:
        """A picture the project cannot take (disk gone or full) goes to the local Scans folder: nothing is lost."""
        folder = places.main() / "_rescue" / self.p.name
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{time.strftime('%Y%m%d-%H%M%S')}-{int(time.time() * 1000) % 1000:03d}.jpg"
        path.write_bytes(data)
        return path

    def _check_setup(self, cam):
        """Look at the set-up once before pages are saved; what is wrong can be put right while nothing is lost."""
        try:
            frame, _, _ = cam.latest()
            if frame is None:
                return
            report = Q.analyze(frame)
            self.setup = setup_check.evaluate(report, glare_share(frame, self.layout), setup_check.earlier(self.p))
            self.event("setup", {"items": self.setup})
        except Exception:  # noqa: BLE001
            swallowed("engine._check_setup")          # advice only: a scan never fails over it

    def _prepare_run(self, p, cam):
        """Checks before the loop: disk space, consistency of the project, the resume note, the session, the picture that already lies there, the setup check and the knock trigger."""
        low = free_gb(p.root)
        if low < DISK_STOP_GB:
            raise RuntimeError(f"Disk almost full ({low:.1f} GB free) - free some space before scanning")
        if low < DISK_WARN_GB:
            self.event("info", {"message": f"Only {low:.1f} GB free: that is room for about {int(low * 1000 / CAPTURE_MB)} more captures"})
        for m in p.check_consistency():
            self.event("info", {"message": m})
        note = p.resume_note() if self.after is None and self.replace is None else None
        if note:
            self.event("info", {"message": note})
        self.sid = p.start_session(self.mode, self.layout)
        # Auto mode: what lies under the camera when the scan starts is a page too. Remember the last stored capture so that
        # an unchanged book (resuming) is not captured twice, but a new spread is captured right away.
        self.initial = self.mode == "auto"
        last = p.last_capture()
        if last is not None:
            try:
                img0 = cv2.imread(str(p.root / last["file"]))
                if img0 is not None:
                    self.last_capture_small = Q.small_gray(img0)
                    self.last_capture_img = img0
            except Exception:  # noqa: BLE001
                swallowed("engine._run")
        self.status = "Ready - turn the page" if self.mode == "auto" else "Ready - space bar / key"
        self.event("started", {})
        if self.once:
            self.status = "Capturing …"
            self._trigger.set()
        elif self.s.get("setup_check", True):
            self._check_setup(cam)
        self.knock = None
        if self.s.get("knock_trigger") and not self.once:
            from .audio import KnockListener
            self.knock = KnockListener(self.trigger, ratio=float(self.s.get("knock_ratio", 6.0)))

    def _not_calm(self) -> bool:
        """The picture is not calm: a real jump (above the limit for a page turn) or movement that stays over the calm limit for a while. The
        automatic mode used to start the waiting again with every single frame above the calm limit: a page that settles with a flutter
        (values between 0.7 and 3 for ten seconds, no hand in the picture) kept it waiting for 10 to 14 seconds a page (the Assembler scan of
        2026-12-25); the average over half a second stays under the limit there."""
        return self.motion > self.s["motion_on"] or self.motion_avg > self.s["motion_off"] * CALM_MARGIN

    def _auto_step(self, cam, sg, last_motion_t):
        """One look of the automatic mode: the page turn cycle wait_turn, moving, settling, burst, driven by the motion between frames."""
        if self.paused or self.mode != "auto":
            return
        if self.state == "wait_turn" and self.initial:
            # first page of the session: capture it as soon as the scene is calm and a book is there
            if time.time() - last_motion_t >= self._calm() and self.report and self.report.coverage >= 0.08 and time.time() >= self._initial_after:
                self.initial = False
                if self._still_there(cam, sg):
                    self.status = "This page is already saved in good quality - please turn the page"
                else:
                    self.state, self.status = "burst", "Capturing the first page …"
                    self.refocus = True                      # the camera has just started: its autofocus may still be moving
                    self._burst(cam, "first page of the session: the scene is calm and a book lies there")
                    if not self.burst_saved and self.state in ("wait_turn", "moving"):
                        self.initial = True                       # refused (hand, too close): try again, do not wait for a page turn
                        self._initial_after = time.time() + 3.0
        elif self.state == "wait_turn":
            moved = self.motion > self.s["motion_on"]
            changed = (self.last_capture_small is not None and
                       Q.motion(sg, self.last_capture_small) > self.s["motion_on"] * 2)
            if moved or changed:
                self.state, self.status, self._edge_since = "moving", "Turning the page …", None
            elif self._edge_since and time.time() - self._edge_since > EDGE_WAIT_S:      # it is left lying like that: a page close to the edge is better than none
                self.state, self.status = "burst", "Capturing …"
                self._burst(cam, "the book stays at the edge of the picture: taken as it lies")
        elif self.state == "moving":
            if time.time() - last_motion_t > 0.15:
                self.state, self.status = "settling", "Hold still …"
        elif self.state == "settling":
            if self._not_calm():
                self.state, self.status = "moving", "Turning the page …"
            elif time.time() - last_motion_t >= self._calm():
                if self.report and self.report.coverage < 0.08:
                    if self.status != "No book detected":
                        self._why("waiting", "no book in the picture", coverage=self.report.coverage, limit=0.08)
                    self.status = "No book detected"
                elif self._hand_in_way(cam):
                    pass                                                  # a hand that rests over the page is calm, too: wait for it to go (the burst would only refuse it)
                else:
                    self._hand_since = None
                    self.state, self.status = "burst", "Capturing …"
                    self._burst(cam, f"calm for {self._calm()} s after a page turn")

    def _still_there(self, cam, sg) -> bool:
        """Does the page of the last capture still lie there when a scan starts? The print decides: two pages of running text differ little as a whole
        picture (4.8 to 5.5 between neighbours in a real book), so a page that was turned during a break used to wait in vain for its capture."""
        if self.last_capture_small is None:
            return False
        same, frame = UNJUDGED, cam.latest()[0]
        if self.last_capture_img is not None and frame is not None and self.kind == "page":
            same = same_page(self.last_capture_img, frame)
        diff = Q.motion(sg, self.last_capture_small)
        known = diff < self.s["duplicate_thresh"] if same == UNJUDGED else same > SAME_PAGE
        self._why("start", "the last page still lies there" if known else "another page lies there", same_page=round(float(same), 3), difference=round(float(diff), 2))
        return known

    HAND_WAIT_MAX = 10.0              # seconds the automatic mode waits for a hand to leave before it tries anyway

    def _hand_in_way(self, cam) -> bool:
        """True while a hand lies over the print (or far on a page without print) in the frame that would be captured now. The automatic mode waits
        for it to go instead of taking a burst that is refused (in one scan 11 of 30 automatic bursts were lost to a hand that stayed still)."""
        frame = cam.latest()[0]
        if frame is None or self.kind in (*OUTSIDE, *EXTRA) or (getattr(self, "shift_pending", None) or {}).get("kind") in EXTRA:
            return False
        since = getattr(self, "_hand_since", None)
        try:
            blocked, on_page, on_text = hand_blocks(frame)
        except Exception:  # noqa: BLE001
            swallowed("engine._hand_in_way")
            return False
        if not blocked:
            self._hand_since = None
            return False
        now = time.time()
        if since is None:
            self._hand_since = since = now
            self._why("waiting", "a hand is over the page: waiting for it to go", on_page=round(on_page, 4), on_text=round(on_text, 4))
            self.hand_waits = getattr(self, "hand_waits", 0) + 1
        if now - since > self.HAND_WAIT_MAX:
            return False
        self.status = "Take your hand out of the picture"
        return True

    def _handle_trigger(self, cam):
        """A key, pedal, knock or button press: one picture (or a burst) taken now and stored. True when a single picture was asked for and is done."""
        if self.kind in (*OUTSIDE, *EXTRA) or self.refocus or (self.shift_pending or {}).get("kind") in ("spine", *EXTRA):
            self._wait_for_focus(cam)
            self.refocus = False
        if not self.paused:
            self.status = "Capturing …"
            self._hooks("before_capture", wait=HK.BEFORE_WAIT)
            many = bool(self.s.get("burst_mode")) and self.kind == "page"
            shots = self._collect(cam) if many else []
            if shots:
                f = shots[0][1]
            else:
                _, sq, _ = cam.latest()
                f, _, _ = cam.wait_new(sq)
            blurred = None
            if f is not None and self.kind == "page" and self.s.get("blur_check", True):
                blurred = self._assess(f)
                for t in shots:
                    if not blurred["soft"]:
                        break
                    other = self._assess(t[1])
                    if not other["soft"]:
                        f, blurred = t[1], other
            if f is not None:
                self.report = Q.analyze(f)
                self._why("capture", "taken by hand (key, button or pedal)", score=self.report.score, sharpness=self.report.sharpness)
                # a picture taken by hand is always kept, beside the others: it never replaces one on a guess
                # (an unfolded flap looks like the folded one). "Retake" is there for replacing.
                self._fp_now = None
                self._note_repeat(f, self.report)
                before = self.last_scan_id
                self._save(f, self.report, {"trigger": "manual"})
                self._remember(f)
                if blurred and self.last_scan_id != before:
                    self._judged(blurred)
                if shots and self.last_scan_id != before:
                    self._keep_shots([t[1] for t in shots[1:1 + int(self.s["burst_keep"])]])
        # a single picture: done, unless it asks for a second one (reflections, a map to shift)
        if self.once and not self.shift_pending:
            return True
        return False

    def _handle_undo(self, p):
        """Undo: the last capture goes into the bin of the project and the counters go back."""
        if self.captured:
            cid, n = self.captured.pop()
            self.shift_pending = None
            p.trash_capture(cid)
            self.pages_total -= n
            if self.after is not None:
                self.after -= n
            self.last_capture_small = None
            self.last_keys, self.last_pos = [], None
            self.status = "Last capture discarded"
            self.event("undone", {"scan": cid, "total": self.pages_total})

    def _close_run(self, p, awake):
        """Whatever happened, the end of the scan: camera and lock released, the session closed, the check started."""
        awake.stop()
        if getattr(self, "knock", None):
            if self.knock.error:
                self.event("info", {"message": f"Knock trigger: {self.knock.error}"})
            self.knock.stop()
        self.hub.release()
        p = self.p                                          # (opened anew when its drive was away in between)
        try:
            p.end_session(self.sid)
            p.rebuild_pages_dir()
            p.write_json_mirror()
            p.unlock()
        except (OSError, sqlite3.Error):
            if not self._drive_gone():
                p.unlock()
                raise
            self.error = self.error or "The drive of this book is gone. Every saved page is in the book, it opens again when the drive is back"
        self.running = False
        self.status = "Stopped"
        self.event("stopped", {"captures": len(self.captured)})
        if self.on_end:
            try:
                self.on_end(self)
            except Exception as e:  # noqa: BLE001
                self.event("info", {"message": f"No message about the scan: {e}"})
        if self.on_finished and self.captured:
            try:
                self.on_finished(self.p.name)
            except Exception as e:  # noqa: BLE001
                self.event("info", {"message": f"Auto check not started: {e}"})

    def _run(self):
        """Body of the capture thread.

        Auto mode cycles through wait_turn -> moving -> settling -> burst, driven by frame-to-frame motion; manual mode
        waits for a trigger (key, pedal or knock). Disk space, project consistency and lock are checked up front.
        """
        p = self.p
        try:
            cam = self.hub.acquire(self.s)
        except Exception as e:  # noqa: BLE001
            self.error = str(e)
            self.status = "Camera not available"
            self.running = False
            p.unlock()
            self.event("error", {"message": str(e)})
            return
        awake = KeepAwake("jansbookscanner is scanning")
        try:
            self._prepare_run(p, cam)
            prev_small, last_motion_t, last_seq, rep_t, light_warned, last_tick = None, time.time(), -1, 0.0, None, 0.0
            while not self._stop.is_set():
                try:
                    self.hub.touch()
                    if self._drive_gone() and not self._wait_for_drive():
                        break
                    self._run_actions()
                    self._check_deadline()
                    frame, seq, frame_ts = cam.latest()
                    if frame_ts and time.time() - frame_ts > CAMERA_SILENT_S:      # unplugged or hung: say so, do not wait forever
                        raise RuntimeError("The camera delivers no more pictures - check the cable, then start the scan again")
                    if frame is not None and seq != last_seq:
                        last_seq = seq
                        sg = self.hub.small(frame)
                        now_m = time.time()
                        if prev_small is not None:
                            self.motion = Q.motion(sg, prev_small)
                            self.motion_avg += (self.motion - self.motion_avg) * min(1.0, (now_m - getattr(self, "_motion_t", now_m - 0.2)) / SMOOTH_S)
                        self._motion_t = now_m
                        self.hub.watched = (now_m, self.motion, self.motion_avg)
                        prev_small = sg
                        if self._not_calm():
                            last_motion_t = now_m
                        if time.time() - rep_t > 1.0:
                            self.report = Q.analyze(frame, full_sharpness=False)
                            rep_t = time.time()
                            self.hub.judged = (rep_t, self.report)
                            if time.time() - last_tick > 3.0:       # a heartbeat for the log: what the engine saw while it did nothing
                                last_tick = time.time()
                                r = self.report
                                _, on_page, on_text = hand_blocks(frame)
                                self._log({"t": time.time(), "kind": "tick", "state": self.state, "mode": self.mode, "paused": self.paused,
                                           "motion": round(self.motion, 2), "calm_for_s": round(time.time() - last_motion_t, 1),
                                           "coverage": round(r.coverage, 2), "brightness": round(r.brightness), "light": r.light,
                                           "pending": (self.shift_pending or {}).get("kind"), "hand_on_page": round(on_page, 4), "hand_on_text": round(on_text, 4)})
                            if self.report.light != light_warned and self.report.light != "ok":
                                self.event("light", {"text": Q.LIGHT_TEXT[self.report.light], "level": self.report.light_level})
                            light_warned = self.report.light
                        self._auto_step(cam, sg, last_motion_t)
                    if self._trigger.is_set():
                        self._trigger.clear()
                        if self._handle_trigger(cam):
                            break
                    if self._undo.is_set():
                        self._undo.clear()
                        self._handle_undo(self.p)
                    time.sleep(0.04)
                except (OSError, sqlite3.Error):              # (a picture being saved has waited already: `_add`)
                    if not self._drive_gone():
                        raise
                    if not self._wait_for_drive():
                        break
        except Exception as e:  # noqa: BLE001
            self.error = str(e)
            self.event("error", {"message": str(e)})
        finally:
            self._close_run(p, awake)
