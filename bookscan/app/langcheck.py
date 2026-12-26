"""jbs lang check: how complete are the interface translations (web/lang/*.json) compared with English."""
from __future__ import annotations

import json
import re
from pathlib import Path

from ..core import languages as LG

LANG = LG.LANG_DIR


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


def check(folder: Path | None = None) -> dict[str, dict]:
    """{code: {"missing", "extra", "same_as_english", "total", "own", "inherited", "base"}} for every language but English. A language with a base
    is read as the base's texts with its own on top: what the base has counts as there, and is told apart as "inherited"."""
    folder = folder or LANG
    en = _flat(json.loads((folder / "en.json").read_text(encoding="utf-8")))
    out = {}
    for f in sorted(folder.glob("*.json")):
        if f.stem == "en":
            continue
        own = _flat(json.loads(f.read_text(encoding="utf-8")))
        d = _flat(LG.merged(f.stem, folder))
        out[f.stem] = {"missing": sorted(set(en) - set(d)), "extra": sorted(k for k in set(own) - set(en) if not k.startswith("_meta.")),
                       "same_as_english": sum(1 for k in own if k in en and own[k] == en[k] and len(str(own[k])) > 3), "total": len(en),
                       "own": sum(1 for k in own if k in en), "inherited": sum(1 for k in d if k in en and k not in own),
                       "base": (LG.read(f.stem, folder).get("_meta") or {}).get("base") or ""}
    return out


def placeholders(text: str) -> list[str]:
    """The variable parts of a text ({n}, {pct:.0f}, $1), sorted: a translation must keep exactly these."""
    return sorted(re.findall(r"\{\w+(?::[^}]*)?\}|\$\d", str(text)))


def broken(folder: Path | None = None) -> dict[str, list[str]]:
    """Texts whose placeholders differ from the English ones (a translation that lost or renamed one)."""
    folder = folder or LANG
    en = _flat(json.loads((folder / "en.json").read_text(encoding="utf-8")))
    out = {}
    for f in sorted(folder.glob("*.json")):
        if f.stem == "en":
            continue
        d = _flat(json.loads(f.read_text(encoding="utf-8")))
        bad = [k for k, v in d.items() if k in en and not k.startswith("_meta.") and placeholders(v) != placeholders(en[k]) and not k.split(".")[0] == "patterns"]
        if bad:
            out[f.stem] = bad
    return out


def too_long(folder: Path | None = None, factor: float = 1.8, slack: int = 12) -> dict[str, list[str]]:
    """Short texts (buttons, labels) that run much longer than the English one: they may overflow. Not an error, a list to look at."""
    folder = folder or LANG
    en = json.loads((folder / "en.json").read_text(encoding="utf-8")).get("ui", {})
    out = {}
    for f in sorted(folder.glob("*.json")):
        if f.stem == "en":
            continue
        ui = json.loads(f.read_text(encoding="utf-8")).get("ui", {})
        bad = [k for k, v in ui.items() if k in en and len(k) <= 30 and len(str(v)) > factor * len(k) + slack]
        if bad:
            out[f.stem] = bad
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


def new(code: str, name: str = "", base: str = "", copy_from: str = "", speech: str = "", folder: Path | None = None) -> Path:
    """Starts a language file. With `base` it holds only its _meta (everything else is inherited); with `copy_from` it starts as a copy of
    that language (to be translated over); else as a copy of English. Never overwrites."""
    folder = folder or LANG
    dest = folder / f"{code}.json"
    if dest.exists():
        raise FileExistsError(f"{dest.name} exists already")
    if not re.fullmatch(r"[a-z]{2,3}(-[A-Za-z0-9]{2,4})?", code):
        raise ValueError("The language code looks like fr, pt-BR or zh-Hans")
    if base and not (folder / f"{base}.json").is_file():
        raise ValueError(f"The base {base} does not exist")
    src = json.loads((folder / f"{copy_from or 'en'}.json").read_text(encoding="utf-8")) if not base else {"_meta": {}}
    meta = {"name": name or code, "speech": speech or src.get("_meta", {}).get("speech", "en-US"), "beta": True, "authors": ["jansbookscanner"]}
    if base:
        meta["base"] = base
    for k in ("dir",):
        if src.get("_meta", {}).get(k):
            meta[k] = src["_meta"][k]
    out = {"_meta": meta, **{sec: ({} if base else src.get(sec, {})) for sec in SECTIONS[1:]}}
    dest.write_text(canonical(out), encoding="utf-8")
    return dest


def fork(code: str, folder: Path | None = None) -> Path:
    """Makes a language with a base independent: the inherited texts are written into its own file and the base is let go."""
    folder = folder or LANG
    meta = LG.read(code, folder).get("_meta") or {}
    if not meta.get("base"):
        raise ValueError(f"{code} has no base")
    full = LG.merged(code, folder)
    full["_meta"] = {k: v for k, v in meta.items() if k != "base"}
    dest = folder / f"{code}.json"
    dest.write_text(canonical(full), encoding="utf-8")
    return dest


def show(code: str, folder: Path | None = None) -> list[tuple[str, str, str]]:
    """[(mark, English text, translation)] of the whole table: own / inherited / missing, to read a language through in one piece."""
    folder = folder or LANG
    en = json.loads((folder / "en.json").read_text(encoding="utf-8")).get("ui", {})
    own = LG.read(code, folder).get("ui", {})
    full = LG.merged(code, folder).get("ui", {})
    return [("own" if k in own else "inherited" if k in full else "missing", k, full.get(k, "")) for k in en]
