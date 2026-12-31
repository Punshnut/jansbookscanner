"""Command line: jbs <command> ... (alias jansbookscanner; without a command: web UI)."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import webbrowser
import time
from pathlib import Path

from rich.console import Console
from rich.prompt import Confirm, IntPrompt, Prompt
from rich.table import Table

from ..core.keys import pause_key
from ..core.system import end_orphaned_workers, exit_cleanly_on_signals
from ..core import prefs
from ..core.config import DEFAULTS, META_KEYS, MOTTO, SCANS_ROOT, VARIANTS, validate_setting
from ..core.project import Project
from ..core import finished as FIN

console = Console()
MODE_TEXT = {"auto": "automatic", "normal": "normal text page",
             "fullbleed": "full-bleed/poster (no border cleanup, own size)",
             "spread": "double page as ONE wide image (no cut at the gutter)"}


def _open(name: str) -> Project:
    return Project.open(name)


def _page_at(project: Project, pos: int):
    pages = project.pages()
    if not 1 <= pos <= len(pages):
        raise SystemExit(f"Position {pos} does not exist (1..{len(pages)})")
    return pages[pos - 1]


# ---------------------------------------------------------------- setup & information
def cmd_doctor(a):
    from .doctor import run_doctor
    return 0 if run_doctor(test_camera=not a.no_camera) else 1


def cmd_version(a):
    """Print the version; with --check, refresh the release information in the background and wait up to 6 s for it."""
    from ..core import update as UP
    st = UP.status()
    console.print(f"jansbookscanner {st['current']}")
    if a.check:
        if not st["enabled"]:
            console.print("The update check is switched off (JBS_NO_UPDATE_CHECK or ~/Scans/.no-update-check).")
            return
        UP.refresh(force=True)
        for _ in range(60):
            time.sleep(0.1)
            if not UP.status()["checking"]:
                break
        st = UP.status()
        if st["latest"] is None:
            console.print(f"Could not reach GitHub ({st['error'] or 'no answer'}). Releases: {st['url']}")
        elif st["newer"]:
            console.print(f"[green]New version {st['latest']} is available:[/green] {st['url']}")
        else:
            console.print(f"Up to date (latest release: {st['latest']}).")


def cmd_probe(a):
    from .doctor import probe_pedal
    probe_pedal(a.seconds)


def cmd_new(a):
    p = Project.create(a.name, Path(a.base) if a.base else None, layout=a.layout)
    if a.like:
        model = _open(a.like)
        taken = p.copy_setup_from(model)
        model.db.close()
        console.print(f"[dim]Settings of {model.name} taken over ({len(taken)}).[/]")
    elif a.profile:
        from ..core import profiles
        try:
            profiles.apply(p, a.profile)
        except KeyError as e:
            console.print(f"[red]{str(e).strip(chr(39))}[/red]")
            return 1
    from ..output import bibinfo
    if a.profile in ("bulk", "document"):
        p.set_meta("details", "document")
    for k in META_KEYS:
        if getattr(a, k, None):
            try:
                p.set_meta(k, bibinfo.checked(k, getattr(a, k)))
            except ValueError as e:
                console.print(f"[red]{k}: {e}[/red] (left empty)")
    p.write_json_mirror()
    console.print(f"[green]Project created:[/] {p.root}  (layout: {p.setting('layout')})")


def _mb(x: float) -> str:
    return f"{x / 1024:.1f} GB" if x >= 1024 else f"{x:.0f} MB" if x >= 1 or not x else f"{max(1, round(x * 1024))} KB"


def _files_state(p: Project) -> str:
    """"never exported", "up to date" or what is behind (PDF / text)."""
    from ..output import stale
    if not FIN.exported(p.root):
        return "never exported"
    behind = [g for g, items in stale.by_group(p).items() if items]
    return "behind: " + " + ".join(behind) if behind else "up to date"


def cmd_list(_a):
    from ..core import storage
    t = Table(title=f"Projects in {SCANS_ROOT}")
    for c in ("Name", "Pages", "Size", "Files", "Last"):
        t.add_column(c, justify="right" if c in ("Pages", "Size") else "left", no_wrap=True, overflow="ellipsis", min_width=5)
    total = 0.0
    for path in Project.list_all():
        p = Project(path)
        s = p.summary()
        size = storage.total_mb(path, ttl=0)
        total += size
        t.add_row(s["name"], str(s["pages"]), _mb(size), _files_state(p), (s["last"] or "-")[:10])
        p.db.close()
    console.print(t)
    console.print(f"[dim]{_mb(total)} in all. `jbs storage` shows where it goes, `jbs bin list` the books in the bin.[/]")


def cmd_info(a):
    from ..core import storage
    p = _open(a.project)
    console.print_json(json.dumps({**p.summary(), "size_mb": storage.total_mb(p.root, ttl=0), "files": _files_state(p), "metadata": p.metadata(), "settings": p.settings()}, default=str))


def cmd_pack(a):
    from ..core import archive
    out = archive.pack(_open(a.project), a.out)
    console.print(f"Saved: {out} ({out.stat().st_size / 1e6:.0f} MB)")
    return 0


def cmd_backup(a):
    """Backups with several states: list | run [BOOK] | states BOOK | restore BOOK [--state DATE] [--back] | verify BOOK. The folder is the setting backup_dir."""
    from ..core import backup as BK, places as PL
    act, when = a.action or "list", lambda ts: time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) if ts else "never"
    if act == "list":
        ov = BK.overview()
        table = Table(title="Backups")
        for c in ("Book", "Last backup", "States", "Folder"):
            table.add_column(c, overflow="fold")
        for b in ov["books"]:
            table.add_row(b["name"], ("never" if not b["at"] else when(b["at"]) + (" (changed since)" if b["due"] else "")) if b["folder"] else "-", str(b["states"] or ""),
                          (b["folder"] + ("" if b["ok"] else " (not connected)") + (" (same disk as the book)" if b["same_disk"] else "")) if b["folder"] else "no backup: jbs set BOOK backup_dir FOLDER")
        console.print(table)
        for t in ov["places"]:
            for o in t["others"]:
                console.print(f"Only in the backup: {o['name']} ({len(o['states'])} states, {t['shelf']})")
        return 0
    if act == "run":
        names, rc = [a.project] if a.project else [b["name"] for b in BK.overview()["books"] if b["folder"]], 0
        if not names:
            console.print("No folder for backups is set: jbs set all backup_dir FOLDER")
        for name in names:
            p = _open(name)
            try:
                r = BK.run(p)
                console.print(f"{name}: " + (f"new state, {r['copied_mb']:.0f} MB copied, {r['states']} states kept" if r["new"] else "nothing has changed since the last state"))
                for x in r["left_out"]:
                    console.print(f"  left out, too large for this drive (FAT): {x}")
            except (ValueError, OSError) as e:
                console.print(f"{name}: {e}")
                rc = 1
            finally:
                p.db.close()
        return rc
    if not a.project:
        console.print("Which book?")
        return 2
    home = None
    if PL.find(a.project):
        p = _open(a.project)
        home = BK.home_of(p)
        p.db.close()
    if home is None:                                            # a book that is no longer here
        home = next((Path(t["shelf"]) / o["name"] for t in BK.overview()["places"] for o in t["others"] if o["name"] == a.project), None)
    rows = BK.states(home) if home else []
    if not rows:
        console.print("No backup of this book is within reach")
        return 1
    if act == "states":
        for s in rows:
            console.print(f"{s['id']}  {s['pages']} pages, {s['raw']} pictures, {s['mb']:.0f} MB" + (", with finished files" if s["finished"] else ""))
        return 0
    if act == "verify":
        r = BK.verify(home)
        console.print(f"{r['files']} files read, " + ("all are whole" if not r["bad"] else f"{len(r['bad'])} damaged or missing: {', '.join(r['bad'][:10])}"))
        return 1 if r["bad"] else 0
    state = next((s["id"] for s in rows if s["id"].startswith(a.state or "")), None)
    if state is None:
        console.print(f"No such state: {a.state}")
        return 1
    if a.back and not a.yes and input(f"The present book {a.project} goes into the bin, the state {state} takes its place. Type yes: ").strip().lower() != "yes":
        console.print("Nothing changed.")
        return 1
    console.print(f"Brought back: {BK.restore(home, state, a.back)}")
    return 0


def cmd_unpack(a):
    from ..core import archive
    target = archive.unpack(Path(a.archive).expanduser(), SCANS_ROOT.expanduser(), a.name)
    console.print(f"Restored: {target} - the pages and PDFs are computed again with `jbs export {target.name}`")
    return 0


def cmd_separator(a):
    """`jbs separator`: a sheet to lay between two documents."""
    from ..output import documents
    console.print(f"Saved: {documents.separator_sheet(Path(a.out).expanduser())}")
    return 0


def cmd_labels(a):
    from ..output import labels
    books = []
    for path in Project.list_all():
        p = Project(path)
        books.append({"name": p.name, **{k: p.get_meta(k) for k in ("title", "author", "editor", "year", "isbn")}})
        p.db.close()
    console.print(f"Saved: {labels.sheet(books, Path(a.out).expanduser())} ({len(books)} labels)")
    return 0


def cmd_fsck(a):
    from ..core import fsck
    p = _open(a.project)
    if a.seal:
        n = fsck.seal(p)
        console.print(f"Sealed {n} raw pictures ({fsck.SEAL}). `jbs fsck` now notices every change.")
        return 0
    res = fsck.check(p, deep=a.deep)
    for lvl, msg in res:
        console.print(("[red]error[/red] " if lvl == "error" else "[yellow]note[/yellow]  ") + msg)
    errors = sum(1 for lvl, _ in res if lvl == "error")
    if not res:
        console.print("[green]The project is sound.[/green]" + ("" if (p.root / fsck.SEAL).is_file() else " (Not sealed yet: `jbs fsck --seal` records checksums of the raw pictures.)"))
    return 1 if errors else 0


def cmd_report(a):
    from ..core import report
    p = _open(a.project) if a.project else None
    path = report.build(p, Path(a.out).expanduser() if a.out else None)
    console.print(f"Written: {path}")
    console.print("It holds no pictures, no text and no title or author. Attach it to a GitHub issue: "
                  "https://github.com/Punshnut/jansbookscanner/issues")
    return 0


def cmd_mat(a):
    from ..output import mat
    out = mat.build(Path(a.out).expanduser() if a.out else SCANS_ROOT.expanduser() / "jbs-calibration-mat.pdf", a.size)
    console.print(f"Written: {out}")
    console.print("Print it at 100 % (actual size, no 'fit to page'), measure the 100 mm bar with a ruler, and put it under the book: "
                  "the program reads the scale from its grid. A3 is best; on A4 the grid shows only next to a small book.")
    return 0


def cmd_profile(a):
    """`jbs profile`: list the profiles, save a project's settings as a new one, or apply one to a project."""
    from ..core import profiles
    if a.save:
        if not a.project:
            console.print("Give the project: jbs profile <project> --save <name>")
            return 1
        try:
            path = profiles.save_from_project(_open(a.project), a.save, "material" if a.material else "quality")
        except ValueError as e:
            console.print(f"[red]{e}[/red]")
            return 1
        console.print(f"Saved as profile '{a.save}': {path}  (apply it with: jbs profile <project> {a.save})")
        return 0
    if not a.project or a.list:
        for d in profiles.describe():
            console.print(f"[bold]{d['name']}[/bold] ({d['group']})  {d['title']} - {d['description']}")
        return 0
    p = _open(a.project)
    if not a.name:
        console.print("Give the profile name, e.g. `jbs profile <project> research` (list: `jbs profile --list`)")
        return 1
    try:
        ch = profiles.apply(p, a.name)
    except (KeyError, ValueError) as e:
        console.print(f"[red]{e}[/red]")
        return 1
    skipped = ch.pop("_skipped", [])
    for k, v in ch.items():
        console.print(f"{k}: {v['from']} -> {v['to']}")
    if skipped:
        console.print(f"[yellow]left alone (the book is already scanned): {', '.join(skipped)}[/yellow]")
    console.print(f"Profile '{a.name}' applied." if ch else f"Profile '{a.name}': nothing to change.")
    return 0


def cmd_benchmark(a):
    from ..output import benchmark
    p = _open(a.project)
    r = benchmark.run(p, a.label or "")
    for line in benchmark.delta(r["now"], r["before"]):
        console.print(line)
    return 0 if r["now"] else 1


def cmd_targets(a):
    """`jbs targets`: list, add or remove delivery targets (folder, Paperless-ngx, Calibre). Tokens are masked in the list."""
    from ..output import targets
    act = a.action or "list"
    if act == "list":
        for t in targets.load():
            shown = {k: ("***" if k == "token" else v) for k, v in t.items() if k not in ("name", "kind")}
            console.print(f"[bold]{t['name']}[/bold]  {t['kind']}  {shown}")
        if not targets.load():
            console.print("No targets yet. Example: jbs targets add papers --kind folder --path ~/Paperless/consume")
        return 0
    if act == "add":
        if not a.name:
            console.print("Give a name: jbs targets add NAME --kind folder|paperless|calibre ...")
            return 1
        what = [w for w in (a.what or "pdf").split(",") if w]
        try:
            targets.add(a.name, a.kind or "folder", path=a.path, url=a.url, token=a.token, library=a.library, what=what, subfolder=a.subfolder or None, tags=a.tags)
        except ValueError as e:
            console.print(f"[red]{e}[/red]")
            return 1
        console.print(f"Target '{a.name}' saved in {targets.file_path()}")
        return 0
    if act == "remove":
        console.print("removed" if targets.remove(a.name or "") else "no such target")
        return 0
    console.print("Actions: list, add, remove")
    return 1


def cmd_send(a):
    from ..output import targets
    p = _open(a.project)
    out = targets.outputs_from_disk(p)
    if not out:
        console.print("Nothing to send yet: export the project first (jbs export).")
        return 1
    try:
        for m in targets.deliver(a.target, out, p.metadata(), p.name):
            console.print(m)
    except KeyError as e:
        console.print(f"[red]{str(e).strip(chr(39))}[/red]")
        return 1
    return 0


