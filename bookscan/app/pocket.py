"""The books on the phone: the library and the reader of the phone page (see remote.py). It only reads. The phone asks for one page at a time, everything goes out
with "no-store", so nothing of a book is kept on the phone; where somebody stopped reading and how they like to read is kept here, on the computer.

What the main page can already do (the order of the book, finding words, the headings) is asked from the same functions, so both show the same."""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

from ..core import config
from ..core import persons as PE
from ..core.log import swallowed
from ..core.project import Project

PLACES = "phone_reading.json"                        # in the Scans folder: {"books": {name: {key, at, t}}, "look": {...}}
KEPT = 200                                           # places of this many books are remembered
WIDTHS = (160, 320, 800, 1200, 1600, 2400)           # sizes a picture is given in
KEY = re.compile(r"s\d{6}_[A-Z]")


def _one(q: dict, name: str) -> str:
    return str((q.get(name) or [""])[0])


def _ask(route: str, p: Project, seg: list[str], q: dict | None = None):
    """What the main page would get for this question (reading only)."""
    from . import server as S

    class Ask(S.Handler):
        def __init__(self):                          # no connection behind it: the answer is wanted, not sent
            pass

        def _json(self, obj, code: int = 200):
            return obj
    return getattr(Ask(), route)(p, "GET", seg, q or {})


