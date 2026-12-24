"""Entry point PyInstaller freezes: imports the launcher as part of the package (frozen as a plain script its relative imports fail)."""
import sys

from bookscan.app.launcher import main

if __name__ == "__main__":
    sys.exit(main())
