"""What the program can use, what of it is there, and how to get the rest.

One list for `jbs components`, the web page and wiki/install.md. Python packages can be installed and updated from here
(into the program's own environment, only the ones named below); programs of the system are never installed by the
program itself - their command is shown for you to run, because they need your password or a package manager."""
from __future__ import annotations

import importlib.metadata
import shutil
import subprocess
import sys
import threading

from .system import MAC, WINDOWS, have, tool

PLATFORM = "mac" if MAC else "windows" if WINDOWS else "linux"

# id, what it is for, required?, how to see it, then either `pip` (installed by the program) or a command per system
LIST = [
    {"id": "tesseract", "for": "Text recognition", "need": True, "tool": "tesseract",
     "mac": "brew install tesseract tesseract-lang", "windows": "winget install UB-Mannheim.TesseractOCR",
     "linux": "sudo apt install tesseract-ocr tesseract-ocr-deu tesseract-ocr-eng"},
    {"id": "ffmpeg", "for": "Camera names, flip-through video, knock trigger", "need": False, "tool": "ffmpeg",
     "mac": "brew install ffmpeg", "windows": "winget install Gyan.FFmpeg", "linux": "sudo apt install ffmpeg"},
    {"id": "ghostscript", "for": "Archive copies (PDF/A)", "need": False, "tool": "gs",
     "mac": "brew install ghostscript", "windows": "winget install ArtifexSoftware.GhostScript", "linux": "sudo apt install ghostscript"},
    {"id": "formulas", "for": "Formulas as LaTeX", "need": False, "pip": "rapid_latex_ocr", "dist": "rapid_latex_ocr"},
    {"id": "heic", "for": "Import of iPhone photos (HEIC)", "need": False, "pip": "pillow-heif", "dist": "pillow_heif"},
    {"id": "pedal", "for": "Foot pedal in the terminal preview", "need": False, "pip": "pynput", "dist": "pynput"},
]
BY_ID = {c["id"]: c for c in LIST}
JOBS: dict[str, dict] = {}          # id -> {"state": "running" | "done" | "failed", "log": last lines}
_LOCK = threading.Lock()


def _version_of(c: dict) -> str:
    """The installed version, "" if it is not there."""
    if "pip" in c:
        try:
            return importlib.metadata.version(c["dist"])
        except importlib.metadata.PackageNotFoundError:
            return ""
    if not have(c["tool"]):
        return ""
    try:
        r = subprocess.run([tool(c["tool"]), "-version" if c["tool"] == "ffmpeg" else "--version"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return "?"
    first = (r.stdout + r.stderr).strip().splitlines()
    return next((w for w in (first[0].split() if first else []) if w[:1].isdigit()), "?")


def command(c: dict) -> str:
    """The command that installs or updates it, for this computer."""
    if "pip" in c:
        return " ".join(_pip_args(c))
    return c[PLATFORM]


def _held() -> list[str]:
    """The libraries jbs itself runs on, held at their installed versions: an optional component that needs other versions
    (rapid_latex_ocr wants numpy < 2) is then refused, instead of breaking the program (scipy and OpenCV stop working)."""
    from importlib import metadata
    out = []
    for dist in ("numpy", "scipy", "opencv-python"):
        try:
            out.append(f"{dist}=={metadata.version(dist)}")
        except metadata.PackageNotFoundError:
            pass
    return out


def _pip_args(c: dict) -> list[str]:
    uv = shutil.which("uv")
    if uv:
        return [uv, "pip", "install", "--upgrade", "--python", sys.executable, c["pip"], *_held()]
    return [sys.executable, "-m", "pip", "install", "--upgrade", c["pip"], *_held()]


def status() -> list[dict]:
    out = []
    for c in LIST:
        version = _version_of(c)
        out.append({"id": c["id"], "for": c["for"], "required": c["need"], "installed": bool(version), "version": version,
                    "command": command(c), "by_program": "pip" in c, "job": JOBS.get(c["id"])})
    return out


def _run(cid: str, args: list[str]):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=1800)
        state, log = "done" if r.returncode == 0 else "failed", (r.stdout + r.stderr)
    except (OSError, subprocess.SubprocessError) as e:
        state, log = "failed", str(e)
    importlib.invalidate_caches()
    JOBS[cid] = {"state": state, "log": log.strip()[-2000:]}


def install(cid: str, wait: bool = False) -> dict:
    """Install or update one Python package of the list, in the background unless `wait`."""
    c = BY_ID.get(cid)
    if c is None or "pip" not in c:
        raise ValueError("Only the Python packages of the list can be installed from here; run the shown command yourself")
    with _LOCK:
        if any(j["state"] == "running" for j in JOBS.values()):
            raise ValueError("Another installation is running")
        JOBS[cid] = {"state": "running", "log": ""}
    t = threading.Thread(target=_run, args=(cid, _pip_args(c)), daemon=True)
    t.start()
    if wait:
        t.join()
    return JOBS[cid]
