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
def silent():
    """Reports made by this thread inside the block are dropped (background work must not move the progress of a job)."""
    _local.off = getattr(_local, "off", 0) + 1
    try:
        yield
    finally:
        _local.off -= 1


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

# Seconds one unit (a capture or a page) of each stage takes, before this computer has measured its own.
SECONDS = dict(zip(PHASES, (3.0, 3.0, 1.5, 3.0, 0.4, 0.3, 0.2, 0.2, 0.2, 0.08)))      # (the last stage counts one unit per page of the book)


TRUST_UNITS = 25          # units of a stage after which the pace measured in this run counts alone


class Meter:
    """Times the stages of one job: how many units each did and how long they took, waiting left out."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.stages: dict[str, dict] = {}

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

    def table(self) -> list[dict]:
        return [{"stage": k, "units": v["units"], "seconds": round(v["seconds"], 2), "per_unit": round(v["seconds"] / v["units"], 3)}
                for k, v in self.stages.items() if v["units"] > 0]


meter = Meter()


def estimate(stage: str, done: int, total: int, units: dict[str, int], history: dict) -> tuple[float, float]:
    """(seconds left, percent done) of the whole export while `stage` is at done/total. units: how many each later stage
    will have at most; stages already computed earlier turn out quicker, so the answer errs on the long side."""
    k = phase_of(stage)
    if not k:
        return 0.0, 0.0
    cost = lambda name, n: n * meter.rate(name, history)         # noqa: E731
    before = sum(cost(n, units.get(n, 0)) for n in PHASES[:k - 1])
    here, left = cost(stage, total), cost(stage, max(0, total - done))
    later = sum(cost(n, units.get(n, 0)) for n in PHASES[k:])
    whole = before + here + later
    return left + later, round(100.0 * (before + here - left) / whole, 1) if whole else 0.0


def plan_of(units: dict[str, int], history: dict) -> dict[str, float]:
    """Seconds each stage is expected to take (units times the seconds per unit of the history)."""
    return {n: units.get(n, 0) * float(history.get(n) or SECONDS.get(n, 0.5)) for n in PHASES}


def pace(history: dict) -> float:
    """How much slower (>1) or quicker (<1) this run works than the history said, from the stages that have run for a while (the computer may be busy, the book may
    have larger pictures): the stages still to come are scaled by it."""
    mine = ref = 0.0
    for n, st in meter.stages.items():
        if st["units"] >= 10 and st["seconds"] > 5:
            mine += st["seconds"]
            ref += st["units"] * float(history.get(n) or SECONDS.get(n, 0.5))
    return min(2.5, max(0.6, mine / ref)) if ref > 20 else 1.0


def left_seconds(stage: str, done: int, total: int, units: dict[str, int], history: dict) -> float:
    """Seconds left of the whole job: the rest of this stage at its pace, the stages to come at the history scaled by the pace of this run."""
    k = phase_of(stage)
    if not k:
        return 0.0
    here = max(0, total - done) * meter.rate(stage, history)
    later = sum(units.get(n, 0) * float(history.get(n) or SECONDS.get(n, 0.5)) for n in PHASES[k:])
    return here + later * pace(history)


class Plan:
    """The percentage of a job, measured against a plan made at the start (seconds each stage is expected to take), so that it does not jump when a rate
    is measured anew. When a stage turns out much larger than planned the plan is made again, and what would then be a step back is faded out over the rest of
    the job (the bar never falls back, it only waits a little longer on the way to the end)."""

    def __init__(self, units: dict[str, int], history: dict):
        self.units, self.history = dict(units), history
        self.cost = plan_of(self.units, history)
        self.shown = 0.0
        self.adj = 0.0
        self.raw0 = 0.0

    def _raw(self, stage: str, done: int, total: int) -> float:
        k = phase_of(stage)
        whole = sum(self.cost.values())
        if not k or not whole:
            return 0.0
        frac = min(1.0, done / total) if total else 0.0
        return 100.0 * (sum(self.cost[n] for n in PHASES[:k - 1]) + self.cost[stage] * frac) / whole

    def percent(self, stage: str, done: int, total: int) -> float:
        if phase_of(stage) and total > self.units.get(stage, 0) * 1.25 + 3:       # much more than planned: plan again with the real size
            self.units[stage] = total
            self.cost = plan_of(self.units, self.history)
            raw = self._raw(stage, done, total)
            if self.shown > raw:
                self.adj, self.raw0 = self.shown - raw, raw
        raw = self._raw(stage, done, total)
        out = raw + (self.adj * (100.0 - raw) / (100.0 - self.raw0) if self.adj and self.raw0 < 100 else 0.0)
        self.shown = out = max(0.0, min(100.0, out))
        return round(out, 1)

    def step(self, stage: str, total: int) -> float:
        """Percent one unit of this stage is worth: the page uses it to let the bar creep on between two reports of a slow stage."""
        whole = sum(self.cost.values())
        return round(100.0 * self.cost.get(stage, 0) / whole / total, 4) if whole and total else 0.0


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
        return
    meter.see(stage, done, total)
    cb = callback
    if cb is not None:
        try:
            cb(stage, done, total)
        except Exception:  # noqa: BLE001
            swallowed("progress.report")
    checkpoint()
