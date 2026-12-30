"""Terminal scan session: an OpenCV preview window and key handling around the headless ScanEngine.

All capture logic (auto/manual trigger, best-of-N, duplicate check, second capture for maps) lives in
`engine.ScanEngine`; this module only draws the preview, maps keys to engine calls and prints events.
"""
from __future__ import annotations

import time

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from rich.console import Console

from . import quality as Q
from ..core.config import MOTTO
from ..core.system import FONTS, beep, speak
from .engine import CameraHub, ScanEngine
from ..core.project import Project

console = Console()
WINDOW = "jansbookscanner"
KEY_HELP = "Space/Pedal: capture   M: mode   P: pause   U: undo   R: redo   Q: quit"


def _font(size: int):
    for path in FONTS:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _strip_emoji(text: str) -> str:
    """The OpenCV/PIL fonts have no emoji glyphs: keep only characters below U+2000 and a few symbols."""
    return "".join(ch for ch in text if ord(ch) < 0x2000 or ch in "-·…").strip()


def play(sound: str = "Tink"):
    beep(sound)


def say(text: str):
    speak(text)


class PedalListener:
    """Global key listener (a foot pedal usually sends a key press). Needs input-monitoring permission."""

    def __init__(self, keys: list[str], callback):
        """Global key listener for a foot pedal that acts as a keyboard. Silently inactive if pynput is unavailable."""
        self.keys = {k.lower() for k in keys}
        self.callback = callback
        self.listener = None
        try:
            from pynput import keyboard
        except Exception:  # noqa: BLE001
            return

        def on_press(key):
            name = str(getattr(key, "name", None) or getattr(key, "char", None) or key).lower()
            if name in self.keys:
                self.callback(name)

        try:
            self.listener = keyboard.Listener(on_press=on_press)
            self.listener.daemon = True
            self.listener.start()
        except Exception:  # noqa: BLE001
            self.listener = None

    def stop(self):
        if self.listener:
            self.listener.stop()


