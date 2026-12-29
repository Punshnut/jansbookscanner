"""Everything that differs between macOS, Linux and Windows lives here."""
from __future__ import annotations

import multiprocessing
import signal
import threading
import os
import re
import shutil
import time
import subprocess
import sys
from pathlib import Path

import cv2
from .log import swallowed

MAC = sys.platform == "darwin"
WINDOWS = os.name == "nt"


def bundle_dir() -> Path | None:
    """Folder of the packaged program (Windows .exe, AppImage ...) - None when running from the source tree."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", None) or Path(sys.executable).parent)
    return None


_WINDOWS_PLACES = {"tesseract": [r"C:\Program Files\Tesseract-OCR\tesseract.exe", r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"],
                   "ffmpeg": []}


def tool(name: str) -> str:
    """Path of an external program. Order: environment variable JBS_<NAME>, the program shipped inside the package (tools/<name>),
    the PATH, the usual install place on Windows (winget puts Tesseract there without adding it to the PATH).
    Falls back to the bare name, so a missing program fails with the usual message."""
    env = os.environ.get(f"JBS_{name.upper()}")
    if env and Path(env).exists():
        return env
    exe = name + (".exe" if WINDOWS else "")
    b = bundle_dir()
    if b:
        for cand in (b / "tools" / exe, b / "tools" / name / exe, b / exe):
            if cand.is_file():
                data = cand.parent / "tessdata"
                if name == "tesseract" and data.exists():
                    os.environ.setdefault("TESSDATA_PREFIX", str(data))
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    if WINDOWS:
        for cand in _WINDOWS_PLACES.get(name, []):
            if Path(cand).exists():
                return cand
    return name


def have(name: str) -> bool:
    return bool(shutil.which(tool(name))) or Path(tool(name)).exists()


def camera_backend() -> int:
    return cv2.CAP_AVFOUNDATION if MAC else cv2.CAP_DSHOW if WINDOWS else cv2.CAP_V4L2


_CAMERAS: list = [0.0, []]


def list_cameras() -> list[str]:
    """The cameras, asked at most every few seconds: on macOS and Windows the question starts ffmpeg, which takes half a
    second, and opening the camera asks it more than once."""
    if time.time() - _CAMERAS[0] > 8 or not _CAMERAS[1]:
        _CAMERAS[0], _CAMERAS[1] = time.time(), _list_cameras()
    return list(_CAMERAS[1])


def _list_cameras() -> list[str]:
    """Camera names in index order; empty if this system gives no way to list them (cameras are then probed)."""
    if not MAC and not WINDOWS:
        names = sorted(Path("/sys/class/video4linux").glob("video*"), key=lambda p: int(p.name[5:]))
        return [(p / "name").read_text().strip() for p in names if (p / "name").exists()]
    if not shutil.which("ffmpeg"):
        return []
    fmt = "avfoundation" if MAC else "dshow"
    try:
        out = subprocess.run(["ffmpeg", "-hide_banner", "-f", fmt, "-list_devices", "true", "-i", "" if MAC else "dummy"],
                             capture_output=True, text=True, timeout=15, errors="replace").stderr
    except (OSError, subprocess.SubprocessError):
        return []
    if WINDOWS:
        return re.findall(r'"([^"]+)"\s+\(video\)', out)
    devs, video = [], False
    for line in out.splitlines():
        if "video devices" in line:
            video = True
            continue
        if "audio devices" in line:
            break
        m = re.search(r"\]\s\[(\d+)\]\s(.+?)(\s+\[uid:.*)?$", line)
        if video and m:
            devs.append(m.group(2).strip())
    return devs


def pid_alive(pid: int) -> bool:
    """Check whether a process still exists, without signalling it (Windows needs the Win32 API for that)."""
    if WINDOWS:                                     # os.kill(pid, 0) would send a console event on Windows
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)       # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return code.value == 259                    # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def beep(name: str = "Tink"):
    if MAC:
        _quiet(["afplay", f"/System/Library/Sounds/{name}.aiff"])
    elif WINDOWS:
        import winsound
        winsound.MessageBeep()
    else:
        print("\a", end="", flush=True)


def speak(text: str):
    if MAC:
        _quiet(["say", text])
    elif not WINDOWS and shutil.which("spd-say"):
        _quiet(["spd-say", text])                   # the web UI speaks through the browser on every system


def _quiet(cmd: list[str]):
    try:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


FONTS = ["/System/Library/Fonts/SFNSRounded.ttf", "/System/Library/Fonts/Helvetica.ttc",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/TTF/DejaVuSans.ttf",
         "C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf"]


def memory_gb() -> float:
    try:
        if WINDOWS:
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(f"v{i}", ctypes.c_ulonglong) for i in range(7)]
            st = Status()
            st.length = ctypes.sizeof(st)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
            return st.v0 / 2**30
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
    except (OSError, ValueError, AttributeError):
        return 8.0


def available_gb() -> float | None:
    """Memory that can be used right now without pushing other programs out (free plus easily reclaimed); None if unknown."""
    try:
        if WINDOWS:
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(f"v{i}", ctypes.c_ulonglong) for i in range(7)]
            st = Status()
            st.length = ctypes.sizeof(st)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
            return st.v1 / 2**30
        if MAC:
            out = subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=5).stdout
            page = int(re.search(r"page size of (\d+)", out).group(1))
            pages = sum(int(re.search(rf"{k}:\s+(\d+)", out).group(1)) for k in ("Pages free", "Pages inactive", "Pages speculative", "Pages purgeable"))
            return pages * page / 2**30
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) / 2**20
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        return None
    return None


def install_hint(tool: str) -> str:
    """How to get a missing external program on this system."""
    if MAC:
        return f"brew install {'tesseract tesseract-lang' if tool == 'tesseract' else tool}"
    if WINDOWS:
        return {"tesseract": "winget install UB-Mannheim.TesseractOCR (tick German and English)",
                "ffmpeg": "winget install Gyan.FFmpeg"}.get(tool, f"winget search {tool}")
    return {"tesseract": "sudo apt install tesseract-ocr tesseract-ocr-deu tesseract-ocr-eng"}.get(tool, f"sudo apt install {tool}")


class KeepAwake:
    """Stops the computer from sleeping while a scan or an export runs (a sleeping laptop stops the camera and the job).
    Use as a context manager or call stop(); a failing helper never disturbs the work."""

    def __init__(self, why: str = "jansbookscanner is working"):
        self.proc = None
        self.win = False
        try:
            if MAC and shutil.which("caffeinate"):
                self.proc = subprocess.Popen(["caffeinate", "-dimsu", "-w", str(os.getpid())])
            elif WINDOWS:
                import ctypes
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 | 0x00000002)   # continuous | system | display
                self.win = True
            elif shutil.which("systemd-inhibit"):
                self.proc = subprocess.Popen(["systemd-inhibit", "--what=idle:sleep", f"--why={why}", "--who=jansbookscanner",
                                              "sh", "-c", f"while kill -0 {os.getpid()} 2>/dev/null; do sleep 30; done"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:  # noqa: BLE001
            self.proc = None

    def stop(self):
        try:
            if self.proc:
                self.proc.terminate()
            if self.win:
                import ctypes
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
        except Exception:  # noqa: BLE001
            swallowed("system.stop")
        self.proc, self.win = None, False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.stop()


def worker_init(nice: int = 0) -> None:
    """Initializer of every worker process: the worker ends as soon as its parent is gone, however that happened.

    Without this a killed or crashed program leaves its idle workers behind for good. `nice` lowers the priority.
    """
    for name in ("SIGTERM", "SIGHUP"):                  # a forked worker inherits the parent's handlers: back to default
        if hasattr(signal, name) and signal.getsignal(getattr(signal, name)) not in (signal.SIG_IGN, signal.SIG_DFL):
            signal.signal(getattr(signal, name), signal.SIG_DFL)
    if multiprocessing.parent_process() is not None:    # Ctrl+C in the terminal reaches the workers too: the parent decides
        signal.signal(signal.SIGINT, signal.SIG_IGN)
    parent = multiprocessing.parent_process()
    if parent is not None:
        def watch():
            parent.join()                               # returns when the parent process has ended
            os._exit(0)

        threading.Thread(target=watch, name="parent-watch", daemon=True).start()
    if nice and hasattr(os, "nice"):
        os.nice(nice)
    from . import flight
    flight.worker()                                     # FLIGHT


def exit_cleanly_on_signals() -> None:
    """Treat "terminate" and a closed terminal like Ctrl+C, so that the clean-up code runs (main thread only)."""
    if threading.current_thread() is not threading.main_thread():
        return

    def stop(signum, frame):
        signal.signal(signum, signal.SIG_DFL)           # a second signal ends the program at once
        raise KeyboardInterrupt

    for name in ("SIGTERM", "SIGHUP"):
        number = getattr(signal, name, None)
        if number is not None and signal.getsignal(number) != signal.SIG_IGN:       # respect nohup
            signal.signal(number, stop)


def orphaned_workers() -> list[int]:
    """Worker processes of this installation whose parent no longer exists (left over by older versions or a crash)."""
    if WINDOWS:
        return []
    try:
        listing = subprocess.run(["ps", "-Ao", "pid=,ppid=,command="], capture_output=True, text=True, timeout=15).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    found = []
    for line in listing.splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and parts[1] == "1" and parts[2].startswith(sys.executable + " -c from multiprocessing."):
            found.append(int(parts[0]))
    return found


def end_orphaned_workers() -> int:
    """Ends the workers found by orphaned_workers(); returns how many."""
    ended = 0
    for pid in orphaned_workers():
        try:
            os.kill(pid, signal.SIGKILL)
            ended += 1
        except OSError:
            swallowed("system.end_orphaned_workers")
    return ended


HELPERS = ("tesseract", "caffeinate", "ffmpeg", "systemd-inhibit")      # programs jbs starts for itself; a viewer it opened or a hook of the user is not touched


def left_running(scans="") -> list[int]:
    """Processes jbs started for its own work that are still there: workers and helpers below this process, and helpers that
    lost their worker while they read a picture of the folder `scans`."""
    if WINDOWS:
        return []
    try:
        listing = subprocess.run(["ps", "-Awwo", "pid=,ppid=,command="], capture_output=True, text=True, timeout=15).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    rows = [(int(p[0]), int(p[1]), p[2]) for p in (line.split(None, 2) for line in listing.splitlines()) if len(p) == 3]
    below, grew = {os.getpid()}, True
    while grew:
        more = {pid for pid, parent, _ in rows if parent in below} - below
        below |= more
        grew = bool(more)
    found = []
    for pid, parent, command in rows:
        helper = any(os.path.basename(word) in HELPERS for word in command.split()[:4])      # also behind "nice -n 5"
        worker = command.startswith(sys.executable + " ") and "multiprocessing" in command and "resource_tracker" not in command     # the tracker of Python ends with jbs
        if pid != os.getpid() and ((pid in below and (helper or worker)) or (parent == 1 and helper and scans and f"{scans}/" in command)):
            found.append(pid)
    return found


def end_left_running(scans="", patience: float = 2.0) -> int:
    """The last look before jbs is gone: what does not end by itself within `patience` seconds is ended. Returns how many."""
    end = time.time() + patience
    left = left_running(scans)
    while left and time.time() < end:
        time.sleep(0.2)
        left = left_running(scans)
    for pid in left:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass                                        # ended in the meantime
    return len(left)


_POWER: list = [0.0, False]


def on_battery() -> bool:
    """A laptop away from the mains (asked at most once a minute). False where it cannot be told."""
    if time.time() - _POWER[0] < 60:
        return _POWER[1]
    found = False
    try:
        if sys.platform == "darwin":
            found = "Battery Power" in subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True, timeout=3).stdout
        elif sys.platform == "linux":
            supplies = list(Path("/sys/class/power_supply").glob("*"))
            mains = [s / "online" for s in supplies if (s / "type").is_file() and (s / "type").read_text().strip() == "Mains"]
            found = bool(mains) and all(m.read_text().strip() == "0" for m in mains)
    except (OSError, subprocess.SubprocessError):
        found = False
    _POWER[0], _POWER[1] = time.time(), found
    return found


def free_gb(path) -> float:
    """Free disk space at path (or the nearest existing parent), in GB."""
    p = Path(path)
    while not p.exists() and p != p.parent:
        p = p.parent
    return shutil.disk_usage(p).free / 1e9


def keeps_awake(fn):
    """Decorator: the computer stays awake while fn runs."""
    import functools

    @functools.wraps(fn)
    def inner(*a, **k):
        with KeepAwake():
            return fn(*a, **k)
    return inner
