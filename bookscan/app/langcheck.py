"""jbs lang check: how complete are the interface translations (web/lang/*.json) compared with English."""
from __future__ import annotations

import json
from pathlib import Path

LANG = Path(__file__).resolve().parent.parent / "web" / "lang"


def _flat(d: dict, prefix: str = "") -> dict[str, str]:
    """Flatten a nested translation table into dotted keys (lists as key[i]), so languages compare key by key."""
    out = {}
    for k, v in d.items():
        if isinstance(v, dict):
            out.update(_flat(v, f"{prefix}{k}."))
        elif isinstance(v, list):
            out.update({f"{prefix}{k}[{i}]": x for i, x in enumerate(v)})
        else:
            out[f"{prefix}{k}"] = v
    return out


def check() -> dict[str, dict]:
    """{code: {"missing": [...], "extra": [...], "same_as_english": n, "total": n}} for every language but English."""
    en = _flat(json.loads((LANG / "en.json").read_text(encoding="utf-8")))
    out = {}
    for f in sorted(LANG.glob("*.json")):
        if f.stem == "en":
            continue
        d = _flat(json.loads(f.read_text(encoding="utf-8")))
        out[f.stem] = {"missing": sorted(set(en) - set(d)), "extra": sorted(k for k in set(d) - set(en) if not k.startswith("_meta.")),
                       "same_as_english": sum(1 for k in d if k in en and d[k] == en[k] and len(str(d[k])) > 3), "total": len(en)}
    return out
