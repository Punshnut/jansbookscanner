"""The report of the scanning itself: what happened in every session at the stand (from events.jsonl), kept with the book.

The quality report says how good the pages are; this one says how the scanning went: how long, how many captures by hand and by the
automatic mode, what the automatic mode refused and why, how many shots went to the bin, which findings were announced or only logged.
It is what a second person at the stand (or the same one next week) needs to see where the work was slowed down.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

# the reasons of the decision log, grouped by what they mean for the person at the stand
HAND = "a hand covers the text or lies far on the page in every frame"
MOVED = "the picture moved during the burst"
BY_HAND = "taken by hand (key, button or pedal)"
AUTO = "calm for"


def _events(path: Path) -> list[dict]:
    out = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        pass
    return out


def _about(es: list[dict], what: str) -> int:
    """How many events were about `what`. In older logs the subject stood in the place of the kind of the event."""
    return sum(e["kind"] == what or e.get("about") == what for e in es)


def sessions(root: Path) -> list[dict]:
    """One entry per session of the event log, in order."""
    ev = _events(Path(root) / "events.jsonl")
    by: dict[int, list[dict]] = {}
    for e in ev:
        if e.get("session") is not None:
            by.setdefault(int(e["session"]), []).append(e)
    out = []
    for sid, es in sorted(by.items()):
        saved = [e for e in es if e["kind"] == "saved"]
        if not saved and not any(e["kind"] == "decision" for e in es):
            continue
        dec = [e for e in es if e["kind"] == "decision"]
        reasons = Counter(str(d.get("reason") or "") for d in dec)
        auto = sum(n for r, n in reasons.items() if r.startswith(AUTO))
        refused_hand = reasons.get(HAND, 0)
        modes = [e["mode"] for e in es if e["kind"] == "mode"]
        dur = (es[-1]["t"] - es[0]["t"]) / 60.0
        out.append({"session": sid, "minutes": round(dur, 1), "captures": len(saved), "by_hand": reasons.get(BY_HAND, 0), "auto": auto,
                    "refused_hand": refused_hand, "moved": reasons.get(MOVED, 0), "same_page": sum(n for r, n in reasons.items() if r.startswith("same page")),
                    "already_in_book": sum(n for r, n in reasons.items() if "already in the book" in r),
                    "mode_changes": len(modes), "cone": _about(es, "cone"), "glare": _about(es, "glare"),
                    "low_quality": sum(1 for e in saved if e.get("quality") == "low"), "start": es[0]["t"]})
    return out


def lines(root: Path) -> list[str]:
    """For the quality report: one line for the whole scanning, and a note where the automatic mode cost time."""
    ss = sessions(root)
    if not ss:
        return []
    caps, mins = sum(s["captures"] for s in ss), sum(s["minutes"] for s in ss)
    md = [f"- Scanning: {len(ss)} session(s), {mins:.0f} min at the stand, {caps} captures ({caps / mins:.1f} a minute)" if mins else f"- Scanning: {len(ss)} session(s), {caps} captures"]
    for s in ss:
        tried = s["auto"] + s["refused_hand"] + s["moved"]
        if tried >= 10 and (s["refused_hand"] + s["moved"]) / tried >= 0.25:
            md.append(f"  - session {s['session']}: the automatic mode started {tried} captures, {s['refused_hand']} were lost to a hand that was still over the page "
                      f"and {s['moved']} to the picture moving; {s['by_hand']} captures were taken by hand")
    return md


def markdown(root: Path, name: str = "") -> str:
    """The scan report as a document."""
    ss = sessions(root)
    md = [f"# Scan report{' - ' + name if name else ''}", ""]
    if not ss:
        return "\n".join(md + ["No scanning sessions in the log."])
    md += ["| Session | Minutes | Captures | By hand | Automatic | Lost to a hand | Lost to motion | Mode changes | Reflection questions | Low quality |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for s in ss:
        md.append(f"| {s['session']} | {s['minutes']} | {s['captures']} | {s['by_hand']} | {s['auto']} | {s['refused_hand']} | {s['moved']} | {s['mode_changes']} | {s['cone'] + s['glare']} | {s['low_quality']} |")
    md += ["", *lines(root)]
    return "\n".join(md)
