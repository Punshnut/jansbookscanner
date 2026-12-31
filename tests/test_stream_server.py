"""The live stream over a real connection: a scan stopped and started again is heard, also after the connection was lost in between.
Engine and disk are stand-ins; the server, its handler and the wire are the real ones.

Usage: .venv/bin/python -m unittest tests.test_stream_server
"""
import http.client
import json
import os
import tempfile
import threading
import time
import unittest
from collections import deque
from types import SimpleNamespace
from unittest import mock

os.environ["JBS_HOME"] = tempfile.mkdtemp(prefix="jbs-stream-")      # never the real books

from bookscan.app import server  # noqa: E402


class Engine:
    """What the stream asks of an engine: its state and its events, counted from 1."""

    def __init__(self, name="Book"):
        self.events, self.ev_id, self.running, self.p = deque(maxlen=50), 0, True, SimpleNamespace(name=name)

    def snapshot(self):
        return {"running": self.running, "project": self.p.name}

    def saved(self):
        self.ev_id += 1
        self.events.append({"id": self.ev_id, "kind": "saved"})


class Stream:
    """One browser: reads the stream line by line in a thread and keeps the scan events."""

    def __init__(self, port):
        self.got, self.states = [], 0
        self.conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        self.conn.request("GET", "/api/events")
        self.answer = self.conn.getresponse()
        threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        kind = ""
        try:
            for raw in self.answer:
                line = raw.decode().strip()
                if line.startswith("event: "):
                    kind = line[7:]
                elif line.startswith("data: ") and kind == "scan":
                    self.got.append(json.loads(line[6:])["id"])
                elif line.startswith("data: ") and kind == "state":
                    self.states += 1
        except (OSError, ValueError, AttributeError):
            pass

    def wait(self, ok, seconds=5.0):
        end = time.time() + seconds
        while time.time() < end:
            if ok(self):
                return True
            time.sleep(0.05)
        return False

    def cut(self):
        import socket
        try:
            self.answer.fp.raw._sock.shutdown(socket.SHUT_RDWR)      # the cable is pulled, nobody says goodbye
        except (OSError, AttributeError):
            pass


class StreamServer(unittest.TestCase):
    def setUp(self):
        self.patches = [mock.patch.object(server, "ENGINE", None), mock.patch.object(server, "new_covers", lambda *_: {}),
                        mock.patch.object(server.PL, "find", lambda name: None)]
        for p in self.patches:
            p.start()
        self.web = server.Server(("127.0.0.1", 0), server.Handler)
        self.port = self.web.server_address[1]
        threading.Thread(target=self.web.serve_forever, daemon=True).start()

    def tearDown(self):
        self.web.shutdown()
        self.web.server_close()
        for p in self.patches:
            p.stop()

    def test_stop_and_start_again(self):
        first = server.ENGINE = Engine()
        s = Stream(self.port)
        self.assertTrue(s.wait(lambda s: s.states > 0))
        for _ in range(5):
            first.saved()
        self.assertTrue(s.wait(lambda s: s.got == [1, 2, 3, 4, 5]), s.got)
        first.running = False
        second = server.ENGINE = Engine()
        second.saved()
        self.assertTrue(s.wait(lambda s: s.got == [1, 2, 3, 4, 5, 1]), s.got)
        s.cut()

    def test_connection_lost_in_the_middle(self):
        server.ENGINE = Engine()
        s = Stream(self.port)
        self.assertTrue(s.wait(lambda s: s.states > 0))
        server.ENGINE.saved()
        self.assertTrue(s.wait(lambda s: s.got == [1]), s.got)
        s.cut()
        server.ENGINE = Engine()                               # stopped and started while nobody listened
        server.ENGINE.saved()
        again = Stream(self.port)
        self.assertTrue(again.wait(lambda s: s.states > 0))
        server.ENGINE.saved()
        self.assertTrue(again.wait(lambda s: s.got == [2]), again.got)      # the new one is heard; the old one is not beeped long after
        again.cut()


if __name__ == "__main__":
    unittest.main()
