"""Projekt-Datenmodell: SQLite (WAL), unveränderliche Rohbilder, Sortierschlüssel, Sitzungen.

Siehe datenmodell.md.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .config import DEFAULTS, SCANS_ROOT

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  started REAL NOT NULL, ended REAL, mode TEXT, layout TEXT, note TEXT
);
CREATE TABLE IF NOT EXISTS captures (
  id INTEGER PRIMARY KEY,               -- Scan-Nummer (nur hochzählend)
  file TEXT NOT NULL,                   -- relativ zum Projekt
  ts REAL NOT NULL,
  session_id INTEGER,
  mode TEXT, layout TEXT,
  info TEXT,                            -- JSON: Score, Licht, Lage ...
  status TEXT NOT NULL DEFAULT 'ok'     -- ok | trash | replaced | missing
);
CREATE TABLE IF NOT EXISTS pages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  capture_id INTEGER NOT NULL REFERENCES captures(id),
  part TEXT NOT NULL,                   -- F (voll) | L | R
  sort_key REAL NOT NULL,
  status TEXT NOT NULL DEFAULT 'ok',    -- ok | trash
  label TEXT, label_conf REAL, label_src TEXT,   -- gedruckte Seitenzahl
  ptype TEXT,                           -- text | image | blank | chapter | mixed
  overrides TEXT                        -- JSON
);
CREATE INDEX IF NOT EXISTS pages_sort ON pages(sort_key);
"""


def slugify(name: str) -> str:
    s = re.sub(r"[^\w\-. ]+", "", name, flags=re.UNICODE).strip().replace(" ", "_")
    return s or "Projekt"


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
        """Name für Cache-Dateien, z. B. s000123_L."""
        return f"s{self.capture_id:06d}_{self.part}"


class ProjectLocked(RuntimeError):
    pass


