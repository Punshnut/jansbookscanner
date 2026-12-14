"""Self-check: find anomalies per page/capture, report them and offer to rescan.

Stages:
  1. During processing (pipeline.process_capture): several gutter candidates, check for text cut apart,
     automatic retry with the best alternative.
  2. Here: assess all measurements of a page -> list of problems with severity, explanation and suggestion.
  3. Output: terminal table, report (markdown with links), `cache/issues.json`, offer "rescan now".

Every issue has a stable `code` and `params`; the message/action are English templates (TEXT) filled with the
params. The web UI translates by code, so the template placeholders are part of the contract.
"""
from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
from rich.console import Console
from rich.table import Table

from ..text import ocr as O

console = Console()

SEV_ORDER = {"error": 0, "warn": 1, "info": 2}
SEV_ICON = {"error": "[red]x[/]", "warn": "[yellow]![/]", "info": "[cyan]i[/]"}

# code -> (message, action). Placeholders use str.format syntax and are filled from the issue params.
TEXT: dict[str, tuple[str, str]] = {
    "no_page": ("Page could not be detected (no book / too little paper in the image).", "Rescan"),
    "gutter_wrong": ("Page split uncertain: text is cut at the gutter ({pct:.0f} % of the lines affected{tried_txt}).",
                     "Lay the book straight/centred and rescan, keep the gutter visible"),
    "gutter_tight": ("Gutter tight: text reaches very close to the cut ({pct:.0f} %){better_txt}.",
                     "Check the page image; rescan if necessary"),
    "gutter_corrected": ("Gutter was first detected wrongly and corrected automatically (variant \"{variant}\").", ""),
    "large_removal": ("A large area ({pct:.0f} % of the page) was treated as an object.",
                      "Compare with the raw image; take hands away and rescan if content is missing"),
    "object_on_text": ("An object covers {pct:.0f} % of the page (text underneath is missing).",
                       "Put weights at the edge and rescan"),
    "strongly_rotated": ("Book strongly rotated ({deg:.0f}°).", "Lay it straighter"),
    "few_lines": ("Only {n} text lines detected - dewarping is estimated.", "Check"),
    "wavy_lines": ("Lines not quite straight after dewarping (residual {rms:.1f} px).", "Press the book flatter / rescan"),
    "size_deviates": ("Page size deviates from the others ({w}×{h} instead of ≈{ref_w:.0f}×{ref_h:.0f}).", "Check edges/corners"),
    "fragments_removed": ("{n} stray fragment(s) outside text/picture removed ({area:.2f} % of the page).",
                          "Check the page image in case something is missing there"),
    "fragments_left": ("{n} larger fragment(s) outside text/picture not removed ({area:.1f} % of the page) - object or edge shadow?",
                       "Check the page; if it is content (poster/photo) set mode 'fullbleed', otherwise rescan"),
    "spread_possible": ("The picture runs up to the gutter - probably a double page / fold-out.",
                        "Set mode 'spread' (Pages -> detail -> mode) so it is not split at the gutter"),
    "spread_auto": ("Double page treated automatically as one wide image.", "On a false alarm set mode 'normal'"),
    "stitch_failed": ("The captures could not be stitched (too little overlap?) - only the first one is used.",
                      "Retake the second capture with about 30 % overlap"),
    "stitched": ("Stitched from {n} captures.", ""),
    "fullbleed_auto": ("Full-bleed detected automatically ({reason}): no border cleanup.", "On a false alarm set mode 'normal'"),
    "glare": ("Glare/reflections on {pct:.1f} % of the page.", "Lower the lamp or tilt the book slightly"),
    "uneven_light": ("Illumination uneven after correction ({pct:.1f} %).", "Check the light"),
    "cropped": ("The book reaches the image border: {sides}.", "Move the book further towards the image centre"),
    "ocr_uncertain": ("Text recognition uncertain ({pct:.0f} %).", "Rescan sharper/brighter"),
    "crooked": ("The text margin is slanted - lines may be distorted or cut off.", "Flatten the page and rescan"),
    "double_capture": ("Same text as page {other} - probably captured twice.", "Delete one of the two"),
    "folio_duplicate": ("Folio {v} occurs twice.", "Check the capture"),
    "page_missing": ("{gap} page(s) missing between page {a} and {b}.", "Scan the missing page: scan --after {pos}"),
    "folio_jump": ("The order between page {a} and {b} does not fit.", "Check the order"),
    "folio_backwards": ("Folio jumps backwards ({a} -> {b}).", "Check the order"),
}


