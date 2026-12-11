"""`bookscan doctor`: prüft Werkzeuge, Sprachen, Kamera, Rechte, Speicherplatz."""
from __future__ import annotations

import shutil
import subprocess
import time

from rich.console import Console
from rich.table import Table

from .config import SCANS_ROOT

console = Console()


def _run(cmd: list[str]) -> str:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        return (r.stdout + r.stderr).strip()
    except Exception as e:  # noqa: BLE001
        return f"ERR {e}"


def run_doctor(camera_name: str = "ET13S", test_camera: bool = True) -> bool:
    t = Table(title="jansbookscanner – Systemcheck", show_lines=False)
    t.add_column("Prüfung")
    t.add_column("Status")
    t.add_column("Details", overflow="fold")
    ok_all = True

    def row(name, ok, detail="", warn=False):
        nonlocal ok_all
        if not ok and not warn:
            ok_all = False
        t.add_row(name, "[green]✓" if ok else ("[yellow]!" if warn else "[red]✗"), detail)

    for tool, arg in [("tesseract", "--version"), ("gs", "--version"), ("qpdf", "--version"),
                      ("unpaper", "--version"), ("pngquant", "--version"), ("ffmpeg", "-version")]:
        path = shutil.which(tool)
        row(tool, bool(path), _run([tool, arg]).splitlines()[0] if path else "nicht gefunden (siehe prerequisites.md)",
            warn=tool in ("unpaper", "pngquant", "ffmpeg"))

    langs = _run(["tesseract", "--list-langs"]).split() if shutil.which("tesseract") else []
    for lang in ("deu", "eng", "osd"):
        row(f"OCR-Sprache {lang}", lang in langs, "" if lang in langs else "brew install tesseract-lang")

    for mod in ("cv2", "numpy", "scipy", "img2pdf", "pikepdf", "PIL", "rich", "pynput"):
        try:
            m = __import__(mod)
            row(f"Python {mod}", True, getattr(m, "__version__", ""))
        except Exception as e:  # noqa: BLE001
            row(f"Python {mod}", False, str(e))

    SCANS_ROOT.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(SCANS_ROOT).free / 1e9
    row("Speicherplatz", free > 5, f"{free:.1f} GB frei in {SCANS_ROOT} (≈ {int(free * 1000 / 4.5)} Aufnahmen)", warn=free > 1)

    if test_camera:
        from .camera import Camera, list_video_devices
        devs = list_video_devices()
        row("Videogeräte", bool(devs), ", ".join(devs))
        try:
            cam = Camera(camera_name)
            cam.warmup(1.5)
            f, _, _ = cam.latest()
            time.sleep(1.0)
            fps = cam.fps
            cam.release()
            from . import quality as Q
            rep = Q.analyze(f)
            row(f"Kamera {camera_name}", True, f"Index {cam.index}, {f.shape[1]}x{f.shape[0]}, ~{fps:.1f} fps")
            row("Licht", rep.light == "ok", f"{Q.LIGHT_TEXT[rep.light]} (Helligkeit {rep.brightness:.0f}, Rotstich {rep.cast:+.2f})", warn=True)
            row("Buch erkannt", rep.coverage > 0.08, f"Fläche {rep.coverage:.0%}" + (" · " + " · ".join(rep.hints) if rep.hints else ""), warn=True)
        except Exception as e:  # noqa: BLE001
            row(f"Kamera {camera_name}", False, str(e))

    console.print(t)
    console.print("[green]Alles bereit." if ok_all else "[red]Es fehlt noch etwas (siehe oben).")
    return ok_all


def probe_pedal(seconds: int = 30):
    """Zeigt alle Tastatur-/Maus-Ereignisse, um herauszufinden, was das Pedal sendet."""
    from pynput import keyboard, mouse
    console.print(f"[bold]Pedal-Test:[/] Drücke jetzt {seconds} s lang mehrmals das Pedal (auch kurz/lang).")
    console.print("Alles, was ankommt, wird angezeigt. Strg+C beendet.")
    seen = []

    def k(key):
        name = getattr(key, "name", None) or getattr(key, "char", None) or str(key)
        vk = getattr(key, "vk", None)
        seen.append(("taste", name, vk))
        console.print(f"  Taste: [cyan]{name}[/] (vk={vk})")

    def m(x, y, button, pressed):
        if pressed:
            seen.append(("maus", str(button), None))
            console.print(f"  Maus: [cyan]{button}[/]")

    kl = keyboard.Listener(on_press=k)
    ml = mouse.Listener(on_click=m)
    kl.start()
    ml.start()
    try:
        time.sleep(seconds)
    except KeyboardInterrupt:
        pass
    kl.stop()
    ml.stop()
    if seen:
        names = sorted({s[1] for s in seen})
        console.print(f"[green]Empfangen:[/] {', '.join(names)}")
        console.print("Als Pedal-Taste eintragen mit: [bold]./bookscan-run set <projekt> pedal_keys '[\"<name>\"]'")
    else:
        console.print("[yellow]Nichts empfangen.[/] Das Pedal sendet am Mac offenbar keine Tasten "
                      "(vermutlich nur für die CZUR-Software). Nutze Auto-Modus oder Leertaste – "
                      "oder ein beliebiges USB-Fußpedal mit Tastatur-Emulation.")
    return seen
