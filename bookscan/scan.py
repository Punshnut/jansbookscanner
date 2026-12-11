"""Scan-Sitzung: Live-Vorschau, Auto-/Manuell-Modus, Pedal, Licht-Assistent, Führung."""
from __future__ import annotations

import queue
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from rich.console import Console

from . import quality as Q
from .camera import Camera, encode_jpeg
from .config import MOTTO
from .project import Project

console = Console()
WIN = "jansbookscanner"
FONT_PATHS = ["/System/Library/Fonts/SFNSRounded.ttf", "/System/Library/Fonts/SFNS.ttf",
              "/System/Library/Fonts/Helvetica.ttc"]


def _font(size: int):
    for p in FONT_PATHS:
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _strip_emoji(s: str) -> str:
    return "".join(ch for ch in s if ord(ch) < 0x2000 or ch in "–✓·…").strip()


def play(sound: str = "Tink"):
    subprocess.Popen(["afplay", f"/System/Library/Sounds/{sound}.aiff"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def say(text: str):
    subprocess.Popen(["say", "-v", "Anna", text], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class PedalListener:
    """Globale Tasten (Fußpedal sendet i. d. R. einen Tastendruck). Benötigt Eingabeüberwachung."""

    def __init__(self, keys: list[str], callback):
        self.keys = {k.lower() for k in keys}
        self.cb = callback
        self.listener = None
        try:
            from pynput import keyboard
        except Exception:
            return

        def on_press(key):
            name = getattr(key, "name", None) or getattr(key, "char", None) or str(key)
            name = str(name).lower()
            if name in self.keys:
                self.cb(name)

        try:
            self.listener = keyboard.Listener(on_press=on_press)
            self.listener.daemon = True
            self.listener.start()
        except Exception:
            self.listener = None

    def stop(self):
        if self.listener:
            self.listener.stop()


@dataclass
class Event:
    kind: str
    payload: object = None


class ScanSession:
    def __init__(self, project: Project, mode: str | None = None, layout: str | None = None,
                 after: int | None = None, replace: int | None = None, preview: bool = True):
        self.p = project
        self.s = project.settings()
        self.mode = mode or self.s["mode"]
        self.layout = layout or self.s["layout"]
        if layout and layout != self.s["layout"]:
            project.set_setting("layout", layout)
        self.after = after               # Einfügeposition (None = hinten)
        self.replace = replace           # Position, deren Aufnahme ersetzt wird (einmalig)
        self.preview = preview
        self.events: queue.Queue = queue.Queue()
        self.save_q: queue.Queue = queue.Queue()
        self.paused = False
        self.state = "moving"            # moving | settling | burst | wait_turn
        self.status = "Bereit – Seite hinlegen"
        self.flash_until = 0.0
        self.captured: list[int] = []    # Scan-Nummern dieser Sitzung
        self.rejected = 0
        self.pages_total = len(project.pages())
        self.last_report: Q.FrameReport | None = None
        self.last_capture_small: np.ndarray | None = None
        self.last_trigger = 0.0
        self.history = deque(maxlen=20)
        self.font_big, self.font_mid, self.font_small = _font(64), _font(30), _font(22)

    # ---------- Eingaben ----------
    def trigger(self, src: str = "taste"):
        now = time.time()
        if now - self.last_trigger < 0.6:
            return
        self.last_trigger = now
        self.events.put(Event("trigger", src))

    # ---------- Speichern im Hintergrund ----------
    def _saver(self):
        while True:
            job = self.save_q.get()
            if job is None:
                break
            kind = job[0]
            try:
                if kind == "save":
                    _, img, info = job
                    data = encode_jpeg(img, self.s["jpeg_quality"])
                    rep = self.replace
                    self.replace = None
                    cid, pids = self.p.add_capture(data, self.sid, self.mode, self.layout, info,
                                                   after_position=self.after, replace_position=rep)
                    if self.after is not None:
                        self.after += len(pids)
                    self.events.put(Event("saved", (cid, len(pids), rep is not None)))
                elif kind == "trash":
                    _, cid, n = job
                    self.p.trash_capture(cid)
                    if self.after is not None:
                        self.after -= n
                    self.events.put(Event("trashed", (cid, n)))
            except Exception as e:  # noqa: BLE001
                self.events.put(Event("error", str(e)))

    # ---------- Aufnahme ----------
    def _save(self, img: np.ndarray, rep: Q.FrameReport | None, extra: dict | None = None):
        info = {"report": rep.as_dict() if rep else None, **(extra or {})}
        self.save_q.put(("save", img.copy(), info))
        self.last_capture_small = Q.small_gray(img)
        self.state = "wait_turn"
        self.status = "📸 Aufgenommen – umblättern"
        self.flash_until = time.time() + 0.35
        if self.s["sound"]:
            play("Tink")

    def _burst(self, cam: Camera) -> None:
        """Best-of-N: mehrere Aufnahmen, die beste wird gespeichert."""
        n = max(1, int(self.s["auto_shots"]))
        frames = []
        _, seq, _ = cam.latest()
        ref = None
        for i in range(n):
            f, seq, _ = cam.wait_new(seq)
            if f is None:
                continue
            sg = Q.small_gray(f)
            if ref is not None and Q.motion(sg, ref) > self.s["motion_on"]:
                self.state, self.status = "moving", "Bewegung – warte auf Ruhe"
                return
            ref = sg
            rep = Q.analyze(f)
            frames.append((rep.score, f, rep))
            if i < n - 1:
                time.sleep(self.s["auto_shot_gap_s"])
        if not frames:
            return
        frames.sort(key=lambda t: t[0], reverse=True)
        score, best, rep = frames[0]
        if self.last_capture_small is not None and Q.motion(Q.small_gray(best), self.last_capture_small) < self.s["duplicate_thresh"]:
            self.state, self.status = "wait_turn", "Gleiche Seite – bitte umblättern"
            self.rejected += 1
            return
        self.last_report = rep
        self._save(best, rep, {"burst": [round(t[0], 2) for t in frames]})

    def _manual(self, cam: Camera):
        _, seq, _ = cam.latest()
        f, _, _ = cam.wait_new(seq)
        if f is None:
            return
        rep = Q.analyze(f, full_sharpness=True)
        self.last_report = rep
        self._save(f, rep, {"trigger": "manual"})

    # ---------- Anzeige ----------
    def _overlay(self, frame: np.ndarray, rep: Q.FrameReport | None, motion_val: float) -> np.ndarray:
        h, w = frame.shape[:2]
        W = 1280
        H = int(h * W / w)
        view = cv2.resize(frame, (W, H), interpolation=cv2.INTER_AREA)
        if rep is not None and rep.coverage > 0.05:
            mask, sc = Q.book_mask(frame)
            mask = cv2.resize(mask, (W, H), interpolation=cv2.INTER_NEAREST)
            cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            if cnts:
                c = max(cnts, key=cv2.contourArea)
                cv2.drawContours(view, [cv2.convexHull(c)], -1, (80, 220, 120), 2)
            if self.layout == "double":
                cv2.line(view, (W // 2, 0), (W // 2, H), (200, 200, 200), 1)
        if time.time() < self.flash_until:
            view = cv2.addWeighted(view, 0.4, np.full_like(view, 255), 0.6, 0)
        img = Image.fromarray(cv2.cvtColor(view, cv2.COLOR_BGR2RGB))
        d = ImageDraw.Draw(img, "RGBA")
        d.rectangle([0, 0, W, 96], fill=(0, 0, 0, 170))
        n = self.pages_total
        d.text((20, 12), f"Seite {n}" if n else "Los geht's", font=self.font_big, fill="white")
        mode = "AUTO" if self.mode == "auto" else "MANUELL"
        if self.paused:
            mode = "PAUSE"
        d.text((W - 300, 14), mode, font=self.font_mid, fill=(255, 210, 80) if self.paused else (120, 220, 255))
        d.text((W - 300, 54), "Doppelseite" if self.layout == "double" else "Einzelseite", font=self.font_small, fill="white")
        # Ampel
        col = {"green": (60, 200, 90), "yellow": (240, 200, 40), "red": (230, 60, 50)}
        lvl = rep.light_level if rep else "yellow"
        if rep and rep.hints and lvl == "green":
            lvl = "yellow"
        d.ellipse([W - 80, 22, W - 30, 72], fill=col[lvl])
        # Status unten
        d.rectangle([0, H - 110, W, H], fill=(0, 0, 0, 170))
        d.text((20, H - 102), _strip_emoji(self.status), font=self.font_mid, fill="white")
        hints = [_strip_emoji(x) for x in (rep.hints if rep else [])]
        d.text((20, H - 58), "  ·  ".join(hints) if hints else _strip_emoji(Q.LIGHT_TEXT["ok"]),
               font=self.font_small, fill=(255, 220, 120) if hints else (160, 230, 160))
        keys = "Leertaste/Pedal: Aufnahme   M: Modus   P: Pause   U: Rückgängig   R: Neu   Q: Ende"
        d.text((20, H - 26), keys, font=_font(16), fill=(200, 200, 200))
        # Bewegungsbalken
        bw = int(min(1.0, motion_val / (self.s["motion_on"] * 2)) * 200)
        d.rectangle([20, 100, 20 + bw, 106], fill=(120, 220, 255, 200))
        return cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)

    def _post_check(self, p: Project):
        """Nach dem Scan: neue Aufnahmen sofort auswerten (Falz, Gegenstände, Lage, Licht) und Probleme melden."""
        if not self.captured:
            return []
        from . import pipeline, verify as V
        try:
            console.print("[dim]Prüfe die neuen Aufnahmen …[/]")
            res = pipeline.run(p, only_new=True, progress=False, upto="geometry")
            issues = [i for i in V.collect(p, res) if i.capture in set(self.captured)]
            V.print_issues(p, issues, "Prüfung der neuen Aufnahmen")
            return issues
        except Exception as e:  # noqa: BLE001
            console.print(f"[yellow]Prüfung übersprungen: {e}")
            return []

    # ---------- Hauptschleife ----------
    def run(self):
        p = self.p
        p.lock()
        for m in p.check_consistency():
            console.print(f"[yellow]{m}")
        summ = p.summary()
        console.rule(f"[bold]{p.name}[/]  ·  {MOTTO}")
        if summ["captures"]:
            console.print(f"Bisher: {summ['pages']} Seiten aus {summ['captures']} Aufnahmen, zuletzt {summ['last']}")
            console.print(f"Letzte Aufnahme: {summ['last_file']}")
        if self.after is not None:
            console.print(f"[cyan]Einfügen nach Seite {self.after}")
        if self.replace is not None:
            console.print(f"[cyan]Ersetze die Aufnahme von Seite {self.replace}")
        console.print("Kamera wird gestartet …")
        cam = Camera(self.s["camera_name"], self.s["width"], self.s["height"])
        cam.warmup(self.s["warmup_s"])
        f, _, _ = cam.latest()
        console.print(f"Kamera bereit: {f.shape[1]}x{f.shape[0]}")

        self.sid = p.start_session(self.mode, self.layout)
        saver = threading.Thread(target=self._saver, daemon=True)
        saver.start()
        pedal = PedalListener(self.s["pedal_keys"], lambda k: self.trigger(f"pedal:{k}"))
        if self.preview:
            cv2.namedWindow(WIN, cv2.WINDOW_NORMAL)
            cv2.resizeWindow(WIN, 1280, 960)

        t_start = time.time()
        prev_small = None
        last_motion_t = time.time()
        last_seq = -1
        rep = None
        rep_t = 0.0
        motion_val = 0.0
        light_warned = None
        try:
            while True:
                frame, seq, _ = cam.latest()
                if frame is not None and seq != last_seq:
                    last_seq = seq
                    sg = Q.small_gray(frame)
                    if prev_small is not None:
                        motion_val = Q.motion(sg, prev_small)
                    prev_small = sg
                    if motion_val > self.s["motion_off"]:
                        last_motion_t = time.time()
                    if time.time() - rep_t > 1.0:
                        rep = Q.analyze(frame, full_sharpness=False)
                        rep_t = time.time()
                        if rep.light != "ok" and light_warned != rep.light:
                            console.print(f"[yellow]{Q.LIGHT_TEXT[rep.light]}")
                            if self.s["speech"]:
                                say(_strip_emoji(Q.LIGHT_TEXT[rep.light]))
                            light_warned = rep.light
                        elif rep.light == "ok":
                            light_warned = None

                    # Auto-Logik
                    if not self.paused and self.mode == "auto":
                        if self.state == "wait_turn":
                            moved = motion_val > self.s["motion_on"]
                            changed = (self.last_capture_small is not None and
                                       Q.motion(sg, self.last_capture_small) > self.s["motion_on"] * 2)
                            if moved or changed:
                                self.state, self.status = "moving", "Umblättern …"
                        elif self.state == "moving":
                            if time.time() - last_motion_t > 0.15:
                                self.state, self.status = "settling", "Halt still …"
                        elif self.state == "settling":
                            if motion_val > self.s["motion_off"]:
                                self.state, self.status = "moving", "Umblättern …"
                            elif time.time() - last_motion_t >= self.s["settle_s"]:
                                if rep and rep.coverage < 0.08:
                                    self.status = "Kein Buch erkannt"
                                else:
                                    self.state, self.status = "burst", "📸 Aufnahme …"
                                    if self.preview:
                                        cv2.imshow(WIN, self._overlay(frame, rep, motion_val))
                                        cv2.waitKey(1)
                                    self._burst(cam)
                    elif self.mode == "manual" and not self.paused and self.state not in ("wait_turn",):
                        self.status = "Bereit – Pedal/Leertaste drücken"

                # Ereignisse
                while not self.events.empty():
                    ev = self.events.get()
                    if ev.kind == "trigger" and not self.paused:
                        self.status = "📸 Aufnahme …"
                        self._manual(cam)
                    elif ev.kind == "saved":
                        cid, n, replaced = ev.payload
                        self.captured.append(cid)
                        if not replaced:
                            self.pages_total += n
                        self.history.append(time.time())
                        rng = f"{self.pages_total - n + 1}–{self.pages_total}" if n > 1 else f"{self.pages_total}"
                        console.print(f"[green]✓ Seite {rng}[/]  (Scan s{cid:06d})"
                                      + (f"  [yellow]{' · '.join(self.last_report.hints)}" if self.last_report and self.last_report.hints else ""))
                        self.status = f"✓ Seite {rng} – umblättern"
                        if self.s["speech"]:
                            say(f"Seite {self.pages_total}")
                    elif ev.kind == "trashed":
                        cid, n = ev.payload
                        self.pages_total -= n
                        console.print(f"[yellow]↶ Scan s{cid:06d} verworfen")
                        self.status = "Letzte Aufnahme verworfen"
                    elif ev.kind == "error":
                        console.print(f"[red]Fehler: {ev.payload}")
                        play("Basso")

                # Tasten im Vorschaufenster
                if self.preview and frame is not None:
                    cv2.imshow(WIN, self._overlay(frame, rep, motion_val))
                    k = cv2.waitKey(30) & 0xFF
                else:
                    time.sleep(0.03)
                    k = 255
                if k in (ord(" "), 13):
                    self.trigger("taste")
                elif k in (ord("m"), ord("M")):
                    self.mode = "manual" if self.mode == "auto" else "auto"
                    self.state = "wait_turn" if self.mode == "auto" else self.state
                    console.print(f"Modus: [bold]{'Auto' if self.mode == 'auto' else 'Manuell'}")
                elif k in (ord("p"), ord("P")):
                    self.paused = not self.paused
                    self.status = "Pause" if self.paused else "Weiter – umblättern"
                    console.print("Pause" if self.paused else "Weiter")
                elif k in (ord("u"), ord("U")) and self.captured:
                    cid = self.captured.pop()
                    self.save_q.put(("trash", cid, 2 if self.layout == "double" else 1))
                    self.last_capture_small = None
                elif k in (ord("r"), ord("R")) and self.captured:
                    cid = self.captured.pop()
                    self.save_q.put(("trash", cid, 2 if self.layout == "double" else 1))
                    self.last_capture_small = None
                    self.trigger("neu")
                elif k in (ord("q"), ord("Q"), 27):
                    break
                if self.preview and cv2.getWindowProperty(WIN, cv2.WND_PROP_VISIBLE) < 1:
                    break
        except KeyboardInterrupt:
            pass
        finally:
            self.save_q.put(None)
            saver.join(timeout=30)
            while not self.events.empty():
                ev = self.events.get()
                if ev.kind == "saved":
                    self.captured.append(ev.payload[0])
            pedal.stop()
            cam.release()
            if self.preview:
                cv2.destroyAllWindows()
                cv2.waitKey(1)
            p.end_session(self.sid)
            p.rebuild_seiten()
            issues = self._post_check(p)
            dur = time.time() - t_start
            n = len(self.captured)
            console.rule("Sitzung beendet")
            console.print(f"{n} Aufnahmen in {dur / 60:.1f} min"
                          + (f" · {n / (dur / 60):.1f} Aufnahmen/min" if dur > 60 else "")
                          + f" · {self.rejected} Doppelte übersprungen · Projekt jetzt {len(p.pages())} Seiten")
            p.close()
            return issues
