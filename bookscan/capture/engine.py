"""Headless scan engine: runs in the background, controllable via the API (start/pause/mode/trigger/undo/stop)."""
from __future__ import annotations

import threading
import time
from collections import deque

import cv2
import numpy as np

from . import quality as Q
from .presence import HAND_SHARE, SAME_PAGE, hand_share, same_page
import os

from ..imaging.spine import ends_visible, flatten_spine, focus_score, spine_quad, standing_spine, stitch_spine
from ..imaging.gloss import CONE_WORTH_IT, PICTURE_WORTH_IT, clear_cones, cone_share, picture_share, GLARE_MAX_SHOTS, GLARE_WORTH_IT, flatten_cover, glare_map, glare_share, merge_glare
from .camera import Camera, FakeCamera, encode_jpeg
from ..core.project import Project
from ..core.system import KeepAwake, free_gb


DISK_STOP_GB, DISK_WARN_GB, CAPTURE_MB = 1.0, 8.0, 12.0       # stop / warn thresholds; typical size of a capture with its cache


class CameraHub:
    """Share one camera between preview and scan. Released again when idle."""

    def __init__(self, idle_s: float = 25.0):
        self.cam: Camera | None = None
        self.lock = threading.Lock()
        self.users = 0
        self.last_use = 0.0
        self.idle_s = idle_s
        self.error: str | None = None
        self.settings = {"camera_name": "ET13S", "width": 4608, "height": 3456, "warmup_s": 1.5}
        threading.Thread(target=self._reaper, daemon=True).start()
        self.overlay = OverlayWorker(self)

    def acquire(self, settings: dict | None = None) -> Camera:
        with self.lock:
            if settings:
                self.settings.update({k: settings[k] for k in ("camera_name", "width", "height", "warmup_s") if k in settings})
            self.users += 1
            self.last_use = time.time()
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

    @property
    def active(self) -> bool:
        return self.cam is not None


