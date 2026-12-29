"""The log every jbs keeps: ~/Scans/_log/jbs.log, plain text, small, on this computer only.

One line for each thing a person would want to look up later: start and end of the program, every job with its duration and
result, warnings, and errors with their traceback. No clicks, no pictures, no text of the books. It turns over at 1 MB and
keeps three older files. The detailed record for development is another one: see flight.py.
"""
from __future__ import annotations

import logging
import logging.handlers
import sys
import threading
import traceback

from . import config
from .log import swallowed

_file: logging.Handler | None = None


def start(version: str = "") -> None:
    """Open the log (once) and catch crashes of threads. A folder that cannot be written is no reason not to start."""
    global _file
    if _file is not None:
        return
    try:
        folder = config.SCANS_ROOT.expanduser() / "_log"
        folder.mkdir(parents=True, exist_ok=True)
        _file = logging.handlers.RotatingFileHandler(folder / "jbs.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        _file.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%Y-%m-%d %H:%M:%S"))
    except OSError:
        swallowed("journal.start")
        return
    hook = threading.excepthook

    def crashed(args):
        error(f"thread {getattr(args.thread, 'name', '?')}", args.exc_value)
        hook(args)

    threading.excepthook = crashed
    write("start", f"jbs {version}, Python {sys.version.split()[0]}, {sys.platform}")


def write(what: str, text: str = "", detail: str = "") -> None:
    if _file is None:
        return
    try:
        _file.emit(logging.LogRecord("jbs", logging.INFO, "", 0, "%s", (f"{what:<8} {text} {detail}".rstrip(),), None))
    except Exception:  # noqa: BLE001 - a log never disturbs the work
        swallowed("journal.write")


def error(what: str, e: BaseException) -> None:
    """An error with its traceback, indented so that every line with a time is one event."""
    trace = "".join(traceback.format_exception(type(e), e, e.__traceback__)).rstrip().replace("\n", "\n    ")
    write("error", f"{what}\n    {trace}")
