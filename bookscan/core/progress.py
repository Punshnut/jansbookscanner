"""Long tasks as many small steps: every finished unit (a capture, a page, a block of the PDF) is reported here, where it is
timed, can be paused or cancelled, and where the time left is worked out. The web UI sets `callback`."""
from __future__ import annotations

import contextlib
import json
import threading
import time
from .log import swallowed

callback = None          # callable(stage: str, done: int, total: int)
_local = threading.local()


@contextlib.contextmanager
def silent(hear=None):
    """Reports made by this thread inside the block are dropped (background work must not move the progress of a job).
    `hear(stage, done, total)` gets them instead."""
    _local.off, before = getattr(_local, "off", 0) + 1, getattr(_local, "hear", None)
    _local.hear = hear
    try:
        yield
    finally:
        _local.off -= 1
        _local.hear = before


class Cancelled(BaseException):
    """Raised by the listener to stop a task. A BaseException: the "a failing listener never breaks the task" rule and the
    per-page error handling must not swallow it."""


def stopped() -> bool:
    """Replaced by the web UI while a job runs."""
    return False


def paused() -> bool:
    """Replaced by the web UI and the command line; asked between two units of work."""
    return False


def checkpoint() -> None:
    """Between two small steps: waits while the job is paused, ends it when it is cancelled. What is finished is kept."""
    if getattr(_local, "off", 0):
        return
    since = None
    while paused() and not stopped():
        since = since or time.monotonic()
        time.sleep(0.2)
    if since:
        meter.waited(time.monotonic() - since)
    if stopped():
        raise Cancelled()


# The stages of an export in the order they run; a stage with nothing to do is left out but keeps its number,
# so "run 4 of 10" always names the same kind of work.
PHASES = ("Dewarping pages", "Weak pages with neighbour model", "Rendering pages (3 variants)", "OCR", "Tables and formulas", "Text and page numbers",
          "PDF color", "PDF gray", "PDF bw", "Full text and extras")
PHASES_TOTAL = len(PHASES)
GROUP = dict(zip(PHASES, ("straighten", "straighten", "draw", "read", "text", "text", "pdf", "pdf", "pdf", "extras")))      # the kinds of work the bar is divided into
SORTING = "Sorting the shots"          # comes before them: no part of the bar, but it takes its time

# Seconds one unit (a capture or a page) of each stage takes, before this computer has measured its own.
SECONDS = dict(zip(PHASES, (3.0, 3.0, 1.5, 3.0, 0.4, 0.3, 0.2, 0.2, 0.2, 0.08)))      # (the last stage counts one unit per page of the book)
SECONDS[SORTING] = 0.2                 # per capture


TRUST_UNITS = 25          # units of a stage after which the pace measured in this run counts alone


