"""Starter for the double-click packages (Windows .exe, AppImage ...): start the web UI and open the browser.

No terminal knowledge needed: a small console window stays open while the program runs (closing it ends the program), the
browser opens by itself, and if something goes wrong a message box / the log file says what. The same starter works from the
source tree: python -m bookscan.app.launcher"""
from __future__ import annotations

import multiprocessing
import socket
import sys
import time
import traceback
import webbrowser

from ..core.config import SCANS_ROOT
from ..core.log import swallowed

PORT = 8765


def free_port(start: int = PORT, tries: int = 20) -> int:
    """First port from `start` on that nothing listens on."""
    for p in range(start, start + tries):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
    raise OSError("No free port found")


def message(text: str, title: str = "jansbookscanner") -> None:
    """Shows a message where a double-click user will see it (a console window may be gone already)."""
    print(text)
    try:
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, text, title, 0x10)
    except Exception:  # noqa: BLE001
        swallowed("launcher.message")


def main() -> int:
    """Entry point of the packaged desktop app.

    Reuses an already running instance, otherwise serves the web UI on a free port. Startup errors go to
    launcher.log and a native message box, because there is no console to read them from.
    """
    multiprocessing.freeze_support()                     # needed by the frozen Windows program for its worker processes
    from . import instances
    from .server import serve
    if instances.is_ours(PORT):                          # already running: just show it
        webbrowser.open(f"http://127.0.0.1:{PORT}")
        return 0
    try:
        port = free_port()
        print("jansbookscanner - leave this window open while you scan; close it to quit.")
        serve(port=port, open_browser=True, keep=True)
        return 0
    except Exception as e:  # noqa: BLE001
        log = SCANS_ROOT.expanduser() / "launcher.log"
        try:
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text(f"{time.strftime('%Y-%m-%d %H:%M:%S')}\n{traceback.format_exc()}")
        except OSError:
            pass
        message(f"jansbookscanner could not start:\n{e}\n\nDetails: {log}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
