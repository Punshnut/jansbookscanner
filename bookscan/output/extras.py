"""Further forms of a finished book: ALTO/METS for libraries and archives, the record of every processing step, and a
time-lapse of the scanning."""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path
from xml.sax.saxutils import quoteattr

from .. import __version__
from . import handwork
from ..core.system import tool
from ..core.utils import PARAMS_VERSION

ALTO_NS = "http://www.loc.gov/standards/alto/ns-v4#"


def alto_page(hocr, page_id: str) -> str:
    """One page as ALTO 4: lines and words with their positions in pixels of the recognised picture."""
    _, _, width, height = hocr.page
    out = [f'<?xml version="1.0" encoding="UTF-8"?>\n<alto xmlns="{ALTO_NS}"><Description><MeasurementUnit>pixel</MeasurementUnit></Description>',
           f'<Layout><Page ID="{page_id}" PHYSICAL_IMG_NR="1" WIDTH="{width}" HEIGHT="{height}"><PrintSpace HPOS="0" VPOS="0" WIDTH="{width}" HEIGHT="{height}">']

    def box(x0, y0, x1, y1):
        return f'HPOS="{x0}" VPOS="{y0}" WIDTH="{x1 - x0}" HEIGHT="{y1 - y0}"'

    block, k = None, 0
    for n, line in enumerate(hocr.lines):
        at = line.get("at", k)
        words = hocr.words[at: at + len(line["words"])]
        k = at + len(line["words"])
        if line.get("par") != block:
            out.append(("</TextBlock>" if block is not None else "") + f'<TextBlock ID="{page_id}_b{n}">')
            block = line.get("par")
        out.append(f'<TextLine {box(*line["bbox"])}>' + "".join(
            f'<String CONTENT={quoteattr(t)} {box(a, b, c, d)} WC="{conf / 100:.2f}"/>' for t, conf, a, b, c, d in words) + "</TextLine>")
    out.append(("</TextBlock>" if block is not None else "") + "</PrintSpace></Page></Layout></alto>\n")
    return "".join(out)


def write_alto(out: Path, pages: list, hocrs: dict, labels: list, title: str) -> Path:
    """<name>_alto.zip: one ALTO file per page and a METS file that lists them in reading order with the printed numbers."""
    files, divs = [], []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for i, p in enumerate(pages, 1):
            h = hocrs.get(p.key)
            if h is None:
                continue
            name = f"alto/{i:05d}.xml"
            z.writestr(name, alto_page(h, f"page{i}"))
            files.append(f'<mets:file ID="f{i}" MIMETYPE="application/alto+xml"><mets:FLocat LOCTYPE="URL" xlink:href="{name}"/></mets:file>')
            label = labels[i - 1][0] if i - 1 < len(labels) and labels[i - 1][0] else ""
            divs.append(f'<mets:div TYPE="page" ORDER="{i}" ORDERLABEL={quoteattr(label)}><mets:fptr FILEID="f{i}"/></mets:div>')
        z.writestr("mets.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<mets:mets xmlns:mets="http://www.loc.gov/METS/" xmlns:xlink="http://www.w3.org/1999/xlink" '
                   f'LABEL={quoteattr(title)}><mets:fileSec><mets:fileGrp USE="FULLTEXT">{"".join(files)}</mets:fileGrp></mets:fileSec>'
                   f'<mets:structMap TYPE="PHYSICAL"><mets:div TYPE="physSequence">{"".join(divs)}</mets:div></mets:structMap></mets:mets>\n')
    return out


def write_protocol(out: Path, project, pages: list, res, labels: list) -> Path:
    """What was done to every page, with its values: with the same raw pictures, program version and settings the run
    gives the same result again."""
    rows, sums = [], {}
    for i, p in enumerate(pages):
        f = res.feats.get(p.key, {})
        raw = project.root / p.file
        if p.file not in sums:
            sums[p.file] = hashlib.sha256(raw.read_bytes()).hexdigest() if raw.is_file() else None
        model, light = f.get("model") or {}, f.get("light") or {}
        rows.append({"position": i + 1, "printed_page": labels[i][0] if i < len(labels) else None, "raw_picture": p.file, "raw_sha256": sums[p.file],
                     "page_type": (f.get("measure") or {}).get("ptype"), "mode": (f.get("measure") or {}).get("mode"),
                     "dewarp": {k: model.get(k) for k in ("source", "theta", "curvature", "n_lines", "rms")}, "straighten": {"skew": f.get("skew"), "shear": f.get("shear")},
                     "light": {k: light.get(k) for k in ("unevenness", "occluded", "print_lost", "tone") if light.get(k) is not None},
                     "by_hand": p.overrides or {}, "placement": (res.layout.get("place") or {}).get(p.key)})
    data = {"program": f"jansbookscanner {__version__}", "processing_code": PARAMS_VERSION, "written": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "settings": project.settings(), "unaltered": handwork.statement(pages, res.feats) if project.setting("unaltered") else None, "edits": handwork.history(project.root), "page_size_px": res.layout.get("canvas"), "dpi": res.dpi, "pages": rows}
    out.write_text(json.dumps(data, indent=1, ensure_ascii=False, default=float), encoding="utf-8")
    return out


def write_timelapse(out: Path, pictures: list[Path], per_second: int = 8) -> Path:
    """The captures one after another as a small video (needs ffmpeg)."""
    ffmpeg = shutil.which("ffmpeg") or tool("ffmpeg")
    if not pictures:
        raise ValueError("No captures")
    with tempfile.TemporaryDirectory() as tmp:
        listing = Path(tmp) / "list.txt"
        listing.write_text("".join(f"file '{p}'\nduration {1 / per_second:.4f}\n" for p in pictures), encoding="utf-8")
        subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing), "-vf", "scale=1280:-2,format=yuv420p",
                        "-r", "25", str(out)], check=True, timeout=3600)
    return out