class Project:
    def __init__(self, root: Path):
        self.root = Path(root).expanduser().resolve()
        self.name = self.root.name
        for sub in ("raw", "cache/geometry", "cache/processed", "cache/ocr", "calibration", "pdf", "debug", "seiten"):
            (self.root / sub).mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.root / "project.db", timeout=10, isolation_level=None, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)
        self._lock_path = self.root / ".lock"
        self._locked = False

    # ---------- anlegen / öffnen ----------
    @classmethod
    def create(cls, name: str, base: Path | None = None, layout: str | None = None) -> "Project":
        root = (base or SCANS_ROOT).expanduser() / slugify(name)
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
            path = (base or SCANS_ROOT).expanduser() / slugify(name_or_path)
        if not (path / "project.db").exists():
            raise FileNotFoundError(f"Kein Projekt gefunden: {name_or_path}")
        return cls(path)

    @staticmethod
    def list_all(base: Path | None = None) -> list[Path]:
        b = (base or SCANS_ROOT).expanduser()
        if not b.exists():
            return []
        return sorted((p for p in b.iterdir() if (p / "project.db").exists()),
                      key=lambda p: (p / "project.db").stat().st_mtime, reverse=True)

    # ---------- Sperre ----------
    def check_lock(self):
        """Wirft ProjectLocked mit verständlicher Meldung, wenn ein anderes Programm das Projekt benutzt."""
        if self._lock_path.exists():
            try:
                pid = int(self._lock_path.read_text().strip())
                try:
                    os.kill(pid, 0)
                except PermissionError:
                    pass                                     # Prozess existiert (anderer Benutzer)
            except (ValueError, ProcessLookupError):
                self._lock_path.unlink(missing_ok=True)      # verwaiste Sperre aufräumen
                return
            if pid != os.getpid():
                raise ProjectLocked(f"Das Projekt wird gerade von einem anderen Programm (Prozess {pid}) benutzt – "
                                    "z. B. ein Scan im Terminal. Dort beenden oder die Datei .lock im Projektordner löschen.")

    def lock(self):
        if self._lock_path.exists():
            try:
                pid = int(self._lock_path.read_text().strip())
                os.kill(pid, 0)
                if pid != os.getpid():
                    raise ProjectLocked(f"Projekt wird bereits von Prozess {pid} benutzt.")
            except (ValueError, ProcessLookupError, PermissionError):
                pass  # verwaiste Sperre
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

    # ---------- Einstellungen / Metadaten ----------
    def setting(self, key: str):
        r = self.db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return json.loads(r[0]) if r else DEFAULTS.get(key)

    def set_setting(self, key: str, value):
        self.db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, json.dumps(value)))

    def settings(self) -> dict:
        d = dict(DEFAULTS)
        for r in self.db.execute("SELECT key, value FROM settings"):
            d[r[0]] = json.loads(r[1])
        return d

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

    # ---------- Sitzungen ----------
    def start_session(self, mode: str, layout: str, note: str = "") -> int:
        cur = self.db.execute("INSERT INTO sessions(started, mode, layout, note) VALUES (?,?,?,?)",
                              (time.time(), mode, layout, note))
        return cur.lastrowid

    def end_session(self, sid: int):
        self.db.execute("UPDATE sessions SET ended=? WHERE id=?", (time.time(), sid))

    def sessions(self):
        return self.db.execute("SELECT * FROM sessions ORDER BY id").fetchall()

    # ---------- Aufnahmen ----------
    def next_capture_id(self) -> int:
        r = self.db.execute("SELECT MAX(id) FROM captures").fetchone()[0] or 0
        # auch verwaiste Dateien berücksichtigen, damit nie eine Nummer doppelt vergeben wird
        mx = r
        for f in (self.root / "raw").rglob("s*.jpg"):
            m = re.match(r"s(\d{6,})_", f.name)
            if m:
                mx = max(mx, int(m.group(1)))
        return mx + 1

    def _raw_path(self, cid: int, ts: float) -> Path:
        stamp = datetime.fromtimestamp(ts).strftime("%Y%m%d-%H%M%S")
        sub = self.root / "raw" / f"s{cid // 10000:02d}"
        sub.mkdir(parents=True, exist_ok=True)
        return sub / f"s{cid:06d}_{stamp}.jpg"

    def add_capture(self, jpeg_bytes: bytes, session_id: int | None, mode: str, layout: str,
                    info: dict | None = None, after_position: int | None = None,
                    replace_position: int | None = None) -> tuple[int, list[int]]:
        """Speichert eine Aufnahme atomar und legt die zugehörigen Seiten an.

        after_position: 1-basierte Buchposition, nach der eingefügt wird (0 = ganz vorne).
        replace_position: Buchposition, deren Aufnahme ersetzt wird.
        Gibt (capture_id, [page_ids]) zurück.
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
        """Ersetzt die Aufnahme, zu der Seite `position` gehört (alle ihre Teile)."""
        pages = self.pages()
        if not (1 <= position <= len(pages)):
            raise IndexError(f"Seite {position} existiert nicht (1..{len(pages)})")
        cap = pages[position - 1].capture_id
        old = [p for p in pages if p.capture_id == cap]
        first_idx = pages.index(old[0])
        last_idx = pages.index(old[-1])
        lo = pages[first_idx - 1].sort_key if first_idx > 0 else old[0].sort_key - 1.0
        hi = pages[last_idx + 1].sort_key if last_idx + 1 < len(pages) else old[-1].sort_key + 1.0
        # alte Seiten weg, Aufnahme als ersetzt markieren (bleibt im Archiv)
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

    # ---------- Seiten ----------
    def pages(self, include_trash: bool = False) -> list[Page]:
        q = ("SELECT p.*, c.file FROM pages p JOIN captures c ON c.id=p.capture_id "
             + ("" if include_trash else "WHERE p.status='ok' AND c.status IN ('ok') ")
             + "ORDER BY p.sort_key")
        return [Page(r["id"], r["capture_id"], r["part"], r["sort_key"], r["label"], r["label_conf"],
                     r["ptype"], json.loads(r["overrides"] or "{}"), r["file"]) for r in self.db.execute(q)]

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

    def move_position(self, src: int, after: int):
        pages = self.pages()
        p = pages[src - 1]
        others = [q for q in pages if q.id != p.id]
        lo = others[after - 1].sort_key if after > 0 else others[0].sort_key - 1.0
        hi = others[after].sort_key if after < len(others) else lo + 2.0
        self.db.execute("UPDATE pages SET sort_key=? WHERE id=?", ((lo + hi) / 2, p.id))

    def set_page_mode(self, position: int, mode: str) -> list[int]:
        """Seitenmodus von Hand: auto | normal | fullbleed (Vollbild/Poster) | spread (Bild über beide Seiten).
        spread/normal gelten für beide Hälften der Aufnahme. Gibt die betroffenen Positionen zurück."""
        if mode not in ("auto", "normal", "fullbleed", "spread"):
            raise ValueError("Modus: auto | normal | fullbleed | spread")
        pages = self.pages()
        if not 1 <= position <= len(pages):
            raise IndexError(f"Position {position} gibt es nicht (1..{len(pages)})")
        pg = pages[position - 1]
        targets = [q for q in pages if q.capture_id == pg.capture_id] if mode in ("spread", "normal", "auto") else [pg]
        for q in targets:
            ov = dict(q.overrides)
            if mode == "auto":
                ov.pop("mode", None)
            else:
                ov["mode"] = mode
            self.update_page(q.id, overrides=ov)
        return [pages.index(q) + 1 for q in targets]

    def set_stitch(self, positions: list[int] | None, clear_at: int | None = None) -> list[int]:
        """Ausklappseite aus mehreren Aufnahmen: die Aufnahmen dieser Positionen werden zu EINEM Bild zusammengesetzt
        (Vollbild). Das erste Blatt trägt das Ergebnis, die übrigen Seiten dieser Aufnahmen entfallen.
        clear_at=<Position> hebt eine Gruppe wieder auf."""
        pages = self.pages()
        if clear_at is not None:
            pg = pages[clear_at - 1]
            for q in pages:
                ov = dict(q.overrides)
                if ov.get("stitch") or ov.get("stitch_into") == pg.key or q.key == pg.key:
                    for k in ("stitch", "stitch_into", "mode"):
                        ov.pop(k, None)
                    self.update_page(q.id, overrides=ov)
            return []
        caps: list[int] = []
        for pos in positions or []:
            if not 1 <= pos <= len(pages):
                raise IndexError(f"Position {pos} gibt es nicht (1..{len(pages)})")
            cid = pages[pos - 1].capture_id
            if cid not in caps:
                caps.append(cid)
        if len(caps) < 2:
            raise ValueError("Mindestens zwei Aufnahmen (verschiedene Positionen) angeben.")
        first = next(q for q in pages if q.capture_id == caps[0])
        for q in pages:
            if q.capture_id not in caps:
                continue
            ov = dict(q.overrides)
            ov["mode"] = "fullbleed"
            if q.key == first.key:
                ov["stitch"] = caps
                ov.pop("stitch_into", None)
            else:
                ov["stitch_into"] = first.key
                ov.pop("stitch", None)
            self.update_page(q.id, overrides=ov)
        return caps

    def update_page(self, page_id: int, **fields):
        if "overrides" in fields and isinstance(fields["overrides"], dict):
            fields["overrides"] = json.dumps(fields["overrides"])
        cols = ", ".join(f"{k}=?" for k in fields)
        self.db.execute(f"UPDATE pages SET {cols} WHERE id=?", (*fields.values(), page_id))

    # ---------- Konsistenz ----------
    def check_consistency(self) -> list[str]:
        """Trägt verwaiste Rohdateien nach und markiert fehlende. Gibt Meldungen zurück."""
        msgs = []
        known = {r["file"]: r["id"] for r in self.db.execute("SELECT id, file FROM captures")}
        for f in sorted((self.root / "raw").rglob("s*.tmp")):
            f.unlink()
            msgs.append(f"Unvollständige Datei entfernt: {f.name}")
        for f in sorted((self.root / "raw").rglob("s*.jpg")):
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
            msgs.append(f"Nachgetragen: {f.name}")
        for r in self.db.execute("SELECT id, file FROM captures WHERE status='ok'").fetchall():
            if not (self.root / r["file"]).exists():
                self.db.execute("UPDATE captures SET status='missing' WHERE id=?", (r["id"],))
                msgs.append(f"Rohbild fehlt: {r['file']}")
        return msgs

    # ---------- Ansichten ----------
    def rebuild_seiten(self) -> int:
        """Ordner seiten/: Hardlinks in Buchreihenfolge, z. B. 0120_S98_s000123_L.jpg"""
        d = self.root / "seiten"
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

    def summary(self) -> dict:
        pages = self.pages()
        last = self.last_capture()
        return {
            "name": self.name, "path": str(self.root),
            "captures": self.capture_count(), "pages": len(pages),
            "sessions": len(self.sessions()),
            "last": datetime.fromtimestamp(last["ts"]).strftime("%Y-%m-%d %H:%M") if last else None,
            "last_file": str(self.root / last["file"]) if last else None,
            "last_scan": last["id"] if last else None,
            "layout": self.setting("layout"), "title": self.get_meta("title"),
        }