def describe(code: str, params: dict) -> tuple[str, str]:
    """English message and suggested action of an issue."""
    msg, act = TEXT.get(code, (code, ""))
    try:
        return msg.format(**params), act.format(**params)
    except (KeyError, IndexError, ValueError):
        return msg, act


@dataclass
class Issue:
    pos: int                       # position in the book (1-based)
    key: str                       # e.g. s000123_L
    capture: int
    severity: str                  # error | warn | info
    code: str
    message: str
    action: str = ""               # suggestion
    label: str | None = None       # printed folio
    files: dict = field(default_factory=dict)
    params: dict = field(default_factory=dict)


def page_issues(f: dict, raw: dict | None, size_ref: tuple[float, float] | None) -> list[tuple[str, str, dict]]:
    """Assess one page. Returns a list of (severity, code, params)."""
    out: list[tuple[str, str, dict]] = []
    if f and f.get("skip"):
        return []
    if not f or not f.get("ok"):
        return [("error", "no_page", {})]
    m, me, li = f["model"], f["measure"], f["light"]
    # gutter / cut
    sc = f.get("spine_score", 0.0)
    att = f.get("attempts") or []
    tried = len(att)
    if sc >= 0.45:
        out.append(("error", "gutter_wrong", {"pct": sc * 100, "tried": tried,
                                              "tried_txt": f", {tried} gutter variants tried" if tried > 1 else ""}))
    elif sc >= 0.25:
        out.append(("warn", "gutter_tight", {"pct": sc * 100, "variant": att[-1]["spine"] if tried > 1 else "",
                                             "better_txt": f"; a better variant was chosen automatically ({att[-1]['spine']})" if tried > 1 else ""}))
    elif tried > 1:
        out.append(("info", "gutter_corrected", {"variant": att[-1]["spine"]}))
    # objects
    slope = f.get("measure", {}).get("margin_slope", 0.0)
    if slope > 0.035 and f.get("measure", {}).get("mode") == "normal":
        out.append(("warn", "crooked", {}))
    core = li.get("occluded_core", 0.0)
    if core > 0.15:                              # a real weight is small: this may be a picture or a hand
        out.append(("error", "large_removal", {"pct": core * 100}))
    elif core > 0.06:
        out.append(("warn", "object_on_text", {"pct": core * 100}))
    # geometry
    th = abs(m["pose"].get("theta", 0.0))
    if th > 10:
        out.append(("warn", "strongly_rotated", {"deg": th}))
    if me["ptype"] in ("text", "mixed", "chapter"):
        if m["n_lines"] < 5:
            out.append(("warn", "few_lines", {"n": m["n_lines"]}))
        elif m["rms"] > 2.8:
            out.append(("warn", "wavy_lines", {"rms": m["rms"]}))
    if size_ref and me.get("mode") not in ("fullbleed", "spread"):
        w, h = me["W"], me["H"]
        if abs(w - size_ref[0]) / size_ref[0] > 0.18 or abs(h - size_ref[1]) / size_ref[1] > 0.12:
            out.append(("warn", "size_deviates", {"w": w, "h": h, "ref_w": size_ref[0], "ref_h": size_ref[1]}))
    # double check before the PDF: fragments, mode
    fr = li.get("fragments") or {}
    if fr.get("removed"):
        out.append(("info", "fragments_removed", {"n": fr["removed"], "area": fr["removed_area"] * 100}))
    if fr.get("left"):
        out.append(("warn", "fragments_left", {"n": fr["left"], "area": fr["left_area"] * 100}))
    mode = me.get("mode", "normal")
    part_single = f.get("partner_not_spread", True)
    if me.get("mode_auto") == "spread?" and mode != "spread":
        sev = "info" if mode == "normal" and not me.get("mode_manual") and part_single else "warn"
        out.append((sev, "spread_possible", {}))
    if mode == "spread" and not me.get("mode_manual") and f.get("spread"):
        out.append(("info", "spread_auto", {}))
    if f.get("stitch_failed"):
        out.append(("warn", "stitch_failed", {}))
    if f.get("stitched"):
        out.append(("info", "stitched", {"n": len(f["stitched"])}))
    if mode == "fullbleed" and not me.get("mode_manual"):
        out.append(("info", "fullbleed_auto", {"reason": me.get("mode_reason") or ""}))
    # light
    if li.get("glare", 0) > 0.012:
        out.append(("warn", "glare", {"pct": li["glare"] * 100}))
    if li.get("unevenness_after", 0) > 0.07:
        out.append(("warn", "uneven_light", {"pct": li["unevenness_after"] * 100}))
    # capture: book cropped by the image border
    if raw:
        rep = raw.get("report") or {}
        if rep.get("touches"):
            out.append(("warn", "cropped", {"sides": ", ".join(rep["touches"])}))
    return out


