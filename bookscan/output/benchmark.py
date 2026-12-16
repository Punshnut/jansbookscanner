"""Reading benchmark (jbs benchmark): how well the text of a project is recognised, as numbers that can be compared from run to run.
After a change to the geometry or the image processing, export again and compare: the figures say whether the pages became easier
to read for the recognition - an objective measure instead of judging by eye. No ground truth needed:
  * mean confidence of the recognised words,
  * vocabulary hit rate: the share of words (3+ letters) that also occur confidently elsewhere in the book,
  * the weakest tenth of the pages."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import numpy as np

from ..core.utils import PARAMS_VERSION
from ..text import ocr as O
from ..core.log import swallowed

_WORD = re.compile(r"^\W*(.*?)\W*$", re.S)


def page_figures(h, vocab: set[str]) -> dict | None:
    """Figures of one page: mean confidence and share of words found in the vocabulary; None if there is too little text."""
    words = [(w[0], w[1]) for w in h.words if w[0]]
    toks = [(_WORD.match(t).group(1), c) for t, c in words]
    toks = [(t.lower(), c) for t, c in toks if len(t) >= 3 and t.isalpha()]
    if len(toks) < 15:
        return None                                    # a picture, a blank or a title page: nothing to measure
    return {"conf": round(O.mean_conf(h) * 100, 2),
            "hit": round(100 * sum(1 for t, _ in toks if t in vocab) / len(toks), 2), "words": len(toks)}


def measure(hocrs: dict) -> dict:
    """hocrs: key -> parsed hOCR. Returns {"pages": {key: figures}, "summary": {...}}."""
    vocab = O.build_vocab(hocrs.values())
    pages = {}
    for k, h in hocrs.items():
        f = page_figures(h, vocab)
        if f:
            pages[k] = f
    if not pages:
        return {"pages": {}, "summary": None}
    conf = np.array([f["conf"] for f in pages.values()])
    hit = np.array([f["hit"] for f in pages.values()])
    return {"pages": pages, "summary": {"pages": len(pages), "conf_mean": round(float(conf.mean()), 2), "conf_p10": round(float(np.percentile(conf, 10)), 2),
                                          "hit_mean": round(float(hit.mean()), 2), "hit_p10": round(float(np.percentile(hit, 10)), 2),
                                          "weak": int((conf < 80).sum())}}


def load_hocrs(project) -> dict:
    """Parse every cached hOCR file of a project; unreadable ones are skipped."""
    d = Path(project.root) / "cache" / "ocr"
    out = {}
    for f in sorted(d.glob("*.hocr")) if d.is_dir() else []:
        try:
            out[f.stem] = O.parse_hocr(f)
        except Exception:  # noqa: BLE001
            swallowed("benchmark.load_hocrs")
            continue
    return out


def run(project, label: str = "") -> dict:
    """Measures the recognised text of the project, appends the run to cache/benchmark.json and returns {"now", "before"}."""
    res = measure(load_hocrs(project))
    f = Path(project.root) / "cache" / "benchmark.json"
    hist = json.loads(f.read_text()) if f.exists() else []
    before = hist[-1] if hist else None
    if res["summary"]:
        hist.append({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "label": label, "code": PARAMS_VERSION, **res["summary"]})
        f.write_text(json.dumps(hist[-20:], indent=1))
    return {"now": res["summary"], "before": before}


def delta(now: dict, before: dict | None) -> list[str]:
    """Lines that say what changed against the run before (higher is better for all figures except `weak`)."""
    if not now:
        return ["No recognised text found: export the project first (jbs export)."]
    out = [f"{now['pages']} text pages: confidence {now['conf_mean']:.1f} % (weakest tenth {now['conf_p10']:.1f} %), "
           f"vocabulary hits {now['hit_mean']:.1f} % (weakest tenth {now['hit_p10']:.1f} %), {now['weak']} pages below 80 %"]
    if before:
        d = lambda k: now[k] - before[k]            # noqa: E731
        out.append(f"against the run of {before['time']}{' (' + before['label'] + ')' if before.get('label') else ''}: "
                   f"confidence {d('conf_mean'):+.2f}, vocabulary {d('hit_mean'):+.2f}, weak pages {d('weak'):+d}")
    return out
