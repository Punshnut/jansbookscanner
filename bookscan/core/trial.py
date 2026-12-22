"""A trial export: a handful of pages from the body of the book, so that the look of the PDFs can be judged in a minute
before a whole book is made. It is the page range of an ordinary export (PDFs only, own file names), so it never touches
the finished files of the book."""
from __future__ import annotations

from .project import Project


def trial_range(project: Project, n: int = 10) -> tuple[int, int]:
    """(first, last), 1-based: n pages that start on the first chapter opener in the body (not in the front matter), or on the
    first page of text, and move back from the end of the book if there are fewer than n pages behind it."""
    pages = project.pages()
    total = len(pages)
    if total == 0:
        raise ValueError("The book has no pages yet")
    n = max(1, min(n, total))
    skip = min(total // 20, 12)                                        # the cover, title pages and contents come first
    kinds = [p.ptype or "" for p in pages]
    start = next((i for i in range(skip, total) if kinds[i] == "chapter"), None)
    if start is None:
        start = next((i for i in range(skip, total) if kinds[i] == "text"), 0)
    start = max(0, min(start, total - n))
    return start + 1, start + n
