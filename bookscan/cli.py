"""Befehlszeile: ./bookscan-run <befehl> …   (ohne Befehl: interaktives Menü)"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from rich.console import Console
from rich.prompt import Confirm, IntPrompt, Prompt
from rich.table import Table

from .config import DEFAULTS, MOTTO, SCANS_ROOT, VARIANTS
from .project import Project

console = Console()


def _open(name: str) -> Project:
    return Project.open(name)


def cmd_doctor(a):
    from .doctor import run_doctor
    return 0 if run_doctor(test_camera=not a.no_camera) else 1


def cmd_probe(a):
    from .doctor import probe_pedal
    probe_pedal(a.seconds)


def cmd_new(a):
    p = Project.create(a.name, Path(a.base) if a.base else None, layout=a.layout)
    for k in ("title", "author", "year", "publisher", "isbn", "language", "keywords"):
        v = getattr(a, k, None)
        if v:
            p.set_meta(k, v)
    p.write_json_mirror()
    console.print(f"[green]Projekt angelegt:[/] {p.root}  (Layout: {p.setting('layout')})")


def cmd_list(a):
    t = Table(title=f"Projekte in {SCANS_ROOT}")
    for c in ("Name", "Seiten", "Aufnahmen", "Layout", "Zuletzt"):
        t.add_column(c)
    for path in Project.list_all():
        p = Project(path)
        s = p.summary()
        t.add_row(s["name"], str(s["pages"]), str(s["captures"]), s["layout"], s["last"] or "–")
        p.db.close()
    console.print(t)


def cmd_info(a):
    p = _open(a.project)
    s = p.summary()
    console.print_json(json.dumps({**s, "metadata": p.metadata(), "settings": p.settings()}, default=str))


def cmd_scan(a):
    from .scan import ScanSession
    p = _open(a.project)
    issues = ScanSession(p, mode=a.mode, layout=a.layout, after=a.nach, replace=a.ersetze, preview=not a.no_preview).run()
    if issues and not a.no_preview:
        _rescan_loop(str(Project.open(a.project).root), issues)


def cmd_process(a):
    from . import pipeline
    p = _open(a.project)
    res = pipeline.run(p, only_new=not a.force)
    lay = res.layout
    console.print(f"[green]{len(res.renders)} Seiten verarbeitet[/] · Seitengröße {lay['canvas']} · "
                  f"Jitter Median {lay.get('jitter_median_mm') or 0:.2f} mm")


def _rescan_loop(name_or_path: str, issues):
    """Bietet nach einer Prüfung an, problematische Seiten sofort neu aufzunehmen."""
    from .scan import ScanSession
    from . import verify as V
    while True:
        p = _open(name_or_path)
        pos = V.offer_rescan(p, issues)
        if pos is None:
            p.close()
            return
        p.db.close()
        issues = ScanSession(Project(p.root), replace=pos).run() or []
        V.print_issues(Project.open(str(p.root)), issues, "Prüfung nach dem Neuaufnehmen")


def cmd_check(a):
    """Verarbeitet (inkrementell) und prüft alle Seiten auf Auffälligkeiten."""
    from . import pipeline, verify as V
    p = _open(a.project)
    res = pipeline.run(p, only_new=not a.force)
    hocrs = None
    issues = V.collect(p, res, hocrs, None)
    V.print_issues(p, issues, "Prüfung")
    if not a.no_ask:
        _rescan_loop(str(p.root), issues)


def cmd_export(a):
    from .export import export
    p = _open(a.project)
    if a.force:
        import shutil
        for sub in ("cache/geometry", "cache/render"):
            shutil.rmtree(p.root / sub, ignore_errors=True)
            (p.root / sub).mkdir(parents=True, exist_ok=True)
    variants = a.variants.split(",") if a.variants else VARIANTS
    out = export(p, variants=variants, ocr=not a.no_ocr)
    console.rule("[green]Fertig")
    for k, v in out.items():
        console.print(f"  {k:14} {v}")
    from . import verify as V
    issues = getattr(p, "last_issues", [])
    V.print_issues(p, issues)
    if not a.no_ask:
        _rescan_loop(str(p.root), issues)


def cmd_pages(a):
    p = _open(a.project)
    t = Table(title=f"{p.name} – Seiten")
    for c in ("Pos", "Seite", "Scan", "Teil", "Typ"):
        t.add_column(c)
    for i, pg in enumerate(p.pages(), 1):
        t.add_row(str(i), (pg.label or "–") + ("?" if pg.label and (pg.label_conf or 0) < 0.6 else ""),
                  f"s{pg.capture_id:06d}", pg.part, pg.ptype or "–")
    console.print(t)


def cmd_meta(a):
    p = _open(a.project)
    for k in ("title", "author", "year", "publisher", "isbn", "language", "keywords"):
        v = getattr(a, k)
        if v is not None:
            p.set_meta(k, v)
    console.print(p.metadata())
    p.write_json_mirror()


def cmd_set(a):
    p = _open(a.project)
    if a.key not in DEFAULTS:
        console.print(f"[red]Unbekannte Einstellung {a.key}. Möglich: {', '.join(DEFAULTS)}")
        return 1
    try:
        val = json.loads(a.value)
    except json.JSONDecodeError:
        val = a.value
    p.set_setting(a.key, val)
    console.print(f"{a.key} = {val!r}")


def _page_at(p: Project, pos: int):
    pages = p.pages()
    if not 1 <= pos <= len(pages):
        raise SystemExit(f"Position {pos} gibt es nicht (1..{len(pages)})")
    return pages[pos - 1]


def cmd_label(a):
    p = _open(a.project)
    pg = _page_at(p, a.pos)
    ov = dict(pg.overrides)
    if a.label in ("-", "auto"):
        ov.pop("label", None)
    else:
        ov["label"] = a.label
    p.update_page(pg.id, overrides=ov)
    console.print(f"Position {a.pos}: Seitenzahl {'automatisch' if a.label in ('-', 'auto') else a.label}")


def cmd_type(a):
    p = _open(a.project)
    pg = _page_at(p, a.pos)
    ov = dict(pg.overrides)
    if a.ptype == "auto":
        ov.pop("ptype", None)
    else:
        ov["ptype"] = a.ptype
    p.update_page(pg.id, overrides=ov)
    console.print(f"Position {a.pos}: Typ {a.ptype}")


def cmd_stitch(a):
    p = _open(a.project)
    if a.aus:
        p.set_stitch(None, clear_at=a.pos[0])
        console.print("Gruppe aufgehoben.")
    else:
        caps = p.set_stitch(a.pos)
        console.print(f"Aufnahmen {caps} werden beim nächsten `export` zu einer Ausklappseite zusammengesetzt.")


def cmd_mode(a):
    p = _open(a.project)
    pos = p.set_page_mode(a.pos, a.mode)
    names = {"auto": "automatisch", "normal": "normale Textseite", "fullbleed": "Vollbild/Poster (keine Randbereinigung, eigene Größe)",
             "spread": "Doppelseite als EIN breites Bild (kein Schnitt am Falz)"}
    console.print(f"Position {', '.join(map(str, pos))}: {names[a.mode]} – wirkt beim nächsten `export`.")


def cmd_move(a):
    p = _open(a.project)
    p.move_position(a.pos, a.nach)
    p.rebuild_seiten()
    console.print(f"Seite {a.pos} → nach {a.nach}")


def cmd_delete(a):
    p = _open(a.project)
    pg = _page_at(p, a.pos)
    if a.aufnahme:
        p.trash_capture(pg.capture_id)
    else:
        p.trash_position(a.pos)
    p.rebuild_seiten()
    console.print("In den Papierkorb gelegt (wiederherstellen mit restore).")


def cmd_restore(a):
    p = _open(a.project)
    p.restore_capture(a.scan)
    p.rebuild_seiten()
    console.print(f"Scan s{a.scan:06d} wiederhergestellt.")


def cmd_calibrate(a):
    """Lampenprofil: weißes Blatt auflegen, pro Lampenstufe aufnehmen."""
    from .camera import Camera
    from . import light as Lt
    p = _open(a.project)
    s = p.settings()
    cam = Camera(s["camera_name"], s["width"], s["height"])
    cam.warmup(s["warmup_s"])
    console.print(f"Weißes Blatt (Größe ≥ Buch) auflegen, Lampe auf Stufe [bold]{a.level}[/]. Enter drücken …")
    input()
    frames = []
    _, seq, _ = cam.latest()
    for _ in range(6):
        f, seq, _ = cam.wait_new(seq)
        frames.append(f)
        time.sleep(0.2)
    cam.release()
    prof = Lt.build_lamp_profile(frames)
    path = p.root / "calibration" / f"lamp_{a.level}.npz"
    Lt.save_profile(path, prof, a.level)
    console.print(f"[green]Lampenprofil gespeichert:[/] {path}")


def _load_issues(p: Project):
    from .verify import Issue
    f = p.root / "cache" / "issues.json"
    if not f.exists():
        return []
    return [Issue(**d) for d in json.loads(f.read_text())]


def cmd_ui(a):
    from .server import serve
    serve(port=a.port, open_browser=not a.no_browser)


def cmd_menu(_a=None):
    console.rule(f"[bold]jansbookscanner[/] · {MOTTO}")
    projects = Project.list_all()
    choices = [pp.name for pp in projects]
    console.print("Projekte: " + (", ".join(choices[:10]) if choices else "noch keine"))
    name = Prompt.ask("Projekt (Name, neu = neues Projekt)", default=choices[0] if choices else "neu")
    if name == "neu" or name not in choices:
        if name == "neu":
            name = Prompt.ask("Name des neuen Projekts (z. B. Buchtitel)")
        layout = Prompt.ask("Layout", choices=["double", "single"], default="double")
        base = Prompt.ask("Basisordner", default=str(SCANS_ROOT))
        p = Project.create(name, Path(base), layout=layout)
        author = Prompt.ask("Autor (optional)", default="")
        if author:
            p.set_meta("author", author)
        console.print(f"[green]Angelegt:[/] {p.root}")
    else:
        p = Project.open(name)
    while True:
        s = p.summary()
        console.rule(f"{s['name']} · {s['pages']} Seiten · {s['layout']}")
        act = Prompt.ask("Aktion", choices=["scan", "einfügen", "ersetzen", "export", "seiten", "meta", "ende"], default="scan")
        if act == "ende":
            break
        if act in ("scan", "einfügen", "ersetzen"):
            from .scan import ScanSession
            after = IntPrompt.ask("Nach welcher Seite einfügen?") if act == "einfügen" else None
            repl = IntPrompt.ask("Welche Seite ersetzen?") if act == "ersetzen" else None
            mode = Prompt.ask("Modus", choices=["auto", "manual"], default=p.setting("mode"))
            p.db.close()
            ScanSession(Project(p.root), mode=mode, after=after, replace=repl).run()
            p = Project(p.root)
            _rescan_loop(str(p.root), [i for i in __import__("json").loads((p.root / "cache" / "issues.json").read_text())
                                       and []] if False else _load_issues(p))
        elif act == "export":
            from .export import export
            out = export(p)
            for k, v in out.items():
                console.print(f"  {k:14} {v}")
        elif act == "seiten":
            cmd_pages(argparse.Namespace(project=str(p.root)))
        elif act == "meta":
            for k in ("title", "author", "year", "publisher", "isbn", "language", "keywords"):
                v = Prompt.ask(k, default=p.get_meta(k, "") or "")
                p.set_meta(k, v)
            if Confirm.ask("Speichern?", default=True):
                p.write_json_mirror()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bookscan", description=f"jansbookscanner – {MOTTO}")
    sub = ap.add_subparsers(dest="cmd")

    x = sub.add_parser("ui", help="Weboberfläche starten (http://127.0.0.1:8765)")
    x.add_argument("--port", type=int, default=8765)
    x.add_argument("--no-browser", action="store_true")
    x.set_defaults(fn=cmd_ui)

    x = sub.add_parser("doctor", help="Systemcheck (Werkzeuge, Kamera, Licht)")
    x.add_argument("--no-camera", action="store_true")
    x.set_defaults(fn=cmd_doctor)

    x = sub.add_parser("probe-pedal", help="Zeigt, was das Fußpedal sendet")
    x.add_argument("--seconds", type=int, default=30)
    x.set_defaults(fn=cmd_probe)

    x = sub.add_parser("new", help="Neues Projekt")
    x.add_argument("name")
    x.add_argument("--layout", choices=["double", "single"], default=None)
    x.add_argument("--base", help=f"Basisordner (Standard {SCANS_ROOT})")
    for k in ("title", "author", "year", "publisher", "isbn", "language", "keywords"):
        x.add_argument(f"--{k}")
    x.set_defaults(fn=cmd_new)

    sub.add_parser("list", help="Projekte auflisten").set_defaults(fn=cmd_list)

    x = sub.add_parser("info", help="Projektinfo")
    x.add_argument("project")
    x.set_defaults(fn=cmd_info)

    x = sub.add_parser("scan", help="Scannen (Vorschaufenster, Auto/Manuell, Pedal)")
    x.add_argument("project")
    x.add_argument("--mode", choices=["auto", "manual"])
    x.add_argument("--layout", choices=["double", "single"])
    x.add_argument("--nach", type=int, help="Neue Seiten nach Position N einfügen (0 = vorne)")
    x.add_argument("--ersetze", type=int, help="Aufnahme der Position N ersetzen")
    x.add_argument("--no-preview", action="store_true")
    x.set_defaults(fn=cmd_scan)

    x = sub.add_parser("process", help="Seiten entzerren/korrigieren/setzen (ohne PDF)")
    x.add_argument("project")
    x.add_argument("--force", action="store_true")
    x.set_defaults(fn=cmd_process)

    x = sub.add_parser("export", help="PDFs (Farbe/Grau/SW) mit OCR, Volltext, Bericht")
    x.add_argument("project")
    x.add_argument("--variants", help="z. B. farbe,grau")
    x.add_argument("--no-ocr", action="store_true")
    x.add_argument("--force", action="store_true", help="Geometrie und Render neu berechnen")
    x.add_argument("--no-ask", action="store_true", help="nicht nach dem Neuaufnehmen fragen")
    x.set_defaults(fn=cmd_export)

    x = sub.add_parser("check", help="Seiten prüfen: Falz, Gegenstände, Licht, Seitenzahlen – mit Option zum Neuscannen")
    x.add_argument("project")
    x.add_argument("--force", action="store_true", help="alles neu berechnen")
    x.add_argument("--no-ask", action="store_true")
    x.set_defaults(fn=cmd_check)

    x = sub.add_parser("pages", help="Seitenliste")
    x.add_argument("project")
    x.set_defaults(fn=cmd_pages)

    x = sub.add_parser("meta", help="Metadaten setzen")
    x.add_argument("project")
    for k in ("title", "author", "year", "publisher", "isbn", "language", "keywords"):
        x.add_argument(f"--{k}")
    x.set_defaults(fn=cmd_meta)

    x = sub.add_parser("set", help="Einstellung setzen (JSON-Wert)")
    x.add_argument("project")
    x.add_argument("key")
    x.add_argument("value")
    x.set_defaults(fn=cmd_set)

    x = sub.add_parser("label", help="Gedruckte Seitenzahl für Position setzen (auto = automatisch)")
    x.add_argument("project")
    x.add_argument("pos", type=int)
    x.add_argument("label")
    x.set_defaults(fn=cmd_label)

    x = sub.add_parser("type", help="Seitentyp überschreiben: text|image|blank|chapter|mixed|auto")
    x.add_argument("project")
    x.add_argument("pos", type=int)
    x.add_argument("ptype", choices=["text", "image", "blank", "chapter", "mixed", "auto"])
    x.set_defaults(fn=cmd_type)

    x = sub.add_parser("stitch", help="Ausklappseite aus mehreren Aufnahmen zusammensetzen (Positionen angeben)")
    x.add_argument("project")
    x.add_argument("pos", type=int, nargs="+")
    x.add_argument("--aus", action="store_true", help="Gruppe an der ersten Position aufheben")
    x.set_defaults(fn=cmd_stitch)
    x = sub.add_parser("mode", help="Seitenmodus: auto | normal | fullbleed (Vollbild/Poster) | spread (Bild über den Falz)")
    x.add_argument("project")
    x.add_argument("pos", type=int)
    x.add_argument("mode", choices=["auto", "normal", "fullbleed", "spread"])
    x.set_defaults(fn=cmd_mode)

    x = sub.add_parser("move", help="Seite verschieben")
    x.add_argument("project")
    x.add_argument("pos", type=int)
    x.add_argument("nach", type=int)
    x.set_defaults(fn=cmd_move)

    x = sub.add_parser("delete", help="Seite (oder ganze Aufnahme) in den Papierkorb")
    x.add_argument("project")
    x.add_argument("pos", type=int)
    x.add_argument("--aufnahme", action="store_true")
    x.set_defaults(fn=cmd_delete)

    x = sub.add_parser("restore", help="Aufnahme wiederherstellen (Scan-Nummer)")
    x.add_argument("project")
    x.add_argument("scan", type=int)
    x.set_defaults(fn=cmd_restore)

    x = sub.add_parser("calibrate", help="Lampenprofil aufnehmen (weißes Blatt)")
    x.add_argument("project")
    x.add_argument("--level", default="1")
    x.set_defaults(fn=cmd_calibrate)

    a = ap.parse_args(argv)
    if not a.cmd:
        return cmd_menu()
    return a.fn(a) or 0


if __name__ == "__main__":
    sys.exit(main())
