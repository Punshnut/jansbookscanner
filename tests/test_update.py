"""Version check: comparison of v2026.x.x style versions, switch-off, status (no network)."""
import os

from bookscan import __version__
from bookscan.core import update as U

bad = 0


def check(n, ok):
    global bad
    print(("OK  " if ok else "FAIL"), n)
    bad += not ok


check("parse v-prefix and plain", U.parse("v2026.1.0") == (2026, 1, 0) and U.parse("2026.12") == (2026, 12, 0))
check("garbage is no version", U.parse("latest") is None and U.parse("") is None)
check("newer patch / counter / year", U.is_newer("v2026.1.1", "2026.1.0") and U.is_newer("v2026.2.0", "2026.1.9") and U.is_newer("v2027.1.0", "2026.12.0"))
check("same or older is not newer", not U.is_newer("v2026.1.0", "2026.1.0") and not U.is_newer("v2025.9.0", "2026.1.0"))
check("numbers, not text (10 > 9)", U.is_newer("v2026.10.0", "2026.9.0"))
check("package and pyproject agree", f'version = "{__version__}"' in open("pyproject.toml").read())
os.environ["JBS_NO_UPDATE_CHECK"] = "1"
check("switched off by environment", U.disabled() and U.status()["enabled"] is False)
U.refresh(force=True)
check("switched off: no request is made", not U._state["busy"] and U._state["latest"] is None)
del os.environ["JBS_NO_UPDATE_CHECK"]
U._state["latest"] = "v2999.1.0"
st = U.status()
check("status says newer and gives the releases link", st["newer"] and st["url"].endswith("/releases/latest"))
print("Result:", "all ok" if not bad else f"{bad} failed")
raise SystemExit(1 if bad else 0)
