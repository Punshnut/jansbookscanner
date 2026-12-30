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


def twice(**over):
    """`B` is the module b above and the module c inside another function."""
    return write(**{**over, "a.py": FILES["a.py"].replace("return cc(x)", "from . import c as B\n    return B.cc(x)").replace("return B.g(x) + LIMIT", "return B.g(x) + B.cc(x)")})


base = write()
checks = [
    ("the same code gives the same version", write() == base),
    ("another function of the same file does not count", write(**{"a.py": FILES["a.py"].replace("return 1", "return 2")}) == base),
    ("a function of another module that is not used does not count", write(**{"b.py": FILES["b.py"].replace("return 0", "return 5")}) == base),
    ("a module that is not used does not count", write(**{"c.py": FILES["c.py"].replace("return x", "return x + 1")}) == base),
    ("a function that is used does count", write(**{"a.py": FILES["a.py"].replace("LIMIT = 3", "LIMIT = 4")}) != base),
    ("a function of another module that is used does count", write(**{"b.py": FILES["b.py"].replace("x * 2", "x * 3")}) != base),
    ("a name with two meanings in one file: both count", all(twice(**{x: FILES[x].replace(*y)}) != twice() for x, y in (("b.py", ("x * 2", "x * 3")), ("c.py", ("return x", "return x + 1"))))),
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
for name, ok in (("straightening: the version is the one in use", U.SAME_STRAIGHT.get(geo, geo) == U.GEOMETRY_VERSION), ("straightening and rendering are two versions", U.GEOMETRY_VERSION != U.RENDER_VERSION)):
    print("OK  " if ok else "FAIL", name)
    bad += not ok
# in a copy of the program: what fills in fingers and objects belongs to the straightening, the later reading of the text does not
import shutil  # noqa: E402
copy = Path(tempfile.mkdtemp()) / "bookscan"
shutil.copytree(real.parent, copy, ignore=shutil.ignore_patterns("web", "__pycache__", "assets"))
CV._PKG = copy.resolve()


def edited(file, name):
    f = copy / file
    src = f.read_text()
    head = next(ln for ln in src.splitlines() if ln.startswith(f"def {name}("))
    i = src.index("\n", src.index(":\n", src.index(head)))
    f.write_text(src[:i + 1] + "    changed = 1\n" + src[i + 1:])
    CV._cache.clear(); CV._imp_cache.clear()
    v = CV.version(copy / "imaging" / "pipeline.py", ["process_capture"], skip=("layout", "render", "composite", "governor", "config", "term", "progress", "log", "system", "utils"))
    f.write_text(src)
    return v != geo


for name, ok in (("filling in objects belongs to the straightening", edited("imaging/objects.py", "fill_objects")), ("reading the fold again does not", not edited("text/ocr.py", "reread_fold"))):
    print("OK  " if ok else "FAIL", name)
    bad += not ok
print("Result:", "all ok" if not bad else f"{bad} failures")
sys.exit(1 if bad else 0)
