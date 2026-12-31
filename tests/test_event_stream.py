"""The live stream after a scan was stopped and started again: every start is a new engine that counts its events from 1."""
import os
import tempfile
import unittest
from collections import deque
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ["JBS_HOME"] = tempfile.mkdtemp(prefix="jbs-stream-")      # never the real books

from bookscan.app import server  # noqa: E402
from bookscan.app.server import fresh_events, new_covers
from bookscan.core.project import Project


def engine(n):
    return SimpleNamespace(events=deque({"id": i} for i in range(1, n + 1)), ev_id=n)


class EventStream(unittest.TestCase):
    def test_each_event_once(self):
        eng = engine(3)
        new, mark = fresh_events(eng, (None, 0))
        self.assertEqual([1, 2, 3], [e["id"] for e in new])
        self.assertEqual([], fresh_events(eng, mark)[0])
        eng.events.append({"id": 4})
        self.assertEqual([4], [e["id"] for e in fresh_events(eng, mark)[0]])

    def test_second_scan_is_heard(self):
        mark = fresh_events(engine(150), (None, 0))[1]
        mark = fresh_events(None, mark)[1]
        self.assertEqual([1, 2], [e["id"] for e in fresh_events(engine(2), mark)[0]])


class Covers(unittest.TestCase):
    def test_told_once_and_again_when_made_anew(self):
        with tempfile.TemporaryDirectory() as d:
            p = Project(Path(d) / "Book")
            page = SimpleNamespace(key="s000001_L", overrides={})
            flat = p.root / "cache" / "processed" / "s000001_L_flat.jpg"
            flat.parent.mkdir(parents=True, exist_ok=True)
            seen = {}
            with mock.patch.object(server.PL, "find", lambda name: p.root if name == "Book" else None), mock.patch.object(Project, "pages", lambda self: [page]):
                self.assertEqual({"Book": ["s000001_L", 0]}, new_covers(["Book", "away"], seen))
                self.assertEqual({}, new_covers(["Book"], seen))
                flat.write_bytes(b"x")
                self.assertGreater(new_covers(["Book"], seen)["Book"][1], 0)
                os.utime(flat, (1, 1))
                self.assertEqual({"Book": ["s000001_L", 1000]}, new_covers(["Book"], seen))
                page.key = "s000002_L"
                self.assertEqual({"Book": ["s000002_L", 0]}, new_covers(["Book"], seen))
            p.db.close()


class AwayShelf(unittest.TestCase):
    def test_books_of_a_drive_that_is_gone(self):
        with tempfile.TemporaryDirectory() as d:
            home, disk = Path(d) / "home", Path(d) / "disk"
            home.mkdir()
            disk.mkdir()
            rows = [{"name": "Near", "folder": str(home)}, {"name": "Far", "title": "Far away", "folder": str(disk), "pages": 3}]
            with mock.patch.object(server.PL, "main", lambda: home), mock.patch.object(server.PL, "folders", lambda: [home, disk]):
                server.Away().keep(rows)
                self.assertEqual([], server.Away().books())
                disk.rmdir()
                self.assertEqual(["Far away"], [b["title"] for b in server.Away().books()])


if __name__ == "__main__":
    unittest.main()