class ScanSession:
    """Interactive terminal scan. `run()` returns the issues found in the new captures."""

    def __init__(self, project: Project, mode: str | None = None, layout: str | None = None,
                 after: int | None = None, replace: int | None = None, preview: bool = True, kind: str = "page"):
        self.kind = kind
        self.p = project
        if layout and layout != project.settings()["layout"]:
            project.set_setting("layout", layout)
        self.s = project.settings()
        self.preview = preview
        self.hub = CameraHub(idle_s=1.0)
        self.engine = ScanEngine(self.hub, project, mode=mode, after=after, replace=replace)
        self.engine.set_kind(self.kind)
        self.fonts = (_font(44), _font(26), _font(20))
        self.flash_until = 0.0
        self.seen_event = 0

    # ---------- display ----------
    def _overlay(self, frame: np.ndarray, snap: dict) -> np.ndarray:
        """Draw the status HUD (page count, mode, light, hints, motion bar) onto a downscaled preview frame."""
        h, w = frame.shape[:2]
        width = 1280
        height = int(h * width / w)
        view = cv2.resize(frame, (width, height), interpolation=cv2.INTER_AREA)
        light = snap.get("light")
        if light and light["coverage"] > 0.05:
            mask, _ = Q.book_mask(frame)
            mask = cv2.resize(mask, (width, height), interpolation=cv2.INTER_NEAREST)
            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            if contours:
                cv2.drawContours(view, [cv2.convexHull(max(contours, key=cv2.contourArea))], -1, (80, 220, 120), 2)
            if snap["layout"] == "double":
                cv2.line(view, (width // 2, 0), (width // 2, height), (200, 200, 200), 1)
        if time.time() < self.flash_until:
            view = cv2.addWeighted(view, 0.4, np.full_like(view, 255), 0.6, 0)
        img = Image.fromarray(cv2.cvtColor(view, cv2.COLOR_BGR2RGB))
        draw = ImageDraw.Draw(img, "RGBA")
        big, mid, small = self.fonts
        draw.rectangle([0, 0, width, 96], fill=(0, 0, 0, 170))
        pages = snap["pages"]
        draw.text((20, 12), f"Page {pages}" if pages else "Let's go", font=big, fill="white")
        mode = "PAUSED" if snap["paused"] else ("AUTO" if snap["mode"] == "auto" else "MANUAL")
        draw.text((width - 300, 14), mode, font=mid, fill=(255, 210, 80) if snap["paused"] else (120, 220, 255))
        draw.text((width - 300, 54), "Double page" if snap["layout"] == "double" else "Single page", font=small, fill="white")
        colors = {"green": (60, 200, 90), "yellow": (240, 200, 40), "red": (230, 60, 50)}
        level = light["level"] if light else "yellow"
        if light and light["hints"] and level == "green":
            level = "yellow"
        draw.ellipse([width - 80, 22, width - 30, 72], fill=colors[level])
        draw.rectangle([0, height - 110, width, height], fill=(0, 0, 0, 170))
        draw.text((20, height - 102), _strip_emoji(snap["status"]), font=mid, fill="white")
        hints = [_strip_emoji(x) for x in (light["hints"] if light else [])]
        draw.text((20, height - 58), "  ·  ".join(hints) if hints else _strip_emoji(Q.LIGHT_TEXT["ok"]), font=small,
                  fill=(255, 220, 120) if hints else (160, 230, 160))
        draw.text((20, height - 26), KEY_HELP, font=_font(16), fill=(200, 200, 200))
        bar = int(min(1.0, snap["motion"] / (self.s["motion_on"] * 2)) * 200)
        draw.rectangle([20, 100, 20 + bar, 106], fill=(120, 220, 255, 200))
        return cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)

    def _print_events(self):
        """Echo new engine events to the terminal (and play feedback sounds)."""
        for ev in list(self.engine.events):
            if ev["id"] <= self.seen_event:
                continue
            self.seen_event = ev["id"]
            kind = ev["kind"]
            if kind == "saved":
                hints = " · ".join(ev.get("hints") or [])
                colour = {"good": "green", "fair": "yellow", "low": "red"}.get(ev.get("quality"), "green")
                console.print(f"[{colour}]{ev.get('say') or 'Page ' + str(self.engine.pages_total)}[/]  (scan s{ev['scan']:06d})" + (f"  [yellow]{hints}" if hints else ""))
                self.flash_until = time.time() + 0.25
                if self.s["sound"]:
                    play("Tink")
                if self.s["speech"]:
                    say(f"Position {self.engine.pages_total}")
            elif kind == "decision" and ev.get("what") in ("refused", "burst_aborted", "waiting"):
                console.print(f"[yellow]{self.engine.status if self.engine.status and self.engine.state in ('wait_turn', 'moving') else 'skipped: ' + ev['reason']}[/]  [dim]({ev['reason']})[/]")
            elif kind == "decision" and ev.get("what") == "identity" and "already in the book" in ev.get("reason", ""):
                console.print(f"[cyan]{ev['reason']}[/]")
            elif kind == "shift_needed":
                console.print(f"[cyan]{self.engine.status} (or press N to finish).[/]" if ev.get("sheet") or ev.get("about") else "[cyan]Map/poster detected - shift the book slightly and capture again (or press N to skip).[/]")
            elif kind == "shift_done":
                console.print(f"[green]Second capture stitched (pages {ev['positions']}).[/]" if ev.get("positions") else f"[green]{self.engine.status}[/]")
            elif kind == "undone":
                console.print(f"[yellow]scan s{ev['scan']:06d} discarded")
            elif kind == "light":
                console.print(f"[yellow]{ev['text']}")
            elif kind in ("error", "info"):
                console.print(f"[red]{ev.get('message')}")
                if kind == "error" and self.s["sound"]:
                    play("Basso")

    def _post_check(self, captured: list[int]):
        """After the scan: evaluate the new captures right away (gutter, objects, position, light) and report problems."""
        if not captured:
            return []
        from ..imaging import pipeline
        from ..output import verify as V
        try:
            console.print("[dim]Checking the new captures …[/]")
            res = pipeline.run(self.p, only_new=True, progress=False, upto="geometry")
            issues = [i for i in V.collect(self.p, res) if i.capture in set(captured)]
            V.print_issues(self.p, issues, "Check of the new captures")
            return issues
        except Exception as e:  # noqa: BLE001
            console.print(f"[yellow]Check skipped: {e}")
            return []

    def run(self):
        """Run an interactive terminal session around the ScanEngine.

        Shows the preview window, maps keys and pedal to engine commands and, on exit, waits for the engine to finish,
        then checks the new captures. Returns the findings.

        ---------- main loop ----------
        """
        p, eng = self.p, self.engine
        summary = p.summary()
        console.rule(f"[bold]{p.name}[/]  ·  {MOTTO}")
        if summary["captures"]:
            console.print(f"So far: {summary['pages']} pages from {summary['captures']} captures, last {summary['last']}")
        if eng.after is not None:
            console.print(f"[cyan]Inserting after page {eng.after}")
        if eng.replace is not None:
            console.print(f"[cyan]Replacing the capture of page {eng.replace}")
        console.print("Starting camera …")
        eng.start()
        for _ in range(100):                      # wait until the camera is up (or failed)
            if eng.state != "starting" and (self.hub.cam is not None or eng.error or not eng.running):
                break
            time.sleep(0.1)
        if eng.error:
            console.print(f"[red]{eng.error}")
            p.close()
            return []
        pedal = PedalListener(self.s["pedal_keys"], lambda _key: eng.trigger())
        if self.preview:
            cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
            cv2.resizeWindow(WINDOW, 1280, 960)
        started = time.time()
        try:
            while eng.running:
                frame = self.hub.cam.latest()[0] if self.hub.cam is not None else None
                self._print_events()
                if self.preview and frame is not None:
                    cv2.imshow(WINDOW, self._overlay(frame, eng.snapshot()))
                    key = cv2.waitKey(30) & 0xFF
                else:
                    time.sleep(0.03)
                    key = 255
                if key in (ord(" "), 13):
                    eng.trigger()
                elif key in (ord("m"), ord("M")):
                    eng.set_mode("manual" if eng.mode == "auto" else "auto")
                    console.print(f"Mode: [bold]{eng.mode}")
                elif key in (ord("g"), ord("G")):
                    eng.set_kind("page" if eng.kind == "glossy" else "glossy")
                elif key in (ord("c"), ord("C")):
                    eng.set_kind("page" if eng.kind == "cover" else "cover")
                elif key in (ord("s"), ord("S")):
                    eng.set_kind("page" if eng.kind == "spine" else "spine")
                elif key in (ord("p"), ord("P")):
                    eng.pause()
                elif key in (ord("n"), ord("N")):
                    eng.skip_shift()
                elif key in (ord("u"), ord("U")):
                    eng.undo()
                elif key in (ord("r"), ord("R")):
                    eng.undo()
                    eng.trigger()
                elif key in (ord("q"), ord("Q"), 27):
                    break
                if self.preview and cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                    break
        except KeyboardInterrupt:
            pass
        finally:
            try:
                eng.stop()
                for _ in range(100):                  # give the engine time to finish saving and release the camera/lock
                    if not eng.running:
                        break
                    time.sleep(0.1)
            except KeyboardInterrupt:                 # a second Ctrl+C while shutting down must not skip the cleanup below
                pass
            self._print_events()
            pedal.stop()
            if self.preview:
                cv2.destroyAllWindows()
                cv2.waitKey(1)
            captured = [cid for cid, _n in eng.captured]
            issues = self._post_check(captured)
            minutes = (time.time() - started) / 60
            console.rule("Session finished")
            console.print(f"{len(captured)} captures in {minutes:.1f} min"
                          + (f" · {len(captured) / minutes:.1f} captures/min" if minutes > 1 else "")
                          + f" · {eng.rejected} duplicates skipped · project now has {len(p.pages())} pages")
            p.close()
        return issues
