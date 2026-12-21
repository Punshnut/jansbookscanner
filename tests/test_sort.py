"""Sorting by printed page numbers: only the order changes, covers keep their places."""
from __future__ import annotations

import os
import sys
import tempfile

BAD = []


def check(name, ok, info=""):
    print(("OK   " if ok else "FAIL ") + name, info if not ok else "")
    if not ok:
        BAD.append(name)


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["JBS_HOME"] = tmp
        from bookscan.core.project import Project
        p = Project.create("SortBook", layout="double")
        sid = p.start_session("auto", "double", "synthetic")
        numbers = [None, 2, 6, 4, None, 8, None]                # cover, pages, one without a number, back cover
        caps = [p.add_capture(b"x", sid, "auto", "double", {})[0] for _ in numbers]
        for cid, n in zip(caps, numbers):
            if n:
                p.db.execute("UPDATE pages SET label=?, label_conf=0.95 WHERE capture_id=? AND part='L'", (str(n), cid))
        p.db.execute("UPDATE pages SET overrides=? WHERE capture_id=?", ('{"mode": "cover"}', caps[-1]))

        def order():
            return list(dict.fromkeys(q.capture_id for q in p.pages()))

        before = order()
        check("asking changes nothing", p.sort_by_numbers()["moved"] == 1 and order() == before, order())
        p.sort_by_numbers(apply=True)
        want = [caps[i] for i in (0, 1, 3, 4, 2, 5, 6)]        # the unnumbered one stays behind page 4
        check("captures follow their page numbers", order() == want, order())
        check("a second run moves nothing", p.sort_by_numbers()["moved"] == 0)
        p.close()
    print("Result:", "all ok" if not BAD else f"{len(BAD)} failures")
    return 1 if BAD else 0


if __name__ == "__main__":
    sys.exit(main())
