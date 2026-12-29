"""What is meant to be scanned of a book, and until when it is here: the settings `scan_range` ("1-180", empty = the whole book) and `return_by` (a date).

Page numbers outside the range are never missing. Pages that were scanned all the same stay in the book and in the files."""
from __future__ import annotations

import re
from datetime import date


def parse(text: str) -> list[tuple[int, int]]:
    """"1-180, 200" -> [(1, 180), (200, 200)]; ValueError when it is no list of printed page numbers."""
    out = []
    for part in re.split(r"[,;]", text or ""):
        if not part.strip():
            continue
        m = re.fullmatch(r"(\d{1,4})(?:\s*-\s*(\d{1,4}))?", part.strip())
        a, b = (int(m[1]), int(m[2] or m[1])) if m else (1, 0)
        if b < a:
            raise ValueError("Give page numbers like 1-180, 200")
        out.append((a, b))
    return sorted(out)


def valid_date(text: str) -> str:
    if text.strip():
        try:
            return date.fromisoformat(text.strip()).isoformat()
        except ValueError:
            raise ValueError("Give a date like 2027-01-31") from None
    return ""


def ranges(project) -> list[tuple[int, int]]:
    try:
        return parse(str(project.setting("scan_range") or ""))
    except ValueError:
        return []


def inside(spans: list[tuple[int, int]], n: int) -> bool:
    return not spans or any(a <= n <= b for a, b in spans)


def only(project, gaps: list[dict], wanted: list[int] = ()) -> list[dict]:
    """The gaps as far as they are part of the goal; pages named by hand as missing always count."""
    spans = ranges(project)
    if not spans:
        return gaps
    out = []
    for g in gaps:
        numbers = [n for n in g["numbers"] if inside(spans, n) or n in wanted]
        if numbers:
            out.append({**g, "numbers": numbers})
    return out


def between(spans: list[tuple[int, int]], a: int, b: int) -> int:
    """How many page numbers between a and b (both exclusive) belong to the goal."""
    if not spans:
        return max(0, b - a - 1)
    return sum(1 for n in range(a + 1, b) if inside(spans, n))


def length(project) -> int:
    """How many pages the book is meant to get (0 = unknown): the size of the range, else the length of the book."""
    spans = ranges(project)
    return len({n for a, b in spans for n in range(a, b + 1)}) if spans else int(project.setting("expected_pages") or 0)


def last(project) -> tuple[int, int]:
    """(the last page number to reach, how many short of it is still the end). A book ends with pages nobody numbers, a range ends where it says."""
    spans = ranges(project)
    return (max(b for _, b in spans), 0) if spans else (int(project.setting("expected_pages") or 0), 4)
