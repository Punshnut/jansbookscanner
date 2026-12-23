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


SECTIONS = ("_meta", "ui", "server", "patterns", "words", "issues", "reasons", "parts")


def canonical(d: dict) -> str:
    """The one way a language file is written: sections in a fixed order, the texts of a section sorted by their English key
    (so two files differ only in their values, and a new text lands at the same place in all of them), one space of indent."""
    out = {}
    for sec in [s for s in SECTIONS if s in d] + [s for s in d if s not in SECTIONS]:
        v = d[sec]
        if sec != "_meta" and isinstance(v, dict):
            v = dict(sorted(v.items(), key=lambda kv: (kv[0].casefold(), kv[0])))
        out[sec] = v
    return json.dumps(out, ensure_ascii=False, indent=1) + "\n"


def tidy(write: bool = False) -> list[str]:
    """Files that are not written in the canonical way (and, with write, rewrite them)."""
    off = []
    for f in sorted(LANG.glob("*.json")):
        text = f.read_text(encoding="utf-8")
        want = canonical(json.loads(text))
        if text != want:
            off.append(f.name)
            if write:
                f.write_text(want, encoding="utf-8")
    return off


def disagree() -> dict[str, list[str]]:
    """Texts that stand in the sections `ui` and `server` of a language must be translated the same way in both."""
    out = {}
    for f in sorted(LANG.glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        out[f.stem] = sorted(k for k in set(d.get("ui", {})) & set(d.get("server", {})) if d["ui"][k] != d["server"][k])
    return out
