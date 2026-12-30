"""IIIF Presentation 3.0 manifest for the folder to hand on, so that libraries' viewers (Mirador, Universal Viewer) can show the book.
IIIF wants absolute addresses: you say where the folder will be published (e.g. https://example.org/books/bauernkrieg/)."""
from __future__ import annotations

import json
from pathlib import Path

import cv2

from ..core import persons as PE


def manifest(base: str, meta: dict, pictures: list[Path], labels: list, lang: str = "de") -> dict:
    """Build a IIIF Presentation 3 manifest: one canvas per page picture, addressed below `base`."""
    base = base.rstrip("/") + "/"
    canvases = []
    for i, pic in enumerate(pictures, 1):
        h, w = cv2.imread(str(pic)).shape[:2]
        cid = f"{base}canvas/{i}"
        label = labels[i - 1][0] if i - 1 < len(labels) and labels[i - 1] and labels[i - 1][0] else str(i)
        canvases.append({
            "id": cid, "type": "Canvas", "label": {"none": [label]}, "width": w, "height": h,
            "items": [{"id": f"{cid}/page", "type": "AnnotationPage", "items": [{
                "id": f"{cid}/page/image", "type": "Annotation", "motivation": "painting", "target": cid,
                "body": {"id": f"{base}p/{pic.name}", "type": "Image", "format": "image/jpeg", "width": w, "height": h}}]}]})
    m = {"@context": "http://iiif.io/api/presentation/3/context.json", "id": f"{base}manifest.json", "type": "Manifest",
         "label": {lang: [meta.get("title") or "Book"]}, "behavior": ["paged"], "items": canvases}
    md = []
    for key, name in (("subtitle", "Subtitle"), ("author", "Author"), ("editor", "Editor"), ("translator", "Translator"), ("illustrator", "Illustrator"), ("edition", "Edition"),
                      ("year", "Year"), ("date", "Date"), ("publisher", "Publisher"), ("place", "Place"), ("series", "Series"), ("isbn", "ISBN"), ("doi", "DOI"),
                      ("call_number", "Shelf mark"), ("sender", "Sender"), ("number", "Number"), ("language", "Language")):
        if meta.get(key):
            md.append({"label": {"en": [name]}, "value": {"none": PE.of(meta, key) if key in PE.ROLES else [str(meta[key])]}})
    if md:
        m["metadata"] = md
    if meta.get("rights"):
        m["requiredStatement"] = {"label": {"en": ["Rights"]}, "value": {"none": [meta["rights"]]}}
    if meta.get("rights", "").startswith("http"):
        m["rights"] = meta["rights"]
    return m


def write(folder: Path, base: str, meta: dict, labels: list) -> Path:
    pics = sorted((folder / "p").glob("*.jpg"))
    out = folder / "manifest.json"
    out.write_text(json.dumps(manifest(base, meta, pics, labels, (meta.get("language") or "de")[:2]), indent=1, ensure_ascii=False), encoding="utf-8")
    return out
