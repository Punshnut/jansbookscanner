"""Pictures the automatic mode did not take (suspected duplicates), all kept in full in <project>/duplicates/.
Every export looks at them again: one that shows a page the book does not have is taken over. One can also be taken over
by hand. A taken picture is a capture like one taken by hand, at the place in the book where it was refused."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import cv2

NAME = re.compile(r"^[0-9]{8}-[0-9]{6}-[0-9]{3}\.jpg$")


def folder(root: Path) -> Path:
    d, old = Path(root) / "duplicates", Path(root) / "cache" / "refused"
    if old.is_dir() and not d.exists():                  # earlier versions kept them in the cache, which may be cleared
        old.rename(d)
    return d


def keep(root: Path, jpeg: bytes, reason: str, after_capture: int | None):
    d = folder(root)
    d.mkdir(parents=True, exist_ok=True)
    stem = time.strftime("%Y%m%d-%H%M%S") + f"-{int(time.time() * 1000) % 1000:03d}"
    (d / f"{stem}.jpg").write_bytes(jpeg)
    (d / f"{stem}.json").write_text(json.dumps({"reason": reason, "after": after_capture}), encoding="utf-8")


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


def take(project, name: str, after: int | None = None) -> int:
    """Makes the picture a capture behind the one it was refused after (at the end if that one is gone); returns its id."""
    f = path(project.root, name)
    after = after or next((e["after"] for e in listed(project.root) if e["file"] == name), None)
    pages = project.pages()
    position = next((i for i in range(len(pages), 0, -1) if pages[i - 1].capture_id == after), None)
    cid = project.add_capture(f.read_bytes(), None, "manual", project.settings()["layout"], {"trigger": "manual", "rescued": True}, after_position=position)[0]
    drop(project.root, name)
    return cid


def _free_of_hands(project, file: Path, img, same: int) -> int | None:
    """Puts the kept picture in the place of capture `same` if only that one has a hand over its print."""
    from ..capture.presence import hand_blocks

    row = project.db.execute("SELECT file FROM captures WHERE id=?", (same,)).fetchone()
    old = cv2.imread(str(project.root / row["file"])) if row else None
    position = next((i for i, p in enumerate(project.pages(), 1) if p.capture_id == same), None)
    if old is None or position is None or hand_blocks(img)[0] or not hand_blocks(old)[0]:
        return None
    return project.add_capture(file.read_bytes(), None, "manual", project.settings()["layout"], {"trigger": "manual", "rescued": True},
                               replace_position=position)[0]


def reconcile(project) -> list[int]:
    """Takes over every kept picture that shows a page no capture of the book shows, or shows it without the hand that
    covers it there; returns the new capture ids. The others stay in the folder. A picture with too little print to be recognised (blank pages) is left there too."""
    from ..capture.identity import SURE, FingerprintStore, fingerprint

    waiting = sorted(listed(project.root), key=lambda e: e["file"])
    if not waiting:
        return []
    store = FingerprintStore(project.root)
    have = []
    for row in project.db.execute("SELECT id, file FROM captures WHERE status='ok'").fetchall():
        if store.get(row["id"]) is None:
            img = cv2.imread(str(project.root / row["file"]))
            if img is not None:
                store.put(row["id"], fingerprint(img))
        have.append(row["id"])
    taken, behind = [], {}
    seen_file = project.root / "cache" / "refused_seen.json"          # kept pictures that were looked at and are not taken over: not looked at again until the book or the picture changes
    try:
        seen = json.loads(seen_file.read_text())
    except (OSError, ValueError):
        seen = {}
    sig = f"{len(have)}:{sum(have)}"
    changed = False
    for e in waiting:
        f = path(project.root, e["file"])
        try:
            st = f.stat()
            stamp = [st.st_mtime_ns, st.st_size, sig]
        except OSError:
            continue
        if seen.get(e["file"]) == stamp:
            continue
        img = cv2.imread(str(f))
        fp = None if img is None else fingerprint(img)
        if fp is None:
            seen[e["file"]], changed = stamp, True
            continue
        same, share = store.find(fp, have)
        if same is not None:
            # already in the book. One thing makes the kept picture the better one without doubt: there a hand lies over
            # the print, here the print is free. The old capture stays in the archive.
            cid = _free_of_hands(project, path(project.root, e["file"]), img, same) if share >= SURE else None
            if cid is not None:
                have = [c for c in have if c != same] + [cid]
                store.put(cid, fp)
                drop(project.root, e["file"])
                taken.append(cid)
            else:
                seen[e["file"]], changed = stamp, True                     # in the book already, not better: nothing to do until something changes
            continue
        sig = f"{len(have)}:{sum(have)}"
        cid = take(project, e["file"], behind.get(e["after"]))          # several from one gap stay in their order
        behind[e["after"]] = cid
        store.put(cid, fp)
        have.append(cid)
        taken.append(cid)
    if changed:
        try:
            seen_file.write_text(json.dumps(seen))
        except OSError:
            pass
    return taken


def set_aside_covered(project) -> list[int]:
    """Where a page is in the book twice and only one of the two shots has a hand over its print, that one goes to the
    bin (the raw picture stays, it can be restored). If both or neither have one, both stay. Returns the capture ids."""
    from ..capture.identity import repeated_pages_of
    from ..capture.presence import hand_blocks

    pages = project.pages()
    pairs = {(pages[i].capture_id, pages[j].capture_id): (pages[i].file, pages[j].file) for i, j in repeated_pages_of(project, pages).items()}
    gone: list[int] = []
    for (a, b), files in pairs.items():
        if a in gone or b in gone:
            continue
        imgs = [cv2.imread(str(project.root / f)) for f in files]
        if any(i is None for i in imgs):
            continue
        covered = [hand_blocks(i)[0] for i in imgs]
        if covered[0] != covered[1]:
            gone.append(a if covered[0] else b)
            project.trash_capture(gone[-1])
    if gone:
        project.rebuild_pages_dir()
    return gone
