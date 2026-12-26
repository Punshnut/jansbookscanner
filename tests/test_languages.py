"""Language files: the registry, files with a base, new and fork, and that no translation loses a placeholder."""
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bookscan.app import langcheck as LC
from bookscan.core import languages as LG

bad = 0


def ok(name, cond, detail=""):
    global bad
    print(("OK   " if cond else "FAIL ") + name + ("" if cond else f"  {detail}"))
    bad += 0 if cond else 1


ok("every interface language is known to the registry", all(r["code"] in LG.KNOWN for r in LG.listing()), str([r["code"] for r in LG.listing() if r["code"] not in LG.KNOWN]))
ok("a pack is named for every language that has one", LG.tess_for("pt-BR") == "por" and LG.tess_for("zh-Hans") == "chi_sim" and LG.tess_for("sr") == "srp+srp_latn" and LG.tess_for("zu") == "")
ok("right-to-left languages are marked", LG.KNOWN["he"][2] and LG.KNOWN["ar"][2] and not LG.KNOWN["fr"][2])
ok("no translation lost or renamed a placeholder", not LC.broken(), str({k: v[:2] for k, v in LC.broken().items()}))

import importlib.util as _iu
_spec = _iu.spec_from_file_location("pkgcommon", Path(__file__).resolve().parent.parent / "packaging" / "pkgcommon.py")
PK = _iu.module_from_spec(_spec); _spec.loader.exec_module(PK)
need = {p for r in LG.listing() for p in r["tess"].split("+") if p}
ok("the Tesseract pack of every interface language is bundled or listed as loaded on demand", need <= set(PK.LANGS) | set(PK.ON_DEMAND), str(sorted(need - set(PK.LANGS) - set(PK.ON_DEMAND))))
from bookscan.app import remote as RM
ok("the texts of the phone remote have the same keys in every language", all(set(v) == set(RM.STRINGS["en"]) and set(v["views"]) == set(RM.STRINGS["en"]["views"]) for v in RM.STRINGS.values()))

with tempfile.TemporaryDirectory() as t:
    d = Path(t)
    for f in LG.LANG_DIR.glob("*.json"):
        if f.stem in ("en", "de"):
            shutil.copy(f, d / f.name)
    p = LC.new("de-AT", name="Deutsch (Österreich)", base="de", speech="de-AT", folder=d)
    meta = json.loads(p.read_text(encoding="utf-8"))
    ok("a language with a base holds nothing but its _meta", meta["_meta"]["base"] == "de" and not meta["ui"] and meta["_meta"]["beta"])
    ok("it inherits everything", not LC.check(d)["de-AT"]["missing"] and LC.check(d)["de-AT"]["inherited"] > 1000)
    key = next(k for k in json.loads((d / "de.json").read_text(encoding="utf-8"))["ui"] if len(k) > 6)
    own = json.loads(p.read_text(encoding="utf-8")); own["ui"][key] = "Eigener Text"; p.write_text(LC.canonical(own), encoding="utf-8")
    ok("its own text goes on top of the base", LG.merged("de-AT", d)["ui"][key] == "Eigener Text" and LG.merged("de", d)["ui"][key] != "Eigener Text")
    ok("show tells own from inherited", {m for m, k, _ in LC.show("de-AT", d) if k == key} == {"own"} and any(m == "inherited" for m, _, _ in LC.show("de-AT", d)))
    ok("the chain names the base", LG.chain("de-AT", d) == ["de-AT", "de"])
    LC.fork("de-AT", d)
    after = json.loads((d / "de-AT.json").read_text(encoding="utf-8"))
    ok("fork makes the file independent and keeps the texts", "base" not in after["_meta"] and after["ui"][key] == "Eigener Text" and len(after["ui"]) == len(json.loads((d / "de.json").read_text(encoding="utf-8"))["ui"]))
    try:
        LC.new("de-AT", folder=d)
        ok("an existing file is never overwritten", False)
    except FileExistsError:
        ok("an existing file is never overwritten", True)
    try:
        LC.new("xx-yy-zz", folder=d)
        ok("a strange code is refused", False)
    except ValueError:
        ok("a strange code is refused", True)
    (d / "loop.json").write_text(json.dumps({"_meta": {"name": "L", "base": "loop2"}}), encoding="utf-8")
    (d / "loop2.json").write_text(json.dumps({"_meta": {"name": "L2", "base": "loop"}}), encoding="utf-8")
    ok("a loop of bases ends", len(LG.chain("loop", d)) == 2)
sys.exit(1 if bad else 0)
