"""Pictures the automatic mode did not take, kept in full so that a wrong refusal costs nothing: <project>/cache/refused/.
Taking one over makes it a capture like one taken by hand, at the place in the book where it was refused."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

KEEP = 40                                    # the newest ones; older are dropped
NAME = re.compile(r"^[0-9]{8}-[0-9]{6}-[0-9]{3}\.jpg$")


def folder(root: Path) -> Path:
    return Path(root) / "cache" / "refused"


def keep(root: Path, jpeg: bytes, reason: str, after_capture: int | None):
    d = folder(root)
    d.mkdir(parents=True, exist_ok=True)
    stem = time.strftime("%Y%m%d-%H%M%S") + f"-{int(time.time() * 1000) % 1000:03d}"
    (d / f"{stem}.jpg").write_bytes(jpeg)
    (d / f"{stem}.json").write_text(json.dumps({"reason": reason, "after": after_capture}), encoding="utf-8")
    for old in sorted(d.glob("*.jpg"))[:-KEEP]:
        old.unlink(missing_ok=True)
        old.with_suffix(".json").unlink(missing_ok=True)


def listed(root: Path) -> list[dict]:
    out = []
    for f in sorted(folder(root).glob("*.jpg"), reverse=True):
        side = f.with_suffix(".json")
        info = json.loads(side.read_text(encoding="utf-8")) if side.is_file() else {}
        out.append({"file": f.name, "reason": info.get("reason", ""), "after": info.get("after")})
    return out


def path(root: Path, name: str) -> Path:
    f = folder(root) / name
    if not NAME.match(name) or not f.is_file():
        raise KeyError("Picture not found")
    return f


def drop(root: Path, name: str):
    f = path(root, name)
    f.unlink()
    f.with_suffix(".json").unlink(missing_ok=True)


def take(project, name: str) -> int:
    """Makes the picture a capture behind the one it was refused after (at the end if that one is gone); returns its id."""
    f = path(project.root, name)
    after = next((e["after"] for e in listed(project.root) if e["file"] == name), None)
    pages = project.pages()
    position = next((i for i in range(len(pages), 0, -1) if pages[i - 1].capture_id == after), None)
    cid = project.add_capture(f.read_bytes(), None, "manual", project.settings()["layout"], {"trigger": "manual", "rescued": True}, after_position=position)[0]
    drop(project.root, name)
    return cid
