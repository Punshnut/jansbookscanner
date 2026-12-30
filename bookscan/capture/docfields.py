"""Reading what a letter, an invoice or a receipt says about itself: date, kind, sender, number, subject, totals, VAT, IBAN, due date.

The words and the number and date customs of a place come from a region (core/regions.py); this file only knows how to read. To read a new
kind of field, write a function `(ctx) -> value` and put it into EXTRACTORS (the result lands under that name in the fields, and in the index
of the documents); to read a new place, add a region file.

Nothing here is promised to be right: it is a start for a name and a list, to be looked at.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

AMOUNT = r"(\d{1,3}(?:[.' \u2019\u00a0]\d{3})*,\d{2}|\d{1,3}(?:,\d{3})*\.\d{2}|\d{1,3}(?:[' \u2019\u00a0]\d{3})*\.\d{2}|\d+[.,]\d{2})(?!\d)"
OTHER_CURRENCIES = {"EUR": ["€", "eur", "euro"], "USD": ["$", "usd"], "GBP": ["£", "gbp"], "CHF": ["chf"]}


def amount(text: str) -> float | None:
    """1.234,56 and 1,234.56 and 1'234.56 and 12.50 as numbers."""
    t = re.sub(r"[ '\u2019\u00a0]", "", text)
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    elif "," in t:
        t = t.replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


def clean_lines(text: str) -> list[str]:
    return [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines() if len(re.sub(r"[^A-Za-zÀ-ÖØ-öø-ÿ]", "", ln)) >= 3]


@dataclass
class Ctx:
    """What an extractor sees: the text, its lines, the region that fits best, the other regions, and what the earlier extractors found."""
    text: str
    lines: list[str]
    region: dict
    rid: str
    regions: dict
    extra_types: dict
    found: dict = field(default_factory=dict)
    single: bool = False                       # only one region is read: its currency is the default


def _has(low: str, word: str) -> bool:
    return re.search(rf"(?<![\wÀ-ÿ]){re.escape(word)}(?![\wÀ-ÿ])", low) is not None


# ---------------------------------------------------------------- the region that fits
def best_region(text: str, regions: dict) -> str:
    """The region whose words are found most often in the text (its types, total and VAT words, currency, small words of its language)."""
    low = text.lower()[:6000]
    words = set(re.findall(r"[a-zà-ÿ'.]+", low))
    best, top = next(iter(regions)), -1
    for rid, d in regions.items():
        score = 0
        for t in d["types"].values():
            score += 3 * sum(1 for w in t["words"] if _has(low, w))
        score += 2 * sum(1 for w in d.get("total_keys", []) + d.get("vat_keys", []) if _has(low, w))
        score += sum(1 for w in d.get("stopwords", []) if w in words)
        score += sum(1 for sym in sum(d.get("currencies", {}).values(), []) if sym in low and not sym.isalpha()) * 2
        score += 2 * sum(1 for m in d.get("months", {}) if len(m) > 3 and _has(low, m))
        if score > top:
            best, top = rid, score
    return best


# ---------------------------------------------------------------- the extractors
def x_date(c: Ctx) -> str:
    """The first date of the text as YYYY-MM-DD; numeric dates follow the order of the region (day first or month first)."""
    t = c.text[:4000]
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", t)
    if m:
        return m.group(0)
    months = {**{k: v for d in c.regions.values() for k, v in d.get("months", {}).items()}, **c.region.get("months", {})}
    best = None
    for m in re.finditer(r"\b(\d{1,2})[./](\d{1,2})[./](\d{4})\b", t):
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        day, mon = (b, a) if c.region.get("date_order") == "mdy" and a <= 12 else (a, b)
        if 1 <= mon <= 12 and 1 <= day <= 31:
            best = (m.start(), f"{y}-{mon:02d}-{day:02d}")
            break
    for m in re.finditer(r"\b(\d{1,2})\.?\s+([A-Za-zÀ-ÿ]+)\.?,?\s+(\d{4})\b", t):                       # 14 March 2025, 14. März 2025
        if m.group(2).lower() in months and 1 <= int(m.group(1)) <= 31 and (best is None or m.start() < best[0]):
            best = (m.start(), f"{m.group(3)}-{months[m.group(2).lower()]:02d}-{int(m.group(1)):02d}")
            break
    for m in re.finditer(r"\b([A-Za-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b", t):               # March 14, 2025
        if m.group(1).lower() in months and 1 <= int(m.group(2)) <= 31 and (best is None or m.start() < best[0]):
            best = (m.start(), f"{m.group(3)}-{months[m.group(1).lower()]:02d}-{int(m.group(2)):02d}")
            break
    return best[1] if best else ""


