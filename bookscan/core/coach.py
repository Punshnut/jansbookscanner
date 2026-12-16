"""Scan coach: one quiet line while you scan, from what the program already knows - your pace against your usual one, a break after a long run,
the lamp that got darker or brighter, the halfway marks of the book. Never more than one hint, never nagging: a hint is chosen only when it
has something to say. The rules work on plain numbers, so they can be tested."""
from __future__ import annotations

import json
import statistics

GAP = 600.0                 # ten minutes without a capture ends a run
BREAK_MIN = 45              # minutes of scanning without a pause before the break hint
LIGHT_STEP = 18.0           # paper brightness this far from the earlier captures counts as another light


def runs(times: list[float]) -> list[list[int]]:
    """Indices of the captures grouped into runs (a gap of GAP seconds starts a new one)."""
    out: list[list[int]] = []
    for i, t in enumerate(times):
        if out and t - times[out[-1][-1]] <= GAP:
            out[-1].append(i)
        else:
            out.append([i])
    return out


def pace(times: list[float], idx: list[int]) -> float | None:
    """Captures per hour over the given captures of one run; None if too few or too short."""
    if len(idx) < 8:
        return None
    span = times[idx[-1]] - times[idx[0]]
    return (len(idx) - 1) * 3600.0 / span if span > 60 else None


def hints(times: list[float], brightness: list[float | None], now: float, pages: int, expected: int, per_capture: int = 2, labels: list | None = None) -> dict | None:
    """The one hint to show now: {"key": ..., "n": ...} or None. times: capture times (seconds), brightness: paper brightness per capture.

    Priority ladder: only the most important hint is returned (page gap, lamp change, break, then pace).
    """
    if len(times) < 6 or now - times[-1] > GAP:
        return None                                                    # not scanning right now
    rs = runs(times)
    cur = rs[-1]
    nums = [(i, int(x)) for i, x in enumerate((labels or [])[-8:]) if x and str(x).isdigit()]
    for (ia, a), (ib, b2) in zip(nums, nums[1:]):                       # the printed numbers jump by more than the pages in between: a page was probably skipped
        if (b2 - a) - (ib - ia) >= 2 and b2 - a <= 12:
            return {"key": "gap", "a": a, "b": b2}
    minutes = (times[-1] - times[cur[0]]) / 60.0
    # the lamp changed: the last five against the (up to) twenty-five before them
    b = [x for x in brightness if x]
    if len(b) >= 15:
        recent, before = b[-5:], b[-30:-5]
        d = statistics.median(recent) - statistics.median(before)
        if abs(d) >= LIGHT_STEP:
            return {"key": "light_brighter" if d > 0 else "light_darker", "n": round(abs(d))}
    if minutes >= BREAK_MIN:
        return {"key": "break", "n": int(minutes)}
    # pace against the usual one (earlier runs)
    p_now = pace(times, cur[-20:])
    earlier = [pace(times, r) for r in rs[:-1]]
    earlier = [x for x in earlier if x]
    if p_now and len(earlier) >= 1:
        usual = statistics.median(earlier)
        diff = (p_now - usual) / usual
        if diff <= -0.25:
            return {"key": "slower", "n": round(-diff * 100), "pages_h": round(p_now * per_capture)}
        if diff >= 0.25:
            return {"key": "faster", "n": round(diff * 100), "pages_h": round(p_now * per_capture)}
    if expected and pages:                                            # the halfway marks
        share = pages / expected
        for mark in (75, 50, 25):
            if share * 100 >= mark and share * 100 < mark + 4:
                return {"key": "mark", "n": mark, "pages": pages, "of": expected}
    return None


def for_project(project, now: float) -> dict | None:
    rows = project.db.execute("SELECT ts, info FROM captures WHERE status='ok' ORDER BY ts").fetchall()
    times = [float(r["ts"]) for r in rows]
    br = []
    for r in rows:
        try:
            br.append(float((json.loads(r["info"] or "{}").get("report") or {}).get("brightness") or 0) or None)
        except (ValueError, TypeError):
            br.append(None)
    per = 2 if project.setting("layout") == "double" else 1
    pg = project.pages()
    return hints(times, br, now, len(pg), int(project.setting("expected_pages") or 0), per, [q.label for q in pg])
