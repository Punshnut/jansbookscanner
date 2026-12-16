"""Camera access (UVC via AVFoundation/OpenCV) with a background capture thread."""
from __future__ import annotations

import threading
import time

import cv2
import numpy as np

from ..core.system import MAC, camera_backend, list_cameras


def list_video_devices() -> list[str]:
    return list_cameras()


def find_camera_index(name: str) -> int | None:
    for i, n in enumerate(list_video_devices()):
        if n.startswith("Capture screen"):
            continue
        if name.lower() in n.lower():
            return i
    return None


class Camera:
    """Continuously reads frames; `latest()` returns the newest frame without waiting."""
    _good: dict = {}       # last working OpenCV index per camera name
    _other: set = set()    # indices that belong to other cameras

    def __init__(self, name: str = "ET13S", width: int = 4608, height: int = 3456, index: int | None = None):
        """Open the scanner camera and start the frame grabbing thread.

        Device indices differ between OpenCV and ffmpeg, so the camera is identified by the resolution it delivers.
        Indices that turned out to be other cameras are remembered and skipped, and opening is retried because the OS
        releases a camera with some delay. Raises RuntimeError if nothing suitable answers.
        """
        self.name = name
        known = " ".join(list_video_devices()).lower()
        if known and name.lower() not in known:      # without a list, the camera is found by its resolution
            raise RuntimeError(f"Camera '{name}' not found. Is the scanner connected via USB?")
        largest = not width or not height      # any other webcam scanner: take whatever it offers at most
        if largest:
            width, height = 10000, 10000
        # OpenCV and ffmpeg may order devices differently, so the camera is identified by its
        # resolution: only the ET13S delivers the full scanner resolution.
        hint = index if index is not None else (Camera._good.get(name) if Camera._good.get(name) is not None else find_camera_index(name))
        self.cap, self.index = None, None
        # Several attempts: right after closing, macOS needs a moment before the camera is free again
        for attempt in range(4):
            order = ([hint] if hint is not None else []) + [i for i in range(8) if i != hint and i not in Camera._other]
            for i in order:
                cap = cv2.VideoCapture(i, camera_backend())
                if not cap.isOpened():
                    cap.release()
                    continue
                if not MAC:                              # high resolutions need compressed transfer there
                    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
                ok, f = False, None
                for _ in range(6 if i == hint else 2):
                    ok, f = cap.read()
                    if ok and f is not None:
                        break
                    time.sleep(0.25)
                if ok and f is not None and (largest and i == hint or f.shape[1] == width and f.shape[0] == height):
                    self.cap, self.index = cap, i
                    Camera._good[name] = i
                    break
                if ok and f is not None and i != hint:
                    Camera._other.add(i)            # another camera (FaceTime, iPhone ...): do not touch it again
                cap.release()
            if self.cap is not None:
                break
            time.sleep(0.8)
        if self.cap is None:
            raise RuntimeError(f"No camera with {width}x{height} found (scanner connected and switched on, "
                               "camera access allowed, not in use by another program?)")
        self._frame: np.ndarray | None = None
        self._ts = 0.0
        self._seq = 0
        self._cond = threading.Condition()
        self._run = True
        self.fps = 0.0
        self._t = threading.Thread(target=self._loop, daemon=True)
        self._t.start()

    def _loop(self):
        n, t0 = 0, time.time()
        while self._run:
            ok, f = self.cap.read()
            if not ok:
                time.sleep(0.05)
                continue
            with self._cond:
                self._frame, self._ts = f, time.time()
                self._seq += 1
                self._cond.notify_all()
            n += 1
            if time.time() - t0 >= 2:
                self.fps, n, t0 = n / (time.time() - t0), 0, time.time()

    @property
    def shape(self):
        f = self._frame
        return None if f is None else f.shape

    def latest(self) -> tuple[np.ndarray | None, int, float]:
        with self._cond:
            return self._frame, self._seq, self._ts

    def wait_new(self, after_seq: int, timeout: float = 3.0) -> tuple[np.ndarray | None, int, float]:
        """Wait for a frame captured *after* after_seq."""
        end = time.time() + timeout
        with self._cond:
            while self._seq <= after_seq and time.time() < end:
                self._cond.wait(timeout=0.2)
            return self._frame, self._seq, self._ts

    def refocus(self):
        """Nudge the autofocus where the system lets us (Linux, Windows). macOS offers no control; the camera
        refocuses by itself there."""
        self.cap.set(cv2.CAP_PROP_AUTOFOCUS, 0)
        self.cap.set(cv2.CAP_PROP_AUTOFOCUS, 1)

    def warmup(self, seconds: float = 1.5):
        """Let exposure/white balance settle."""
        end = time.time() + seconds
        _, seq, _ = self.latest()
        while time.time() < end or self._frame is None:
            _, seq, _ = self.wait_new(seq, timeout=1.0)
            if time.time() > end + 10:
                raise RuntimeError("Camera delivers no frames.")

    def release(self):
        self._run = False
        self._t.join(timeout=2)
        self.cap.release()


def encode_jpeg(img: np.ndarray, quality: int = 95) -> bytes:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise RuntimeError("JPEG-Kodierung fehlgeschlagen")
    return buf.tobytes()


class FakeCamera:
    """Development/test camera: serves an image from a file (JBS_FAKE_CAMERA=/path/image.jpg) with slight noise.
    With JBS_FAKE_CAMERA=dir/ the folder's images are "turned" one after another (every 6 s)."""

    def __init__(self, source: str):
        import glob
        import os
        src = os.path.expanduser(source)
        self.files = sorted(glob.glob(os.path.join(src, "*.jpg"))) if os.path.isdir(src) else [src]
        self.imgs = [cv2.imread(f) for f in self.files]
        self.index = 0
        self.name = "FAKE"
        self.fps = 8.0
        self._frame = None
        self._seq = 0
        self._cond = threading.Condition()
        self._run = True
        self._t0 = time.time()
        self._t = threading.Thread(target=self._loop, daemon=True)
        self._t.start()

    @property
    def shape(self):
        return None if self._frame is None else self._frame.shape

    def _loop(self):
        rng = np.random.default_rng(1)
        while self._run:
            k = int((time.time() - self._t0) // 6) % len(self.imgs)
            base = self.imgs[k]
            # when switching, briefly show a "hand" (dark stripe)
            f = base.copy()
            ph = (time.time() - self._t0) % 6
            if ph < 0.8 and len(self.imgs) > 1:
                x = int(base.shape[1] * (ph / 0.8))
                f[:, max(0, x - 300):x] = 20
            f = np.clip(f.astype(np.int16) + rng.integers(-2, 3, f.shape[:2] + (1,)), 0, 255).astype(np.uint8)
            with self._cond:
                self._frame, self._ts = f, time.time()
                self._seq += 1
                self._cond.notify_all()
            time.sleep(0.12)

    def latest(self):
        with self._cond:
            return self._frame, self._seq, getattr(self, "_ts", 0.0)

    def wait_new(self, after_seq: int, timeout: float = 3.0):
        end = time.time() + timeout
        with self._cond:
            while self._seq <= after_seq and time.time() < end:
                self._cond.wait(timeout=0.2)
            return self._frame, self._seq, getattr(self, "_ts", 0.0)

    def refocus(self):
        pass

    def warmup(self, seconds: float = 1.5):
        while self._frame is None:
            time.sleep(0.05)

    def release(self):
        self._run = False
