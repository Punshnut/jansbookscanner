"""Terminal look: colour only on a terminal, never with NO_COLOR; the closing bar and the progress columns work."""
import io
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.app import shutdown  # noqa: E402
from bookscan.core import term  # noqa: E402


class Tty(io.StringIO):
    def isatty(self):
        return True


def main() -> int:
    os.environ.pop("NO_COLOR", None)
    os.environ["TERM"] = "xterm"
    plain, tty = io.StringIO(), Tty()
    checks = [("no colour when piped", term.paint("x", "1", plain) == "x"), ("colour on a terminal", term.paint("x", "1", tty) == "\033[1mx\033[0m")]
    os.environ["NO_COLOR"] = "1"
    checks.append(("NO_COLOR wins", term.paint("x", "1", tty) == "x"))
    out, old = io.StringIO(), sys.stdout
    sys.stdout = out
    try:
        shutdown.bar(5, 10, "stopping")
        shutdown.bar(10, 10, "done")
    finally:
        sys.stdout = old
    text = out.getvalue()
    checks += [("closing bar fills and has no escape codes when piped", "\033" not in text and "50 %" in text and "100 %" in text),
               ("progress columns", len(term.columns()) == 7)]
    bad = 0
    for name, ok in checks:
        print("OK  " if ok else "FAIL", name)
        bad += not ok
    print("Result:", "all ok" if not bad else f"{bad} failures")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
