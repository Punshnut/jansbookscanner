"""Things the packages rely on: finding the external programs (also inside a package), the free-port finder, the launcher import."""
import os
import socket
import sys
import tempfile
from pathlib import Path

from bookscan.core import system as S

bad = 0


def check(n, ok):
    global bad
    print(("OK  " if ok else "FAIL"), n)
    bad += not ok


check("a program on the PATH is found", Path(S.tool("python3")).name.startswith("python") or S.tool("python3") == "python3")
check("a missing program falls back to its name", S.tool("no-such-program-xyz") == "no-such-program-xyz" and not S.have("no-such-program-xyz"))
tmp = Path(tempfile.mkdtemp())
(tmp / "tools" / "tesseract" / "tessdata").mkdir(parents=True)
exe = tmp / "tools" / "tesseract" / ("tesseract.exe" if S.WINDOWS else "tesseract")
exe.write_text("x")
sys.frozen, sys._MEIPASS = True, str(tmp)
os.environ.pop("TESSDATA_PREFIX", None)
try:
    check("a program shipped inside the package wins", S.tool("tesseract") == str(exe))
    check("its tessdata folder is used", os.environ.get("TESSDATA_PREFIX") == str(exe.parent / "tessdata"))
    os.environ["JBS_TESSERACT"] = str(exe)
    check("an environment variable wins over all", S.tool("tesseract") == str(exe))
finally:
    del sys.frozen, sys._MEIPASS
    os.environ.pop("JBS_TESSERACT", None)
    os.environ.pop("TESSDATA_PREFIX", None)
check("not packaged: no bundle folder", S.bundle_dir() is None)
from bookscan.app import launcher
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    s.listen()
    busy = s.getsockname()[1]
    check("the port finder skips a busy port", launcher.free_port(busy) != busy)
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(1 if bad else 0)
