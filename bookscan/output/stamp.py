"""The small line every export file carries about where it comes from: the name to search for, the licence, that it works offline.

One place for the wording, so every format says the same and a reader who finds such a file can look the program up by name.
No web address is written into the files: the name is the keyword.
"""
from __future__ import annotations

from .. import __version__
from ..core.config import APP_NAME

LICENCE = "AGPL-3.0"


def tool() -> str:
    """Short form for the 'creator tool' fields."""
    return f"{APP_NAME} {__version__}"


def line() -> str:
    """The sentence: what made the file, that it is free software, that it needs no internet. Search keyword: the name."""
    return f"Made with {tool()} - free open-source book scanner ({LICENCE}), works offline. Search: {APP_NAME}"


def producer(parts: str = "") -> str:
    """Text for the PDF producer field; `parts` names the libraries used."""
    return f"{tool()} - free software ({LICENCE}), offline" + (f" ({parts})" if parts else "")
