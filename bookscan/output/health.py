"""The health card of a copy: six ratings (complete, in order, sharp, even, readable, clean) from what the checks found.
Each rating is ok, warn or bad; the card is as bad as its worst rating. Plain numbers in, so it can be tested and shown anywhere
(report, web UI)."""
from __future__ import annotations

ORDER = ("complete", "order", "sharp", "even", "readable", "clean")
CODES = {"order": ("pages_swapped", "folio_backwards", "folio_jump", "folio_duplicate"),
         "sharp": ("blurred_shot", "blurred_part", "soft_shot", "ocr_uncertain"),
         "clean": ("object_on_text", "finger_left", "fragments_left", "glare", "text_at_gutter", "text_compressed", "size_deviates")}


def rate(issues: list[dict], ev: dict | None, conf: float | None, n_pages: int, expected: int = 0) -> dict:
    """issues: findings as dicts (code, params); ev: V.evenness summary or None; conf: mean OCR confidence 0..1 or None.

    Thresholds live here: counts relative to the book length, the worst rating decides the overall one.
    """
    def count(codes):
        return sum(1 for i in issues if i.get("code") in codes)
    rows = []
    missing = sum(int((i.get("params") or {}).get("gap") or 0) for i in issues if i.get("code") == "page_missing")
    if expected:
        missing = max(missing, expected - n_pages - 2)            # the book is longer than what was scanned (two covers of slack)
    rows.append({"key": "complete", "level": "ok" if missing == 0 else "warn" if missing <= 2 else "bad", "value": missing})
    for key in ("order", "sharp"):
        n = count(CODES[key])
        rows.append({"key": key, "level": "ok" if n == 0 else "warn" if n <= 2 or n / max(n_pages, 1) < 0.05 else "bad", "value": n})
    if ev:
        spread = ev.get("brightness_spread") or 0
        shifts = count(("light_changed",))
        level = "bad" if spread >= 40 else "warn" if spread >= 20 or shifts else "ok"
        rows.append({"key": "even", "level": level, "value": spread, "extra": shifts})
    else:
        rows.append({"key": "even", "level": "none", "value": None})
    rows.append({"key": "readable", "level": "none" if conf is None else "ok" if conf >= 0.9 else "warn" if conf >= 0.8 else "bad",
                 "value": None if conf is None else round(conf * 100)})
    n = count(CODES["clean"])
    rows.append({"key": "clean", "level": "ok" if n == 0 else "warn" if n / max(n_pages, 1) < 0.05 else "bad", "value": n})
    seen = [r["level"] for r in rows if r["level"] != "none"]
    overall = "bad" if "bad" in seen else "warn" if "warn" in seen else "ok" if seen else "none"
    return {"overall": overall, "rows": rows, "pages": n_pages, "expected": expected}


TEXT = {"complete": "Complete", "order": "In order", "sharp": "Sharp", "even": "Even", "readable": "Readable", "clean": "Clean"}
MARK = {"ok": "ok", "warn": "check", "bad": "problem", "none": "not measured"}


def markdown(card: dict) -> list[str]:
    out = ["", "## Health of this copy", "", f"Overall: **{MARK[card['overall']]}**", ""]
    for r in card["rows"]:
        v = "" if r["value"] is None else f" ({r['value']}{' %' if r['key'] == 'readable' else ''})"
        out.append(f"- {TEXT[r['key']]}: {MARK[r['level']]}{v}")
    return out