def cmd_provenance(a):
    from ..output import provenance
    p = _open(a.project)
    try:
        path = provenance.build(p, a.sign)
    except RuntimeError as e:
        console.print(f"[red]{e}[/red]")
        return 1
    console.print(f"Seal written: {path}" + (" (signed)" if a.sign else ""))
    return 0


def cmd_verify_copy(a):
    from ..output import provenance
    p = _open(a.project)
    res = provenance.verify(p)
    for lvl, msg in res:
        console.print({"error": "[red]error[/red] ", "ok": "[green]ok[/green]    ", "note": "[yellow]note[/yellow]  "}[lvl] + msg)
    return 1 if any(l == "error" for l, _ in res) else 0


def cmd_lang(a):
    from .langcheck import broken, check, disagree, fork, new, show, tidy, too_long
    action = getattr(a, "action", None) or "check"
    if action == "tidy":
        off = tidy(write=True)
        console.print(f"[green]Rewrote {len(off)} language file(s): {', '.join(off)}[/]" if off else "[green]All language files are tidy.[/]")
        return 0
    if action in ("new", "fork", "show") and not a.code:
        console.print(f"[red]jbs lang {action} needs a language code[/]")
        return 2
    if action == "new":
        dest = new(a.code, a.name or "", a.base or "", getattr(a, "copy_from", "") or "", a.speech or "")
        console.print(f"Written: {dest}. Translate the values, never the keys; then `jbs lang tidy` and `jbs lang check`.")
        return 0
    if action == "fork":
        console.print(f"Written: {fork(a.code)} - the language is independent now (its base is let go).")
        return 0
    if action == "show":
        for mark, key, value in show(a.code):
            if a.only and mark != a.only:
                continue
            console.print(f"[{'green' if mark == 'own' else 'yellow' if mark == 'inherited' else 'red'}]{mark:9}[/] {key[:70]}  ->  {value[:70]}")
        return 0
    res = check()
    bad = 0
    for code, r in res.items():
        n = len(r["missing"])
        bad += n + len(r["extra"])
        via = f", {r['inherited']} inherited from {r['base']}" if r["base"] else ""
        console.print(f"[bold]{code}[/bold]: {r['total'] - n} of {r['total']} texts, {n} missing, {len(r['extra'])} not in English, {r['same_as_english']} identical to English{via}")
        for k in r["missing"][:10]:
            console.print(f"   missing: {k[:100]}")
    for code, keys in disagree().items():
        bad += len(keys)
        for k in keys[:5]:
            console.print(f"[yellow]{code}: translated differently in ui and server:[/] {k[:80]}")
    for code, keys in broken().items():
        bad += len(keys)
        for k in keys[:5]:
            console.print(f"[red]{code}: placeholders differ from English:[/] {k[:80]}")
    for code, keys in too_long().items():
        console.print(f"[dim]{code}: {len(keys)} short texts run much longer than in English (may overflow): {', '.join(k[:24] for k in keys[:3])} ...[/]")
    off = tidy()
    if off:
        bad += len(off)
        console.print(f"[yellow]Not written in the canonical way: {', '.join(off)} - run `jbs lang tidy`[/]")
    return 1 if bad else 0


def cmd_langdata(a):
    from ..core import langdata
    if a.action == "get":
        for pack in a.packs:
            try:
                path = langdata.download(pack)
                console.print(f"Loaded {pack}: {path}")
            except (ValueError, OSError) as e:
                console.print(f"[red]{pack}: {e}[/]")
                return 1
        return 0
    rows = langdata.status()
    show = [r for r in rows if a.all or r["languages"]]
    for r in show:
        console.print(f"{r['pack']:14} {r['size'] / 1e6:6.1f} MB  {'installed' if r['installed'] else 'not installed':14} {', '.join(r['languages'])}")
    console.print(f"{len(rows)} packs can be loaded from {langdata.manifest().get('base_url', '')}; `jbs langdata get <pack>` loads one (only on this command). --all lists all.")
    return 0


def cmd_camera_card(a):
    from ..core import cameracard
    print(cameracard.markdown(cameracard.info(_open(a.project) if a.project else None)))
    return 0


def cmd_preflight(a):
    from ..core import preflight
    items = preflight.run(_open(a.project))
    mark = {"ok": "[green]ok[/green]    ", "warn": "[yellow]check[/yellow] ", "bad": "[red]problem[/red]"}
    for i in items:
        console.print(f"{mark[i['level']]} {i['text']}" + (f"\n          -> {i['fix']}" if i["fix"] and i["level"] != "ok" else ""))
    return 1 if preflight.worst(items) == "bad" else 0


def cmd_reread(a):
    from ..text import second
    p = _open(a.project)
    with console.status("Reading every page a second time ..."):
        res = second.run_book(p, a.workers)
    if not res:
        console.print("No recognised text found: export the project first (jbs export).")
        return 1
    pos = {q.key: i for i, q in enumerate(p.pages(), 1)}
    total = sum(len(v) for v in res.values())
    console.print(f"{len(res)} pages read twice; the readings differ on {total} words.")
    worst = sorted(res.items(), key=lambda kv: -len(kv[1]))[:a.top]
    for k, d in worst:
        if d:
            console.print(f"  page {pos.get(k, '?'):>4}: {len(d):>3} words, e.g. " + ", ".join(f"{x[1]} / {x[2]}" for x in d[:3]))
    console.print("Open the page in the Text view and press Second opinion to go through them.")
    return 0


def cmd_orient(a):
    """`jbs orient`: report text pages that lie the wrong way round and recommend OCR languages for the detected script."""
    import subprocess
    from ..core.system import tool
    from ..text import orient
    p = _open(a.project)
    with console.status("Checking orientation and script of the text pages ..."):
        r = orient.run_book(p, a.workers)
    if not r["checked"]:
        console.print("No text pages checked: process the project first (jbs process).")
        return 1
    console.print(f"{r['checked']} text pages checked.")
    if r["turned"]:
        for pos, rot, conf in r["turned"][:30]:
            console.print(f"  [yellow]page {pos}[/yellow] seems turned by {rot} degrees (confidence {conf:.0f}) - rescan it the right way up, or fix the capture")
    else:
        console.print("[green]All pages stand the right way up.[/green]")
    try:
        langs = [x.strip() for x in subprocess.run([tool("tesseract"), "--list-langs"], capture_output=True, text=True, timeout=15).stdout.splitlines()[1:]]
    except Exception:  # noqa: BLE001
        langs = []
    for line in orient.recommend(r["scripts"], p.setting("ocr_langs"), langs) or [f"Script: {', '.join(k for k, _ in r['scripts'].most_common(2)) or 'Latin'} - the OCR languages ({p.setting('ocr_langs')}) are fine"]:
        console.print("  " + line)
    return 0


def cmd_sample(a):
    from ..core import sample
    p = sample.create(a.name)
    console.print(f"Sample book ready: {p.root}  ({len(p.pages())} pages). Open it with `jbs` and press Export, or run `jbs export {p.name}`.")
    return 0


def _free_up(a):
    """`jbs clean [BOOK] --what KINDS [--keep BOOKS] [--dry-run]`: these kinds out of one book or, without one, out of every book on every connected disk."""
    from ..core import freeing
    kinds = [k for k in a.what.split(",") if k]
    if any(k not in freeing.KINDS for k in kinds):
        console.print(f"Kinds: {', '.join(freeing.KINDS)}")
        return 2
    spare = {x for x in (a.keep or "").split(",") if x}
    only = _open(a.project).name if a.project else None
    data = freeing.plan()
    rows = [b for b in data["books"] if (only in (None, b["name"])) and not b["kept"] and b["name"] not in spare]
    per: dict[str, float] = {}
    t = Table(title="What would go")
    for c in ("Book", *kinds, "Together"):
        t.add_column(c, justify="right" if c != "Book" else "left")
    for b in rows:
        cells = [b["cells"].get(k) for k in kinds]
        for c in filter(None, cells):
            per[c["disk"]] = per.get(c["disk"], 0) + c["mb"]
        t.add_row(b["name"], *(_mb(c["mb"]) if c else "-" for c in cells), _mb(sum(c["mb"] for c in cells if c)))
    console.print(t)
    for d in data["disks"]:
        if per.get(d["name"]):
            console.print(f"{d['name'] or 'This computer'}: {d['free_gb']} GB free, afterwards about {d['free_gb'] + per[d['name']] * 1.048576 / 1000:.1f} GB")
    if a.dry_run or not per:
        return 0
    if not a.yes and not Confirm.ask("Remove it?", default=False):
        return 0
    for b in rows:
        mine = [k for k in kinds if k in b["cells"]]
        if mine:
            try:
                p = _open(b["name"])
                p.check_lock()
                console.print(f"[green]{b['name']}: freed {_mb(freeing.free(p.root, mine))}[/]")
            except (ValueError, RuntimeError) as e:
                console.print(f"[yellow]{b['name']}: {e}")
    return 0


def cmd_clean(a):
    """`jbs clean`: free disk space in three levels (light, medium, all).

    Without a project it prints an overview of all of them. Raw pictures, database, corrections and finished files
    are never removed; above "light" it asks for confirmation.
    """
    from ..core import clean
    from ..core.system import free_gb
    if a.what:
        return _free_up(a)
    if not a.project:
        rows = clean.all_projects()
        t = Table(title=f"What can be cleaned away (free: {free_gb(SCANS_ROOT.expanduser()):.1f} GB)")
        for c in ("Project", "Raw MB", "Light MB", "Medium MB", "All MB"):
            t.add_column(c, justify="right" if c != "Project" else "left")
        for r in rows:
            t.add_row(r["name"], f"{r['raw_mb']:.0f}", f"{r['light']:.0f}", f"{r['medium']:.0f}", f"{r['all']:.0f}")
        console.print(t)
        console.print("Light: diagnostics and temporary files. Medium: also the page renderings (the next export renders again). All: also straightened pages, geometry and text (the next export starts nearly from scratch).")
        console.print("Clean one: jbs clean <project> --level light|medium|all   (raw pictures, database, corrections, notes and finished files are never touched)")
        return 0
    p = _open(a.project)
    s_ = clean.summary(p.root)
    mb = s_[a.level]
    for i in clean.by_level(s_["items"], a.level):
        console.print(f"  {i['key']:10} {i['mb']:8.1f} MB   remake: {i['note']}")
    console.print(f"{mb:.0f} MB would be freed ({a.level}).")
    if a.dry_run or not mb:
        return 0
    if a.level != "light" and not a.yes and not Confirm.ask(f"Remove it? Remaking takes time ({a.level})", default=False):
        return 0
    console.print(f"[green]Freed {clean.run(p.root, a.level):.0f} MB.[/green]")
    return 0


def cmd_apply(a):
    p = _open(a.project)
    try:
        ch = p.apply_overrides(a.pos, a.scope, a.fields.split(","), [int(x) for x in a.positions.split(",")] if a.positions else None)
    except (ValueError, IndexError) as e:
        console.print(f"[red]{e}[/red]")
        return 1
    console.print(f"Mode/type of page {a.pos} taken over to {len(ch)} pages." + (f" First: {ch[:12]}" if ch else ""))
    return 0


def cmd_pdfa(a):
    """`jbs pdfa`: check every exported PDF for PDF/A and, with --convert, write *_pdfa.pdf copies via Ghostscript."""
    from ..output import pdfa
    p = _open(a.project)
    files = [FIN.folder(p.root) / f"{p.name}_{v}.pdf" for v in ("color", "gray", "bw", "compact") if (FIN.folder(p.root) / f"{p.name}_{v}.pdf").is_file()]
    if not files:
        console.print("No PDFs yet: export the project first (jbs export).")
        return 1
    for f in files:
        res = pdfa.check(f)
        console.print(f"{f.name}: " + ("[green]" if res["ok"] else "[yellow]") + pdfa.summary(res) + "[/]")
        if a.convert and not res["ok"]:
            dst = f.with_name(f.stem + "_pdfa.pdf")
            try:
                with console.status(f"Writing {dst.name} with Ghostscript ..."):
                    pdfa.convert(f, dst)
                console.print(f"  -> {dst.name}: " + pdfa.summary(pdfa.check(dst)))
            except RuntimeError as e:
                console.print(f"  [red]{e}[/red]")
    return 0


def cmd_pages(a):
    p = _open(a.project)
    t = Table(title=f"{p.name} - pages")
    for c in ("Pos", "Page", "Scan", "Part", "Type"):
        t.add_column(c)
    for i, pg in enumerate(p.pages(), 1):
        t.add_row(str(i), (pg.label or "-") + ("?" if pg.label and (pg.label_conf or 0) < 0.6 else ""),
                  f"s{pg.capture_id:06d}", pg.part, pg.ptype or "-")
    console.print(t)


def cmd_meta(a):
    p = _open(a.project)
    from ..output import bibinfo
    for k in META_KEYS:
        if getattr(a, k) is not None:
            try:
                p.set_meta(k, bibinfo.checked(k, getattr(a, k)))
            except ValueError as e:
                console.print(f"[red]{e}")
                return 1
    bibinfo.note_sources(p, {})
    console.print(p.metadata())
    p.write_json_mirror()


def cmd_set(a):
    every = a.project in ("--all", "all") or a.everywhere
    if every and a.value is None:                      # `jbs set --all <key>` with --reset
        a.project, a.key = None, a.key
    p = None if every else _open(a.project)
    if a.reset:
        prefs.change(reset=[a.key]) if every else p.reset_settings([a.key])
        console.print(f"{a.key}: back to the default")
        return
    if a.value is None:
        console.print("[red]A value is needed (or --reset)[/]")
        return 1
    try:
        value = json.loads(a.value)
    except json.JSONDecodeError:
        value = a.value
    try:
        validate_setting(a.key, value)
        if a.key == "backup_dir":
            from ..core import backup
            value = backup.check_folder(value)
    except ValueError as e:
        console.print(f"[red]{e}[/]  Possible settings: {', '.join(DEFAULTS)}")
        return 1
    prefs.change({a.key: value}) if every else p.set_setting(a.key, value)
    console.print(f"{a.key} = {value!r}" + (" (all books)" if every else ""))


