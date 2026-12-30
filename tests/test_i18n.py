"""UI translations: en.json lists every text, other languages match it (no unknown keys, same placeholders).

Usage: .venv/bin/python -m tests.test_i18n     (needs `node` for the syntax check)
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "bookscan" / "web"
SRC = Path(__file__).resolve().parent.parent / "bookscan"
sys.path.insert(0, str(SRC.parent))


def placeholders(text: str) -> set[str]:
    return set(re.findall(r"\{(\w+)(?::\.\d f?)?".replace(" ", ""), text))


def main() -> int:
    """Check the language files against the texts used in the code."""
    bad = 0
    if not shutil.which("node"):
        print("SKIP  node not installed")
        return 0
    for js in sorted(f.name for f in WEB.glob("*.js")):
        r = subprocess.run(["node", "--check", str(WEB / js)], capture_output=True, text=True)
        print(("OK  " if r.returncode == 0 else "FAIL"), "syntax", js, r.stderr.strip()[:200])
        bad += r.returncode != 0
    from bookscan.output.verify import TEXT
    tables = {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in sorted((WEB / "lang").glob("*.json"))}
    en = tables["en"]

    # 1. en.json is the reference: it lists every text the program uses
    app = "".join(f.read_text() for f in sorted(WEB.glob("*.js")) if f.name not in ("i18n.js", "palette.js"))
    keys = {m.replace('\\"', '"') for m in re.findall(r'\bt\("((?:[^"\\]|\\.)*)"', app)}
    keys |= set(re.findall(r'data-i18n(?:-title)?="([^"]+)"', (WEB / "index.html").read_text()))
    missing = sorted(k for k in keys if k not in en["ui"])
    print(("OK  " if not missing else "FAIL"), f"{len(keys)} UI texts listed in en.json", missing[:10])
    bad += bool(missing)
    no_tpl = [c for c in TEXT if c not in en["issues"]]
    print(("OK  " if not no_tpl else "FAIL"), f"{len(TEXT)} finding codes listed in en.json", no_tpl)
    bad += bool(no_tpl)
    ids = set(re.findall(r'^  \["(\w+)", /', (WEB / "i18n.js").read_text(), re.M))
    print(("OK  " if ids == set(en["patterns"]) else "FAIL"), "patterns listed in en.json", sorted(ids ^ set(en["patterns"])))
    bad += ids != set(en["patterns"])

    # 2. translations: nothing unknown, identical placeholders; missing entries only fall back to English
    for code, tab in tables.items():
        if code == "en":
            continue
        wrong, open_ = [], 0
        for section in ("ui", "server", "patterns", "words", "issues", "reasons", "parts"):
            have, ref = tab.get(section, {}), en[section]
            open_ += len(set(ref) - set(have))
            for k, v in have.items():
                if k not in ref:
                    wrong.append(f"{section}: unknown {k!r}")
                    continue
                pair = zip(ref[k], v) if section == "issues" else [(ref[k], v)]
                for a, b in pair:
                    pa, pb = (set(re.findall(r"\{\w+(?::\.\df)?\}|\$\d", x)) for x in (a, b))
                    if section != "issues" and pa != pb or section == "issues" and not pb <= pa | {"{tried}", "{better}", "{variant}"}:
                        wrong.append(f"{section}: placeholders of {k!r}")
        print(("OK  " if not wrong else "FAIL"), f"{code}.json ({open_} entries still English)", wrong[:6])
        bad += bool(wrong)
    srv = en["server"]

    # 3. fixed engine/quality status strings have a server translation
    texts = set()
    for f in ("capture/engine.py", "capture/quality.py"):
        src = (SRC / f).read_text()
        texts |= set(re.findall(r'status(?:\s*,\s*self\.status)?\s*=\s*"([^"{]+)"', src))
        texts |= set(re.findall(r'self\.state, self\.status = "\w+", "([^"{]+)"', src))
        texts |= set(re.findall(r'hints\.append\("([^"{]+)"\)', src))
    texts |= {v for v in re.findall(r'"\w+": "([^"]+)"', (SRC / "capture" / "quality.py").read_text().split("LIGHT_TEXT")[1].split("}")[0])}
    texts -= {"burst", "moving", "settling", "wait_turn", "wait_drive"}          # engine state codes, not texts
    miss = sorted(x for x in texts if x not in srv and x != "Light OK")
    print(("OK  " if not miss else "FAIL"), f"{len(texts)} server status texts translated", miss[:8])
    bad += bool(miss)
    from bookscan.app import langcheck
    off, diff = langcheck.tidy(), {c: k for c, k in langcheck.disagree().items() if k}
    print(("OK  " if not off else "FAIL"), "language files in the canonical order and format", off)
    print(("OK  " if not diff else "FAIL"), "texts in ui and server translated alike", diff)
    bad += bool(off) + bool(diff)
    print("Result:", "all ok" if not bad else f"{bad} failures")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
