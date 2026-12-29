"""What jbs writes to its terminal, kept for the browser: the web UI shows the same text, read-only.

`install()` puts a thin copy in front of stdout and stderr: everything still goes to the terminal as before (colour and
progress bars included, because the copy answers isatty() like the real stream), and a ring of the latest text is kept
here. The browser asks for what came after the last number it saw. Nothing leaves the
computer; the page is served on localhost only.
"""
from __future__ import annotations

import contextlib
import sys
import threading
import time

from . import journal
from .term import paint

LIMIT = 4_000_000          # characters kept; the oldest chunks go first


class Ring:
    """Chunks of text with a running number, newest last."""

    def __init__(self, limit: int = LIMIT):
        self.limit, self.chunks, self.size, self.seq = limit, [], 0, 0
        self.lock = threading.Lock()
        self.sink = None                       # FLIGHT: a second reader of the text

    def add(self, text: str) -> None:
        if not text:
            return
        with self.lock:
            self.seq += 1
            self.chunks.append((self.seq, text))
            self.size += len(text)
            while self.size > self.limit and len(self.chunks) > 1:
                self.size -= len(self.chunks.pop(0)[1])
        if self.sink:
            self.sink(text)

    def since(self, seq: int) -> dict:
        """The text after number `seq`. If that is older than the ring still holds, the whole ring comes with reset=True."""
        with self.lock:
            first = self.chunks[0][0] if self.chunks else self.seq + 1
            reset = seq < first - 1
            text = "".join(c for n, c in self.chunks if reset or n > seq)
            return {"seq": self.seq, "reset": reset, "text": text}


RING = Ring()
_quiet = threading.local()


@contextlib.contextmanager
def terminal_only():
    """Everything printed inside goes to the terminal only, not to the browser's mirror (hints that make no sense in the browser)."""
    _quiet.on = getattr(_quiet, "on", 0) + 1
    try:
        yield
    finally:
        _quiet.on -= 1


def print_local(*args, **kw) -> None:
    """print() for a line that only the terminal shows."""
    with terminal_only():
        print(*args, **kw)


class Tee:
    """A stream that writes to the real one and to the ring; everything else (isatty, fileno, encoding ...) is the real stream's."""

    def __init__(self, real, ring: Ring = RING):
        self._real, self._ring = real, ring

    def write(self, text):
        n = self._real.write(text)
        try:
            if getattr(_quiet, "on", 0):
                return n
            self._ring.add(text if isinstance(text, str) else bytes(text).decode("utf-8", "replace"))
        except Exception:  # noqa: BLE001 - the mirror never gets in the way of the terminal
            pass
        return n

    def writelines(self, lines):
        for line in lines:
            self.write(line)

    def __getattr__(self, name):
        return getattr(self._real, name)


def install() -> None:
    """Once per program: stdout and stderr both feed the ring."""
    for name in ("stdout", "stderr"):
        cur = getattr(sys, name)
        if cur is not None and not isinstance(cur, Tee):
            setattr(sys, name, Tee(cur))


KINDS = {"info": "36", "job": "1;34", "ok": "1;32", "warn": "1;33", "bad": "1;31"}


def say(kind: str, what: str, text: str = "", detail: str = "") -> None:
    """One friendly line: dim time, a coloured word for what it is, the thing, then the text.   12:03:41  export  Book  done in 3 min"""
    if what:                                    # not the single stages of a job
        journal.write(what, text, detail)
    try:
        stamp = time.strftime("%H:%M:%S")
        line = f"{paint(stamp, '2')}  {paint(f'{what:<8}', KINDS.get(kind, '0'))} {paint(text, '1') if text else ''}{(' ' + paint(detail, '2')) if detail else ''}"
        print(line.rstrip(), flush=True)
    except (OSError, ValueError):
        pass
