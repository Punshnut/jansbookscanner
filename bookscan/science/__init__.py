"""Scientific content of a book, read after the text recognition: tables, formulas and chemical formulas.

Each kind is a recogniser in this package that returns blocks (science/blocks.py). A new kind (say, music or circuit
diagrams) is one module with a `find` function and one line in analyse.RECOGNISERS. This is an internal registry on
purpose, not a plugin interface (yet)."""
