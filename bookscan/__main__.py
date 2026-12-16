"""Entry point of `python -m bookscan`."""
import sys

if __name__ == "__main__":          # worker processes (spawn on Windows and macOS) import this file again and must not start the program
    from .app.cli import main
    sys.exit(main())
