"""A fine record of the last export of a book: what ran when, how far it was, what the clock promised.

Every project keeps `cache/timeline.jsonl` of its latest job that has stages (an export or a processing run); the next such job
overwrites it. Four rows a second say where the job stands (stage, units, percentage, time left, whether the camera is
scanning, load of the computer, free memory); every report of a stage is a row of its own. `jbs timeline BOOK` reads it back:
time per stage, how far the promised end was from the real one, jumps of the clock.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from . import governor as GV
from .log import swallowed
from .system import available_gb

NAME = "timeline.jsonl"
EVERY = 0.25            # seconds between two rows of the sampler


def path_of(root: Path) -> Path:
    return Path(root) / "cache" / NAME


class Timeline:
    """Writes the record of one job; `stop()` closes it. Never raises: a record that cannot be written is no reason to stop an export."""

    def __init__(self, root: Path, job: dict, header: dict):
        self.job = job
        self.root = Path(root)
        self.t0 = time.time()
        self.lock = threading.Lock()
        self.stopping = threading.Event()
        self.f = None
        try:
            p = path_of(root)
            p.parent.mkdir(parents=True, exist_ok=True)
            self.f = open(p, "w", encoding="utf-8", buffering=1 << 16)
        except OSError:
            swallowed("timeline.open")
            return
        self.put({"ev": "start", "kind": job.get("kind"), "project": job.get("project"), "at": time.strftime("%Y-%m-%d %H:%M:%S"), **header})
        self.thread = threading.Thread(target=self._sample, daemon=True, name="timeline")
        self.thread.start()

    def put(self, row: dict) -> None:
        if not self.f:
            return
        row = {"t": round(time.time() - self.t0, 3), **row}
        try:
            with self.lock:
                self.f.write(json.dumps(row, separators=(",", ":")) + "\n")
        except (OSError, ValueError):
            swallowed("timeline.put")

    def report(self, stage: str, done: int, total: int) -> None:
        """A stage reported its progress (called for every report, before the job's figures are worked out)."""
        self.put({"ev": "cb", "stage": stage, "done": done, "total": total})

    def _sample(self) -> None:
        j = self.job
        n = 0
        while not self.stopping.wait(EVERY):
            n += 1
            try:
                self.put({"ev": "s", "stage": j.get("stage"), "done": j.get("done"), "total": j.get("total"), "pct": j.get("overall"),
                          "left": j.get("left_s"), "unit_s": j.get("unit_s"), "paused": bool(j.get("paused")), "scan": GV.scanning(),
                          "load": round(os.getloadavg()[0], 2) if hasattr(os, "getloadavg") else None,
                          "free_gb": round(available_gb() or 0, 2)})
                if n % 20 == 0 and self.f:
                    self.f.flush()
            except Exception:  # noqa: BLE001
                swallowed("timeline.sample")

    def stop(self, state: str = "") -> None:
        self.stopping.set()
        self.put({"ev": "end", "state": state or self.job.get("state"), "seconds": round(time.time() - self.t0, 1)})
        try:
            if self.f:
                self.f.close()
        except OSError:
            swallowed("timeline.close")
        self.f = None
        try:                                                  # the development export tracker: this run joins the earlier ones (core/tracker.py)
            from . import tracker
            rows = read(self.root)
            tracker.record(self.root, rows, analyse(rows), tracker.issue_counts(self.root))
        except Exception:  # noqa: BLE001
            swallowed("timeline.tracker")


def read(root: Path) -> list[dict]:
    try:
        rows = [json.loads(x) for x in path_of(root).read_text(encoding="utf-8").splitlines() if x.strip()]
    except (OSError, ValueError):
        return []
    return rows


def analyse(rows: list[dict]) -> dict:
    """Stages with their start and length, the end the clock promised against the real one, and the jumps of the clock."""
    if not rows:
        return {}
    end = next((r for r in reversed(rows) if r["ev"] == "end"), None)
    total = end["seconds"] if end else rows[-1]["t"]
    stages: list[dict] = []
    for r in rows:
        if r["ev"] != "cb":
            continue
        if not stages or stages[-1]["stage"] != r["stage"]:
            if stages and r["stage"] in {s["stage"] for s in stages}:          # a stage run again for a few pages is not a new one
                continue
            stages.append({"stage": r["stage"], "start": r["t"], "end": r["t"], "units": r["total"]})
        stages[-1]["end"] = r["t"]
        stages[-1]["units"] = max(stages[-1]["units"] or 0, r["total"] or 0)
    for a, b in zip(stages, stages[1:] + [None]):
        a["seconds"] = round((b["start"] if b else total) - a["start"], 1)
    samples = [r for r in rows if r["ev"] == "s" and r.get("left") is not None and r.get("pct") is not None]
    errors = []
    for q in (5, 10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 99):
        s = next((r for r in samples if r["pct"] >= q), None)
        if s:
            errors.append({"pct": q, "t": s["t"], "promised_end": round(s["t"] + s["left"]), "real_end": round(total), "off_s": round(s["t"] + s["left"] - total)})
    jumps, last = [], None
    for r in samples:
        if last is not None:
            promised = r["t"] + r["left"]
            if abs(promised - last) > 150:
                jumps.append({"t": r["t"], "stage": r["stage"], "from_end": round(last), "to_end": round(promised)})
        last = r["t"] + r["left"]
    scanning = sum(EVERY for r in rows if r["ev"] == "s" and r.get("scan"))
    paused = sum(EVERY for r in rows if r["ev"] == "s" and r.get("paused"))
    loads = [r["load"] for r in rows if r["ev"] == "s" and r.get("load") is not None]
    return {"seconds": total, "state": end.get("state") if end else "running", "stages": stages, "errors": errors, "jumps": jumps[:40],
            "seconds_scanning": round(scanning), "seconds_paused": round(paused),
            "load_mean": round(sum(loads) / len(loads), 1) if loads else None, "load_max": max(loads) if loads else None}