class Shelf:
    def __init__(self):
        self.lock = threading.Lock()

    # ---- the questions of the phone: (content type, data) or a plain object
    def get(self, what: str, q: dict):
        """Only what is listed here can be asked for."""
        route = {"books": self.books, "search": self.search, "book": self.book, "page.jpg": self.page, "text": self.text, "contents": self.contents,
                 "find": self.find, "boxes": self.boxes}.get(what)
        if route is None:
            raise KeyError("Unknown endpoint")
        return route(q)

    @staticmethod
    def _open(q: dict) -> Project:
        from .server import open_project
        p = open_project(_one(q, "b"))
        if (p.root / ".trashed").exists():
            p.db.close()
            raise KeyError("No project found")
        return p

    def _with(self, q: dict, f):
        p = self._open(q)
        try:
            return f(p)
        finally:
            p.db.close()

    # ---- the shelf
    def books(self, q: dict) -> dict:
        out, kept = [], self._places()
        for path in Project.list_all():
            try:
                p = Project(path)
                try:
                    pages = p.pages()
                    front = next((x.key for x in pages if x.overrides.get("mode") == "cover"), pages[0].key if pages else None)
                    out.append({"name": p.name, "title": p.get_meta("title") or p.name.replace("_", " "), "author": PE.line(p.metadata()), "year": p.get_meta("year") or "",
                                "pages": len(pages), "front": front, "place": kept["books"].get(p.name)})
                finally:
                    p.db.close()
            except Exception:  # noqa: BLE001 - a book on a disk that is just being pulled: the others are shown
                swallowed("pocket.books")
        return {"books": [b for b in out if b["pages"]], "look": kept["look"]}

    def search(self, q: dict) -> list[dict]:
        from ..output.library import one_per_book, search
        rows = one_per_book(search(_one(q, "q")[:200], limit=60))
        return [{k: h.get(k) for k in ("project", "page", "index", "snippet")} for h in rows if h.get("page") != "note"]

    # ---- one book
    def book(self, q: dict) -> dict:
        def look(p):
            made = {f.name[:-10] for f in os.scandir(p.root / "cache" / "render") if f.name.endswith("_color.jpg")} if (p.root / "cache" / "render").is_dir() else set()
            read = _ask("_p_read", p, ["read"])
            return {"name": p.name, "title": p.get_meta("title") or p.name.replace("_", " "), "place": self._places()["books"].get(p.name),
                    "pages": [{"key": r["key"], "label": r["label"], "pos": r["pos"], "geo": r["geo"] if r["key"] in made else None} for r in read["pages"]], "lang": read["lang"]}
        return self._with(q, look)

    @staticmethod
    def _page_of(p: Project, q: dict):
        key = _one(q, "k")
        pg = next((x for x in p.pages() if x.key == key), None) if KEY.fullmatch(key) else None
        if pg is None:
            raise KeyError("Page not found")
        return pg

    def page(self, q: dict) -> tuple[str, bytes]:
        """The finished page; before it is made the straightened one, before that the photo (of a page with something blacked out: only the finished one)."""
        from . import server as S

        def draw(p):
            pg = self._page_of(p, q)
            try:
                want = int(_one(q, "w") or 1200)
            except ValueError:
                want = 1200
            w = next((x for x in WIDTHS if x >= want), WIDTHS[-1])
            made, flat = p.root / "cache" / "render" / f"{pg.key}_color.jpg", p.root / "cache" / "processed" / f"{pg.key}_flat.jpg"
            if made.is_file():
                return S.resized_jpeg(made, w)
            if (pg.overrides or {}).get("redact"):
                raise KeyError("Image not found")
            if flat.is_file():
                return S.resized_jpeg(flat, w)
            size = 1200 if w > 360 else 360
            return S.side_thumb(p, pg.capture_id, pg.part, size) if pg.part in ("L", "R") else S.thumb_for(p, pg.capture_id, size)
        return "image/jpeg", self._with(q, draw)

    def text(self, q: dict) -> list[dict]:
        """The words of a page as paragraphs, to be set in the size the reader likes: [{t, k: body|heading|footnote}]."""
        from ..text import corrections as CO
        from ..text import ocr as O

        def read(p):
            pg = self._page_of(p, q)
            f = p.root / "cache" / "ocr" / f"{pg.key}.hocr"
            if not f.is_file():
                return []
            h = O.parse_hocr(f)
            O.apply_manual(h, CO.load(p)["pages"].get(pg.key, {}))
            pos = next(i for i, x in enumerate(p.pages(), 1) if x.key == pg.key)
            plain = lambda s: re.sub(r"\W+", "", s).casefold()                      # noqa: E731
            heads = {plain(r["text"]) for r in _ask("_p_outline", p, ["outline"]) if r.get("pos") == pos and not r["dropped"]}
            return [{"t": x["text"], "k": "heading" if plain(x["text"]) in heads else "footnote" if "foot" in x["kind"] else "body"}
                    for x in O.page_paragraphs(h) if x["kind"] != "running" and x["text"].strip()]
        return self._with(q, read)

    def contents(self, q: dict) -> list[dict]:
        return self._with(q, lambda p: [{"text": r["text"], "level": r["level"], "label": r.get("label") or "", "pos": r.get("pos")}
                                        for r in _ask("_p_outline", p, ["outline"]) if not r["dropped"]])

    def find(self, q: dict) -> list[dict]:
        return self._with(q, lambda p: _ask("_p_find", p, ["find"], {"q": [_one(q, "q")[:200]]}))

    def boxes(self, q: dict) -> dict:
        return self._with(q, lambda p: _ask("_p_find", p, ["hits"], {"q": [_one(q, "q")[:200]], "key": [self._page_of(p, q).key]}))

    # ---- where somebody stopped, and how they like to read
    @staticmethod
    def _file() -> Path:
        return config.SCANS_ROOT.expanduser() / PLACES

    def _places(self) -> dict:
        try:
            d = json.loads(self._file().read_text(encoding="utf-8"))
            return {"books": dict(d.get("books") or {}), "look": dict(d.get("look") or {})}
        except (OSError, ValueError, TypeError, AttributeError):
            return {"books": {}, "look": {}}

    def place(self, b: dict) -> dict:
        """{book, key, at} keeps the place in a book, {look: {text, night, size}} the way of reading."""
        with self.lock:
            d = self._places()
            if b.get("book"):
                def check(p):
                    key = self._page_of(p, {"k": [b.get("key")]}).key
                    d["books"][p.name] = {"key": key, "at": max(0, int(b.get("at") or 0)), "t": round(time.time())}
                self._with({"b": [b["book"]]}, check)
                d["books"] = dict(sorted(d["books"].items(), key=lambda kv: -kv[1].get("t", 0))[:KEPT])
            if isinstance(b.get("look"), dict):
                k = b["look"]
                d["look"] = {"text": bool(k.get("text")), "night": bool(k.get("night")), "size": min(34, max(13, int(k.get("size") or 19)))}
            tmp = self._file().with_suffix(".tmp")
            tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self._file())
        return {"ok": True}
