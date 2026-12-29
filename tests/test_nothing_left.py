"""After closing nothing of jbs keeps running: workers and helpers are ended, programs of the user are not.  Run: python -m tests.test_nothing_left"""
import multiprocessing
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from bookscan.core import system

fails = 0


def check(name, ok):
    global fails
    fails += not ok
    print(("ok  " if ok else "FAIL"), name)


def main():
    with tempfile.TemporaryDirectory() as tmp:
        fake = Path(tmp) / "tesseract"                  # a helper that hangs
        fake.symlink_to(shutil.which("sleep"))
        helper = subprocess.Popen(["nice", "-n", "5", str(fake), "60"])
        viewer = subprocess.Popen(["sleep", "60"])      # something of the user, for example a hook
        worker = multiprocessing.get_context("spawn").Process(target=time.sleep, args=(60,))
        worker.start()
        end = time.time() + 10                          # a new process needs a moment until it carries its own name
        while time.time() < end and not {helper.pid, worker.pid} <= set(system.left_running()):
            time.sleep(0.2)
        found = system.left_running()
        check("a hanging helper and a worker are found", helper.pid in found and worker.pid in found)
        check("a program of the user is not", viewer.pid not in found)
        check("they are ended", system.end_left_running(patience=0.3) >= 2 and helper.wait(5) != 0)
        worker.join(5)
        check("the worker is gone, the program of the user runs", not worker.is_alive() and viewer.poll() is None)
        viewer.kill()
        check("nothing is left", not system.left_running())
    print("Result:", "all ok" if not fails else f"{fails} failed")
    sys.exit(bool(fails))


if __name__ == "__main__":
    main()
