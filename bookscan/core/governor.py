"""How much of the computer the work may take right now.

While the camera runs, the live picture, the browser and the fans come first: an export or the work in the background
then uses fewer workers and gives way, and it takes the cores back as soon as the scan stops. The number is asked again
before every new task, so a long export follows the scan without being restarted.
"""
import os
import shutil
import threading

_watch = [None]                    # () -> bool, set by the server: is a scan running
_lock = threading.Lock()


def watch_scan(fn) -> None:
    """Tell the governor how to find out whether a scan is running."""
    with _lock:
        _watch[0] = fn


_last_scan = [0.0]                 # when a scan was last seen running


def scanning() -> bool:
    fn = _watch[0]
    try:
        on = bool(fn()) if fn else False
    except Exception:  # noqa: BLE001
        on = False
    if on:
        import time
        _last_scan[0] = time.time()
    return on


def rest_from_now() -> None:
    """The quiet time counts from here (the program has just started: most likely somebody is about to scan)."""
    import time
    _last_scan[0] = max(_last_scan[0], time.time())


def quiet_for() -> float:
    """Seconds since a scan was last seen running (a large number if none was)."""
    import time
    if scanning():
        return 0.0
    return time.time() - _last_scan[0] if _last_scan[0] else 1e9


def beside_scan() -> int:
    """How many tasks may run next to a scan, whatever they belong to: a sixth of the cores (each task keeps about two busy)."""
    return max(1, (os.cpu_count() or 4) // 6)


BUSY = 0.5                         # other programs using more than this share of the cores count as "the computer is crowded"
_OTHERS = [0.0, 0.0]               # [when it was measured, cores worth of CPU used by programs that are not ours]


def others_busy() -> float:
    """How many cores worth of CPU programs other than jbs and its workers use right now (asked at most every 15 s; 0 where it cannot be told). The load average
    of the whole computer is no measure: an export with all its workers makes it high by itself."""
    import subprocess
    import time
    if time.time() - _OTHERS[0] < 15:
        return _OTHERS[1]
    _OTHERS[0] = time.time()
    if os.name != "posix":
        return _OTHERS[1]
    try:
        out = subprocess.run(["ps", "-Ao", "pid=,ppid=,pcpu="], capture_output=True, text=True, timeout=4).stdout
    except (OSError, subprocess.SubprocessError):
        return _OTHERS[1]
    rows, kids = {}, {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 3:
            try:
                pid, ppid, cpu = int(parts[0]), int(parts[1]), float(parts[2].replace(",", "."))
            except ValueError:
                continue
            rows[pid] = cpu
            kids.setdefault(ppid, []).append(pid)
    ours, todo = set(), [os.getpid()]
    while todo:
        p = todo.pop()
        if p not in ours:
            ours.add(p)
            todo.extend(kids.get(p, ()))
    _OTHERS[1] = sum(c for p, c in rows.items() if p not in ours) / 100.0
    return _OTHERS[1]


def crowded(cores: int | None = None) -> bool:
    """True while programs other than jbs take much of the computer (more than half of the cores): then jbs works with fewer workers and leaves them room."""
    return others_busy() > BUSY * (cores or os.cpu_count() or 4)


def allowed(nmax: int) -> int:
    """How many tasks may run at the same moment, at most `nmax`; at least one. Fewer while a scan runs and while other programs
    use more than half of the cores (half the workers, so a video call or a compile does not stutter)."""
    n = max(1, int(nmax))
    if scanning():
        n = min(n, beside_scan())
    if crowded():
        n = max(1, n // 2)
    return n


def lowered(cmd: list) -> list:
    """A command line for a helper program (Tesseract) that gives way to everything else: the work is long, nobody waits for one call."""
    if os.name == "posix" and shutil.which("nice"):
        return ["nice", "-n", "5" if not scanning() else "10"] + [str(c) for c in cmd]
    return cmd


def niceness() -> int:
    """Priority offset for a worker that is started now (higher = gives way sooner)."""
    return 10 if scanning() else 0
