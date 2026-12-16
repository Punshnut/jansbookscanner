"""Optional knock/clap trigger: listens to a microphone through ffmpeg and calls back on a short loud impulse.

The ET13S has a USB microphone ("CZUR USB HD MIC"). A knock on the table next to the scanner then works as a
trigger without any hardware pedal. Needs ffmpeg and macOS microphone permission for the host application.
"""
from __future__ import annotations

import subprocess
import threading
import time
from collections import deque

import numpy as np

RATE = 16000
BLOCK = RATE // 50            # 20 ms analysis blocks


class KnockDetector:
    """Detects short impulses: a block whose RMS is `ratio` times the recent background level (and above `floor`).

    Adaptive onset detector: the threshold follows the median background level of the last seconds.
    """

    def __init__(self, ratio: float = 6.0, floor: float = 0.02, refractory_s: float = 0.8):
        self.ratio, self.floor, self.refractory = ratio, floor, refractory_s
        self.history: deque[float] = deque(maxlen=75)       # ~1.5 s of background
        self.last_hit = -1e9

    def feed(self, block: np.ndarray, now: float | None = None) -> bool:
        """Feed one block of float samples (-1..1); returns True when a knock is detected."""
        now = time.time() if now is None else now
        rms = float(np.sqrt(np.mean(np.square(block)))) if len(block) else 0.0
        background = float(np.median(self.history)) if len(self.history) >= 10 else None
        hit = (background is not None and rms > self.floor and rms > self.ratio * max(background, 1e-4)
               and now - self.last_hit > self.refractory)
        if hit:
            self.last_hit = now
        else:
            self.history.append(rms)                         # impulses must not raise the background estimate
        return hit


class KnockListener:
    """Runs ffmpeg in the background and calls `callback()` on every knock. `error` holds a message if it cannot start.

    Audio is read as raw float samples from an ffmpeg pipe on a daemon thread (avfoundation, so macOS only).
    """

    def __init__(self, callback, device: str = "CZUR USB HD MIC", ratio: float = 6.0):
        self.callback, self.device, self.error = callback, device, None
        self.detector = KnockDetector(ratio=ratio)
        self._proc: subprocess.Popen | None = None
        self._stop = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()

    def _audio_index(self) -> str:
        """Find the avfoundation audio device index by (part of) its name; fall back to the default input."""
        out = subprocess.run(["ffmpeg", "-hide_banner", "-f", "avfoundation", "-list_devices", "true", "-i", ""],
                             capture_output=True, text=True).stderr
        audio = False
        for line in out.splitlines():
            if "AVFoundation audio devices" in line:
                audio = True
            elif audio and self.device.lower() in line.lower():
                return line.split("[")[2].split("]")[0]
        return "0"

    def _run(self):
        try:
            cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "avfoundation", "-i", f":{self._audio_index()}",
                   "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"]
            self._proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            while not self._stop.is_set():
                raw = self._proc.stdout.read(BLOCK * 4)
                if not raw:
                    self.error = "microphone stream ended (permission or device problem?)"
                    return
                if self.detector.feed(np.frombuffer(raw, dtype=np.float32)):
                    self.callback()
        except Exception as e:  # noqa: BLE001
            self.error = str(e)

    def stop(self):
        self._stop.set()
        if self._proc:
            self._proc.terminate()