# ---------------------------------------------------------------- scanning, processing, export
def cmd_scan(a):
    from ..capture.preview import ScanSession
    p = _open(a.project)
    issues = ScanSession(p, mode=a.mode, layout=a.layout, after=a.after, replace=a.replace, preview=not a.no_preview, kind=a.kind).run()
    if issues and not a.no_preview:
        _rescan_loop(str(Project.open(a.project).root), issues)


def cmd_import(a):
    """`jbs import`: bring existing pictures into a book, either as a one-off (plan, confirm, run) or by watching a folder."""
    from ..capture import importer
    p = _open(a.project)
    if a.watch:
        import threading
        console.print(f"Watching {a.paths[0]} - new pictures are imported as they appear (Ctrl+C to stop)")
        stop = threading.Event()
        try:
            importer.watch(p, a.paths[0], a.layout, not a.keep_same, a.kind, stop=stop,
                           on_event=lambda k, d: console.print(f"[green]{d['imported']} imported[/green] ({', '.join(d['files'])})" + (f", {d['same_page']} same page left out" if d["same_page"] else "")))
        except KeyboardInterrupt:
            stop.set()
        return
    pl = importer.plan(p, a.paths, a.layout, a.order)
    if not pl["heic"] and any(str(i["file"]).lower().endswith((".heic", ".heif")) for i in pl["items"]):
        console.print("[yellow]HEIC files need the extra package pillow-heif: .venv/bin/pip install pillow-heif[/yellow]")
    names = {"new": "to import", "imported": "already imported", "copy": "same file twice", "unreadable": "not readable", "small": "too small"}
    for k, n in pl["counts"].items():
        console.print(f"{n:5d}  {names.get(k, k)}")
    console.print(f"{pl['pages']:5d}  pages will be added")
    if a.dry_run or not pl["pages"]:
        return
    if not a.yes and not Confirm.ask("Import now?", default=True):
        return
    res = importer.run(p, pl["items"], a.layout, not a.keep_same, after=a.after, kind=a.kind)
    console.print(f"[green]{res['imported']} imported[/green], {len(res['same_page'])} left out (page already in the book), {len(res['failed'])} failed")
    for s_ in res["same_page"]:
        console.print(f"  same page: {s_['name']} (capture {s_['scan']})")
    for f_ in res["failed"]:
        console.print(f"  [red]failed: {f_['name']}: {f_['error']}[/red]")
    if p.setting("bulk_documents") and res["captures"]:
        from ..capture import bulk
        got = bulk.after_import(p, res["captures"])
        console.print(f"Documents: {got['documents']} ({got['separators']} separator sheets, {got['named']} named)")


def cmd_chapters(a):
    """`jbs chapters`: list chapters from the table of contents and cut chapters or a page range out as PDFs."""
    from ..output import chapters as CH
    p = _open(a.project)
    items = CH.of_project(p, a.level)
    if not items and not a.pages:
        console.print("No chapters found: the table of contents is needed (export first, or `jbs toc`).")
        return
    if a.pages:
        x, _, y = a.pages.partition("-")
        console.print(f"[green]{CH.extract(p, int(x), int(y or x), a.variant, a.title)}[/green]")
        return
    t = Table("#", "Chapter", "Pages", "Printed")
    for i, c in enumerate(items, 1):
        t.add_row(str(i), c["title"], f"{c['from']}-{c['to']}", f"{c['label_from'] or '?'}-{c['label_to'] or '?'}")
    console.print(t)
    if a.all:
        for i, c in enumerate(items, 1):
            console.print(f"[green]{CH.extract(p, c['from'], c['to'], a.variant, c['title'], i)}[/green]")


def cmd_process(a):
    from ..imaging import pipeline
    from ..core import estimate, progress
    p = _open(a.project)
    progress.meter.reset()
    units = estimate.units_for(p, "process", {"force": a.force})
    console.print(f"[dim]About {estimate.minutes_text(estimate.seconds(units))} for what is still to do (an estimate).[/]")
    say = _Say(units, live=p.root / "cache" / "live.json")
    progress.callback = say
    try:
        with pause_key(lambda m: console.print(f"[dim]{m}[/]"), flag=p.root / "cache" / "pause.flag"):
            res = pipeline.run(p, only_new=not a.force)
    finally:
        progress.callback = None
        say.end()
        progress.keep(p.root, estimate.fingerprint())
    console.print(f"[bold green]Finished[/] [green]in {say.finish()}[/]")
    lay = res.layout
    console.print(f"[green]{len(res.renders)} pages processed[/] · page size {lay['canvas']} · "
                  f"jitter median {lay.get('jitter_median_mm') or 0:.2f} mm")


def _rescan_loop(name_or_path: str, issues):
    """After a check, offer to rescan problematic pages right away."""
    from ..output import verify as V
    from ..capture.preview import ScanSession
    while True:
        p = _open(name_or_path)
        pos = V.offer_rescan(p, issues)
        if pos is None:
            p.close()
            return
        p.db.close()
        issues = ScanSession(Project(p.root), replace=pos).run() or []
        V.print_issues(Project.open(str(p.root)), issues, "Check after rescanning")


def cmd_check(a):
    from ..imaging import pipeline
    from ..output import verify as V
    p = _open(a.project)
    res = pipeline.run(p, only_new=not a.force, upto="layout")
    from ..core import repair as RP
    fixed = RP.auto_apply(p)                                  # what is sure is repaired by itself ("auto" mode); the rest waits for `jbs repair`
    for d in fixed["applied"]:
        console.print(f"[green]repaired[/] {d['text']}")
    if fixed["applied"]:
        console.print("[dim]Taken back with `jbs repair --undo`.[/]")
    left = [f for f in RP.plan(p)["findings"] if not f["certain"]]
    if left:
        console.print(f"[yellow]{len(left)} more findings need a look: `jbs repair {p.name}`[/]")
    issues = V.collect(p, res, None, None)
    V.print_issues(p, issues, "Check")
    if not a.no_ask:
        _rescan_loop(str(p.root), issues)


def cmd_headings(a):
    """`jbs headings <project>`: the headings found in the book (from the last export), indented by depth, with the printed page."""
    import json as _json
    from ..text import heading_edits as HE
    p = _open(a.project)
    if a.drop or a.level or a.reset or a.add:
        ed = HE.load(p.root) if not a.reset else {"add": {}, "drop": [], "level": {}}
        for item in a.add or []:
            text, _, n = item.rpartition("=")
            if not text or not n.strip().isdigit() or not 1 <= int(n) <= 5:
                raise SystemExit("--add TEXT=N with N from 1 (chapter) to 5")
            ed["add"][" ".join(text.split())] = int(n)
        ed["drop"] += [x for x in (a.drop or []) if x not in ed["drop"]]
        for item in a.level or []:
            text, _, n = item.rpartition("=")
            if not text or not n.strip().isdigit() or not 1 <= int(n) <= 5:
                raise SystemExit("--level TEXT=N with N from 1 (chapter) to 5")
            ed["level"][text.strip()] = int(n)
        HE.save(p.root, ed)
        console.print("[green]Saved.[/] The next export writes the headings that way (`jbs export` with --only text, or the export view).")
        return
    f = p.root / "cache" / "outline.json"
    if not f.is_file():
        console.print("No outline yet: export the project first (jbs export).")
        return
    rows = _json.loads(f.read_text(encoding="utf-8"))
    if a.json:
        print(_json.dumps(rows, ensure_ascii=False, indent=1))
        return
    for r in rows:
        console.print(f"{'  ' * (r['level'] - 1)}[bold]{r['text']}[/] [dim]p. {r['label'] or '-'}[/]")
    console.print(f"[dim]{len(rows)} headings[/]")


def cmd_summary(a):
    """`jbs summary <project>`: one page about the book (state, what is still to do, the files), from what the last export left. Written to
    pdf/<name>_summary.md and shown."""
    from ..output import summary as SUM
    p = _open(a.project)
    path = SUM.write(p)
    console.print(path.read_text(encoding="utf-8"))
    console.print(f"[dim]{path}[/]")


def cmd_scans(a):
    """`jbs scans <project>`: the separate scans of the book this project belongs to; --add starts another one (a project of its own with the
    same details and setup; scan it or import into it), --label names it, --detach makes this project a book of its own again."""
    from ..core import scans
    p = _open(a.project)
    if a.detach:
        scans.detach(p)
        console.print(f"[green]{p.name} is a book of its own again[/]")
        return
    if a.add:
        new = scans.add_scan(p, a.label, "import" if a.source == "import" else "scan")
        console.print(f"[green]New scan of the book:[/] {new.name} ({scans.label_of(new)}) - `jbs scan {new.name}` or `jbs import {new.name} <files>`")
        return
    t = Table("Name", "Scan", "Pages", "Captures", "Last")
    for m in scans.members(p):
        t.add_row(m["name"] + (" *" if m["name"] == p.name else ""), m["label"], str(m["pages"]), str(m["captures"]), m["last"] or "-")
    console.print(t)


def cmd_log(a):
    """`jbs log <project>`: what the scan engine decided, read from events.jsonl: saved pages, refusals and why, identity matches, bursts."""
    import json as _json
    import time as _time
    p = _open(a.project)
    f = p.root / "events.jsonl"
    if not f.is_file():
        console.print("No protocol yet: events.jsonl is written while scanning.")
        return
    rows = []
    every = []
    for line in f.read_text(encoding="utf-8").splitlines():
        try:
            r = _json.loads(line)
        except ValueError:
            continue
        every.append(r)
    window = None
    if a.scan:                                       # what led to this capture: from the capture before it to its saving
        saved = [r for r in every if r.get("kind") == "saved"]
        hit = next((r for r in saved if r.get("scan") == a.scan), None)
        if not hit:
            console.print(f"The protocol knows no saving of capture {a.scan}.")
            return
        before = max((r["t"] for r in saved if r["t"] < hit["t"]), default=0)
        window = (before, hit["t"])
    for r in every:
        if window and not window[0] < r.get("t", 0) <= window[1]:
            continue
        what = r.get("what") or r.get("kind")
        if a.kind and a.kind not in (r.get("kind"), what):
            continue
        if r.get("kind") in ("tick", "state", "status") and not a.kind:
            continue                                   # the noise: one line every moment
        rows.append(r)
    for r in rows[-a.last:]:
        when = _time.strftime("%m-%d %H:%M:%S", _time.localtime(r.get("t", 0)))
        detail = {k: v for k, v in r.items() if k not in ("t", "session", "id", "kind", "what", "reason", "state", "motion")}
        console.print(f"[dim]{when}[/] [cyan]{r.get('kind', '')}[/] [bold]{r.get('what') or ''}[/] {r.get('reason') or ''} [dim]{_json.dumps(detail, ensure_ascii=False)[:150]}[/]")


def cmd_repair(a):
    """Check and repair: what would change (default), or apply the sure findings, or all, or take the last run back."""
    import json as _json
    from ..core import repair as RP
    p = _open(a.project)
    if a.undo:
        r = RP.undo_last(p)
        print("Taken back: " + "; ".join(r["undone"]))
        return
    if a.apply:
        r = RP.apply(p, "sure" if a.apply == "sure" else [x for x in a.apply.split(",") if x])
        if a.json:
            return print(_json.dumps(r, ensure_ascii=False, indent=1))
        for d in r["applied"]:
            print("done   ", d["text"])
        for d in r["failed"]:
            print("FAILED ", d["text"], "-", d["error"])
        print("Out of date now:", ", ".join(x["kind"] for x in r["stale"]) or "nothing (or never exported)")
        _say_export_time(p, [x["kind"] for x in r["stale"]])
        return
    r = RP.plan(p)
    if a.json:
        return print(_json.dumps(r, ensure_ascii=False, indent=1))
    for f in r["findings"]:
        print(f"{'sure' if f['certain'] else 'ask '}  {f['id']:<28} {f['text']}  ({f['why']})")
    print(f"{len(r['findings'])} findings, {r['sure']} sure (mode: {r['mode']}). Apply: jbs repair {p.name} --apply sure | --apply ID,ID")
    if r["findings"]:
        _say_export_time(p, ["pdf", "text"], "Applying is quick; the next export then takes about")


def cmd_regions(a):
    """`jbs regions`: the places whose documents jbs can read (languages, currency, kinds of documents), and which language data Tesseract is missing."""
    from ..core import regions as RG
    have = set(RG.installed_langs())
    for r in RG.describe(a.lang):
        gone = [x for x in r["languages"] if have and x not in have]
        print(f"{r['id']:<7} {r['title']:<34} {'+'.join(r['languages']):<12} {r['currency']}  {', '.join(r['types'][:5])}" + (f"   [language data missing: {', '.join(gone)}]" if gone else ""))
    print("Your own: a file ~/Scans/regions/<id>.json (the format of the built-in ones in bookscan/profiles/regions/). Choose per book: jbs set BOOK doc_regions '[\"fr\",\"es\"]'")


def cmd_survey(a):
    """The survey of the shots of one book: several shots of one page (also in the bin) are settled; --look only shows, --undo KEY takes one back."""
    import json as _json
    from ..capture import survey as SV
    p = _open(a.project)
    if a.undo:
        g = SV.undo(p, a.undo)
        print(f"Taken back: shots {a.undo}")
        return print(_json.dumps(g["shots"], ensure_ascii=False)) if a.json else None
    r = SV.run(p, act=not a.look)
    if a.json:
        return print(_json.dumps(r, ensure_ascii=False, indent=1))
    for g in r["groups"]:
        m = g["mended"]
        what = "calculated into one" if m else "taken out of the bin" if g["restored"] else "kept" if not g["set_aside"] else "the better one stays"
        print(f"{g['key']:<14} shot {g['keep']} - {what}" + (f" (hand area {m['filled'] * 100:.0f} %, sharper zones {m['sharpened'] * 100:.0f} %)" if m and m.get("filled") is not None else ""))
    from ..core import autofix as AF
    for n in AF.summary(p.root):
        print(f"{n['count']:>4}x {n['what']} (pages {', '.join(map(str, n['pages']))}{' ...' if n['count'] > len(n['pages']) else ''})")
    print(f"{len(r['groups'])} pages photographed more than once; {r['restored']} taken out of the bin, {r['set_aside']} put aside, {r['mended']} calculated. "
          + ("Nothing was changed." if not r.get("acted") else "Take one back: jbs survey BOOK --undo KEY"))