class OverlayWorker:
    """Slowly (≈ 1x/s) computes book outline, objects (clamps, fingers, weights) and gutter for the live preview.

    Runs only while someone fetches the preview. All coordinates are relative (0..1)."""

    def __init__(self, hub: "CameraHub"):
        self.hub = hub
        self.cfg = {"book": True, "objects": True, "spine": True}
        self.data: dict = {"t": 0.0}
        self.demand = 0.0
        self.busy_ms = 0
        threading.Thread(target=self._loop, daemon=True).start()

    def want(self):
        self.demand = time.time()

    def _loop(self):
        from ..imaging import geometry as G
        from ..imaging import objects as O
        while True:
            time.sleep(0.4)
            cam = self.hub.cam
            if cam is None or time.time() - self.demand > 3.0 or not any(self.cfg.values()):
                continue
            f, _, _ = cam.latest()
            if f is None:
                continue
            t0 = time.time()
            try:
                W = 960
                sm = cv2.resize(f, (W, int(f.shape[0] * W / f.shape[1])), interpolation=cv2.INTER_AREA)
                H = sm.shape[0]
                out: dict = {"t": time.time()}
                paper = G.paper_mask(sm)
                if paper.mean() > 255 * 0.04:
                    cs, _ = cv2.findContours(paper, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                    big = [c for c in cs if cv2.contourArea(c) > 0.012 * H * W]
                    if big:
                        hull = cv2.convexHull(np.vstack(big))
                        out["book"] = (hull.reshape(-1, 2) / [W, H]).round(4).tolist()
                    if self.cfg["objects"]:
                        om = O.detect_objects(sm, paper)
                        ocs, _ = cv2.findContours(om, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                        polys = []
                        for c in ocs:
                            if cv2.contourArea(c) > 0.0008 * H * W:
                                a = cv2.approxPolyDP(c, 0.004 * cv2.arcLength(c, True), True)
                                polys.append((a.reshape(-1, 2) / [W, H]).round(4).tolist())
                        out["objects"] = polys
                        out["object_frac"] = round(float((om > 0).mean()), 3)
                    if self.cfg["spine"]:
                        g = cv2.cvtColor(sm, cv2.COLOR_BGR2GRAY)
                        a, b, st = G.find_spine(g, paper)
                        if st > 3:
                            out["spine"] = [b / W, 0.0, (a * H + b) / W, 1.0]
                self.data = out
            except Exception:  # noqa: BLE001
                pass
            self.busy_ms = int((time.time() - t0) * 1000)


class ScanEngine:
    def __init__(self, hub: CameraHub, project: Project, mode: str | None = None,
                 after: int | None = None, replace: int | None = None):
        self.hub = hub
        self.p = project
        self.s = project.settings()
        self.mode = mode or self.s["mode"]
        self.layout = self.s["layout"]
        self.after = after
        self.replace = replace
        self.paused = False
        self.running = False
        self.state = "wait_turn"
        self.status = "Starting camera …"
        self.pages_total = len(project.pages())
        self.captured: list[tuple[int, int]] = []     # (scan id, number of pages)
        self.rejected = 0
        self.report: Q.FrameReport | None = None
        self.motion = 0.0
        self.events: deque = deque(maxlen=200)
        self.ev_id = 0
        self.t_start = time.time()
        self.times: deque = deque(maxlen=30)
        self.centers: deque = deque(maxlen=12)      # where the book lay in the latest captures
        self._trigger = threading.Event()
        self._stop = threading.Event()
        self._undo = threading.Event()
        self._thread: threading.Thread | None = None
        self.sid: int | None = None
        self.last_capture_small: np.ndarray | None = None
        self.last_scan_id: int | None = None
        self.error: str | None = None
        self.shift_pending: dict | None = None      # map/poster detected -> a second, shifted capture is expected
        self.kind = "page"                          # "page" | "glossy" | "cover" (closed book) | "spine" (standing)
        self.refocus = False
        self.last_capture_img: np.ndarray | None = None
        self.initial = False                        # auto mode: capture the page that lies there when the scan starts
        self.on_finished = None                     # callback(project name) after the scan ended with new captures

    # ---------- control (from API threads) ----------
    def start(self):
        self.p.lock()
        self.running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def trigger(self):
        self._trigger.set()

    def undo(self):
        self._undo.set()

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
        """What the next captures are. Cover switches back to normal pages after one capture, glossy stays on."""
        if kind in ("page", "glossy", "cover", "spine"):
            self.refocus = kind != self.kind                  # another height: wait until the camera is sharp again
            self.kind = kind
            self.event("kind", {"kind": kind})

    def set_mode(self, mode: str):
        if mode in ("auto", "manual"):
            self.mode = mode
            self.initial = mode == "auto"          # a page may already lie there; the unchanged-page check prevents duplicates
            self.state = "wait_turn"
            self.status = "Ready - turn the page" if mode == "auto" else "Ready - space bar / key"
            self.event("mode", {"mode": mode})

    def event(self, kind: str, data: dict | None = None):
        self.ev_id += 1
        self.events.append({"id": self.ev_id, "t": time.time(), "kind": kind, **(data or {})})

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
            "layout": self.layout, "insert_after": self.after, "replace": self.replace,
            "light": ({"level": r.light_level, "code": r.light, "text": Q.LIGHT_TEXT[r.light], "hints": r.hints,
                       "brightness": round(r.brightness), "coverage": round(r.coverage, 2), "angle": round(r.angle, 1)}
                      if r else None),
            "rate_per_min": round(rate, 1) if rate else None, "elapsed_s": round(dur), "last_scan": self.last_scan_id,
            "error": self.error, "last_event": self.ev_id, "shift_pending": self.shift_pending,
        }

    # ---------- Hauptschleife ----------
    def _save(self, img: np.ndarray, rep: Q.FrameReport | None, extra: dict | None = None):
        info = {"report": rep.as_dict() if rep else None, **(extra or {})}
        if free_gb(self.p.root) < DISK_STOP_GB:                  # stop cleanly while everything so far is safe
            raise RuntimeError(f"Disk almost full ({free_gb(self.p.root):.1f} GB free) - scanning stopped, nothing is lost")
        special = self.kind != "page" or self.shift_pending is not None
        data = encode_jpeg(img, max(self.s["jpeg_quality"], 98) if special else self.s["jpeg_quality"])
        if self.shift_pending and self.shift_pending.get("kind") == "glare":
            self._save_second(data, img)
            return
        if (self.shift_pending and self.shift_pending.get("kind") == "cone" and self.last_capture_img is not None
                and same_page(self.last_capture_img, img) < SAME_PAGE):
            self.shift_pending = None                      # the page was turned: never swallow it as a second shot
        if self.shift_pending and self.shift_pending.get("kind") == "cone":
            self._cone_shot(data, img)
            return
        if self.shift_pending and self.shift_pending.get("kind") == "spine":
            self._spine_shot(data, img)
            return
        kind = self.kind
        if kind == "page" and self.s.get("auto_spine", True) and self.layout == "double" and standing_spine(img) is not None:
            kind = "spine"                                                   # the book was stood up: no need to say so
        layout = "single" if kind in ("cover", "spine") else self.layout
        rep_pos = self.replace
        self.replace = None
        cid, pids = self.p.add_capture(data, self.sid, self.mode, layout, info,
                                       after_position=self.after, replace_position=rep_pos)
        if self.after is not None:
            self.after += len(pids)
        if rep_pos is None:
            self.pages_total += len(pids)
        self.captured.append((cid, len(pids)))
        self.last_scan_id = cid
        self.times.append(time.time())
        self.last_capture_small = Q.small_gray(img)
        self.last_capture_img = img
        self.state = "wait_turn"
        first = self.pages_total - len(pids) + 1
        self.status = f"Page {first}-{self.pages_total}" if len(pids) > 1 else f"Page {self.pages_total}"
        hints = list(rep.hints) if rep else []
        if rep is not None and rep.center and rep.coverage >= 0.08:
            self.centers.append(rep.center)
            drift = Q.drift_hint(list(self.centers))
            if drift and not any(h.startswith("Move the book") for h in hints):
                hints.append(drift)                          # earlier than the border warning: the book is wandering
        self.event("saved", {"scan": cid, "pages": len(pids), "total": self.pages_total, "hints": hints})
        try:
            if kind in ("cover", "spine"):
                self.kind, self.refocus = "page", True
            self._mark(pids, kind)
            if kind == "spine":
                self._spine_start(img, cid)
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
        self.event("shift_needed", {"scan": cid, "kind": "glare"})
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
        self._spine_next()

    def _spine_next(self):
        s = self.shift_pending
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
            self.event("shift_done", {"kind": "spine"})
        else:
            self.event("shift_needed", {"kind": "spine", "step": step})

    def _spine_shot(self, data: bytes, img: np.ndarray):
        pend = self.shift_pending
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
        self._spine_next()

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
        if picture_share(img) < PICTURE_WORTH_IT and cone_share(img) < CONE_WORTH_IT:
            return False
        self.shift_pending = {"scan": cid, "kind": "cone", "pos": self._page_pos(cid), "shots": 1}
        self._cone_picture = img
        self.status = "Glossy picture - move the book a few centimetres up or down for a second shot"
        self.event("shift_needed", {"scan": cid, "kind": "cone"})
        return True

    def _cone_shot(self, data: bytes, img: np.ndarray):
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
        if pend["asked"] < 2 and (short or (left >= CONE_WORTH_IT and left < 0.8 * before)):
            self.status = ("Hardly moved - move the book a bit further" if short else
                           "Good - move the book once more, in another direction")
            self.event("shift_needed", {"scan": pend["scan"], "kind": "cone"})
            return
        self.shift_pending = None
        self.status = "Second capture - the reflection will be removed" if pend["shots"] > 1 else "Stopping here - turn the page"
        self.event("shift_done", {"kind": "cone"})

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
        self.event("shift_done" if done else "shift_needed", {"kind": "glare", "shots": n + 1, "left": pend["left"]})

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
        if special:
            part = max(special, key=special.get)
            self.shift_pending = {"scan": cid, "part": part, "pos": self._page_pos(cid, part), "reason": "coloured page (map/poster/graphic)"}
            self.status = "Map/poster detected - please shift the book slightly and capture again"
            self.event("shift_needed", {"scan": cid, "part": part})

    def skip_shift(self):
        if self.shift_pending:
            self.shift_pending = None
            self.status = "Second capture skipped"
            self.event("shift_skipped", {})

    def _wait_for_focus(self, cam: Camera, timeout: float = 8.0):
        """The height under the camera changed: wait until the sharpness has stopped changing (autofocus settled)."""
        status, self.status = self.status, "Focusing …"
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
        self.status = status

    def _burst(self, cam: Camera):
        if self.refocus or self.kind in ("cover", "spine") or (self.shift_pending or {}).get("kind") == "spine":
            self._wait_for_focus(cam)
            self.refocus = False
        n = max(1, int(self.s["auto_shots"]))
        frames, ref = [], None
        hands = False
        _, seq, _ = cam.latest()
        for i in range(n):
            f, seq, _ = cam.wait_new(seq)
            if f is None:
                continue
            sg = Q.small_gray(f)
            if ref is not None and Q.motion(sg, ref) > self.s["motion_on"]:
                self.state, self.status = "moving", "Motion - waiting for calm"
                return
            ref = sg
            rep = Q.analyze(f)
            frames.append((rep.score, f, rep))
            if i < n - 1:
                time.sleep(self.s["auto_shot_gap_s"])
        if not frames:
            return
        frames.sort(key=lambda t: t[0], reverse=True)
        clear = [t for t in frames if hand_share(t[1]) < HAND_SHARE]
        if not clear:
            self.state, self.status = "moving", "Take your hands off the page"
            return
        _, best, rep = clear[0]
        if (self.kind == "page" and not self.shift_pending and self.last_capture_img is not None
                and same_page(self.last_capture_img, best) > SAME_PAGE):
            self.state, self.status = "wait_turn", "Same page - please turn the page"
            self.rejected += 1
            self.last_capture_small = Q.small_gray(best)          # where the book lies now
            return
        if self.last_capture_small is not None and not self.shift_pending and Q.motion(Q.small_gray(best), self.last_capture_small) < self.s["duplicate_thresh"]:
            self.state, self.status = "wait_turn", "Same page - please turn the page"
            self.rejected += 1
            return
        self.report = rep
        self._save(best, rep, {"burst": [round(t[0], 2) for t in frames]})

    def _run(self):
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
                    pass
            self.status = "Ready - turn the page" if self.mode == "auto" else "Ready - space bar / key"
            self.event("started", {})
            self.knock = None
            if self.s.get("knock_trigger"):
                from .audio import KnockListener
                self.knock = KnockListener(self.trigger, ratio=float(self.s.get("knock_ratio", 6.0)))
            prev_small, last_motion_t, last_seq, rep_t, light_warned = None, time.time(), -1, 0.0, None
            while not self._stop.is_set():
                self.hub.touch()
                frame, seq, _ = cam.latest()
                if frame is not None and seq != last_seq:
                    last_seq = seq
                    sg = Q.small_gray(frame)
                    if prev_small is not None:
                        self.motion = Q.motion(sg, prev_small)
                    prev_small = sg
                    if self.motion > self.s["motion_off"]:
                        last_motion_t = time.time()
                    if time.time() - rep_t > 1.0:
                        self.report = Q.analyze(frame, full_sharpness=False)
                        rep_t = time.time()
                        if self.report.light != light_warned and self.report.light != "ok":
                            self.event("light", {"text": Q.LIGHT_TEXT[self.report.light], "level": self.report.light_level})
                        light_warned = self.report.light
                    if not self.paused and self.mode == "auto":
                        if self.state == "wait_turn" and self.initial:
                            # first page of the session: capture it as soon as the scene is calm and a book is there
                            if time.time() - last_motion_t >= self.s["settle_s"] and self.report and self.report.coverage >= 0.08:
                                self.initial = False
                                if self.last_capture_small is None or Q.motion(sg, self.last_capture_small) > self.s["duplicate_thresh"] * 2:
                                    self.state, self.status = "burst", "Capturing the first page …"
                                    self._burst(cam)
                        elif self.state == "wait_turn":
                            moved = self.motion > self.s["motion_on"]
                            changed = (self.last_capture_small is not None and
                                       Q.motion(sg, self.last_capture_small) > self.s["motion_on"] * 2)
                            if moved or changed:
                                self.state, self.status = "moving", "Turning the page …"
                        elif self.state == "moving":
                            if time.time() - last_motion_t > 0.15:
                                self.state, self.status = "settling", "Hold still …"
                        elif self.state == "settling":
                            if self.motion > self.s["motion_off"]:
                                self.state, self.status = "moving", "Turning the page …"
                            elif time.time() - last_motion_t >= self.s["settle_s"]:
                                if self.report and self.report.coverage < 0.08:
                                    self.status = "No book detected"
                                else:
                                    self.state, self.status = "burst", "Capturing …"
                                    self._burst(cam)
                if self._trigger.is_set():
                    self._trigger.clear()
                    if self.kind in ("cover", "spine") or self.refocus or (self.shift_pending or {}).get("kind") == "spine":
                        self._wait_for_focus(cam)
                        self.refocus = False
                    if not self.paused:
                        self.status = "Capturing …"
                        _, sq, _ = cam.latest()
                        f, _, _ = cam.wait_new(sq)
                        if f is not None:
                            self.report = Q.analyze(f)
                            self._save(f, self.report, {"trigger": "manual"})
                if self._undo.is_set():
                    self._undo.clear()
                    if self.captured:
                        cid, n = self.captured.pop()
                        self.shift_pending = None
                        p.trash_capture(cid)
                        self.pages_total -= n
                        if self.after is not None:
                            self.after -= n
                        self.last_capture_small = None
                        self.status = "Last capture discarded"
                        self.event("undone", {"scan": cid, "total": self.pages_total})
                time.sleep(0.04)
        except Exception as e:  # noqa: BLE001
            self.error = str(e)
            self.event("error", {"message": str(e)})
        finally:
            awake.stop()
            if getattr(self, "knock", None):
                if self.knock.error:
                    self.event("info", {"message": f"Knock trigger: {self.knock.error}"})
                self.knock.stop()
            self.hub.release()
            try:
                p.end_session(self.sid)
                p.rebuild_pages_dir()
                p.write_json_mirror()
            finally:
                p.unlock()
            self.running = False
            self.status = "Stopped"
            self.event("stopped", {"captures": len(self.captured)})
            if self.on_finished and self.captured and self.s.get("auto_check_after_scan", True):
                try:
                    self.on_finished(self.p.name)
                except Exception as e:  # noqa: BLE001
                    self.event("info", {"message": f"Auto check not started: {e}"})
