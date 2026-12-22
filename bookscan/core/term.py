"""One look for the terminal: colourful progress bars and short, friendly status lines. Colour is left out by itself when the output is
not a terminal or NO_COLOR is set (rich and the plain fallback below both respect that)."""
from __future__ import annotations

import os
import sys

from rich.progress import BarColumn, MofNCompleteColumn, Progress, SpinnerColumn, TaskProgressColumn, TextColumn, TimeElapsedColumn, TimeRemainingColumn

ACCENT = "#5b8def"      # blue, like the web UI


def columns() -> list:
    """The columns of every progress bar: spinner, what is running, a bar that turns green when full, counts, time."""
    return [SpinnerColumn(style=ACCENT), TextColumn("[bold]{task.description}"),
            BarColumn(bar_width=None, complete_style=ACCENT, finished_style="green", pulse_style="cyan"),
            TaskProgressColumn(style="cyan"), MofNCompleteColumn(), TimeElapsedColumn(), TimeRemainingColumn()]


def progress(console, **kw) -> Progress:
    return Progress(*columns(), console=console, **kw)


def colour_on(stream=None) -> bool:
    stream = stream or sys.stdout
    return bool(getattr(stream, "isatty", lambda: False)()) and "NO_COLOR" not in os.environ and os.environ.get("TERM") != "dumb"


def paint(text: str, code: str, stream=None) -> str:
    """Plain ANSI for the few places without rich (server start, closing bar): code like "1;36"."""
    return f"\033[{code}m{text}\033[0m" if colour_on(stream) else text
