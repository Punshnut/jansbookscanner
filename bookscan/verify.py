"""Selbstprüfung: Auffälligkeiten pro Seite/Aufnahme finden, melden und zum erneuten Scan anbieten.

Stufen:
  1. Während der Berechnung (pipeline.process_capture): mehrere Falz-Kandidaten, Prüfung auf zerschnittenen Text,
     automatische Wiederholung mit der besten Alternative.
  2. Hier: alle Kennzahlen einer Seite bewerten → Liste von Problemen mit Schweregrad, Erklärung und Vorschlag.
  3. Ausgabe: Tabelle im Terminal, Bericht (Markdown mit Links), `cache/issues.json`, Angebot „jetzt neu aufnehmen“.
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field, asdict
from pathlib import Path

import numpy as np
from rich.console import Console
from rich.table import Table

from . import ocr as O

console = Console()

SEV_ORDER = {"error": 0, "warn": 1, "info": 2}
SEV_ICON = {"error": "[red]✗[/]", "warn": "[yellow]![/]", "info": "[cyan]i[/]"}


@dataclass
class Issue:
    pos: int                       # Position im Buch (1-basiert)
    key: str                       # z. B. s000123_L
    capture: int
    severity: str                  # error | warn | info
    code: str
    message: str
    action: str = ""               # Vorschlag
    label: str | None = None       # gedruckte Seitenzahl
    files: dict = field(default_factory=dict)


def _fmt_pct(x: float) -> str:
    return f"{x * 100:.0f} %"


def page_issues(f: dict, raw: dict | None, size_ref: tuple[float, float] | None) -> list[tuple[str, str, str, str]]:
    """Bewertet eine Seite. Rückgabe: Liste (severity, code, message, action)."""
    out = []
    if f and f.get("skip"):
        return []
    if not f or not f.get("ok"):
        return [("error", "keine_seite", "Seite konnte nicht erkannt werden (kein Buch/zu wenig Papier im Bild).",
                 "neu aufnehmen")]
    m, me, li = f["model"], f["measure"], f["light"]
    # Falz / Schnitt
    sc = f.get("spine_score", 0.0)
    att = f.get("attempts") or []
    tried = len(att)
    if sc >= 0.45:
        out.append(("error", "falz_falsch",
                    f"Seitentrennung unsicher: Text wird am Falz zerschnitten ({_fmt_pct(sc)} der Zeilen betroffen"
                    + (f", {tried} Falz-Varianten probiert" if tried > 1 else "") + ").",
                    "Buch gerade/mittig legen und neu aufnehmen, Falz sichtbar lassen"))
    elif sc >= 0.25:
        out.append(("warn", "falz_knapp",
                    f"Falz knapp: Text reicht sehr nah an den Schnitt ({_fmt_pct(sc)})"
                    + (f"; automatisch bessere Variante gewählt ({att[-1]['spine']})" if tried > 1 else "") + ".",
                    "Seitenbild prüfen; ggf. neu aufnehmen"))
    elif tried > 1:
        out.append(("info", "falz_korrigiert",
                    f"Falz zunächst falsch erkannt, automatisch korrigiert (Variante „{f['attempts'][-1]['spine']}“).", ""))
    # Gegenstände
    occ, core = li.get("occluded", 0.0), li.get("occluded_core", 0.0)
    if core > 0.06:
        out.append(("warn" if core < 0.15 else "error", "gegenstand_auf_text",
                    f"Gegenstand verdeckt {_fmt_pct(core)} der Seite (Text darunter fehlt).",
                    "Beschwerer an den Rand legen und neu aufnehmen"))
    # Geometrie
    th = abs(m["pose"].get("theta", 0.0))
    if th > 10:
        out.append(("warn", "stark_gedreht", f"Buch stark gedreht ({th:.0f}°).", "gerader legen"))
    if me["ptype"] in ("text", "mixed", "chapter"):
        if m["n_lines"] < 5:
            out.append(("warn", "wenig_zeilen", f"Nur {m['n_lines']} Textzeilen erkannt – Entzerrung geschätzt.", "prüfen"))
        elif m["rms"] > 2.8:
            out.append(("warn", "zeilen_wellig", f"Zeilen nach Entzerrung nicht ganz gerade (Restfehler {m['rms']:.1f} px).",
                        "Buch flacher drücken / neu aufnehmen"))
    if size_ref and me.get("mode") not in ("fullbleed", "spread"):
        w, h = me["W"], me["H"]
        if abs(w - size_ref[0]) / size_ref[0] > 0.18 or abs(h - size_ref[1]) / size_ref[1] > 0.12:
            out.append(("warn", "groesse_weicht_ab",
                        f"Seitengröße weicht von den anderen ab ({w}×{h} statt ≈{size_ref[0]:.0f}×{size_ref[1]:.0f}).",
                        "Rand/Ecken prüfen"))
    # Doppelcheck vor dem PDF: Fragmente, Modus
    fr = li.get("fragments") or {}
    if fr.get("removed"):
        out.append(("info", "fragmente_entfernt", f"{fr['removed']} Störfragment(e) außerhalb von Text/Bild entfernt "
                    f"({fr['removed_area'] * 100:.2f} % der Seite).", "Seitenbild prüfen, falls dort etwas fehlen könnte"))
    if fr.get("left"):
        out.append(("warn", "fragment_rest", f"{fr['left']} größere(s) Fragment(e) außerhalb von Text/Bild nicht entfernt "
                    f"({fr['left_area'] * 100:.1f} % der Seite) – Gegenstand oder Randschatten?",
                    "Seite prüfen; ist es Inhalt (Poster/Foto), Modus 'fullbleed' setzen, sonst neu aufnehmen"))
    mode = me.get("mode", "normal")
    part_single = f.get("partner_not_spread", True)
    if me.get("mode_auto") == "spread?" and mode != "spread":
        out.append(("info" if mode == "normal" and not me.get("mode_manual") and part_single else "warn", "doppelseite_moeglich", "Das Bild läuft bis zum Falz – vermutlich eine Doppelseite/Ausklappseite.",
                    "Modus 'spread' setzen (Seiten → Detail → Modus), damit sie nicht am Falz geteilt wird"))
    if mode == "spread" and not me.get("mode_manual") and f.get("spread"):
        out.append(("info", "doppelseite_auto", "Doppelseite automatisch als ein breites Bild behandelt.", "bei Fehlalarm Modus 'normal' setzen"))
    if mode == "fullbleed" and not me.get("mode_manual"):
        out.append(("info", "vollbild_auto", f"Vollbild automatisch erkannt ({me.get('mode_reason')}): keine Randbereinigung.", "bei Fehlalarm Modus 'normal' setzen"))
    # Licht
    if li.get("glare", 0) > 0.012:
        out.append(("warn", "glanz", f"Glanz/Reflexe auf {li['glare']:.1%} der Seite.", "Lampe dunkler oder Buch leicht kippen"))
    if li.get("unevenness_after", 0) > 0.07:
        out.append(("warn", "licht_ungleich", f"Beleuchtung nach Korrektur ungleichmäßig ({li['unevenness_after']:.1%}).", "Licht prüfen"))
    # Aufnahme: Buch angeschnitten
    if raw:
        rep = raw.get("report") or {}
        if rep.get("touches"):
            out.append(("warn", "angeschnitten", "Buch reicht bis an den Bildrand: " + ", ".join(rep["touches"]) + ".",
                        "Buch weiter in die Bildmitte schieben"))
    return out


def label_issues(pages, labels) -> list[tuple[int, str, str, str, str]]:
    """Seitenzahlen-Folge: Sprünge/Dubletten. Rückgabe (pos, severity, code, message, action)."""
    out = []
    prev = None   # (pos, value)
    for i, (p, (lab, c)) in enumerate(zip(pages, labels), 1):
        if lab and lab.isdigit() and c >= 0.6:
            v = int(lab)
            if prev:
                dpos, dv = i - prev[0], v - prev[1]
                if dv == 0 and dpos == 1:
                    out.append((i, "warn", "seitenzahl_doppelt", f"Seitenzahl {v} kommt doppelt vor.", "Aufnahme prüfen"))
                elif dv != dpos and dv > 0 and dpos > 0:
                    gap = dv - dpos
                    out.append((i, "warn", "seite_fehlt" if gap > 0 else "seitenzahl_sprung",
                                f"Zwischen Seite {prev[1]} und {v} {'fehlen ' + str(gap) + ' Seite(n)' if gap > 0 else 'stimmt die Reihenfolge nicht'}.",
                                "fehlende Seite nachscannen: scan --nach " + str(prev[0]) if gap > 0 else "Reihenfolge prüfen"))
                elif dv < 0:
                    out.append((i, "warn", "seitenzahl_rueckwaerts", f"Seitenzahl springt rückwärts ({prev[1]} → {v}).", "Reihenfolge prüfen"))
            prev = (i, v)
    return out


def collect(project, res, hocrs: dict | None = None, labels: list | None = None) -> list[Issue]:
    """Sammelt alle Probleme eines Projekts (nach process/export)."""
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
            files["analyse"] = str(dbg[0])
        if f and f.get("flat"):
            files["seite"] = f["flat"]
        for sev, code, msg, act in page_issues(f, raw, ref):
            issues.append(Issue(pos, p.key, p.capture_id, sev, code, msg, act, p.label, files))
        if hocrs and p.key in hocrs and f and f.get("ok") and f["measure"]["ptype"] in ("text", "chapter"):
            conf = O.mean_conf(hocrs[p.key])
            if conf < 0.7:
                issues.append(Issue(pos, p.key, p.capture_id, "warn", "ocr_unsicher",
                                    f"Texterkennung unsicher ({conf:.0%}).", "schärfer/heller neu aufnehmen", p.label, files))
    if labels:
        for pos, sev, code, msg, act in label_issues(pages, labels):
            p = pages[pos - 1]
            issues.append(Issue(pos, p.key, p.capture_id, sev, code, msg, act, p.label,
                                {"raw": str(project.root / p.file)}))
    issues.sort(key=lambda i: (SEV_ORDER[i.severity], i.pos))
    (project.root / "cache" / "issues.json").write_text(json.dumps([asdict(i) for i in issues], indent=1, ensure_ascii=False))
    return issues


def print_issues(project, issues: list[Issue], title: str = "Prüfergebnis", limit: int = 40) -> None:
    if not issues:
        console.print("[green]✓ Alles unauffällig – keine Probleme gefunden.[/]")
        return
    n_err = sum(i.severity == "error" for i in issues)
    n_warn = sum(i.severity == "warn" for i in issues)
    t = Table(title=f"{title}: {n_err} Fehler, {n_warn} Warnungen", show_lines=False)
    for c in ("", "Pos", "Seite", "Scan", "Problem", "Vorschlag"):
        t.add_column(c, overflow="fold")
    shown = [i for i in issues if i.severity != "info"][:limit]
    for i in shown:
        t.add_row(SEV_ICON[i.severity], str(i.pos), i.label or "–", f"s{i.capture:06d}", i.message, i.action)
    console.print(t)
    if len(issues) > len(shown):
        console.print(f"[dim]… {len([x for x in issues if x.severity != 'info']) - len(shown)} weitere, siehe Bericht.[/]")
    worst = next((i for i in issues if i.severity == "error"), None) or next((i for i in issues if i.severity == "warn"), None)
    if worst:
        console.print(f"Prüfen: [bold]open {worst.files.get('analyse') or worst.files.get('raw')}[/]")
    console.print(f"Neu aufnehmen: [bold]./bookscan-run scan {project.name} --ersetze <Pos>[/]   "
                  f"(Pos. aus der Tabelle)   ·   Neu berechnen: [bold]./bookscan-run export {project.name} --force[/]")


def issues_markdown(issues: list[Issue], project_name: str) -> list[str]:
    md = []
    if not issues:
        return ["Keine – alles im grünen Bereich ✓"]
    md += ["| | Pos. | Seite | Scan | Problem | Vorschlag | Dateien |", "|---|---|---|---|---|---|---|"]
    ico = {"error": "✗", "warn": "!", "info": "i"}
    for i in issues:
        links = " · ".join(f"[{k}]({v})" for k, v in i.files.items())
        redo = f"`./bookscan-run scan {project_name} --ersetze {i.pos}`" if i.severity != "info" else ""
        md.append(f"| {ico[i.severity]} | {i.pos} | {i.label or '–'} | s{i.capture:06d} | {i.message} | {i.action} {redo} | {links} |")
    return md


def offer_rescan(project, issues: list[Issue]) -> int | None:
    """Fragt (nur in einem Terminal), ob eine problematische Seite sofort neu aufgenommen werden soll."""
    errs = [i for i in issues if i.severity in ("error", "warn")]
    if not errs or not sys.stdin.isatty():
        return None
    from rich.prompt import Prompt
    ans = Prompt.ask("Seite jetzt neu aufnehmen? Position eingeben (Enter = nein)", default="")
    if ans.strip().isdigit():
        return int(ans)
    return None
