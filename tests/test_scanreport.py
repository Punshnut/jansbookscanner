"""The scan report: sessions from the event log, and the note on what the automatic mode lost to a hand.

Usage: PYTHONPATH=. .venv/bin/python tests/test_scanreport.py
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

from bookscan.core import scanreport as SR

BAD = []


def check(name, cond, detail=""):
    print("OK  " if cond else "FAIL", name, "" if cond else f"-> {detail}")
    if not cond:
        BAD.append(name)


def main() -> int:
    root = Path(tempfile.mkdtemp())
    ev, t = [], 1000.0
    ev.append({"t": t, "session": 1, "id": 1, "kind": "started"})
    for i in range(12):
        t += 5
        ev.append({"t": t, "session": 1, "id": 2 + i, "kind": "decision", "what": "burst", "reason": "calm for 0.8 s after a page turn"})
    for i in range(6):
        t += 5
        ev.append({"t": t, "session": 1, "id": 20 + i, "kind": "decision", "what": "refused", "reason": SR.HAND})
    for i in range(5):
        t += 5
        ev.append({"t": t, "session": 1, "id": 30 + i, "kind": "saved", "scan": i + 1})
    ev.append({"t": t + 5, "session": 2, "id": 1, "kind": "started"})
    ev.append({"t": t + 9, "session": 2, "id": 2, "kind": "decision", "what": "capture", "reason": SR.BY_HAND})
    ev.append({"t": t + 10, "session": 2, "id": 3, "kind": "saved", "scan": 6})
    (root / "events.jsonl").write_text("\n".join(json.dumps(e) for e in ev))
    ss = SR.sessions(root)
    check("two sessions are found", [s["session"] for s in ss] == [1, 2], ss)
    check("the automatic bursts and the ones lost to a hand are counted", ss[0]["auto"] == 12 and ss[0]["refused_hand"] == 6, ss[0])
    check("a session by hand is counted by hand", ss[1]["by_hand"] == 1 and ss[1]["captures"] == 1, ss[1])
    text = "\n".join(SR.lines(root))
    check("the report names what a hand cost", "6 were lost to a hand" in text, text)
    check("and has a table", "| 1 |" in SR.markdown(root, "Book"))
    print("Result:", "all ok" if not BAD else f"{len(BAD)} failures: {', '.join(BAD)}")
    return 1 if BAD else 0


if __name__ == "__main__":
    sys.exit(main())
