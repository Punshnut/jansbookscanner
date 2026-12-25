"""Who made this copy of the program. A package that someone compiled from the public build scripts carries a small file `_build.json` written by the
build ("channel": "self-built"); the maintainer's own builds say "official". A copy started from the source folder has no such file: it is not a
package, and nothing is said about it."""
from __future__ import annotations

import json
from pathlib import Path

FILE = Path(__file__).resolve().parents[1] / "_build.json"
CHANNELS = ("self-built", "official")


def info() -> dict:
    """{channel, built, platform} of a package, or {} for a copy run from the source folder."""
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {"channel": d.get("channel"), "built": str(d.get("built") or "")[:10], "platform": str(d.get("platform") or "")[:12]} if d.get("channel") in CHANNELS else {}