def _say_export_time(p: Project, kinds: list, lead: str = "The next export takes about") -> None:
    """How long the export that follows will take, from this computer's own times (nothing is said when there is no estimate)."""
    from ..core import estimate
    try:
        only = sorted({"pdf" if k == "pdf" else "text" for k in kinds if k in ("pdf", "text")}) or None
        sec = estimate.seconds(estimate.units_for(p, "export", {"only": only}))
    except Exception:  # noqa: BLE001
        return
    if sec:
        print(f"{lead} {estimate.minutes_text(sec) if sec >= 90 else f'{sec:.0f} s'}.")


def _parse_range(text: str | None):
    if not text:
        return None
    a, _, b = text.partition("-")
    try:
        return int(a), int(b or a)
    except ValueError:
        raise SystemExit(f"--pages: use FIRST-LAST, e.g. 1-100 (got {text!r})") from None


def _redo_ocr(p: Project):
    """Forget the text recognition (not the pictures): the next export reads every page again, e.g. with other languages."""
    import shutil
    shutil.rmtree(p.root / "cache" / "ocr", ignore_errors=True)


class _Say:
    """The progress of a long job as lines in the terminal, as the browser shows it: step k of n, the stage, how far it is and
    how long the whole job still takes (an estimate that gets better as it runs). A line when a step begins and at most one
    every 20 seconds within it."""

    def __init__(self, units: dict, every: float = 20.0, live: Path | None = None):
        from ..core import progress
        self.PG, self.track, self.every = progress, progress.Track(units, progress.history()), every
        self.stage, self.last, self.t0 = None, 0.0, time.monotonic()
        self.live, self.live_at = live, 0.0                  # cache/live.json: what `jbs watch` shows from a second window

    def _publish(self, stage: str, done: int, total: int, pct: float, left: float | None):
        now = time.monotonic()
        if not self.live or (now - self.live_at < 1.0 and done < total):
            return
        self.live_at = now
        try:
            self.live.write_text(json.dumps({"stage": stage, "step": self.PG.phase_of(stage), "steps": self.PG.PHASES_TOTAL, "done": done, "total": total,
                                             "pct": round(pct, 1), "left_s": round(left) if left else None, "at": time.time(), "pid": os.getpid()}), encoding="utf-8")
        except OSError:
            pass

    def end(self):
        if self.live:
            self.live.unlink(missing_ok=True)

    def __call__(self, stage: str, done: int, total: int):
        now = time.monotonic()
        pct, left = self.track.see(stage, done, total) if self.PG.phase_of(stage) else (self.track.shown, None)
        self._publish(stage, done, total, pct, left)
        new = stage != self.stage
        if not new and done < total and now - self.last < self.every:
            return
        if new and total:
            console.print(f"[bold cyan]Step {self.PG.phase_of(stage) or '-'} of {self.PG.PHASES_TOTAL}[/] [bold]{stage}[/] [dim]({total} units)[/]")
        self.stage, self.last = stage, now
        from ..core import estimate
        bits = [f"{stage}", f"{done}/{total}", f"{pct:.0f} % of the whole job"]
        if left and (done >= 3 or new is False):
            bits.append(estimate.left_text(left))
            bits.append("done around " + time.strftime("%H:%M", time.localtime(time.time() + left)))
        console.print("[dim cyan]  ›[/] " + " [dim]·[/] ".join([f"[white]{bits[0]}[/]", f"[cyan]{bits[1]}[/]"] + [f"[dim]{b}[/]" for b in bits[2:]]))

    def finish(self) -> str:
        from ..core import estimate
        return estimate.minutes_text(time.monotonic() - self.t0) if time.monotonic() - self.t0 >= 90 else f"{time.monotonic() - self.t0:.0f} s"


def _export_one(p: Project, variants, ocr: bool, force: bool, page_range=None, vitrine: bool = False, iiif_base: str | None = None, only=None, quiet: bool = False) -> dict:
    from ..core import estimate, progress
    from ..output import export as EX
    if force:
        for sub in ("cache/geometry", "cache/render"):
            shutil.rmtree(p.root / sub, ignore_errors=True)
            (p.root / sub).mkdir(parents=True, exist_ok=True)
    progress.meter.reset()
    units = estimate.units_for(p, "export", {"variants": list(variants), "only": sorted(only) if only else None})
    say = _Say(units, live=p.root / "cache" / "live.json")
    if not quiet:
        console.print(f"[dim]About {estimate.minutes_text(estimate.seconds(units))} for what is still to do (an estimate; it gets better as it runs).[/]")
    progress.callback = say
    EX.BLOCKS.update(built=0, reused=0)
    try:
        with pause_key(lambda m: console.print(f"[dim]{m}[/]"), flag=p.root / "cache" / "pause.flag"):
            out = EX.export(p, variants=variants, ocr=ocr, page_range=page_range, vitrine=vitrine, iiif_base=iiif_base, only=only)
    finally:
        progress.callback = None
        say.end()
        progress.keep(p.root, estimate.fingerprint())                    # also of a run broken off: what was measured is measured
    try:                                         # the written files are opened again and looked at (page count, metadata, text layer, EPUB)
        from ..output import selfcheck
        left = len([x for x in str(out.get("left_out") or "").split(",") if x.strip()])
        seen = selfcheck.check(out, None if page_range else int(out.get("page_count") or len(p.pages()) - left), ocr)
        selfcheck.save(p.root, seen)
        selfcheck.add_to_report(out, seen)
        if not quiet:
            console.print(f"[green]Check of the written files: {seen['checked']} files, no problems[/]" if not seen["problems"]
                          else f"[yellow]Check of the written files: {len(seen['problems'])} problem(s): " + "; ".join(f"{x['file']}: {x['text']}" for x in seen["problems"][:5]) + "[/]")
    except Exception:  # noqa: BLE001
        from ..core.log import swallowed
        swallowed("cli.selfcheck")
    if not quiet:
        blocks = EX.BLOCKS
        console.print(f"[bold green]Finished[/] [green]in {say.finish()}[/]" + (f" · PDF blocks: {blocks['built']} made again, {blocks['reused']} kept" if blocks["reused"] else ""))
    return out


def cmd_export(a):
    """`jbs export`: build the outputs, then run the optional follow-ups.

    Order: export, provenance seal (--seal), after-export hooks, delivery targets (--send), quality findings and,
    unless --no-ask, the interactive rescan loop.
    """
    from ..output import verify as V
    p = _open(a.project)
    if getattr(a, "reflow", None):
        p.set_setting("reflow", a.reflow)                   # the reflowed PDF from now on (setting `reflow`)
    if getattr(a, "paper_clean", None):
        p.set_setting("paper_clean", a.paper_clean)         # the paper refinement from now on (setting `paper_clean`)
    if a.redo_ocr:
        _redo_ocr(p)
    if getattr(a, "reflow_preview", None):                  # only this run, nothing is kept: the first pages of the reflowed PDF to judge the look
        p._reflow_preview = max(1, int(a.reflow_preview))
        a.only = a.only or "text"
    only = None
    if a.only:
        from ..output import stale
        only = {g for g in a.only.split(",") if g in stale.GROUPS}
        if a.only == "stale":                                  # whatever the files lack
            only = {g for g, items in stale.by_group(p).items() if items}
            if not only:
                console.print("[green]The files are up to date - nothing to renew.")
                return
            console.print(f"[dim]Renewing only: {', '.join(sorted(only))}[/]")
        elif not only:
            raise SystemExit("--only: pdf, text, pdf,text or stale")
    pages = _parse_range(a.pages)
    if a.trial and not pages:
        from ..core import trial
        pages = trial.trial_range(p)
        console.print(f"[dim]Trial export: pages {pages[0]}-{pages[1]} as PDFs only; the files of the whole book stay as they are[/]")
    out = _export_one(p, a.variants.split(",") if a.variants else p.setting("variants") or VARIANTS, not a.no_ocr and bool(p.setting("ocr")), a.force, pages, a.vitrine, a.iiif_base, only)
    console.rule("[bold green]Done, nice work")
    for k, v in out.items():
        if k != "page_count":
            console.print(f"  [green]✓[/] [bold]{k:14}[/] [cyan]{v}[/]" + (" [yellow]beta[/]" if k in ("fulltext", "epub") else ""))
    if a.seal:
        from ..output import provenance
        try:
            console.print(f"  seal           {provenance.build(p, a.sign)}")
        except RuntimeError as e:
            console.print(f"  [red]{e}[/red]")
    from ..core import hooks
    for line in hooks.run_after_export(p, out, a.then):
        console.print(f"  [cyan]hook[/cyan] {line}")
    if a.send:
        from ..output import targets
        for tn in a.send.split(","):
            try:
                for m in targets.deliver(tn.strip(), out, p.metadata(), p.name):
                    console.print(f"  [green]{tn.strip()}[/green] {m}")
            except KeyError as e:
                console.print(f"  [red]{str(e).strip(chr(39))}[/red]")
    issues = getattr(p, "last_issues", [])
    V.print_issues(p, issues)
    if not a.no_ask:
        _rescan_loop(str(p.root), issues)


def cmd_export_all(a):
    """Batch mode: export several projects one after another (e.g. overnight); a failing project does not stop the run.
    Says up front how long it will take about, and for each book how long is left for the rest."""
    from ..core import estimate
    from ..output import stale
    names = a.projects or [path.name for path in Project.list_all()]
    plan = []
    for name in names:
        try:
            p = _open(name)
        except SystemExit:
            console.print(f"[red]{name}: not found[/]")
            continue
        if not p.pages():
            continue
        only = None
        if a.only == "stale":
            by = {g for g, items in stale.by_group(p).items() if items} if FIN.exported(p.root) else set(stale.GROUPS)
            if not by:
                console.print(f"[dim]{name}: up to date - skipped[/]")
                continue
            only = by
        elif a.only:
            only = {g for g in a.only.split(",") if g in stale.GROUPS} or None
        params = {"force": a.force, "redo_ocr": a.redo_ocr, "only": sorted(only) if only else None}
        plan.append((p.name, only, estimate.seconds(estimate.units_for(p, "export", params)), params))
        p.db.close()
    if not plan:
        console.print("[green]Nothing to do.[/]")
        return 0
    table = Table(title="The line")
    for c in ("#", "Book", "What", "About"):
        table.add_column(c, justify="right" if c in ("#", "About") else "left")
    for i, (name, only, sec, _p) in enumerate(plan, 1):
        table.add_row(str(i), name, ("only " + " + ".join(sorted(only))) if only else "everything", estimate.minutes_text(sec))
    console.print(table)
    total = sum(x[2] for x in plan)
    console.print(f"{len(plan)} books · about {estimate.minutes_text(total)} · done around {time.strftime('%H:%M', time.localtime(time.time() + total))} [dim](an estimate)[/]")
    if a.dry_run:
        return 0
    failed, rows, left = [], [], total
    for i, (name, only, sec, params) in enumerate(plan, 1):
        console.rule(f"{i}/{len(plan)}  {name}  [dim]· about {estimate.minutes_text(left)} left for the rest[/]")
        t0 = time.monotonic()
        try:
            p = _open(name)
            if a.redo_ocr:
                _redo_ocr(p)
            _export_one(p, p.setting("variants") or VARIANTS, not a.no_ocr and bool(p.setting("ocr")), a.force, only=only)
            rows.append((name, "done", time.monotonic() - t0))
            console.print(f"[green]{name}: done[/]")
        except Exception as e:  # noqa: BLE001
            failed.append(name)
            rows.append((name, f"failed: {e}", time.monotonic() - t0))
            console.print(f"[red]{name}: {e}")
        left -= sec
    console.rule("Batch finished")
    table = Table()
    for c in ("Book", "Result", "Took"):
        table.add_column(c)
    for name, res, sec in rows:
        table.add_row(name, res, estimate.minutes_text(sec) if sec >= 90 else f"{sec:.0f} s")
    console.print(table)
    console.print(f"{len(plan) - len(failed)} of {len(plan)} projects exported in {estimate.minutes_text(sum(r[2] for r in rows))}" + (f" · failed: {', '.join(failed)}" if failed else ""))
    return 1 if failed else 0


