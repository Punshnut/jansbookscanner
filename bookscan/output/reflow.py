"""The reflowed PDF: the text of the book set anew (fpdf2, Libertinus, hyphenation), either as pages of a format of your choice or as one long page per
chapter. Page numbers, the table of contents and the references in the text ("see page 47") follow the NEW pages: the book is laid out, the places
of the old printed pages, headings and figures are noted, the references are rewritten to them and the book is laid out again until the numbers
no longer move (usually two passes).

model (a list of blocks, see `build_model`): {"t": "h", level, text, anchor, marks}, {"t": "p", text, marks}, {"t": "fig", path, caption, marks},
{"t": "note", text, marks}, {"t": "toc"}, {"t": "cover", path}; marks = [(char offset, printed page label)]."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from ..core import codeversion as CV
from ..core import fonts
from ..core import persons as PE
from ..text import refs as RF

FORMATS = {"a4": (210, 297), "a5": (148, 210), "a6": (105, 148), "b5": (176, 250), "b6": (125, 176), "letter": (216, 279), "pocket": (110, 178), "screen": (120, 213)}
SIZE_PT = 10.5
LATIN1 = {"\u2013": "-", "\u2014": "-", "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2026": "...", "\u2022": "*"}


@dataclass
class Opts:
    mode: str = "pages"                 # pages | long
    format: str = "a5"                  # a name of FORMATS or "WxH" in mm
    margin: float = 16.0                # mm: top, outer, bottom; the inner margin is a little wider
    size: float = SIZE_PT
    leading: float = 1.32
    justify: bool = True
    hyphenate: bool = True
    indent: float = 4.5
    chapter_new_page: bool = True
    marks: bool = True                  # the old printed page in the margin
    lang: str = "de"
    long_width: float = 120.0
    title: str = ""
    author: str = ""
    max_passes: int = 5
    optimal: bool = True                # break the lines of a paragraph as a whole (Knuth and Plass), not line by line

    def page_size(self) -> tuple[float, float]:
        if self.mode == "long":
            return (self.long_width, 297.0)
        if "x" in self.format.lower():
            w, h = (float(v) for v in self.format.lower().split("x", 1))
            return (w, h)
        return FORMATS.get(self.format.lower(), FORMATS["a5"])


@dataclass
class Layout:
    pages: list[dict] = field(default_factory=list)       # {"no", "size": (w, h), "items": [...], "chapter": bool}
    label_page: dict[str, int] = field(default_factory=dict)
    anchors: dict[str, int] = field(default_factory=dict)
    sections: dict[str, int] = field(default_factory=dict)
    figures: dict[str, int] = field(default_factory=dict)
    changes: list[dict] = field(default_factory=list)


def _clean(text: str, core: bool) -> str:
    if not core:
        return text
    t = "".join(LATIN1.get(c, c) for c in text)
    return t.encode("latin-1", "replace").decode("latin-1")


class Fonts:
    """The fonts of one document and the width of a text in them."""

    def __init__(self):
        from fpdf import FPDF
        self.pdf = FPDF(unit="mm")
        self.core = fonts.find("serif") is None
        self.cache: dict = {}
        if self.core:
            self.names = {"serif": "Times", "sans": "Helvetica"}
        else:
            self.names = {"serif": "Serif", "sans": "Sans"}
            for fam, key in (("serif", "Serif"), ("sans", "Sans")):
                for style in ("", "I", "B", "BI"):
                    f = fonts.find(fam, style)
                    if f is not None:
                        self.pdf.add_font(key, style, str(f))

    def register(self, pdf) -> None:
        if self.core:
            return
        for fam, key in (("serif", "Serif"), ("sans", "Sans")):
            for style in ("", "I", "B", "BI"):
                f = fonts.find(fam, style)
                if f is not None:
                    pdf.add_font(key, style, str(f))

    def width(self, text: str, size: float, family: str = "serif", style: str = "") -> float:
        key = (text, size, family, style)
        w = self.cache.get(key)
        if w is None:
            self.pdf.set_font(self.names[family], style if not (self.core and family == "sans" and style == "I") else "I", size)
            w = self.cache[key] = self.pdf.get_string_width(_clean(text, self.core))
        return w


class Breaks:
    """Where paragraphs were broken before, so that a book in which one page changed is not broken anew as a whole. Only the numbers of the break
    places are kept, under a mark of the paragraph; never its words. Short paragraphs, whose words could be guessed from the mark, are not kept in the file."""
    LONG = 12                                            # words

    def __init__(self, file: Path | None = None, code: str = ""):
        self.file, self.code, self.old, self.used = file, code, {}, {}
        try:
            d = json.loads(file.read_text(encoding="utf-8")) if file else {}
            self.old = d["cuts"] if d.get("code") == code else {}
        except (OSError, ValueError, KeyError, AttributeError):
            pass

    @staticmethod
    def mark(*parts) -> str:
        return hashlib.sha1(repr(parts).encode()).hexdigest()

    def get(self, mark: str) -> list | None:
        kept = self.used.get(mark)
        return kept[1] if kept else self.old.get(mark)

    def put(self, mark: str, cuts: list, words: int) -> None:
        self.used[mark] = (words, cuts)

    def save(self) -> None:
        if self.file:
            try:
                self.file.write_text(json.dumps({"code": self.code, "cuts": {m: c for m, (n, c) in self.used.items() if n >= self.LONG}}), encoding="utf-8")
            except OSError:
                pass                                     # only a memory: the next time the breaks are found again


def _hyphenator(lang: str):
    try:
        import pyphen
        code = {"de": "de_DE", "en": "en_GB", "es": "es", "fr": "fr", "ga": "ga"}.get((lang or "de")[:2].lower())
        return pyphen.Pyphen(lang=code) if code else None
    except Exception:  # noqa: BLE001 - no hyphenation without the package
        return None


def _words(text: str) -> list[tuple[int, int, str]]:
    return [(m.start(), m.end(), m.group()) for m in re.finditer(r"\S+", text)]


class Setter:
    """Lays out blocks onto pages."""

    def __init__(self, o: Opts, F: Fonts, mapping: RF.Mapping | None = None, known: set[str] | None = None, lo: int | None = None, hi: int | None = None, breaks: Breaks | None = None):
        self.o, self.F, self.map = o, F, mapping
        self.breaks = breaks if breaks is not None else Breaks()
        self.known, self.lo, self.hi = known, lo, hi
        self.hy = _hyphenator(o.lang) if o.hyphenate else None
        self.L = Layout()
        self.W, self.H = o.page_size()
        self.lead = o.size * o.leading * 0.3528                      # mm per line
        self.y = 0.0
        self.page: dict | None = None
        self.long = o.mode == "long"
        self.first_in_chapter = True
        self.reserve = 0.0                                            # the height at the foot of the open page that footnotes took

    # ---- pages
    def geometry(self) -> tuple[float, float, float]:
        """left edge of the text, width of the text, bottom limit - for the page that is open (the inner margin on the side of the spine)."""
        m = self.o.margin
        inner = m * 1.15
        odd = (self.page["no"] % 2 == 1) if not self.long else True
        left = inner if odd else m
        return left, self.W - inner - m, self.H - m - (0 if self.long else 6) - self.reserve

    def new_page(self, chapter: bool = False) -> None:
        self.reserve = 0.0
        self.page = {"no": len(self.L.pages) + 1, "size": (self.W, self.H), "items": [], "chapter": chapter}
        self.L.pages.append(self.page)
        self.y = self.o.margin + (self.o.size * 0.3528)

    def need(self, h: float) -> None:
        if self.page is None:
            self.new_page()
        if not self.long and self.y + h > self.geometry()[2] + 0.01:
            self.new_page()

    # ---- marks and anchors
    def note_marks(self, marks: list, y: float, lo: int = 0, hi: int = 1 << 30) -> None:
        for off, label in marks:
            if lo <= off < hi and label:
                self.L.label_page.setdefault(str(label), self.page["no"])
                if self.o.marks:
                    self.page["items"].append(("mark", str(label), y))

    # ---- blocks
    def heading(self, b: dict) -> None:
        level = b["level"]
        scale = {1: 1.7, 2: 1.35, 3: 1.15}.get(level, 1.05)
        size = self.o.size * scale
        lead = size * 0.3528 * 1.25
        if self.page is None or (level == 1 and (self.o.chapter_new_page or self.long) and self.page["items"]):
            self.new_page(chapter=level == 1)
        before = lead * (2.0 if level <= 2 else 1.1) if self.page["items"] else lead * 2.2
        left, w, _ = self.geometry()
        lines = self.wrap(b["text"], w, size, "serif", "B")
        self.need(before + lead * len(lines) + self.lead * 2.2)
        self.y += before if self.page["items"] else lead
        top = self.y
        for ln in lines:
            self.page["items"].append(("text", left, self.y, ln["text"], size, "serif", "B"))
            self.y += lead
        self.y += self.lead * 0.5
        self.note_marks(b.get("marks", []), top)
        a = b.get("anchor")
        if a:
            self.L.anchors[a] = self.page["no"]
            m = re.match(r"\s*(\d{1,2}(?:\.\d{1,2}){0,3})\.?\s", b["text"])
            if m:
                self.L.sections.setdefault(m.group(1), self.page["no"])
        self.page["items"].append(("outline", b["text"], level - 1, top - size * 0.3528))
        self.first_after_heading = True

    def wrap_optimal(self, words: list, width: float, size: float, family: str, style: str, first_indent: float) -> list[dict] | None:
        """The breaks of a whole paragraph chosen together: the lines that are stretched or squeezed least, with hyphens only where they help
        (Knuth and Plass). Break places: between words and inside words at the places of the hyphenation. None where no way through exists
        (a word wider than the line): the line-by-line breaking then does it."""
        F, sp = self.F, self.F.width(" ", size, family, style)
        # tokens: [(text, start, end, width)] per word; a break inside word k at p gives a head (+hyphen) and a tail
        marks = []                                   # break places: (word index, split position or None)
        for k, (start, end, wd) in enumerate(words):
            if self.hy is not None and len(wd) >= 6:
                for pos in sorted(self.hy.positions(wd.strip(".,;:!?()\"'"))):
                    if pos >= 2 and len(wd) - pos >= 2:
                        marks.append((k, pos))
            marks.append((k, None))                  # after the whole word
        widths = [F.width(wd, size, family, style) for _, _, wd in words]
        mark = Breaks.mark([wd for _, _, wd in words], [round(w, 4) for w in widths], round(sp, 4), round(width, 4), round(first_indent, 4), marks)
        known = self.breaks.get(mark)
        if known is not None:
            self.breaks.put(mark, known, len(words))
            return self._lines([(a, b, self._line_of(marks, words, widths, a, b, size, family, style, sp)) for a, b in known], len(marks), width, first_indent)
        INF = float("inf")
        best = [INF] * (len(marks) + 1)
        prev = [0] * (len(marks) + 1)
        best[0] = 0.0
        # index b in 1..len(marks) is "the line ends at marks[b-1]"
        cache: dict = {}
        for a in range(len(marks) + 1):
            if best[a] == INF:
                continue
            for b in range(a + 1, len(marks) + 1):
                avail = width - (first_indent if a == 0 else 0.0)
                key = (a, b)
                kb, pb = marks[b - 1]
                parts_wsum = cache.get(key)
                if parts_wsum is None:
                    parts_wsum = self._line_of(marks, words, widths, a, b, size, family, style, sp)
                    cache[key] = parts_wsum
                if parts_wsum is None:
                    continue
                parts, wsum, gaps = parts_wsum
                if wsum > avail + 0.001:                    # a line is only ever stretched here, never squeezed
                    break
                last = b == len(marks)
                if last:
                    cost = 0.0 if wsum <= avail else INF
                else:
                    stretch = max(1e-6, gaps * sp * 0.9)
                    r = (avail - wsum) / stretch
                    cost = (100 * abs(r) ** 3 + 10) ** 2 + (2500 if pb is not None else 0) + (0 if gaps else 4e4)
                if best[a] + cost < best[b]:
                    best[b], prev[b] = best[a] + cost, a
        end = len(marks)
        if best[end] == INF:
            return None
        cuts = []
        while end:
            cuts.append((prev[end], end))
            end = prev[end]
        cuts.reverse()
        self.breaks.put(mark, cuts, len(words))
        return self._lines([(a, b, cache[(a, b)]) for a, b in cuts], len(marks), width, first_indent)

    @staticmethod
    def _lines(cut: list, end: int, width: float, first_indent: float) -> list[dict]:
        """The lines of a paragraph from its breaks: [(from, to, (parts, width, gaps))]."""
        lines = []
        for a, b, (parts, wsum, _) in cut:
            first = a == 0
            lines.append({"parts": parts, "width": wsum, "avail": width - (first_indent if first else 0.0), "indent": first_indent if first else 0.0, "last": b == end})
        for ln in lines:
            ln["text"] = " ".join(p[0] for p in ln["parts"])
        return lines

    def _line_of(self, marks: list, words: list, widths: list, a: int, b: int, size: float, family: str, style: str, sp: float):
        """Parts, width and number of gaps of the line that starts after break a-1 and ends at break b-1 (see wrap_optimal)."""
        F = self.F
        ka, pa = marks[a - 1] if a else (0, None)
        kb, pb = marks[b - 1]
        parts = []
        if a and pa is not None:
            st, en, wd = words[ka]
            if kb == ka and pb is not None:
                t = wd[pa:pb] + "-"
                parts = [(t, st + pa, st + pb, F.width(t, size, family, style))]
            elif kb == ka:
                t = wd[pa:]
                parts = [(t, st + pa, en, F.width(t, size, family, style))]
            else:
                t = wd[pa:]
                parts.append((t, st + pa, en, F.width(t, size, family, style)))
                for k in range(ka + 1, kb if pb is not None else kb + 1):
                    st2, en2, wd2 = words[k]
                    parts.append((wd2, st2, en2, widths[k]))
                if pb is not None:
                    st2, en2, wd2 = words[kb]
                    t = wd2[:pb] + "-"
                    parts.append((t, st2, st2 + pb, F.width(t, size, family, style)))
        else:
            first = 0 if a == 0 else ka + 1
            for k in range(first, kb if pb is not None else kb + 1):
                st2, en2, wd2 = words[k]
                parts.append((wd2, st2, en2, widths[k]))
            if pb is not None:
                st2, en2, wd2 = words[kb]
                t = wd2[:pb] + "-"
                parts.append((t, st2, st2 + pb, F.width(t, size, family, style)))
        if not parts:
            return None
        return parts, sum(p[3] for p in parts) + sp * (len(parts) - 1), len(parts) - 1

    def wrap(self, text: str, width: float, size: float, family: str = "serif", style: str = "", first_indent: float = 0.0, links: list | None = None) -> list[dict]:
        """Lines of {words: [(x offset, text, start, end)], text, last}: greedy breaking with hyphenation and justification."""
        words = _words(text)
        if self.o.optimal and self.o.justify and words and len(words) <= 400:
            got = self.wrap_optimal(words, width, size, family, style, first_indent)
            if got:
                return got
        sp = self.F.width(" ", size, family, style)
        lines, cur, cur_w, avail = [], [], 0.0, width - first_indent
        indent = first_indent

        def flush(last: bool):
            nonlocal cur, cur_w, avail, indent
            if not cur:
                return
            lines.append({"parts": cur, "width": cur_w, "avail": avail, "indent": indent, "last": last})
            cur, cur_w, avail, indent = [], 0.0, width, 0.0

        for start, end, wd in words:
            ww = self.F.width(wd, size, family, style)
            if cur and cur_w + sp + ww > avail + 0.001:
                done = False
                if self.hy is not None and len(wd) >= 6:
                    for pos in sorted(self.hy.positions(wd.strip(".,;:!?()\"'")), reverse=True):
                        if pos < 2 or len(wd) - pos < 2:
                            continue
                        head = wd[:pos] + "-"
                        hw = self.F.width(head, size, family, style)
                        if cur_w + sp + hw <= avail + 0.001:
                            cur.append((head, start, start + pos, hw))
                            cur_w += sp + hw
                            flush(False)
                            start, wd, ww = start + pos, wd[pos:], self.F.width(wd[pos:], size, family, style)
                            done = True
                            break
                if not done or (cur and cur_w + sp + ww > avail + 0.001):
                    flush(False)
            cur.append((wd, start, end, ww))
            cur_w += (sp if len(cur) > 1 else 0) + ww
        flush(True)
        for ln in lines:
            ln["text"] = " ".join(p[0] for p in ln["parts"])
        return lines

    def place_lines(self, lines: list[dict], left: float, size: float, family: str, style: str, indent_first: bool, marks: list, links: list, sp: float, first_chunk: bool) -> None:
        for k, ln in enumerate(lines):
            x = left + (ln["indent"] if k == 0 and first_chunk else 0.0) if indent_first else left
            n = len(ln["parts"])
            gap = sp
            if self.o.justify and not ln["last"] and n > 1:
                gap = (ln["avail"] - sum(p[3] for p in ln["parts"])) / (n - 1)
            cx = x
            for text, s0, s1, ww in ln["parts"]:
                self.page["items"].append(("text", cx, self.y, text, size, family, style))
                for a, b, target in links:
                    if target is not None and s0 < b and s1 > a:
                        self.page["items"].append(("link", cx, self.y - size * 0.3528 * 0.85, ww, size * 0.3528 * 1.1, target))
                cx += ww + gap
            if ln["parts"]:
                self.note_marks(marks, self.y - size * 0.3528 * 0.3, ln["parts"][0][1], ln["parts"][-1][2] + 1)
            self.y += self.lead if size == self.o.size else size * self.o.leading * 0.3528

    def paragraph(self, b: dict, small: bool = False) -> None:
        o = self.o
        if self.long and self.page is not None and self.y > 4800:          # a PDF page is at most about 5 m high: a very long chapter goes on a second page
            self.new_page()
        size = o.size - (1.5 if small else 0)
        text, marks = b["text"], b.get("marks", [])
        links: list = []
        if self.map is not None and self.map.pages:
            if b.get("idx"):                                           # an entry of the index: its page numbers follow the new pages
                text, ch, links = RF.rewrite_index(text, self.map, self.known, self.lo, self.hi)
            else:
                text, ch, links = RF.rewrite(text, self.map, self.known, self.lo, self.hi, {k: set(v) for k, v in self.map.things.items()})
            self.L.changes += [{**c, "page": 0} for c in ch]
        if self.page is None:
            self.new_page()
        left, w, _ = self.geometry()
        sp = self.F.width(" ", size)
        indent = 0.0 if (small or getattr(self, "first_after_heading", False)) else o.indent
        self.first_after_heading = False
        lines = self.wrap(text, w, size, "serif", "", first_indent=indent)
        lead = self.lead if not small else size * o.leading * 0.3528
        i, first = 0, True
        if small:
            self.y += lead * 0.4
        while i < len(lines):
            left, w, bottom = self.geometry()
            room = len(lines) - i if self.long else int((bottom - self.y) / lead + 0.001)
            left_over = len(lines) - i
            if room >= left_over:
                take = left_over
            else:
                take = room
                if take < 2 or (left_over - take) < 2:
                    take = take - 1 if (left_over - take) < 2 and take > 2 else (0 if take < 2 else take)
            if take <= 0:
                self.new_page()
                continue
            self.y += 0 if i else 0
            self.place_lines(lines[i:i + take], left, size, "serif", "", True, marks, links, sp, first)
            i += take
            first = False
            if i < len(lines):
                self.new_page()
        self.y += lead * (0.15 if not small else 0.5)

    def footnote(self, b: dict) -> None:
        """A footnote stands at the foot of the page that is open, as small print (pages mode). Where it does not fit under what is set already,
        or in the long mode, it follows the text as a small paragraph."""
        if self.long or self.page is None:
            return self.paragraph(b, small=True)
        text = b["text"]
        links: list = []
        if self.map is not None and self.map.pages:
            text, ch, links = RF.rewrite(text, self.map, self.known, self.lo, self.hi, {k: set(v) for k, v in self.map.things.items()})
            self.L.changes += [{**c, "page": 0} for c in ch]
        size = self.o.size - 2.0
        left, w, bottom = self.geometry()
        lines = self.wrap(text, w, size, "serif", "")
        lead = size * self.o.leading * 0.3528
        gap = self.lead * 0.8 if not self.reserve else 0.0
        height = len(lines) * lead + gap
        if self.y + self.lead * 1.5 > bottom - height:                  # no room under the text: it goes inline
            return self.paragraph(b, small=True)
        top = bottom - height + gap
        for k, ln in enumerate(lines):
            self.page["items"].append(("text", left, top + (k + 1) * lead, ln["text"], size, "serif", ""))
        self.note_marks(b.get("marks", []), top)
        self.reserve += height

    def figure(self, b: dict) -> None:
        if self.page is None:
            self.new_page()
        left, w, bottom = self.geometry()
        path = b.get("path")
        cap_lines = self.wrap(b["caption"], w, self.o.size - 1.5, "sans") if b.get("caption") else []
        cap_h = len(cap_lines) * (self.o.size - 1.5) * self.o.leading * 0.3528
        top_y = self.y
        h = 0.0
        if path and Path(path).is_file():
            from PIL import Image
            with Image.open(path) as im:
                iw, ih = im.size
            tw = w
            th = tw * ih / max(1, iw)
            limit = (self.H - 2 * self.o.margin) * 0.62 if not self.long else 1e9
            if th > limit:
                th, tw = limit, limit * iw / max(1, ih)
            h = th
            self.need(h + cap_h + self.lead)
            left, w, bottom = self.geometry()
            self.y += self.lead * 0.5
            self.page["items"].append(("img", str(path), left + (w - tw) / 2, self.y, tw, th))
            self.y += th + self.lead * 0.4
        else:
            self.need(cap_h + self.lead)
        for ln in cap_lines:
            cx = left + (w - ln["width"]) / 2
            self.page["items"].append(("text", cx, self.y, ln["text"], self.o.size - 1.5, "sans", ""))
            self.y += (self.o.size - 1.5) * self.o.leading * 0.3528
        self.y += self.lead * 0.6
        self.note_marks(b.get("marks", []), top_y)
        if b.get("anchor"):
            self.L.anchors[b["anchor"]] = self.page["no"]
        m = re.search(r"(?:Abbildung|Abb\.|Figure|Fig\.|Figura)\s*(\d{1,2}(?:\.\d{1,2}){0,3})", b.get("caption", ""), re.I)
        if m:
            self.L.figures.setdefault(m.group(1), self.page["no"])

    def toc(self, entries: list[dict], title: str) -> None:
        if self.page is None or self.page["items"]:
            self.new_page(chapter=True)
        left, w, _ = self.geometry()
        size = self.o.size * 1.5
        self.y += size * 0.3528
        self.page["items"].append(("text", left, self.y, title, size, "serif", "B"))
        self.y += size * 0.3528 * 1.8
        for e in entries:
            indent = (e["level"] - 1) * 5.0
            n = (self.map_anchor(e["anchor"]) if self.map is not None else None)
            label = str(n) if n else "0"
            lw = self.F.width(label, self.o.size, "serif")
            text_w = w - indent - lw - 4
            lines = self.wrap(e["text"], text_w, self.o.size)
            self.need(self.lead * len(lines))
            left, w, _ = self.geometry()
            for k, ln in enumerate(lines):
                self.page["items"].append(("text", left + indent, self.y, ln["text"], self.o.size, "serif", "B" if e["level"] == 1 else ""))
                if k == len(lines) - 1:
                    tw = self.F.width(ln["text"], self.o.size, "serif", "B" if e["level"] == 1 else "")
                    dots_w = text_w - tw
                    n_dots = int(dots_w / max(0.1, self.F.width(" .", self.o.size, "serif")))
                    if n_dots > 2:
                        self.page["items"].append(("text", left + indent + tw + 1.5, self.y, " ." * n_dots, self.o.size, "serif", ""))
                    self.page["items"].append(("text", left + w - lw, self.y, label, self.o.size, "serif", ""))
                    if n:
                        self.page["items"].append(("link", left + indent, self.y - self.o.size * 0.3528 * 0.85, w - indent, self.o.size * 0.3528 * 1.2, n))
                self.y += self.lead
            self.y += self.lead * 0.15

    def map_anchor(self, anchor: str) -> int | None:
        return self.map.things.get("anchor", {}).get(anchor) if self.map else None

    def cover(self, b: dict) -> None:
        from PIL import Image
        with Image.open(b["path"]) as im:
            iw, ih = im.size
        self.page = {"no": len(self.L.pages) + 1, "size": (self.W, self.H), "items": [], "chapter": False, "cover": True}
        self.L.pages.append(self.page)
        s = min(self.W / iw, self.H / ih)
        self.page["items"].append(("img", b["path"], (self.W - iw * s) / 2, (self.H - ih * s) / 2, iw * s, ih * s))
        if b.get("label"):
            self.L.label_page.setdefault(str(b["label"]), self.page["no"])
        self.page = None

    def run(self, model: list[dict], toc_title: str) -> Layout:
        toc_entries = [{"level": b["level"], "text": b["text"], "anchor": b.get("anchor")} for b in model if b["t"] == "h" and b["level"] <= 2 and b.get("anchor")]
        for b in model:
            t = b["t"]
            if t == "cover":
                self.cover(b)
            elif t == "h":
                self.heading(b)
            elif t == "p":
                self.paragraph(b)
            elif t == "note":
                self.footnote(b)
            elif t == "fig":
                self.figure(b)
            elif t == "toc":
                self.toc(toc_entries, toc_title)
            elif t == "lof":
                self.toc([{"level": 1, "text": x["caption"], "anchor": x["anchor"]} for x in model if x["t"] == "fig" and x.get("anchor") and x.get("caption") and bool(_TABLE_CAPTION.match(x["caption"])) == bool(b.get("tables"))], b["title"])
        if self.long:
            self.finish_long()
        return self.L

    def finish_long(self) -> None:
        pass


def typeset(model: list[dict], o: Opts, toc_title: str = "Inhaltsverzeichnis", known: set[str] | None = None, breaks: Breaks | None = None) -> Layout:
    """Lay the model out until the places of pages, headings and figures stop moving; returns the last layout with its list of changed references."""
    F = Fonts()
    breaks = breaks if breaks is not None else Breaks()           # the second pass finds the breaks of the first
    nums = [int(x) for x in (known or []) if str(x).isdigit()]
    lo, hi = (min(nums), max(nums)) if nums else (None, None)
    mapping: RF.Mapping | None = None
    last_sig = None
    L = None
    for _ in range(o.max_passes):
        L = Setter(o, F, mapping, known, lo, hi, breaks).run(model, toc_title)
        sig = (tuple(sorted(L.label_page.items())), tuple(sorted(L.anchors.items())), tuple(sorted(L.sections.items())))
        if sig == last_sig:
            break
        last_sig = sig
        mapping = RF.Mapping(pages=dict(L.label_page), things={"section": dict(L.sections), "chapter": dict(L.sections), "figure": dict(L.figures), "anchor": dict(L.anchors)})
    return L


def render(L: Layout, o: Opts, out: Path, meta: dict | None = None) -> Path:
    """Write the layout as a PDF: text, pictures, links, bookmarks, page numbers, margin marks."""
    from fpdf import FPDF
    meta = meta or {}
    F = Fonts()
    pdf = FPDF(unit="mm")
    pdf.set_auto_page_break(False)
    pdf.set_compression(True)
    F.register(pdf)
    if o.title or meta.get("title"):
        pdf.set_title(o.title or meta.get("title"))
    if o.author or meta.get("author"):
        pdf.set_author(o.author or "; ".join(PE.of(meta)))
    pdf.set_creator("jansbookscanner")
    pdf.set_lang(o.lang)
    names = F.names
    for pg in L.pages:
        w, h = pg["size"]
        if o.mode == "long" and not pg.get("cover"):
            ys = [it[2] for it in pg["items"] if it[0] == "text"] + [it[3] + it[5] for it in pg["items"] if it[0] == "img"]
            h = max(ys or [50]) + o.margin
        pdf.add_page(format=(w, h))
        for it in pg["items"]:
            kind = it[0]
            if kind == "text":
                _, x, y, text, size, fam, style = it
                pdf.set_font(names[fam], style, size)
                pdf.text(x, y, _clean(text, F.core))
            elif kind == "img":
                _, path, x, y, iw, ih = it
                pdf.image(path, x=x, y=y, w=iw, h=ih)
            elif kind == "link":
                _, x, y, lw, lh, target = it
                lk = pdf.add_link()
                pdf.set_link(lk, page=int(target), y=o.margin if o.mode != "long" else 0)
                pdf.link(x, y, lw, lh, lk)
            elif kind == "mark":
                _, label, y = it
                pdf.set_font(names["sans"], "", o.size - 3.5)
                txt = _clean(f"[{'S.' if o.lang[:2] == 'de' else 'p.'} {label}]", F.core)
                left_page = pg["no"] % 2 == 0 and o.mode != "long"
                mw = pdf.get_string_width(txt)
                pdf.text(2.5 if left_page else w - mw - 2.5, y, txt) if o.margin >= mw + 5 else None
            elif kind == "outline":
                _, text, level, y = it
                pdf.start_section(_clean(text, F.core)[:120], level=level, strict=False)
        if not pg.get("cover") and o.mode != "long":
            pdf.set_font(names["sans"], "", o.size - 2)
            s = str(pg["no"])
            pdf.text((w - pdf.get_string_width(s)) / 2, h - o.margin * 0.55, s)
    pdf.output(str(out))
    return Path(out)


_TABLE_CAPTION = re.compile(r"^(tab\.|tabelle|table)\b", re.I)


def build_model(pg: list, covers: dict | None = None, toc: bool = True, lang_title: str = "", tables_title: str = "") -> list[dict]:
    """The text of the book as blocks. pg: [(printed page label, paragraphs)] as the full text has them (kinds: body, heading, figure, footnote, running);
    paragraphs that run across a page break are joined, with a mark where the old page began. covers: {"front": path, "back": path}."""
    blocks: list[dict] = []
    if covers and covers.get("front"):
        blocks.append({"t": "cover", "path": str(covers["front"]), "label": "Cover"})
    if toc:
        blocks.append({"t": "toc"})
    carry, pending, n_head, n_fig = None, None, 0, 0
    from ..text import register as RG
    index_level = 0                                       # the level of the heading of an index or register that is open (0: none)
    for label, paras in pg:
        if str(label or "").lower().startswith(("cover", "back", "spine")):
            continue
        pending = label
        for p in paras:
            kind = p["kind"]
            if kind == "running":
                continue
            mark = [(0, pending)] if pending else []
            if kind == "heading":
                n_head += 1
                if RG._norm(p["text"]) in RG.HEADINGS["index"]:
                    index_level = p["level"]
                elif index_level and p["level"] <= index_level:
                    index_level = 0
                blocks.append({"t": "h", "level": p["level"], "text": p["text"], "anchor": f"h{n_head}", "marks": mark})
                carry, pending = None, None
            elif kind == "figure":
                text = re.sub(r"^>\s*|\*\*", "", p["text"].split("\n")[0]).strip()
                n_fig += 1
                blocks.append({"t": "fig", "path": (p.get("obj_path") or None), "caption": text, "marks": mark, "anchor": f"f{n_fig}"})
                carry, pending = None, None
            elif kind == "footnote":
                blocks.append({"t": "note", "text": p["text"], "marks": mark})
                carry, pending = None, None
            else:
                t = p["text"]
                cont = not index_level and carry is not None and pending is not None and not p.get("indent") and (t[:1].islower() or t[:1].isdigit()) and not carry["text"].rstrip().endswith((".", "!", "?", ":"))
                if cont:
                    prev = carry["text"]
                    if re.search(r"[A-Za-zÄÖÜäöüß]{2,}[-\u00ac]$", prev):
                        carry["text"] = prev[:-1] + t
                        off = len(prev) - 1
                    else:
                        carry["text"] = prev + " " + t
                        off = len(prev) + 1
                    carry["marks"].append((off, pending))
                else:
                    carry = {"t": "p", "text": t, "marks": mark}
                    if index_level:
                        carry["idx"] = True
                    blocks.append(carry)
                pending = None
    caps = [b["caption"] for b in blocks if b["t"] == "fig" and b["caption"]]
    n_tab = sum(1 for c in caps if _TABLE_CAPTION.match(c))
    if lang_title and len(caps) - n_tab >= 3:             # a list of the pictures with their new pages
        blocks.append({"t": "lof", "title": lang_title, "tables": False})
    if tables_title and n_tab >= 3:                       # and one of the tables, when the book has some
        blocks.append({"t": "lof", "title": tables_title, "tables": True})
    if covers and covers.get("back"):
        blocks.append({"t": "cover", "path": str(covers["back"]), "label": "Back"})
    return blocks


def write(pg: list, out: Path, o: Opts, covers: dict | None = None, meta: dict | None = None, labels: set[str] | None = None, memory: Path | None = None) -> dict:
    """Model, layout (to a fixed point), PDF. Returns {path, pages, passes info, changes (the references that were rewritten or asked)}."""
    model = build_model(pg, covers, toc=any(p.get("kind") == "heading" for _, ps in pg for p in ps), lang_title="Abbildungsverzeichnis" if o.lang[:2] == "de" else "List of figures",
                        tables_title="Tabellenverzeichnis" if o.lang[:2] == "de" else "List of tables")
    known = labels if labels is not None else {str(l) for l, _ in pg if l}
    toc_title = "Inhaltsverzeichnis" if o.lang[:2] == "de" else "Contents"
    breaks = Breaks(memory, CV.version(Path(__file__), ["Setter"])) if memory else None
    L = typeset(model, o, toc_title, known, breaks)
    if breaks:
        breaks.save()
    render(L, o, out, meta)
    return {"path": out, "pages": len(L.pages), "changes": L.changes, "labels": len(L.label_page)}
