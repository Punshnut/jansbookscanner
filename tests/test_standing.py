"""Findings of the scan: what a whole check or the read number settled is gone, a blurred shot stays, a kind put away again and again is quiet."""
import json
import os
import tempfile
import time
from pathlib import Path

os.environ.setdefault("JBS_HOME", tempfile.mkdtemp())
from bookscan.app.background import Background  # noqa: E402
from bookscan.core.project import Project  # noqa: E402
from bookscan.output import standing, todos  # noqa: E402

fails = []


def check(name, ok, info=""):
    print(("  ok  " if ok else " FAIL "), name, info if not ok else "")
    if not ok:
        fails.append(name)


def main():
    p = Project.create("NOTES")
    ids = []
    for n in range(14):
        cid = p.db.execute("INSERT INTO captures(file, ts, layout, status) VALUES (?, 0, 'single', 'ok')", (f"raw/s{n:06d}.jpg",)).lastrowid
        p.db.execute("INSERT INTO pages(capture_id, part, sort_key, status) VALUES (?, 'F', ?, 'ok')", (cid, n))
        ids.append(cid)

    def say(cid, code, kind="page", sev="warn", dismissed=0, ago=100):
        p.db.execute("INSERT INTO advice(capture_id, kind, part, code, severity, message, action, params, dismissed, created) VALUES (?,?,'F',?,?,'','','{}',?,?)",
                     (cid, kind, code, sev, dismissed, time.time() - ago))
    shown = lambda: {(a["scan"], a["code"], a["quiet"]) for a in Background.advice(p)}      # noqa: E731
    say(ids[0], "glare"), say(ids[1], "glare"), say(ids[2], "blurred_shot", "shot", "error"), say(ids[3], "number_covered")
    check("all stand before a check", len(shown()) == 4, shown())
    p.db.execute("UPDATE pages SET label='7', label_conf=.9 WHERE capture_id=?", (ids[3],))
    check("the number is known: not covered", len(shown()) == 3, shown())
    (p.root / "cache").mkdir(exist_ok=True)
    (p.root / "cache" / "issues.json").write_text(json.dumps([{"capture": ids[1], "code": "glare"}]))
    check("the check settles what it no longer finds, never a blurred shot", shown() == {(ids[1], "glare", False), (ids[2], "blurred_shot", False)}, shown())
    check("the blurred shot stays in the list of what is open", [f["scan"] for f in todos.findings(p)] == [ids[2]])
    bg = Background._store
    bg(None, p, ids[1], "page", [{"part": "F", "code": "glare", "severity": "warn", "message": "", "action": "", "params": {}}])
    check("said again in the same words keeps its time", p.db.execute("SELECT created FROM advice WHERE capture_id=?", (ids[1],)).fetchone()[0] < time.time() - 50)
    for cid in ids[4:9]:
        say(cid, "glare", dismissed=1)
        say(cid, "gutter_wrong", sev="error", dismissed=1)
    say(ids[9], "gutter_wrong", sev="error", ago=-5)
    check("five times put away: quiet, an error never", shown() >= {(ids[1], "glare", True), (ids[9], "gutter_wrong", False)}, shown())
    say(ids[10], "glare"), say(ids[11], "glare")
    p.db.execute("UPDATE pages SET status='trash' WHERE capture_id IN (?,?)", (ids[10], ids[11]))
    check("two new shots because of it: loud again", (ids[1], "glare", False) in shown(), shown())
    assert standing.checked(p.root)[1] == {ids[1]: {"glare"}}
    p.close()


main()
raise SystemExit(f"{len(fails)} failed" if fails else 0)