class Meter:
    """Times the stages of one job: how many units each did and how long they took, waiting left out."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.stages: dict[str, dict] = {}
        self.again = [0, 0]                       # pages straightened again so far, and how many of them came out other than before

    def see(self, stage: str, done: int, total: int):
        now = time.monotonic()
        s = self.stages.get(stage)
        if s is None or done < s["done"]:            # a second run over the same stage counts on top
            old = s or {"units": 0, "seconds": 0.0}
            s = self.stages[stage] = {"first": done, "done": done, "total": total, "at": now, "waited": 0.0, "units": old["units"], "seconds": old["seconds"], "base": (old["units"], old["seconds"])}
        s.update(done=done, total=total)
        s["units"] = s["base"][0] + done - s["first"]
        s["seconds"] = s["base"][1] + max(0.0, now - s["at"] - s["waited"])

    def waited(self, seconds: float):
        for s in self.stages.values():
            s["waited"] += seconds

    def rate(self, stage: str, history: dict) -> float:
        """Seconds per unit: what was measured now, trusted more with every unit (a few units are noisy: the first minute of a stage made the time left
        jump by minutes), mixed with what was measured before."""
        before = float(history.get(stage) or SECONDS.get(stage, 0.5))
        s = self.stages.get(stage)
        if s and s["units"] >= 3 and s["seconds"] > 0.5:
            w = min(1.0, s["units"] / TRUST_UNITS)
            return w * s["seconds"] / s["units"] + (1 - w) * before
        return before

    def note(self, stage: str, units: int, seconds: float):
        """A stage that does not report its units: measured as a whole."""
        self.stages[stage] = {"first": 0, "done": units, "total": units, "at": time.monotonic(), "waited": 0.0, "units": units, "seconds": seconds, "base": (0, 0.0)}

    def table(self) -> list[dict]:
        return [{"stage": k, "units": v["units"], "seconds": round(v["seconds"], 2), "per_unit": round(v["seconds"] / v["units"], 3)}
                for k, v in self.stages.items() if v["units"] > 0]


meter = Meter()


def pace(history: dict) -> float:
    """How much slower (>1) or quicker (<1) this run works than the history said, from the stages that have run for a while (the computer may be busy, the book may
    have larger pictures): the stages still to come are scaled by it."""
    mine = ref = 0.0
    for n, st in meter.stages.items():
        if n in PHASES and st["units"] >= 10 and st["seconds"] > 5:
            mine += st["seconds"]
            ref += st["units"] * float(history.get(n) or SECONDS.get(n, 0.5))
    return min(2.5, max(0.6, mine / ref)) if ref > 20 else 1.0


READ_FIRST = ("Dewarping pages", "Weak pages with neighbour model", "OCR", "Rendering pages (3 variants)", *PHASES[4:])      # an export that checks the book before reads first and draws the pages after


def shares(cost: dict[str, float]) -> dict[str, float]:
    """The part of the bar (in percent) each stage gets. By time alone the straightening and the drawing of the pages would take nine tenths of it and the borders of
    all other stages would crowd at its right end; so half of the bar goes by time, the other half is dealt out evenly to the kinds of work there are."""
    groups: dict[str, list[str]] = {}
    for n in PHASES:
        if cost.get(n, 0) > 0:
            groups.setdefault(GROUP[n], []).append(n)
    whole = sum(cost[n] for g in groups.values() for n in g)
    out = dict.fromkeys(PHASES, 0.0)
    for names in groups.values():
        mine = sum(cost[n] for n in names)
        wide = 50.0 * mine / whole + 50.0 / len(groups)
        for n in names:
            out[n] = wide * (0.5 * cost[n] / mine + 0.5 / len(names))
    return out


class Track:
    """Where a job stands on its bar and how long it still takes. The parts of the bar are dealt out once, at the start, so its borders stand still and the bar never
    falls back. The time left is worked out apart from that, from what the stages really turn out to have to do; a stage that runs a second time for some
    pages leaves the bar where it is, but its time counts, and so does that of the stages it brings along."""

    def __init__(self, units: dict[str, int], history: dict, read_first: bool = False, same_drawing: bool = False):
        self.units, self.history, self.read_first = dict(units), history, read_first
        self.same_drawing = same_drawing
        self.order = READ_FIRST if read_first else PHASES
        self.cost = {n: self.units.get(n, 0) * self._before(n) for n in PHASES}
        self.share = shares(self.cost)
        self.ran: dict[str, int] = {}             # stage -> units of its last run in this job
        self.drawn: int | None = None             # the pages of the largest run of the drawing
        self.top = -1                             # the stage furthest along, as a place in the order
        self.shown = 0.0

    def _before(self, name: str) -> float:
        return float(self.history.get(name) or SECONDS.get(name, 0.5))

    def _place(self, stage: str) -> int:
        """The place of a stage in the order. The page numbers are read twice where the book is read first: the first time belongs to the reading."""
        if self.read_first and stage == "Text and page numbers" and not any(n in self.ran for n in self.order[3:] if n != stage):
            stage = "OCR"
        return self.order.index(stage)

    def see(self, stage: str, done: int, total: int) -> tuple[float, float]:
        """(percent, seconds left) now that `stage` reports done/total."""
        at = self._place(stage)
        name = self.order[at]
        if at >= self.top:
            self.top = at
            part = 1.0 if name != stage else min(1.0, done / total) if total else 0.0
            self.shown = max(self.shown, min(100.0, sum(self.share[n] for n in self.order[:at]) + self.share[name] * part))
        if name == stage:
            self.ran[stage] = total
            if stage == "Rendering pages (3 variants)":
                self.drawn = max(self.drawn or 0, total)
        return round(self.shown, 1), self._left(stage, at, max(0, total - done), total)

    def _left(self, stage: str, at: int, rest: int, total: int) -> float:
        later = 0.0
        drawn = self.drawn
        looked, other = meter.again
        still = self.same_drawing and drawn is None and looked >= 12 and other <= 0.05 * looked      # the pages come out as they were: they need no new picture and no new reading
        for n in self.order[at + 1:]:
            todo = self.units.get(n, 0)
            if n in self.ran:                     # it is done; what this stage makes again it has to do again
                todo = min(self.ran[n], total)
            elif n == "OCR" and drawn is not None:            # pages that came out as they were are not read again either
                todo = min(todo, drawn)
            elif still and n in ("Rendering pages (3 variants)", "OCR"):
                todo = round(todo * other / looked)
            later += todo * self._before(n)
        return rest * meter.rate(stage, self.history) + later * pace(self.history)

    def planned(self) -> float:
        """Seconds the whole job is expected to take, before anything is known about it."""
        return sum(self.cost.values())

    def step(self, stage: str, total: int) -> float:
        """Percent one unit of this stage is worth: the page uses it to let the bar creep on between two reports of a slow stage (not where the bar stands still)."""
        at = self._place(stage)
        return round(self.share[stage] / total, 4) if total and at == self.top and self.order[at] == stage else 0.0

    def number(self, stage: str) -> int:
        """The how-manieth stage this is, in the order of this job (the bar's own: it does not go back either)."""
        return max(self._place(stage), self.top) + 1


def smooth_left(prev: tuple[float, float] | None, now: float, new: float) -> float:
    """The time left, steadied: what the last answer promised has run down by itself since; a new answer pulls it only part of the way, so that single slow
    or quick units, or a stage that starts, do not make the clock jump. It still moves with every report."""
    if not prev:
        return new
    expected = max(0.0, prev[0] - (now - prev[1]))
    return expected + 0.35 * (new - expected)


def history_file():
    from .config import SCANS_ROOT
    return SCANS_ROOT.expanduser() / "perf.json"


def history() -> dict:
    """Seconds per unit this computer needed so far, by stage."""
    try:
        h = json.loads(history_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if float(h.get("Full text and extras") or 0) > 1.0:          # older runs counted this stage as six units of any book: seconds per unit of a whole book, not per page
        h.pop("Full text and extras", None)
    return h


def keep(project_root, fp: str = "") -> None:
    """After a job: what it measured goes into the project (cache/perf.json) and into the computer's averages."""
    rows = meter.table()
    if not rows:
        return
    try:
        f = project_root / "cache" / "perf.json"
        old = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else []
        f.write_text(json.dumps((old + [{"at": time.strftime("%Y-%m-%d %H:%M:%S"), "fp": fp, "stages": rows}])[-20:]), encoding="utf-8")
        avg = history()
        for r in rows:
            if r["units"] >= 3:
                avg[r["stage"]] = round(0.6 * r["per_unit"] + 0.4 * avg.get(r["stage"], r["per_unit"]), 3)
        from . import places
        places.make_dirs(history_file().parent)
        history_file().write_text(json.dumps(avg), encoding="utf-8")
    except (OSError, ValueError):
        swallowed("progress.keep")


def runs(project_root) -> list:
    try:
        return json.loads((project_root / "cache" / "perf.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def phase_of(stage: str) -> int:
    """1-based number of a stage in the export, 0 when it is not one of them."""
    return PHASES.index(stage) + 1 if stage in PHASES else 0


def report(stage: str, done: int, total: int) -> None:
    """One unit of work is done: time it, pass it on, and stop here if the job is paused or cancelled. A failing listener
    never breaks the task."""
    if getattr(_local, "off", 0):
        if getattr(_local, "hear", None):
            _local.hear(stage, done, total)
        return
    meter.see(stage, done, total)
    cb = callback
    if cb is not None:
        try:
            cb(stage, done, total)
        except Exception:  # noqa: BLE001
            swallowed("progress.report")
    checkpoint()