def x_due(c: Ctx) -> str:
    keys = c.region.get("due_keys", [])
    for ln in c.text.splitlines():
        low = ln.lower()
        if any(_has(low, k) for k in keys):
            got = x_date(Ctx(ln, [ln], c.region, c.rid, c.regions, c.extra_types))
            if got:
                return got
    return ""


def x_type(c: Ctx) -> str:
    """The kind of document. Your own words (setting doc_type_words) come first, then those of the region; also sets type_id."""
    for label, words in [*[(lab, [w]) for w, lab in c.extra_types.items()], *[(t["label"], t["words"]) for t in c.region["types"].values()]]:
        for ln in c.lines[:25]:
            if any(_has(ln.lower(), w) for w in words):
                c.found["type_id"] = next((tid for tid, t in c.region["types"].items() if t["label"] == label), "custom")
                return label
    return ""


def x_sender(c: Ctx) -> str:
    """The letterhead: the first of the top lines that is a name and no address, number, type word or contact line."""
    r = c.region
    addr = "|".join(re.escape(w) for w in r.get("address_words", []))
    contact = "|".join(re.escape(w) for w in r.get("contact_words", []))
    type_words = {w for t in r["types"].values() for w in t["words"]}
    kind = c.found.get("type", "").lower()
    for ln in c.lines[:8]:
        words = ln.split()
        low = ln.lower()
        if not 1 <= len(words) <= 6 or low in type_words or re.search(r"\d{4,}", ln) or "@" in ln or "www." in low:
            continue
        if addr and re.search(rf"(?:{addr})\s*\d", low) or contact and re.search(rf"(?<![\wÀ-ÿ])(?:{contact})(?![\wÀ-ÿ])", low):
            continue
        if kind and kind in low:
            continue
        return ln
    return ""


def x_number(c: Ctx) -> str:
    keys = "|".join(re.escape(k) for k in sorted(c.region.get("number_keys", []), key=len, reverse=True))
    if not keys:
        return ""
    m = re.search(rf"(?<![\wÀ-ÿ])(?:{keys})\.?\s*[:#]?\s*(?=[A-Z\-/]*\d)([A-Z0-9][A-Z0-9\-/]{{3,}})", c.text[:4000], re.I)
    return m.group(1) if m else ""


def x_subject(c: Ctx) -> str:
    keys = "|".join(re.escape(k) for k in c.region.get("subject_keys", []))
    m = re.search(rf"(?<![\wÀ-ÿ])(?:{keys})\s*:?\s*(.{{6,70}})", c.text[:4000], re.I) if keys else None
    return m.group(1).strip() if m else ""


def _currency(c: Ctx, near: str = "") -> str:
    """The currency of a line or, failing that, of the text: the symbols of the region first, then those of every region."""
    for scope in (near, c.text):
        low = scope.lower()
        order = [c.region.get("currencies", {})] + [d.get("currencies", {}) for d in c.regions.values()] + [OTHER_CURRENCIES]
        for table in order:
            for code, syms in table.items():
                if any((s in low) if not s.isalpha() else _has(low, s) for s in syms):
                    return code
    return c.region["currency"] if c.single else ""


def x_total(c: Ctx) -> str:
    """The line with the strongest total word (Gesamtbetrag before Summe before Betrag); the biggest amount on it, or on the line below."""
    r = c.region
    skip = [*r.get("net_keys", []), *r.get("vat_keys", []), *r.get("skip_total", []), "zwischensumme", "subtotal", "sous-total"]
    lines = c.text.splitlines()
    best = None
    for n, ln in enumerate(lines):
        low = ln.lower()
        if any(_has(low, k) for k in skip):
            continue
        for rank, key in enumerate(r["total_keys"]):
            if _has(low, key):
                nums = [v for v in (amount(x) for x in re.findall(AMOUNT, ln + " " + (lines[n + 1] if n + 1 < len(lines) else ""))) if v is not None]
                if nums and (best is None or rank < best[0] or (rank == best[0] and max(nums) > best[1])):
                    best = (rank, max(nums), ln)
                break
    if not best:
        return ""
    c.found["currency"] = _currency(c, best[2])
    return f"{best[1]:.2f}"


