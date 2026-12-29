"""The sign-off of a checked book: who looked through it, when, how many pages were ticked off, what is still open.
Written as acceptance_<date>.md into the project, with a checksum of the raw pictures it refers to."""
from __future__ import annotations

import hashlib
import time
from pathlib import Path
from ..core import finished as FIN


def write(project, name: str, note: str = "") -> Path:
    name = " ".join(name.split())[:80]
    if not name:
        raise ValueError("Please enter a name")
    pages = project.pages()
    marks = [(p.overrides or {}).get("mark") for p in pages]
    shown = [(i, p.label) for i, p in enumerate(pages, 1)]
    listed = lambda wanted: ", ".join(f"{i}" + (f" (p. {label})" if label else "") for (i, label), m in zip(shown, marks) if m == wanted) or "-"  # noqa: E731
    unticked = [str(i) for (i, _), m in zip(shown, marks) if m not in ("keep", "retake")]
    digest = hashlib.sha256()
    for f in sorted((Path(project.root) / "raw").rglob("*.jpg")):
        digest.update(f.name.encode() + hashlib.sha256(f.read_bytes()).digest())
    lines = [f"# Sign-off: {project.get_meta('title') or project.name}", "", f"- Checked by: {name}", f"- Date: {time.strftime('%Y-%m-%d %H:%M')}",
             f"- Pages: {len(pages)}, ticked off as fine: {marks.count('keep')}", f"- Marked for retaking: {listed('retake')}",
             f"- Not ticked off: {len(unticked)}" + (f" (positions {', '.join(unticked[:60])}{' ...' if len(unticked) > 60 else ''})" if unticked else ""),
             f"- Checksum of the raw pictures: sha256 {digest.hexdigest()}"]
    if note.strip():
        lines += ["", " ".join(note.split())[:1000]]
    out = FIN.need(project.root) / f"{project.name}_acceptance_{time.strftime('%Y%m%d-%H%M%S')}.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out
