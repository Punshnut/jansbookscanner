"""Export: 3 durchsuchbare PDFs (Farbe/Grau/SW), Volltext, Seitenzahlen, Lesezeichen, Bericht, Daumenkino."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

import cv2
import img2pdf
import numpy as np
import pikepdf
from rich.console import Console
from rich.progress import Progress

from . import ocr as O
from . import progress as PG
from . import pipeline as P
from .config import APP_NAME, VARIANTS
from .project import Project

console = Console()
PT = 72.0


def _labels_to_pdf(pdf: pikepdf.Pdf, labels: list[str | None]):
    """PDF-Seitenbeschriftung: römisch (r) / arabisch (D), fortlaufend ergänzt."""
    nums = []
    prev_style, prev_val = None, None
    for i, lab in enumerate(labels):
        style, val = None, None
        if lab:
            if lab.isdigit():
                style, val = "D", int(lab)
            else:
                r = O.roman_to_int(lab)
                if r:
                    style, val = "r", r
        if style is None:
            continue
        if style != prev_style or prev_val is None or val != prev_val + (i - prev_i):
            nums += [i, pikepdf.Dictionary(S=pikepdf.Name("/" + style), St=val)]
            prev_style, prev_val, prev_i = style, val, i
    if nums:
        if nums[0] != 0:
            nums = [0, pikepdf.Dictionary()] + nums
        pdf.Root.PageLabels = pikepdf.Dictionary(Nums=pikepdf.Array(nums))


def _set_metadata(pdf: pikepdf.Pdf, meta: dict, variant: str, n_pages: int):
    title = meta.get("title", "")
    with pdf.open_metadata(set_pikepdf_as_editor=False) as xmp:
        xmp["dc:title"] = title
        if meta.get("author"):
            xmp["dc:creator"] = [a.strip() for a in meta["author"].split(";")]
        if meta.get("language"):
            xmp["dc:language"] = [meta["language"]]
        if meta.get("keywords"):
            xmp["pdf:Keywords"] = meta["keywords"]
        if meta.get("publisher"):
            xmp["dc:publisher"] = [meta["publisher"]]
        desc = " · ".join(x for x in [meta.get("year"), meta.get("isbn") and f"ISBN {meta['isbn']}",
                                      f"{n_pages} Seiten", f"Variante: {variant}"] if x)
        xmp["dc:description"] = desc
        xmp["xmp:CreatorTool"] = APP_NAME
    pdf.docinfo["/Title"] = title
    if meta.get("author"):
        pdf.docinfo["/Author"] = meta["author"]
    if meta.get("keywords"):
        pdf.docinfo["/Keywords"] = meta["keywords"]
    pdf.docinfo["/Subject"] = desc
    pdf.docinfo["/Creator"] = APP_NAME
    pdf.docinfo["/Producer"] = f"{APP_NAME} (img2pdf, Tesseract, pikepdf)"


def _build_chunk(entries: list[dict], variant: str, canvas, dpi: float, out: Path):
    cw, ch = canvas
    pdf = pikepdf.new()
    for e in entries:
        img_path = e["renders"][variant]
        vdpi = float(e["renders"].get(f"dpi_{variant}", dpi))
        data = img2pdf.convert(img_path, layout_fun=img2pdf.get_fixed_dpi_layout_fun((vdpi, vdpi)))
        src = pikepdf.open(__import__("io").BytesIO(data))
        pdf.pages.append(src.pages[0])
        page = pdf.pages[-1]
        tpdf = e.get("textpdf")
        if tpdf and Path(tpdf).exists():
            tp = pikepdf.open(tpdf)
            pl = e["place"]
            fw, fh = e["flat_size"]
            ch_e = (pl.get("canvas") or [cw, ch])[1]
            w = fw * pl["scale"] * PT / dpi
            h = fh * pl["scale"] * PT / dpi
            llx = pl["dx"] * PT / dpi
            lly = (ch_e - pl["dy"] - fh * pl["scale"]) * PT / dpi
            page.add_overlay(tp.pages[0], pikepdf.Rectangle(llx, lly, llx + w, lly + h))
    pdf.save(out)


def export(project: Project, variants=VARIANTS, ocr: bool = True, flipbook: bool = True) -> dict:
    t0 = time.time()
    s = project.settings()
    res = P.run(project)
    root = project.root
    lay = res.layout
    canvas = lay["canvas"]
    dpi = res.dpi
    pages = [p for p in res.pages if p.key in res.renders]
    if not pages:
        raise RuntimeError("Keine verarbeitbaren Seiten.")

    # Doppelcheck vor der PDF-Erzeugung: Zusammenfassung der automatischen Bereinigung und Sonderseiten
    n_frag = sum((res.feats[p.key]["light"].get("fragments") or {}).get("removed", 0) for p in pages if res.feats.get(p.key, {}).get("ok") and not res.feats[p.key].get("spread"))
    n_left = sum((res.feats[p.key]["light"].get("fragments") or {}).get("left", 0) for p in pages if res.feats.get(p.key, {}).get("ok") and not res.feats[p.key].get("spread"))
    n_spec = [(i, res.feats[p.key]["measure"]["mode"]) for i, p in enumerate(pages, 1) if res.feats.get(p.key, {}).get("ok") and res.feats[p.key]["measure"].get("mode") in ("fullbleed", "spread")]
    console.print(f"[dim]Vor-PDF-Prüfung: {n_frag} Störfragmente entfernt, {n_left} ungeklärt · Sonderseiten: "
                  + (", ".join(f"{i} ({m})" for i, m in n_spec) or "keine") + "[/]")

    # OCR (auf der flachen Seite, unabhängig vom Layout → bleibt gecacht)
    ocr_out = {}
    ocr_text_pdf = {}
    hocrs = {}
    if ocr:
        # OCR auf hochskalierter, geschärfter Graustufen-Fassung der flachen Seite (besser für Tesseract)
        ocr_dpi = max(dpi, float(s.get("out_dpi") or 400))
        items = []
        for p in pages:
            src = Path(res.feats[p.key]["flat"])
            dst = root / "cache" / "ocr" / f"{p.key}_in.png"
            dst.parent.mkdir(parents=True, exist_ok=True)
            if not dst.exists() or dst.stat().st_mtime < src.stat().st_mtime:
                g = cv2.imread(str(src), cv2.IMREAD_GRAYSCALE)
                f_ = ocr_dpi / dpi
                if f_ > 1.01:
                    g = cv2.resize(g, (int(g.shape[1] * f_), int(g.shape[0] * f_)), interpolation=cv2.INTER_LANCZOS4)
                g = P._unsharp(g, 1.0 * f_, 0.8)
                cv2.imwrite(str(dst), g)
            items.append((p.key, dst))
        ocr_out = O.run_ocr(items, root / "cache" / "ocr", s["ocr_langs"], ocr_dpi, P._workers(s) + 1)
        for p in pages:
            if p.key in ocr_out:
                try:
                    hocrs[p.key] = O.parse_hocr(ocr_out[p.key].with_suffix(".hocr"))
                except Exception:  # noqa: BLE001
                    pass

    # Nachkorrektur typischer OCR-Fehler (ü/ii, ı, 1000/rooo, abgeschnittene Endbuchstaben) mit dem Wortschatz des Buchs,
    # danach eigene unsichtbare Textebene aus dem korrigierten Text
    if hocrs:
        vocab = O.build_vocab(hocrs.values())
        fixed = 0
        for p in pages:
            if p.key in hocrs:
                fixed += O.apply_corrections(hocrs[p.key], vocab)
                tl = root / "cache" / "ocr" / f"{p.key}_text.pdf"
                O.text_layer_pdf(hocrs[p.key], tl, ocr_dpi)
                ocr_text_pdf[p.key] = tl
        if fixed:
            console.print(f"[dim]OCR-Nachkorrektur: {fixed} Wörter angepasst[/]")

    # Seitenzahlen
    raw = []
    for p in pages:
        man = p.overrides.get("label") if p.overrides else None
        if p.key in hocrs:
            lab, c = O.page_label_candidate(hocrs[p.key])
        else:
            lab, c = None, 0.0
        folio = res.feats[p.key]["measure"].get("folio")
        if ocr and folio and (lab is None or c < 0.8):
            fl, fc = O.folio_ocr(Path(res.feats[p.key]["flat"]), folio, root / "cache" / "ocr" / f"{p.key}.folio")
            if fl and fc > c:
                lab, c = fl, fc
        raw.append((lab, c, man))
    pos_idx, c_ = [], 0
    for p in pages:                      # eine zusammengeführte Doppelseite zählt als zwei gedruckte Seiten
        pos_idx.append(c_)
        c_ += 2 if res.feats[p.key]["measure"].get("mode") == "spread" else 1
    labels = O.correct_labels(raw, pos_idx)
    for p, (lab, c) in zip(pages, labels):
        project.update_page(p.id, label=lab, label_conf=c, label_src="manual" if (p.overrides or {}).get("label") else "ocr")
    project.rebuild_seiten()

    # Einträge für die PDFs
    entries = []
    for p in pages:
        f = res.feats[p.key]
        entries.append({"key": p.key, "renders": res.renders[p.key], "place": lay["place"][p.key],
                        "flat_size": (f["measure"]["W"], f["measure"]["H"]),
                        "textpdf": str(ocr_text_pdf.get(p.key) or (ocr_out[p.key].with_suffix(".pdf") if p.key in ocr_out else "")) or None})

    meta = project.metadata()
    meta.setdefault("language", "de")
    name = project.name
    pdf_dir = root / "pdf"
    tmp = root / "cache" / "pdfchunks"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    chunk = int(s["pdf_chunk"])
    outputs = {}
    # Lesezeichen: Kapitelanfänge
    outline = []
    for i, p in enumerate(pages):
        if res.feats[p.key]["measure"]["ptype"] == "chapter" and p.key in hocrs:
            t = O.first_line(hocrs[p.key])
            if t:
                outline.append((t, i))
    for v in variants:
        parts = []
        with Progress(console=console) as prog:
            t = prog.add_task(f"PDF {v}", total=len(entries))
            for ci in range(0, len(entries), chunk):
                out = tmp / f"{v}_{ci // chunk:05d}.pdf"
                _build_chunk(entries[ci:ci + chunk], v, canvas, dpi, out)
                parts.append(out)
                prog.advance(t, len(entries[ci:ci + chunk]))
                PG.report(f"PDF {v}", min(len(entries), ci + chunk), len(entries))
        merged = tmp / f"{v}_merged.pdf"
        if len(parts) == 1:
            shutil.copy(parts[0], merged)
        else:
            subprocess.run(["qpdf", "--empty", "--pages", *map(str, parts), "--", str(merged)], check=True)
        final = pdf_dir / f"{name}_{v}.pdf"
        with pikepdf.open(merged) as pdf:
            _set_metadata(pdf, meta, v, len(entries))
            _labels_to_pdf(pdf, [l for l, _ in labels])
            if outline:
                with pdf.open_outline() as ol:
                    for title, idx in outline:
                        ol.root.append(pikepdf.OutlineItem(title, idx))
            pdf.save(final.with_suffix(".tmp"), compress_streams=True, object_stream_mode=pikepdf.ObjectStreamMode.generate)
        os.replace(final.with_suffix(".tmp"), final)
        outputs[v] = final
    shutil.rmtree(tmp, ignore_errors=True)

    # Volltext: Absätze statt Zeilen, Silbentrennung aufgelöst, Absätze über Seitenwechsel verbunden
    if ocr_out:
        pg = []
        for p, (lab, c) in zip(pages, labels):
            if p.key in hocrs:
                pg.append((lab, O.page_paragraphs(hocrs[p.key])))
        md = O.fulltext_markdown(meta.get("title", name), pg)
        (pdf_dir / f"{name}_volltext.md").write_text(md)
        outputs["volltext"] = pdf_dir / f"{name}_volltext.md"
        plain = "\n\n".join(re.sub(r"<!--.*?-->", "", b).strip() for b in md.split("\n\n") if not b.startswith("#") and b.strip())
        (pdf_dir / f"{name}_volltext.txt").write_text(re.sub(r"\n{3,}", "\n\n", plain))

    # Daumenkino + Überlagerung
    if flipbook:
        try:
            outputs.update(_flipbook(root, pages, res.renders))
        except Exception as e:  # noqa: BLE001
            console.print(f"[yellow]Daumenkino übersprungen: {e}")

    rep = _report(project, pages, res, labels, hocrs, outputs, time.time() - t0)
    outputs["bericht"] = rep
    project.write_json_mirror()
    return outputs


def _flipbook(root: Path, pages, renders) -> dict:
    dbg = root / "debug"
    thumbs = [renders[p.key]["thumb"] for p in pages if "thumb" in renders[p.key]]
    if not thumbs:
        return {}
    imgs = [cv2.imread(t, cv2.IMREAD_GRAYSCALE) for t in thumbs]
    imgs = [i for i in imgs if i is not None]
    acc = np.mean(np.stack(imgs[: 400]).astype(np.float32), axis=0)
    ov = dbg / "ueberlagerung.jpg"
    cv2.imwrite(str(ov), acc.astype(np.uint8))
    out = {"ueberlagerung": ov}
    if shutil.which("ffmpeg"):
        lst = dbg / "daumenkino.txt"
        lst.write_text("".join(f"file '{t}'\nduration 0.2\n" for t in thumbs))
        mp4 = dbg / "daumenkino.mp4"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                        "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p", "-r", "5", str(mp4)], check=True)
        out["daumenkino"] = mp4
    return out


def _report(project: Project, pages, res, labels, hocrs, outputs, dur) -> Path:
    from . import verify as V
    lay = res.layout
    types = {}
    for p in pages:
        t = res.feats[p.key]["measure"]["ptype"]
        types[t] = types.get(t, 0) + 1
    issues = V.collect(project, res, hocrs, labels)
    project.last_issues = issues
    n_err = sum(i.severity == "error" for i in issues)
    n_warn = sum(i.severity == "warn" for i in issues)
    md = [f"# Qualitätsbericht – {project.get_meta('title', project.name)}", "",
          f"Erstellt: {datetime.now():%Y-%m-%d %H:%M} · Dauer: {dur / 60:.1f} min", "",
          "## Überblick", "",
          f"- Seiten: **{len(pages)}** · Seitengröße: {lay['canvas'][0]}x{lay['canvas'][1]} px bei {res.dpi:.0f} dpi "
          f"({lay['canvas'][0] / res.dpi * 25.4:.0f}x{lay['canvas'][1] / res.dpi * 25.4:.0f} mm)",
          "- Seitentypen: " + ", ".join(f"{k}: {v}" for k, v in sorted(types.items())),
          f"- Satzspiegel-Versatz (Jitter): Median {lay.get('jitter_median_mm') or 0:.2f} mm, 95 % {lay.get('jitter_p95_mm') or 0:.2f} mm",
          f"- Prüfung: **{n_err} Fehler, {n_warn} Warnungen**", "",
          "## Dateien", ""]
    for k, v in outputs.items():
        md.append(f"- {k}: `{v}`")
    md += ["", "## Auffälligkeiten (mit Verweis auf Scan und Option zum Wiederholen)", ""]
    md += V.issues_markdown(issues, project.name)
    path = project.root / "pdf" / f"{project.name}_bericht.md"
    path.write_text("\n".join(md) + "\n")
    return path
