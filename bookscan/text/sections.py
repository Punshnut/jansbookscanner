"""The section numbers of a contents list ("3.8.2") as a sequence: every number follows from the one before and leads to the one after. What the reading made of
them ("6.43" for 6.4.3, "73" for 7.3, "7" for 6.7) is mended where the sequence allows one number only; several lines that ran into one entry are told apart."""
from __future__ import annotations

import difflib
import re

NUMBER = re.compile(r"^(\d{1,3}|[A-Z])((?:\.\d{1,3})*)\.?$")            # 4 / 4.1.2 / A.5.1
LEAD = re.compile(r"^(?P<num>(?:\d{1,3}|[A-Z])(?:\.\d{1,3})*\.?)\s+(?P<rest>\S.*)$")
DOTTED = r"(?:\d{1,2}|[A-Z])(?:\.\d{1,2}){1,3}"
INSIDE = re.compile(rf"\s+(?={DOTTED}\.?\s+[^\W\d_a-zß])")               # a section number in the middle of a title, a capital after it
NOISE = re.compile(rf"^(?:[^\W\d_]{{1,3}}\s+){{1,2}}(?={DOTTED}\.?\s+\S)")      # "We 1.1 Introduction": the ornament or the thumb mark before the number
LOOSE = re.compile(r"^[\dA-Z][\d.A-Za-z|]{0,6}$")                        # a word that may be a misread number


def value(text: str) -> tuple | None:
    """"4.1.2" -> (4, 1, 2); "A.5" -> ("A", 5)."""
    m = NUMBER.match(text)
    if not m:
        return None
    first = int(m.group(1)) if m.group(1).isdigit() else m.group(1)
    return (first, *(int(x) for x in m.group(2).split(".")[1:]))


def written(v: tuple) -> str:
    return ".".join(map(str, v))


def _up(x):
    return x + 1 if isinstance(x, int) else chr(ord(x) + 1)


def after(v: tuple) -> set[tuple]:
    """What may follow a number: its first subsection, the next of its kind, the next of every level above it."""
    return {(*v, 1)} | {(*v[:i], _up(v[i])) for i in range(len(v))} | ({("A",)} if isinstance(v[0], int) else set())


def numbered(titles: list[str]) -> bool:
    """Does this list number its sections (at least four dotted numbers, and a third of the entries)? Only then anything is mended."""
    n = sum(bool(re.match(rf"^{DOTTED}\.?\s", t)) for t in titles)
    return n >= 4 and n >= len(titles) / 3


def split(title: str, before: tuple | None = None) -> list[str]:
    """The titles of an entry into which several lines ran: "1.1.1 First 1.1.2 Second" -> both. A number read twice stands once.
    `before`: the number of the entry before; it vouches for the second part where the number of the first is misread ("211.3 First 7.2 Second" after 7)."""
    between = {n for c in after(before) for n in after(c)} if before else set()
    title = NOISE.sub("", title)
    title = re.sub(rf"^({DOTTED})(\s+\1)+(?=\s)", r"\1", title)
    title = re.sub(r"\b([^\W\d_][\w-]{4,})\s+\1\b", r"\1", title)
    parts = [p.strip() for p in INSIDE.split(title)]
    if len(parts) < 2:
        return [title]
    out = [parts[0]]
    for p in parts[1:]:
        a, b = LEAD.match(out[-1]), LEAD.match(p)
        va, vb = (value(m["num"]) if m else None for m in (a, b))
        if vb and (va is None or vb in after(va) or (len(out) == 1 and va not in after(before or (0,)) and vb in between)):             # (a reference inside a title, "Addendum to 3.2 Tables", does not follow)
            if va is None and len(out) == 1 and not re.search(r"[^\W\d_]{4,}", out[0]):
                out[0] = p
            else:
                out.append(p)
        else:
            out[-1] += " " + p
    return out


def mend(titles: list[str]) -> list[str]:
    """The titles with section numbers that follow one another. Nothing is changed unless both neighbours, or the figures themselves, name one number only."""
    if not numbered(titles):
        return titles
    out, split_ = list(titles), []
    for t in titles:
        m = LEAD.match(t)
        first = t.split()[0] if t.split() else ""
        if m and value(m["num"]):
            split_.append((m["num"].rstrip("."), value(m["num"]), m["rest"]))
        elif len(t.split()) > 1 and LOOSE.match(first) and (re.search(r"[\d.]", first) or len(first) <= 2 and set(first) <= set("BIlOSZi|")):
            split_.append((first, None, t.split(None, 1)[1]))         # stands where a number stands, is none
        else:
            split_.append(("", None, t))
    vals = [v for _, v, _ in split_]

    def fits(i: int) -> bool:
        """Does the number of entry i belong here: it follows the one before, or the one after follows it."""
        v = vals[i]
        before = next((x for x in reversed(vals[max(0, i - 2):i]) if x), None)
        behind = next((x for x in vals[i + 1:i + 3] if x), None)
        return bool(v) and ((before is not None and v in after(before)) or (before is None and behind is not None and behind in after(v)))

    for i, (raw, v, rest) in enumerate(split_):
        prev, nxt = (vals[i - 1] if i else None), (vals[i + 1] if i + 1 < len(vals) else None)
        if prev is None:
            continue
        if v and v in after(prev):
            tail = [c for c in after(prev) if nxt and nxt in after(c) and written(c).endswith("." + raw)]      # "6.6, 7, 6.8": the front of 6.7 was not read
            if nxt in after(v) or len(tail) != 1:
                continue
            vals[i] = tail[0]
            out[i] = f"{written(tail[0])} {rest}"
            continue
        figures = re.sub(r"\W", "", raw)
        same = [c for c in after(prev) if figures and written(c).replace(".", "") == figures]
        both = [c for c in after(prev) if nxt and nxt in after(c)]
        if len(same) == 1:                                            # "6.43", "73": the figures are right, the stops are not
            new = same[0]
        elif both and not (v and fits(i) and v not in both):
            if not raw:                                               # the number was not read at all (a large one beside the title of a chapter): only a gap with one filling
                gap = [c for c in both if len(c) == min(map(len, both))] if nxt and len(nxt) > 1 and nxt[:-1] not in (prev, prev[:-1]) else [c for c in both if len(c) == len(prev)]
                if len(gap) != 1 or prev in ((*nxt[:-1], nxt[-1]),) or nxt in after(prev):
                    continue
                new = gap[0]
            else:
                if nxt in after(prev) and v is None:                  # nothing is missing between the two
                    continue
                alike = sorted(((difflib.SequenceMatcher(None, written(c), raw).ratio() + (0.3 if len(c) == raw.count(".") + 1 else 0) + (0.1 if len(c) == len(prev) else 0), c)
                                for c in both), key=lambda x: -x[0])
                if nxt in after(prev) and v and alike[0][0] < 0.5:
                    continue
                new = alike[0][1]
        else:
            continue
        vals[i] = new
        out[i] = f"{written(new)} {rest}"
    return out