def label_issues(pages, labels) -> list[tuple[int, str, str, dict]]:
    """Folio sequence: jumps/duplicates. Returns (pos, severity, code, params)."""
    out = []
    prev = None   # (pos, value)
    n = 0         # pages that count: unnumbered plates and covers do not take part
    for i, (p, (lab, c)) in enumerate(zip(pages, labels), 1):
        if not lab:
            continue
        n += 1
        if lab and lab.isdigit() and c >= 0.6:
            v = int(lab)
            if prev:
                dpos, dv = n - prev[2], v - prev[1]
                if dv == 0 and dpos == 1:
                    out.append((i, "warn", "folio_duplicate", {"v": v}))
                elif dv != dpos and dv > 0 and dpos > 0:
                    gap = dv - dpos
                    if gap > 0:
                        out.append((i, "warn", "page_missing", {"gap": gap, "a": prev[1], "b": v, "pos": prev[0]}))
                    else:
                        out.append((i, "warn", "folio_jump", {"a": prev[1], "b": v}))
                elif dv < 0:
                    out.append((i, "warn", "folio_backwards", {"a": prev[1], "b": v}))
            prev = (i, v, n)
    return out


def repeated_pages(hocrs: list, near: int = 6, share: float = 0.7) -> list[tuple[int, int]]:
    """(position, earlier position) of pages whose text is almost the same as one shortly before (double capture)."""
    words = [{w[0].lower() for w in h.words if len(w[0]) > 3} if h else set() for h in hocrs]
    out = []
    for i, a in enumerate(words):
        for j in range(max(0, i - near), i):
            b = words[j]
            if len(a) >= 40 and len(b) >= 40 and len(a & b) / len(a | b) > share:
                out.append((i + 1, j + 1))
                break
    return out


