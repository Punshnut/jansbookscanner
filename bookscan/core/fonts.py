"""Where the fonts for the reflowed PDF are: the folder `bookscan/fonts/` (Libertinus, see its README), a `fonts/` folder inside the Scans folder
(your own, first), else nothing - the typesetting then uses the standard PDF fonts (Latin only, not embedded)."""
from __future__ import annotations

from pathlib import Path

from . import places

HERE = Path(__file__).resolve().parent.parent / "fonts"
FAMILIES = {"serif": "LibertinusSerif", "sans": "LibertinusSans"}
STYLES = {"": "Regular", "I": "Italic", "B": "Bold", "BI": "BoldItalic"}


def folders() -> list[Path]:
    """The places to look, the reader's own first."""
    own = [r / "fonts" for r in places.roots() if (r / "fonts").is_dir()] if hasattr(places, "roots") else []
    return own + ([HERE] if licence_ok() else [])                     # the bundled files only together with their licence


def find(family: str = "serif", style: str = "") -> Path | None:
    """The TTF file of a family and style ("", "I", "B", "BI"); a missing style falls back to the regular one, then to None."""
    base = FAMILIES.get(family, family)
    for want in (STYLES.get(style, "Regular"), "Regular"):
        for folder in folders():
            f = folder / f"{base}-{want}.ttf"
            if f.is_file():
                return f
    return None


def available(family: str = "serif") -> bool:
    return find(family) is not None


def licence_ok() -> bool:
    """The bundled fonts travel with their licence: no OFL.txt, no use of the bundled files."""
    return (HERE / "OFL.txt").is_file()
