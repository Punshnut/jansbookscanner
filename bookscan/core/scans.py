"""Several separate scans of one book. Technically every scan is a project of its own (own raw pictures, pages, text, files), so nothing
in scanning, processing or export knows about the others. What ties them together is only a group name in the metadata (`group`) and a
label (`scan_label`, "Scan 1"): the web UI shows them under one tab and one library entry, and the details of the book (title, author,
year ...) are shared. What more can be done with two or three scans of the same book (reading across them, filling in hidden parts,
choosing the best picture per page) is on the roadmap, not built here."""
from __future__ import annotations

from . import places
from .config import META_KEYS
from .project import Project, slugify

GROUP = "group"
LABEL = "scan_label"
SHARED = tuple(k for k in META_KEYS if k != "status") + ("status",)          # the details of the book that all its scans share


def group_of(p: Project) -> str:
    return p.get_meta(GROUP) or p.name


def label_of(p: Project, default: str = "") -> str:
    return p.get_meta(LABEL) or default


def _group_of_path(path) -> str:
    """The group of a project by a quick look into its database (without opening the whole project)."""
    import sqlite3
    try:
        con = sqlite3.connect(f"file:{path}/project.db?mode=ro", uri=True, timeout=2)
        try:
            r = con.execute("SELECT value FROM metadata WHERE key=?", (GROUP,)).fetchone()
        finally:
            con.close()
        return r[0] if r else path.name
    except sqlite3.Error:
        return path.name


def members(p: Project) -> list[dict]:
    """The scans of the book this project belongs to, oldest first (the one it started from comes first): name, label, pages, last."""
    group = group_of(p)
    out = []
    for path in places.projects():
        if path != p.root and _group_of_path(path) != group:
            continue
        q = p if path == p.root else None
        try:
            q = q or Project(path)
            if group_of(q) != group:
                continue
            s = q.summary()
            out.append({"name": q.name, "label": label_of(q), "pages": s["pages"], "captures": s["captures"], "last": s["last"], "created": q.get_meta("created") or "",
                        "source": q.get_meta("scan_source") or "", "multi": bool(q.setting("multi_scan"))})
        except Exception:  # noqa: BLE001 - a book that cannot be opened is not a member
            continue
        finally:
            if q is not None and q is not p:
                q.db.close()
    out.sort(key=lambda m: (m["created"], m["name"]))
    for i, m in enumerate(out, 1):
        m["label"] = m["label"] or f"Scan {i}"
    return out


def add_scan(p: Project, label: str | None = None, source: str = "scan") -> Project:
    """A new scan of the same book: a project beside the others, with the same details and the same setup (light, layout, languages, output)
    but no pictures. The book gets its group name when this is its second scan."""
    group = group_of(p)
    if not p.get_meta(GROUP):
        p.set_meta(GROUP, group)
    if not p.get_meta(LABEL):
        p.set_meta(LABEL, "Scan 1")
    known = members(p)
    n = len(known) + 1
    taken = {m["name"] for m in known} | {x.name for x in places.projects()}
    base = slugify(f"{group}_scan{n}")
    name, k = base, 1
    while name in taken:
        k += 1
        name = f"{base}-{k}"
    new = Project.create(name, None, layout=p.setting("layout"))
    new.copy_setup_from(p)
    for key in META_KEYS:
        v = p.get_meta(key)
        if v:
            new.set_meta(key, v)
    new.set_meta(GROUP, group)
    new.set_meta(LABEL, (label or "").strip()[:40] or f"Scan {n}")
    new.set_meta("scan_source", source if source in ("scan", "import") else "scan")
    new.set_setting("multi_scan", True)
    p.set_setting("multi_scan", True)
    new.write_json_mirror()
    p.write_json_mirror()
    return new


def share_details(p: Project, changed: dict) -> list[str]:
    """The details of the book that changed here (title, author ...) are written to the other scans of the book. Returns their names."""
    keys = {k: v for k, v in changed.items() if k in SHARED}
    if not keys:
        return []
    done = []
    for path in places.projects():
        if path == p.root:
            continue
        q = Project(path)
        try:
            if group_of(q) != group_of(p):
                continue
            for k, v in keys.items():
                q.set_meta(k, v)
            q.write_json_mirror()
            done.append(q.name)
        finally:
            q.db.close()
    return done


def rename_scan(p: Project, label: str) -> None:
    p.set_meta(LABEL, (label or "").strip()[:40])
    p.write_json_mirror()


def detach(p: Project) -> None:
    """The project becomes a book of its own again."""
    p.db.execute("DELETE FROM metadata WHERE key IN (?,?,?)", (GROUP, LABEL, "scan_source"))
    p.write_json_mirror()


__all__ = ["group_of", "label_of", "members", "add_scan", "share_details", "rename_scan", "detach"]
