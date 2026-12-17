"""One look at the set-up when a scan starts, before the first page is saved: is a book there, is the light right, does
the paper glare, is the picture as sharp and as bright as in the earlier captures of this book?"""
from __future__ import annotations

import json
import statistics

GLARE = 0.004          # share of blown-out pixels on a page from which the reflection is worth moving the lamp
SOFTER = 0.6           # sharpness below this share of the book's usual one
OTHER_LIGHT = 25.0     # paper brightness this far from the book's usual one


def earlier(project, limit: int = 40) -> dict:
    """What the latest captures of this book looked like: {"sharpness", "brightness"} medians, empty for a new book."""
    rows = project.db.execute("SELECT info FROM captures WHERE status='ok' ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    found: dict[str, list[float]] = {"sharpness": [], "brightness": []}
    for r in rows:
        try:
            report = json.loads(r[0] or "{}").get("report") or {}
        except (ValueError, TypeError):
            continue
        for key, values in found.items():
            if report.get(key):
                values.append(float(report[key]))
    return {k: statistics.median(v) for k, v in found.items() if len(v) >= 5}


def evaluate(report, glare: dict, before: dict) -> list[dict]:
    """[{key, level: ok|warn|bad}] from a frame report, the glare per page and what earlier captures looked like."""
    out = []

    def add(key, level):
        out.append({"key": key, "level": level})
    if report.coverage < 0.08:
        add("no_book", "bad")
        return out                                  # without a book the other figures mean nothing
    if report.light == "on":
        add("lamp_off", "bad")
    elif report.light == "brighter":
        add("too_dark", "warn")
    elif report.light in ("darker", "glare"):
        add("too_bright", "warn")
    if max(glare.values(), default=0.0) > GLARE:
        add("glare", "warn")
    if before.get("sharpness") and report.sharpness < SOFTER * before["sharpness"]:
        add("softer", "warn")
    if before.get("brightness") and abs(report.brightness - before["brightness"]) > OTHER_LIGHT and not any(x["key"] in ("too_dark", "lamp_off") for x in out):
        add("other_light", "warn")
    if len(report.touches) >= 3:
        add("too_close", "warn")
    if not out:
        add("fine", "ok")
    return out
