"""Further copies of the finished files: the folder of the setting `export_dir`, and any folder a single export or "copy the finished files" wrote to.

jbs remembers in the book (copies.json) where it put copies, so that a passage that is blacked out later goes from them as well. A copy on a disk
that is not connected at that moment is noted as old and removed as soon as the disk is there again (looked for after every export).
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Callable

NAME = "copies.json"


def _read(root: Path) -> list[dict]:
    try:
        rows = json.loads((Path(root) / NAME).read_text(encoding="utf-8"))
        here = str(Path(root).resolve())
        # a book that was copied (restored beside the original) must never touch the copies of the original
        return [r for r in rows if isinstance(r, dict) and r.get("folder") and (r.get("book") in (None, here) or not (Path(r["book"]) / "project.db").is_file())]
    except (OSError, ValueError, TypeError):
        return []


def _write(root: Path, rows: list[dict]) -> None:
    f = Path(root) / NAME
    if not rows:
        f.unlink(missing_ok=True)
        return
    tmp = f.with_suffix(".part")
    tmp.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, f)


def finished(folder: Path, name: str) -> list[Path]:
    """The finished files of a book in a folder. The project archive (.jbs) is no finished file and never travels along."""
    if not Path(folder).is_dir():
        return []
    return [f for f in sorted(Path(folder).iterdir()) if f.is_file() and f.name.startswith((f"{name}.", f"{name}_")) and f.suffix not in (".jbs", ".part")]


def put(files: list[Path], folder: Path, name: str, root: Path, report: Callable[[int, int], None] | None = None) -> Path:
    """Copies files into <folder>/<name>. The folder itself is not made: a disk that is unplugged stays unplugged."""
    folder = Path(folder).expanduser()
    if not folder.is_dir():
        raise OSError("the folder is not there")
    target = folder / name
    if target.resolve() == Path(root).resolve() or (target / "project.db").exists():     # a book of this name lives there: its folder is not a place for loose files
        target = folder / f"{name}_files"
    if any(f.parent.resolve() == target.resolve() for f in files):
        raise OSError("the finished files are there already")
    need = sum(f.stat().st_size for f in files)
    if shutil.disk_usage(folder).free < need * 1.02:
        raise OSError("not enough room")
    target.mkdir(exist_ok=True)
    note(root, target)                                             # before the first byte: also half a copy is one that has to be found again
    for i, f in enumerate(files):
        if report:
            report(i + 1, len(files))
        part = target / (f.name + ".part")
        try:
            shutil.copyfile(f, part)
            os.replace(part, target / f.name)
        finally:
            part.unlink(missing_ok=True)
    return target


def note(root: Path, target: Path) -> None:
    """Fresh files lie in `target` now."""
    rows = [r for r in _read(root) if r["folder"] != str(target)]
    _write(root, [*rows, {"folder": str(target), "book": str(Path(root).resolve())}])


def folders(root: Path, name: str, export_dir: str = "") -> list[Path]:
    """Every folder with copies that can be reached now."""
    out = [Path(r["folder"]) for r in _read(root)]
    if export_dir.strip():
        out.append(Path(export_dir).expanduser() / name)
    return [f for f in dict.fromkeys(out) if f.is_dir()]


def clear(root: Path, name: str, export_dir: str = "", remove: Callable[[Path], None] = Path.unlink) -> list[str]:
    """Takes the copies away because they show what was blacked out. Returns what went; what cannot be reached is noted for later."""
    gone = []
    for folder in folders(root, name, export_dir):
        for f in finished(folder, name):
            remove(f)
            gone.append(str(f))
    _write(root, [{**r, "old": True} for r in _read(root) if not Path(r["folder"]).is_dir()])
    return gone


def tidy(root: Path, name: str, remove: Callable[[Path], None] = Path.unlink) -> list[str]:
    """Removes old copies whose disk is there again."""
    rows, gone = _read(root), []
    for r in [r for r in rows if r.get("old") and Path(r["folder"]).is_dir()]:
        for f in finished(Path(r["folder"]), name):
            remove(f)
            gone.append(str(f))
        rows.remove(r)
    if len(rows) != len(_read(root)):
        _write(root, rows)
    return gone


def open_pdf(path: Path, run: Callable | None = None) -> None:
    """Opens a finished PDF in the PDF program of this computer. The viewer inside a browser unpacks several whole pages at once
    (600 dpi black and white: over 100 MB each) and can stand still over it."""
    import os
    import subprocess
    import sys
    path = Path(path)
    if path.suffix.lower() != ".pdf" or not path.is_file():
        raise OSError("the file is not there")
    if sys.platform == "win32" and run is None:
        os.startfile(str(path))
        return
    if sys.platform != "darwin" and run is None and not shutil.which("xdg-open"):
        raise OSError("no PDF program was found")
    (run or (lambda cmd: subprocess.run(cmd, check=True, timeout=20, capture_output=True)))(["open" if sys.platform == "darwin" else "xdg-open", str(path)])


def show(path: Path, run: Callable | None = None) -> None:
    """Shows a file or folder of this computer in its file manager (Finder, Explorer, or what Linux has set)."""
    import subprocess
    import sys
    path, run = Path(path), run or (lambda cmd: subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL))
    if not path.exists():
        raise OSError("the folder is not there")
    if sys.platform == "darwin":
        run(["open", "-R", str(path)] if path.is_file() else ["open", str(path)])
    elif sys.platform == "win32":
        run(["explorer", f"/select,{path}"] if path.is_file() else ["explorer", str(path)])
    else:
        if not shutil.which("xdg-open"):
            raise OSError("no file manager was found")
        run(["xdg-open", str(path if path.is_dir() else path.parent)])
