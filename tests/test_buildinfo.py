"""Self-built packages are marked, the maintainer's builds and plain source copies are not."""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packaging"))
import pkgcommon as PC  # noqa: E402

from bookscan.core import buildinfo as B  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("OK   " if cond else "FAIL ") + name, "" if cond else info)


with tempfile.TemporaryDirectory() as d:
    f = Path(d) / "_build.json"
    B.FILE = f
    check("a source copy has no mark", B.info() == {})
    f.write_text(json.dumps({"channel": "self-built", "built": "2026-12-26T10:00", "platform": "darwin"}))
    check("a self-built package says so", B.info() == {"channel": "self-built", "built": "2026-12-26", "platform": "darwin"}, B.info())
    f.write_text(json.dumps({"channel": "official"}))
    check("an official one is known too", B.info()["channel"] == "official")
    f.write_text(json.dumps({"channel": "<b>x</b>"}))
    check("anything else is no channel", B.info() == {})
    f.write_text("not json")
    check("a broken file is no mark", B.info() == {})
    PC.BUILD_INFO = f
    info = PC.write_build_info()
    check("the build writes its channel", json.loads(f.read_text())["channel"] == info["channel"] == PC.channel())
check("a checkout without maintainer/ builds self-built", (PC.channel() == "official") == (PC.ROOT / "maintainer").is_dir())
print("Result:", "all ok" if ok else "FAILURES")
sys.exit(0 if ok else 1)
