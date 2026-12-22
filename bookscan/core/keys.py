"""One key in the terminal while a long job runs: p (or the space bar) pauses it, the same key goes on. Ctrl+C still ends it.
Only where the input is a real terminal; elsewhere (pipes, services) nothing is read and nothing changes."""
from __future__ import annotations

import contextlib
import sys
import threading
import time

from . import progress


class PauseKey:
    def __init__(self, say=print):
        self.say = say
        self.on = False
        self._stop = threading.Event()

    def toggle(self):
        self.on = not self.on
        self.say("Paused - press p to go on" if self.on else "Going on")

    def _read(self, poll):
        while not self._stop.is_set():
            key = poll()
            if key and key.lower() in ("p", " "):
                self.toggle()
            elif key is None:
                time.sleep(0.1)


@contextlib.contextmanager
def pause_key(say=print, flag=None):
    """While the block runs, `progress.paused` answers to the key and to the file `flag` (which `jbs watch` in another window makes and
    removes). A no-op without a terminal."""
    if flag is not None and not (sys.stdin and sys.stdin.isatty()):
        old = progress.paused                                  # no keys, but a second window can still pause
        progress.paused = lambda: flag.exists()
        try:
            yield None
        finally:
            progress.paused = old
            flag.unlink(missing_ok=True)
        return
    if not (sys.stdin and sys.stdin.isatty()):
        yield None
        return
    handle = PauseKey(say)
    old_paused = progress.paused
    restore = None
    try:
        if sys.platform == "win32":
            import msvcrt

            def poll():
                return msvcrt.getwch() if msvcrt.kbhit() else None
        else:
            import select
            import termios
            import tty
            fd = sys.stdin.fileno()
            saved = termios.tcgetattr(fd)
            tty.setcbreak(fd)                                   # single keys, no echo; Ctrl+C is still a signal
            restore = lambda: termios.tcsetattr(fd, termios.TCSADRAIN, saved)    # noqa: E731

            def poll():
                return sys.stdin.read(1) if select.select([sys.stdin], [], [], 0.2)[0] else None
    except Exception:  # noqa: BLE001
        yield None                                              # a terminal that cannot do it: the job runs as before
        return
    progress.paused = lambda: handle.on or bool(flag and flag.exists())
    thread = threading.Thread(target=handle._read, args=(poll,), daemon=True)
    thread.start()
    say("Press p to pause, Ctrl+C to stop")
    try:
        yield handle
    finally:
        handle._stop.set()
        thread.join(timeout=0.5)
        progress.paused = old_paused
        if flag is not None:
            flag.unlink(missing_ok=True)
        if restore:
            restore()


def watch_keys(poll_s: float = 1.0):
    """Yields a key typed in the terminal or None every poll_s seconds; for `jbs watch`. Restores the terminal at the end."""
    if not (sys.stdin and sys.stdin.isatty()) or sys.platform == "win32":
        while True:
            time.sleep(poll_s)
            yield None
    import select
    import termios
    import tty
    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd)
    tty.setcbreak(fd)
    try:
        while True:
            yield sys.stdin.read(1) if select.select([sys.stdin], [], [], poll_s)[0] else None
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, saved)
