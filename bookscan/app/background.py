"""Work while scanning: geometry and text of every new capture are computed in the background, and findings that
call for a retake ("please retake page 12") are reported while the book still lies open at that spot.

The work list lives in the project database (table `tasks`), but it is only a mirror of the caches: a task is done when
its cache entry is valid for the current input hash. So a crash, a replaced capture or a changed setting never leaves
anything wrong behind; the next pass simply finds what is missing. The results go to the same cache files as the
export, which then finds nearly everything computed already.
"""
from __future__ import annotations

import json
import statistics
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, ThreadPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from contextlib import contextmanager
from pathlib import Path

from ..capture import fill as FILL
from ..core import progress as PG, rawgone, workplace
from ..core.project import Project
from ..core.system import on_battery
from ..core.system import worker_init
from ..core.utils import background_workers, stable_hash
from ..imaging import pipeline as P
from ..output import covers
from ..output import standing as STANDING
from ..output import verify as V
from ..text import ocr as O
from ..core.log import swallowed
from ..core import goal as GOAL

PRIO = {"geo": 1, "ocr": 2, "render": 3}
RENDER_CHUNK_SCAN, RENDER_CHUNK = 10, 40     # pages of one background rendering pass while the camera runs / otherwise
RECENT_S = 2 * 3600       # while the camera runs only captures this fresh are worked on: an older book whose pages have to be read again (jbs was updated) waits until the scan rests
REST_S = 120              # so long without a capture and a running scan counts as resting: then the older ones and the page pictures go on
BOOK_ADVICE_S = 12        # while scanning the numbers of the whole book are compared at most this often (a second of work in a long book)
RENDER_EVERY = 5          # captures between two background rendering passes (about 10 pages)
# findings worth a retake; the rest (size, fragments, light details ...) is left for the final check
RETAKE = {"no_page", "gutter_wrong", "gutter_tight", "object_on_text", "strongly_rotated", "wavy_lines", "lines_tilted", "print_outside", "glare", "cropped", "number_covered", "text_at_gutter", "text_compressed", "hand_in_picture"}
HEAVY = {"no_page", "hand_in_picture", "gutter_wrong", "page_missing", "text_lost_at_fold"}           # worth an announcement, not only a line in the bar
BOOK_CODES = {"folio_duplicate", "page_missing", "folio_jump", "folio_backwards"}
POOL_IDLE_S = 90          # seconds without work after which the worker processes (and the texts kept in memory) are given back
LOST_MAX = 3              # so often a capture may be under work while a worker dies before it counts as failed
SLOW_READ_S = 12          # a page that is read longer than this (noise, a dense table) no longer keeps the next one waiting
LIVE_HANG_S = 150         # while the camera runs a capture that is not straightened after this time hangs (it takes seconds): the next ones must get their pictures
PAUSE_STATES = {"burst"}                                      # while the camera takes the burst nothing else may disturb it


def _nice():
    worker_init(10)


