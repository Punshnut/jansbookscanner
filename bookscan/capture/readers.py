"""Reading pictures from whatever a camera, scanner or scanner app produces.

What shows up in practice:
  webcams, CZUR and similar     JPEG (often Motion-JPEG frames), PNG, BMP, sometimes TIFF
  phone photos                  JPEG with a rotation tag, HEIC/HEIF (iPhone), MPO (a JPEG with extra frames), WebP, DNG is not supported
  scanner apps (CamScanner ...) JPEG, PNG or a PDF with one picture per page (already cropped and flat)
  flatbed / document scanners   TIFF (also several pages in one file, 16 bit, gray, CMYK), PDF, PNG, JPEG 300-600 dpi

`read_all(path)` turns any of these into 8 bit BGR pictures, one per page of the file. OpenCV is used when it can do the job,
Pillow for what OpenCV cannot (CMYK, 16 bit, palette, multi-frame, HEIC if pillow-heif is installed), pikepdf for PDF."""
from __future__ import annotations

import io
from pathlib import Path

import cv2
import numpy as np
from ..core.log import swallowed

PICTURE = {".jpg", ".jpeg", ".jpe", ".jfif", ".png", ".tif", ".tiff", ".bmp", ".webp", ".gif", ".mpo", ".heic", ".heif", ".jp2"}
DOCUMENT = {".pdf"}
EXT = PICTURE | DOCUMENT
MAX_SIDE = 12000                      # larger pictures are scaled down on reading (protects the memory)


def heic_available() -> bool:
    try:
        import pillow_heif  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def _to_bgr8(a: np.ndarray) -> np.ndarray:
    """Any array a picture library hands over -> 8 bit BGR."""
    if a.dtype != np.uint8:
        a = (a.astype(np.float32) / (65535.0 if a.dtype == np.uint16 else float(max(1.0, a.max())))) * 255.0 if a.dtype != np.float32 else a * 255.0
        a = np.clip(a, 0, 255).astype(np.uint8)
    if a.ndim == 2:
        return cv2.cvtColor(a, cv2.COLOR_GRAY2BGR)
    if a.shape[2] == 4:
        alpha = a[:, :, 3:4].astype(np.float32) / 255.0                       # transparent parts become white paper
        rgb = a[:, :, :3].astype(np.float32) * alpha + 255.0 * (1 - alpha)
        return rgb.astype(np.uint8)
    return a[:, :, :3]


def _limit(img: np.ndarray) -> np.ndarray:
    s = max(img.shape[:2])
    return img if s <= MAX_SIDE else cv2.resize(img, None, fx=MAX_SIDE / s, fy=MAX_SIDE / s, interpolation=cv2.INTER_AREA)


def _pil(data: bytes) -> list[np.ndarray]:
    """Decode any Pillow-readable file (including HEIC and multi-page TIFF) into 8-bit BGR frames, upright per EXIF."""
    from PIL import Image, ImageOps
    if heic_available():
        import pillow_heif
        pillow_heif.register_heif_opener()
    out = []
    im = Image.open(io.BytesIO(data))
    n = getattr(im, "n_frames", 1)
    for i in range(min(n, 2000)):
        im.seek(i)
        f = ImageOps.exif_transpose(im)
        if f.mode in ("CMYK", "YCCK"):
            f = f.convert("RGB")
        elif f.mode in ("P", "PA", "1", "LA"):
            f = f.convert("RGBA" if "A" in f.mode or "transparency" in f.info else "RGB")
        elif f.mode.startswith("I"):                                            # 16 / 32 bit gray
            a = np.asarray(f, np.float32)
            a = np.clip(a / (65535.0 if a.max() > 255 else 255.0) * 255.0, 0, 255).astype(np.uint8)
            out.append(_to_bgr8(a))
            continue
        a = np.asarray(f)
        out.append(cv2.cvtColor(_to_bgr8(a), cv2.COLOR_RGB2BGR) if a.ndim == 3 else _to_bgr8(a))
        if n == 1 or getattr(im, "format", "") == "MPO":
            break                                                               # an MPO holds the same picture twice (3D / preview)
    return out


def _pdf(path: Path) -> list[np.ndarray]:
    """One picture per PDF page (the largest embedded one - scanner apps put the page photo there). Text-only pages give nothing."""
    import pikepdf
    from pikepdf import PdfImage
    out = []
    with pikepdf.open(path) as pdf:
        for page in pdf.pages:
            best, area = None, 0
            for _, raw in page.images.items():
                try:
                    w, h = int(raw.Width), int(raw.Height)
                    if w * h > area:
                        best, area = raw, w * h
                except Exception:  # noqa: BLE001
                    swallowed("readers._pdf")
                    continue
            if best is None:
                continue
            try:
                pil = PdfImage(best).as_pil_image()
                a = np.asarray(pil.convert("RGB"))
                out.append(cv2.cvtColor(a, cv2.COLOR_RGB2BGR))
            except Exception:  # noqa: BLE001
                swallowed("readers._pdf")
                continue
    return out


def read_all(path: Path) -> list[np.ndarray]:
    """All pages of a file as BGR pictures (usually one). Raises ValueError if nothing can be read."""
    path = Path(path)
    ext = path.suffix.lower()
    data = path.read_bytes()
    if not data:
        raise ValueError("empty file")
    if ext in DOCUMENT:
        imgs = _pdf(path)
    else:
        imgs = []
        if ext not in (".heic", ".heif", ".gif", ".mpo", ".jp2", ".tif", ".tiff"):
            img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)     # applies the rotation tag; 8 bit colour
            if img is not None:
                imgs = [img]
        if not imgs:
            try:
                imgs = _pil(data)
            except Exception:  # noqa: BLE001
                ok, mats = cv2.imdecodemulti(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR) if ext in (".tif", ".tiff") else (False, [])
                imgs = list(mats) if ok else []
    imgs = [_limit(_to_bgr8(i)) for i in imgs if i is not None and i.size]
    if not imgs:
        hint = " (install pillow-heif for HEIC)" if ext in (".heic", ".heif") and not heic_available() else ""
        raise ValueError("no picture could be read" + hint)
    return imgs