def x_net(c: Ctx) -> str:
    keys = c.region.get("net_keys", [])
    for ln in c.text.splitlines():
        if any(_has(ln.lower(), k) for k in keys):
            nums = [v for v in (amount(x) for x in re.findall(AMOUNT, ln)) if v is not None]
            if nums:
                return f"{nums[-1]:.2f}"
    return ""


def x_vat(c: Ctx) -> str:
    keys = c.region.get("vat_keys", [])
    for ln in c.text.splitlines():
        if any(_has(ln.lower(), k) for k in keys):
            nums = [v for v in (amount(x) for x in re.findall(AMOUNT, ln)) if v is not None]
            if nums:
                rate = re.search(r"(\d{1,2}(?:[.,]\d)?)\s*%", ln)
                c.found["vat_rate"] = rate.group(1).replace(",", ".") if rate else ""
                return f"{nums[-1]:.2f}"
    return ""


def x_iban(c: Ctx) -> str:
    """An IBAN with a correct check number (so a misread one is not taken)."""
    for m in re.finditer(r"\b([A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,3})?)\b", c.text):
        raw = m.group(1).replace(" ", "")
        if 15 <= len(raw) <= 34:
            num = "".join(str(int(ch, 36)) for ch in raw[4:] + raw[:4])
            if int(num) % 97 == 1:
                return raw
    return ""


# the order matters: the type is known before the sender is picked, the total before its currency is used
EXTRACTORS = {"date": x_date, "due": x_due, "type": x_type, "sender": x_sender, "number": x_number, "subject": x_subject, "total": x_total, "net": x_net, "vat": x_vat, "iban": x_iban}
COLUMNS = ("date", "due", "type", "sender", "number", "total", "currency", "net", "vat", "vat_rate", "iban", "region", "check")


def read(text: str, regions: dict, extra_types: dict | None = None) -> dict:
    """The fields of one document. `regions` is what the project reads (core.regions.active); with several the best fit is taken."""
    rid = best_region(text, regions)
    ctx = Ctx(text, clean_lines(text)[:40], regions[rid], rid, regions, extra_types or {}, single=len(regions) == 1)
    out = {k: "" for k in (*EXTRACTORS, "currency", "vat_rate", "type_id")}
    for name, fn in EXTRACTORS.items():
        ctx.found[name] = out[name] = fn(ctx) or ""
        for k in ("currency", "vat_rate", "type_id"):
            if k in ctx.found:
                out[k] = ctx.found[k]
    out["region"] = rid
    return out


def check_sums(f: dict, rates: list[float] | None = None) -> str:
    """Does the total fit net and VAT? "ok", or what differs; "" when there is nothing to compare. With `rates` (the usual ones of the region) a rate
    that is not among them is said, since it is more often a misreading than a new tax."""
    try:
        total = float(f["total"]) if f.get("total") else None
        net = float(f["net"]) if f.get("net") else None
        vat = float(f["vat"]) if f.get("vat") else None
        rate = float(f["vat_rate"]) if f.get("vat_rate") else None
    except ValueError:
        return ""
    if total is None:
        return ""
    got = ""
    if net is not None and vat is not None:
        got = "ok" if abs(net + vat - total) <= 0.02 else f"differs: net {net:.2f} + VAT {vat:.2f} = {net + vat:.2f}, total {total:.2f}"
    elif net is not None and rate is not None:
        want = net * (1 + rate / 100)
        got = "ok" if abs(want - total) <= max(0.05, 0.002 * total) else f"differs: net {net:.2f} + {rate:g} % = {want:.2f}, total {total:.2f}"
    elif vat is not None and rate:
        want = vat * 100 / rate + vat
        got = "ok" if abs(want - total) <= max(0.1, 0.003 * total) else f"differs: VAT {vat:.2f} at {rate:g} % points to {want:.2f}, total {total:.2f}"
    if got == "ok" and rate is not None and rates and not any(abs(rate - r) < 0.05 for r in rates):
        return f"unusual rate: {rate:g} % is not a usual VAT rate here"
    return got
