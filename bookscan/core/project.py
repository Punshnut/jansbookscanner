"""Project data model: SQLite (WAL), immutable raw images, sort keys, sessions.

See datenmodell.md.
"""
from __future__ import annotations

import bisect
import hashlib
import json
import os
import shutil
import re
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .system import pid_alive
from . import persons as PE
from . import drive, places, prefs, workplace
from ..imaging import unaltered
from ..output import handwork
from .config import SCANS_ROOT
from . import finished as FIN

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  started REAL NOT NULL, ended REAL, mode TEXT, layout TEXT, note TEXT
);
CREATE TABLE IF NOT EXISTS captures (
  id INTEGER PRIMARY KEY,               -- scan number (only ever counts up)
  file TEXT NOT NULL,                   -- relative to the project
  ts REAL NOT NULL,
  session_id INTEGER,
  mode TEXT, layout TEXT,
  info TEXT,                            -- JSON: score, light, position ...
  status TEXT NOT NULL DEFAULT 'ok'     -- ok | trash | replaced | missing
);
CREATE TABLE IF NOT EXISTS pages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  capture_id INTEGER NOT NULL REFERENCES captures(id),
  part TEXT NOT NULL,                   -- F (full) | L | R
  sort_key REAL NOT NULL,
  status TEXT NOT NULL DEFAULT 'ok',    -- ok | trash
  label TEXT, label_conf REAL, label_src TEXT,   -- printed folio
  ptype TEXT,                           -- text | image | blank | chapter | mixed
  overrides TEXT                        -- JSON
);
CREATE INDEX IF NOT EXISTS pages_sort ON pages(sort_key);
CREATE TABLE IF NOT EXISTS tasks (        -- background work per capture; derived from the caches, so it can always be rebuilt
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL,                   -- geo | ocr
  capture_id INTEGER NOT NULL,
  prio INTEGER NOT NULL,                -- lower runs first
  state TEXT NOT NULL DEFAULT 'wait',   -- wait | run | done | error
  hash TEXT,                            -- input the result belongs to; a different hash means the task is stale
  error TEXT, updated REAL,
  UNIQUE(kind, capture_id)
);
CREATE TABLE IF NOT EXISTS advice (       -- early findings: "please retake"
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  capture_id INTEGER NOT NULL,
  kind TEXT NOT NULL,                   -- page (from the geometry) | book (from the text sequence)
  part TEXT NOT NULL DEFAULT '',
  code TEXT NOT NULL, severity TEXT NOT NULL,
  message TEXT, action TEXT, params TEXT, label TEXT,
  dismissed INTEGER NOT NULL DEFAULT 0, created REAL,
  UNIQUE(capture_id, kind, part, code)
);
"""


def slugify(name: str) -> str:
    s = re.sub(r"[^\w\-. ]+", "", name, flags=re.UNICODE).strip().replace(" ", "_").lstrip(".")[:80]
    return s or "Project"      # no leading dots: ".." must never address a parent folder


PAGE_MODES = ("auto", "normal", "fullbleed", "spread", "glossy", "cover", "spine", "flap", "foldout")
OUTSIDE = ("cover", "spine")          # parts of the book around its pages: no page number, placed front / back
EXTRA = ("flap", "foldout")           # parts beside the pages, of a size of their own: the text on a flap, a sheet that folds out. No page number either; may be one half of a capture
NAMED = ("cover", "spine", "back", "flap", "foldout")          # a page "number" that begins like this is a name


def is_named(label) -> bool:
    return str(label or "").lower().startswith(NAMED)


def is_extra(page) -> bool:
    return (page.overrides or {}).get("mode") in EXTRA


@dataclass
class Page:
    id: int
    capture_id: int
    part: str
    sort_key: float
    label: str | None
    label_conf: float | None
    ptype: str | None
    overrides: dict
    file: str

    @property
    def key(self) -> str:
        """Name for cache files, e.g. s000123_L."""
        return f"s{self.capture_id:06d}_{self.part}"


class ProjectLocked(RuntimeError):
    pass


class Project:
    """One book on disk: raw pictures, derived caches and a SQLite database that is the single source of truth.

    The database runs in WAL mode; a .lock file holding the process id keeps two programs from writing at once.
    Captures (camera shots) and pages (what ends up in the book) are separate records.
    """
    def __init__(self, root: Path):
        self.root = Path(root).expanduser().resolve()
        self.name = self.root.name
        places.require_connected(self.root)
        workplace.settle(self.root)
        gone = workplace.away(self.root)               # the work files lie on a disk that is not connected: the book can be looked at
        for sub in ("raw", "cache/geometry", "cache/processed", "cache/ocr", "calibration", "pdf", "debug", "pages"):
            if not (gone and sub.startswith("cache/")):
                (self.root / sub).mkdir(parents=True, exist_ok=True)
        self.db = drive.connect(self.root, timeout=10, isolation_level=None, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)
        self._lock_path = self.root / ".lock"
        self._locked = False

    # ---------- create / open ----------
    @classmethod
    def create(cls, name: str, base: Path | None = None, layout: str | None = None) -> "Project":
        name_ = slugify(name)
        root = (base.expanduser() / name_) if base else (places.find(name_) or places.new_books() / name_)
        p = cls(root)
        if layout:
            p.set_setting("layout", layout)
        if not p.get_meta("title"):
            p.set_meta("title", name)
        p.set_meta("created", datetime.now().isoformat(timespec="seconds"))
        return p

    @classmethod
    def open(cls, name_or_path: str, base: Path | None = None) -> "Project":
        path = Path(name_or_path).expanduser()
        if not (path / "project.db").exists():
            path = base.expanduser() / slugify(name_or_path) if base else places.find(slugify(name_or_path)) or SCANS_ROOT.expanduser() / slugify(name_or_path)
        if not (path / "project.db").exists():
            raise FileNotFoundError(f"No project found: {name_or_path}")
        try:
            p = cls(path)
        except sqlite3.DatabaseError as e:
            b = sorted((path / "backup").glob("project_*.db"))
            raise RuntimeError(f"project.db is damaged ({e})" + (f" - newest backup: {b[-1]}" if b else "")) from e
        bad = p.damaged()
        if bad:
            p.close()
            raise RuntimeError(bad)
        return p

    @staticmethod
    def list_all(base: Path | None = None) -> list[Path]:
        if base:
            b = base.expanduser()
            found = [p for p in b.iterdir() if (p / "project.db").exists() and not (p / ".trashed").exists()] if b.exists() else []
        else:
            found = places.projects()
        return sorted(found,
                      key=lambda p: (p / "project.db").stat().st_mtime, reverse=True)

    # ---------- lock ----------
    def check_lock(self):
        """Raise ProjectLocked with an understandable message if another program is using the project."""
        workplace.need(self.root)
        if self._lock_path.exists():
            try:
                pid = int(self._lock_path.read_text().strip())
                if not pid_alive(pid):
                    raise ProcessLookupError
            except (ValueError, ProcessLookupError):
                self._lock_path.unlink(missing_ok=True)      # clean up a stale lock
                return
            if pid != os.getpid():
                raise ProjectLocked(f"The project is currently in use by another program (process {pid}) - "
                                    "e.g. a scan in the terminal. Stop it there or delete the .lock file in the project folder.")

    def need_raw(self):
        """For everything that makes something from the raw pictures or adds to them: an error when they were deleted for good."""
        from . import rawgone
        rawgone.need(self.root)

    def lock(self):
        workplace.need(self.root)
        self.need_raw()
        if self._lock_path.exists():
            try:
                pid = int(self._lock_path.read_text().strip())
                if pid != os.getpid() and pid_alive(pid):
                    raise ProjectLocked(f"Project is already in use by process {pid}.")
            except (ValueError, ProcessLookupError, PermissionError):
                pass  # stale lock
        self._lock_path.write_text(str(os.getpid()))
        self._locked = True

    def unlock(self):
        if self._locked and self._lock_path.exists():
            self._lock_path.unlink()
        self._locked = False

    def close(self):
        self.unlock()
        self.write_json_mirror()
        self.db.close()

    # ---------- settings / metadata ----------
    def setting(self, key: str):
        if key in unaltered.FORCED and self.setting("unaltered"):
            return unaltered.FORCED[key]
        r = self.db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return json.loads(r[0]) if r else prefs.base().get(key)

    def set_setting(self, key: str, value):
        self.db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, json.dumps(value)))

    def settings(self) -> dict:
        d = prefs.base()
        for r in self.db.execute("SELECT key, value FROM settings"):
            d[r[0]] = json.loads(r[1])
        return unaltered.apply_to(d)

    PER_BOOK = ("expected_pages", "scan_range", "return_by")                 # what belongs to one book alone and is not handed on to the next
    PER_BOOK_META = ("language", "rights", "details")         # of the details of a book these hold for a series or a shelf

    def copy_setup_from(self, other: "Project") -> list[str]:
        """The next book like the one before: its own settings (light, layout, languages, output ...) and the language and rights note
        are taken over; title, author, year and the number of pages are not. Returns the settings that were taken."""
        taken = []
        for key, value in other.own_settings().items():
            if key not in self.PER_BOOK:
                self.set_setting(key, value)
                taken.append(key)
        for key in self.PER_BOOK_META:
            if other.get_meta(key):
                self.set_meta(key, other.get_meta(key))
        return taken

    def own_settings(self) -> dict:
        """What is set for this book alone."""
        return {r[0]: json.loads(r[1]) for r in self.db.execute("SELECT key, value FROM settings")}

    def reset_settings(self, keys: list | str):
        """Takes back the book's own values (a list of keys, or "all"): what counts for all books counts again."""
        if keys == "all":
            self.db.execute("DELETE FROM settings")
        else:
            self.db.executemany("DELETE FROM settings WHERE key=?", [(k,) for k in keys])

    def get_meta(self, key: str, default=None):
        r = self.db.execute("SELECT value FROM metadata WHERE key=?", (key,)).fetchone()
        return r[0] if r else default

    def set_meta(self, key: str, value: str | None):
        if value is None or value == "":
            self.db.execute("DELETE FROM metadata WHERE key=?", (key,))
        else:
            self.db.execute("INSERT OR REPLACE INTO metadata VALUES (?,?)", (key, str(value)))

    def metadata(self) -> dict:
        return {r[0]: r[1] for r in self.db.execute("SELECT key, value FROM metadata")}

    # ---------- sessions ----------
    def start_session(self, mode: str, layout: str, note: str = "") -> int:
        cur = self.db.execute("INSERT INTO sessions(started, mode, layout, note) VALUES (?,?,?,?)",
                              (time.time(), mode, layout, note))
        return cur.lastrowid

    def end_session(self, sid: int):
        self.db.execute("UPDATE sessions SET ended=? WHERE id=?", (time.time(), sid))
        self.backup()

    def backup(self, keep: int = 5) -> Path | None:
        """Copy of the project database after every scanning session (the raw images are the real data, this is the
        order, the labels and the corrections). The newest `keep` copies stay."""
        try:
            d = self.root / "backup"
            d.mkdir(exist_ok=True)
            dst = d / f"project_{time.strftime('%Y%m%d-%H%M%S')}.db"
            out = sqlite3.connect(dst)
            with out:
                self.db.backup(out)
            out.close()
            for old in sorted(d.glob("project_*.db"))[:-keep]:
                old.unlink()
            return dst
        except Exception:  # noqa: BLE001
            return None

    def damaged(self) -> str | None:
        """None if the database is fine, else what is wrong and where the newest backup is."""
        try:
            ok = self.db.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        except sqlite3.Error as e:
            ok = False
            why = str(e)
        else:
            why = "integrity check failed"
        if ok:
            return None
        b = sorted((self.root / "backup").glob("project_*.db"))
        return f"project.db is damaged ({why})" + (f" - newest backup: {b[-1]}" if b else "")

    def sessions(self):
        return self.db.execute("SELECT * FROM sessions ORDER BY id").fetchall()

    # ---------- captures ----------
    def next_capture_id(self) -> int:
        r = self.db.execute("SELECT MAX(id) FROM captures").fetchone()[0] or 0
        # also consider orphaned files so that a number is never assigned twice
        mx = r
        for f in (self.root / "raw").rglob("s*.jpg"):
            m = re.match(r"s(\d{6,})_", f.name)
            if m:
                mx = max(mx, int(m.group(1)))
        return mx + 1

    def _raw_path(self, cid: int, ts: float) -> Path:
        self.need_raw()
        stamp = datetime.fromtimestamp(ts).strftime("%Y%m%d-%H%M%S")
        sub = self.root / "raw" / f"s{cid // 10000:02d}"
        sub.mkdir(parents=True, exist_ok=True)
        return sub / f"s{cid:06d}_{stamp}.jpg"

    def add_capture(self, jpeg_bytes: bytes, session_id: int | None, mode: str, layout: str,
                    info: dict | None = None, after_position: int | None = None,
                    replace_position: int | None = None) -> tuple[int, list[int]]:
        """Store a capture atomically and create the corresponding pages.

        after_position: 1-based book position after which to insert (0 = at the very front).
        replace_position: book position whose capture is replaced.
        Returns (capture_id, [page_ids]).
        """
        ts = time.time()
        cid = self.next_capture_id()
        path = self._raw_path(cid, ts)
        tmp = path.with_suffix(".tmp")
        with open(tmp, "wb") as fh:
            fh.write(jpeg_bytes)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
        rel = str(path.relative_to(self.root))
        info = {**(info or {}), "sha256": hashlib.sha256(jpeg_bytes).hexdigest()}      # as it arrived: fsck can tell a changed picture
        meta = {"id": cid, "ts": ts, "session": session_id, "mode": mode, "layout": layout, **(info or {})}
        side = path.with_suffix(".json")
        side.write_text(json.dumps(meta, indent=1, default=float))

        parts = ["L", "R"] if layout == "double" else ["F"]
        self.db.execute("BEGIN")
        try:
            self.db.execute("INSERT INTO captures(id, file, ts, session_id, mode, layout, info) VALUES (?,?,?,?,?,?,?)",
                            (cid, rel, ts, session_id, mode, layout, json.dumps(info or {}, default=float)))
            if replace_position is not None:
                keys = self._replace_keys(replace_position, len(parts))
            else:
                keys = self._keys_after(after_position, len(parts))
            pids = []
            for part, k in zip(parts, keys):
                cur = self.db.execute("INSERT INTO pages(capture_id, part, sort_key) VALUES (?,?,?)", (cid, part, k))
                pids.append(cur.lastrowid)
            self.db.execute("COMMIT")
        except Exception:
            self.db.execute("ROLLBACK")
            raise
        if cid % 40 == 0:                       # a long session: a copy of the database every 40 captures, not only when it ends
            self.backup(keep=8)
        return cid, pids

    def _active_keys(self) -> list[float]:
        return [r[0] for r in self.db.execute("SELECT sort_key FROM pages WHERE status='ok' ORDER BY sort_key")]

    def _keys_after(self, position: int | None, n: int) -> list[float]:
        keys = self._active_keys()
        if position is None or position >= len(keys):
            start = (keys[-1] if keys else 0.0)
            return [start + 1.0 * (i + 1) for i in range(n)]
        lo = keys[position - 1] if position > 0 else (keys[0] - 1.0 if keys else 0.0)
        hi = keys[position]
        if hi - lo < 1e-6 * (n + 1):
            self.renumber()
            return self._keys_after(position, n)
        step = (hi - lo) / (n + 1)
        return [lo + step * (i + 1) for i in range(n)]

    def _replace_keys(self, position: int, n: int) -> list[float]:
        """Replace the capture that page `position` belongs to (all its parts)."""
        pages = self.pages()
        if not (1 <= position <= len(pages)):
            raise IndexError(f"Page {position} does not exist (1..{len(pages)})")
        cap = pages[position - 1].capture_id
        old = [p for p in pages if p.capture_id == cap]
        first_idx = pages.index(old[0])
        last_idx = pages.index(old[-1])
        lo = pages[first_idx - 1].sort_key if first_idx > 0 else old[0].sort_key - 1.0
        hi = pages[last_idx + 1].sort_key if last_idx + 1 < len(pages) else old[-1].sort_key + 1.0
        # old pages out, mark the capture as replaced (stays in the archive)
        self.db.execute("UPDATE pages SET status='trash' WHERE capture_id=?", (cap,))
        self.db.execute("UPDATE captures SET status='replaced' WHERE id=?", (cap,))
        step = (hi - lo) / (n + 1)
        return [lo + step * (i + 1) for i in range(n)]

    def renumber(self):
        rows = self.db.execute("SELECT id FROM pages ORDER BY sort_key").fetchall()
        own = not self.db.in_transaction
        if own:
            self.db.execute("BEGIN")
        for i, r in enumerate(rows):
            self.db.execute("UPDATE pages SET sort_key=? WHERE id=?", (float(i + 1), r[0]))
        if own:
            self.db.execute("COMMIT")

    # ---------- pages ----------
    def pages(self, include_trash: bool = False) -> list[Page]:
        q = ("SELECT p.*, c.file FROM pages p JOIN captures c ON c.id=p.capture_id "
             + ("" if include_trash else "WHERE p.status='ok' AND c.status IN ('ok') ")
             + "ORDER BY p.sort_key")
        return [Page(r["id"], r["capture_id"], r["part"], r["sort_key"], r["label"], r["label_conf"],
                     r["ptype"], json.loads(r["overrides"] or "{}"), r["file"]) for r in self.db.execute(q)]

    def resume_note(self) -> str | None:
        """One line for the start of a later scanning session: where the book stands (None for a fresh project)."""
        pages = self.pages()
        if not pages:
            return None
        done = [s for s in self.sessions() if s["ended"]]
        last = next((p.label for p in reversed(pages) if p.label and p.label.isdigit()), None)
        parts = [f"{len(pages)} pages in {self.capture_count()} captures"]
        if last:
            parts.append(f"last printed page number seen: {last}")
        if done:
            parts.append(f"{len(done)} earlier session{'s' if len(done) != 1 else ''}, last on "
                         + time.strftime("%Y-%m-%d %H:%M", time.localtime(done[-1]["ended"])))
        return "Continuing: " + ", ".join(parts) + ". New pages are added at the end."

    PAGE_MB = 9.0            # per page: raw picture and caches about 6 MB (measured: 250 MB for 42 pages), the three PDFs about 3 MB
    PEAK_MB = 4.0            # per page of the whole book, on top, while the export joins the PDF parts (a second copy of the largest)

    def forecast(self) -> dict:
        """Disk space for the rest of the book: free space, what the missing pages will need, and the next printed page number
        to expect (last printed number seen + 1). Needs the setting expected_pages for the rest; without it only free space."""
        from . import goal
        from .system import free_gb
        pages = self.pages()
        free = free_gb(self.root)
        exp = goal.length(self)
        left = max(0, exp - len(pages)) if exp else None
        need = round(left * self.PAGE_MB / 1000, 1) if left is not None else None
        peak = round(max(exp, len(pages)) * self.PEAK_MB / 1000, 1)
        last = next((q.label for q in reversed(pages) if q.label and q.label.isdigit()), None)
        return {"free_gb": round(free, 1), "pages_left": left, "need_gb": need, "peak_gb": peak,
                "enough": True if need is None else free > need + peak + 1.0,
                "room_pages": int(max(0.0, free - 1.0 - len(pages) * self.PEAK_MB / 1000) * 1000 / (self.PAGE_MB + self.PEAK_MB)),
                "next_label": str(int(last) + 1) if last else None}

    def capture_count(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM captures WHERE status='ok'").fetchone()[0]

    def last_capture(self):
        return self.db.execute("SELECT * FROM captures WHERE status='ok' ORDER BY ts DESC LIMIT 1").fetchone()

    def trash_capture(self, cid: int):
        self.db.execute("UPDATE captures SET status='trash' WHERE id=?", (cid,))
        self.db.execute("UPDATE pages SET status='trash' WHERE capture_id=?", (cid,))

    def trash_position(self, position: int):
        pages = self.pages()
        p = pages[position - 1]
        self.db.execute("UPDATE pages SET status='trash' WHERE id=?", (p.id,))

    def restore_capture(self, cid: int):
        self.db.execute("UPDATE captures SET status='ok' WHERE id=?", (cid,))
        self.db.execute("UPDATE pages SET status='ok' WHERE capture_id=?", (cid,))

    def restore_page(self, cid: int, part: str):
        """Takes one trashed page of a capture back (the capture itself becomes active again; its other pages stay as they are)."""
        self.db.execute("UPDATE captures SET status='ok' WHERE id=?", (cid,))
        self.db.execute("UPDATE pages SET status='ok' WHERE capture_id=? AND part=?", (cid, part))

    def move_position(self, src: int, after: int):
        pages = self.pages()
        p = pages[src - 1]
        others = [q for q in pages if q.id != p.id]
        lo = others[after - 1].sort_key if after > 0 else others[0].sort_key - 1.0
        hi = others[after].sort_key if after < len(others) else lo + 2.0
        self.db.execute("UPDATE pages SET sort_key=? WHERE id=?", ((lo + hi) / 2, p.id))

    def sort_by_numbers(self, apply: bool = False) -> dict:
        """Puts the captures into the order of their printed page numbers; nothing is processed again. Only numbers the book
        is sure of (or typed by hand) count. A capture without one stays behind the capture it follows now; what stands
        before the first and after the last number (covers, spine) keeps its place.
        Returns {"moved": captures that change their place, "numbered": captures with a sure number}."""
        groups: list[list] = []
        for p in self.pages():                                  # the two sides of one capture stay together
            if groups and groups[-1][0].capture_id == p.capture_id:
                groups[-1].append(p)
            else:
                groups.append([p])

        def number(group) -> int | None:
            found = [int(p.label) for p in group if p.label and p.label.isdigit()
                     and ((p.label_conf or 0) >= 0.9 or (p.overrides or {}).get("label"))]
            return min(found) if found else None

        # (a fold-out or a flap carries a name: like every page without a number it stays behind the page it follows)
        numbers = [number(g) for g in groups]
        known = [i for i, n in enumerate(numbers) if n is not None]
        if len(known) < max(2, 0.4 * len(groups)):             # a few numbers only would put the rest anywhere
            return {"moved": 0, "numbered": len(known), "enough": False}
        first, last = known[0], known[-1]
        while last + 1 < len(groups) and not any((p.overrides or {}).get("mode") in ("cover", "spine") for p in groups[last + 1]):
            last += 1
        keys, current = {}, numbers[first]
        for i in range(first, last + 1):
            current = numbers[i] if numbers[i] is not None else current
            keys[i] = current
        order = list(range(first)) + sorted(range(first, last + 1), key=keys.get) + list(range(last + 1, len(groups)))
        # the captures outside the longest run that is already in order are the ones that move
        ends: list[int] = []
        for i in order:
            at = bisect.bisect_left(ends, i)
            ends[at:at + 1] = [i]
        moved = len(groups) - len(ends)
        if apply and moved:
            self.db.execute("BEGIN")
            for k, p in enumerate((p for i in order for p in groups[i]), 1):
                self.db.execute("UPDATE pages SET sort_key=? WHERE id=?", (float(k), p.id))
            self.db.execute("COMMIT")
            self.rebuild_pages_dir()
        return {"moved": moved, "numbered": len(known), "enough": True}

    def set_page_mode(self, position: int, mode: str) -> list[int]:
        """Set the page mode manually: auto | normal | fullbleed (full page/poster) | spread (picture across both pages)
        | glossy (shiny page, poster: colours untouched) | cover (closed book, only for single-page captures)
        | flap (text on the flap of a jacket) | foldout (map, plan or picture on a sheet that folds out): cut out along their own sides, without a page number.
        spread/normal apply to both halves of the capture. Returns the affected positions."""
        if mode not in PAGE_MODES:
            raise ValueError("mode: " + " | ".join(PAGE_MODES))
        pages = self.pages()
        if not 1 <= position <= len(pages):
            raise IndexError(f"Position {position} does not exist (1..{len(pages)})")
        pg = pages[position - 1]
        if mode in OUTSIDE and pg.part != "F":
            raise ValueError(f"{mode}: only for a capture made in {mode} mode")
        targets = [q for q in pages if q.capture_id == pg.capture_id] if mode in ("spread", "normal", "auto") else [pg]
        for q in targets:
            ov = dict(q.overrides)
            if mode == "auto":
                ov.pop("mode", None)
            else:
                ov["mode"] = mode
            self.update_page(q.id, overrides=ov)
        return [pages.index(q) + 1 for q in targets]

    def apply_overrides(self, source: int, scope: str, fields: list[str], positions: list[int] | None = None) -> list[int]:
        """Takes the mode and/or the page type of page `source` over to other pages ("apply to ..."): scope following (this one and all after it),
        every_other (this one, the third ... : the same side of a double page), same_side (all pages of the same side after it), all, selection
        (`positions`). Modes that do not fit a page (cover/spine on a double page) are skipped. Returns the positions that changed."""
        pages = self.pages()
        if not 1 <= source <= len(pages):
            raise IndexError(f"Position {source} does not exist (1..{len(pages)})")
        src = pages[source - 1]
        mode = (src.overrides or {}).get("mode", "auto")
        ptype = (src.overrides or {}).get("ptype")
        n = len(pages)
        if scope == "following":
            idx = list(range(source - 1, n))
        elif scope == "every_other":
            idx = list(range(source - 1, n, 2))
        elif scope == "same_side":
            idx = [i for i in range(source - 1, n) if pages[i].part == src.part]
        elif scope == "all":
            idx = list(range(n))
        elif scope == "selection":
            idx = [q - 1 for q in (positions or []) if 1 <= q <= n]
        else:
            raise ValueError("scope: following | every_other | same_side | all | selection")
        if not set(fields) <= {"mode", "type", "areas", "turn", "tone"} or not fields:
            raise ValueError("fields: mode, type, areas, turn and/or tone")
        changed = []
        for i in idx:
            q = pages[i]
            if q.id == src.id:
                continue
            did = False
            if "mode" in fields:
                try:
                    self.set_page_mode(i + 1, mode)
                    did = True
                except ValueError:
                    pass                                   # e.g. cover on a double page
            if "type" in fields:
                ov = dict(self.pages()[i].overrides)
                if ptype:
                    ov["ptype"] = ptype
                else:
                    ov.pop("ptype", None)
                self.update_page(q.id, overrides=ov)
                did = True
            if "areas" in fields:                          # what was erased, kept as a picture or cut off by hand on the source page
                ov = dict(self.pages()[i].overrides)
                found = {k: src.overrides[k] for k in ("erase", "picture", "crop", "recolor") if (src.overrides or {}).get(k)}
                if found:
                    self.update_page(q.id, overrides={**ov, **found})
                    did = True
            for field, keys in (("turn", ("turn",)), ("tone", ("bright", "contrast", "blackpt"))):    # turned by hand; lighter or darker, contrast, black point
                if field in fields:
                    ov = dict(self.pages()[i].overrides)
                    new = {k: v for k, v in ov.items() if k not in keys}
                    new.update({k: src.overrides[k] for k in keys if (src.overrides or {}).get(k) not in (None, 0)})
                    if new != ov:
                        self.update_page(q.id, overrides=new)
                        did = True
            if did:
                changed.append(i + 1)
        return changed

    def set_stitch(self, positions: list[int] | None, clear_at: int | None = None) -> list[str]:
        """Fold-out/map from several captures: the pages at these positions (one per capture, photographed slightly
        shifted) are stitched into ONE image (full-bleed). The first carries the result, the others drop out. If the first is a
        fold-out or a flap, it stays one: the camera pictures themselves are joined (imaging/foldout.py).
        clear_at=<position> dissolves a group again."""
        pages = self.pages()
        if clear_at is not None:
            pg = pages[clear_at - 1]
            for q in pages:
                ov = dict(q.overrides)
                if q.key == pg.key or ov.get("stitch_into") == pg.key or ov.get("stitch_into") == (pg.overrides or {}).get("stitch_into"):
                    for k in ("stitch", "stitch_into") if is_extra(q) else ("stitch", "stitch_into", "mode"):
                        ov.pop(k, None)
                    self.update_page(q.id, overrides=ov)
            return []
        sel: list[Page] = []
        for pos in positions or []:
            if not 1 <= pos <= len(pages):
                raise IndexError(f"Position {pos} does not exist (1..{len(pages)})")
            if pages[pos - 1] not in sel:
                sel.append(pages[pos - 1])
        if len(sel) < 2:
            raise ValueError("Give at least two different pages.")
        head = sel[0]
        for q in sel:
            ov = dict(q.overrides)
            ov["mode"] = head.overrides["mode"] if is_extra(head) else "fullbleed"
            if q is head:
                ov["stitch"] = [x.key for x in sel]
                ov.pop("stitch_into", None)
            else:
                ov["stitch_into"] = head.key
                ov.pop("stitch", None)
            self.update_page(q.id, overrides=ov)
        return [x.key for x in sel]

    def update_page(self, page_id: int, **fields):
        if "overrides" in fields and isinstance(fields["overrides"], dict):
            r = self.db.execute("SELECT capture_id, part, overrides FROM pages WHERE id=?", (page_id,)).fetchone()
            if r:
                handwork.note(self.root, f"s{r['capture_id']:06d}_{r['part']}", json.loads(r["overrides"] or "{}"), fields["overrides"])
            fields["overrides"] = json.dumps(fields["overrides"])
        cols = ", ".join(f"{k}=?" for k in fields)
        same = " AND ".join(f"{k} IS ?" for k in fields)          # nothing new: nothing is written (an export tells every page its number again)
        self.db.execute(f"UPDATE pages SET {cols} WHERE id=? AND NOT ({same})", (*fields.values(), page_id, *fields.values()))

    # ---------- consistency ----------
    def check_consistency(self) -> list[str]:
        """Register orphaned raw files and flag missing ones. Returns messages."""
        if (self.root / "raw_gone.json").exists():
            return []                                     # deleted on purpose: the pages stay in the book
        msgs = []
        known = {r["file"]: r["id"] for r in self.db.execute("SELECT id, file FROM captures")}
        for f in sorted((self.root / "raw").rglob("s*.tmp")):
            f.unlink()
            msgs.append(f"Incomplete file removed: {f.name}")
        for f in sorted((self.root / "raw").rglob("s*.jpg")):
            if "_glare" in f.stem:
                continue                                  # second shot against reflections, belongs to a capture
            rel = str(f.relative_to(self.root))
            if rel in known:
                continue
            m = re.match(r"s(\d{6,})_", f.name)
            if not m:
                continue
            cid = int(m.group(1))
            side = f.with_suffix(".json")
            meta = json.loads(side.read_text()) if side.exists() else {}
            layout = meta.get("layout", self.setting("layout"))
            self.db.execute("INSERT OR IGNORE INTO captures(id, file, ts, session_id, mode, layout, info) VALUES (?,?,?,?,?,?,?)",
                            (cid, rel, meta.get("ts", f.stat().st_mtime), meta.get("session"), meta.get("mode"), layout, "{}"))
            for part, k in zip(["L", "R"] if layout == "double" else ["F"], self._keys_after(None, 2)):
                self.db.execute("INSERT INTO pages(capture_id, part, sort_key) VALUES (?,?,?)", (cid, part, k))
            msgs.append(f"Registered: {f.name}")
        for r in self.db.execute("SELECT id, file FROM captures WHERE status='ok'").fetchall():
            if not (self.root / r["file"]).exists():
                self.db.execute("UPDATE captures SET status='missing' WHERE id=?", (r["id"],))
                msgs.append(f"Raw image missing: {r['file']}")
        return msgs

    # ---------- views ----------
    def rebuild_pages_dir(self) -> int:
        """Folder pages/: hard links in book order, e.g. 0120_S98_s000123_L.jpg"""
        d = self.root / "pages"
        d.mkdir(exist_ok=True)
        old = self.root / "seiten"          # legacy folder name of earlier versions
        if old.exists():
            shutil.rmtree(old, ignore_errors=True)
        for f in d.glob("*.jpg"):
            f.unlink()
        pages = self.pages()
        width = max(4, len(str(len(pages))))
        for i, p in enumerate(pages, 1):
            label = ""
            if p.label:
                label = f"_S{p.label}" + ("?" if (p.label_conf or 0) < 0.6 else "")
            part = "" if p.part == "F" else f"_{p.part}"
            dst = d / f"{i:0{width}d}{label}_s{p.capture_id:06d}{part}.jpg"
            src = self.root / p.file
            try:
                os.link(src, dst)
            except OSError:
                pass
        return len(pages)

    def write_json_mirror(self):
        data = {
            "name": self.name,
            "settings": self.settings(),
            "metadata": self.metadata(),
            "sessions": [dict(r) for r in self.sessions()],
            "pages": [{"pos": i, "capture": p.capture_id, "part": p.part, "label": p.label,
                       "type": p.ptype, "file": p.file} for i, p in enumerate(self.pages(), 1)],
        }
        tmp = self.root / "project.json.tmp"
        tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False, default=str))
        os.replace(tmp, self.root / "project.json")

    def cover(self, pages: list[Page] | None = None) -> tuple[str | None, int]:
        """The page shown for the book on the shelves: (its key, the time its straightened picture was made in ms, 0: not made yet)."""
        pages = self.pages() if pages is None else pages
        key = next((q.key for q in pages if q.overrides.get("mode") == "cover"), pages[0].key if pages else None)
        try:
            return key, (self.root / "cache" / "processed" / f"{key}_flat.jpg").stat().st_mtime_ns // 1_000_000
        except OSError:
            return key, 0

    def summary(self) -> dict:
        pages = self.pages()
        cover = self.cover(pages)
        last = self.last_capture()
        return {
            "name": self.name, "path": str(self.root),
            "captures": self.capture_count(), "pages": len(pages),
            "sessions": len(self.sessions()),
            "last": datetime.fromtimestamp(last["ts"]).strftime("%Y-%m-%d %H:%M") if last else None,
            "last_file": str(self.root / last["file"]) if last else None,
            "last_scan": last["id"] if last else None,
            "layout": self.setting("layout"), "title": self.get_meta("title"),
            "group": self.get_meta("group") or self.name, "scan_label": self.get_meta("scan_label") or "", "multi_scan": bool(self.setting("multi_scan")), "created": self.get_meta("created") or "",
            **{k: self.get_meta(k) or "" for k in ("author", "subtitle", "year", "series", "keywords", "status")}, "by": PE.line(self.metadata()),
            "front": next((q.capture_id for q in pages if q.overrides.get("mode") == "cover"), pages[0].capture_id if pages else None),
            "front_key": cover[0], "front_v": cover[1],   # the straightened cover for thumbnails
            "exported": FIN.exported(self.root), "return_by": self.setting("return_by"), "scan_range": self.setting("scan_range"),
        }
