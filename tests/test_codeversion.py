"""The version of the code a result depends on: only a change to code that the result can use changes it."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.core import codeversion as CV  # noqa: E402
from bookscan.core import utils as U  # noqa: E402

root = Path(tempfile.mkdtemp()) / "pkg"
root.mkdir()
CV._PKG = root.resolve()
FILES = {
    "a.py": "from . import b as B\nfrom .c import cc\nLIMIT = 3\n\ndef f(x):\n    return B.g(x) + LIMIT\n\ndef h(x):\n    return cc(x)\n\ndef unused():\n    return 1\n",
    "b.py": "def g(x):\n    return helper(x)\n\ndef helper(x):\n    return x * 2\n\ndef k(x):\n    return 0\n",
    "c.py": "def cc(x):\n    return x\n",
}


def write(**over):
    for name, src in {**FILES, **over}.items():
        (root / name).write_text(src)
    CV._cache.clear()
    CV._imp_cache.clear()
    return CV.version(root / "a.py", ["f"])


base = write()
checks = [
    ("the same code gives the same version", write() == base),
    ("another function of the same file does not count", write(**{"a.py": FILES["a.py"].replace("return 1", "return 2")}) == base),
    ("a function of another module that is not used does not count", write(**{"b.py": FILES["b.py"].replace("return 0", "return 5")}) == base),
    ("a module that is not used does not count", write(**{"c.py": FILES["c.py"].replace("return x", "return x + 1")}) == base),
    ("a function that is used does count", write(**{"a.py": FILES["a.py"].replace("LIMIT = 3", "LIMIT = 4")}) != base),
    ("a function of another module that is used does count", write(**{"b.py": FILES["b.py"].replace("x * 2", "x * 3")}) != base),
    ("what that function uses in turn does count", write(**{"b.py": FILES["b.py"].replace("return helper(x)", "return helper(x) + 1")}) != base),
]
bad = 0
for name, ok in checks:
    print("OK  " if ok else "FAIL", name)
    bad += not ok
# the real thing: straightening does not depend on the render, the render does not depend on the straightening
real = Path(__file__).resolve().parent.parent / "bookscan" / "imaging"
CV._PKG = real.parent.resolve()
CV._cache.clear(); CV._imp_cache.clear()
geo = CV.version(real / "pipeline.py", ["process_capture"], skip=("layout", "render", "composite", "governor", "config", "term", "progress", "log", "system", "utils"))
for name, ok in (("straightening: the version is the one in use", geo == U.GEOMETRY_VERSION), ("straightening and rendering are two versions", U.GEOMETRY_VERSION != U.RENDER_VERSION)):
    print("OK  " if ok else "FAIL", name)
    bad += not ok
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
