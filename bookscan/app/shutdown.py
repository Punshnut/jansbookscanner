"""Closing the program from the browser, the way Ctrl+C does it in the terminal, but step by step so that it can be shown:
first the scan (the picture being saved is finished), then running jobs (cancelled; what is done is kept), then the
background work, then the camera. Only then the server stops."""
from __future__ import annotations

import sys
import threading
import time

from ..core.log import swallowed
from ..core.term import paint

WAIT_S = 90          # longest wait for one step; after that closing goes on (worker processes are ended at the next start)


STEPS = {"scan": "ending the scan", "jobs": "stopping running tasks", "background": "finishing the background work",
         "camera": "letting the camera go", "server": "closing"}


def bar(done: int, total: int, text: str, width: int = 28) -> None:
    """One line in the terminal that fills up; a new line when it is full. A terminal that is gone is no error."""
    try:
        filled = round(width * done / max(1, total))
        blue = "1;32" if done >= total else "1;36"
        line = f"{paint('[', '2')}{paint('█' * filled, blue)}{paint('░' * (width - filled), '2')}{paint(']', '2')} {paint(f'{100 * done // max(1, total):3d} %', '1')}  {paint(text, '32' if done >= total else '0')}"
        tty = sys.stdout.isatty()
        print(("\r" if tty else "") + line + " " * 6, end="\n" if done >= total or not tty else "", flush=True)
    except (OSError, ValueError):
        pass


class Shutdown:
    def __init__(self):
        self.state: dict = {"closing": False, "step": "", "done": 0, "total": 0}
        self._lock = threading.Lock()
        self.thread: threading.Thread | None = None

    @property
    def closing(self) -> bool:
        return self.state["closing"]

    def begin(self, steps: list[tuple], finish) -> dict:
        """steps: [(name, start(), still_busy())]; finish() stops the server. A second call only reports."""
        with self._lock:
            if not self.closing:
                self.state.update(closing=True, step=steps[0][0] if steps else "server", done=0, total=len(steps) + 1)
                self.thread = threading.Thread(target=self._run, args=(steps, finish), name="shutdown")
                self.thread.start()
        return dict(self.state)

    def _run(self, steps: list[tuple], finish):
        for i, (name, start, busy) in enumerate(steps):
            self.state.update(step=name, done=i)
            bar(i, len(steps) + 1, STEPS.get(name, name))
            try:
                start()
                end = time.time() + WAIT_S
                while busy() and time.time() < end:
                    time.sleep(0.1)
            except Exception:  # noqa: BLE001
                swallowed("shutdown")                    # one part that fails must not keep the program open
        self.state.update(step="server", done=len(steps))
        bar(len(steps), len(steps) + 1, STEPS["server"])
        time.sleep(1.2)                                  # the page asks once more and sees that it is done
        self.state.update(done=len(steps) + 1)
        bar(len(steps) + 1, len(steps) + 1, "jbs is closed")
        finish()
