"""Reads the sample pages again with Tesseract and compares the result with the text (similarity 0..1 per language). The scores are kept in
baseline.json; a run shows where a change of the algorithms made reading better or worse.

  python3 tests/samples/compare_samples.py            compare with the baseline (exit 1 if a language got worse by more than 0.02)
  python3 tests/samples/compare_samples.py --accept   take this run as the new baseline
  python3 tests/samples/compare_samples.py de fr      only these languages
  python3 tests/samples/compare_samples.py --engine paddle   read with PaddleOCR (package rapidocr, models via maintainer/fetch_paddle_models.py); no baseline compare"""
from __future__ import annotations

import difflib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
from bookscan.core import languages as LG  # noqa: E402

TOLERANCE = 0.02


def norm(s: str) -> str:
    return " ".join(s.split())


def read(tess: str, image: Path, pack: str) -> str:
    return subprocess.run([tess, str(image), "-", "-l", pack, "--psm", "6"], capture_output=True, text=True).stdout


PADDLE_GROUP = {"ru": "ESLAV", "uk": "ESLAV", "bg": "CYRILLIC", "el": "EL"}
_paddle: dict = {}


def read_paddle(image: Path, code: str) -> str:
    """The page read by PaddleOCR (ONNX through the rapidocr package); the model of the script group of the language."""
    from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR
    group = PADDLE_GROUP.get(code, "LATIN")
    if group not in _paddle:
        _paddle[group] = RapidOCR(params={"Rec.lang_type": LangRec[group], "Rec.ocr_version": OCRVersion.PPOCRV5, "Rec.model_type": ModelType.MOBILE, "Global.log_level": "error"})
        _paddle[group](str(image))                                     # the first call loads the model: not counted in the time
    return " ".join(getattr(_paddle[group](str(image)), "txts", None) or [])


def main(argv: list[str]) -> int:
    paddle = "--engine" in argv and "paddle" in argv
    tess = shutil.which("tesseract")
    if not tess:
        print("SKIP no tesseract")
        return 0
    have = set(subprocess.run([tess, "--list-langs"], capture_output=True, text=True).stdout.split())
    want = [a for a in argv if not a.startswith("--") and a != "paddle"]
    base_file = HERE / "baseline.json"
    base = json.loads(base_file.read_text(encoding="utf-8")) if base_file.is_file() else {}
    got, times, worse = {}, {}, 0
    for img in sorted((HERE / "pages").glob("*.jpg")):
        code = img.stem
        if want and code not in want:
            continue
        pack = LG.tess_for(code)
        if not all(p in have for p in pack.split("+")):
            print(f"SKIP {code}: pack {pack} not installed")
            continue
        truth = norm((img.with_suffix(".txt")).read_text(encoding="utf-8"))
        t0 = time.perf_counter()
        text = read_paddle(img, code) if paddle else read(tess, img, pack)
        secs = round(time.perf_counter() - t0, 2)
        score = round(difflib.SequenceMatcher(None, truth, norm(text)).ratio(), 3)
        got[code] = score
        times[code] = secs
        was = None if paddle else base.get(code)
        flag = "" if was is None else (f"  ({score - was:+.3f})" if abs(score - was) > 0.0005 else "")
        bad = was is not None and score < was - TOLERANCE
        worse += bad
        print(("WORSE " if bad else "ok    ") + f"{code}: {score:.3f}{flag}  {secs:.2f} s")
    if "--accept" in argv and not paddle:
        base.update(got)
        base_file.write_text(json.dumps(dict(sorted(base.items())), indent=1) + "\n", encoding="utf-8")        # scores only: seconds differ from machine to machine
        print("baseline written")
    if times:
        print(f"mean {sum(got.values()) / len(got):.3f}, {sum(times.values()) / len(times):.2f} s per page, {sum(times.values()):.1f} s in all")
    return 1 if worse else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
