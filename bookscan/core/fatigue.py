"""Is the scanning slackening? A quiet watch over the captures of one session.

Every capture brings numbers that already exist: the quality score, the time since the last one, and what went wrong on the way
(a hand over the text, a burst that moved, a soft picture). A person who has turned pages for an hour lets the quality slip a
little at a time: softer shots, slower turns, more fingers on the print. The watch compares the latest 30 captures with the best
30 of the same session and speaks only when the evidence adds up to two points: a clear drop of the score (a large one counts twice), slower turns, more trouble. It never stops anything.
"""
from __future__ import annotations

import json
from pathlib import Path

WINDOW = 30            # captures in a window
MIN_CAPTURES = 90      # before this the best window is not known well enough
SCORE_DROP = 3.0       # points of the capture score below the best window
SCORE_DROP_BIG = 4.5   # a drop this large counts for two
PACE_SLOWER = 0.15     # share of time per capture above the best window (pauses over two minutes do not count)
TROUBLE_RATE = 0.25    # hand, moved burst or soft picture per capture, and at least this much more than in the best window
TROUBLE_MORE = 0.15
LONG_PAUSE_S = 120
BREAK_S = 600          # a break of ten minutes starts the watch afresh: the pause did its work

_TROUBLE = ("hand", "soft", "moved")


class Watch:
    """Feed it the decisions of the scan engine (`note`), ask `verdict()` after each capture."""

    def __init__(self):
        self.rows: list[dict] = []
        self._trouble = 0
        self._last_t: float | None = None

    def note(self, what: str, reason: str, values: dict, t: float) -> None:
        r = reason or ""
        if what == "refused" and ("hand" in r or "soft" in r) or what == "burst_aborted":
            self._trouble += 1
        elif what == "capture" and values.get("score") is not None:
            if self._last_t is not None and t - self._last_t > BREAK_S:
                self.rows.clear()
            gap = None if self._last_t is None or t - self._last_t > LONG_PAUSE_S else t - self._last_t
            self._last_t = t
            self.rows.append({"score": float(values["score"]), "gap": gap, "trouble": self._trouble})
            self._trouble = 0

    def verdict(self) -> dict:
        """{"tired": bool, "reasons": [...], "captures": n, "best": index of the best window, "drop": points}"""
        rows = self.rows
        out = {"tired": False, "reasons": [], "captures": len(rows)}
        if len(rows) < MIN_CAPTURES:
            return out
        wins = [rows[i:i + WINDOW] for i in range(0, len(rows) - WINDOW + 1, 10)]          # sliding by 10 captures
        mean = lambda xs: sum(xs) / len(xs) if xs else 0.0  # noqa: E731
        sc = [mean([x["score"] for x in w]) for w in wins]
        best = max(range(len(wins) - 1), key=lambda i: sc[i])                                 # the latest window is not its own yardstick
        now, ref = wins[-1], wins[best]
        points, why = 0, []
        drop = sc[best] - sc[-1]
        if drop >= SCORE_DROP:
            points += 2 if drop >= SCORE_DROP_BIG else 1
            why.append("score")
        gn, gr = [x["gap"] for x in now if x["gap"]], [x["gap"] for x in ref if x["gap"]]
        if gn and gr and mean(gn) > mean(gr) * (1 + PACE_SLOWER):
            points += 1
            why.append("pace")
        tn, tr = mean([x["trouble"] for x in now]), mean([x["trouble"] for x in ref])
        if tn >= TROUBLE_RATE and tn >= tr + TROUBLE_MORE:
            points += 1
            why.append("trouble")
        out.update(tired=points >= 2, reasons=why, drop=round(drop, 1), best_end=best * 10 + WINDOW)
        return out


def from_events(path: Path) -> Watch:
    """Replay a project's events.jsonl, per session (a new session starts the watch afresh): the last session's watch."""
    w, sess = Watch(), None
    try:
        for line in open(path, encoding="utf-8"):
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("session") != sess:
                sess, w = e.get("session"), Watch()
            if e.get("kind") == "decision":
                w.note(e.get("what", ""), e.get("reason", ""), e, float(e.get("t", 0)))
    except OSError:
        pass
    return w


def slackened(path: Path) -> list[dict]:
    """Per session of events.jsonl: where the watch first spoke ({"session", "capture", "reasons", "drop"}), for the quality report."""
    out, w, sess, hit = [], Watch(), None, False
    try:
        for line in open(path, encoding="utf-8"):
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("session") != sess:
                sess, w, hit = e.get("session"), Watch(), False
            if e.get("kind") == "decision":
                n = len(w.rows)
                w.note(e.get("what", ""), e.get("reason", ""), e, float(e.get("t", 0)))
                if not hit and len(w.rows) > n:
                    v = w.verdict()
                    if v["tired"]:
                        hit = True
                        out.append({"session": sess, "capture": len(w.rows), "reasons": v["reasons"], "drop": v["drop"]})
    except OSError:
        pass
    return out