def cmd_storage(a):
    """Where the space goes: per book what is kept, what can be made again, the rest; with a book, its folders; --clear removes parts."""
    from ..core import clean, storage
    if a.project:
        p = _open(a.project)
        if a.clear:
            keys = [k for k in a.clear.split(",") if k]
            if keys and all(k in storage.ASIDE for k in keys):              # doubles and second shots: only these, named on purpose
                if sys.stdin.isatty() and input(f"Delete {', '.join(keys)} of {p.name} for good? The next export will not look at them again. [y/N] ").strip().lower() not in ("y", "yes", "j", "ja"):
                    console.print("Nothing deleted.")
                    return 0
                freed = sum(storage.empty_aside(p.root, k) for k in keys)
            elif keys == ["light"] or keys == ["all"]:
                freed = clean.run(p.root, keys[0])
            else:
                freed = storage.remove_parts(p.root, keys)
            storage.forget(p.root)
            console.print(f"[green]Freed {_mb(freed)}[/]")
        t = storage.tree(p.root)
        table = Table(title=f"{p.name}: {_mb(t['total_mb'])}")
        for c in ("What", "Size", "Class", "Costs to make again"):
            table.add_column(c, justify="right" if c == "Size" else "left")
        def add(n, depth):
            kinds = {"keep": "kept", "rebuild": "can be made again", "aside": "set aside", "links": "no space of its own"}
            table.add_row("  " * depth + (n["name"] or f"... {n.get('count', 0)} more"), _mb(n["mb"]), kinds.get(n["kind"], ""), n.get("note", ""))
            for c in n.get("children", [])[: (12 if depth == 0 else 0)]:
                add(c, depth + 1)
        for n in t["parts"]:
            add(n, 0)
        console.print(table)
        console.print(f"[dim]kept {_mb(t['kept_mb'])} · can be made again {_mb(t['rebuild_mb'])} · other {_mb(t['other_mb'])}. Clear with `--clear light|all|render,pdfparts,...`; `--clear duplicates|alternates` (asks first)[/]")
        return 0
    rows = []
    for path in Project.list_all():
        rows.append((path.name, storage.tree(path)))
    table = Table(title="Storage")
    for c in ("Book", "Total", "Kept", "Can be made again", "Other"):
        table.add_column(c, justify="right" if c != "Book" else "left")
    for name, t in sorted(rows, key=lambda r: -r[1]["total_mb"]):
        table.add_row(name, _mb(t["total_mb"]), _mb(t["kept_mb"]), _mb(t["rebuild_mb"]), _mb(t["other_mb"]))
    console.print(table)
    free = shutil.disk_usage(SCANS_ROOT.expanduser()).free / 2**20
    console.print(f"{_mb(sum(t['total_mb'] for _n, t in rows))} in {len(rows)} books · {_mb(free)} free on the disk. `jbs storage BOOK` opens one up.")
    return 0


def _places_optimise(a) -> int:
    from ..core import diskplan, places, workplace
    if a.books and not a.apply:
        console.print("--books goes with --apply")
        return 2
    rows = diskplan.disks()
    want = [x.strip() for x in (a.disks or "").split(",") if x.strip()]
    chosen = [r for r in rows if r["ok"] and not r["warn"] and (r["name"] in want or r["path"] in want if want else r["used"])]
    if len({r["disk"] or r["path"] for r in chosen}) < 2:
        console.print("At least two disks are needed: --disks NAME,NAME. Connected: " + ", ".join(r["name"] or r["path"] for r in rows if r["ok"] and not r["warn"]))
        return 2
    got = diskplan.run([r["path"] for r in chosen], lambda name: console.print(f"[dim]Measuring {name} ...[/]"))
    table = Table(title="Disks (MB/s)")
    for c in ("Folder", "Kind", "Reads", "Writes", "In turns"):
        table.add_column(c, overflow="fold")
    for d in got["disks"]:
        s = d.get("speed") or {}
        table.add_row(d["path"], {True: "SSD", False: "hard disk"}.get(d["solid"], ""), *(str(round(s[k])) if s else d.get("failed", "") for k in ("read", "write", "both")))
    console.print(table)
    for use, title in (("books", "Books"), ("work", "Work files"), ("finished", "Finished files")):
        console.print(f"{title}: {got['best'][use]}" + ("" if got["best"][use] == got["now"][use] else f"  [dim](until now {got['now'][use]})[/]"))
    was = f" instead of {got['seconds_now']:.1f} s" if got["change"] and got["seconds_now"] else ""
    console.print(f"Reading and writing per 100 pages: about {got['seconds']:.1f} s{was}")
    if not a.apply:
        console.print("[dim]Nothing changed. --apply sets it for new books and the next exports, --apply --books also moves the work files and finished files of the books that are there" + (f" ({len(got['moves'])}, {got['mb'] / 1000:.1f} GB)" if got["moves"] else "") + ".[/]")
        return 0
    diskplan.apply(got["best"])
    for m in got["moves"] if a.books else []:
        console.print(f"Moving {m['name']} ...")
        root = places.find(m["name"])
        if m.get("work") is not None:
            workplace.move(root, m["work"])
        if m.get("finished") is not None:
            FIN.move(root, m["finished"])
    console.print("Set.")
    return 0


def cmd_places(a):
    """Where books and finished files lie: list | add FOLDER | remove FOLDER | new FOLDER (new books go there) | finished FOLDER or "book" (finished files of all books
    without a place of their own) | work FOLDER or "book" (the same for the work files) | move BOOK [--to FOLDER] [--finished FOLDER or "book"] [--work FOLDER or "book"] |
    optimise [--disks A,B] [--apply [--books]]: measures the disks and says which one is best for what."""
    from ..core import places, workplace
    act, what = a.action or "list", a.what or ""
    if act == "optimise":
        return _places_optimise(a)
    if act == "move":
        p = _open(what)
        root = p.root
        p.db.close()
        if a.work:
            console.print(f"Work files: {workplace.move(root, '' if a.work == 'book' else places.adopt(a.work), stay=bool(a.to))}")
        if a.finished:
            console.print(f"Finished files: {FIN.move(root, '' if a.finished == 'book' else places.adopt(a.finished))}")
        if a.to:
            console.print(f"Book: {places.move(root.name, str(places.adopt(a.to)))}")
        if not (a.finished or a.to or a.work):
            console.print("Say where: --to FOLDER, --finished FOLDER and/or --work FOLDER")
        return 0
    if act != "list":
        if not what:
            console.print("Which folder?")
            return 2
        {"add": places.add, "remove": places.remove, "new": lambda f: places.set_default(str(places.adopt(f))),
         "finished": lambda f: places.set_finished("" if f == "book" else str(places.adopt(f))),
         "work": lambda f: places.set_work("" if f == "book" else str(places.adopt(f)))}[act](what)
    table = Table(title="Where books are stored")
    for c in ("Folder", "Books", "Free", "Used for"):
        table.add_column(c, overflow="fold")
    for f in places.table():
        table.add_row(f["path"], str(f["projects"]), f"{f['free_gb']} GB" if f["free_gb"] is not None else "not connected",
                      ", ".join(x for x in ("new books" if f["default"] else "", "finished files" if f["finished"] else "", "work files" if f["work"] else "") if x))
    console.print(table)
    for f in places.found():
        console.print(f"[dim]Also connected: {f['path']} ({f['free_gb']} GB free)[/]")


def cmd_bin(a):
    """The bin for books: list | put BOOK | restore BOOK | purge BOOK (asks, then deletes the folder for good)."""
    from ..core import storage, trash
    act = a.action or "list"
    if act == "list":
        items = trash.listing()
        if not items:
            console.print("The bin is empty.")
            return 0
        table = Table(title="Bin")
        for c in ("Book", "Size", "Since"):
            table.add_column(c)
        for d in items:
            table.add_row(d.name, _mb(storage.total_mb(d, ttl=0)), time.strftime("%Y-%m-%d %H:%M", time.localtime(trash.when(d))))
        console.print(table)
        return 0
    if act == "empty":                                      # all of them: shown first with what each frees
        items = trash.listing()
        if not items:
            console.print("The bin is empty.")
            return 0
        table = Table(title="Deleted for good")
        for c in ("Book", "Size"):
            table.add_column(c, justify="right" if c == "Size" else "left")
        total = 0.0
        sizes = {}
        for d in items:
            sizes[d.name] = storage.total_mb(d, ttl=0)
            total += sizes[d.name]
            table.add_row(d.name, _mb(sizes[d.name]))
        console.print(table)
        console.print(f"[bold]{len(items)} books, {_mb(total)} are freed.[/]")
        if not a.yes and input("Delete all of them for good - raw pictures, pages, finished files? Type yes to confirm: ").strip().lower() != "yes":
            console.print("Nothing deleted.")
            return 1
        for d in items:
            trash.purge(d)
        console.print(f"[green]Deleted {len(items)} books, freed {_mb(total)}.[/]")
        return 0
    if act == "auto":                                       # what the setting bin_days allows (the web UI does this by itself every few hours)
        from ..core import prefs
        days = int(prefs.load().get("bin_days", 0) or 0)
        if not days:
            console.print("The bin is not emptied by itself (setting bin_days is 0: `jbs set bin_days 30 --all`).")
            return 0
        gone = trash.sweep(days)
        console.print(f"Deleted after {days} days: {', '.join(gone) if gone else 'nothing is due'}")
        return 0
    if not a.project:
        raise SystemExit(f"jbs bin {act} BOOK")
    if act == "put":
        p = _open(a.project)
        trash.move_to_bin(p.root)
        console.print(f"[green]In the bin:[/] {p.name} (its folder stays where it is; `jbs bin restore {p.name}` brings it back)")
        return 0
    d = trash.find(a.project)
    if d is None:
        raise SystemExit(f"{a.project} is not in the bin")
    if act == "restore":
        trash.restore(d)
        console.print(f"[green]Taken out of the bin:[/] {d.name}")
        return 0
    if act == "purge":
        size = storage.total_mb(d, ttl=0)
        if not a.yes and input(f"Delete {d.name} ({_mb(size)}) for good - raw pictures, pages, finished files? Type the name to confirm: ").strip() != d.name:
            console.print("Nothing deleted.")
            return 1
        trash.purge(d)
        console.print(f"[green]Deleted:[/] {d.name}")
        return 0
    raise SystemExit("action: list | put | restore | purge")


def cmd_queue(a):
    """The queue of the running web UI, from the terminal: what runs and waits, with the time left for all of it added up."""
    import urllib.request
    from . import instances
    from ..core import estimate
    found = instances.running()
    if not found:
        console.print("The web UI is not running (`jbs start`).")
        return 1
    base = f"http://127.0.0.1:{found[0][1]}/api/"

    def call(path, body=None):
        req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None, headers={"X-JBS": "1", "Content-Type": "application/json"}, method="POST" if body is not None else "GET")
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode())
    if a.resume:
        call("jobs/resume", {})
    if a.forget:
        call("jobs/dismiss", {})
    jobs = [j for j in call("jobs") if j["state"] in ("running", "queued", "interrupted")]
    if not jobs:
        console.print("Nothing is waiting.")
        return 0
    jobs.sort(key=lambda j: ({"running": 0, "queued": 1}.get(j["state"], 2), j.get("order", 0)))
    table = Table(title="Queue")
    for c in ("#", "Task", "Book", "State", "Left"):
        table.add_column(c, justify="right" if c in ("#", "Left") else "left")
    left, n = 0.0, 0
    for j in jobs:
        sec = (j.get("left_s") or j.get("est_s") or 0) if j["state"] in ("running", "queued") else 0
        left += sec
        n += j["state"] in ("running", "queued")
        step = f"{j.get('stage', '')} {j['done']}/{j['total']}" if j["state"] == "running" and j.get("total") else ""
        table.add_row("▶" if j["state"] == "running" else str(n) if j["state"] == "queued" else "", j["kind"], j["project"].replace("_", " "), (j["state"] + " " + step).strip(), estimate.minutes_text(sec) if sec else "")
    console.print(table)
    if n:
        console.print(f"{n} in the line · about {estimate.minutes_text(left)} left · done around {time.strftime('%H:%M', time.localtime(time.time() + left))}")
    if any(j["state"] == "interrupted" for j in jobs):
        console.print("[yellow]Unfinished from last time: `jbs queue --resume` starts it again, `--forget` drops it.[/]")
    return 0


def cmd_search(a):
    from ..output.library import one_per_book, search
    hits = one_per_book(search(a.query, limit=a.limit))
    t = Table(title=f"{len(hits)} hits for '{a.query}'")
    for c in ("Project", "Page", "Context"):
        t.add_column(c, overflow="fold")
    for h in hits:
        t.add_row(h["project"] + (f" (also in {', '.join(h['also'])})" if h.get("also") else ""), h["page"], h["snippet"])
    console.print(t)


# ---------------------------------------------------------------- page editing
def cmd_label(a):
    p = _open(a.project)
    pg = _page_at(p, a.pos)
    ov = dict(pg.overrides)
    auto = a.label in ("-", "auto")
    if auto:
        ov.pop("label", None)
    else:
        ov["label"] = a.label
    p.update_page(pg.id, overrides=ov)
    console.print(f"Position {a.pos}: page number {'automatic' if auto else a.label}")


def cmd_type(a):
    p = _open(a.project)
    pg = _page_at(p, a.pos)
    ov = dict(pg.overrides)
    if a.ptype == "auto":
        ov.pop("ptype", None)
    else:
        ov["ptype"] = a.ptype
    p.update_page(pg.id, overrides=ov)
    console.print(f"Position {a.pos}: type {a.ptype}")


def cmd_mode(a):
    p = _open(a.project)
    pos = p.set_page_mode(a.pos, a.mode)
    console.print(f"Position {', '.join(map(str, pos))}: {MODE_TEXT[a.mode]} - takes effect on the next `export`.")


def cmd_links(a):
    """The addresses and texts of the QR codes the last export found; --check asks each address once (only on request)."""
    from ..text import qrcodes
    p = _open(a.project)
    rows = qrcodes.saved(p.root)
    if not rows:
        console.print("No QR codes found yet (export the book once; setting qr_codes must be on).")
        return 0
    table = Table(title=f"QR codes in {p.name}")
    for c in ("Page", "Content") + (("Answer", "Title") if a.check else ()):
        table.add_column(c)
    if a.check:
        web = [r for r in rows if r["text"].lower().startswith(("http://", "https://"))]
        if not web:
            console.print("No web addresses among them.")
            return 0
        if sys.stdin.isatty() and input(f"Ask {len(web)} web address(es) once each? Only a request is sent, nothing of the book. [y/N] ").strip().lower() not in ("y", "yes", "j", "ja"):
            console.print("Nothing asked.")
            return 0
    for r in rows:
        extra = ()
        if a.check:
            got = qrcodes.look_at(r["text"]) if r["text"].lower().startswith(("http://", "https://")) else {"status": "-", "title": ""}
            extra = (got["status"], got["title"])
        table.add_row(str(r["page"]), r["text"], *extra)
    console.print(table)
    return 0


