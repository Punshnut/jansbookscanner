"""UI translation coverage: every English UI text has a German translation and the templates stay in sync.

Usage: .venv/bin/python -m tests.test_i18n     (needs `node` for the syntax check and for loading i18n.js)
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


def load_tables() -> dict:
    """Evaluate i18n.js in node and dump its tables as JSON."""
    code = (f"const vm=require('vm'),fs=require('fs');const ctx={{localStorage:{{getItem:()=>null,setItem(){{}}}},navigator:{{language:'en'}},document:{{}}}};"
            f"vm.createContext(ctx);vm.runInContext(fs.readFileSync('{WEB / 'i18n.js'}','utf8')+';this.out={{DE,DE_SRV,ISSUE_DE,REASON_DE}};',ctx);"
            "console.log(JSON.stringify(ctx.out));")
    return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)


def placeholders(text: str) -> set[str]:
    return set(re.findall(r"\{(\w+)(?::\.\d f?)?".replace(" ", ""), text))


def main() -> int:
    bad = 0
    if not shutil.which("node"):
        print("SKIP  node not installed")
        return 0
    for js in ("app.js", "i18n.js"):
        r = subprocess.run(["node", "--check", str(WEB / js)], capture_output=True, text=True)
        print(("OK  " if r.returncode == 0 else "FAIL"), "syntax", js, r.stderr.strip()[:200])
        bad += r.returncode != 0
    tables = load_tables()
    de, srv, issues = tables["DE"], tables["DE_SRV"], tables["ISSUE_DE"]

    # 1. every t("...") key of app.js (and the static data-i18n keys of index.html) is translated
    app = (WEB / "app.js").read_text()
    keys = {m.replace('\\"', '"') for m in re.findall(r'\bt\("((?:[^"\\]|\\.)*)"', app)}
    keys |= set(re.findall(r'data-i18n(?:-title)?="([^"]+)"', (WEB / "index.html").read_text()))
    missing = sorted(k for k in keys if k not in de)
    print(("OK  " if not missing else "FAIL"), f"{len(keys)} UI texts translated", missing[:10])
    bad += bool(missing)
    # placeholders must be identical in both languages
    mismatch = [k for k in keys if k in de and placeholders(k) != placeholders(de[k])]
    print(("OK  " if not mismatch else "FAIL"), "placeholders identical", mismatch[:5])
    bad += bool(mismatch)

    # 2. every finding code of verify.TEXT has a German template with the same placeholders
    sys.path.insert(0, str(SRC.parent))
    from bookscan.verify import TEXT
    no_tpl = [c for c in TEXT if c not in issues]
    print(("OK  " if not no_tpl else "FAIL"), f"{len(TEXT)} finding codes translated", no_tpl)
    bad += bool(no_tpl)
    derived = {"tried_txt": "tried_de", "better_txt": "better_de"}
    for code, (msg_en, act_en) in TEXT.items():
        if code not in issues:
            continue
        en_ph = {derived.get(p, p) for p in placeholders(msg_en)}
        de_ph = placeholders(issues[code][0])
        # extra German-only derived fields (reason_de, sides_de) map to reason/sides
        norm = lambda s: {p.replace("_de", "") for p in s}  # noqa: E731
        if norm(en_ph) != norm(de_ph):
            print("FAIL", code, "placeholders", en_ph, de_ph)
            bad += 1

    # 3. fixed engine/quality status strings have a server translation
    texts = set()
    for f in ("engine.py", "quality.py"):
        src = (SRC / f).read_text()
        texts |= set(re.findall(r'status(?:\s*,\s*self\.status)?\s*=\s*"([^"{]+)"', src))
        texts |= set(re.findall(r'self\.state, self\.status = "\w+", "([^"{]+)"', src))
        texts |= set(re.findall(r'hints\.append\("([^"{]+)"\)', src))
    texts |= {v for v in re.findall(r'"\w+": "([^"]+)"', (SRC / "quality.py").read_text().split("LIGHT_TEXT")[1].split("}")[0])}
    texts -= {"burst", "moving", "settling", "wait_turn"}          # engine state codes, not texts
    miss = sorted(x for x in texts if x not in srv and x != "Light OK ✓")
    print(("OK  " if not miss else "FAIL"), f"{len(texts)} server status texts translated", miss[:8])
    bad += bool(miss)
    print("Result:", "all ok" if not bad else f"{bad} failures")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
