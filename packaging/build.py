#!/usr/bin/env python3
"""Build jansbookscanner as a program of your own for this computer (macOS, Windows or Linux): one command, nothing to sign, no accounts.

    python3 -m pip install -e . pyinstaller        # once, in a virtual environment
    python3 packaging/build.py                      # the package for this system into dist/
    python3 packaging/build.py 2027.1.0 out         # with a version name and another folder

What each system needs besides Python is in packaging/BUILDING.md (Tesseract, and an installer tool for Windows or an AppImage tool for Linux).
The package you make is marked **self-built**: a badge in the top right of the web page says so, so that it cannot be taken for an official release.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = {"darwin": "macos/make_app.py", "win32": "windows/build.py", "linux": "linux/build.py"}


def version() -> str:
    return re.search(r'__version__ = "([^"]+)"', (ROOT / "bookscan" / "__init__.py").read_text()).group(1)


def main() -> int:
    script = SCRIPT.get(sys.platform)
    if not script:
        sys.exit(f"No build for this system ({sys.platform}); macOS, Windows and Linux are supported.")
    ver = sys.argv[1] if len(sys.argv) > 1 else version()
    out = sys.argv[2] if len(sys.argv) > 2 else str(ROOT / "dist")
    return subprocess.call([sys.executable, str(ROOT / "packaging" / script), ver, out, *(["--full-offline"] if "--full-offline" in sys.argv else [])])


if __name__ == "__main__":
    sys.exit(main())
