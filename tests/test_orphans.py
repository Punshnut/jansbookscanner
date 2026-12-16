"""No worker outlives its parent: a program killed outright leaves no processes behind."""
import os
import signal
import subprocess
import sys
import textwrap
import time

PARENT = textwrap.dedent("""
    import os, sys, time
    from concurrent.futures import ProcessPoolExecutor
    from bookscan.core.system import worker_init

    if __name__ == "__main__":
        pool = ProcessPoolExecutor(2, initializer=worker_init)
        print(*{f.result() for f in [pool.submit(os.getpid) for _ in range(8)]}, flush=True)
        time.sleep(60)
""")


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def main() -> int:
    if sys.platform == "win32":
        print("SKIP  uses POSIX signals")
        return 0
    import tempfile
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    script = Path(tempfile.mkdtemp()) / "parent.py"
    script.write_text(PARENT)
    parent = subprocess.Popen([sys.executable, str(script)], stdout=subprocess.PIPE, text=True, env={**os.environ, "PYTHONPATH": str(root)})
    workers = [int(x) for x in parent.stdout.readline().split()]
    ok = bool(workers) and all(alive(w) for w in workers)
    parent.send_signal(signal.SIGKILL)                  # the hardest case: no clean-up code runs at all
    parent.wait()
    end = time.time() + 10
    while time.time() < end and any(alive(w) for w in workers):
        time.sleep(0.2)
    gone = not any(alive(w) for w in workers)
    for w in workers:
        if alive(w):
            os.kill(w, signal.SIGKILL)
    script.unlink()
    print("OK  " if ok and gone else "FAIL", "workers end when their parent is killed", "" if ok and gone else (workers, ok, gone))
    print("Result:", "all ok" if ok and gone else "failed")
    return 0 if ok and gone else 1


if __name__ == "__main__":
    raise SystemExit(main())