def collect(project, res, hocrs: dict | None = None, labels: list | None = None) -> list[Issue]:
    """Collect all problems of a project (after process/export)."""
    pages = res.pages
    feats = res.feats
    ok_sizes = [(feats[p.key]["measure"]["W"], feats[p.key]["measure"]["H"]) for p in pages
                if feats.get(p.key, {}).get("ok")]
    ref = (float(np.median([s[0] for s in ok_sizes])), float(np.median([s[1] for s in ok_sizes]))) if ok_sizes else None
    issues: list[Issue] = []
    raw_cache: dict[int, dict] = {}
    for pos, p in enumerate(pages, 1):
        raw = raw_cache.get(p.capture_id)
        if raw is None:
            try:
                raw = json.loads((project.root / p.file).with_suffix(".json").read_text())
            except Exception:  # noqa: BLE001
                raw = {}
            raw_cache[p.capture_id] = raw
        f = feats.get(p.key)
        files = {"raw": str(project.root / p.file)}
        dbg = list((project.root / "debug").glob(f"{Path(p.file).stem}_geo.jpg"))
        if dbg:
            files["analysis"] = str(dbg[0])
        if f and f.get("flat"):
            files["page"] = f["flat"]
        for sev, code, params in page_issues(f, raw, ref):
            msg, act = describe(code, params)
            issues.append(Issue(pos, p.key, p.capture_id, sev, code, msg, act, p.label, files, params))
        if hocrs and p.key in hocrs and f and f.get("ok") and f["measure"]["ptype"] in ("text", "chapter"):
            conf = O.mean_conf(hocrs[p.key])
            if conf < 0.7:
                params = {"pct": conf * 100}
                msg, act = describe("ocr_uncertain", params)
                issues.append(Issue(pos, p.key, p.capture_id, "warn", "ocr_uncertain", msg, act, p.label, files, params))
    for pos, other in repeated_pages([hocrs.get(p.key) if hocrs else None for p in pages]):
        p = pages[pos - 1]
        params = {"other": other}
        msg, act = describe("double_capture", params)
        issues.append(Issue(pos, p.key, p.capture_id, "warn", "double_capture", msg, act, p.label,
                            {"raw": str(project.root / p.file)}, params))
    if labels:
        for pos, sev, code, params in label_issues(pages, labels):
            p = pages[pos - 1]
            msg, act = describe(code, params)
            issues.append(Issue(pos, p.key, p.capture_id, sev, code, msg, act, p.label,
                                {"raw": str(project.root / p.file)}, params))
    issues.sort(key=lambda i: (SEV_ORDER[i.severity], i.pos))
    (project.root / "cache" / "issues.json").write_text(json.dumps([asdict(i) for i in issues], indent=1, ensure_ascii=False))
    return issues


def print_issues(project, issues: list[Issue], title: str = "Check result", limit: int = 40) -> None:
    if not issues:
        console.print("[green]All clear - no problems found.[/]")
        return
    n_err = sum(i.severity == "error" for i in issues)
    n_warn = sum(i.severity == "warn" for i in issues)
    t = Table(title=f"{title}: {n_err} errors, {n_warn} warnings", show_lines=False)
    for c in ("", "Pos", "Page", "Scan", "Problem", "Suggestion"):
        t.add_column(c, overflow="fold")
    shown = [i for i in issues if i.severity != "info"][:limit]
    for i in shown:
        t.add_row(SEV_ICON[i.severity], str(i.pos), i.label or "-", f"s{i.capture:06d}", i.message, i.action)
    console.print(t)
    if len(issues) > len(shown):
        console.print(f"[dim]… {len([x for x in issues if x.severity != 'info']) - len(shown)} more, see the report.[/]")
    worst = next((i for i in issues if i.severity == "error"), None) or next((i for i in issues if i.severity == "warn"), None)
    if worst:
        console.print(f"Inspect: [bold]open {worst.files.get('analysis') or worst.files.get('raw')}[/]")
    console.print(f"Rescan: [bold]jbs scan {project.name} --replace <pos>[/]   "
                  f"(pos from the table)   ·   Recompute: [bold]jbs export {project.name} --force[/]")


def issues_markdown(issues: list[Issue], project_name: str) -> list[str]:
    md = []
    if not issues:
        return ["None - all in the green"]
    md += ["| | Pos. | Page | Scan | Problem | Suggestion | Files |", "|---|---|---|---|---|---|---|"]
    ico = {"error": "x", "warn": "!", "info": "i"}
    for i in issues:
        links = " · ".join(f"[{k}]({v})" for k, v in i.files.items())
        redo = f"`jbs scan {project_name} --replace {i.pos}`" if i.severity != "info" else ""
        md.append(f"| {ico[i.severity]} | {i.pos} | {i.label or '-'} | s{i.capture:06d} | {i.message} | {i.action} {redo} | {links} |")
    return md


def offer_rescan(project, issues: list[Issue]) -> int | None:
    """Ask (in a terminal only) whether a problematic page should be rescanned right away."""
    errs = [i for i in issues if i.severity in ("error", "warn")]
    if not errs or not sys.stdin.isatty():
        return None
    from rich.prompt import Prompt
    ans = Prompt.ask("Rescan a page now? Enter the position (Enter = no)", default="")
    if ans.strip().isdigit():
        return int(ans)
    return None