class Background:
    """Idle-time processing pipeline that runs next to the live scan.

    Work is tracked as tasks (geometry, OCR, render) in the project database and picked up by one daemon thread,
    so progress survives restarts. It yields to the scan states and to exports/checks (shared run_lock) and records
    advice (retake, lighting, duplicates) while the book is still on the stand.
    """
    def __init__(self, run_lock: threading.Lock, engine_info):
        """engine_info() -> (project name or None, engine state or None, scan running)."""
        self.run_lock = run_lock
        self.engine_info = engine_info
        self.name: str | None = None
        self.sizes: dict[tuple[str, int], tuple[float, float]] = {}
        self.stat: dict = {"project": None, "waiting": 0, "running": 0, "done": 0, "total": 0, "paused": False, "mode": "check"}
        self._made: tuple[str, int] = ("", 0)               # book, pages rendered in the passes before this one (a big book takes several)
        self._pool: ProcessPoolExecutor | None = None
        self._pool_n = 0
        self._lost: dict[tuple, int] = {}                  # (book, capture, hash) -> how often a worker died while it was under work
        self._texts: dict[Path, tuple] = {}                # text of a page as read from its hOCR file: path -> (time and size of the file, text)
        self._reading: set[int] = set()                    # captures whose text is being read right now ...
        self._bending: set[int] = set()                    # ... and those that are being straightened (side by side, only while the camera runs)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_sync = 0.0
        self._last_advice = 0.0                            # when the numbers of the whole book were compared last ...
        self._advice_due: str | None = None                # ... and the book for which that is still to be done
        self._last_work = time.time()
        self.user_paused = False
        self.job_waits = lambda: False                      # () -> a job is in the line and ready (set by the server)
        self._count = threading.Lock()
        self.waiting_for = 0                                # requests that wait for the book: the work steps aside after the page it is at

    # ---------- control ----------
    def start(self):
        if self._stop.is_set() or self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, daemon=True, name="background")
        self._thread.start()

    @property
    def busy(self) -> bool:
        """A batch is still being worked on (or the worker thread has not ended yet)."""
        return bool(self._thread and self._thread.is_alive())

    def stop(self):
        self._stop.set()
        if self._pool:
            self._pool.shutdown(wait=False, cancel_futures=True)

    def watch(self, name: str | None):
        if name != self.name:
            self.name = name
            self._texts = {}
            self._last_sync = 0.0

    def pause(self, on: bool):
        self.user_paused = bool(on)

    def status(self) -> dict:
        if self._thread and not self._thread.is_alive() and not self._stop.is_set():      # it ended although nobody closed the program: it goes on by itself
            swallowed("background: the worker thread had ended, started again")
            self._last_sync = 0.0
            self.start()
        return {**self.stat, "user_paused": self.user_paused}

    # ---------- the loop ----------
    def _loop(self):
        while not self._stop.is_set():
            busy = False
            try:
                busy = self._tick()
                self.stat.pop("error", None)
            except PG.Cancelled:                            # the program is closing; anything else that says "stop" ends one round, never the work itself
                if self._stop.is_set():
                    return
                self._last_sync = 0.0
            except Exception as e:  # noqa: BLE001
                swallowed("background._loop")
                self.stat["error"] = f"{type(e).__name__}: {e}"
            self._stop.wait(0.3 if busy else 1.5)

    def _tick(self) -> bool:
        """One scheduler pass; returns True if a batch ran.

        Resolves the active project, honours the background setting and the pause states, resyncs the task table at
        most every 2 s and runs the next batch under run_lock. Idle worker processes are released after 90 s.
        """
        self._release_idle()
        proj, state, running = self.engine_info()
        if running and proj:
            self.watch(proj)
        if not self.name:
            return False
        if self.run_lock.locked() or self.wanted():                     # an export, check or move has the machine (and maybe the folder)
            return False
        try:
            p = Project.open(self.name)
        except Exception:  # noqa: BLE001
            return False
        try:
            if workplace.away(p.root) or rawgone.gone(p.root):
                return False
            s = p.settings()
            self.stat["mode"] = s.get("background", "check")
            if s.get("background", "check") == "off":
                self.stat.update(project=self.name, waiting=0, running=0, paused=False)
                return False
            if self.user_paused:
                return False
            if state in PAUSE_STATES:
                self.stat["paused"] = True
                return False
            self.stat["paused"] = False
            if time.time() - self._last_sync > 2.0:
                self._sync(p, s)
                self._last_sync = time.time()
                if not running and not self.stat.get("waiting"):     # covers to their places, never under a running scan
                    covers.arrange(p)
            todo = self._next(p, background_workers(s), bool(running))
            if self._advice_due == p.name and (not todo or time.time() - self._last_advice > BOOK_ADVICE_S):
                self._book(p, s)
            if not todo:
                return False
            if not self.run_lock.acquire(blocking=False):        # an export or check is running: it has the machine
                return False
            try:
                self._run_batch(p, s, todo, bool(running))
            finally:
                self._busy(None, [])
                self._last_work = time.time()
                self.run_lock.release()
            return True
        finally:
            p.close()

    def _next(self, p: Project, n: int, scanning: bool) -> list:
        """The next tasks. While the camera runs: the capture just taken comes first, all the way to its text (that is what finds a page to take
        again while the book still lies open there), and what does not help this scan waits until it rests."""
        self.stat["later"] = 0
        if not scanning:
            return p.db.execute("SELECT * FROM tasks WHERE state='wait' ORDER BY prio, -capture_id LIMIT ?", (n,)).fetchall()
        rows = self._fresh(p)
        return [r for r in rows if r["kind"] == rows[0]["kind"]][:n]

    def _fresh(self, p: Project) -> list:
        """What waits while the camera runs, the newest capture first: straightening, then text."""
        now, last = time.time(), p.db.execute("SELECT MAX(ts) FROM captures WHERE status='ok'").fetchone()[0] or 0.0
        rows = p.db.execute("SELECT t.*, c.ts AS taken FROM tasks t LEFT JOIN captures c ON c.id=t.capture_id WHERE t.state='wait' "
                            "ORDER BY t.capture_id DESC, t.prio").fetchall()
        self.stat["later"] = 0
        if now - last < REST_S:
            fresh = [r for r in rows if r["kind"] != "render" and now - (r["taken"] or 0) < RECENT_S]
            self.stat["later"] = sum(r["kind"] != "render" for r in rows) - len(fresh)
            rows = fresh
        return rows

    def _book(self, p: Project, s: dict):
        """Compare the page numbers of the whole book, and note when that was."""
        self._advice_book(p, s)
        self._last_advice, self._advice_due = time.time(), None

    def _release_idle(self):
        """Give the memory of idle workers back, whatever keeps the work from going on (nothing to do, paused, no book, an export that takes an hour)."""
        if time.time() - self._last_work > POOL_IDLE_S:
            self._texts.clear()
            self._drop_pool()

    def _drop_pool(self):
        if self._pool:
            self._pool.shutdown(wait=False)
        self._pool = None

    def _text(self, f: Path):
        """The text of one page from its hOCR file, parsed once per state of the file: after every reading the numbers of the whole book are looked at again,
        and parsing all of it each time takes seconds in a long book, next to the running camera."""
        st = f.stat()
        mark = (st.st_mtime_ns, st.st_size)
        hit = self._texts.get(f)
        if hit is None or hit[0] != mark:
            hit = self._texts[f] = (mark, O.parse_hocr(f))
        return hit[1]

    # ---------- work list ----------
    def _sync(self, p: Project, s: dict):
        """Make the task table agree with the caches (cheap; done every few seconds)."""
        for r in p.db.execute("SELECT id, kind, capture_id FROM tasks WHERE state='run'").fetchall():      # left over from an interrupted run
            if r["capture_id"] not in (self._reading if r["kind"] == "ocr" else self._bending if r["kind"] == "geo" else ()):
                p.db.execute("UPDATE tasks SET state='wait' WHERE id=?", (r["id"],))
        pages = p.pages()
        caps: dict[int, list] = {}
        for pg in pages:
            caps.setdefault(pg.capture_id, []).append(pg)
        lamp = P.lamp_profile(p)
        rows = {(r["kind"], r["capture_id"]): r for r in p.db.execute("SELECT * FROM tasks")}
        langs = s["ocr_langs"]
        p.db.execute("BEGIN")
        try:
            for (kind, cid) in list(rows):
                if cid not in caps and kind != "render":
                    p.db.execute("DELETE FROM tasks WHERE kind=? AND capture_id=?", (kind, cid))
                    p.db.execute("DELETE FROM advice WHERE capture_id=?", (cid,))
            for cid, plist in caps.items():
                if cid in self._bending:
                    continue
                try:
                    _, h = P.capture_job(p, s, plist, None, lamp)
                except OSError:
                    continue
                geo = rows.get(("geo", cid))
                if not (geo and geo["hash"] == h and geo["state"] in ("done", "error")):
                    pagesf = P.read_geometry(p, cid, h)
                    if pagesf is not None:
                        self._remember(p, cid, pagesf)
                        self._set(p, "geo", cid, "done", h)
                    else:
                        self._set(p, "geo", cid, "wait", h, keep_error=geo)
                        continue
                if geo and geo["state"] == "error" and geo["hash"] == h or cid in self._reading:
                    continue
                oh = stable_hash(h, langs)
                ocr = rows.get(("ocr", cid))
                if ocr and ocr["hash"] == oh and ocr["state"] in ("done", "error"):
                    continue
                if self._ocr_cached(p, cid, plist, oh):
                    self._set(p, "ocr", cid, "done", oh)
                    self._advice_fold(p, cid, caps[cid])
                else:
                    self._set(p, "ocr", cid, "wait", oh, keep_error=ocr)
            # rendering (layout, 3 variants): only when everything before it is done, and again every few captures
            busy = p.db.execute("SELECT 1 FROM tasks WHERE kind IN ('geo','ocr') AND state IN ('wait','run','error') LIMIT 1").fetchone()
            if caps and not busy and len(caps) >= RENDER_EVERY:
                rh = stable_hash("render", len(caps) // RENDER_EVERY, max(caps))
                rr = p.db.execute("SELECT * FROM tasks WHERE kind='render' AND capture_id=0").fetchone()
                if not (rr and rr["hash"] == rh and rr["state"] in ("done", "error")):
                    self._set(p, "render", 0, "wait", rh, keep_error=rr)
            else:
                p.db.execute("DELETE FROM tasks WHERE kind='render' AND state='wait'")
            p.db.execute("COMMIT")
        except Exception:
            p.db.execute("ROLLBACK")
            raise
        c = {r[0]: r[1] for r in p.db.execute("SELECT state, COUNT(*) FROM tasks GROUP BY state")}
        total = sum(c.values())
        queued = [r[0] for r in p.db.execute("SELECT DISTINCT capture_id FROM tasks WHERE state='wait' AND kind!='render'")]
        self.stat["queued"] = queued
        if not queued:
            self._fill(p)
        self.stat.update(project=p.name, waiting=c.get("wait", 0), running=c.get("run", 0), done=c.get("done", 0),
                         errors=c.get("error", 0), total=total)

    def _fill(self, p: Project):
        """Captures taken for missing pages are sorted in without anybody looking; the outcome goes to the web UI."""
        if not any(json.loads(r[0] or "{}").get("fill") == "waiting" for r in p.db.execute("SELECT info FROM captures WHERE status='ok'")):
            return
        try:
            data = FILL.settle(p)
            self.stat["fill"] = {"project": p.name, **FILL.summary(data)}
            if any(c["state"] == "placed" for c in data["captures"]):
                self._advice_book(p, p.settings())              # the order changed: numbers and gap findings follow
        except Exception:  # noqa: BLE001
            swallowed("background._fill")

    def _busy(self, stage: str | None, cids: list):
        self.stat.update(stage=stage, active=cids, battery=on_battery(), pages=None)

    def _set(self, p, kind, cid, state, h, keep_error=None):
        if keep_error is not None and keep_error["state"] == "error" and keep_error["hash"] == h:
            return
        p.db.execute("INSERT INTO tasks(kind, capture_id, prio, state, hash, updated) VALUES (?,?,?,?,?,?) "
                     "ON CONFLICT(kind, capture_id) DO UPDATE SET state=excluded.state, hash=excluded.hash, "
                     "error=NULL, updated=excluded.updated", (kind, cid, PRIO[kind], state, h, time.time()))

    def _remember(self, p, cid, pagesf):
        for x in pagesf:
            if x.get("ok"):
                self.sizes[(p.name, cid)] = (x["measure"]["W"], x["measure"]["H"])
                break

    def _ocr_cached(self, p, cid, plist, oh) -> bool:
        base = p.root / "cache" / "ocr"
        return all((base / f"s{cid:06d}_{x.part}.hocr").exists() and (base / f"s{cid:06d}_{x.part}.hash").exists() for x in plist)

    # ---------- running tasks ----------
    def _get_pool(self, n: int) -> ProcessPoolExecutor:
        if self._pool is None or self._pool_n != n:
            if self._pool:
                self._pool.shutdown(wait=False)
            self._pool = ProcessPoolExecutor(n, initializer=_nice)
            self._pool_n = n
        return self._pool

    def wanted(self) -> bool:
        """Somebody waits for the machine: a change made by hand, or a job that could begin."""
        return self.waiting_for > 0 or self.job_waits()

    @contextmanager
    def step_aside(self, message: str, seconds: float = 20):
        """The book for one change made by hand: the background work gives it free after the page it is at. An export or a check does not; then `message` is the answer."""
        with self._count:
            self.waiting_for += 1
        try:
            got = self.run_lock.acquire(timeout=seconds)
        finally:
            with self._count:
                self.waiting_for -= 1
        if not got:
            raise ValueError(message)
        try:
            yield
        finally:
            self.run_lock.release()

    def _run_batch(self, p: Project, s: dict, todo: list, scanning: bool = False):
        """Execute one batch, in dependency order.

        Geometry goes first (CPU bound, process pool) and returns early so the next pass can read the freshly dewarped
        pages. A render task runs only when no OCR is waiting. OCR uses threads, since Tesseract is a subprocess anyway.
        Failures are stored per task and never abort the batch.
        """
        geo = [r for r in todo if r["kind"] == "geo"]
        ocr = [r for r in todo if r["kind"] == "ocr"]
        ren = [r for r in todo if r["kind"] == "render"]
        pages = p.pages()
        caps: dict[int, list] = {}
        for pg in pages:
            caps.setdefault(pg.capture_id, []).append(pg)
        lamp = P.lamp_profile(p)
        n = background_workers(s)
        if scanning and not ren:
            self._beside(p)
            return
        if geo:
            self._straighten(p, s, geo, caps, lamp, n, scanning)
            return                       # the next pass does the text of what was just dewarped
        if ren and not ocr:
            r = ren[0]
            self._busy("render", [])
            self.stat.update(running=1, waiting=max(0, self.stat.get("waiting", 1) - 1))       # (the numbers are made again only after the pass: say now that it works)
            p.db.execute("UPDATE tasks SET state='run' WHERE id=?", (r["id"],))
            before = self._made[1] if self._made[0] == p.name else 0
            made = 0

            def hear(stage: str, done: int, total: int):         # the whole book is one task: the pages say how far it is
                nonlocal made
                if stage.startswith("Rendering"):
                    made = done
                    self.stat["pages"] = [before + done, before + total + getattr(p, "_render_left", 0)]
            try:
                with PG.silent(hear):
                    P.run(p, only_new=True, progress=False, nworkers=n, freeze=True, render_limit=RENDER_CHUNK_SCAN if scanning else RENDER_CHUNK,
                          give_way=lambda: self._stop.is_set() or self.wanted() or self.user_paused or (not scanning and bool(self.engine_info()[2])))      # (a scan that begins meanwhile gets the machine)
                # pages are left (the code or the settings changed since they were made): the task stays, and the next captures go first
                p.db.execute("UPDATE tasks SET state=? WHERE id=?", ("wait" if getattr(p, "_render_left", 0) else "done", r["id"]))
                self._made = (p.name, before + made) if getattr(p, "_render_left", 0) else ("", 0)
            except Exception as e:  # noqa: BLE001
                self._made = ("", 0)
                if self._stop.is_set():                              # cut off because jbs closes: not a fault, the next start goes on with it
                    p.db.execute("UPDATE tasks SET state='wait' WHERE id=?", (r["id"],))
                else:
                    p.db.execute("UPDATE tasks SET state='error', error=? WHERE id=?", (f"{type(e).__name__}: {e}"[:300], r["id"]))
            self._last_sync = 0.0
            return
        if ocr:
            self._read(p, s, ocr, caps, lamp, n)
        self._last_sync = 0.0

    def _straighten(self, p: Project, s: dict, geo: list, caps: dict, lamp, n: int, scanning: bool):
        """Geometry of some captures in the worker processes; a worker that dies or hangs costs only its own capture."""
        self._busy("geo", [r["capture_id"] for r in geo])
        jobs = [(r, *P.capture_job(p, s, caps[r["capture_id"]], None, lamp)) for r in geo if r["capture_id"] in caps]
        before = [j for j in jobs if self._lost.get((p.name, j[0]["capture_id"], j[2]))]
        if before:                                             # was under work when a worker died: alone, so that the one that does it is found and the others go on
            jobs = before[:1]
        pool, futs, broken, begun = self._get_pool(n), {}, [], time.monotonic()
        for r, args, h in jobs:
            p.db.execute("UPDATE tasks SET state='run' WHERE id=?", (r["id"],))
            try:
                futs[pool.submit(P.work_of(args), *args)] = (r, r["capture_id"], h)
            except BrokenProcessPool:
                broken.append((r, r["capture_id"], h))
        for fu, (r, cid, h) in futs.items():
            try:
                if not wait([fu], timeout=max(1.0, (LIVE_HANG_S if scanning else P.HANG_S) - (time.monotonic() - begun))).done:      # it hangs: without an end it would keep the machine from every export
                    P.end_workers(pool)
                    raise P.Hung([cid])
                self._straightened(p, cid, h, fu.result(), caps[cid])
            except BrokenProcessPool:
                broken.append((r, cid, h))
            except Exception as e:  # noqa: BLE001
                p.db.execute("UPDATE tasks SET state='error', error=? WHERE id=?", (f"{type(e).__name__}: {e}"[:300], r["id"]))
        self._workers_lost(p, broken)
        self._last_sync = 0.0

    def _straightened(self, p: Project, cid: int, h: str, res: list, plist: list):
        """Keeps the geometry of one capture and looks at what it says."""
        P.write_geometry(p, cid, h, res)
        self._remember(p, cid, res)
        self._set(p, "geo", cid, "done", h)
        self._lost.pop((p.name, cid, h), None)
        self._advice_page(p, cid, plist, res)
        self._advice_light(p)
        self._advice_dups(p, cid)

    def _workers_lost(self, p: Project, broken: list):
        """A worker was killed (usually memory): this pool takes nothing more, the next pass makes a new one."""
        if not broken:
            return
        self._drop_pool()
        for r, cid, h in broken:
            k = (p.name, cid, h)
            self._lost[k] = self._lost.get(k, 0) + 1
            if self._lost[k] >= LOST_MAX:
                self._lost.pop(k)
                p.db.execute("UPDATE tasks SET state='error', error=?, hash=? WHERE id=?", ("the worker process was lost several times", h, r["id"]))
            else:
                p.db.execute("UPDATE tasks SET state='wait' WHERE id=?", (r["id"],))

    def _beside(self, p: Project):
        """The work next to a running scan: straightening on the workers the scan leaves room for and, beside it, the text of one capture at a time, the newest first in both. Each takes
        about as long as the next page needs to be turned: one after the other the text never had its turn, and hundreds of captures stayed without a page
        number. It lasts as long as the scan does, so settings and room are asked again all the time. With one worker (short of memory, on battery) the two take turns. Ends when nothing is left, or when somebody else needs the machine."""
        geo, last, read, broken = {}, "ocr", False, []
        reader, reading, begun = ThreadPoolExecutor(2), {}, 0.0
        self._last_sync = 0.0
        try:
            while True:
                proj, state, running = self.engine_info()
                go = bool(running) and proj == p.name and not (self._stop.is_set() or self.user_paused or self.wanted() or broken)
                if go and state not in PAUSE_STATES:
                    if time.time() - self._last_sync > 2.0:
                        s = p.settings()
                        if s.get("background", "check") == "off":
                            break
                        n = background_workers(s)
                        self._sync(p, s)
                        self._last_sync = time.time()
                        caps: dict[int, list] = {}
                        for pg in p.pages():
                            caps.setdefault(pg.capture_id, []).append(pg)
                        lamp = P.lamp_profile(p)
                    rows = [r for r in self._fresh(p) if r["capture_id"] in caps]
                    bend, text = [r for r in rows if r["kind"] == "geo"], [r for r in rows if r["kind"] == "ocr"]
                    if n == 1 and (geo or reading):
                        bend = text = []
                    elif n == 1 and bend and text:                       # one after the other, in turns
                        bend, text = ([], text) if last == "geo" else (bend, [])
                    before = [r for r in bend if any(k[:2] == (p.name, r["capture_id"]) for k in self._lost)]
                    if before:                                           # was under work when a worker died: alone, so that the one that does it is found
                        bend = [] if geo else before[:1]
                    while bend and len(geo) < n and not (geo and any(k[:2] == (p.name, c) for k in self._lost for _, c, *_ in geo.values())):
                        r = bend.pop(0)
                        cid = r["capture_id"]
                        args, h = P.capture_job(p, s, caps[cid], None, lamp)
                        p.db.execute("UPDATE tasks SET state='run' WHERE id=?", (r["id"],))
                        try:
                            pool = self._get_pool(n)
                            geo[pool.submit(P.work_of(args), *args)] = (r, cid, h, time.monotonic(), pool)
                            self._bending.add(cid)
                            last = "geo"
                        except BrokenProcessPool:
                            broken.append((r, cid, h))
                            break
                    if text and (not reading or (len(reading) == 1 and n > 1 and time.monotonic() - begun > SLOW_READ_S)):
                        r = text[0]
                        cid = r["capture_id"]
                        p.db.execute("UPDATE tasks SET state='run' WHERE id=?", (r["id"],))
                        self._reading.add(cid)
                        begun = time.monotonic()
                        reading[reader.submit(self._ocr_capture, p, s, cid, caps[cid], lamp)] = cid
                        last = "ocr"
                    if not geo and not reading:
                        break
                elif not geo and not reading:
                    break
                self._busy("geo" if geo else "ocr", sorted(self._bending or self._reading, reverse=True))
                self.stat["reading"] = sorted(self._reading)
                for fu in wait([*geo, *reading], timeout=1, return_when=FIRST_COMPLETED)[0]:
                    if fu in reading:
                        cid = reading.pop(fu)
                        self._reading.discard(cid)
                        try:
                            self._set(p, "ocr", cid, "done", fu.result())
                            read = True
                        except Exception as e:  # noqa: BLE001
                            p.db.execute("UPDATE tasks SET state='error', error=? WHERE kind='ocr' AND capture_id=?", (f"{type(e).__name__}: {e}"[:300], cid))
                        continue
                    r, cid, h, *_ = geo.pop(fu)
                    self._bending.discard(cid)
                    try:
                        self._straightened(p, cid, h, fu.result(), caps[cid])
                        self._last_sync = 0.0                            # its text can be read now
                    except BrokenProcessPool:
                        broken.append((r, cid, h))
                    except Exception as e:  # noqa: BLE001
                        p.db.execute("UPDATE tasks SET state='error', error=? WHERE id=?", (f"{type(e).__name__}: {e}"[:300], r["id"]))
                for fu, (r, cid, h, since, pool) in list(geo.items()):         # one that hangs: without an end it would keep the machine from every export
                    if time.monotonic() - since > LIVE_HANG_S and not fu.done():
                        P.end_workers(pool)
                        geo.pop(fu)
                        self._bending.discard(cid)
                        broken.append((r, cid, h))
                if read and time.time() - self._last_advice > BOOK_ADVICE_S:
                    self._book(p, s)
                    read = False
        finally:
            reader.shutdown(wait=True)
            self._reading.clear()
            self._bending.clear()
            self.stat["reading"] = []
            self._workers_lost(p, broken)
            self._last_sync = 0.0
        if read:
            self._advice_due = p.name

    def _read(self, p: Project, s: dict, todo: list, caps: dict, lamp, n: int):
        """The text of some captures, on `n` threads (Tesseract is a program of its own)."""
        queue, futs, read = list(todo), {}, False
        with ThreadPoolExecutor(n) as ex:
            try:
                while queue or futs:
                    while queue and len(futs) < n:
                        r = queue.pop(0)
                        cid = r["capture_id"]
                        if cid not in caps or cid in self._reading:
                            continue
                        p.db.execute("UPDATE tasks SET state='run' WHERE id=?", (r["id"],))
                        self._reading.add(cid)
                        futs[ex.submit(self._ocr_capture, p, s, cid, caps[cid], lamp)] = (r, cid)
                    self._busy("ocr", sorted(self._reading, reverse=True))
                    for fu in wait(futs, timeout=1, return_when=FIRST_COMPLETED)[0]:
                        r, cid = futs.pop(fu)
                        self._reading.discard(cid)
                        try:
                            self._set(p, "ocr", cid, "done", fu.result())
                            read = True
                        except Exception as e:  # noqa: BLE001
                            p.db.execute("UPDATE tasks SET state='error', error=? WHERE kind='ocr' AND capture_id=?", (f"{type(e).__name__}: {e}"[:300], cid))
                    if read and not (queue or futs):
                        self._book(p, s)
                        read = False
            finally:
                self._reading.clear()
        if read:
            self._advice_due = p.name                              # soon, together with the next captures

    def _ocr_capture(self, p: Project, s: dict, cid: int, plist: list, lamp) -> str:
        """OCR all dewarped pages of one capture into cache/ocr and return the input hash that marks the task done."""
        from ..output.export import ocr_input_png
        _, h = P.capture_job(p, s, plist, None, lamp)
        feats = P.read_geometry(p, cid, h)
        if feats is None:
            raise RuntimeError("geometry missing")
        dpi = P.book_dpi(s, {x["key"]: x for x in feats})      # the camera says it, the same for every page and for the export
        ocr_dpi = max(dpi, float(s.get("out_dpi") or 400))
        ocr_dir = p.root / "cache" / "ocr"
        items = []
        for x in feats:
            if not x.get("ok"):
                continue
            flat = Path(x["flat"])
            dst = ocr_dir / f"{x['key']}_in.png"
            items.append((x["key"], dst, flat, (lambda flat=flat, dst=dst: ocr_input_png(flat, dst, dpi, ocr_dpi))))
        O.run_ocr(items, ocr_dir, s["ocr_langs"], ocr_dpi, 1, quiet=True, page_dpi=dpi)
        return stable_hash(h, s["ocr_langs"])

    # ---------- findings ----------
    def _store(self, p: Project, cid: int, kind: str, items: list[dict]):
        """Replace the findings of one kind for a capture; what was dismissed stays dismissed."""
        old = {(r["part"], r["code"]): r for r in p.db.execute("SELECT part, code, dismissed, params, created FROM advice WHERE capture_id=? AND kind=?", (cid, kind))}
        p.db.execute("DELETE FROM advice WHERE capture_id=? AND kind=?", (cid, kind))
        for it in items:
            was, params = old.get((it.get("part", ""), it["code"])), json.dumps(it.get("params") or {}, default=float)
            same = was is not None and was["params"] == params           # said before in the same words: it keeps its time, so a check since then still counts
            p.db.execute("INSERT OR IGNORE INTO advice(capture_id, kind, part, code, severity, message, action, params, label, dismissed, created)"
                         " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                         (cid, kind, it.get("part", ""), it["code"], it["severity"], it["message"], it["action"],
                          params, it.get("label"), was["dismissed"] if was is not None else 0, was["created"] if same and was["created"] else time.time()))

    def _advice_page(self, p: Project, cid: int, plist: list, feats: list):
        """Turn the measurements of a fresh capture into retake advice.

        Page sizes are compared with the median of the other captures (from five on); only codes that a retake can fix
        are kept.
        """
        ref = None
        sizes = [v for (n, c), v in self.sizes.items() if n == p.name and c != cid]
        if len(sizes) >= 5:
            ref = (statistics.median(v[0] for v in sizes), statistics.median(v[1] for v in sizes))
        try:
            raw = json.loads((p.root / plist[0].file).with_suffix(".json").read_text())
        except (OSError, ValueError):
            raw = {}
        on_print = V.hands_on_print(p, plist).get(cid)               # looked at in every capture, also in those of the automatic mode
        if on_print is not None:
            raw["hand_on_text"] = on_print
        items, seen = [], set()
        for x in feats:
            part = x["key"].rsplit("_", 1)[-1]
            for sev, code, params in V.page_issues(x, raw, ref):
                if code not in RETAKE or sev == "info" or (code == "cropped" and code in seen):
                    continue
                if code == "cropped":
                    seen.add(code)
                msg, act = V.describe(code, params)
                items.append({"part": part, "code": code, "severity": sev, "message": msg, "action": act, "params": params})
        self._store(p, cid, "page", items)

    def _advice_dups(self, p: Project, cid: int):
        """The same page captured twice (also covers and pictures, which carry no text): compared by content with ALL other
        captures through their fingerprints, wherever they lie in the book."""
        import cv2
        from ..capture.identity import SURE, FingerprintStore, fingerprint
        store = FingerprintStore(p.root)
        files = {}
        for pg in p.pages():
            files.setdefault(pg.capture_id, pg.file)
        if cid not in files:
            return
        for other in files:                                     # fingerprints that are still missing (older projects)
            if store.get(other) is None:
                img = cv2.imread(str(p.root / files[other]))
                if img is not None:
                    store.put(other, fingerprint(img))
        other, score = store.find(store.get(cid), cids=[c for c in files if c != cid])
        items = []
        if other is not None and score >= SURE:                   # between SAME and SURE the mat grid of two blank shots matches
            msg, act = V.describe("duplicate_image", {"other": other})
            items.append({"part": "", "code": "duplicate_image", "severity": "warn", "message": msg, "action": act, "params": {"other": other, "match": round(score, 2)}})
        self._store(p, cid, "dup", items)

    def _advice_light(self, p: Project):
        """Light that differs from the captures before (a new day, another lamp)."""
        pages = p.pages()
        reps, first = [], {}
        for pg in pages:
            if pg.capture_id in first:
                continue
            first[pg.capture_id] = pg
            try:
                r = json.loads((p.root / pg.file).with_suffix(".json").read_text()).get("report") or {}
            except (OSError, ValueError):
                r = {}
            reps.append((pg.capture_id, float(r.get("brightness") or 0), float(r.get("cast") or 0)))
        hits = dict(V.light_shifts(reps))
        for cid, pg in first.items():
            items = []
            if cid in hits:
                msg, act = V.describe("light_changed", hits[cid])
                items = [{"part": "", "code": "light_changed", "severity": "warn", "message": msg, "action": act, "params": hits[cid]}]
            self._store(p, cid, "light", items)

    def _advice_fold(self, p: Project, cid: int, plist: list):
        """After the text of a capture is read: are the line ends at the fold lost? Then say so while the book lies there."""
        items = []
        for pg in plist:
            f = p.root / "cache" / "ocr" / f"{pg.key}.hocr"
            try:
                found = V.fold_findings(O.parse_hocr(f), pg.part) if f.exists() else []
            except Exception:  # noqa: BLE001
                swallowed("background._advice_fold")
                continue
            for sev, code, params in found:
                msg, act = V.describe(code, params)
                items.append({"part": pg.part, "code": code, "severity": sev, "message": msg, "action": act, "params": params})
        self._store(p, cid, "text", items)
        self._clear_covered(p, cid, plist)

    def _clear_covered(self, p: Project, cid: int, plist: list):
        """"The page number is covered" is a guess made from the shape of the page before any text is read. Once the number was read on the page it is no finding:
        in the book Assembler this guess was wrong on 6 of 10 pages and filled the bar with notes that had to be clicked away."""
        for pg in plist:
            f = p.root / "cache" / "ocr" / f"{pg.key}.hocr"
            try:
                lab, c = O.page_label_candidate(O.parse_hocr(f)) if f.exists() else (None, 0.0)
            except Exception:  # noqa: BLE001
                continue
            if (lab and c >= 0.75) or ((pg.label and (pg.label_conf or 0) >= 0.7)):
                p.db.execute("DELETE FROM advice WHERE capture_id=? AND kind='page' AND code='number_covered' AND part=?", (cid, pg.part))

    def _advice_book(self, p: Project, s: dict):
        """Sequence checks from the text read so far: gaps, repeats and page-number jumps."""
        pages = p.pages()
        hocrs = []
        for pg in pages:
            f = p.root / "cache" / "ocr" / f"{pg.key}.hocr"
            if not f.exists():
                break                                    # only the part that has been read completely counts
            try:
                hocrs.append(self._text(f))
            except Exception:  # noqa: BLE001
                break
        n = len(hocrs)
        pages = pages[:n]
        if n < 3:
            return
        raw = []
        for pg, h in zip(pages, hocrs):
            man = (pg.overrides or {}).get("label")
            lab, c = O.page_label_candidate(h)
            flat = p.root / "cache" / "processed" / f"{pg.key}_flat.jpg"
            if not man and (lab is None or c < 0.9) and flat.exists():          # a number in white on a dark head band: the word reading does not see it (as in the export)
                try:
                    bl, bc = O.band_folio(flat, pg.part, p.root / "cache" / "ocr" / f"{pg.key}.band")
                    if bl and bc >= (0.3 if lab is None else 0.75):
                        lab, c = bl, bc
                except Exception:  # noqa: BLE001
                    swallowed("background.band_folio")
            raw.append((lab, c, man))
        from ..capture.identity import repeated_pages_of
        again = repeated_pages_of(p, pages)                  # second shots of a page are not counted
        kept = [i for i in range(n) if i not in again]
        found = dict(zip(kept, O.correct_labels([raw[i] for i in kept], list(range(len(kept))), [pages[i].part for i in kept],
                                                [pages[i].ptype == "image" for i in kept])))
        labels = [found[again.get(i, i)] for i in range(n)]
        per: dict[int, list] = {}
        guess: dict[int, str] = {}
        for i, (pg, (lab, c)) in enumerate(zip(pages, labels), 1):
            if lab:
                guess[pg.capture_id] = lab
        spans = GOAL.ranges(p)
        for pos, sev, code, params in V.label_issues(pages, labels):
            if code == "page_missing" and spans and not GOAL.between(spans, params["a"], params["b"]):
                continue                                         # not part of what is meant to be scanned
            pg = pages[pos - 1]
            msg, act = V.describe(code, params)
            per.setdefault(pg.capture_id, []).append({"part": pg.part, "code": code, "severity": "error" if code in HEAVY else sev,
                                                      "message": msg, "action": act, "params": params, "label": guess.get(pg.capture_id)})
        for pos, other in V.repeated_pages(hocrs):
            pg = pages[pos - 1]
            msg, act = V.describe("double_capture", {"other": other})
            per.setdefault(pg.capture_id, []).append({"part": pg.part, "code": "double_capture", "severity": "warn", "message": msg,
                                                      "action": act, "params": {"other": other}, "label": guess.get(pg.capture_id)})
        for cid in {pg.capture_id for pg in pages}:
            self._store(p, cid, "book", per.get(cid, []))
        tmp = p.root / "cache" / "live_labels.tmp"
        # numbers only counted on past the last one that was read say nothing about missing pages: covers and advertisements lie there, and they are sorted later
        end = max((i for i, (lab, c) in enumerate(labels) if lab and c >= 0.9), default=-1) + 1
        tmp.write_text(json.dumps({pg.key: lab for pg, (lab, _) in zip(pages[:end], labels) if lab}))
        tmp.replace(p.root / "cache" / "live_labels.json")
        self._keep_labels(p, pages, labels)

    @staticmethod
    def _keep_labels(p: Project, pages: list, labels: list):
        """A stored number that no longer fits (pages moved or added since it was read) is replaced where the book is sure;
        what was typed by hand stays. An export reads the numbers once more, with its closer look at the margins."""
        for pg, (lab, conf) in zip(pages, labels):
            if lab and conf >= 0.9 and lab != pg.label and not (pg.overrides or {}).get("label"):
                p.db.execute("UPDATE pages SET label=?, label_conf=?, label_src='ocr' WHERE id=?", (lab, conf, pg.id))

    # ---------- for the API ----------
    @staticmethod
    def advice(p: Project) -> list[dict]:
        pos_of = {}
        for i, pg in enumerate(p.pages(), 1):
            pos_of.setdefault(pg.capture_id, i)
        rows, quiet = STANDING.notes(p, p.pages()), STANDING.quiet_kinds(p, set(pos_of))
        out = []
        for r in rows:
            heavy = r["code"] in HEAVY or r["severity"] == "error"
            out.append({"id": r["id"], "scan": r["capture_id"], "pos": pos_of[r["capture_id"]], "part": r["part"], "kind": r["kind"],
                        "code": r["code"], "severity": r["severity"], "message": r["message"], "action": r["action"],
                        "params": r["params"], "label": r["label"], "heavy": heavy, "quiet": r["code"] in quiet and not heavy})
        return out

    @staticmethod
    def dismiss(p: Project, advice_id: int | None = None, scan: int | None = None):
        if advice_id is not None:
            p.db.execute("UPDATE advice SET dismissed=1 WHERE id=?", (advice_id,))
        if scan is not None:
            p.db.execute("UPDATE advice SET dismissed=1 WHERE capture_id=?", (scan,))