def cmd_watch(a):
    """`jbs watch BOOK`: the progress of an export or process that runs in another window: stage, how far, how long it takes still; p pauses it
    and lets it go on, q leaves (the job goes on)."""
    from ..core.keys import watch_keys
    p = _open(a.project)
    live, flag = p.root / "cache" / "live.json", p.root / "cache" / "pause.flag"
    console.print("[dim]p pauses or goes on, q leaves (the job is not stopped)[/]")
    gone = 0
    for key in watch_keys(1.0):
        if key and key.lower() == "q":
            break
        if key and key.lower() in ("p", " "):
            if flag.exists():
                flag.unlink(missing_ok=True)
            else:
                flag.write_text("", encoding="utf-8")
        try:
            d = json.loads(live.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            gone += 1
            console.print("\r[dim]Nothing runs for this book right now" + " " * 20, end="")
            if gone > 5 and a.once:
                break
            continue
        gone = 0
        age = time.time() - d["at"]
        left = f" · about {d['left_s'] // 60} min {d['left_s'] % 60} s left" if d.get("left_s") else ""
        state = "PAUSED" if flag.exists() else (f"no news for {age:.0f} s" if age > 15 else "running")
        console.print(f"\r[bold]Step {d['step']} of {d['steps']}[/] {d['stage']} {d['done']}/{d['total']} · {d['pct']} % of the job{left} · {state}" + " " * 10, end="")
        if a.once:
            break
    console.print()
    return 0


def cmd_toc(a):
    """Show the detected table of contents of the last export (page, printed number, target)."""
    p = _open(a.project)
    f = p.root / "cache" / "toc.json"
    if not f.exists():
        console.print("[yellow]No table of contents yet - run `export` first (OCR is needed).[/]")
        return 1
    d = json.loads(f.read_text())
    if a.json:
        console.print_json(json.dumps(d, ensure_ascii=False))
        return 0
    t = Table(title=f"Contents of {p.name}: TOC pages (positions) {', '.join(str(i + 1) for i in d['pages']) or '-'}")
    for c in ("Level", "Title", "Page", "Target pos.", "Sure", "Note"):
        t.add_column(c, overflow="fold")
    for e in d["entries"]:
        t.add_row("·" * e["level"] or "-", e["title"], e["number"], str(e["target"] + 1) if e["target"] is not None else "-",
                  f"{e['confidence']:.0%}", e["note"])
    console.print(t)


def cmd_components(a):
    """What is installed, what is missing, and the command for it."""
    from ..core import components
    if a.install:
        console.print(f"Installing {a.install} ...")
        job = components.install(a.install, wait=True)
        console.print(job["log"], markup=False)
        return 0 if job["state"] == "done" else 1
    t = Table("Id", "For", "Installed", "Command")
    for c in components.status():
        mark = f"[green]{c['version']}" if c["installed"] else "[red]missing" if c["required"] else "[yellow]not installed"
        t.add_row(c["id"], c["for"], mark, c["command"])
    console.print(t)


def cmd_bib(a):
    """Title, people, publisher, year, ISBN ... as read off the book, or sender, date and number of a document; --take fills the empty fields."""
    from ..output import bibinfo
    p = _open(a.project)
    found = bibinfo.detect(p)
    t = Table("Field", "Found", "Scan", "From", "In the project")
    for field in found:
        for i, h in enumerate(found.get(field) or []):
            t.add_row(field if not i else "", h["value"], str(h["scan"]), h["how"], (p.get_meta(field) or "") if not i else "")
    console.print(t)
    if a.online:                                             # only on request: the ISBN goes to the national library
        from ..output import bibonline
        isbn = p.get_meta("isbn") or next((h["value"] for h in found.get("isbn") or []), "")
        if not isbn:
            console.print("No ISBN to look up.")
        else:
            got = bibonline.lookup(isbn)
            console.print("\n".join(f"{bibonline.NAME}  {k}: {v}" for k, v in got.items()) or "The library does not know this ISBN.")
    if a.take:
        chosen = {k: v[0] for k, v in found.items() if v and not p.get_meta(k)}
        bibinfo.take(p, chosen)
        p.write_json_mirror()
        console.print(f"Taken over: {', '.join(chosen) or 'nothing (no empty field with a finding)'}")


def cmd_redo(a):
    """Forget the results of chosen pages (or a chapter) from one stage on; the next export makes exactly those again."""
    from ..core import redo
    p = _open(a.project)
    try:
        chosen = redo.positions(p, a.pages or "", a.chapter or 0)
        gone = redo.forget(p, chosen, a.stage)
    except ValueError as e:
        console.print(f"[red]{e}")
        return 1
    console.print(f"{len(chosen)} pages will be made again from '{a.stage}' on ({gone} cached files removed): run `jbs export {p.name}`")


def cmd_cover(a):
    """`jbs cover <project>`: make the cover (or the back, `--side back`) again: the shots of it are settled once more (reflection and hand filled from the
    other shots), the pictures made under the old state are forgotten and made again, so that the library shows the right one. No export."""
    from ..capture import survey as SV
    from ..core import redo
    from ..imaging import pipeline
    p = _open(a.project)
    r = SV.run(p)
    pages = p.pages()
    ids = [i for i, pg in enumerate(pages, 1) if (pg.overrides or {}).get("mode") == "cover" and (pg.overrides or {}).get("cover_side", "front") == a.side]
    if not ids:
        console.print(f"[red]No {a.side} cover in this book[/] (set it in the page view: mode cover, side {a.side})")
        return 1
    for g in r.get("groups", []):
        m = g.get("mended")
        if m and set(map(int, g["key"].split("-"))) & {pages[i - 1].capture_id for i in ids}:
            console.print(f"[green]shots {g['key']}[/]: " + ", ".join(x for x in (f"hand area filled to {m['filled'] * 100:.0f} %" if m.get("filled") is not None else "",
                                                                         f"reflection filled ({m['deglared'] * 100:.0f} %)" if m.get("deglared") else "") if x))
    redo.forget(p, ids, "geometry")
    pipeline.run(p, only_new=True)
    console.print(f"[bold green]The {a.side} cover (page {', '.join(map(str, ids))}) was made again.[/] The library shows it when you open it next.")


def cmd_scanreport(a):
    """`jbs scanreport <project>`: how the scanning went, session by session (from the event log): captures by hand and automatic, what a hand or motion cost."""
    from ..core import scanreport as SR
    p = _open(a.project)
    text = SR.markdown(p.root, p.get_meta("title", p.name))
    FIN.need(p.root).mkdir(exist_ok=True)
    (FIN.folder(p.root) / f"{p.name}_scan_report.md").write_text(text, encoding="utf-8")
    console.print(text, markup=False, highlight=False)


def cmd_perf(a):
    """Where the time of the last run of a book went."""
    from ..core import progress
    p = _open(a.project)
    runs = progress.runs(p.root)
    if a.json:
        console.print_json(json.dumps(runs))
        return 0
    if not runs:
        console.print("[yellow]Nothing measured yet: export or process the book once.")
        return 0
    last = runs[-1]
    t = Table("Stage", "Units", "Seconds", "Per unit", title=f"Run of {last['at']}")
    for r in last["stages"]:
        t.add_row(r["stage"], str(r["units"]), f"{r['seconds']:.1f}", f"{r['per_unit']:.2f}")
    console.print(t)


def cmd_tracker(a):
    """The development export tracker: the runs of every export side by side, from the record each finished export leaves (cache/export_history.jsonl of its book).
    It exists to judge a change of the program on the same book (time per stage, core use, findings, program version); it keeps timings and counts, nothing of the content."""
    from ..core import clean, tracker as TR
    names = [a.project] if a.project else [x["name"] for x in clean.all_projects()]
    shown = 0
    for name in names:
        try:
            p = _open(name)
        except Exception:  # noqa: BLE001
            continue
        hist = TR.history(p.root)
        if not hist:
            continue
        if a.json:
            console.print_json(json.dumps({name: hist})); shown += 1
            continue
        stages = []
        for h in hist:
            for s_ in h.get("stages", []):
                if s_["stage"] not in stages:
                    stages.append(s_["stage"])
        t = Table("When", "Kind", "Min", "Pages", "Load", "Overlap?", *[s_[:14] for s_ in stages], "Commit", "Find.", title=f"Development export tracker - {name}")
        for h in hist[-(a.last or 12):]:
            by = {s_["stage"]: s_ for s_ in h.get("stages", [])}
            t.add_row((h.get("at") or "")[5:16], str(h.get("kind") or ""), f"{(h.get('seconds') or 0) / 60:.1f}", str(h.get("pages") or ""),
                      f"{h.get('load_mean')}/{h.get('cpus')}", f"~{(h.get('overlap_guess_s') or 0) / 60:.0f} min",
                      *[(f"{by[s_]['seconds']:.0f}s " + (f"{int(100 * by[s_]['core_use'])}%" if by[s_].get('core_use') is not None else "")) if s_ in by else "" for s_ in stages],
                      str(h.get("commit") or h.get("version")), " ".join(f"{k[0]}{v}" for k, v in (h.get("issues") or {}).items()))
        console.print(t); shown += 1
    if not shown and not a.json:
        console.print("[yellow]Development export tracker: no run recorded yet. Every finished export or processing run adds a row to cache/export_history.jsonl of its book; "
                      "the tracker puts these rows side by side so that a change of the program can be judged on the same book.")
    elif shown and not a.json:
        console.print("[dim]Development export tracker: a record of every finished export, kept to judge changes of the program on the same book; it stores timings and counts, nothing of the content. "
                      "Stage columns: seconds and the share of the cores that were busy. 'Overlap?' is a guess of what overlapping stages could save (idle core time, at most half the run).")
    return 0


def cmd_timeline(a):
    """The fine record of the last export of a book: time per stage, how far the promised end was from the real one, jumps."""
    from ..core import timeline as TLN
    p = _open(a.project)
    rows = TLN.read(p.root)
    if not rows:
        console.print("[yellow]No record yet: the next export of this book writes one (cache/timeline.jsonl).")
        return 0
    res = TLN.analyse(rows)
    if a.json:
        console.print_json(json.dumps(res))
        return 0
    head = rows[0]
    console.print(f"Job {head.get('kind')} of {head.get('at')}: {res['seconds']:.0f} s, {res['state']}; scanning for {res['seconds_scanning']} s, "
                  f"paused {res['seconds_paused']} s, load {res['load_mean']} (max {res['load_max']})")
    t = Table("Stage", "Start s", "Seconds", "Units", title="Stages")
    for s_ in res["stages"]:
        t.add_row(s_["stage"], f"{s_['start']:.0f}", f"{s_['seconds']:.0f}", str(s_["units"]))
    console.print(t)
    t = Table("At %", "Time s", "Promised end s", "Real end s", "Off s", title="The clock against the real end (negative = too early)")
    for e in res["errors"]:
        t.add_row(str(e["pct"]), f"{e['t']:.0f}", str(e["promised_end"]), str(e["real_end"]), f"{e['off_s']:+d}")
    console.print(t)
    if res["jumps"]:
        t = Table("Time s", "Stage", "End promised before", "after", title="Jumps of the clock over 150 s")
        for j in res["jumps"]:
            t.add_row(f"{j['t']:.0f}", str(j["stage"]), str(j["from_end"]), str(j["to_end"]))
        console.print(t)
    return 0


def cmd_science(a):
    """Tables and formulas the last export found."""
    from ..science import analyse, formulas
    p = _open(a.project)
    found = analyse.saved(p.root)
    if a.json:
        console.print_json(json.dumps(found, ensure_ascii=False))
        return 0
    how = formulas.engine()
    console.print(f"Formula engine: {how[0] if how else 'none set up (formulas stay pictures; see wiki/science.md)'}")
    if not found:
        console.print("[yellow]Nothing found yet - tables and formulas are read by `export` (OCR is needed).[/]")
        return 0
    t = Table("Kind", "#", "Page", "Content")
    for b in found:
        content = f"{len(b['rows'])} x {len(b['rows'][0])}: {' | '.join(b['rows'][0])}" if b["kind"] == "table" else b["latex"] or b["text"]
        t.add_row(b["kind"], str(b["number"]), str(b["label"]), content[:90])
    console.print(t)


def cmd_stitch(a):
    p = _open(a.project)
    if a.off:
        p.set_stitch(None, clear_at=a.pos[0])
        console.print("Group dissolved.")
    else:
        keys = p.set_stitch(a.pos)
        console.print(f"Pages {keys} will be stitched into one image on the next `export`.")


def cmd_move(a):
    p = _open(a.project)
    p.move_position(a.pos, a.to)
    p.rebuild_pages_dir()
    console.print(f"Page {a.pos} -> after {a.to}")


def cmd_delete(a):
    p = _open(a.project)
    pg = _page_at(p, a.pos)
    if a.capture:
        p.trash_capture(pg.capture_id)
    else:
        p.trash_position(a.pos)
    p.rebuild_pages_dir()
    console.print("Moved to the trash (restore with `restore`).")


def cmd_restore(a):
    p = _open(a.project)
    p.restore_capture(a.scan)
    p.rebuild_pages_dir()
    console.print(f"Scan s{a.scan:06d} restored.")


def cmd_calibrate(a):
    """Lamp profile: put a white sheet on the table and capture once per lamp level."""
    from ..imaging import light as Lt
    from ..capture.camera import Camera
    p = _open(a.project)
    s = p.settings()
    cam = Camera(s["camera_name"], s["width"], s["height"])
    cam.warmup(s["warmup_s"])
    console.print(f"Put a white sheet (at least book size) on the table, lamp at level [bold]{a.level}[/]. Press Enter …")
    input()
    frames = []
    _, seq, _ = cam.latest()
    for _ in range(6):
        frame, seq, _ = cam.wait_new(seq)
        frames.append(frame)
        time.sleep(0.2)
    cam.release()
    path = p.root / "calibration" / f"lamp_{a.level}.npz"
    Lt.save_profile(path, Lt.build_lamp_profile(frames), a.level)
    console.print(f"[green]Lamp profile saved:[/] {path}")


def cmd_ui(a):
    from . import instances
    from .server import serve
    url = f"http://127.0.0.1:{a.port}"
    if instances.is_ours(a.port):
        console.print(f"Already running at {url}   (`jbs stop` ends it)")
        if not a.no_browser:
            webbrowser.open(url)
        return 0
    serve(port=a.port, open_browser=not a.no_browser, keep=a.keep, remote=a.companion)


def cmd_cameras(_a):
    from ..capture.camera import list_video_devices
    found = [n for n in list_video_devices() if not n.startswith("Capture screen")]
    console.print("\n".join(found) if found else "No cameras found (is ffmpeg installed?)")
    console.print('[dim]Use one: jbs set <project> camera_name "<name>"  (and width/height 0 for its maximum)[/]')


def cmd_stop(_a):
    from . import instances
    found = instances.stop_all()
    console.print(f"Stopped {len(found)} server(s)." if found else "Nothing was running.")
    left = end_orphaned_workers()
    if left:
        console.print(f"Ended {left} worker processes that an earlier run had left behind.")


def cmd_status(_a):
    from . import instances
    found = instances.running()
    for pid, port in found:
        console.print(f"http://127.0.0.1:{port}   (process {pid})")
    if not found:
        console.print("Not running.")


# ---------------------------------------------------------------- interactive menu
def _load_issues(p: Project):
    from ..output.verify import Issue
    f = p.root / "cache" / "issues.json"
    return [Issue(**d) for d in json.loads(f.read_text())] if f.exists() else []


def cmd_menu(_a=None):
    """Interactive terminal menu: pick or create a project, then scan, export, list pages or edit metadata in a loop."""
    console.rule(f"[bold]jansbookscanner[/] · {MOTTO}")
    choices = [pp.name for pp in Project.list_all()]
    console.print("Projects: " + (", ".join(choices[:10]) if choices else "none yet"))
    name = Prompt.ask("Project (name, 'new' = new project)", default=choices[0] if choices else "new")
    if name == "new" or name not in choices:
        if name == "new":
            name = Prompt.ask("Name of the new project (e.g. the book title)")
        layout = Prompt.ask("Layout", choices=["double", "single"], default="double")
        base = Prompt.ask("Base folder", default=str(SCANS_ROOT))
        p = Project.create(name, Path(base), layout=layout)
        author = Prompt.ask("Author (optional)", default="")
        if author:
            p.set_meta("author", author)
        console.print(f"[green]Created:[/] {p.root}")
    else:
        p = Project.open(name)
    while True:
        s = p.summary()
        console.rule(f"{s['name']} · {s['pages']} pages · {s['layout']}")
        act = Prompt.ask("Action", choices=["scan", "insert", "replace", "export", "pages", "meta", "quit"], default="scan")
        if act == "quit":
            break
        if act in ("scan", "insert", "replace"):
            from ..capture.preview import ScanSession
            after = IntPrompt.ask("Insert after which page?") if act == "insert" else None
            repl = IntPrompt.ask("Replace which page?") if act == "replace" else None
            mode = Prompt.ask("Mode", choices=["auto", "manual"], default=p.setting("mode"))
            p.db.close()
            ScanSession(Project(p.root), mode=mode, after=after, replace=repl).run()
            p = Project(p.root)
            _rescan_loop(str(p.root), _load_issues(p))
        elif act == "export":
            from ..output.export import export
            for k, v in export(p).items():
                console.print(f"  [green]✓[/] [bold]{k:14}[/] [cyan]{v}[/]" + (" [yellow]beta[/]" if k in ("fulltext", "epub") else ""))
        elif act == "pages":
            cmd_pages(argparse.Namespace(project=str(p.root)))
        elif act == "meta":
            from ..output import bibinfo
            asked = bibinfo.MAIN_DOC if bibinfo.is_document(p) else bibinfo.MAIN
            console.print("Several people: separated by ;   (more fields: jbs meta --help)")
            for k in asked:
                try:
                    p.set_meta(k, bibinfo.checked(k, Prompt.ask(k, default=p.get_meta(k, "") or "")))
                except ValueError as e:
                    console.print(f"[red]{e}[/red]")
            if Confirm.ask("Save?", default=True):
                p.write_json_mirror()


# ---------------------------------------------------------------- argument parser
def build_parser() -> argparse.ArgumentParser:
    """Declare the whole command line interface.

    Every sub-command is one cmd() call that binds name, handler, help text and argument specs; main() dispatches
    through the `fn` default set on the sub-parser.
    """
    ap = argparse.ArgumentParser(prog="jbs", description=f"jansbookscanner - {MOTTO}")
    sub = ap.add_subparsers(dest="cmd")

    def cmd(name: str, fn, help_text: str, *args: tuple, aliases: tuple = ()):
        """Register a sub-command; each arg is (names..., kwargs)."""
        x = sub.add_parser(name, help=help_text, aliases=list(aliases))
        for spec in args:
            *names, kw = spec
            x.add_argument(*names, **kw)
        x.set_defaults(fn=fn)
        return x

    project = ("project", {})
    pos = ("pos", {"type": int})
    cmd("menu", cmd_menu, "terminal menu: pick a project, scan, export")
    cmd("start", cmd_ui, "open the web UI (http://127.0.0.1:8765) - also what plain `jbs` does",
        ("--port", {"type": int, "default": 8765}), ("--no-browser", {"action": "store_true"}),
        ("--keep", {"action": "store_true", "help": "keep running after the starting terminal is gone"}),
        ("--companion", {"action": "store_true", "help": "also switch on the jbs Companion (beta): remote control and library on the phone, behind a code"}),
        ("--remote", {"action": "store_true", "dest": "companion", "help": "the same (its earlier name)"}), aliases=("ui",))
    cmd("version", cmd_version, "show the version; --check asks GitHub for a newer release", ("--check", {"action": "store_true"}))
    cmd("stop", cmd_stop, "stop all running web UI servers")
    cmd("status", cmd_status, "show running web UI servers")
    cmd("cameras", cmd_cameras, "list the cameras that can be used as a scanner")
    cmd("doctor", cmd_doctor, "system check (tools, camera, light)", ("--no-camera", {"action": "store_true"}))
    cmd("probe-pedal", cmd_probe, "show what the foot pedal sends", ("--seconds", {"type": int, "default": 30}))
    cmd("new", cmd_new, "create a project", ("name", {}), ("--like", {"help": "take the settings (and language, rights) of this book: the next book of a series"}), ("--layout", {"choices": ["double", "single"], "default": None}),
        ("--profile", {"help": "start with a profile, e.g. magazine, notebook, sheet, album, comic (`jbs profile --list`)"}), ("--base", {"help": f"base folder (default {SCANS_ROOT})"}), *[(f"--{k.replace('_', '-')}", {}) for k in META_KEYS])
    cmd("list", cmd_list, "list projects")
    cmd("info", cmd_info, "project information", project)
    cmd("scan", cmd_scan, "scan (preview window, auto/manual, pedal)", project,
        ("--mode", {"choices": ["auto", "manual"]}), ("--layout", {"choices": ["double", "single"]}),
        ("--after", {"type": int, "help": "insert new pages after position N (0 = at the front)"}),
        ("--replace", {"type": int, "help": "replace the capture of position N"}),
        ("--kind", {"choices": ["page", "glossy", "cover", "spine", "flap", "foldout"], "default": "page", "help": "cover: closed book (one capture); glossy: shiny pages; flap: text on the flap of a jacket; foldout: map or picture that folds out, from as many pictures as it needs"}), ("--no-preview", {"action": "store_true"}))
    cmd("import", cmd_import, "import existing pictures (files or folders) as captures", project, ("paths", {"nargs": "+"}),
        ("--layout", {"choices": ["auto", "double", "single"], "default": "auto", "help": "auto: wide pictures are open double pages"}),
        ("--order", {"choices": ["name", "date"], "default": "name"}),
        ("--after", {"type": int, "help": "insert after position N (0 = at the front)"}),
        ("--kind", {"choices": ["page", "cover", "spine", "flap", "foldout"], "default": "page"}),
        ("--keep-same", {"action": "store_true", "help": "also keep pictures that show a page already in the book"}),
        ("--watch", {"action": "store_true", "help": "keep running and import new pictures that appear in the (one) folder"}),
        ("--dry-run", {"action": "store_true"}), ("--yes", {"action": "store_true"}))
    cmd("chapters", cmd_chapters, "list the chapters (from the table of contents) and cut them out of the book PDF", project,
        ("--all", {"action": "store_true", "help": "write one PDF per chapter into pdf/chapters/"}),
        ("--pages", {"help": "or cut just these pages, e.g. 40-62"}), ("--title", {}),
        ("--variant", {"choices": list(("color", "gray", "bw")), "default": "gray"}), ("--level", {"type": int}))
    cmd("process", cmd_process, "dewarp/correct/layout pages (no PDF)", project, ("--force", {"action": "store_true"}))
    cmd("export", cmd_export, "PDFs (color/gray/bw) with OCR, full text (beta), EPUB (beta), report", project,
        ("--reflow", {"choices": ["off", "pages", "long", "both"], "help": "also set the text anew as a reflowed PDF (pages of the chosen format, or one long page per chapter); keeps the setting"}),
        ("--paper-clean", {"choices": ["off", "light", "normal", "strong"], "help": "paper refinement for this and the next exports: stains, tint, shading and light halos around the print are evened out, the grain of the paper stays (setting paper_clean; default light)"}),
        ("--reflow-preview", {"type": int, "metavar": "N", "help": "set only the first N pages of the text anew as <name>_reflow_preview.pdf, to judge format and look before the whole book (sets nothing, keeps the other files; uses the settings reflow_*)"}),
        ("--variants", {"help": "e.g. color,gray"}), ("--no-ocr", {"action": "store_true"}),
        ("--then", {"help": "after the export run this command (it gets JBS_PROJECT, JBS_PDF, JBS_OUTPUTS ...); files ~/Scans/hooks/after_export* run too"}),
        ("--seal", {"action": "store_true", "help": "also write the provenance seal (checksums of the raw pictures and the files)"}),
        ("--sign", {"help": "with --seal: sign the seal with this gpg key"}),
        ("--send", {"help": "after the export send the book to these targets (names from `jbs targets`, comma separated)"}),
        ("--iiif-base", {"help": "also write manifest.json (IIIF) into the folder to hand on; give the web address the folder will be published at"}),
        ("--vitrine", {"action": "store_true", "help": "also write <p>_vitrine/: a folder to hand on - open index.html in any browser, no server needed"}),
        ("--redo-ocr", {"action": "store_true", "help": "read the text of every page again (pictures stay as they are), e.g. after changing ocr_langs"}),
        ("--force", {"action": "store_true", "help": "recompute geometry and render"}),
        ("--pages", {"help": "only these pages as PDFs, e.g. 1-100 (no full text, EPUB or report)"}),
        ("--trial", {"action": "store_true", "help": "a trial: ten pages from the body of the book as PDFs, to judge the look before the whole book is made"}),
        ("--only", {"metavar": "pdf|text|stale", "help": "renew only the PDFs, or only the text files (full text, contents, EPUB ...), or only what is out of date; the other files stay"}),
        ("--no-ask", {"action": "store_true", "help": "do not offer to rescan"}))
    cmd("export-all", cmd_export_all, "batch: export several projects one after another (default: all); says how long it takes", ("projects", {"nargs": "*"}),
        ("--no-ocr", {"action": "store_true"}), ("--force", {"action": "store_true", "help": "recompute geometry and render"}),
        ("--only", {"metavar": "pdf|text|stale", "help": "renew only the PDFs, only the text files, or whatever each book lacks"}),
        ("--redo-ocr", {"action": "store_true", "help": "read the text of every page again"}),
        ("--dry-run", {"action": "store_true", "help": "only say what would run and how long it takes"}))
    cmd("places", cmd_places, "folders and disks for books and finished files; move a book or its finished files to another disk",
        ("action", {"nargs": "?", "choices": ["list", "add", "remove", "new", "finished", "work", "move", "optimise"]}), ("what", {"nargs": "?", "metavar": "FOLDER|BOOK"}),
        ("--to", {"help": "with move: the folder for the book"}), ("--finished", {"help": "with move: the folder for the finished files, or 'book'"}), ("--work", {"help": "with move: the folder for the work files, or 'book'"}),
        ("--disks", {"metavar": "A,B", "help": "with optimise: the disks to measure, by name or folder (default: those jbs uses)"}), ("--apply", {"action": "store_true", "help": "with optimise: set what was found best"}),
        ("--books", {"action": "store_true", "help": "with --apply: move the work files and finished files of the books that are already there too"}))
    cmd("backup", cmd_backup, "backups with several states on another disk (settings backup_dir, backup_keep, backup_days ...): list | run | states | restore | verify",
        ("action", {"nargs": "?", "choices": ["list", "run", "states", "restore", "verify"]}), ("project", {"nargs": "?"}),
        ("--state", {"metavar": "DATE", "help": "with restore: the state, as `states` names it, or the beginning (default: the newest)"}),
        ("--back", {"action": "store_true", "help": "with restore: in the place of the present book, which goes into the bin (default: as a further book)"}),
        ("--yes", {"action": "store_true", "help": "with --back: without asking"}))
    cmd("storage", cmd_storage, "where the space goes: per book, or with a book its folders; --clear removes parts that can be made again", ("project", {"nargs": "?"}),
        ("--clear", {"metavar": "light|all|PART,PART", "help": "remove what can be made again (names as in the storage view, e.g. render,pdfparts)"}))
    cmd("bin", cmd_bin, "the bin for books: list | put | restore | purge | empty (all, shown first) | auto (what bin_days allows)", ("action", {"nargs": "?", "choices": ["list", "put", "restore", "purge", "empty", "auto"]}),
        ("project", {"nargs": "?"}),
        ("--yes", {"action": "store_true", "help": "purge or empty without asking"}))
    cmd("queue", cmd_queue, "the queue of the running web UI: what runs and waits, with the time left for all", ("--resume", {"action": "store_true", "help": "start what was left unfinished again"}),
        ("--forget", {"action": "store_true", "help": "drop what was left unfinished"}))
    cmd("check", cmd_check, "check pages: gutter, objects, light, page numbers - with an option to rescan", project,
        ("--force", {"action": "store_true", "help": "recompute everything"}), ("--no-ask", {"action": "store_true"}))
    cmd("log", cmd_log, "the scan protocol: what the engine decided and why (saved, refused, identity, bursts)", project,
        ("--last", {"type": int, "default": 40, "help": "how many entries (default 40)"}), ("--kind", {"help": "only this kind or decision, e.g. decision, saved, identity, refused"}),
        ("--scan", {"type": int, "help": "only what led to this capture (from the one before it to its saving)"}))
    cmd("headings", cmd_headings, "the headings of the book (from the last export), indented, with the printed page", project, ("--json", {"action": "store_true"}),
        ("--drop", {"action": "append", "metavar": "TEXT", "help": "this heading is none: it becomes text again"}), ("--level", {"action": "append", "metavar": "TEXT=N", "help": "this heading has depth N (1 chapter ... 5)"}),
        ("--add", {"action": "append", "metavar": "TEXT=N", "help": "this line of the text (all of it, as the full text has it) is a heading of depth N"}),
        ("--reset", {"action": "store_true", "help": "forget all corrections to the headings"}))
    cmd("summary", cmd_summary, "one page about the book after its export: state, what is still to do, files (pdf/<name>_summary.md)", project)
    cmd("scans", cmd_scans, "several separate scans of one book: list them, --add another one, --detach this one", project,
        ("--add", {"action": "store_true", "help": "start another scan of the book (a project of its own with the same details and setup)"}),
        ("--label", {"help": "name of the new scan"}), ("--source", {"choices": ["scan", "import"], "help": "where the pictures will come from"}),
        ("--detach", {"action": "store_true", "help": "make this project a book of its own again"}))
    cmd("repair", cmd_repair, "check and repair: doubles, page numbers, order - shows the plan; --apply does it, --undo takes it back", project,
        ("--apply", {"metavar": "sure|ID,ID", "help": "apply the sure findings, or the ones with these ids"}),
        ("--undo", {"action": "store_true", "help": "take the last run back"}), ("--json", {"action": "store_true"}))
    cmd("regions", cmd_regions, "the places whose documents can be read (languages, currencies, dates, VAT)", ("--lang", {"default": "en"}))
    cmd("survey", cmd_survey, "several shots of one page (also in the bin): the best stays or they are calculated into one; --look only shows, --undo KEY takes one back", project,
        ("--look", {"action": "store_true", "help": "only show, change nothing"}), ("--undo", {"metavar": "KEY", "help": "take one group back (the key is the list of shot numbers, like 10-11)"}),
        ("--json", {"action": "store_true"}))
    cmd("search", cmd_search, "full-text search over all exported projects", ("query", {}),
        ("--limit", {"type": int, "default": 50}))
    cmd("pack", cmd_pack, "save a whole project as one file (.jbs) with checksums", project, ("--out", {"help": "target file (default: in the project's pdf folder)"}))
    cmd("unpack", cmd_unpack, "restore a project from a .jbs file (nothing is overwritten)", ("archive", {}), ("--name", {}))
    cmd("separator", cmd_separator, "a printable sheet that starts a new document when scanned (A4)", ("--out", {"default": "separator.pdf"}))
    cmd("labels", cmd_labels, "a sheet of shelf labels with QR codes for all books (A4)", ("--out", {"default": "labels.pdf"}))
    cmd("fsck", cmd_fsck, "check a project: database, raw pictures, PDFs (--seal records checksums of the raw pictures)", project,
        ("--deep", {"action": "store_true", "help": "also decode every raw picture and open every PDF"}),
        ("--seal", {"action": "store_true", "help": "record the checksums of the raw pictures; later runs notice changes"}))
    cmd("report", cmd_report, "write a diagnostic package for a bug report (no book content)", ("project", {"nargs": "?"}),
        ("--out", {"help": "folder for the zip (default: the reports folder inside the Scans folder)"}))
    cmd("mat", cmd_mat, "write a printable calibration mat (10 mm grid, scale bar, step wedge) as PDF",
        ("--size", {"choices": ["a3", "a4", "letter"], "default": "a3"}), ("--out", {"help": "file name (default: inside the Scans folder)"}))
    cmd("profile", cmd_profile, "apply a profile (material: book, magazine, notebook, sheet, album, comic; quality: reading, research, archive, small) to a project; --list shows them",
        ("project", {"nargs": "?"}), ("name", {"nargs": "?"}), ("--list", {"action": "store_true"}),
        ("--save", {"help": "save the settings of this project as your own profile with this name (for the next volume of a series)"}),
        ("--material", {"action": "store_true", "help": "with --save: list it in the group Material"}))
    cmd("benchmark", cmd_benchmark, "how well the text is recognised (after an export); compares with the run before", project,
        ("--label", {"help": "a note for this run, e.g. the change you just made"}))
    cmd("targets", cmd_targets, "where finished books can be sent: list | add NAME --kind folder|paperless|calibre | remove NAME",
        ("action", {"nargs": "?", "choices": ["list", "add", "remove"]}), ("name", {"nargs": "?"}),
        ("--kind", {"choices": ["folder", "paperless", "calibre"]}), ("--path", {"help": "folder (also an intake folder of Paperless-ngx, Kavita, Komga)"}),
        ("--url", {"help": "Paperless-ngx address, e.g. http://localhost:8000"}), ("--token", {"help": "Paperless-ngx API token"}),
        ("--library", {"help": "folder of the Calibre library"}), ("--what", {"help": "what to send: pdf,epub,text,bib,hocr_zip,pages_txt (default pdf)"}),
        ("--subfolder", {"action": "store_true", "help": "folder: put the files into a subfolder named like the project"}), ("--tags", {"help": "Paperless: tag ids, comma separated"}))
    cmd("send", cmd_send, "send the exported book to a target (see `jbs targets`)", project, ("target", {}))
    cmd("provenance", cmd_provenance, "write a seal that ties the exported files to the raw pictures (checksums); --sign KEY signs it with gpg", project,
        ("--sign", {"help": "gpg key id or e-mail to sign with"}))
    cmd("verify-copy", cmd_verify_copy, "check the exported files and the raw pictures against the seal", project)
    cmd("langdata", cmd_langdata, "language data for the text recognition: list, or get <pack> (loads one pack from the project's GitHub page, only when you run it)", ("action", {"nargs": "?", "choices": ["list", "get"], "default": "list"}),
        ("packs", {"nargs": "*"}), ("--all", {"action": "store_true", "help": "list: every pack, not only those of the interface languages"}))
    cmd("lang", cmd_lang, "interface languages: check against English, tidy the files, new <code> [--base X | --copy-from X], fork <code>, show <code>", ("action", {"nargs": "?", "choices": ["check", "tidy", "new", "fork", "show"]}), ("code", {"nargs": "?"}),
        ("--name", {"help": "new: the language in its own words"}), ("--base", {"help": "new: inherit everything from this language and hold only the differences"}), ("--copy-from", {"dest": "copy_from", "help": "new: start as a copy of this language"}),
        ("--speech", {"help": "new: code for the spoken page numbers, e.g. fr-FR"}), ("--only", {"choices": ["own", "inherited", "missing"], "help": "show: only these"}))
    cmd("camera-card", cmd_camera_card, "a few lines about your camera and what the program measured, to paste into an issue or the compatibility list",
        ("project", {"nargs": "?"}))
    cmd("preflight", cmd_preflight, "before a whole book: camera, text languages, disk space, length, metadata - what to do first", project)
    cmd("reread", cmd_reread, "second opinion for the whole book: read every page again and list the pages where the two readings differ most (after an export)", project,
        ("--workers", {"type": int, "default": 3}), ("--top", {"type": int, "default": 15}))
    cmd("orient", cmd_orient, "find pages that stand on their head or on their side, and recommend language data for the script (Fraktur, Greek ...)", project,
        ("--workers", {"type": int, "default": 3}))
    cmd("sample", cmd_sample, "create a sample book (public domain text) to try the program without a scanner", ("name", {"nargs": "?", "default": "Sample book"}))
    cmd("clean", cmd_clean, "free disk space: caches and diagnostics that are made again when needed (never raw pictures, database, corrections or finished files)",
        ("project", {"nargs": "?"}), ("--level", {"choices": ["light", "medium", "all"], "default": "light"}),
        ("--what", {"help": "chosen kinds, without a book out of all books: small, temp, pdfparts, reads, render, ocr, processed, pdf_color, pdf_gray, pdf_bw, files_rest, aside"}),
        ("--keep", {"help": "with --what: books to leave alone, separated by commas"}), ("--dry-run", {"action": "store_true"}), ("--yes", {"action": "store_true"}))
    cmd("apply", cmd_apply, "take the mode and/or type of one page over to others (the first double page of a book, a run of pictures ...)", project, ("pos", {"type": int}),
        ("--scope", {"choices": ["following", "every_other", "same_side", "all", "selection"], "default": "following"}),
        ("--fields", {"default": "mode,type", "help": "any of mode, type, areas, turn, tone, separated by commas"}), ("--positions", {"help": "with --scope selection: e.g. 4,5,9"}))
    cmd("pdfa", cmd_pdfa, "check the PDFs for PDF/A-2b (archive PDF) and, with --convert, write PDF/A copies with Ghostscript", project, ("--convert", {"action": "store_true"}))
    cmd("pages", cmd_pages, "list pages", project)
    cmd("meta", cmd_meta, "set metadata", project, *[(f"--{k.replace('_', '-')}", {}) for k in META_KEYS])
    cmd("set", cmd_set, "change a setting (JSON value); --all for all books, --reset to take it back", project, ("key", {}), ("value", {"nargs": "?"}),
        ("--all", {"action": "store_true", "dest": "everywhere"}), ("--reset", {"action": "store_true"}))
    cmd("label", cmd_label, "set the printed page number of a position (auto = automatic)", project, pos, ("label", {}))
    cmd("type", cmd_type, "override the page type: text|image|blank|chapter|mixed|toc|auto (toc = page belongs to the table of contents)", project, pos,
        ("ptype", {"choices": ["text", "image", "blank", "chapter", "mixed", "toc", "auto"]}))
    cmd("mode", cmd_mode, "page mode: auto | normal | fullbleed | spread (picture across the gutter) | glossy | cover | spine | flap (text on a flap) | foldout (sheet that folds out)",
        project, pos, ("mode", {"choices": ["auto", "normal", "fullbleed", "spread", "glossy", "cover", "spine", "flap", "foldout"]}))
    cmd("watch", cmd_watch, "the progress of an export or process that runs in another window (p pauses it, q leaves)", project, ("--once", {"action": "store_true", "help": "show the state once and leave"}))
    cmd("links", cmd_links, "the QR codes of the book with their page (after an export); --check asks each web address once", project, ("--check", {"action": "store_true"}))
    cmd("toc", cmd_toc, "show the detected table of contents (after export)", project, ("--json", {"action": "store_true"}))
    cmd("components", cmd_components, "what is installed, and install or update optional parts", ("--install", {"metavar": "ID"}))
    cmd("bib", cmd_bib, "ISBN, title, author ... as read off the book", project,
        ("--online", {"action": "store_true", "help": "also ask the German National Library (sends the ISBN)"}), ("--take", {"action": "store_true", "help": "fill empty fields with the findings"}))
    cmd("redo", cmd_redo, "make chosen pages again: forget their cached results from one stage on", project, ("--pages", {"help": "e.g. 3,5-7"}), ("--chapter", {"type": int}),
        ("--from", {"dest": "stage", "choices": ["geometry", "render", "ocr"], "default": "render"}))
    cmd("cover", cmd_cover, "make the cover (or --side back) again: its shots are settled once more, reflections and hands filled from the other shots; no export", project,
        ("--side", {"choices": ["front", "back"], "default": "front"}))
    cmd("scanreport", cmd_scanreport, "how the scanning went, session by session: captures by hand and automatic, what a hand or the picture moving cost", project)
    cmd("devtracker", cmd_tracker, "development export tracker: the runs of every export side by side (time per stage, core use, findings, program version) to judge a change of the program on the same book; timings and counts only",
        ("project", {"nargs": "?"}), ("--last", {"type": int}), ("--json", {"action": "store_true"}), aliases=("tracker",))
    cmd("timeline", cmd_timeline, "the fine record of the last export (stages, clock against the real end)", project, ("--json", {"action": "store_true"}))
    cmd("perf", cmd_perf, "where the time of the last run went", project, ("--json", {"action": "store_true"}))
    cmd("science", cmd_science, "show the tables and formulas found (after export)", project, ("--json", {"action": "store_true"}))
    cmd("stitch", cmd_stitch, "stitch a fold-out from several captures (give the positions)", project,
        ("pos", {"type": int, "nargs": "+"}), ("--off", {"action": "store_true", "help": "dissolve the group at the first position"}))
    cmd("move", cmd_move, "move a page", project, pos, ("to", {"type": int}))
    cmd("delete", cmd_delete, "move a page (or the whole capture) to the trash", project, pos,
        ("--capture", {"action": "store_true"}))
    cmd("restore", cmd_restore, "restore a capture (scan number)", project, ("scan", {"type": int}))
    cmd("calibrate", cmd_calibrate, "record a lamp profile (white sheet)", project, ("--level", {"default": "1"}))
    return ap


def main(argv=None):
    args = build_parser().parse_args(argv)
    if not args.cmd:
        args = build_parser().parse_args(["start"])
    exit_cleanly_on_signals()                       # "kill" and a closed terminal clean up like Ctrl+C
    try:
        from ..core import places
        places.use_scans_for_temp()                 # only with the setting temp_in_scans
        from ..core import langdata
        langdata.prepare()                          # language data loaded earlier is found (only where some was loaded)
    except Exception:  # noqa: BLE001 - a missing drive is reported by the command itself
        pass
    try:
        return args.fn(args) or 0
    except KeyboardInterrupt:
        console.print("Stopped.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
